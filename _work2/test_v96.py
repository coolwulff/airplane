# -*- coding: utf-8 -*-
"""v9.6 三改动验证：道具全自动 / Combo 连续连击 / 半数人取胜。

全部用「真实 server 字节码 + 真实 common shim + 真实 pygame」跑，
不用 stub 替身，确保测的是真正要打进去的东西。
"""
import os
import sys
import types
import random

os.environ['SDL_VIDEODRIVER'] = 'dummy'
BASE = os.path.dirname(os.path.abspath(__file__))
os.chdir(BASE)

import marshal
import pygame

pygame.init()
pygame.display.set_mode((1280, 920))

FONT_PATH = 'C:/Windows/Fonts/msyh.ttc'

import build_shim as B

# ---------- 补丁 common ----------
shim = marshal.loads(open('common_new.marshalled', 'rb').read())
C = types.ModuleType('common')
C.__file__ = 'common.py'
sys.modules['common'] = C
exec(shim, C.__dict__)
print('[1] 补丁 common')

# ---------- 真实 server 字节码 ----------
srv_co = B.load_orig_code2(r'D:/小游戏/_backup_exe_20261123/server.exe.orig', 'server')
main = types.ModuleType('__main__')
main.__file__ = 'server.py'
main.__name__ = 'server'
sys.modules['__main__'] = main
for nm in ('boardview', 'server_ui'):
    m = types.ModuleType(nm)
    m.__file__ = nm + '.py'
    sys.modules[nm] = m
sys.modules['boardview'].Fonts = object
sys.modules['boardview'].build_board_surface = lambda: None
sys.modules['boardview'].load_planes = lambda *a, **k: {}
sys.modules['boardview'].BV_plane_offsets = [0, 0]
sys.modules['boardview'].BV_b2s = lambda x: x
sys.modules['boardview'].cam_center = lambda *a, **k: (0, 0)
sys.modules['server_ui'].TeacherUI = object
exec(srv_co, main.__dict__)
C._patch_server_broadcast(main)
C._patch_server_rules(main)
SC = main.ServerCore
print('[2] 真实 server.py + 补丁')

sent = []


class FakeConn:
    def __init__(self, i):
        self.i = i


def new_core():
    c = SC(lambda conn, obj: sent.append(obj), lambda o: None,
           rng=random.Random(7))
    c.set_text('abcdefghijklmnopqrstuvwxyz' * 4)
    c.phase = 'play'
    c.start_s = 0.0
    return c


FAIL = []

print()
print('=' * 70)
print('D1. 道具全自动（服务端自动兑换 + 自动生效）')
print('=' * 70)

core = new_core()
CONNS = {}
for i, (nm, tm) in enumerate([('甲', 'red'), ('乙', 'red'),
                              ('丙', 'blue'), ('丁', 'blue')], 1):
    p = main.Player(i, nm, tm, (i - 1) % 4)
    cc = FakeConn(i)
    CONNS[i] = cc
    p.conn = cc
    p.connected = True
    core.players[i] = p

p1 = core.players[1]

# --- 1.1 代币够时自动兑换（护盾优先）---
core._fc_coin = {1: 3}
core._fc_items = {}
core._try_auto_shop(p1)
it = core._fc_items.get(1) or {}
evs = [m.get('txt', '') for m in sent if m.get('t') == 'evt']
print('1.1 3币自动兑换 -> 持有 %r  剩币 %d' % (it, core._fc_coin.get(1, 0)))
print('    事件:', [e for e in evs if '自动获得' in e][-1:] or '无')
ok11 = ('shield' in it) and core._fc_coin.get(1) == 0
print('    ↓ 自动兑换护盾(3币)成功:', ok11)
if not ok11:
    FAIL.append('1.1 自动兑换')

# --- 1.2 代币不足不兑换（护盾3币买不起时，按优先级会转投加速符2币——
#     这是正确行为：钱要花在能买得起的那个。用 1 币测「真不够任何道具」。）---
core._fc_coin = {1: 1}
core._fc_items = {}
core._fc_fx = {}
p1.plane['ph'] = 'done'      # 非 base/ring，避免掷骰补货逻辑干扰
core._try_auto_shop(p1)
it12 = core._fc_items.get(1) or {}
ok12 = (not it12) and core._fc_coin.get(1) == 1
print('1.2 只有1币(最便宜要2) -> 持有 %r 剩币 %d  ↓ 不兑换: %s'
      % (it12, core._fc_coin.get(1), ok12))

# --- 1.2b 2币时按优先级转投加速符（护盾买不起）---
core._fc_coin = {1: 2}
core._fc_items = {}
core._fc_fx = {}
core._try_auto_shop(p1)
it12b = core._fc_items.get(1) or {}
ok12b = it12b.get('speed') == 1 and core._fc_coin.get(1) == 0
print('1.2b 2币 -> 买不起护盾(3)改买加速(2)，持有 %r 剩币 %d  ↓ %s'
      % (it12b, core._fc_coin.get(1), ok12b))
if not ok12b:
    FAIL.append('1.2b 优先级转投失败')
if not ok12:
    FAIL.append('1.2 代币不足误兑换')

# --- 1.3 加速/磁铁自动消耗生效 ---
core._fc_coin = {}
core._fc_items = {1: {'speed': 1}}
p1.plane['ph'] = 'ring'
p1.plane['pos'] = 0
segs = core._build_plan(p1, 3)
speed_used = 'speed' not in (core._fc_items.get(1) or {})
print('1.3 加速符: 掷3 -> 段数 %d (应6)  自动消耗=%s  fx=%r'
      % (len(segs), speed_used, core._fc_fx.get(1)))
ok13 = speed_used and len(segs) >= 6
if not ok13:
    FAIL.append('1.3 加速未自动生效')

core._fc_items = {1: {'magnet': 1}}
segs = core._build_plan(p1, 4)
mag_used = 'magnet' not in (core._fc_items.get(1) or {})
print('1.4 磁铁: 掷4 -> 段数 %d (应7)  自动消耗=%s' % (len(segs), mag_used))
ok14 = mag_used and len(segs) >= 7
if not ok14:
    FAIL.append('1.4 磁铁未自动生效')

# --- 1.5 客户端发 buy/use 不再扣币、不再发道具 ---
core._fc_coin = {1: 10}
core._fc_items = {}
sent.clear()
core.handle(CONNS[1], {'t': 'buy', 'item': 'shield'}, 1.0)
reply = [m for m in sent if m.get('t') == 'shop']
print('1.5 旧协议 buy -> 回执 %r  剩币 %d  持有 %r'
      % (reply[-1] if reply else '无', core._fc_coin.get(1),
         core._fc_items.get(1) or {}))
ok15 = (core._fc_coin.get(1) == 10) and not (core._fc_items.get(1) or {})
print('    ↓ buy 已失效（不扣币不发道具）:', ok15)
if not ok15:
    FAIL.append('1.5 旧 buy 协议仍生效')

# --- 1.6 同种道具上限 ---
core._fc_coin = {1: 99}
core._fc_items = {1: {'shield': C.AUTO_ITEM_CAP}}
for _ in range(10):
    core._try_auto_shop(p1)
it = core._fc_items.get(1) or {}
print('1.6 护盾已满 -> 持有 %r（应转投别种或不再加护盾）' % it)
ok16 = it.get('shield', 0) <= C.AUTO_ITEM_CAP
if not ok16:
    FAIL.append('1.6 同种道具超上限')

print()
print('=' * 70)
print('D2. Combo：连续输对 5 字触发精准打击（v9.6.3：不再多掷骰）')
print('=' * 70)

# --- 2.1 基本计数 ---
t = C.TypingTracker('abcdefghij')
app = types.SimpleNamespace(
    _combo=0, _combo_para=0, _combo_pop=-9.0, _combo_best=0,
    typing=t, net=None)
t._fc_app = app

seq = list('abcde')
for ch in seq:
    t.feed(ch)
print('2.1 连打 %r -> combo=%d para=%d' % (''.join(seq), app._combo, app._combo_para))
ok21 = app._combo == 5 and app._combo_para == 0
print('    ↓ 连对5字 combo=5、进度归零:', ok21)
if not ok21:
    FAIL.append('2.1 combo 基础计数')

# --- 2.2 打错立刻归零（连续 vs 累计的核心）---
t.feed('X')          # 打错
print('2.2 打错一个字后 -> combo=%d para=%d' % (app._combo, app._combo_para))
ok22 = app._combo == 0 and app._combo_para == 0
print('    ↓ 打错立刻归零（不是累计）:', ok22)
if not ok22:
    FAIL.append('2.2 打错未归零')

# --- 2.3 累计 vs 连续 对照实验 ---
# 打 4 个对字 -> 打错 -> 再打 4 个对字：累计 8 字但连续最多 4
# 如果实现是「累计」，会触发奖励；正确实现（连续）不应该触发。
t2 = C.TypingTracker('abcdefghijklmnop')
app2 = types.SimpleNamespace(
    _combo=0, _combo_para=0, _combo_pop=-9.0, _combo_best=0,
    typing=t2, net=None)
t2._fc_app = app2
rolls = []


class RecNet:
    def send(self, obj):
        rolls.append(obj)


app2.net = RecNet()

def feed_text(tracker, s):
    for ch in s:
        tracker.feed(ch)

# 4 对 → 1 错 → 4 对（累计 8 正确，但连续只有 4）
feed_text(t2, 'abcd')
t2.feed('X')          # 打错，断
feed_text(t2, 'efgh')
print('2.3 打4对→打错→打4对: combo=%d para=%d 触发奖励 %d 次'
      % (app2._combo, app2._combo_para, len(rolls)))
ok23 = len(rolls) == 0 and app2._combo == 4 and app2._combo_para == 4
print('    ↓ 累计8字但连续仅4 → 不奖励（证明确实按连续判定）:', ok23)
if not ok23:
    FAIL.append('2.3 实现按累计而非连续')

# --- 2.4 连续 5 字确实触发（v9.6.3：只发 combo 通知，不带 n，不多掷）---
rolls.clear()
feed_text(t2, 'ijklm')   # 连对第 5 个（进位到 5）
print('2.4 再连对到 5 -> combo=%d 通知=%r' % (app2._combo, rolls))
ok24 = (len(rolls) == 1 and rolls[0].get('t') == 'combo'
        and 'n' not in rolls[0])
print('    ↓ 连续满 5 字触发一次，且【不带 n】即不多掷:', ok24)
if not ok24:
    FAIL.append('2.4 连续满5未触发 / 仍在多掷')
# 同时验证：源码里已经没有任何「往 queue 里塞额外掷骰」的路径
import io as _io
import os as _os
_srcf = _os.path.join(_os.path.dirname(_os.path.abspath(__file__)),
                      '..', '_src', 'common_patched_v2.py')
_txt = _io.open(_srcf, encoding='utf-8').read()
_bad = [ln for ln in _txt.splitlines()
        if '.queue.extend' in ln or ('queue' in ln and '[1] *' in ln)]
print('    ↓ 源码中 queue 扩容残留行数 = %d（应为 0）' % len(_bad))
if _bad:
    FAIL.append('2.4b 源码仍有多掷残留: %r' % _bad[:2])

# --- 2.5 连击 10 字 / 15 字 各再触发一次（仍不带 n）---
rolls.clear()
for _ in range(10):
    t2.feed(t2.expected() or 'x')
print('2.5 再连打10字 -> combo=%d 通知%d次 %r'
      % (app2._combo, len(rolls), rolls))
ok25 = len(rolls) == 2 and all(r.get('t') == 'combo' and 'n' not in r
                               for r in rolls)
print('    ↓ 每满5字各触发一次、均不带 n（10字→2次）:', ok25)
if not ok25:
    FAIL.append('2.5 多轮触发 / 带了 n')

# --- 2.6 客户端断线时不崩 ---
app3 = types.SimpleNamespace(_combo=0, _combo_para=0, _combo_pop=-9.0,
                             _combo_best=0, typing=None, net=None)
t3 = C.TypingTracker('abcdefghij')
t3._fc_app = app3
try:
    feed_text(t3, 'abcde')
    print('2.6 net=None 时连击 -> combo=%d（不崩）' % app3._combo)
except Exception as e:
    FAIL.append('2.6 net=None 崩: %r' % e)
    print('2.6 崩:', repr(e))

print()
print('=' * 70)
print('D3. 某队一半人到达终点即胜')
print('=' * 70)

def win_case(n_team, n_done, label):
    """n_team 人红队，其中 n_done 人已到终点 → 看是否判胜。"""
    c = new_core()
    for i in range(1, n_team + 1):
        p = main.Player(i, 'r%d' % i, 'red', (i - 1) % 4)
        p.conn = FakeConn(i)
        p.connected = True
        p.done = (i <= n_done)
        c.players[i] = p
    sent.clear()
    c._check_win(10.0)
    w = c.winner
    print('%-26s %d人队/%d人到  -> phase=%s winner=%s'
          % (label, n_team, n_done, c.phase,
             (w.get('team'), '%s/%s' % (len(w.get('members') or []),
                                        w.get('total'))) if w else None))
    return c, w


# 4 人队：2 人到 → 胜（原版要 4 人，永远差）
c, w = win_case(4, 2, '4人队 2人到(一半)')
ok31 = c.phase == 'over' and w and w.get('total') == 4 and w.get('need') == 2
print('    ↓ 4人队2人到即胜:', ok31)
if not ok31:
    FAIL.append('3.1 4人队半数未胜')

c, w = win_case(4, 1, '4人队 1人到(不足一半)')
ok32 = c.phase == 'play' and w is None
print('    ↓ 4人队1人不到一半，未胜:', ok32)
if not ok32:
    FAIL.append('3.2 不足一半误判胜')

# 6 人队：3 人到 → 胜
c, w = win_case(6, 3, '6人队 3人到')
ok33 = c.phase == 'over' and w.get('need') == 3
print('    ↓ 6人队3人到即胜:', ok33)
if not ok33:
    FAIL.append('3.3 6人队半数未胜')

# 5 人队：3 人到 → 胜（向上取整 2.5→3）
c, w = win_case(5, 3, '5人队 3人到(向上取整)')
ok34 = c.phase == 'over' and w.get('need') == 3
print('    ↓ 5人队需3人(ceil 2.5):', ok34)
if not ok34:
    FAIL.append('3.4 5人队取整错')

c, w = win_case(5, 2, '5人队 2人到(不足3)')
ok35 = c.phase == 'play'
print('    ↓ 5人队2人不够:', ok35)
if not ok35:
    FAIL.append('3.5 5人队2人误判胜')

# 2 人队：1 人到 → 胜
c, w = win_case(2, 1, '2人队 1人到')
ok36 = c.phase == 'over' and w.get('need') == 1
print('    ↓ 2人队1人到即胜（原版要4人必卡死）:', ok36)
if not ok36:
    FAIL.append('3.6 2人队永不胜利')

# 1 人队：1 人到 → 胜
c, w = win_case(1, 1, '1人队 1人到')
ok37 = c.phase == 'over'
print('    ↓ 1人队1人到即胜:', ok37)
if not ok37:
    FAIL.append('3.7 1人队')

# 蓝队先达标时不应判红队
c = new_core()
for i in range(1, 5):
    p = main.Player(i, 'r%d' % i, 'red', i - 1)
    p.conn = FakeConn(i); p.connected = True
    c.players[i] = p
for i in range(5, 9):
    p = main.Player(i, 'b%d' % i, 'blue', i - 5)
    p.conn = FakeConn(i); p.connected = True
    p.done = True
    c.players[i] = p
sent.clear()
c._check_win(11.0)
print('3.8 蓝队4人全到、红队0人 -> winner=%s'
      % (c.winner.get('team') if c.winner else None))
ok38 = c.phase == 'over' and c.winner.get('team') == 'blue'
print('    ↓ 正确判蓝队胜:', ok38)
if not ok38:
    FAIL.append('3.8 队伍判定错')

print()
print('=' * 70)
print('D4. Combo 画面渲染（真实 pygame）')
print('=' * 70)


class Fonts:
    def __init__(self):
        self._c = {}

    def _f(self, size, bold):
        k = (size, bold)
        if k not in self._c:
            f = pygame.font.Font(FONT_PATH, size)
            if bold:
                f.set_bold(True)
            self._c[k] = f
        return self._c[k]

    def render(self, text, size, color, bold=False):
        return self._f(size, bold).render(str(text) or ' ', True, color)

    def draw(self, surf, text, size, color, pos, bold=False, center=False,
             anchor='topleft'):
        img = self.render(text, size, color, bold)
        r = img.get_rect()
        if center:
            r.center = pos
        else:
            setattr(r, anchor, pos)
        surf.blit(img, r)
        return r


fonts = Fonts()
bg = (176, 214, 250)

for n, para, pop_dt, tag in [
    (0, 0, 9.0, '未达5不显示'),
    (4, 4, 9.0, '连4字不显示'),
    (5, 0, 0.12, '刚触发5(放大中)'),
    (5, 3, 9.0, '5连击常态'),
    (12, 2, 0.3, '12连击橙色'),
    (23, 1, 9.0, '23连击红色'),
    (37, 4, 0.4, '37连击紫色'),
    (60, 2, 9.0, '60连击青色'),
]:
    surf = pygame.Surface((1280, 920))
    surf.fill(bg)
    a = types.SimpleNamespace(_combo=n, _combo_para=para,
                              _combo_pop=5.0 - pop_dt, _combo_best=n)
    C._draw_combo(surf, fonts, a, 5.0)
    npx = 0
    for yy in range(60, 260, 2):
        for xx in range(300, 980, 2):
            if surf.get_at((xx, yy))[:3] != bg:
                npx += 1
    show = n >= C.COMBO_NEED
    ok = (npx > 30) if show else (npx == 0)
    print('D4 %-16s combo=%-3d px=%-5d %s'
          % (tag, n, npx, 'OK' if ok else '<<< 异常'))
    if not ok:
        FAIL.append('D4 %s 渲染异常(px=%d)' % (tag, npx))
    pygame.image.save(surf, 'fx_preview/combo_%d.png' % n)

# 大数字不越界
surf = pygame.Surface((1280, 920))
surf.fill(bg)
a = types.SimpleNamespace(_combo=999, _combo_para=0, _combo_pop=-9, _combo_best=999)
try:
    C._draw_combo(surf, fonts, a, 5.0)
    print('D4 combo=999(裁剪到%d) 不崩' % C.COMBO_MAX)
except Exception as e:
    FAIL.append('D4 大数字崩: %r' % e)

print()
print('=' * 70)
if FAIL:
    print('失败 %d 项：' % len(FAIL))
    for f in FAIL:
        print('  -', f)
    sys.exit(1)
print('全部通过：道具自动 / Combo 连续连击 / 半数取胜 / 连击画面')
print('=' * 70)
sys.exit(0)
