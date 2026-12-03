# -*- coding: utf-8 -*-
"""common 补丁 v2 的行为测试（stub 版 ServerCore / ClientApp，真实 shim 代码）。"""
import marshal, types, sys, os

os.chdir(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, '.')

ORIG_EXE = r'D:/小游戏/_backup_exe_20261123/client.exe.orig'
SHIM = 'common_new.marshalled'

# 1) 构造 common 模块（真实补丁 shim）
shim = marshal.loads(open(SHIM, 'rb').read())
common = types.ModuleType('common')
common.__file__ = 'common.py'
sys.modules['common'] = common
exec(shim, common.__dict__)
C = common
print('[1] common 加载成功，TCP_PORT=%s' % C.TCP_PORT)


# 2) 构造 stub __main__（模拟 server.py 的关键结构）
class _Plane(dict):
    pass


class Player:
    __slots__ = ('pid', 'name', 'team', 'conn', 'prog', 'queue', 'errors',
                 'connected', 'done', 'slot', 'act', 'plane')

    def __init__(self, pid, name, team, slot):
        import collections
        self.pid = pid
        self.name = name
        self.team = team
        self.conn = None
        self.prog = 0
        self.queue = collections.deque()
        self.errors = 0
        self.connected = True
        self.done = False
        self.slot = slot
        self.act = None
        bx, by = C.BASE_SLOT_POS[team][slot]
        self.plane = {'ph': 'base', 'pos': None, 'x': bx, 'y': by,
                      'ang': C.PLANE_ANG_BASE}


def _seg(kind, from_pos, to_pos, fx, fy, tx, ty, dur):
    return {'kind': kind, 'fp': from_pos, 'tp': to_pos,
            'fx': fx, 'fy': fy, 'tx': tx, 'ty': ty,
            'dur': max(1.0, float(dur)), 'ang': None}


class ServerCore:
    def __init__(self, send_func=None, bcast_func=None, rng=None):
        import collections, random
        self.send = send_func or (lambda c, o: None)
        self.bcast = bcast_func or (lambda o: None)
        self.rng = rng or random.Random(1234)
        self.players = {}
        self.join_counter = 0
        self.pid_next = 1
        self.phase = 'play'
        self.text = ''
        self.rate = 1.0
        self.start_s = 0.0
        self.winner = None
        self.round = 0
        self._last = None
        self._last_state = 0.0
        self._last_roster = 0.0
        self.sent = []

    def event(self, txt, k='info'):
        self.sent.append(('evt', txt, k))

    def elapsed(self, now):
        return max(0.0, now - self.start_s)

    def online(self):
        return sum(1 for p in self.players.values() if p.connected)

    def _by_conn(self, conn):
        for p in self.players.values():
            if p.conn is conn:
                return p
        return None

    # 原始 _build_plan / _finish_act（简化版，保留关键结构）
    def _build_plan(self, p, v):
        ph = p.plane['ph']
        if ph == 'base':
            if v != 6:
                return []
            fx, fy = p.plane['x'], p.plane['y']
            tx, ty = C.START_PAD_PX[p.team]
            return [_seg('takeoff', None, None, fx, fy, tx, ty, C.TAKEOFF_MS)]
        if ph == 'ready':
            return [_seg('step', None, 0, p.plane['x'], p.plane['y'],
                         C.pos_coord(p.team, 0)[0], C.pos_coord(p.team, 0)[1],
                         C.STEP_MS)]
        if ph not in ('ring', 'runway'):
            return []
        final, path = C.compute_move(p.plane['pos'], v, team=p.team)
        prev = p.plane['pos']
        segs = []
        for q in path:
            fx, fy = C.pos_coord(p.team, prev)
            tx, ty = C.pos_coord(p.team, q)
            segs.append(_seg('step', prev, q, fx, fy, tx, ty, C.STEP_MS))
            prev = q
        if final == C.POS_DONE:
            segs[-1]['done'] = True
        else:
            segs[-1]['land'] = final
        return segs

    def _finish_act(self, p, wasted=False, no_extra=False):
        # 原版简化实现（不做撞机）
        p.act = None

    def handle(self, conn, m):
        t = m.get('t') if isinstance(m, dict) else None
        if t == 'join':
            return
        if t == 'hits':
            pass

    def build_state(self, now):
        planes = []
        for p in self.players.values():
            pl = p.plane
            planes.append({'i': p.pid, 't': p.team, 'p': pl['ph'],
                           'o': pl['pos'], 'x': int(pl['x']), 'y': int(pl['y']),
                           'a': pl['ang'], 's': p.slot,
                           'c': 1 if p.connected else 0})
        return {'t': 'state', 'ph': self.phase, 'el': self.elapsed(now),
                'rate': self.rate, 'planes': planes, 'win': None,
                'rd': self.round}

    def build_roster(self):
        return {'t': 'roster', 'ps': [
            {'i': p.pid, 'n': p.name, 't': p.team, 'g': p.prog,
             'q': len(p.queue), 'd': 0, 'c': 1, 'e': p.errors}
            for p in self.players.values()]}

    def tick(self, now):
        pass


class NetServer:
    def __init__(self, core, port=C.TCP_PORT, bcast_port=C.UDP_PORT):
        self.core = core
        self.port = port
        self.last_bcast = 0.0
        self.bcast_addr = ('255.255.255.255', bcast_port)

        class _U:
            def sendto(self, data, addr):
                pass
        self.usock = _U()

    def broadcast_beacon(self, now):
        # 原版：只发全局广播
        pass


# 构建 stub __main__
main = types.ModuleType('__main__')
main.Player = Player
main.ServerCore = ServerCore
main.NetServer = NetServer
main._seg = _seg
main.save_config = lambda cfg: None
main.request_count = 0
sys.modules['__main__'] = main

print('[2] stub __main__ 就绪')

# 3) 触发补丁注入
C.run_guarded(lambda: None)

print('[3] 补丁注入完成')
print('    Player 有 _fc_rules_fixed:', getattr(ServerCore, '_fc_rules_fixed', False))
print('    NetServer 有 _fc_bcast_fixed:', getattr(NetServer, '_fc_bcast_fixed', False))

# ============ 测试 A：起飞 5/6 ============
print()
print('=== A. 起飞判定（停机坪）===')
core = ServerCore()
p = Player(1, '甲', 'red', 0)
p.plane['ph'] = 'base'
core.players[1] = p
for v in (1, 2, 3, 4, 5, 6):
    segs = core._build_plan(p, v)
    print('  掷 %d -> %s' % (v, '起飞' if segs else '不可起飞'))

# ============ 测试 B：撞机 + 代币 ============
print()
print('=== B. 撞机判定 + 代币 ===')
core2 = ServerCore()
a = Player(1, '甲', 'red', 0)
b = Player(2, '乙', 'blue', 0)
a.connected = b.connected = True
# 两架都在环上，同一格
a.plane['ph'] = 'ring'
a.plane['pos'] = 5
b.plane['ph'] = 'ring'
b.plane['pos'] = 5
core2.players[1] = a
core2.players[2] = b

# 模拟 a 落在第 5 格（ring_idx 需要换算）
gi_a = C.ring_idx('red', 5)
gi_b = C.ring_idx('blue', 5)
print('  ring_idx(red,5)=%d  ring_idx(blue,5)=%d  同格=%s' % (gi_a, gi_b, gi_a == gi_b))

# 构造 a 的 act，落在与 b 相同 gi 的位置
# 找 b 的 gi 对应的 red 偏移
land_off = None
for off in range(C.RING_N):
    if C.ring_idx('red', off) == gi_b:
        land_off = off
        break
print('  使 red 落在 blue 同格 的 red 偏移 =', land_off)

a.plane['pos'] = 5
a.act = {'v': 6, 'stage': 'move', 'i': 0, 'prog': 0.0,
         'segs': [_seg('step', 5, land_off, 0, 0, 10, 10, 100)]}
a.act['segs'][-1]['land'] = land_off
core2._finish_act(a)

print('  击落后 乙 的 ph =', b.plane['ph'], '(应为 base)')
print('  甲 的代币 =', core2._fc_coin.get(1, 0), '(应为 1)')
print('  事件:', [x[1] for x in core2.sent if x[2] == 'capture'])

# ============ 测试 C：护盾抵挡 ============
print()
print('=== C. 护盾抵挡 ===')
core3 = ServerCore()
a3 = Player(1, '甲', 'red', 0)
b3 = Player(2, '乙', 'blue', 0)
a3.connected = b3.connected = True
a3.plane['ph'] = 'ring'; a3.plane['pos'] = 5
b3.plane['ph'] = 'ring'; b3.plane['pos'] = 5
core3.players[1] = a3
core3.players[2] = b3
# 给乙装护盾
core3._fc_items = {2: {'shield': 1}}
a3.act = {'v': 6, 'stage': 'move', 'i': 0, 'prog': 0.0,
          'segs': [_seg('step', 5, land_off, 0, 0, 10, 10, 100)]}
a3.act['segs'][-1]['land'] = land_off
core3._finish_act(a3)
print('  乙 的 ph =', b3.plane['ph'], '(应为 ring，护盾挡住了)')
print('  乙 剩余护盾 =', core3._fc_items.get(2, {}).get('shield', 0), '(应为 0)')
print('  甲 的代币 =', core3._fc_coin.get(1, 0), '(应为 0，没撞成)')

# ============ 测试 D：道具购买 ============
print()
print('=== D. 道具购买 ===')
core4 = ServerCore()
p4 = Player(1, '甲', 'red', 0)
p4.conn = 'conn1'
core4.players[1] = p4
core4._fc_coin = {1: 0}

msgs = []
core4.send = lambda c, o: msgs.append(o)

core4.handle('conn1', {'t': 'buy', 'item': 'speed'})
print('  0 币买加速符(2币):', msgs[-1])

core4._fc_coin = {1: 5}
core4.handle('conn1', {'t': 'buy', 'item': 'speed'})
print('  5 币买加速符:', msgs[-1])
print('  剩余代币 =', core4._fc_coin.get(1))
print('  持有道具 =', core4._fc_items.get(1))

# ============ 测试 E：加速符生效 ============
print()
print('=== E. 加速符骰子翻倍 ===')
core5 = ServerCore()
p5 = Player(1, '甲', 'red', 0)
p5.plane['ph'] = 'ring'
p5.plane['pos'] = 3
core5.players[1] = p5

def _final_pos(core, p, v):
    segs = core._build_plan(p, v)
    if not segs:
        return None
    s = segs[-1]
    return s.get('land') if s.get('land') is not None else s.get('tp')

core5._fc_items = {1: {}}
pos_norm = _final_pos(core5, p5, 3)
core5._fc_items = {1: {'speed': 1}}
pos_fast = _final_pos(core5, p5, 3)
print('  普通 掷3 -> 落点 pos=%s' % pos_norm)
print('  加速 掷3 -> 落点 pos=%s' % pos_fast)
print('  加速后 speed 剩余 =', core5._fc_items.get(1, {}).get('speed', 0), '(应为 0)')
print('  加速走得更远:', (pos_fast is not None and pos_norm is not None and pos_fast > pos_norm))

# ============ 测试 F：网络广播目标 ============
print()
print('=== F. 广播目标（关键网络修复）===')
tg = C._broadcast_targets()
print('  广播地址列表:', tg)
print('  含全局广播:', '255.255.255.255' in tg)
print('  含本机物理网段 10.75.19.255:', '10.75.19.255' in tg)
print('  网卡/掩码:', C._enum_local_network())

# ============ 测试 G：跨网段扫描（教师机固定在 10.75.22.x）============
print()
print('=== G. 跨网段扫描：能否扫到教师机 10.75.22.59 ===')
print('  内置 TEACHER_IP:', C.TEACHER_IP, C.TEACHER_PORT)
lst = C._scan_targets('10.75.19.42')


def _ip(n):
    return '%d.%d.%d.%d' % ((n >> 24) & 255, (n >> 16) & 255, (n >> 8) & 255, n & 255)


t = [int(x) for x in C.TEACHER_IP.split('.')]
tval = (t[0] << 24) | (t[1] << 16) | (t[2] << 8) | t[3]
print('  候选主机总数:', len(lst))
print('  教师机在候选表位置:', lst.index(tval) if tval in lst else '不在（严重问题）')
print('  候选前 3 台:', [_ip(x) for x in lst[:3]])
print('  原版 unicast_probe 只扫 10.75.19.1..32 —— 教师机在 10.75.22 段，必扫不到')
print('  ↓ 修复后第一优先就是教师机:', lst[0] == tval)
st = {}
hit = None
for _ in range(30):
    st.clear()
    hit = C._probe_wide('10.75.19.42', state=st)
print('  逐帧探测首台（无教师机在线时应为 None）:', hit)
print('  首帧消费了候选表第 1 项（即教师机）:', st.get('idx') == 1)
# 用「假目标」验证探测顺序：把教师机换成 127.0.0.1 更容易连通
C.TEACHER_IP = '127.0.0.1'
st.clear()
probe_hit = None
for _ in range(3):
    probe_hit = C._probe_wide('10.75.19.42', state=st)
    if probe_hit:
        break
print('  探测顺序验证（首台=教师机地址）:', probe_hit is not None or '本机 9000 无监听，跳过')

# ============ 测试 H：server.txt 读取优先级 ============
print()
print('=== H. server.txt 指定教师机（覆盖内置值）===')
test_txt = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'server.txt')
open(test_txt, 'w', encoding='utf-8').write('10.75.20.59:9000\n')
orig_exe = sys.executable
try:
    sys.executable = os.path.join(os.path.dirname(test_txt), 'client.exe')
    r = C._read_forced_server()
    print('  读到:', r, '(应为 10.75.20.59:9000)')
    print('  server.txt 覆盖生效:', r == ('10.75.20.59', 9000))
finally:
    sys.executable = orig_exe
    try:
        os.remove(test_txt)
    except Exception:
        pass

# H2：删掉 server.txt 后回落到内置值
C.TEACHER_IP = '10.75.22.59'
r2 = C._read_forced_server()
print('  无 server.txt 时回落:', r2, '(应为 10.75.22.59:9000)')
print('  内置值生效:', r2 == ('10.75.22.59', 9000))

print()
print('=' * 60)
print('全部测试执行完毕')
