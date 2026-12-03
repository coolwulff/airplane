# -*- coding: utf-8 -*-
"""验证「打 N 字投一次骰子」整条链路在真实 server 字节码上生效。

重点确认：原版 handle 的 hits 分支是否真的在工作（反编译源码里
`n = int(msg.get("n", 0))` 那段看起来缩进在 return 之后像死代码，
必须用真实字节码实测，否则改 CHARS_PER_ROLL 毫无意义）。
"""
import marshal
import os
import sys
import types

BASE = os.path.dirname(os.path.abspath(__file__))
os.chdir(BASE)

# ---- 补丁 common ----
shim = marshal.loads(open('common_new.marshalled', 'rb').read())
C = types.ModuleType('common')
C.__file__ = 'common.py'
sys.modules['common'] = C
exec(shim, C.__dict__)

print('CHARS_PER_ROLL =', C.CHARS_PER_ROLL, '(应为 5)')
assert C.CHARS_PER_ROLL == 5

# ---- 真实 server 字节码 ----
import build_shim as B
srv_co = B.load_orig_code2(r'D:/小游戏/_backup_exe_20261123/server.exe.orig',
                           'server')

main = types.ModuleType('__main__')
main.__file__ = 'server.py'
main.__name__ = 'server'
sys.modules['__main__'] = main

pg = types.ModuleType('pygame')
pg.__file__ = 'pygame.py'
pg.init = lambda: None
pg.quit = lambda: None
pg.display = types.SimpleNamespace(
    set_mode=lambda *a, **k: types.SimpleNamespace(get_size=lambda: (1280, 920)),
    set_caption=lambda *a, **k: None, flip=lambda: None)
pg.time = types.SimpleNamespace(
    Clock=lambda: types.SimpleNamespace(tick=lambda *a: 0), monotonic=lambda: 0.0)
pg.font = types.SimpleNamespace(init=lambda: None)
pg.Surface = lambda *a, **k: None
pg.SRCALPHA = 0
pg.draw = types.SimpleNamespace(rect=lambda *a, **k: None,
                                line=lambda *a, **k: None)
pg.Rect = lambda *a, **k: None
pg.event = types.SimpleNamespace(get=lambda: [])
pg.mouse = types.SimpleNamespace(get_pos=lambda: (0, 0),
                                 get_pressed=lambda: (0, 0, 0))
pg.transform = types.SimpleNamespace(scale=lambda s, wh: s, rotate=lambda *a: None)
pg.QUIT, pg.KEYDOWN, pg.MOUSEBUTTONDOWN = 256, 768, 1025
sys.modules['pygame'] = pg

for name in ('boardview', 'server_ui'):
    m = types.ModuleType(name)
    m.__file__ = name + '.py'
    sys.modules[name] = m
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


class FakeConn:
    def __init__(self, i):
        self.i = i


sent = []


def _send(conn, obj):
    sent.append(obj)


def _bcast(obj):
    pass


core = SC(_send, _bcast, rng=__import__('random').Random(3))
core.set_text('abcdefghijklmnopqrstuvwxyz' * 20)
core.phase = 'play'
core.start_s = 0.0

conn = FakeConn(1)
p = main.Player(1, '甲', 'red', 0)
p.conn = conn
p.connected = True
core.players[1] = p


def hits(n, now=1.0):
    """模拟客户端上报「又打对了 n 个字」。"""
    sent.clear()
    core.handle(conn, {'t': 'hits', 'n': n}, now)
    ok = [m for m in sent if m.get('t') == 'hits_ok']
    return ok[-1] if ok else None


print()
print('=' * 62)
print('A. 原版 hits 分支是否真的在工作')
print('=' * 62)
r = hits(1)
print('  打 1 字 -> 回执:', r or '无（原版 hits 分支已失效！）')
print('  prog 累加:', p.prog, '(应 1)')
print('  queue 长度:', len(p.queue), '(打1字不该给掷骰机会)')

print()
print('=' * 62)
print('B. 打 5 字给一次掷骰（本次需求）')
print('=' * 62)
p.prog = 0
p.queue.clear()
for i in range(1, 6):
    r = hits(1)
    print('  第 %d 字: prog=%s queue=%d 回执=%s' % (
        i, p.prog, len(p.queue),
        ('g=%s q=%s' % (r.get('g'), r.get('q')) if r else '无')))
print('  ↓ 第 5 字攒满给 1 次:', len(p.queue) == 1 and p.prog == 0)

print()
print('=' * 62)
print('C. 一次上报多字（客户端可能批量发）')
print('=' * 62)
p.prog = 0
p.queue.clear()
r = hits(11)
print('  一次打 11 字: prog=%s queue=%d' % (p.prog, len(p.queue)))
print('  ↓ 11 字 = 2 次掷骰 + 余 1 字:', len(p.queue) == 2 and p.prog == 1)

print()
print('=' * 62)
print('D. 旧阈值对比（若仍是 10 字）')
print('=' * 62)
p.prog = 0
p.queue.clear()
for i in range(1, 6):
    hits(1)
print('  打 5 字时如果用旧阈值 10: queue 应为 0，现在 =', len(p.queue))
p.prog = 0
p.queue.clear()
for i in range(0, 5):
    hits(1)
print('  再打 5 字（累计 10）: queue =', len(p.queue), '(应为 1)')

print()
print('=' * 62)
print('E. 真实 tick 里掷骰按 5 字节奏触发')
print('=' * 62)
p.prog = 0
p.queue.clear()
p.plane['ph'] = 'base'
p.plane['pos'] = None
p.act = None
for _ in range(5):
    hits(1)
print('  攒满后 queue:', len(p.queue))
sent.clear()
core.tick(10.0)
rolls = [m for m in sent if m.get('t') == 'roll']
print('  tick 是否掷骰:', bool(rolls), rolls[0] if rolls else '')
print('  ↓ 打 5 字即触发掷骰:', bool(rolls) and len(p.queue) == 0)

print()
print('=' * 62)
print('F. 客户端「还差 N 字」提示用的常量')
print('=' * 62)
print('  C.CHARS_PER_ROLL =', C.CHARS_PER_ROLL)
for prog in (0, 1, 4, 5):
    need = max(0, C.CHARS_PER_ROLL - prog)
    print('  已打 %d 字 -> 还差 %d 字%s' % (
        prog, need, '（可以掷骰）' if need == 0 else ''))
