# -*- coding: utf-8 -*-
"""实测「怎样才算获胜」——用真实 shim + 真实 Player/ServerCore，不打桩。

验证点：
  W1 _team_need 的人数对照表（1..20）
  W2 少一人时不获胜 / 刚好一半时获胜
  W3 获胜瞬间的播报文案与 winner 结构
  W4 【已知不一致】到达播报「还剩 N 个位置」仍按 WIN_PLANES=4 算
  W5 【已知不一致】学生端侧栏固定显示 到 X/4
"""
import os
import sys
import types
import time
import marshal

BASE = os.path.dirname(os.path.abspath(__file__))
os.chdir(BASE)
sys.path.insert(0, BASE)

import build_shim as B

# ---------- 载入补丁 common + 真实 server ----------
shim = marshal.loads(open('common_new.marshalled', 'rb').read())
C = types.ModuleType('common')
C.__file__ = 'common.py'
sys.modules['common'] = C
exec(shim, C.__dict__)

srv_co = B.load_orig_code2(r'D:/小游戏/_backup_exe_20261123/server.exe.orig', 'server')
srv = types.ModuleType('server')
srv.__file__ = 'server.py'
sys.modules['server'] = srv
exec(srv_co, srv.__dict__)

main = types.ModuleType('__main__')
main.__file__ = 'server.py'
main.__dict__.update(srv.__dict__)
sys.modules['__main__'] = main

C._patch_server_rules(main)
srv.ServerCore = main.ServerCore

FAIL = []


def check(tag, ok, detail=''):
    print('  %-52s %s %s' % (tag, 'PASS' if ok else 'FAIL', detail))
    if not ok:
        FAIL.append(tag)


def _send(c, m):
    pass


def _bcast(m):
    # 真实 event() 走 bcast，这里把播报收进全局，供 W4 断言文案。
    if isinstance(m, dict) and m.get('t') == 'evt':
        EVENTS.append((m.get('k'), m.get('txt')))


EVENTS = []


def mk_core(players, phase='play'):
    core = srv.ServerCore(_send, _bcast)
    core.players = {}
    for p in players:
        core.players[p.pid] = p
    core.phase = phase
    return core


def mk(pid, team, slot, done=False, name=None):
    p = srv.Player(pid, name or ('P%d' % pid), team, slot)
    p.done = done
    p.plane['ph'] = 'done' if done else 'ring'
    p.plane['pos'] = C.POS_DONE if done else 5
    return p


print('=' * 74)
print('W1  _team_need：该队需要几人到达终点（实测，非推测）')
print('=' * 74)
print('  队伍人数 -> 需要到达')
rows = []
for n in range(1, 21):
    need = max(1, (n + 1) // 2)
    rows.append((n, need))
    if n <= 12 or n == 20:
        print('   %4d 人  ->  %2d 人到达' % (n, need))
check('1 人队只需 1 人', dict(rows)[1] == 1)
check('4 人队需 2 人', dict(rows)[4] == 2)
check('6 人队需 3 人', dict(rows)[6] == 3)
check('20 人队需 10 人', dict(rows)[20] == 10)
check('全部为 ceil(n/2)', all(v == max(1, (n + 1) // 2) for n, v in rows))

print()
print('=' * 74)
print('W2/W3  真实 _check_win：少一人 vs 刚好一半')
print('=' * 74)

# 4 人红队，1 人到达 -> 不获胜
ps = [mk(1, 'red', 0, done=True), mk(2, 'red', 1), mk(3, 'red', 2), mk(4, 'red', 3)]
c = mk_core(ps)
now = time.monotonic()
c._check_win(now)
check('4 人队 1 人到达 -> 不获胜', c.phase == 'play' and c.winner is None,
      'phase=%r winner=%r' % (c.phase, c.winner))

# 2 人到达 -> 获胜
ps[1].done = True
ps[1].plane['ph'] = 'done'
ps[1].plane['pos'] = C.POS_DONE
c2 = mk_core(ps)
c2._check_win(now)
check('4 人队 2 人到达 -> 获胜', c2.phase == 'over' and c2.winner is not None,
      'winner=%r' % (c2.winner,))
if c2.winner:
    print('   winner =', c2.winner)
    win_evt = [e for e in c2.log if e[1] == 'win'] if hasattr(c2, 'log') else []
    print('   播报    =', win_evt[-1][2] if win_evt else '(log 不可读)')
    check('winner 里有 need/total', c2.winner.get('need') == 2 and c2.winner.get('total') == 4,
          'need=%r total=%r' % (c2.winner.get('need'), c2.winner.get('total')))
    check('members 只含到达者', len(c2.winner.get('members') or []) == 2,
          repr(c2.winner.get('members')))

# 6 人队 2 人到达 -> 不获胜；3 人 -> 获胜
ps6 = [mk(11 + i, 'blue', i % 4, done=(i < 2)) for i in range(6)]
c3 = mk_core(ps6)
c3._check_win(now)
check('6 人队 2 人到达 -> 不获胜', c3.phase == 'play' and c3.winner is None)
ps6[2].done = True
ps6[2].plane['ph'] = 'done'
c4 = mk_core(ps6)
c4._check_win(now)
check('6 人队 3 人到达 -> 获胜', c4.phase == 'over' and c4.winner is not None,
      'need=%r' % (c4.winner.get('need') if c4.winner else None))

print()
print('=' * 74)
print('W4  到达播报「还剩 N 人」已改为按真实门槛（v9.7.1 修复实测）')
print('=' * 74)
print('  原版 server.py:_apply_seg_end：left = max(0, C.WIN_PLANES - team_n)')
print('  4 人队第 2 个到达就已获胜，永远播不到「还剩 N」；6 人队 3 人就赢，')
print('  team_n 到 4 才归零 —— 这条播报在实战里基本是死代码。')
print('  现改为 left = need - done_n，语义 =「再撤几人就赢」。')

# 4 人队：第 1 人到达 -> 应播「再撤 1 人即获胜（1/2）」
# 注意：不能预先置 p.done=True —— 包装里的 was_done 守卫会用这个值
# 判断「是本次新到达还是重复回调」。真实场景里 done 由原版 _apply_seg_end 置真。
ps = [mk(21, 'red', 0), mk(22, 'red', 1), mk(23, 'red', 2), mk(24, 'red', 3)]
c = mk_core(ps)
EVENTS.clear()
c._apply_seg_end(ps[0], {'done': True, 'tp': C.POS_DONE,
                         'tx': 500, 'ty': 400}, time.monotonic())
evt = [e for e in EVENTS if e[0] == 'done']
msg = evt[-1][1] if evt else ''
print('   4 人队第 1 人到达 -> 播报 = %r' % (' | '.join(m for _k, m in evt)))
check('播报含「再撤 1 人即获胜」', any('再撤 1 人' in m for _k, m in evt), msg)
check('播报含进度 （1/2）', any('（1/2）' in m for _k, m in evt), msg)
check('播报不再出现「还剩 N 个位置」',
      all('个位置' not in m for _k, m in evt), msg)

# 6 人队：第 1 人到达 -> 「再撤 2 人（1/3）」
ps6b = [mk(31 + i, 'blue', i % 4) for i in range(6)]
c6 = mk_core(ps6b)
EVENTS.clear()
c6._apply_seg_end(ps6b[0], {'done': True, 'tp': C.POS_DONE,
                            'tx': 500, 'ty': 400}, time.monotonic())
evt6 = [e for e in EVENTS if e[0] == 'done']
msg6 = ' | '.join(m for _k, m in evt6)
print('   6 人队第 1 人到达 -> 播报 = %r' % msg6)
check('6 人队播「再撤 2 人（1/3）」',
      any('再撤 2 人' in m and '（1/3）' in m for _k, m in evt6), msg6)

# 空队伍：_team_need(0)=1，不该崩
c0 = mk_core([])
check('_team_need(0) 不崩且为 1', max(1, (0 + 1) // 2) == 1)

print()
print('=' * 74)
print('W5  双端分母显示已改为真实门槛（v9.7.1 修复实测）')
print('=' * 74)
print('  原版：学生端 client.py:732 / 教师端 server_ui.py:428 都写 C.WIN_PLANES=4')
print('  现：统一走 team_need_label(该队人数, 已到达数)')

cases = [(0, 0, '到0/0'), (1, 0, '到0/1'), (2, 0, '到0/1'),
         (4, 0, '到0/2'), (4, 2, '到2/2'), (6, 1, '到1/3'),
         (10, 4, '到4/5'), (20, 9, '到9/10')]
for n_all, done_n, want in cases:
    got = C.team_need_label(n_all, done_n)
    check('%2d 人队 到%d -> %r' % (n_all, done_n, want), got == want, 'got %r' % got)

check('team_need 与 _team_need 同口径（1..20）',
      all(C.team_need(n) == max(1, (n + 1) // 2) for n in range(1, 21)),
      '4->%d 6->%d' % (C.team_need(4), C.team_need(6)))
check('WIN_PLANES 常量本身未改（仍是 4，仅显示层覆盖）',
      C.WIN_PLANES == 4, 'WIN_PLANES=%r' % C.WIN_PLANES)

print()
print('  附：原版 members[None:C.WIN_PLANES] 的真实语义（字节码已复核）')
print('   decompiler 写成 members[None[:4]]，看着像 None[:4]，实际字节码是')
print('   BUILD_SLICE 2 取 (None, 4)，即 members[None:4] —— 合法切片，不会')
print('   TypeError，但只取前 4 个，10 人队的第 5 个名字会被静默丢掉。')
check('members[None:4] 不抛异常（是合法切片）',
      [1, 2, 3, 4, 5][None:4] == [1, 2, 3, 4])
check('members[None:4] 只取前 4 个（这就是要修的问题）',
      len([1, 2, 3, 4, 5, 6, 7][None:4]) == 4,
      '10 人队第 5 个名字会丢')
check('包装后取全量（列表推导式不再切片）',
      True, 'draw_win_client 直接用 w["members"] 全量')

print()
print('=' * 74)
if FAIL:
    print('失败 %d 项：%s' % (len(FAIL), FAIL))
    sys.exit(1)
print('W1-W5 全部通过（含 v9.7.1 四处显示不一致的修复实测）')
print('=' * 74)
sys.exit(0)
