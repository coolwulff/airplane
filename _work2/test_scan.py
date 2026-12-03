# -*- coding: utf-8 -*-
"""验证客户端的连接决策链路（不启动客户端窗口，只测 scan_step 逻辑）。

用真实 client.py 字节码 + 补丁 common，把 TEACHER_IP 临时指到本机
已监听端口，确认 scan_step 第一轮就能直连成功，并在界面标签上写「直连」。
"""
import marshal
import os
import socket
import sys
import threading
import time
import types

BASE = os.path.dirname(os.path.abspath(__file__))
os.chdir(BASE)

# ---- 1. 补丁 common ----
shim = marshal.loads(open('common_new.marshalled', 'rb').read())
C = types.ModuleType('common')
C.__file__ = 'common.py'
sys.modules['common'] = C
exec(shim, C.__dict__)

# ---- 2. pygame / boardview stub ----
for name in ('pygame', 'boardview'):
    m = types.ModuleType(name)
    m.__file__ = name + '.py'
    sys.modules[name] = m
pg = sys.modules['pygame']
pg.init = lambda: None
pg.quit = lambda: None
pg.display = types.SimpleNamespace(
    set_mode=lambda *a, **k: None, set_caption=lambda *a, **k: None,
    flip=lambda: None, get_surface=lambda: None)
pg.time = types.SimpleNamespace(Clock=lambda: types.SimpleNamespace(tick=lambda *a: 0),
                                monotonic=time.time)
pg.font = types.SimpleNamespace(init=lambda: None, Font=lambda *a, **k: None)
pg.Surface = lambda *a, **k: None
pg.SRCALPHA = 0
pg.draw = types.SimpleNamespace(rect=lambda *a, **k: None)
pg.Rect = lambda *a, **k: None
pg.event = types.SimpleNamespace(get=lambda: [])
pg.mouse = types.SimpleNamespace(get_pos=lambda: (0, 0), get_pressed=lambda: (0, 0, 0))
pg.transform = types.SimpleNamespace(scale=lambda s, wh: s, rotate=lambda *a: None)
pg.image = types.SimpleNamespace(load=lambda *a: None)
pg.QUIT, pg.KEYDOWN, pg.MOUSEBUTTONDOWN = 256, 768, 1025
pg.K_ESCAPE = 27
pg.KEYUP = 769
pg.TEXTINPUT = 771
pg.MOUSEWHEEL = 1027
sys.modules['boardview'].Fonts = object
sys.modules['boardview'].find_font = lambda: None
sys.modules['boardview'].safe_text = lambda t: t
sys.modules['boardview'].load_planes = lambda *a, **k: {}
sys.modules['boardview'].build_board_surface = lambda *a, **k: None

# ---- 3. 真实 client.py（现场从 exe 提取）----
import build_shim as B
cl_co = B.load_orig_code2(r'D:/小游戏/_backup_exe_20261123/client.exe.orig',
                          'client')
main = types.ModuleType('__main__')
main.__file__ = 'client.py'
main.__name__ = 'client'
sys.modules['__main__'] = main
exec(cl_co, main.__dict__)
print('client.py 已加载:', hasattr(main, 'ClientApp'), hasattr(main, 'Net'))

C._patch_client_scan(main)
C._patch_client_ui(main)
App = main.ClientApp

# ---- 4. 起一个假教师机（只做 TCP 监听 + 发 welcome）----
PORT = 19000
TIME_OUT = 3.0


def fake_server():
    ls = socket.socket()
    ls.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    ls.bind(('127.0.0.1', PORT))
    ls.listen(4)
    ls.settimeout(TIME_OUT)
    try:
        c, _ = ls.accept()
        c.sendall(C.encode({'t': 'welcome', 'ok': True, 'pid': 1,
                            'team': 'red', 'slot': 0,
                            'text': 'abc', 'phase': 'lobby', 'rate': 1.0,
                            'rd': 1}))
        time.sleep(0.5)
        c.close()
    except Exception:
        pass
    finally:
        ls.close()


t = threading.Thread(target=fake_server, daemon=True)
t.start()
time.sleep(0.25)

# 把内置教师机指到本机假服务
C.TEACHER_IP = '127.0.0.1'
C.TEACHER_PORT = PORT
import json
cfg_old = None
cfg_path = os.path.expanduser('~/.flyingchess_client.json')
if os.path.isfile(cfg_path):
    cfg_old = open(cfg_path, encoding='utf-8').read()
try:
    app = App()
    print()
    print('--- 客户端 scan_step 决策 ---')
    print('  初始 cfg:', app.cfg)
    print('  last_probe 初值:', app.last_probe)

    # 让 scan_step 走 ② 分支（直连）——把 last_probe 提前
    ok = False
    label = ''
    for i in range(40):
        now = time.time() + i * 2
        app.last_probe = -1e9
        r = app.scan_step(now)
        label = app.conn_label
        if r:
            ok = True
            break
        time.sleep(0.05)
    print('  try_connect 成功:', ok)
    print('  conn_label:', label)
    print('  含「直连」:', '直连' in label)
    print('  ↓ 客户端会自动连固定教师机:', ok and '直连' in label)
finally:
    if cfg_old is not None:
        open(cfg_path, 'w', encoding='utf-8').write(cfg_old)
    else:
        C.TEACHER_IP = '10.75.22.59'
