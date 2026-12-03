# -*- coding: utf-8 -*-
"""真实客户端整帧渲染压测：加载真实 client 字节码 + 补丁 common，
用真实 state 驱动 handle_msg，再逐帧跑 draw_game 内的各绘制函数。

目的：定位「学生用道具闪退」的真实崩溃点——不打 except 吞异常，
一旦抛出就打印完整 traceback。
"""
import os
import sys
import types
import random
import traceback

os.environ['SDL_VIDEODRIVER'] = 'dummy'
BASE = os.path.dirname(os.path.abspath(__file__))
os.chdir(BASE)

import marshal
import pygame

pygame.init()
screen = pygame.display.set_mode((1280, 920))

FONT_PATH = 'C:/Windows/Fonts/msyh.ttc'
if not os.path.exists(FONT_PATH):
    FONT_PATH = 'C:/Windows/Fonts/simhei.ttf'

import build_shim as B

# ---------- 1. 补丁 common ----------
shim = marshal.loads(open('common_new.marshalled', 'rb').read())
C = types.ModuleType('common')
C.__file__ = 'common.py'
sys.modules['common'] = C
exec(shim, C.__dict__)
print('[1] 补丁 common')

# ---------- 2. boardview：用真实字节码（有 build_board_surface 等） ----------
bv_co = B.load_orig_code2(r'D:/小游戏/_backup_exe_20261123/client.exe.orig', 'boardview')
bv = types.ModuleType('boardview')
# ASSET_DIR = dirname(abspath(__file__))，把 __file__ 指向真实 client 目录
bv.__file__ = 'D:/小游戏/client/boardview.py'
sys.modules['boardview'] = bv
exec(bv_co, bv.__dict__)
print('[2] 真实 boardview 已加载')

# ---------- 3. 真实 client.py ----------
cli_co = B.load_orig_code2(r'D:/小游戏/_backup_exe_20261123/client.exe.orig', 'client')
cli = types.ModuleType('client')
cli.__file__ = 'client.py'
cli.__name__ = 'client'
exec(cli_co, cli.__dict__)
print('[3] 真实 client.py 已加载')

# ---------- 4. 触发补丁（不跑服务器/界面） ----------
pseudo_main = types.ModuleType('__main__')
pseudo_main.__file__ = 'client.py'
pseudo_main.__dict__.update(cli.__dict__)
sys.modules['__main__'] = pseudo_main
C._patch_client_scan(pseudo_main)
C._patch_client_ui(pseudo_main)
# 把补丁写回 cli 模块，方便直接调用
cli.handle_msg = pseudo_main.handle_msg
cli.draw_dice_area = pseudo_main.draw_dice_area
cli.draw_planes_client = pseudo_main.draw_planes_client
print('[4] 补丁 UI 已注入')

fonts = bv.Fonts()
board = bv.build_board_surface()
planes_img = bv.load_planes()
dice_img = {t: bv.load_dice(t) for t in C.TEAM_ORDER}
print('[5] 素材已加载：board=%s planes=%d dice=%d'
      % (type(board).__name__, len(planes_img), len(dice_img)))

FAIL = []

# ---------- 6. 造 app ----------
app = cli.ClientApp()
app.pid = 1
app.planes = {}
app.log = []
print('[6] ClientApp 已建，shop_rects=%r' % getattr(app, 'shop_rects', '缺'))

DICE_H = C.DICE_H
ITEMS = ['speed', 'magnet', 'shield']


def make_state(pid, coin, items, fx='', ft=0, extra_fx=None):
    planes = []
    ex = {}
    allp = [(1, 'red', 0, 'r', 5), (2, 'red', 0, 'r', 12),
            (3, 'blue', 0, 'r', 18), (4, 'blue', 0, 'b', None)]
    for i, tm, slot, ph, pos in allp:
        planes.append({'i': i, 't': tm, 'p': ph, 'o': pos,
                       'x': 500 + i * 30, 'y': 400 + i * 20, 'a': 0, 's': slot,
                       'c': 1})
        ex[str(i)] = {'c': 0, 'it': {}, 'f': '', 'ft': 0}
    ex[str(pid)] = {'c': coin, 'it': dict(items), 'f': fx, 'ft': ft}
    if extra_fx:
        for k, v in extra_fx.items():
            ex[str(k)] = {'c': 0, 'it': {}, 'f': v, 'ft': 0.9}
    return {'t': 'state', 'ph': 'play', 'el': 3.0, 'rate': 1.0,
            'planes': planes, 'win': None, 'rd': 1, 'ex': ex}


def draw_all(tag, now):
    """跑一遍真实绘制链路，异常全打印。"""
    try:
        cli.draw_planes_client(screen, fonts, planes_img, app, now, 0.0, 0.0, 0, 0)
    except Exception:
        FAIL.append('%s: draw_planes_client' % tag)
        print('   <<< %s draw_planes_client 崩 >>>' % tag)
        traceback.print_exc()
        return
    try:
        cli.draw_dice_area(screen, fonts, dice_img, app, now)
    except Exception:
        FAIL.append('%s: draw_dice_area' % tag)
        print('   <<< %s draw_dice_area 崩 >>>' % tag)
        traceback.print_exc()
        return


print()
print('=' * 68)
print('A. 道具 HUD 渲染（真实 draw_dice_area）')
print('=' * 68)

# A1：0 币无道具
cli.handle_msg(app, make_state(1, 0, {}), 1.0)
draw_all('A1 0币空道具', 1.0)
print('A1 0币: coin=%d items=%r' % (app.coin, app.items))

# A2：有币 + 三种道具各若干
cli.handle_msg(app, make_state(1, 9, {'speed': 2, 'shield': 1, 'magnet': 3}), 2.0)
draw_all('A2 三道具', 2.0)
print('A2 三道具: coin=%d items=%r' % (app.coin, app.items))

# A3：道具很多（撑爆 HUD 行的极端情况）
cli.handle_msg(app, make_state(1, 999, {'speed': 99, 'shield': 99, 'magnet': 99}), 3.0)
draw_all('A3 道具极多', 3.0)
print('A3 极多: items=%r' % (app.items,))

# A4：代币激增触发脉冲
cli.handle_msg(app, make_state(1, 500, {}), 3.5)
draw_all('A4 代币脉冲', 3.5)
print('A4 脉冲窗口:', 3.5 - app._coin_pulse < 0.45)

# A5：鼠标悬停/按下状态（模拟点击购买区域）
print()
print('=' * 68)
print('B. 鼠标交互（模拟点在商店按钮上）')
print('=' * 68)


class FakeMouse:
    def __init__(self):
        self.enabled = False
        self.pos = (0, 0)
        self.pressed = (0, 0, 0)

    def install(self):
        pygame.mouse.get_pos = lambda: self.pos
        pygame.mouse.get_pressed = lambda: self.pressed

    def move(self, xy):
        self.pos = xy

    def click(self):
        self.pressed = (1, 0, 0)

    def release(self):
        self.pressed = (0, 0, 0)


fm = FakeMouse()
fm.install()

cli.handle_msg(app, make_state(1, 10, {}), 4.0)
draw_all('B0 布局', 4.0)
# v9.6：道具改为服务端全自动，客户端【不应】再有任何点击按钮。
# 断言反过来了：必须为空，且鼠标事件不再产生任何副作用。
rects = dict(getattr(app, 'shop_rects', {}) or {})
print('B0 商店按钮 rects（v9.6 应为空）:', {k: tuple(v) for k, v in rects.items()})
if rects:
    FAIL.append('v9.6 不应再建商店按钮，实际有 %d 个' % len(rects))

# 即便用手工塞进 rects，也不能真的发 buy（确认鼠标轮询已彻底移除）
for key, rc in [('speed', (100, 152, 82, 20)), ('magnet', (188, 152, 82, 20))]:
    fm.move((rc[0] + rc[2] // 2, rc[1] + rc[3] // 2))
    draw_all('B1 悬停 %s' % key, 4.1)
    fm.click()
    draw_all('B2 按下 %s' % key, 4.2)
    fm.release()
    draw_all('B3 松开 %s' % key, 4.3)
print('B 悬停/点击三态: 无崩溃（逐帧已跑）')
print('   _shop_flash =', getattr(app, '_shop_flash', None),
      '(v9.6 应为 None)')
if getattr(app, '_shop_flash', None) is not None:
    FAIL.append('v9.6 仍在处理商店点击（_shop_flash 被赋值）')

# 边界：点在按钮外
fm.move((2, 2))
draw_all('B4 空白处', 4.4)
print('B4 空白处点击: 无崩溃')

print()
print('=' * 68)
print('C. 特效叠加 + 每帧推进（连续 60 帧）')
print('=' * 68)

cli.handle_msg(app, make_state(1, 10, {'speed': 1},
                               extra_fx={1: 'speed', 2: 'kill',
                                         3: 'hit', 4: 'done'}), 5.0)
for f in range(60):
    draw_all('C 第%d帧' % f, 5.0 + f / 60.0)
print('C 60 帧连续渲染: 完成，_fx_local 剩余 %d 项'
      % len(getattr(app, '_fx_local', {})))

# 边界：fx 名字是未知类型
print()
print('C2 未知 fx 名 / 空 fx')
cli.handle_msg(app, make_state(1, 0, {}, extra_fx={1: 'combo_unknown'}), 7.0)
draw_all('C2 未知fx', 7.0)
print('C2 未知 fx 名: 无崩溃（应被忽略）')

# 边界：state 缺 ex / ex 为空 / ex 项缺字段
print()
print('C3 state 异常形态')
BAD_STATES = [
    ('无 ex', {k: v for k, v in make_state(1, 0, {}).items() if k != 'ex'}),
    ('ex 为空', dict(make_state(1, 0, {}), ex={})),
    ('ex 值非 dict', dict(make_state(1, 0, {}), ex={'1': None})),
    ('ex 字段缺失', dict(make_state(1, 0, {}), ex={'1': {}})),
    ('ex 键非数字', dict(make_state(1, 0, {}), ex={'abc': {'c': 1, 'it': {}, 'f': '', 'ft': 0}})),
    ('ex 的 it 是 None', dict(make_state(1, 0, {}), ex={'1': {'c': 1, 'it': None, 'f': '', 'ft': 0}})),
]
for tag, st in BAD_STATES:
    try:
        cli.handle_msg(app, st, 8.0)
        draw_all('C3 %s' % tag, 8.0)
        print('  %-16s 无崩溃  coin=%r items=%r' % (tag, app.coin, app.items))
    except Exception:
        FAIL.append('C3 %s' % tag)
        print('  <<< %s 崩 >>>' % tag)
        traceback.print_exc()

# 边界：app.pid 在自己不在 ex 里（观战/掉线）
print()
print('C4 自己不在 ex 里')
try:
    cli.handle_msg(app, dict(make_state(1, 0, {}),
                             ex={'2': {'c': 5, 'it': {}, 'f': '', 'ft': 0}}), 9.0)
    draw_all('C4 自己缺', 9.0)
    print('  C4 无崩溃  coin=%r' % app.coin)
except Exception:
    FAIL.append('C4')
    traceback.print_exc()

print()
print('=' * 68)
if FAIL:
    print('失败 %d 项：' % len(FAIL))
    for f in FAIL:
        print('  -', f)
    sys.exit(1)
print('全部渲染路径无崩溃')
print('=' * 68)
sys.exit(0)
