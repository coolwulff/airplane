# -*- coding: utf-8 -*-
"""道具动画链路诊断：服务端触发 -> state 下发 -> 客户端登记 -> 实际绘制。"""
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


def _send(c, m):
    pass


def _bcast(m):
    pass


print('=' * 74)
print('S1  服务端：一次掷骰同时消耗 speed + magnet')
print('=' * 74)
core = srv.ServerCore(_send, _bcast)
core.players = {}
p = srv.Player(1, '甲', 'red', 0)
p.plane['ph'] = 'ring'
p.plane['pos'] = 5
core.players[1] = p
core.phase = 'play'
core._fc_fx = {}
core._fc_items = {1: {'speed': 1, 'magnet': 1, 'shield': 1}}
core._fc_coin = {1: 9}
core._build_plan(p, 3)
fx = getattr(core, '_fc_fx', {})
print('  _fc_fx = %r' % (fx,))
print('  剩余道具 = %r' % (core._fc_items.get(1),))
print('  -> 只有最后一个道具的特效能播（_set_fx 用 pid 作唯一键，会覆盖）')

print()
print('=' * 74)
print('C1  客户端：收到 state.ex 里 f=speed 时，_fx_local 是否登记并画得出来')
print('=' * 74)
app = cli.ClientApp()
app.pid = 1
app.phase = 'play'
# 必须给 planes 里有这个 pid，否则 _draw_fx 找不到坐标会 continue
app.planes = {1: {'x': 500, 'y': 400, 'rx': 500, 'ry': 400, 't': 'red', 'p': {}}}
msg = {'t': 'state',
       'ex': {'1': {'c': 5, 'it': {'speed': 1}, 'f': 'speed', 'ft': 0.9}},
       'planes': [], 'ph': 'play', 'lad': []}
cmain.handle_msg(app, msg, time.monotonic() + 1.0)
store = getattr(app, '_fx_local', {})
print('  _fx_local = %r' % (store,))
print('  登记条目数 = %d' % len(store))

if store:
    ent = store.get(1)
    now = ent[2] + 0.35
    screen.fill((182, 220, 251))
    C._draw_fx(screen, fonts, app, now,
               lambda x, y: (100 + x * 0.4, 60 + y * 0.4))
    diff = 0
    for yy in range(0, 920, 2):
        for xx in range(0, 1280, 2):
            if tuple(screen.get_at((xx, yy)))[:3] != (182, 220, 251):
                diff += 1
    print('  绘制后变化像素 = %d' % diff)
    print('  -> 动画能画出来' if diff > 50 else '  -> !!! 没画出任何东西')
else:
    print('  -> !!! _fx_local 空，动画不会播')

print()
print('=' * 74)
print('C2  绘制链路挂载情况')
print('=' * 74)
print('  draw_planes_client 已包装:',
      cmain.draw_planes_client is not cli.draw_planes_client)
print('  handle_msg 已包装:', cmain.handle_msg is not cli.handle_msg)
print('  新建 ClientApp 有 _fx_local:', hasattr(cli.ClientApp(), '_fx_local'))
