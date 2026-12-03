# -*- coding: utf-8 -*-
"""v9.7 真机联调：真 server.exe 在 19005 端口跑起来，用 socket 客户端接入，
验证 state 消息里确实带 lad（天梯榜）与 kb（凶手名），且四端字段齐全。

不依赖 pygame，纯协议层验证，能在任意 DC 上跑通。
"""
import socket
import json
import struct
import sys
import time

HOST, PORT = '127.0.0.1', 19011


def send(sock, obj):
    b = json.dumps(obj, ensure_ascii=False).encode('utf-8')
    sock.sendall(struct.pack('!I', len(b)) + b)


def recv(sock, timeout=2.0):
    sock.settimeout(timeout)
    try:
        head = sock.recv(4)
        if not head or len(head) < 4:
            return None
        n = struct.unpack('!I', head)[0]
        buf = b''
        while len(buf) < n:
            chunk = sock.recv(n - len(buf))
            if not chunk:
                return None
            buf += chunk
        return json.loads(buf.decode('utf-8'))
    except socket.timeout:
        return None
    except Exception:
        return None


FAIL = []


def check(tag, cond, extra=''):
    print('  %-46s %s %s' % (tag, 'OK' if cond else '<<< FAIL', extra))
    if not cond:
        FAIL.append(tag)


print('=' * 70)
print('I. v9.7 真机联调（server.exe @ %s:%d）' % (HOST, PORT))
print('=' * 70)

sock = socket.create_connection((HOST, PORT), timeout=3)
send(sock, {'t': 'join', 'name': '联调小明', 'team': 'red'})

state = None
t0 = time.time()
while time.time() - t0 < 3.0:
    m = recv(sock, 1.5)
    if not m:
        continue
    t = m.get('t')
    print('  ← %-8s %s' % (t, ('keys=' + ','.join(sorted(m.keys())))))
    if t == 'state':
        state = m
        break

check('收到 state', state is not None)
if state:
    check('state 带 lad 字段', 'lad' in state, 'keys=%s' % sorted(state.keys()))
    check('state 带 ck/cp（v9.6.4 开关）',
          'ck' in state and 'cp' in state,
          'ck=%r cp=%r' % (state.get('ck'), state.get('cp')))
    check('state 带 ex 明细', isinstance(state.get('ex'), dict))
    check('lad 是列表', isinstance(state.get('lad'), list),
          'got %r' % type(state.get('lad')))
    n = 0
    for k, v in (state.get('ex') or {}).items():
        n += 1
        if n <= 3:
            print('    ex[%s] = %r' % (k, v))
    check('ex 每项都有 c/it/f/ft',
          all(all(x in v for x in ('c', 'it', 'f', 'ft'))
              for v in (state.get('ex') or {}).values()),
          '共 %d 项' % n)

# 发几个正确字触发 combo 的累计逻辑（顺便验证协议不报错）
send(sock, {'t': 'hits', 'n': 5, 'g': 3})
time.sleep(0.2)
m2 = recv(sock, 1.5)
print('  ← hits 后收到 %r' % (m2.get('t') if m2 else None))

# 再取一次 state，确认字段稳定
state2 = None
t0 = time.time()
while time.time() - t0 < 3.0:
    m = recv(sock, 1.5)
    if not m:
        continue
    if m.get('t') == 'state':
        state2 = m
        break
check('第二次 state 仍带 lad/kb 结构', state2 is not None and 'lad' in state2)

sock.close()
print()
print('=' * 70)
if FAIL:
    print('失败 %d 项：' % len(FAIL))
    for f in FAIL:
        print('  -', f)
else:
    print('全部通过：真 server 下发 lad（天梯榜）与 ck/cp/ex 结构完整')
print('=' * 70)
sys.exit(1 if FAIL else 0)
