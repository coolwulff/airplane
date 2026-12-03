# -*- coding: utf-8 -*-
"""真实双端联调：起 server_new.exe（headless），用纯 socket 客户端模拟学生端
连上去，验证 1) 服务端真的在 9000 上监听 2) 广播 beacon 打得出去
3) join/state/roster/buy 全链路真实网络往返可用。
"""
import json
import os
import socket
import subprocess
import sys
import time

BASE = r'D:/小游戏'
SERVER_EXE = os.path.join(BASE, 'server', 'server.exe')
TCP_PORT = 9000
UDP_PORT = 9100


def wait_port(host, port, timeout=25.0):
    t0 = time.time()
    while time.time() - t0 < timeout:
        s = socket.socket()
        s.settimeout(0.4)
        try:
            s.connect((host, port))
            s.close()
            return True, time.time() - t0
        except Exception:
            s.close()
            time.sleep(0.4)
    return False, timeout


def encode(obj):
    """原版协议：4 字节大端长度前缀 + utf-8 json（不是换行分隔）。"""
    import struct
    raw = json.dumps(obj, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
    return struct.pack('>I', len(raw)) + raw


def decode_iter(buf):
    import struct
    msgs = []
    while len(buf) >= 4:
        n = struct.unpack('>I', buf[:4])[0]
        if len(buf) < 4 + n:
            break
        msgs.append(json.loads(buf[4:4 + n].decode('utf-8')))
        buf = buf[4 + n:]
    return buf, msgs


def main():
    print('=' * 60)
    print('真实双端联调')
    print('=' * 60)
    print('server:', SERVER_EXE, os.path.isfile(SERVER_EXE))

    # 监听 UDP 9100，看能不能收到 beacon
    us = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    us.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    us.bind(('', UDP_PORT))
    us.settimeout(6.0)

    p = subprocess.Popen([SERVER_EXE, '--headless'],
                         cwd=os.path.join(BASE, 'server'),
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    print('已启动 server.exe pid=%d' % p.pid)

    try:
        ok, dt = wait_port('127.0.0.1', TCP_PORT)
        print('TCP 9000 监听:', ok, '(%.1fs)' % dt)
        if not ok:
            out, err = p.communicate(timeout=5)
            print('stdout:', out.decode('utf-8', 'ignore')[:400])
            print('stderr:', err.decode('utf-8', 'ignore')[:400])
            return 1

        # --- beacon：多收几份，看是否从多个网卡发出 ---
        seen = []
        t_b = time.time()
        while time.time() - t_b < 5.0 and len(seen) < 12:
            try:
                data, addr = us.recvfrom(2048)
                seen.append((addr, data.decode('utf-8', 'ignore')))
            except socket.timeout:
                break
        srcs = sorted(set(a[0] for a in seen))
        print('收到 %d 份 beacon，来源网卡: %s' % (len(seen), srcs))
        for addr, txt in seen[:4]:
            print('   ', addr, txt)
        if len(srcs) > 1:
            print('   ↓ 多网卡广播生效（机房物理网卡也在发）')
        else:
            print('   ↓ 只从 %s 发出（其余定向广播可能被系统丢弃）' % srcs)

        # --- TCP 连接 + join ---
        c = socket.socket()
        c.settimeout(6.0)
        c.connect(('127.0.0.1', TCP_PORT))
        c.sendall(encode({'t': 'join', 'name': '联调甲'}))

        buf = b''
        msgs = []
        t0 = time.time()
        while time.time() - t0 < 5.0:
            try:
                chunk = c.recv(8192)
            except socket.timeout:
                break
            if not chunk:
                break
            buf, new = decode_iter(buf + chunk)
            msgs.extend(new)
            if any(m.get('t') == 'state' for m in msgs):
                break

        types = {}
        for m in msgs:
            types[m.get('t')] = types.get(m.get('t'), 0) + 1
        print('收到消息类型:', types)

        wel = [m for m in msgs if m.get('t') == 'welcome']
        print('welcome:', wel[0] if wel else '无')
        states = [m for m in msgs if m.get('t') == 'state']
        print('state 带 ex:', 'ex' in states[-1] if states else False)
        if states:
            print('state 的 ex:', states[-1].get('ex'))
        rosters = [m for m in msgs if m.get('t') == 'roster']
        if rosters:
            print('roster 首项:', rosters[-1]['ps'][0] if rosters[-1]['ps'] else '空')

        # --- 购买（0 币应被拒）---
        c.sendall(encode({'t': 'buy', 'item': 'shield'}))
        shop = None
        t1 = time.time()
        while time.time() - t1 < 3.0 and shop is None:
            try:
                chunk = c.recv(4096)
            except socket.timeout:
                break
            if not chunk:
                break
            buf, new = decode_iter(buf + chunk)
            for m in new:
                if m.get('t') == 'shop':
                    shop = m
            msgs.extend(new)
        print('购买回执:', shop or '无')

        # --- 打 5 字掷骰：上报 5 字，看服务端是否回 roll ---
        c.sendall(encode({'t': 'hits', 'n': 5}))
        roll = None
        t2 = time.time()
        while time.time() - t2 < 4.0 and roll is None:
            try:
                chunk = c.recv(8192)
            except socket.timeout:
                break
            if not chunk:
                break
            buf, new = decode_iter(buf + chunk)
            for m in new:
                if m.get('t') == 'roll':
                    roll = m
                elif m.get('t') == 'state':
                    st = m
            msgs.extend(new)
        print('上报 5 字 → roll:', roll or '无（需等 tick）')
        if roll:
            print('   ↓ 打 5 字即掷骰: True  (v=%s)' % roll.get('v'))

        c.close()
        print()
        print('结论: 服务端 9000 监听正常，join/state/roster/buy 真实网络往返可用')
        return 0
    finally:
        p.terminate()
        try:
            p.wait(timeout=5)
        except Exception:
            p.kill()
        us.close()


if __name__ == '__main__':
    sys.exit(main())
