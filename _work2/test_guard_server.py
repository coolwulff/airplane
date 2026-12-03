# -*- coding: utf-8 -*-
"""守护机制服务端专项测试（v9.12：到达后每累计 5 字报名，两两配对抢答）。

**注意**：v9.12 起不再是「个人答题」——打满 5 字只是【报名】，
题目要等配对（不同队两人）后才发出，而且由 tick 驱动配对。
本测试只覆盖服务端的报名/配对契约；抢答胜负与奖励见 test_duel.py。
不访问网络，强制 AI 回退题库。必须用 Python 3.7 运行。
"""
import os, sys, types, marshal, random, json
os.environ['SDL_VIDEODRIVER'] = 'dummy'
BASE = r'D:/小游戏/_work2'; os.chdir(BASE); sys.path.insert(0, BASE)
import build_shim as B
shim = marshal.loads(open('common_new.marshalled','rb').read())
C = types.ModuleType('common'); C.__file__='common.py'; sys.modules['common']=C; exec(shim,C.__dict__)
co = B.load_orig_code2(r'D:/小游戏/_backup_exe_20261123/server.exe.orig','server')
srv = types.ModuleType('server'); srv.__file__='server.py'; sys.modules['server']=srv; exec(co,srv.__dict__)
main = types.ModuleType('__main__'); main.__file__='server.py'; main.__dict__.update(srv.__dict__); sys.modules['__main__']=main
C._patch_server_rules(main); srv.ServerCore=main.ServerCore
C._gd_ai_request = lambda self, token: False      # 强制走内置题库，AI 宽限时间不参与
EVENTS=[]; SENT=[]
def send(conn, obj): SENT.append((conn,obj))
def bcast(obj):
    if isinstance(obj,dict) and obj.get('t')=='evt': EVENTS.append(obj)
core=srv.ServerCore(send,bcast,rng=random.Random(7)); core.phase='play'; core.players={}
red=srv.Player(1,'甲','red',0); blue=srv.Player(2,'乙','blue',0)
red.conn=object(); blue.conn=object(); red.connected=blue.connected=True
red.done=True; red.plane['ph']='done'; blue.done=True; blue.plane['ph']='done'
core.players={1:red,2:blue}; now=100.0
FAIL=[]
def ck(label, cond, detail=''):
    print('%s %s %s' % (label, 'PASS' if cond else 'FAIL', detail))
    if not cond: FAIL.append(label)
def hits(p, n, t):                      # 逐字上报，每次间隔 0.05s
    for i in range(n): core.handle(p.conn, {'t':'guard_hits','n':1}, t + i*0.05)
def last(p, typ):                       # p 最近收到的 typ 消息
    for c,o in reversed(SENT):
        if c is p.conn and o.get('t')==typ: return o
    return None

def arrive(p, t):                       # 到达终点（原版 _apply_seg_end 的 done 分支收尾）
    p.done=True; p.plane['ph']='done'; core.tick(t)

print('G1 到达不再自动出题')
arrive(red, now); core.tick(now+0.02)
ck('G1.1 到达后未收到 gd_q', last(red,'gd_q') is None and core._fc_gd[1]['st']=='idle', repr(core._fc_gd[1]))

print('G2 每 5 个正确字报名一次（累计，打错不清零）')
hits(red,4,now+1); ck('G2.1 4 字不报名', last(red,'gd_q') is None, 'chars=%r' % core._fc_gd_chars.get(1))
hits(red,1,now+2)
ck('G2.2 第 5 字报名（题目要等配对才发）', core._fc_gd[1]['st']=='waiting', repr(core._fc_gd[1]))
ck('G2.3 余数清零', core._fc_gd_chars.get(1)==0)

print('G3 配对后双方同题')
hits(blue,5,now+3); core.tick(now+3.5); core.tick(now+3.52)
qa, qb = last(red,'gd_q'), last(blue,'gd_q')
ck('G3.1 双方都收到题目', qa is not None and qb is not None)
ck('G3.2 两人同题', qa and qb and qa.get('q')==qb.get('q'))
ck('G3.3 状态变成 duel', core._fc_gd[1]['st']=='duel' and core._fc_gd[2]['st']=='duel')
ck('G3.4 倒计时 10 秒', qa and int(qa.get('left',0))==10, repr(qa and qa.get('left')))
ck('G3.5 答案不下发', qa and 'ans' not in qa, repr(sorted(qa.keys())) if qa else '')

print('G4 答错 → 出局，对手继续')
did=core._fc_gd[1]['duel']; ans=core._fc_duels[did]['ans']
core.handle(red.conn, {'t':'gd_ans','id':did,'a':not ans}, now+4)
ck('G4.1 答错方收到 gd_miss', last(red,'gd_miss') is not None)
ck('G4.2 对手收到 gd_watch', last(blue,'gd_watch') is not None)
ck('G4.3 对局未结束', core._fc_duels[did]['state']=='open')

print('G5 窗口内没人答对 → 机会作废')
core2 = srv.ServerCore(send, bcast, rng=random.Random(7)); core2.phase='play'; core2.players={}
r1=srv.Player(11,'甲2','red',0); r2=srv.Player(12,'乙2','blue',0)
r1.conn=object(); r2.conn=object(); r1.connected=r2.connected=True
r1.done=True; r1.plane['ph']='done'; r2.done=True; r2.plane['ph']='done'
core2.players={11:r1,12:r2}
for i in range(5): core2.handle(r1.conn, {'t':'guard_hits','n':1}, 200.0+i*0.1)
for i in range(5): core2.handle(r2.conn, {'t':'guard_hits','n':1}, 200.0+i*0.1)
core2.tick(201.0)
did2=core2._fc_gd[11]['duel']
core2.tick(215.0)
ck('G5.1 超时后对局结束', core2._fc_duels[did2]['state']=='closed')
ck('G5.2 机会作废（不退回排队）', not core2._fc_gd[11].get('queued'), repr(core2._fc_gd[11].get('queued')))

print('G6 不在终点：进度与排队作废')
red.done=False; red.plane['ph']='base'; core.tick(now+5); core.tick(now+5.02)
ck('G6.1 离开终点后进度清空', not core._fc_gd_chars.get(1), repr(core._fc_gd_chars))
hits(red,5,now+6); ck('G6.2 不在终点打字不计守护', not core._fc_gd_chars.get(1))
core.handle(red.conn, {'t':'hits','n':5}, now+7); ck('G6.3 普通 hits 不抛异常', True)

print('G7 重新到达从 0 起算；对局结束不再出题')
red.done=True; red.plane['ph']='done'; arrive(red, now+8)
hits(red,5,now+9); ck('G7.1 重新到达后 5 字报名', core._fc_gd[1]['st']=='waiting', repr(core._fc_gd[1].get('st')))
core.phase='over'; core.tick(now+10); core.tick(now+10.02)
ck('G7.2 对局结束守护窗关闭', core._fc_gd[1]['st'] in ('idle','done'), repr(core._fc_gd[1].get('st')))
core.phase='play'
core.reset_round(); ck('G7.3 重开后守护状态清空', not core._fc_gd and not core._fc_gd_chars, repr(core._fc_gd))

print('G8 state 不泄露答案')
core.players={1:red,2:blue}; red.done=True; red.plane['ph']='done'
arrive(red, now+20); hits(red,5,now+21); core.tick(now+21.5); core.tick(now+21.52)
s=core.build_state(now+21.6); g=s.get('gd',{}).get('1',{})
ck('G8.1 带 gd 且不含答案', 'gd' in s and 'a' not in g and 'ans' not in g, repr(g))
ck('G8.2 state 可 json 序列化', bool(json.dumps(s, ensure_ascii=False)))

print()
if FAIL:
    print('失败 %d 项：%s' % (len(FAIL), FAIL)); sys.exit(1)
print('ALL PASS')
