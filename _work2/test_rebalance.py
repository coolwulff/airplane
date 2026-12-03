# -*- coding: utf-8 -*-
"""v9.11 重开一轮按击落数均衡分队专项测试。必须用 Python 3.7 运行。"""
import os, sys, types, marshal, random
os.environ['SDL_VIDEODRIVER'] = 'dummy'
BASE = r'D:/小游戏/_work2'; os.chdir(BASE); sys.path.insert(0, BASE)
import build_shim as B
shim = marshal.loads(open('common_new.marshalled', 'rb').read())
C = types.ModuleType('common'); C.__file__ = 'common.py'; sys.modules['common'] = C; exec(shim, C.__dict__)
co = B.load_orig_code2(r'D:/小游戏/_backup_exe_20261123/server.exe.orig', 'server')
srv = types.ModuleType('server'); srv.__file__ = 'server.py'; sys.modules['server'] = srv; exec(co, srv.__dict__)
main = types.ModuleType('__main__'); main.__file__ = 'server.py'; main.__dict__.update(srv.__dict__); sys.modules['__main__'] = main
C._patch_server_rules(main); srv.ServerCore = main.ServerCore

FAIL = []
def ck(tag, cond, extra=''):
    print('  %-56s %s %s' % (tag, 'PASS' if cond else 'FAIL', extra))
    if not cond: FAIL.append(tag)

TEAMS = ['red', 'green', 'yellow', 'blue']

def build(kills_spec):
    """kills_spec: [(pid, team, kills), ...]"""
    core = srv.ServerCore(lambda *a: None, lambda *a: None, rng=random.Random(5))
    core.phase = 'play'; core.players = {}; core.start_s = 0.0
    for pid, team, k in kills_spec:
        p = srv.Player(pid, 'P%d' % pid, team, 0)
        p.connected = True
        core.players[pid] = p
        core._fc_kills[pid] = k
    return core

def loads(core):
    out = dict((t, 0) for t in TEAMS)
    for p in core.players.values():
        out[p.team] = out.get(p.team, 0) + core._fc_kill_count(p)
    return out


def teams_of(core):
    return dict((p.pid, p.team) for p in core.players.values())

print('R1 均衡：击落集中在一队时，重新分队后人数均衡、击落多的人被拆开')
# 8 人：甲队有击落王（10 杀），其余 7 人 0 杀
core = build([(1, 'red', 10)] + [(i, 'red' if i < 4 else 'blue', 0) for i in range(2, 9)])
before = loads(core)
ck('R1.1 分队前负载不均', before['red'] == 10 and before['blue'] == 0, repr(before))
core._fc_rebalance_teams()
after = loads(core)
cnt = dict((t, 0) for t in TEAMS)
for p in core.players.values(): cnt[p.team] += 1
ck('R1.2 分队后人数均衡（每队 2 人）', sorted(cnt.values()) == [2, 2, 2, 2], repr(cnt))
ck('R1.3 四队都有人', all(v >= 1 for v in cnt.values()), repr(cnt))
ck('R1.4 击落王与弱手同队（强弱搭配，不独占优势）',
   len([q for q in core.players.values()
        if q.team == core.players[1].team and core._fc_kill_count(q) == 0]) >= 1,
   repr(teams_of(core)))

print('R1b 强弱搭配：8 人里 4 人各 4 杀、4 人 0 杀 → 各队击落总量应相同')
core = build([(i, 'red' if i <= 4 else 'blue', 4 if i <= 4 else 0) for i in range(1, 9)])
core._fc_rebalance_teams()
after = loads(core)
ck('R1b.1 各队击落总量相同（都是 4）', sorted(after.values()) == [4, 4, 4, 4], repr(after))
cnt = dict((t, 0) for t in TEAMS)
for p in core.players.values(): cnt[p.team] += 1
ck('R1b.2 各队人数相同（都是 2 人）', sorted(cnt.values()) == [2, 2, 2, 2], repr(cnt))

print('R2 人数量大致均衡')
core = build([(i, 'red' if i <= 5 else 'blue', 0) for i in range(1, 9)])
core._fc_rebalance_teams()
cnt = dict((t, 0) for t in TEAMS)
for p in core.players.values(): cnt[p.team] += 1
ck('R2.1 8 人分到 4 队，每队 2 人', sorted(cnt.values()) == [2, 2, 2, 2], repr(cnt))

print('R3 slot 不重号、坐标跟着换')
core = build([(i, 'red' if i <= 5 else 'blue', 0) for i in range(1, 9)])
core._fc_rebalance_teams()
ok_slot = True
for t in TEAMS:
    slots = sorted(p.slot for p in core.players.values() if p.team == t)
    if slots != list(range(len(slots))):
        ok_slot = False
ck('R3.1 每队 slot 从 0 连续不重号', ok_slot)
p0 = core.players[1]
ck('R3.2 停机坪坐标与新队槽位一致',
   (p0.plane['x'], p0.plane['y']) == C.BASE_SLOT_POS[p0.team][p0.slot],
   '%r vs %r' % ((p0.plane['x'], p0.plane['y']), C.BASE_SLOT_POS[p0.team][p0.slot]))

print('R4 确定性：同样输入两次结果一致')
def teams_of(core):
    return dict((p.pid, p.team) for p in core.players.values())
c1 = build([(i, 'red' if i <= 5 else 'blue', i % 3) for i in range(1, 9)])
c1._fc_rebalance_teams()
c2 = build([(i, 'red' if i <= 5 else 'blue', i % 3) for i in range(1, 9)])
c2._fc_rebalance_teams()
ck('R4.1 两次分队结果一致', teams_of(c1) == teams_of(c2), '%r vs %r' % (teams_of(c1), teams_of(c2)))

print('R5 边界：人少 / 只有一队 / 全离线')
core = build([(1, 'red', 0)])
ck('R5.1 只有 1 人不分队', core._fc_rebalance_teams() is False)
core = build([(1, 'red', 0), (2, 'red', 0)])
core._fc_rebalance_teams()
ck('R5.2 两人原本同队 → 分到不同队',
   core.players[1].team != core.players[2].team,
   repr(teams_of(core)))
core = build([(i, 'red', 0) for i in range(1, 5)])
ck('R5.3 reset_round 不崩', core.reset_round() is None or True)

print('R6 reset_round 会自动触发重新分队（并清掉击杀数）')
core = build([(1, 'red', 10)] + [(i, 'red' if i < 4 else 'blue', 0) for i in range(2, 9)])
before = teams_of(core)
core.reset_round()
after_t = teams_of(core)
ck('R6.1 重开后队伍有变化', before != after_t, '%r -> %r' % (before, after_t))
ck('R6.2 重开后击杀数清零', all(core._fc_kill_count(p) == 0 for p in core.players.values()))
ck('R6.3 重开后 slot 仍不重号', all(
    sorted(p.slot for p in core.players.values() if p.team == t) ==
    list(range(len([q for q in core.players.values() if q.team == t]))) for t in TEAMS))

print()
if FAIL:
    print('失败 %d 项：%s' % (len(FAIL), FAIL)); sys.exit(1)
print('ALL PASS')
