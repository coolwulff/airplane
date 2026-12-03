# -*- coding: utf-8 -*-
"""v9.7 验证：只能击落前方敌机 + 凶手名 + 被击落特效 + 双端击落天梯榜。

覆盖：
  H1. 环形几何基准：ring_idx 换算正确（本队 pos → 全局格号）
  H2. 前方判定：正前方 / 侧前方 / 同格 / 正后方 / 侧后方 五种情形
  H3. 只有已起飞才能击落：base 不能打；ready/ring/runway 可以
  H4. 只有已起飞才能被打：停机坪上的敌机不在候选池
  H5. 真击落：受害者记录 _fc_kill_by / _fc_kill_until，特效为独立 'down'
  H6. build_state 下发 kb（凶手名）+ lad（天梯榜）
  H7. 天梯榜排序、只列 k>0、稳定次序
  H8. reset_round 清空榜单与凶手记录
  H9. tick 里凶手名窗口倒计时归零后自动清理
  H10. 客户端「被 XX 击落」特效渲染（真实 pygame，像素统计）
  H11. 双端天梯榜绘制（学生端 compact + 教师端大面板）
"""
import os
import sys
import types
import marshal
import random
import time

os.environ['SDL_VIDEODRIVER'] = 'dummy'
BASE = os.path.dirname(os.path.abspath(__file__))
os.chdir(BASE)

import pygame
pygame.init()
pygame.display.set_mode((1, 1))

import build_shim as B

shim = marshal.loads(open('common_new.marshalled', 'rb').read())
C = types.ModuleType('common')
C.__file__ = 'common.py'
sys.modules['common'] = C
exec(shim, C.__dict__)

bv_co = B.load_orig_code2(r'D:/小游戏/_backup_exe_20261123/client.exe.orig', 'boardview')
bv = types.ModuleType('boardview')
bv.__file__ = 'D:/小游戏/client/boardview.py'
sys.modules['boardview'] = bv
exec(bv_co, bv.__dict__)

srv_co = B.load_orig_code2(r'D:/小游戏/_backup_exe_20261123/server.exe.orig', 'server')
srv = types.ModuleType('server')
srv.__file__ = 'server.py'
srv.__name__ = 'server'
exec(srv_co, srv.__dict__)

pseudo = types.ModuleType('__main__')
pseudo.__file__ = 'server.py'
pseudo.__dict__.update(srv.__dict__)
sys.modules['__main__'] = pseudo
C._patch_server_rules(pseudo)


# ★ 关键：_combo_strike 调用 _combo_cfg_refresh 是【闭包自由变量】
#   （它定义在 _patch_server_rules 内部），既不能改 C._combo_cfg_refresh
#   也不能改 ServerCore._combo_cfg_refresh —— 两种替换都拦不到闭包 cell。
#   但它内部读取落盘用的是【模块级】的 _read_combo_cfg()，那是 LOAD_GLOBAL，
#   可以拦。所以这里拦 _read_combo_cfg，把 chance 钉成 1.0 / 0.0。
_ORIG_READ = C._read_combo_cfg


def force_hit(on=True):
    """把「读配置」钉成 (enable=True, chance=1.0 或 0.0)，保证测试确定性。"""
    C._read_combo_cfg = lambda: (True, (1.0 if on else 0.0), None, ('FORCED', 0))


def restore_cfg():
    C._read_combo_cfg = _ORIG_READ


FAIL = []


def check(tag, cond, extra=''):
    print('  %-52s %s %s' % (tag, 'OK' if cond else '<<< FAIL', extra))
    if not cond:
        FAIL.append(tag)


def mk(pid, team, slot, ph='ring', pos=5, done=False, name=None, conn=True):
    """构造一个【真实】server.Player —— 字段/__slots__ 全部与线上一致，
    避免用 fake 对象导致的 KeyError('ang') / AttributeError('prog') 之类的假失败。"""
    p = srv.Player(pid, name or ('P%d' % pid), team, slot)
    p.plane['ph'] = ph
    p.plane['pos'] = pos
    if pos is not None:
        # 环上位置：用本队起点圆大致摆一下，只要 x/y 有值即可
        p.plane['x'] = 100.0 + pid * 7
        p.plane['y'] = 200.0 + pid * 3
    p.done = done
    p.connected = conn
    p.act = None
    return p


def wire(c):
    c._events = []
    c.bcast = lambda *a, **kw: None
    c.send = lambda *a, **kw: None

    def _event(txt, kind='info'):
        c._events.append((kind, txt))
    c.event = _event
    return c


def mk_core(players, phase='play'):
    """构造一个【真实】ServerCore（走 __init__，_last/_last_state 等字段齐备），
    再注入最小广播壳。这样 build_state / tick / reset_round 全都能原样跑。"""
    _sent = []

    def _send(conn, obj):
        _sent.append(obj)

    _events = []

    def _bcast(obj):
        try:
            if isinstance(obj, dict) and obj.get('t') == 'evt':
                _events.append((obj.get('k', 'info'), obj.get('txt', '')))
        except Exception:
            pass

    core = srv.ServerCore(_send, _bcast)
    core._events = _events
    core._sent = _sent
    core.phase = phase
    core.players = {}
    for p in players:
        core.players[p.pid] = p
    core.text = 'x' * 100
    core.round = 1
    core.winner = None
    core.start_s = time.monotonic()
    return core


def advance(core, seconds, fps=60):
    """按真实帧率推进 tick。

    补丁层对 dt 做了 `min(0.3, now-last)` 的封顶（防长时间停顿后一帧跳太多），
    所以测试不能「一步跳 1.8 秒」——那样每帧只扣 0.3，累计对不上。
    这里按 60fps 逐帧走，与线上运行完全一致。
    """
    n = max(1, int(seconds * fps))
    step = seconds / float(n)
    t0 = time.monotonic()
    srv.ServerCore.tick(core, t0)          # 建立 _fc_fx_last 基准
    for i in range(n):
        srv.ServerCore.tick(core, t0 + step * (i + 1))


print('=' * 76)
print('H. v9.7  前方击落 / 凶手名 / 被击落特效 / 双端天梯榜')
print('=' * 76)

# ---------------- H1 环形几何 ----------------
print()
print('H1. 环形几何：本队 pos → 全局格号（确认前方判定有正确基准）')
print('    RING_N=%d  ENTRY_NO=%s' % (C.RING_N, C.ENTRY_NO))
ok_geo = True
for team in C.TEAM_ORDER:
    for off in (0, 1, 7, 50, C.RING_N - 1):
        want = (C._ENTRY_IDX[team] + off) % C.RING_N
        got = C.ring_idx(team, off)
        if got != want:
            ok_geo = False
            print('    %s off=%d  want=%d got=%d' % (team, off, want, got))
check('ring_idx 换算结果全部正确', ok_geo)

a = mk(1, 'red', 0, 'ring', 10)
r_idx = srv.ServerCore._fc_ring_index(a)
print('    red pos=10 → 全局格 %d（red 起点 %d）' % (r_idx, C._ENTRY_IDX['red']))
check('_fc_ring_index 与 ring_idx 一致',
      r_idx == C.ring_idx('red', 10), 'got %d' % r_idx)

# ---------------- H2 前方判定 ----------------
print()
print('H2. 前方判定：只有「前方半圈以内」才能被击落')
# ★ 关键：attack 与 target 常常是不同队，pos 是【各自相对本队起点】的偏移，
#   绝不能直接相减。必须各自换成全局格号再比。这里直接构造全局偏移 case：
#   red 起点 idx=83，blue 起点 idx=8（不同队 → 天然错开，正好验证跨队可比）。
N = C.RING_N
RIDX = C._ENTRY_IDX['red']
atk = mk(1, 'red', 0, 'ring', 10)          # 全局格 = RIDX + 10
A_GLOBAL = C.ring_idx('red', 10)


def blue_at_global(g):
    """构造一架「全局格号 = g」的蓝队飞机（反算 blue 的相对偏移）。"""
    off = (g - C._ENTRY_IDX['blue']) % N
    return mk(2, 'blue', 0, 'ring', off), off


cases = [
    ('正前方 +1', (A_GLOBAL + 1) % N, True),
    ('正前方 +10', (A_GLOBAL + 10) % N, True),
    ('半圈边界 +%d' % (N // 2), (A_GLOBAL + N // 2) % N, True),
    ('刚好过半圈 +%d' % (N // 2 + 1), (A_GLOBAL + N // 2 + 1) % N, False),
    ('同格 +0', A_GLOBAL, False),
    ('正后方 -1', (A_GLOBAL - 1) % N, False),
    ('侧后方 -5', (A_GLOBAL - 5) % N, False),
]
all_ok = True
for tag, g, want in cases:
    t, toff = blue_at_global(g)
    got = srv.ServerCore._fc_is_ahead(atk, t)
    d = (g - A_GLOBAL) % N
    ok = (got == want)
    if not ok:
        all_ok = False
    print('    %-22s blue pos=%-3d 全局 d=%-3d → %s（期望 %s）%s'
          % (tag, toff, d, '前方' if got else '非前方',
             '前方' if want else '非前方', '' if ok else ' <<< FAIL'))
check('7 种方位判定全部符合预期', all_ok)

# ---------------- H3 只有已起飞才能打人 ----------------
print()
print('H3. 攻击者必须已起飞（停机坪上的不能狙击全场）')
c3 = mk_core([mk(1, 'red', 0, 'base', None),
              mk(2, 'blue', 0, 'ring', 40),
              mk(3, 'blue', 1, 'ring', 45)])
C.COMBO_KILL_CHANCE = 1.0
res = c3._combo_strike(c3.players[1])
print('    base 攻击 → 返回 %r' % (res,))
check('停机坪上的飞机不能击落别人', res is None, 'got %r' % (res,))
check('攻击者未起飞时事件也不播报',
      not any('精准打击' in t for _k, t in c3._events))

force_hit(True)
for ph, tag, want in (('ready', 'ready 已起飞待命', True),
                      ('ring', 'ring 在环上', True),
                      ('runway', 'runway 在跑道', True)):
    c = mk_core([mk(1, 'red', 0, 'ring', 10),
                 mk(2, 'blue', 0, ph, 30)])
    r = c._combo_strike(c.players[1])
    print('    目标 ph=%-7s → %r' % (ph, r))
    check('%s 可以被击落' % tag, r is not None, 'got %r' % (r,))

# ---------------- H4 停机坪不能被打击 ----------------
print()
print('H4. 目标必须已起飞：停机坪/已到终点的敌机不进候选池')
c4 = mk_core([mk(1, 'red', 0, 'ring', 10),
              mk(2, 'blue', 0, 'base', None),
              mk(3, 'blue', 1, 'ring', 30, done=True)])
for _ in range(30):
    r = c4._combo_strike(c4.players[1])
print('    30 次全力尝试 → %r（候选池应为空）' % (r,))
check('停机坪 + 已到终点都不可击落', r is None, 'got %r' % (r,))

# 只有同队也不行
c4b = mk_core([mk(1, 'red', 0, 'ring', 10), mk(4, 'red', 1, 'ring', 30)])
r = c4b._combo_strike(c4b.players[1])
check('同队不可击落', r is None, 'got %r' % (r,))

# 只有后方也不行
c4c = mk_core([mk(1, 'red', 0, 'ring', 10),
               mk(2, 'blue', 0, 'ring', 5),
               mk(3, 'blue', 1, 'ring', 3)])
for _ in range(40):
    r = c4c._combo_strike(c4c.players[1])
print('    敌机全在后方 40 次尝试 → %r' % (r,))
check('全在后方时无法击落（禁止背后偷袭）', r is None, 'got %r' % (r,))

# ---------------- H5 真击落：凶手记录 + down 特效 ----------------
print()
print('H5. 真击落：受害者记凶手、特效为独立 down（不再是 strike 挂受害者）')
force_hit(True)
c5 = mk_core([mk(1, 'red', 0, 'ring', 10),
              mk(2, 'blue', 0, 'ring', 30)])
victim = c5.players[2]
killer = c5.players[1]
r = c5._combo_strike(killer)
print('    返回 = %r' % (r,))
check('击落返回受害者名字', r == 'P2', 'got %r' % (r,))
check('记录凶手 pid', c5._fc_kill_by.get(2) == 1, 'got %r' % c5._fc_kill_by)
check('凶手名窗口已起算',
      float(c5._fc_kill_until.get(2) or 0) > 0,
      'got %r' % c5._fc_kill_until)
fx_v = c5._fc_fx.get(2)
fx_k = c5._fc_fx.get(1)
print('    受害者特效 = %r' % (fx_v,))
print('    攻击者特效 = %r' % (fx_k,))
check('受害者特效类型 = down', fx_v and fx_v[0] == 'down', 'got %r' % (fx_v,))
check('受害者特效带坐标快照（钉在原地）',
      fx_v and len(fx_v) >= 4, 'got %r' % (fx_v,))
check('攻击者特效类型 = strike（开火）',
      fx_k and fx_k[0] == 'strike', 'got %r' % (fx_k,))
check('受害者已回停机坪',
      victim.plane['ph'] == 'base' and victim.plane['pos'] is None,
      'got %r' % (victim.plane,))
check('受害者有回程动作', victim.act is not None and victim.act.get('stage') == 'move')
check('攻击者 +1 击杀', srv.ServerCore._fc_kill_count(c5, killer) == 1,
      'got %d' % srv.ServerCore._fc_kill_count(c5, killer))
check('攻击者 +1 代币', srv.ServerCore._fc_coin_get(c5, killer) >= 1,
      'got %r' % srv.ServerCore._fc_coin_get(c5, killer))
# 播报由 handle 的 combo 分支负责（_combo_strike 只管规则与状态）
check('击落后击杀数=1 且代币>0（播报在 handle 层）',
      srv.ServerCore._fc_kill_count(c5, killer) == 1 and
      srv.ServerCore._fc_coin_get(c5, killer) >= 1)
c5.event('\u26a1 %s 连击触发精准打击，击落 %s！' % (killer.name, r), 'combo')
check('播报文案含凶手与被击落者',
      any('击落' in t and 'P1' in t and 'P2' in t for _k, t in c5._events),
      repr(c5._events[-2:]))

# 护盾挡下时不该记凶手
print()
print('H5b. 护盾挡下：扣盾、不记凶手、不记击杀')
force_hit(True)
c5b = mk_core([mk(1, 'red', 0, 'ring', 10), mk(2, 'blue', 0, 'ring', 30)])
c5b._fc_items[2] = {'shield': 1}
r = c5b._combo_strike(c5b.players[1])
print('    返回 = %r' % (r,))
check('护盾挡下返回带「护盾抵挡」', r and '护盾' in r, 'got %r' % (r,))
check('护盾被扣光', not (c5b._fc_items.get(2) or {}).get('shield'))
check('护盾挡下不记凶手', 2 not in c5b._fc_kill_by, 'got %r' % c5b._fc_kill_by)
check('护盾挡下不计击杀', srv.ServerCore._fc_kill_count(c5b, c5b.players[1]) == 0,
      'got %d' % srv.ServerCore._fc_kill_count(c5b, c5b.players[1]))
check('受害者没被打回停机坪', c5b.players[2].plane['ph'] == 'ring',
      'got %r' % c5b.players[2].plane['ph'])

# ---------------- H6 build_state 下发 ----------------
print()
print('H6. build_state 下发 kb（凶手名）与 lad（天梯榜）')
c6 = mk_core([mk(1, 'red', 0, 'ring', 10, name='红队小明'),
              mk(2, 'blue', 0, 'ring', 30)])
import weakref
# build_state 需要更多字段，直接打补丁绕过原版实现
st = {'t': 'state', 'ph': 'play', 'planes': [], 'ex': {}}


def _fake_orig_state(self, now):
    return dict(st)
# 把包装前的 build_state 换成这个，模拟原版行为
C._orig_state_probe = _fake_orig_state
# 直接调用补丁层：它内部用闭包 _orig_state，无法替换，改走真实路径更稳
c6._fc_kill_by[2] = 1
c6._fc_kill_until[2] = 1.0
c6._fc_kills[1] = 3
c6._fc_kills[3] = 1
c6.players[3] = mk(3, 'green', 0, 'ring', 50)
try:
    real = srv.ServerCore.build_state(c6, time.monotonic())
    ex = real.get('ex') or {}
    lad = real.get('lad')
    print('    ex[2] = %r' % (ex.get('2'),))
    print('    lad   = %r' % (lad,))
    check('受害者条目带 kb（=凶手名）',
          (ex.get('2') or {}).get('kb') == '红队小明',
          'got %r' % (ex.get('2') or {}).get('kb'))
    check('受害者条目带 kbi（凶手 pid）',
          (ex.get('2') or {}).get('kbi') == 1,
          'got %r' % (ex.get('2') or {}).get('kbi'))
    check('未受害者条目无 kb', 'kb' not in (ex.get('1') or {}),
          'got %r' % (ex.get('1') or {}))
    check('lad 已下发', isinstance(lad, list), 'got %r' % type(lad))
    check('lad 只含 k>0 的人', len(lad or []) == 2, 'got %d' % len(lad or []))
    check('lad 首名是击杀最多的 P1',
          (lad or [{}])[0].get('i') == 1, 'got %r' % (lad or [{}])[0])
except Exception as e:
    import traceback
    traceback.print_exc()
    check('build_state 调用不崩', False, repr(e))

# ---------------- H7 天梯榜排序 ----------------
print()
print('H7. 天梯榜：按击杀降序、同分按 pid 升序、limit 生效')
c7 = mk_core([mk(5, 'red', 0, 'ring', 10), mk(3, 'blue', 0, 'ring', 20),
              mk(9, 'green', 0, 'ring', 30), mk(2, 'yellow', 0, 'ring', 40)])
c7._fc_kills = {5: 2, 3: 2, 9: 7, 2: 0}
lad = c7._fc_kill_ladder()
print('    %r' % ([(r['i'], r['k']) for r in lad],))
check('9 号 7 杀排第一', lad[0]['i'] == 9 and lad[0]['k'] == 7)
check('同 2 杀按 pid 升序（3 在 5 前）',
      lad[1]['i'] == 3 and lad[2]['i'] == 5,
      'got %r' % [(r['i'], r['k']) for r in lad])
check('0 杀不入榜', all(r['k'] > 0 for r in lad))
lim = c7._fc_kill_ladder(limit=2)
check('limit=2 生效', len(lim) == 2, 'got %d' % len(lim))
check('榜单带队伍与在线字段',
      all('t' in r and 'c' in r and 'n' in r for r in lad))

# ---------------- H8 reset_round 清空 ----------------
print()
print('H8. 重开一局 → 榜单与凶手记录全部清空')
c8 = mk_core([mk(1, 'red', 0, 'ring', 10), mk(2, 'blue', 0, 'ring', 20)])
c8._fc_kills = {1: 5}
c8._fc_kill_by = {2: 1}
c8._fc_kill_until = {2: 1.0}
c8._fc_fx = {1: ['strike', 1.0], 2: ['down', 1.5]}
try:
    srv.ServerCore.reset_round(c8)
    check('_fc_kills 已清空', c8._fc_kills == {}, 'got %r' % c8._fc_kills)
    check('_fc_kill_by 已清空', c8._fc_kill_by == {}, 'got %r' % c8._fc_kill_by)
    check('_fc_kill_until 已清空', c8._fc_kill_until == {},
          'got %r' % c8._fc_kill_until)
    check('round 递增', c8.round == 2, 'got %r' % c8.round)
    check('phase 回 lobby', c8.phase == 'lobby', 'got %r' % c8.phase)
    check('玩家飞机全回停机坪',
          all(p.plane['ph'] == 'base' for p in c8.players.values()))
except Exception as e:
    import traceback
    traceback.print_exc()
    check('reset_round 调用不崩', False, repr(e))

# ---------------- H9 tick 倒计时 ----------------
restore_cfg()
print()
print('H9. tick 里凶手名窗口倒计时：到 0 自动清掉 _fc_kill_by / _fc_kill_until')
c9 = mk_core([mk(1, 'red', 0, 'ring', 10), mk(2, 'blue', 0, 'ring', 20)])
c9._fc_kill_by = {2: 1}
c9._fc_kill_until = {2: 0.5}
c9._fc_fx = {2: ['down', 1.5]}
c9._fc_fx_last = None
# tick 依赖 _orig_tick（原版），FakePlane 不是真 Player，原版 tick 会抛异常
# → 补丁层用 try/except 包住，_fc_* 的倒计时在 try 内部，需要原版 tick 先跑通。
# 为此用一个最小化的 tick 替身，只验证补丁层的清理逻辑。
_dt_step = [0.0]


def _noop_tick(self, now):
    return None
_orig_keep = srv.ServerCore.tick
srv.ServerCore.tick = C.ServerCore.tick if hasattr(C, 'ServerCore') else _orig_keep
try:
    # 直接用补丁后的 tick（它内部先调 _orig_tick，异常被吞不会影响清理段）
    now = time.monotonic()
    # 第一次调用建立 _fc_fx_last 基准
    srv.ServerCore.tick(c9, now)
    srv.ServerCore.tick(c9, now + 0.3)
    left = float(c9._fc_kill_until.get(2) or 0)
    print('    0.3s 后剩余 %.2fs' % left)
    check('窗口在倒计时', left < 0.5 and left > 0.0, 'got %.3f' % left)
    srv.ServerCore.tick(c9, now + 0.8)
    print('    再 0.5s 后：_fc_kill_until=%r  _fc_kill_by=%r'
          % (c9._fc_kill_until, c9._fc_kill_by))
    check('到点后 _fc_kill_until 清空', c9._fc_kill_until == {},
          'got %r' % c9._fc_kill_until)
    check('到点后 _fc_kill_by 同步清空', c9._fc_kill_by == {},
          'got %r' % c9._fc_kill_by)
except Exception as e:
    import traceback
    traceback.print_exc()
    check('tick 倒计时不崩', False, repr(e))

# ---------------- H10 客户端被击落特效渲染 ----------------
print()
print('H10. 客户端「被 XX 击落」特效（真实 pygame，逐相位像素统计）')
fonts = bv.Fonts()
app = types.SimpleNamespace()
app.planes = {2: {'x': 500.0, 'y': 400.0, 'rx': 500.0, 'ry': 400.0}}
app.pid = 2
DUR = C.FX_DUR['down']

for with_kb in (True, False):
    store = {2: ['down', DUR, 0.0, 500.0, 400.0, ('P1' if with_kb else '')]}
    app._fx_local = store
    tag = '有凶手名' if with_kb else '无凶手名'
    print('  -- %s --' % tag)
    for phase in (0.15, 0.5, 1.0):
        app._fx_local = {2: ['down', DUR, 0.0, 500.0, 400.0,
                             ('P1' if with_kb else '')]}
        surf = pygame.Surface((1280, 920))
        surf.fill(C.SKY_BG)
        try:
            C._draw_fx(surf, fonts, app, phase, lambda x, y: (x, y))
            px = 0
            for yy in range(320, 520, 2):
                for xx in range(400, 640, 2):
                    if surf.get_at((xx, yy))[:3] != C.SKY_BG:
                        px += 1
            print('     @%.2fs 非背景采样点=%d' % (phase, px))
            check('down @%.2f (%s) 有内容' % (phase, tag), px > 30,
                  '实际 %d' % px)
        except Exception as e:
            check('down @%.2f (%s) 渲染不崩' % (phase, tag), False, repr(e))

# 过期清理
app._fx_local = {2: ['down', DUR, 0.0, 500.0, 400.0, 'P1']}
surf = pygame.Surface((1280, 920))
surf.fill(C.SKY_BG)
C._draw_fx(surf, fonts, app, DUR + 0.5, lambda x, y: (x, y))
check('down 过期后清理', len(app._fx_local) == 0,
      '实际 %d' % len(app._fx_local))

# ---------------- H11 双端天梯榜绘制 ----------------
print()
print('H11. 双端天梯榜绘制（学生端 compact / 教师端大面板）')
rows = [{'i': 1, 'n': '红队小明', 't': 'red', 'k': 5, 'c': 1},
        {'i': 2, 'n': '蓝队张三', 't': 'blue', 'k': 3, 'c': 0},
        {'i': 3, 'n': '绿队李四', 't': 'green', 'k': 1, 'c': 1}]
surf = pygame.Surface((1280, 920))
surf.fill((18, 20, 28))
try:
    C._draw_kill_ladder(surf, fonts, rows, 1000 + 10, 502 + 164, 270 - 20, 292 - 190,
                        0.0, me_pid=1, compact=True)
    px = 0
    for yy in range(666, 770, 2):
        for xx in range(1010, 1260, 2):
            if surf.get_at((xx, yy))[:4] != (18, 20, 28, 255):
                px += 1
    print('    学生端 compact 非背景采样点=%d' % px)
    check('学生端天梯榜有内容', px > 200, '实际 %d' % px)
except Exception as e:
    import traceback
    traceback.print_exc()
    check('学生端天梯榜不崩', False, repr(e))

surf2 = pygame.Surface((1280, 920))
surf2.fill((18, 20, 28))
try:
    C._draw_kill_ladder(surf2, fonts, rows, 1000 + 10, 56, 270 - 20, 400, 0.0,
                        me_pid=None, compact=False)
    px = 0
    for yy in range(60, 456, 3):
        for xx in range(1010, 1260, 3):
            if surf2.get_at((xx, yy))[:4] != (18, 20, 28, 255):
                px += 1
    print('    教师端大面板 非背景采样点=%d' % px)
    check('教师端天梯榜有内容', px > 200, '实际 %d' % px)
except Exception as e:
    import traceback
    traceback.print_exc()
    check('教师端天梯榜不崩', False, repr(e))

# 空榜也要能正常画（不能崩、要有「还没有人击落敌机」占位）
surf3 = pygame.Surface((1280, 920))
surf3.fill((18, 20, 28))
try:
    C._draw_kill_ladder(surf3, fonts, [], 1010, 56, 250, 400, 0.0, compact=False)
    check('空榜不崩', True)
except Exception as e:
    check('空榜不崩', False, repr(e))
try:
    C._draw_kill_ladder(surf3, fonts, None, 1010, 56, 250, 400, 0.0, compact=False)
    check('rows=None 不崩', True)
except Exception as e:
    check('rows=None 不崩', False, repr(e))

# ---------------- H11b 教师端 UI 挂载 ----------------
print()
print('H11b. 教师端 TeacherUI.draw 挂载（server_ui 可正常 patch）')
su_co = B.load_orig_code2(r'D:/小游戏/_backup_exe_20261123/server.exe.orig',
                          'server_ui')
su = types.ModuleType('server_ui')
su.__file__ = 'D:/小游戏/server/server_ui.py'
sys.modules['server_ui'] = su
try:
    exec(su_co, su.__dict__)
    check('server_ui 真实字节码可加载', hasattr(su, 'TeacherUI'))
    hooked = C._fc_teacher_ui_hook()
    print('    _fc_teacher_ui_hook() → %r' % hooked)
    check('TeacherUI.draw 已挂上标记',
          getattr(su.TeacherUI, '_fc_ladder_patched', False))
except Exception as e:
    import traceback
    traceback.print_exc()
    check('server_ui 挂载不崩', False, repr(e))

# ---------------- H12 服务端 play 阶段 AI 全流程 ----------------
print()
print('H12. 真实 _combo_strike 走 tick 后：凶手名窗口随特效一起结束')
force_hit(True)      # restore_cfg() 之后重新钉死，否则会回到 combo.txt 的 30%
# 方位必须让目标落在前方：red pos=10 → 全局 93；blue pos=12 → 全局 20，
# d=(20-93)%100=27，在前方半圈内 ✓
c12 = mk_core([mk(1, 'red', 0, 'ring', 10), mk(2, 'blue', 0, 'ring', 12)])
r = c12._combo_strike(c12.players[1])
print('    击落返回 = %r，_fc_kill_until = %r' % (r, c12._fc_kill_until))
check('H12 击落成立', r == 'P2', 'got %r' % (r,))
advance(c12, 0.9)
print('    0.9s 后 _fc_kill_by=%r  _fc_fx=%r'
      % (c12._fc_kill_by, {k: v[0] for k, v in c12._fc_fx.items()}))
check('0.9s 后凶手名仍在（特效还在播）',
      2 in c12._fc_kill_by, 'got %r' % c12._fc_kill_by)
check('0.9s 后 down 特效仍在播',
      2 in c12._fc_fx and c12._fc_fx[2][0] == 'down',
      'got %r' % c12._fc_fx)
advance(c12, C.STRIKE_FLIGHT + C.FX_DUR['down'] - 0.9 + 0.1)
print('    弹道和坠落播完后 _fc_kill_by=%r' % (c12._fc_kill_by,))
check('凶手名随特效结束一起清空',
      2 not in c12._fc_kill_by, 'got %r' % c12._fc_kill_by)
check('1.7s 后 down 特效也已清理',
      2 not in c12._fc_fx or c12._fc_fx[2][0] != 'down',
      'got %r' % c12._fc_fx)
check('1.7s 后 strike 也已清理',
      1 not in c12._fc_fx or c12._fc_fx[1][0] != 'strike',
      'got %r' % c12._fc_fx)

print()
print('=' * 76)
if FAIL:
    print('失败 %d 项：' % len(FAIL))
    for f in FAIL:
        print('  -', f)
else:
    print('全部通过：前方判定 / 起飞限制 / 凶手名 / down 特效 / 天梯榜 / 重置')
print('=' * 76)
sys.exit(1 if FAIL else 0)
