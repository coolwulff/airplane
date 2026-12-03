# -*- coding: utf-8 -*-
"""道具「使用」全链路压测：真实 server 字节码 + 真实 pygame 客户端渲染。

专查「学生用道具闪退」：
  1. 服务端：买了道具后 _build_plan 消耗 speed/magnet，撞机消耗 shield
  2. 服务端：消耗时下发的 fx 标记是否完整
  3. 客户端：收到这些 fx 后 _draw_fx 是否崩（真实 pygame，不打 except 吞异常）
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

# ---------- 真实 pygame ----------
pygame.init()
pygame.display.set_mode((1280, 920))

FONT_PATH = None
for p in ('C:/Windows/Fonts/msyh.ttc', 'C:/Windows/Fonts/msyhbd.ttc'):
    if os.path.exists(p):
        FONT_PATH = p
        break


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

# ---------- 补丁 common ----------
shim = marshal.loads(open('common_new.marshalled', 'rb').read())
C = types.ModuleType('common')
C.__file__ = 'common.py'
sys.modules['common'] = C
exec(shim, C.__dict__)
print('[1] 补丁 common 已加载')

# ---------- 真实 server 字节码 ----------
import build_shim as B

srv_co = B.load_orig_code2(r'D:/小游戏/_backup_exe_20261123/server.exe.orig', 'server')
main = types.ModuleType('__main__')
main.__file__ = 'server.py'
main.__name__ = 'server'
sys.modules['__main__'] = main

# boardview / server_ui stub（server 侧不画图）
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
print('[2] 真实 server.py 已加载 + 补丁注入')

sent = []


def _send(conn, obj):
    sent.append(obj)


core = SC(_send, lambda o: None, rng=random.Random(11))
core.set_text('abcdefghijklmnopqrstuvwxyz' * 4)
core.phase = 'play'
core.start_s = 0.0


class FakeConn:
    def __init__(self, i):
        self.i = i


CONNS = {}
for i, (nm, tm) in enumerate([('甲', 'red'), ('乙', 'red'),
                              ('丙', 'blue'), ('丁', 'blue')], 1):
    p = main.Player(i, nm, tm, (i - 1) % 4)
    c = FakeConn(i)
    CONNS[i] = c
    p.conn = c
    p.connected = True
    core.players[i] = p

FAIL = []

print()
print('=' * 68)
print('A. 服务端：道具消耗链路')
print('=' * 68)

p1 = core.players[1]
p2 = core.players[2]

# ---- A1：加速符（环上，掷 3 → 应翻倍 6）----
core._fc_coin = {1: 99}
core._fc_items = {1: {'speed': 1}}
sent.clear()
core.handle(CONNS[1], {'t': 'buy', 'item': 'speed'}, 1.0)  # 先确认还能买
p1.plane['ph'] = 'ring'
p1.plane['pos'] = 0
core._fc_items = {1: {'speed': 1}}
try:
    segs = core._build_plan(p1, 3)
    used = 'speed' not in (core._fc_items.get(1) or {})
    print('A1 加速符: 掷3 -> plan 段数=%d, 道具已消耗=%s, fx=%s'
          % (len(segs), used, core._fc_fx.get(1)))
    if not used:
        FAIL.append('A1 speed 未消耗')
except Exception as e:
    FAIL.append('A1 崩: %r' % e)
    print('A1 崩:', repr(e))

# ---- A2：磁铁（环上，掷 4 → 应 7）----
core._fc_items = {1: {'magnet': 1}}
try:
    segs = core._build_plan(p1, 4)
    used = 'magnet' not in (core._fc_items.get(1) or {})
    print('A2 磁铁: 掷4 -> plan 段数=%d, 道具已消耗=%s, fx=%s'
          % (len(segs), used, core._fc_fx.get(1)))
    if not used:
        FAIL.append('A2 magnet 未消耗')
except Exception as e:
    FAIL.append('A2 崩: %r' % e)
    print('A2 崩:', repr(e))

# ---- A3：起飞阶段道具不消耗（防呆）----
core._fc_items = {1: {'speed': 1, 'magnet': 1}}
p1.plane['ph'] = 'base'
p1.plane['pos'] = None
try:
    core._build_plan(p1, 6)
    still = (core._fc_items.get(1) or {})
    print('A3 停机坪: 道具保留=%s (应保留)' % still)
    if 'speed' not in still or 'magnet' not in still:
        FAIL.append('A3 停机坪误消耗道具')
except Exception as e:
    FAIL.append('A3 崩: %r' % e)
    print('A3 崩:', repr(e))

# ---- A4：护盾抵挡撞机 ----
p1.plane['ph'] = 'ring'
p2.plane['ph'] = 'ring'
core._fc_items = {2: {'shield': 1}}
gi = C.ring_idx('red', 5)
p2.plane['pos'] = gi   # 强行让 p2 与 p1 同格
p1.plane['pos'] = 5
for q in core.players.values():
    if q.pid != 1:
        q.plane['ph'] = 'ring'
        q.plane['pos'] = 9999 if q.pid != 2 else gi
try:
    p1.act = {'v': 6, 'stage': 'move', 'i': 0, 'prog': 1.0,
              'segs': [main._seg('step', 5, 5, 0, 0, 10, 10, 100)]}
    p1.act['segs'][-1]['land'] = 5
    sent.clear()
    core._finish_act(p1)
    print('A4 护盾: 受害者 ph=%s(应 ring 不被撞回) 护盾剩余=%s fx=%s'
          % (p2.plane['ph'], core._fc_items.get(2), core._fc_fx.get(2)))
    if p2.plane['ph'] != 'ring':
        FAIL.append('A4 护盾未生效')
except Exception as e:
    FAIL.append('A4 崩: %r' % e)
    print('A4 崩:', repr(e))

# ---- A5：代币/道具进 state 的 ex ----
try:
    st = core.build_state(2.0)
    ex = st.get('ex') or {}
    print('A5 state.ex:', {k: v for k, v in list(ex.items())[:4]})
    bad = [k for k, v in ex.items()
           if not isinstance(v.get('it'), dict) or not isinstance(v.get('c'), int)]
    if bad:
        FAIL.append('A5 ex 字段类型异常: %s' % bad)
except Exception as e:
    FAIL.append('A5 崩: %r' % e)
    print('A5 崩:', repr(e))

# ---- A6：反复消耗至 0 后不残留 ----
core._fc_items = {1: {'speed': 1}}
try:
    core._build_plan(p1, 2)
    core._build_plan(p1, 2)
    print('A6 连掷两次: items=%r (应为空或 0)' % (core._fc_items.get(1) or {}))
except Exception as e:
    FAIL.append('A6 崩: %r' % e)
    print('A6 崩:', repr(e))

print()
print('=' * 68)
print('B. 客户端：收到道具 fx 后渲染（真实 pygame，异常不吞）')
print('=' * 68)


class FakePlane(dict):
    pass


def render_fx(nm, phase, extra_players=None):
    """构造最小 app，调 _draw_fx，异常直接抛出。"""
    surf = pygame.Surface((1280, 920))
    surf.fill(C.SKY_BG)
    planes = {1: {'rx': 500.0, 'ry': 400.0, 'x': 500, 'y': 400,
                  'p': 'r', 't': 'red', 'a': 0}}
    if extra_players:
        planes.update(extra_players)
    app = types.SimpleNamespace(
        planes=planes,
        _fx_local={1: [nm, C.FX_DUR[nm], 0.0]},
    )
    C._draw_fx(surf, fonts, app, phase, lambda x, y: (x, y))
    return surf


ITEMS_FX = ['speed', 'magnet', 'shield', 'kill', 'hit', 'done', 'land']
for nm in ITEMS_FX:
    for phase in (0.05, 0.3, 0.6):
        try:
            render_fx(nm, phase)
        except Exception as e:
            FAIL.append('B %s@%.2f 渲染崩: %r' % (nm, phase, e))
            print('B %-8s @%.2f 崩: %r' % (nm, phase, e))
            break
    else:
        print('B %-8s 三阶段渲染正常' % nm)

# ---- B2：极端情况 —— 飞机坐标缺失/为 None ----
print()
print('B2 边界：planes 里找不到该 pid / 坐标为 None')
for case, planes in [
    ('无该 pid', {}),
    ('rx 为 None', {1: {'rx': None, 'ry': None, 'x': None, 'y': None}}),    ('rx 缺失回落 x', {1: {'x': 500, 'y': 400}}),
    ('x 也缺失', {1: {}}),
]:
    try:
        surf = pygame.Surface((1280, 920))
        surf.fill(C.SKY_BG)
        app = types.SimpleNamespace(
            planes=planes, _fx_local={1: ['speed', C.FX_DUR['speed'], 0.0]})
        C._draw_fx(surf, fonts, app, 0.3, lambda x, y: (x, y))
        print('  %-14s 正常' % case)
    except Exception as e:
        print('  %-14s 崩: %r  <<<' % (case, e))
        FAIL.append('B2 %s 崩: %r' % (case, e))

print()
print('=' * 68)
if FAIL:
    print('失败 %d 项：' % len(FAIL))
    for f in FAIL:
        print('  -', f)
else:
    print('全部通过：服务端道具链路 + 客户端 fx 渲染均无异常')
print('=' * 68)
sys.exit(1 if FAIL else 0)
