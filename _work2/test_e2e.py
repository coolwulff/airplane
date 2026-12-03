# -*- coding: utf-8 -*-
"""端到端验证：用【真实 server.py 字节码】+ 【补丁 common】跑一局，
确认补丁在真实代码结构上生效（不是 stub）。

做法：从原版 exe 提取 server.pyc，exec 出真实 ServerCore/Player/NetServer，
再触发补丁 run_guarded，然后驱动一局看撞机/代币/起飞。
"""
import marshal
import sys
import types
import os

BASE = os.path.dirname(os.path.abspath(__file__))
os.chdir(BASE)

# ---------- 1. 先装补丁版 common ----------
shim = marshal.loads(open('common_new.marshalled', 'rb').read())
common = types.ModuleType('common')
common.__file__ = 'common.py'
sys.modules['common'] = common
exec(shim, common.__dict__)
C = common
print('[1] 补丁 common 已加载')


# ---------- 2. 再装真实 server.py（原版字节码，现场从 exe 提取） ----------
import build_shim as B
srv_co = B.load_orig_code2(r'D:/小游戏/_backup_exe_20261123/server.exe.orig',
                           'server')

main = types.ModuleType('__main__')
main.__file__ = 'server.py'
main.__name__ = 'server'          # 防止 exec 时触发 if __name__ == "__main__": main()
sys.modules['__main__'] = main

# pygame / boardview / server_ui 是 UI 依赖，headless 不需要，先给 stub
pg = types.ModuleType('pygame')
pg.__file__ = 'pygame.py'
pg.init = lambda: None
pg.quit = lambda: None
pg.display = types.SimpleNamespace(
    set_mode=lambda *a, **k: types.SimpleNamespace(get_size=lambda: (1280, 920)),
    set_caption=lambda *a, **k: None, flip=lambda: None)
pg.time = types.SimpleNamespace(Clock=lambda: types.SimpleNamespace(tick=lambda *a: 0),
                                monotonic=lambda: 0.0)
pg.font = types.SimpleNamespace(init=lambda: None)
pg.Surface = lambda *a, **k: None
pg.SRCALPHA = 0
pg.draw = types.SimpleNamespace(rect=lambda *a, **k: None,
                                line=lambda *a, **k: None)
pg.Rect = lambda *a, **k: None
pg.event = types.SimpleNamespace(get=lambda: [])
pg.mouse = types.SimpleNamespace(get_pos=lambda: (0, 0), get_pressed=lambda: (0, 0, 0))
pg.transform = types.SimpleNamespace(scale=lambda s, wh: s, rotate=lambda *a: None)
pg.QUIT = 256
pg.KEYDOWN = 768
pg.MOUSEBUTTONDOWN = 1025
sys.modules['pygame'] = pg

for name in ('boardview', 'server_ui'):
    if name not in sys.modules:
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
print('[2] 真实 server.py 已加载（原版字节码）')
print('     关键类:', all(hasattr(main, n) for n in
                        ('ServerCore', 'Player', 'NetServer', 'run_server', '_seg')))

# ---------- 3. 触发补丁（手动，不调用 run_guarded 以免真跑服务器） ----------
C._patch_server_broadcast(main)
C._patch_server_rules(main)
SC = main.ServerCore
print('[3] 补丁已注入 ServerCore')
print('     _fc_rules_fixed  :', getattr(SC, '_fc_rules_fixed', False))
print('     NetServer 广播补丁:', getattr(main.NetServer, '_fc_bcast_fixed', False))

# ---------- 4. 驱动真实 ServerCore 跑一局 ----------
print()
print('=' * 64)
print('真实 ServerCore 端到端测试')
print('=' * 64)

sent_msgs = []


def _send(conn, obj):
    sent_msgs.append(obj)


def _bcast(obj):
    pass


core = SC(_send, _bcast, rng=__import__('random').Random(7))
core.set_text('abcdefghijklmnopqrstuvwxyz' * 4)
core.phase = 'play'
core.start_s = 0.0

# 加入 4 名玩家（红蓝各 2）
# conn 必须是对象：_by_conn 内部用 `p.conn is conn` 做身份比较，
# 用字符串会因 CPython 对短字符串的驻留行为偶发命中、偶发不命中。
class FakeConn:
    def __init__(self, i):
        self.i = i
    def __repr__(self):
        return '<conn %d>' % self.i


CONNS = {}
for i, (nm, tm) in enumerate([('甲', 'red'), ('乙', 'red'), ('丙', 'blue'), ('丁', 'blue')], 1):
    p = main.Player(i, nm, tm, (i - 1) % 4)
    c = FakeConn(i)
    CONNS[i] = c
    p.conn = c
    p.connected = True
    core.players[i] = p

print('加入 %d 名玩家' % len(core.players))

# 手动 pip 上环（模拟已起飞并在环上）
for p in core.players.values():
    p.plane['ph'] = 'ring'
    p.plane['pos'] = 0

# 让玩家乙和丙撞在同格
core.players[1].plane['pos'] = 5
core.players[3].plane['pos'] = 30   # 与 red off=5 同 gi

gi_red5 = C.ring_idx('red', 5)
off_blue = None
for o in range(C.RING_N):
    if C.ring_idx('blue', o) == gi_red5:
        off_blue = o
        break
core.players[3].plane['pos'] = off_blue
print('设乙(red,off=5)与丁(blue,off=%s) 同格 gi=%d' % (off_blue, gi_red5))

# ---------- 测 A：真实 _build_plan 起飞 ----------
print()
print('--- A. 真实 _build_plan 起飞判定 ---')
bp = core.players[1]
bp.plane['ph'] = 'base'
bp.plane['pos'] = None
res = {}
for v in (1, 2, 3, 4, 5, 6):
    segs = core._build_plan(bp, v)
    res[v] = bool(segs)
print('   掷1-6 是否起飞:', res)
print('   ↓ 验证 5/6 可起飞:', res[5] and res[6] and not res[1])

# ---------- 测 B：真实 _finish_act 撞机 ----------
print()
print('--- B. 真实 _finish_act 撞机 + 代币 ---')
killer = core.players[1]          # 甲 red
victim = core.players[3]          # 丁 blue
killer.plane['ph'] = 'ring'
victim.plane['ph'] = 'ring'
victim.plane['pos'] = off_blue

# 构造 killer 的 act：落在与 victim 同格
killer.act = {
    'v': 6,
    'stage': 'move',
    'i': 0,
    'prog': 1.0,
    'segs': [main._seg('step', 5, 5, 0, 0, 10, 10, 100)],
}
killer.act['segs'][-1]['land'] = 5   # red off=5 -> gi 同 victim
sent_msgs.clear()
core._finish_act(killer)

print('   受害者 ph =', victim.plane['ph'], '(应 base)')
print('   凶手代币 =', core._fc_coin.get(1, 0), '(应 >=1)')
evs = [m.get('txt') for m in sent_msgs if m.get('t') == 'evt']
print('   事件:', evs)

# ---------- 测 C：真实 build_state 带 ex ----------
print()
print('--- C. build_state 携带代币/道具 ---')
now = 1.0
st = core.build_state(now)
print('   state 字段:', sorted(st.keys()))
print('   有 ex 扩展:', 'ex' in st)
if 'ex' in st:
    for k, v in list(st['ex'].items())[:4]:
        print('     pid=%s -> %s' % (k, v))

# ---------- 测 D：真实 handle 处理 buy ----------
print()
print('--- D. 真实 handle 处理购买 ---')
sent_msgs.clear()
core._fc_coin = {1: 5}
core.handle(CONNS[1], {'t': 'buy', 'item': 'shield'}, 5.0)
shop_msgs = [m for m in sent_msgs if m.get('t') == 'shop']
pe = shop_msgs[-1] if shop_msgs else {}
print('   最近一条 shop:', pe or '无')
ok_d = bool(pe.get('ok')) and core._fc_coin.get(1) == 2 \
    and (core._fc_items.get(1) or {}).get('shield') == 1
print('   剩余代币:', core._fc_coin.get(1), '(应 2)')
print('   持有:', core._fc_items.get(1), '(应含 shield:1)')
print('   ↓ 购买链路通过:', ok_d)

# D2：代币不足
sent_msgs.clear()
core._fc_coin = {1: 1}
core.handle(CONNS[1], {'t': 'buy', 'item': 'shield'}, 5.1)
bad = [m for m in sent_msgs if m.get('t') == 'shop']
print('   D2 代币不足:', bad[-1].get('err') if bad else '无',
      '/ 未扣币:', core._fc_coin.get(1) == 1)

# ---------- 测 E：真实 build_roster ----------
print()
print('--- E. build_roster 携带代币 ---')
rb = core.build_roster()
pe = [x for x in rb['ps'] if x['i'] == 1]
print('   pid=1 roster 项:', pe[0] if pe else '无')

# ---------- 测 G：真实 handle 透传 now（不吞原版消息）----------
print()
print('--- G. handle 透传原版分支 ---')
sent_msgs.clear()
core.handle(CONNS[1], {'t': 'err_typing', 'n': 2}, 6.0)
print('   err_typing 生效:', core.players[1].errors, '(应 2)')

# ---------- 测 F：真实 NetServer 广播地址 ----------
print()
print('--- F. 真实 NetServer 广播目标 ---')
NS = main.NetServer
print('   broadcast_beacon 已被替换:', NS.broadcast_beacon.__code__.co_filename)
print('   补丁 common 里的广播地址:', C._broadcast_targets())

print()
print('=' * 64)
print('端到端验证完成')
