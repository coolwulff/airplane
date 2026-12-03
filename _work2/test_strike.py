# -*- coding: utf-8 -*-
"""v9.6.2 验证：连击「30% 概率随机击落一架敌机」。

覆盖：
  E1. 概率分布（30%±，10 万次采样）
  E2. 只打「环线上飞行的敌机」（停机坪/已到终点/同队/自己 都不作目标）
  E3. 无目标时安全返回 None（不崩）
  E4. 护盾挡下：扣盾、目标不被击落、攻击方仍得 strike 特效
  E5. 真击落：目标回停机坪、攻击方 +1 代币、strike 特效挂在目标身上
  E6. 非 play 阶段不生效
  E7. 客户端 strike 动画渲染（真实 pygame，三阶段 + 像素统计）
"""
import os
import sys
import types
import marshal
import random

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

# ---------- 真实 boardview（字体/素材） ----------
bv_co = B.load_orig_code2(r'D:/小游戏/_backup_exe_20261123/client.exe.orig', 'boardview')
bv = types.ModuleType('boardview')
bv.__file__ = 'D:/小游戏/client/boardview.py'
sys.modules['boardview'] = bv
exec(bv_co, bv.__dict__)

# ---------- 真实 server ----------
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

FAIL = []


def check(tag, cond, extra=''):
    print('  %-50s %s %s' % (tag, 'OK' if cond else '<<< FAIL', extra))
    if not cond:
        FAIL.append(tag)


class FakePlane(object):
    __slots__ = ('pid', 'name', 'team', 'slot', 'plane', 'queue', 'done', 'act')


def mk(pid, team, slot, ph='ring', pos=5, done=False, name=None):
    p = FakePlane()
    p.pid = pid
    p.name = name or ('P%d' % pid)
    p.team = team
    p.slot = slot
    p.plane = {'ph': ph, 'pos': pos, 'x': 100.0, 'y': 200.0}
    p.queue = []
    p.done = done
    p.act = None
    return p


print('=' * 74)
print('E. 连击「30% 概率随机击落」—— v9.6.2')
print('=' * 74)
print('  COMBO_KILL_CHANCE =', C.COMBO_KILL_CHANCE)

# ---------------- E1 概率分布 ----------------
print()
print('E1. 概率分布（COMBO_KILL_CHANCE 直接对照）')
random.seed(20261124)
N = 100000
trials = 0
for _ in range(N):
    if random.random() < C.COMBO_KILL_CHANCE:
        trials += 1
rate = trials / float(N)
print('    %d 次采样，触发 %d 次 → %.3f%%（期望 30%%）' % (N, trials, rate * 100))
check('概率在 29%~31% 之间', 0.29 <= rate <= 0.31, '实际 %.3f' % rate)

# ---------------- 构造一个 ServerCore ----------------

# ---- 给裸 ServerCore 补最小可用接口（_try_auto_shop 会调 event→bcast）----
def _wire(c):
    c._events = []
    c.bcast = lambda *a, **kw: None
    c.send = lambda *a, **kw: None
    def _event(txt, kind='info'):
        c._events.append((kind, txt))
    c.event = _event
    return c


core = _wire(srv.ServerCore.__new__(srv.ServerCore))
core._fc_coin = {}
core._fc_items = {}
core._fc_fx = {}
core.players = {}
core.phase = 'play'

me = mk(1, 'red', 0)
enemy = mk(2, 'blue', 0, 'ring', 7)
enemy2 = mk(3, 'blue', 1, 'ring', 9)
mate = mk(4, 'red', 1, 'ring', 6)
base_enemy = mk(5, 'blue', 2, 'base', None)
done_enemy = mk(6, 'blue', 3, 'ring', 99, done=True)
for p in (me, enemy, enemy2, mate, base_enemy, done_enemy):
    core.players[p.pid] = p

# ---------------- E2 目标筛选 ----------------
print()
print('E2. 目标筛选：只打「环线上、未到终点」的敌机')
random.seed(7)
hit_set = set()
it = 0
# 强制必中，看目标池
C.COMBO_KILL_CHANCE = 1.0
for _ in range(400):
    nm = core._combo_strike(me)
    it += 1
    if nm:
        # 复位，让样本继续
        for p in (enemy, enemy2):
            p.plane['ph'] = 'ring'
            p.plane['pos'] = 7 if p.pid == 2 else 9
            p.act = None
            p.done = False
        core._fc_fx = {}
for p in (enemy, enemy2):
    p.plane['ph'] = 'ring'
    p.plane['pos'] = 7 if p.pid == 2 else 9
    p.act = None
    p.done = False
core._fc_fx = {}
core._fc_coin = {}
core._fc_items = {}
# 逐个验证不可为目标的类型
r = []
for _ in range(300):
    nm = core._combo_strike(me)
    r.append(nm)
    for p in (enemy, enemy2):
        p.plane['ph'] = 'ring'
        p.plane['pos'] = 7 if p.pid == 2 else 9
        p.act = None
        p.done = False
    core._fc_fx = {}
    core._fc_coin = {}
    core._fc_items = {}
only = set(x for x in r if x)
print('    300 次强制命中，命中目标集合:', only)
check('只命中蓝队环线敌机（P2/P3）', only.issubset({'P2', 'P3'}),
      '实际 %r' % (only,))
check('不会打同队 P4', 'P4' not in only)
check('不会打停机坪上的 P5', 'P5' not in only)
check('不会打已到终点的 P6', 'P6' not in only)
check('不会打自己 P1', 'P1' not in only)
check('两个目标都被抽到过（随机性正常）', len(only) >= 2, '实际 %r' % (only,))

# ---------------- E3 无目标 ----------------
print()
print('E3. 无目标（敌方全在停机坪）→ 安全返回 None')
for p in core.players.values():
    if p.team == 'blue':
        p.plane['ph'] = 'base'
        p.plane['pos'] = None
try:
    nm = core._combo_strike(me)
    check('无目标返回 None 且不崩', nm is None, '实际 %r' % (nm,))
except Exception as e:
    check('无目标返回 None 且不崩', False, repr(e))

# ---------------- E4 护盾挡下 ----------------
print()
print('E4. 目标有护盾 → 扣盾不击落，攻击方仍得 strike 特效')
fresh = _wire(srv.ServerCore.__new__(srv.ServerCore))
fresh._fc_coin = {}
fresh._fc_items = {}
fresh._fc_fx = {}
fresh.players = {}
fresh.phase = 'play'
m1 = mk(1, 'red', 0, 'ring', 5)
e1 = mk(2, 'blue', 0, 'ring', 7)
fresh.players[1] = m1
fresh.players[2] = e1
fresh._fc_items[2] = {'shield': 1}
C.COMBO_KILL_CHANCE = 1.0
nm = fresh._combo_strike(m1)
print('    结果:', nm, '| 目标 ph=', e1.plane['ph'], '| 剩余盾=', fresh._fc_items[2])
check('护盾被消耗', fresh._fc_items[2].get('shield', 0) == 0)
check('目标仍在环线（未被击落）', e1.plane['ph'] == 'ring')
check('返回名字带「护盾抵挡」标记', nm is not None and '护盾' in nm, '实际 %r' % (nm,))
check('攻击方有 strike 特效', fresh._fc_fx.get(1, [''])[0] == 'strike',
      '实际 %r' % (fresh._fc_fx.get(1),))

# ---------------- E5 真击落 ----------------
print()
print('E5. 真击落：目标回停机坪 + 攻击方 +1 代币 + strike 挂在目标身上')
fresh2 = _wire(srv.ServerCore.__new__(srv.ServerCore))
fresh2._fc_coin = {}
fresh2._fc_items = {}
fresh2._fc_fx = {}
fresh2.players = {}
fresh2.phase = 'play'
m2 = mk(1, 'red', 0, 'ring', 5)
e2 = mk(2, 'blue', 0, 'ring', 7)
fresh2.players[1] = m2
fresh2.players[2] = e2
nm = fresh2._combo_strike(m2)
print('    结果:', nm, '| 目标 ph=', e2.plane['ph'], '| 攻击方代币=',
      fresh2._fc_coin.get(1, 0))
check('目标被送回停机坪', e2.plane['ph'] == 'base' and e2.plane['pos'] is None)
check('目标有回家动作段', e2.act is not None and e2.act.get('segs'))
check('攻击方 +1 代币', fresh2._fc_coin.get(1, 0) == 1)
# ★ v9.7 行为变更（用户明确要求「被击落的飞机要有被击落特效」）：
#   受害者的特效从通用 'strike' 改为专用的 'down'（坠落/浓烟/凶手名），
#   'strike' 改为只挂【攻击者】身上，表示「是我开的火」。
#   旧断言（目标身上是 strike）对应当 v9.6 的行为，已过时。
check('受害者特效 = down（v9.7 专用被击落特效）',
      fresh2._fc_fx.get(2, [''])[0] == 'down',
      '实际 %r' % (fresh2._fc_fx.get(2),))
check('down 时长 = FX_DUR["down"]',
      abs(fresh2._fc_fx.get(2, ['', 0])[1] -
          (C.FX_DUR['down'] + C.STRIKE_FLIGHT)) < 1e-6,
      '实际 %r' % (fresh2._fc_fx.get(2),))
check('攻击者身上有 strike（开火提示）',
      fresh2._fc_fx.get(1, [''])[0] == 'strike',
      '实际 %r' % (fresh2._fc_fx.get(1),))
check('down 特效带坐标快照（钉在击落位置）',
      len(fresh2._fc_fx.get(2) or []) >= 4,
      '实际 %r' % (fresh2._fc_fx.get(2),))

# ---------------- E6 非 play 阶段 ----------------
print()
print('E6. 非 play 阶段不生效（防止 lobby/over 乱击落）')
fresh3 = _wire(srv.ServerCore.__new__(srv.ServerCore))
fresh3._fc_coin = {}
fresh3._fc_items = {}
fresh3._fc_fx = {}
fresh3.players = {}
fresh3.phase = 'lobby'
mm = mk(1, 'red', 0, 'ring', 5)
ee = mk(2, 'blue', 0, 'ring', 7)
fresh3.players[1] = mm
fresh3.players[2] = ee
nm = fresh3._combo_strike(mm)
check('lobby 阶段返回 None', nm is None, '实际 %r' % (nm,))
check('lobby 阶段目标未被动', ee.plane['ph'] == 'ring')

# ---------------- E7 动画渲染 ----------------
print()
print('E7. 客户端 strike 动画渲染（真实 pygame）')
fonts = bv.Fonts()
screen2 = pygame.Surface((1280, 920))
app = types.SimpleNamespace(planes={}, _fx_local={})

for phase in (0.05, 0.35, 0.7, 1.1):
    surf = pygame.Surface((1280, 920))
    surf.fill(C.SKY_BG)
    app.planes = {2: {'rx': 500.0, 'ry': 400.0, 'x': 500, 'y': 400}}
    app._fx_local = {2: ['strike', C.COMBO_KILL_FX_DUR, 0.0]}
    try:
        C._draw_fx(surf, fonts, app, phase, lambda x, y: (x, y))
        # 统计非背景像素
        px = 0
        for yy in range(300, 500, 2):
            for xx in range(380, 620, 2):
                if surf.get_at((xx, yy))[:3] != C.SKY_BG:
                    px += 1
        print('    strike @%.2fs  非背景采样点=%d' % (phase, px))
        check('strike @%.2f 有内容' % phase, px > 40, '实际 %d' % px)
    except Exception as e:
        check('strike @%.2f 渲染不崩' % phase, False, repr(e))

# 末尾过期清理
app._fx_local = {2: ['strike', C.COMBO_KILL_FX_DUR, 0.0]}
surf = pygame.Surface((1280, 920))
surf.fill(C.SKY_BG)
C._draw_fx(surf, fonts, app, C.COMBO_KILL_FX_DUR + 1, lambda x, y: (x, y))
check('过期后特效被清理', len(app._fx_local) == 0, '实际 %d' % len(app._fx_local))

print()
print('=' * 74)
if FAIL:
    print('失败 %d 项：' % len(FAIL))
    for f in FAIL:
        print('  -', f)
else:
    print('全部通过：30% 概率 / 目标筛选 / 护盾 / 击落 / 阶段限制 / 动画')
print('=' * 74)
sys.exit(1 if FAIL else 0)
