# -*- coding: utf-8 -*-
"""v9.7.1 部署闭环验证：直接从【已部署的 server.exe / client.exe】里提取
common 模块，跑本轮四处修改的断言。

与 test_win_rule.py 的区别：
  test_win_rule.py  验证的是 common_new.marshalled（构建产物）
  本脚本            验证的是 PYZ-00.pyz 里真实嵌进去的那份（部署产物）
两者必须一致，否则说明 patch_v2.py 打进去的不是最新 shim。
"""
import os
import sys
import types
import time
import marshal
import struct

os.environ.setdefault('SDL_VIDEODRIVER', 'dummy')
BASE = os.path.dirname(os.path.abspath(__file__))
os.chdir(BASE)
sys.path.insert(0, BASE)

import build_shim as B

FAIL = []


def check(tag, ok, detail=''):
    print('  %-54s %s %s' % (tag, 'PASS' if ok else 'FAIL', detail))
    if not ok:
        FAIL.append(tag)


def load_common_from(path):
    co = B.load_orig_code2(path, 'common')
    m = types.ModuleType('common_%s' % os.path.basename(os.path.dirname(path)))
    m.__file__ = 'common.py'
    exec(co, m.__dict__)
    return m, co


print('=' * 76)
print('P1  从两端已部署 exe 提取 common（不是构建产物）')
print('=' * 76)

shim_raw = open('common_new.marshalled', 'rb').read()
shim_co = marshal.loads(shim_raw)

srv_m, srv_co = load_common_from(r'D:/小游戏/server/server.exe')
cli_m, cli_co = load_common_from(r'D:/小游戏/client/client.exe')

print('  构建产物 : %d B   nested=%d' % (
    len(shim_raw), len([c for c in shim_co.co_consts if isinstance(c, types.CodeType)])))
print('  server.exe: %s' % ('一致' if srv_co == shim_co else '不一致'))
print('  client.exe: %s' % ('一致' if cli_co == shim_co else '不一致'))
check('server.exe 里的 common 与构建产物逐字节一致', srv_co == shim_co)
check('client.exe 里的 common 与构建产物逐字节一致', cli_co == shim_co)

print()
print('=' * 76)
print('P2  部署产物里的新符号齐全')
print('=' * 76)
for nm in ('team_need', 'team_need_label', '_wrap_text',
           '_draw_teacher_teams', '_draw_teacher_ladder',
           '_fc_teacher_ui_hook', '_draw_kill_ladder'):
    ok_s = nm in srv_m.__dict__
    ok_c = nm in cli_m.__dict__
    check('%s 双端都存在' % nm, ok_s and ok_c, 'server=%s client=%s' % (ok_s, ok_c))

print()
print('=' * 76)
print('P3  部署产物里的 team_need / team_need_label 行为正确')
print('=' * 76)
cases = [(0, 0, '到0/0'), (1, 0, '到0/1'), (4, 2, '到2/2'),
         (6, 1, '到1/3'), (10, 4, '到4/5'), (20, 9, '到9/10')]
for n_all, done_n, want in cases:
    got_s = srv_m.team_need_label(n_all, done_n)
    got_c = cli_m.team_need_label(n_all, done_n)
    check('%2d人 到%d -> %r 双端一致' % (n_all, done_n, want),
          got_s == want and got_c == want, 'server=%r client=%r' % (got_s, got_c))

check('team_need 全区间为 ceil(n/2)（双端同口径）',
      all(srv_m.team_need(n) == max(1, (n + 1) // 2) for n in range(1, 21))
      and all(cli_m.team_need(n) == max(1, (n + 1) // 2) for n in range(1, 21)))

print()
print('=' * 76)
print('P4  部署产物里 _apply_seg_end 已包装（新文案真的会播）')
print('=' * 76)

srv_co_code = B.load_orig_code2(r'D:/小游戏/server/server.exe', 'server')
srv = types.ModuleType('server')
srv.__file__ = 'server.py'
srv.__name__ = 'server'
sys.modules['server'] = srv
sys.modules['common'] = srv_m
exec(srv_co_code, srv.__dict__)

main = types.ModuleType('__main__')
main.__file__ = 'server.py'
main.__dict__.update(srv.__dict__)
sys.modules['__main__'] = main

srv_m._patch_server_rules(main)

EVENTS = []


def _send(c, m):
    pass


def _bcast(m):
    if isinstance(m, dict) and m.get('t') == 'evt':
        EVENTS.append((m.get('k'), m.get('txt')))


core = main.ServerCore(_send, _bcast)
core.players = {}
ps = []
for i, pid in enumerate([41, 42, 43, 44]):
    p = main.Player(pid, 'P%d' % pid, 'red', i)
    p.done = False
    p.plane['ph'] = 'ring'
    p.plane['pos'] = 5
    core.players[pid] = p
    ps.append(p)
core.phase = 'play'

EVENTS.clear()
core._apply_seg_end(ps[0], {'done': True, 'tp': srv_m.POS_DONE,
                            'tx': 500, 'ty': 400}, time.monotonic())
evt = [e for e in EVENTS if e[0] == 'done']
txt = ' | '.join(m for _k, m in evt)
print('  4 人队第 1 人到达，实际播报 = %r' % txt)
check('播「再撤 1 人即获胜（1/2）」',
      any('再撤 1 人' in m and '（1/2）' in m for _k, m in evt), txt)
check('原版「还剩 N 个位置」已被吞掉',
      all('个位置' not in m for _k, m in evt), txt)
check('只播一条（没有重复刷屏）', len(evt) == 1, '共 %d 条' % len(evt))

# 6 人队
core6 = main.ServerCore(_send, _bcast)
core6.players = {}
ps6 = []
for i, pid in enumerate([51 + i for i in range(6)]):
    p = main.Player(pid, 'B%d' % pid, 'blue', i % 4)
    p.done = False
    p.plane['ph'] = 'ring'
    p.plane['pos'] = 5
    core6.players[pid] = p
    ps6.append(p)
core6.phase = 'play'
EVENTS.clear()
core6._apply_seg_end(ps6[0], {'done': True, 'tp': srv_m.POS_DONE,
                              'tx': 500, 'ty': 400}, time.monotonic())
evt6 = [e for e in EVENTS if e[0] == 'done']
txt6 = ' | '.join(m for _k, m in evt6)
print('  6 人队第 1 人到达，实际播报 = %r' % txt6)
check('播「再撤 2 人即获胜（1/3）」',
      any('再撤 2 人' in m and '（1/3）' in m for _k, m in evt6), txt6)

print()
print('=' * 76)
print('P5  包装后 event 已恢复为类方法（没有把实例属性漏下去）')
print('=' * 76)
check('core.event 不在 __dict__（已 del，回落类方法）',
      'event' not in core.__dict__, 'keys=%s' % sorted(core.__dict__.keys())[:6])
check('调用后 event 仍是可调用的类方法',
      callable(core.event), repr(core.event)[:60])

print()
print('=' * 76)
if FAIL:
    print('失败 %d 项：' % len(FAIL))
    for f in FAIL:
        print('  -', f)
    sys.exit(1)
print('全部通过：部署产物 = 构建产物，四处修改在真 exe 里生效')
print('=' * 76)
sys.exit(0)
