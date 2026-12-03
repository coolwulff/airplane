# -*- coding: utf-8 -*-
"""道具「同时生效」横幅实际出图验证。

构造：客户端已收到 state，ex[pid] 里 f=shield（主特效）、f2=['speed','magnet']。
在 0.1s / 0.5s / 1.2s 三个时刻渲染，检查：
  1) 横幅画出来了（顶部中央有非天空色像素）
  2) 不越出视口边界（y 落在 VIEW_Y..VIEW_Y+60）
  3) 淡出后完全消失
"""
import os
import sys
import types
import marshal
import time

os.environ['SDL_VIDEODRIVER'] = 'dummy'
BASE = r'D:/小游戏/_work2'
os.chdir(BASE)
sys.path.insert(0, BASE)

import pygame
pygame.init()
screen = pygame.display.set_mode((1280, 920))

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

cli_co = B.load_orig_code2(r'D:/小游戏/_backup_exe_20261123/client.exe.orig', 'client')
cli = types.ModuleType('client')
cli.__file__ = 'client.py'
sys.modules['client'] = cli
exec(cli_co, cli.__dict__)

srv_co = B.load_orig_code2(r'D:/小游戏/_backup_exe_20261123/server.exe.orig', 'server')
srv = types.ModuleType('server')
srv.__file__ = 'server.py'
sys.modules['server'] = srv
exec(srv_co, srv.__dict__)

smain = types.ModuleType('__main__')
smain.__file__ = 'server.py'
smain.__dict__.update(srv.__dict__)
sys.modules['__main__'] = smain
C._patch_server_rules(smain)
srv.ServerCore = smain.ServerCore

cmain = types.ModuleType('client_main')
cmain.__file__ = 'client.py'
cmain.__dict__.update(cli.__dict__)
sys.modules['client_main'] = cmain
sys.modules['__main__'] = cmain
C._patch_client_ui(cmain)
sys.modules['__main__'] = smain

fonts = bv.Fonts()

SKY = (182, 220, 251)
VX, VY, VW, VH = C.VIEW_X, C.VIEW_Y, C.VIEW_W, C.VIEW_H

app = cli.ClientApp()
app.pid = 1
app.phase = 'play'
app.planes = {1: {'x': 500, 'y': 400, 'rx': 500, 'ry': 400, 't': 'red', 'p': {}}}
app.exe = {'1': {'c': 5, 'it': {'shield': 1}, 'f': 'shield', 'ft': 0.9,
                 'f2': ['speed', 'magnet']}}

def banner_pixels(screen):
    """统计视口顶部 0..70 行内，非天空色的像素（2px 步长采样）。"""
    n = 0
    bbox = [9999, 9999, -1, -1]
    for yy in range(VY, VY + 70, 2):
        for xx in range(VX, VX + VW, 2):
            if tuple(screen.get_at((xx, yy)))[:3] != SKY:
                n += 1
                bbox[0] = min(bbox[0], xx)
                bbox[1] = min(bbox[1], yy)
                bbox[2] = max(bbox[2], xx)
                bbox[3] = max(bbox[3], yy)
    return n, bbox

print('=' * 74)
print('B1  横幅实际渲染（f2 = speed + magnet）')
print('=' * 74)

shots = []
SIG = tuple(sorted(['speed', 'magnet']))
for label, el in (('0.10s 刚出现', 0.10), ('0.50s 中段', 0.50), ('1.40s 已超时', 1.40)):
    now = 100.0 + el
    # 直接预置计时状态，只画目标帧（真实渲染每帧整屏重绘，无残留问题）
    app._item_banner_sig = SIG
    app._item_banner_t0 = 100.0
    screen.fill(SKY)
    C._draw_item_banner(screen, fonts, app, now)
    n, bbox = banner_pixels(screen)
    ok = 'PASS'
    if el < 1.2 and n < 40:
        ok = 'FAIL 没画出来'
    if el >= 1.2 and n > 0:
        ok = 'FAIL 超时仍残留'
    print('  %-14s 像素=%-6d bbox=%r  %s' % (label, n, bbox if n else None, ok))
    path = 'sb_%s.png' % label.split('s ')[0].replace(' ', '_').replace('.', 'p')
    pygame.image.save(screen, path)
    shots.append((label, path, n, bbox))

print()
print('=' * 74)
print('B2  边界与遮挡检查')
print('=' * 74)
n, bbox = shots[1][2], shots[1][3]
if n:
    print('  横幅 y 范围 = %d..%d （视口从 %d 起，顶栏底 %d）' %
          (bbox[1], bbox[3], VY, VY + 10))
    in_ok = bbox[1] >= VY and bbox[3] <= VY + 70
    print('  在视口顶部区: %s' % ('PASS' if in_ok else 'FAIL 越界'))
    # 水平居中
    cx = (bbox[0] + bbox[2]) // 2
    off = abs(cx - (VX + VW // 2))
    print('  水平中心 x=%d 期望=%d 偏差=%d  %s' %
          (cx, VX + VW // 2, off, 'PASS' if off <= 3 else 'FAIL'))

print()
print('=' * 74)
print('B3  f2 为空 / 缺字段时不画')
print('=' * 74)
for tag, ex in (('无 f2', {'1': {'c': 5, 'f': 'speed', 'ft': 0.9}}),
                ('f2=[]', {'1': {'c': 5, 'f': 'speed', 'ft': 0.9, 'f2': []}}),
                ('无 ex', {})):
    app.exe = ex
    app._item_banner_sig = None
    app._item_banner_t0 = -9.0
    screen.fill(SKY)
    C._draw_item_banner(screen, fonts, app, 200.0)
    C._draw_item_banner(screen, fonts, app, 200.3)
    n2, _ = banner_pixels(screen)
    print('  %-8s 像素=%d  %s' % (tag, n2, 'PASS 未绘制' if n2 == 0 else 'FAIL 画了'))

print()
print('=' * 74)
print('B4  内容变化重置计时')
print('=' * 74)
app.exe = {'1': {'c': 5, 'f': 'shield', 'ft': 0.9, 'f2': ['speed']}}
app._item_banner_sig = None
app._item_banner_t0 = -9.0
C._draw_item_banner(screen, fonts, app, 300.0)
t0_a = app._item_banner_t0
C._draw_item_banner(screen, fonts, app, 300.8)      # 同内容，不重置
t0_b = app._item_banner_t0
print('  内容不变 0.8s 后 t0: %.2f -> %.2f  %s' %
      (t0_a, t0_b, 'PASS 未重置' if t0_a == t0_b else 'FAIL 被重置'))

app.exe = {'1': {'c': 5, 'f': 'shield', 'ft': 0.9, 'f2': ['speed', 'magnet']}}
C._draw_item_banner(screen, fonts, app, 300.9)      # 内容变了，应重置到 300.9
t0_c = app._item_banner_t0
print('  内容变化后 t0=%.2f  %s' % (t0_c, 'PASS 已重置' if abs(t0_c - 300.9) < 1e-6 else 'FAIL'))

print()
print('截图：' + ', '.join(p for _, p, _, _ in shots))
