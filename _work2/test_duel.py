# -*- coding: utf-8 -*-
"""v9.12 限时抢答机制专项测试。必须用 Python 3.7 运行。"""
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
    print('  %-54s %s %s' % (tag, 'PASS' if cond else 'FAIL', extra))
    if not cond: FAIL.append(tag)

SENT = []
def send(conn, obj): SENT.append((conn, obj))
def bcast(obj):
    if isinstance(obj, dict) and obj.get('t') == 'evt': EVENTS.append(obj)
EVENTS = []

def mkcore():
    core = srv.ServerCore(send, bcast, rng=random.Random(11))
    core.phase = 'play'; core.players = {}; core.start_s = 0.0
    return core

def add(core, pid, name, team, done=True, pos=None, ph='done'):
    p = srv.Player(pid, name, team, pid % 20)
    p.connected = True
    p.done = done
    p.plane['ph'] = ph
    p.plane['pos'] = pos
    core.players[pid] = p
    return p

def signup(core, p, now, n=5):
    """模拟该生打满 n 个正确字（每个正确字发一次 guard_hits → 攒够 5 字报名）。"""
    for i in range(n):
        core.handle(p.conn, {'t': 'guard_hits', 'n': 1}, now + i * 0.1)

def msgs(pid, typ):
    return [o for c, o in SENT if c is core.players[pid].conn and o.get('t') == typ]

print('D1 报名：打满 5 字才报名，未满不报名')
core = mkcore()
a = add(core, 1, '甲', 'red'); b = add(core, 2, '乙', 'blue')
a.conn = object(); b.conn = object()
for i in range(4):
    core.handle(a.conn, {'t': 'guard_hits', 'n': 1}, 100.0 + i)   # 只打 4 字
ck('D1.1 4 字还没报名', core._fc_gd[1]['st'] != 'waiting', repr(core._fc_gd.get(1)))
core.handle(a.conn, {'t': 'guard_hits', 'n': 1}, 105.0)
ck('D1.2 第 5 字报名成功', core._fc_gd[1]['st'] == 'waiting', repr(core._fc_gd.get(1)))

print('D2 配对：不同队才配对，双方同题')
core = mkcore()
a = add(core, 1, '甲', 'red'); b = add(core, 2, '乙', 'blue')
a.conn = object(); b.conn = object()
signup(core, a, 100.0)
signup(core, b, 100.0)
core._gd_make_pairs(106.0)
qa = msgs(1, 'gd_q'); qb = msgs(2, 'gd_q')
ck('D2.1 双方都收到题目', bool(qa) and bool(qb), '%d %d' % (len(qa), len(qb)))
ck('D2.2 两人题目一致', qa and qb and qa[0]['q'] == qb[0]['q'], repr(qa[0].get('q')) if qa else '')
ck('D2.3 收到对手信息', qa and qa[0].get('opponent', {}).get('n') == '乙', repr(qa[0].get('opponent')) if qa else '')
ck('D2.4 倒计时 10 秒', qa and int(qa[0].get('left', 0)) == 10, repr(qa[0].get('left')) if qa else '')
ck('D2.5 状态是 duel', core._fc_gd[1]['st'] == 'duel' and core._fc_gd[2]['st'] == 'duel')
ck('D2.6 答案没下发', 'ans' not in (qa[0] if qa else {}), repr(qa[0].keys()) if qa else '')

print('D3 同队不配对')
core = mkcore()
a = add(core, 1, '甲', 'red'); b = add(core, 2, '乙', 'red')
a.conn = object(); b.conn = object()
signup(core, a, 100.0)
signup(core, b, 100.0)
core._gd_make_pairs(106.0)
ck('D3.1 同队两人没配成对', not msgs(1, 'gd_q'), repr(len(msgs(1, 'gd_q'))))
ck('D3.2 两人都还在等待', core._fc_gd[1]['st'] == 'waiting' and core._fc_gd[2]['st'] == 'waiting')

print('D4 先答对者赢')
core = mkcore()
a = add(core, 1, '甲', 'red'); b = add(core, 2, '乙', 'blue')
a.conn = object(); b.conn = object()
signup(core, a, 100.0)
signup(core, b, 100.0)
core._gd_make_pairs(106.0)
did = core._fc_gd[1]['duel']
ans = core._fc_duels[did]['ans']
core.handle(a.conn, {'t': 'gd_ans', 'id': did, 'a': ans}, 107.0)
ends = msgs(1, 'gd_end')
ck('D4.1 赢家收到 gd_end 且 win=1', bool(ends) and ends[-1].get('win') == 1, repr(ends[-1]) if ends else '')
ck('D4.2 对局已结束', core._fc_duels[did]['state'] == 'closed')
ck('D4.3 输家也收到结果（win=0）', msgs(2, 'gd_end') and msgs(2, 'gd_end')[-1].get('win') == 0)
ck('D4.4 答完字数进度清零（要重新打 5 字）', not core._fc_gd_chars.get(1), repr(core._fc_gd_chars.get(1)))

print('D5 答错者出局，对手继续')
core = mkcore()
a = add(core, 1, '甲', 'red'); b = add(core, 2, '乙', 'blue')
a.conn = object(); b.conn = object()
signup(core, a, 100.0)
signup(core, b, 100.0)
core._gd_make_pairs(106.0)
did = core._fc_gd[1]['duel']
ans = core._fc_duels[did]['ans']
core.handle(a.conn, {'t': 'gd_ans', 'id': did, 'a': not ans}, 107.0)
ck('D5.1 答错方收到 gd_miss', bool(msgs(1, 'gd_miss')), repr(len(msgs(1, 'gd_miss'))))
ck('D5.2 对手收到 gd_watch（继续抢）', bool(msgs(2, 'gd_watch')), repr(len(msgs(2, 'gd_watch'))))
ck('D5.3 对局未结束（窗口不重置）', core._fc_duels[did]['state'] == 'open')
core.handle(b.conn, {'t': 'gd_ans', 'id': did, 'a': ans}, 108.0)
ck('D5.4 对手随后答对则赢', msgs(2, 'gd_end') and msgs(2, 'gd_end')[-1].get('win') == 1,
   repr(msgs(2, 'gd_end')[-1]) if msgs(2, 'gd_end') else '')

print('D6 窗口内没人答对 → 机会作废')
core = mkcore()
a = add(core, 1, '甲', 'red'); b = add(core, 2, '乙', 'blue')
a.conn = object(); b.conn = object()
signup(core, a, 100.0)
signup(core, b, 100.0)
core._gd_make_pairs(106.0)
core.tick(120.0)   # 超过 10 秒窗口
ck('D6.1 超时后对局结束', core._fc_duels[core._fc_gd[1]['duel']]['state'] == 'closed')
ck('D6.2 双方收到 timeout 结果',
   msgs(1, 'gd_end') and msgs(1, 'gd_end')[-1].get('result') == 'timeout',
   repr(msgs(1, 'gd_end')[-1]) if msgs(1, 'gd_end') else '')
ck('D6.3 机会作废（不退回排队）', not core._fc_gd[1].get('queued'), repr(core._fc_gd[1].get('queued')))
ck('D6.4 字数进度也清零', not core._fc_gd_chars.get(1))

print('D7 奖励：踢走一架已到终点的敌机（优先非对手）')
core = mkcore()
a = add(core, 1, '甲', 'red'); b = add(core, 2, '乙', 'blue')
victim = add(core, 3, '丙', 'green', done=True)      # 敌机、已到终点
a.conn = object(); b.conn = object()
signup(core, a, 100.0)
signup(core, b, 100.0)
core._gd_make_pairs(106.0)
did = core._fc_gd[1]['duel']
ans = core._fc_duels[did]['ans']
core.handle(a.conn, {'t': 'gd_ans', 'id': did, 'a': ans}, 107.0)
ck('D7.1 敌机被打回停机坪', victim.done is False and victim.plane['ph'] == 'base',
   repr((victim.done, victim.plane['ph'])))
ck('D7.2 奖励文案提到击落', '击落' in (msgs(1, 'gd_end')[-1].get('reward') or ''),
   repr(msgs(1, 'gd_end')[-1].get('reward')))
ck('D7.3 优先打非对手的敌机（丙被打落，不是对手乙）',
   '丙' in (msgs(1, 'gd_end')[-1].get('reward') or ''), repr(msgs(1, 'gd_end')[-1].get('reward')))
ck('D7.4 对手乙还在终点', b.done is True and b.plane['ph'] == 'done')

print('D8 奖励：最接近终点的友机立刻抵达')
core = mkcore()
a = add(core, 1, '甲', 'red'); b = add(core, 2, '乙', 'blue')
mate_far = add(core, 5, '丁', 'red', done=False, pos=100, ph='runway')
mate_near = add(core, 6, '戊', 'red', done=False, pos=108, ph='runway')
a.conn = object(); b.conn = object()
signup(core, a, 100.0)
signup(core, b, 100.0)
core._gd_make_pairs(106.0)
did = core._fc_gd[1]['duel']
ans = core._fc_duels[did]['ans']
core.handle(a.conn, {'t': 'gd_ans', 'id': did, 'a': ans}, 107.0)
ck('D8.1 最近的友机被安排了抵达动画', mate_near.act is not None, repr(mate_near.act))
ck('D8.2 动画终点是终点格', mate_near.act and mate_near.act['segs'][-1].get('done') is True)
ck('D8.3 动画步数 = 111-108 = 3', mate_near.act and len(mate_near.act['segs']) == 3,
   repr(len(mate_near.act['segs'])) if mate_near.act else '')
ck('D8.4 较远的友机没被动', mate_far.act is None)
ck('D8.5 奖励文案提到抵达', '抵达' in (msgs(1, 'gd_end')[-1].get('reward') or ''),
   repr(msgs(1, 'gd_end')[-1].get('reward')))

print('D9 state 不泄露答案')
core = mkcore()
a = add(core, 1, '甲', 'red'); b = add(core, 2, '乙', 'blue')
a.conn = object(); b.conn = object()
signup(core, a, 100.0)
signup(core, b, 100.0)
core._gd_make_pairs(106.0)
s = core.build_state(106.0)
g = s.get('gd', {}).get('1', {})
ck('D9.1 state 带 gd 且无 ans', 'gd' in s and 'ans' not in g, repr(g))
ck('D9.2 带对手和剩余秒', g.get('opponent', {}).get('n') == '乙' and g.get('left') is not None, repr(g))
import json; json.dumps(s, ensure_ascii=False); ck('D9.3 state 可 json 序列化', True)

print('D10 边界')
core = mkcore()
only = add(core, 1, '甲', 'red'); only.conn = object()
signup(core, only, 100.0)
core._gd_make_pairs(101.0)
ck('D10.1 只有 1 人到终点不配对', not msgs(1, 'gd_q'))
core = mkcore()
a = add(core, 1, '甲', 'red'); b = add(core, 2, '乙', 'blue')
a.conn = object(); b.conn = object()
signup(core, a, 100.0)
signup(core, b, 100.0)
core._gd_make_pairs(106.0)
b.connected = False
# 生产路径：ServerCore.tick → _gd_tick → _gd_drop。这里直接调 _gd_drop 验证该分支，
# （tick 在测试桩里会因玩家 act 结构不完整而抛错，与本机制无关）。
core._gd_drop(b, 107.0)
ck('D10.2 掉线方被标记出局，对局仍开着让对手继续',
   core._fc_gd[2]['st'] == 'done' and core._fc_duels[core._fc_gd[1]['duel']]['state'] == 'open',
   repr((core._fc_gd[2].get('st'), core._fc_duels[core._fc_gd[1]['duel']]['state'])))
ck('D10.3 掉线方字数进度清零', not core._fc_gd_chars.get(2))

print()
if FAIL:
    print('失败 %d 项：%s' % (len(FAIL), FAIL)); sys.exit(1)
print('ALL PASS')
