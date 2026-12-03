# uncompyle6 version 3.9.2
# Python bytecode version base 3.7.0 (3394)
# Decompiled from: Python 3.7.16 (default, Jan 17 2023, 16:06:28) [MSC v.1916 64 bit (AMD64)]
# Embedded file name: common.py
"""打字飞行棋 · 公共模块（教师端/学生端共用）
包含：常量、标准飞行棋棋盘几何（15×15 十字棋盘）、规则计算、协议编解码、打字追踪器。
"""
import json, math, os, struct, sys, time

def _enable_hidpi():
    """声明 Windows DPI 感知（防高分屏缩放导致 exe 窗口被系统位图放大）。
    v9.3.8 三重强化（对齐 python.exe / 塔防作品在台式机上的行为）：
      1) 优先 Win10 1703+ 的 SetProcessDpiAwarenessContext(PerMonitorAwarenessV2)
         —— 这是 python.exe 自身清单声明的方式，兼容性最好；
      2) 回退 shcore.SetProcessDpiAwareness(PER_MONITOR_AWARE)；
      3) 最后回退 user32.SetProcessDPIAware()（Vista+）。
    需在创建任何窗口前调用（两端已保证：模块导入期 + set_mode 前各一次）。
    非 Windows 静默跳过。"""
    if sys.platform != "win32":
        return
    try:
        import ctypes
        try:
            ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
            return
        except Exception:
            pass

        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except Exception:
            ctypes.windll.user32.SetProcessDPIAware()

    except Exception:
        pass


def get_dpi_awareness_info():
    """查询本进程当前 DPI 感知状态与系统缩放（自检/诊断用）。
    返回 dict；非 Windows 返回 {"available": False}。"""
    info = {"available": False}
    if sys.platform != "win32":
        info["error"] = "非 Windows 平台"
        return info
    try:
        import ctypes
        try:
            ctx = ctypes.windll.user32.GetThreadDpiAwarenessContext()
            v = ctypes.windll.user32.GetAwarenessFromDpiAwarenessContext(ctx)
            info["awareness"] = int(v)
        except Exception as e:
            try:
                info["awareness_err"] = str(e)
            finally:
                e = None
                del e

        try:
            hdc = ctypes.windll.user32.GetDC(0)
            dpi = ctypes.windll.gdi32.GetDeviceCaps(hdc, 88)
            ctypes.windll.user32.ReleaseDC(0, hdc)
            info["system_dpi"] = int(dpi)
            info["scale_pct"] = round(dpi / 96.0 * 100)
        except Exception as e:
            try:
                info["dpi_err"] = str(e)
            finally:
                e = None
                del e

        info["available"] = True
    except Exception as e:
        try:
            info["error"] = str(e)
        finally:
            e = None
            del e

    return info


if sys.platform == "win32":
    _enable_hidpi()
WINDOW_W, WINDOW_H = (1280, 920)
TOPBAR_H = 42
GRID_N = 30
BOARD_PAD_G = 7.2
CELL = 64
BOARD_SPACE = (GRID_N + 2 * BOARD_PAD_G) * CELL
SIDE_W = 270
SIDE_X = WINDOW_W - SIDE_W - 10
TEACHER_CROP_LO = 8.5 * CELL
TEACHER_CROP_SIDE = 27.4 * CELL
_avail_w = SIDE_X - 20 - 10
_avail_h = WINDOW_H - TOPBAR_H - 8
BOARD_SIZE = min(_avail_w, _avail_h)
BOARD_X = 20 + (_avail_w - BOARD_SIZE) // 2
BOARD_Y = TOPBAR_H + (WINDOW_H - TOPBAR_H - BOARD_SIZE) // 2
TEACHER_SCALE = BOARD_SIZE / TEACHER_CROP_SIDE
TYPEBAR_H = 118
VIEW_X, VIEW_Y = 0, TOPBAR_H
VIEW_W = 1000
VIEW_H = WINDOW_H - TYPEBAR_H - TOPBAR_H
CAM_SCALE = 1.0
CAM_BOARD = int(BOARD_SPACE * CAM_SCALE)
DICE_Y = BOARD_Y
DICE_H = 140
TEAM_Y = DICE_Y + DICE_H + 8
LOG_Y = TEAM_Y
LOG_H = 300
TEAM_Y2 = LOG_Y + LOG_H + 8
STATUS_Y = BOARD_Y + BOARD_SIZE + 6

def cam_center_for(app, now=None):
    """客户端摄像机中心（设计像素坐标）。
    - 己机在外环/跑道/中心：以己机坐标为中心
    - 己机在机场(base)/起点待命(ready)：锚定本队起点圆
    - 己机已到达(done)或还没进入对局：锚定本队起点圆（观战视角）
    返回值由 clamp_cam 保证在棋盘边界内。
    """
    pl = app.planes.get(app.pid)
    team = app.team
    anchor_pad = True
    if pl is not None:
        if pl.get("p") in ('r', 'u'):
            anchor_pad = False
            cx, cy = pl["x"], pl["y"]
        else:
            if pl.get("p") == "d":
                anchor_pad = True
            else:
                anchor_pad = True
    if anchor_pad:
        cx, cy = START_PAD_PX[team] if team in START_PAD_PX else CENTER
    return (
     cx, cy)


def clamp_cam(cx, cy):
    """把摄像机中心限制在可显示范围内，返回 (cx, cy, sub_topleft_x, sub_topleft_y)。
    可显示范围 = 预缩放大图 [CAM_BOARD] 内切一个 VIEW_W×VIEW_H 视口。
    图不够大时（CAM_BOARD < VIEW_*)：居中并补黑边。
    """
    big = CAM_BOARD
    vw, vh = min(VIEW_W, big), min(VIEW_H, big)
    max_tl_x = max(0, big - vw)
    max_tl_y = max(0, big - vh)
    tlx = cx * CAM_SCALE - vw / 2
    tly = cy * CAM_SCALE - vh / 2
    tlx = max(0, min(max_tl_x, tlx))
    tly = max(0, min(max_tl_y, tly))
    off_x = (VIEW_W - vw) // 2 if big < VIEW_W else 0
    off_y = (VIEW_H - vh) // 2 if big < VIEW_H else 0
    return (tlx, tly, vw, vh, off_x, off_y)


TCP_PORT = 9000
UDP_PORT = 9100
BCAST_INTERVAL = 2.0
MAX_PLAYERS = 80
NAME_MAX = 5
CHARS_PER_ROLL = 10
STEP_MS = 640.0
JUMP_MS = 1120.0
FLY_MS = 1800.0
DICE_MS = 900.0
TAKEOFF_MS = 1000.0
MIN_RATE, MAX_RATE = (0.1, 3.0)
WIN_PLANES = 4
MAX_TEXT = 50000
TEAM_ORDER = [
 "red", "green", "yellow", "blue"]
TEAM_CN = {'red': '"红队"', 'green': '"绿队"', 'yellow': '"黄队"', 'blue': '"蓝队"'}
TEAM_RGB = {
 'red': (227, 66, 52), 
 'green': (67, 176, 106), 
 'yellow': (246, 190, 0), 
 'blue': (0, 121, 193)}
TEAM_RGB_DARK = {
 'red': (158, 42, 30), 
 'green': (40, 116, 68), 
 'yellow': (186, 138, 0), 
 'blue': (0, 84, 138)}
TEAM_RGB_LIGHT = {t: tuple((int(c[i] + (255 - c[i]) * 0.6) for i in range(3))) for t, c in TEAM_RGB.items()}
SKY_BG = (176, 214, 250)
SKY_BG_DEEP = (158, 205, 247)
PHASE_BASE, PHASE_RING, PHASE_RUNWAY, PHASE_DONE = ('base', 'ring', 'runway', 'done')
import math as _math
_V8_PETAL = [
 (7.5, 1.42), (6.68, 1.41), (5.87, 1.41), (4.99, 1.71), (4.62, 2.58), (4.62, 3.4), 
 (4.98, 4.28), 
 (4.25, 5.0), (3.38, 4.64), (2.58, 4.64), (1.71, 5.0), (1.41, 5.87), 
 (1.41, 6.68), 
 (1.43, 7.48), (1.41, 8.27), (1.41, 9.07), (1.71, 9.94), (2.58, 10.3), 
 (3.38, 10.3), 
 (4.25, 9.94), (4.98, 10.67), (4.62, 11.55), (4.62, 12.36), (4.98, 13.23), 
 (5.87, 13.54), 
 (6.68, 13.54), (7.51, 13.52), (8.32, 13.54), (9.14, 13.54), (10.02, 13.24), 
 (10.38, 12.36), 
 (10.38, 11.55), (10.02, 10.67), (10.75, 9.93), (11.62, 10.3), (12.42, 10.3), 
 (13.29, 9.94), 
 (13.59, 9.07), (13.59, 8.27), (13.57, 7.47), (13.59, 6.68), (13.59, 5.87), 
 (13.29, 5.0), 
 (12.42, 4.64), (11.62, 4.64), (10.75, 5.01), (10.03, 4.28), (10.38, 3.4), 
 (10.38, 2.58), 
 (10.02, 1.71), (9.14, 1.41), (8.32, 1.41)]
_PETAL_K = 2.0
_V91_OFF = 7.2

def _V(u, v=0.0):
    """v8 坐标 -> v9.1 大图坐标：×2 放大后整体平移居中。"""
    return (
     u * _PETAL_K + _V91_OFF, v * _PETAL_K + _V91_OFF)


def _gen_ring_cells():
    """沿 v8 花瓣路径（×2）按累计弧长均匀重采样 100 格。返回 [(cu, cv), ...]。
    下标 0 与 v8 编号 1 同源（底边、蓝队起飞格附近），逆时针。"""
    path = [_V(u, v) for u, v in _V8_PETAL]
    seg = [_math.hypot(path[i][0] - path[i - 1][0], path[i][1] - path[i - 1][1]) for i in range(52)]
    total = sum(seg)
    acc = [0.0]
    for d in seg:
        acc.append(acc[-1] + d)

    def sample(f):
        s = f * total
        for i in range(52):
            if s <= acc[i + 1]:
                t = 0.0 if acc[i + 1] == acc[i] else (s - acc[i]) / (acc[i + 1] - acc[i])
                a, b = path[i], path[(i + 1) % 52]
                return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)

        return path[0]

    cells = [sample(i / 100.0) for i in range(100)]
    if not (len(cells) == 100 and len(set(cells)) == 100):
        raise AssertionError
    ds = [_math.hypot(cells[i][0] - cells[(i + 1) % 100][0], cells[i][1] - cells[(i + 1) % 100][1]) for i in range(100)]
    assert max(ds) - min(ds) < 0.35, (min(ds), max(ds))
    return cells


RING_CELLS = _gen_ring_cells()
RING_N = len(RING_CELLS)
RING_COLORS = [('blue', 'yellow', 'green', 'red')[(i - 8) % 4] for i in range(RING_N)]
if not (len(RING_CELLS) == 100 and len(set(RING_CELLS)) == 100):
    raise AssertionError

def ring_idx(team, off):
    """本队环上偏移 off(0..99) -> 全局环格下标。off=0 即本队起飞格。"""
    return (_ENTRY_IDX[team] + off) % RING_N


ENTRY_NO = {
 'blue': 9, 'yellow': 34, 'green': 59, 'red': 84}
_ENTRY_IDX = {t: n - 1 for t, n in ENTRY_NO.items()}
assert all((RING_COLORS[_ENTRY_IDX[t]] == t for t in ENTRY_NO))
FLY_LEAP = 24
JUMP_STEP = 4
FLY_FROM_OFF = {t: 32 for t in TEAM_ORDER}
FLY_TO_OFF = {t: (FLY_FROM_OFF[t] + FLY_LEAP) % RING_N for t in TEAM_ORDER}
FLY_FROM_NO = {t: (ENTRY_NO[t] + FLY_FROM_OFF[t]) % RING_N or RING_N for t in TEAM_ORDER}
FLY_TO_NO = {t: (ENTRY_NO[t] + FLY_TO_OFF[t]) % RING_N or RING_N for t in TEAM_ORDER}
assert all(((FLY_FROM_NO[t] + FLY_LEAP) % RING_N == FLY_TO_NO[t] for t in TEAM_ORDER))
assert all((RING_COLORS[ring_idx(t, FLY_FROM_OFF[t])] == t for t in TEAM_ORDER))
assert all((RING_COLORS[ring_idx(t, FLY_TO_OFF[t])] == t for t in TEAM_ORDER))
assert all((RING_COLORS[ring_idx(t, FLY_TO_OFF[t] + JUMP_STEP)] == t for t in TEAM_ORDER))

def cell_px(c):
    """格中心坐标 (cu,cv) -> 棋盘设计像素坐标。"""
    return (
     c[0] * CELL, c[1] * CELL)


RUNWAY_N = 11
PLANE_ANG_BASE = 0
RING_LAST_OFF = 92
_ARM_STEP = 0.907
_ARM_END_D = 1.44
_ARM_DIRS = {
 'blue': ('v', -1), 
 'green': ('v', 1), 
 'yellow': ('h', -1), 
 'red': ('h', 1)}

def _runway_cells(team):
    axis, sgn = _ARM_DIRS[team]
    c = _V91_OFF + 15.0
    out = []
    for i in range(RUNWAY_N):
        d = _ARM_END_D + (RUNWAY_N - 1 - i) * _ARM_STEP
        if axis == "v":
            out.append((c, c + sgn * d))
        else:
            out.append((c + sgn * d, c))

    return out


RUNWAY = {t: [cell_px(c) for c in _runway_cells(t)] for t in TEAM_ORDER}

def _runway_selfcheck():
    """跑道自洽：逐格趋近中心；格距恒定；不与环格重叠；不落入机场矩形。
    （BASE_AREA 在下方才定义，故在模块尾部调用。）"""
    for _t in TEAM_ORDER:
        _rw = _runway_cells(_t)
        _cc = _V(7.5, 7.5)
        _ds = [_math.hypot(_cc[0] - x, _cc[1] - y) for x, y in _rw]
        assert all((_ds[i] > _ds[i + 1] for i in range(len(_ds) - 1))), _t
        assert abs(_ds[-1] - _ARM_END_D) < 1e-09, (_t, _ds[-1])
        _gaps = [_math.hypot(_rw[i + 1][0] - _rw[i][0], _rw[i + 1][1] - _rw[i][1]) for i in range(len(_rw) - 1)]
        assert max(_gaps) - min(_gaps) < 1e-09, (_t, _gaps)
        for _x, _y in _rw:
            for _r in RING_CELLS:
                assert _math.hypot(_x - _r[0], _y - _r[1]) > 0.5, (_t, _x, _y, _r)

            for _t2, (_bx, _by, _bw, _bh) in BASE_AREA.items():
                if _bx - 0.3 <= _x <= _bx + _bw + 0.3:
                    if _by - 0.3 <= _y <= _by + _bh + 0.3:
                        raise AssertionError((_t, _x, _y, _t2))


ENTRY = _ENTRY_IDX
CENTER = cell_px(_V(7.5, 7.5))
POS_DONE = RING_N + RUNWAY_N
SKY_COLOR = (182, 220, 251)
TK_FILE = "打字文本.txt"
BASE_AREA = {'blue':(_V(0.95, 0.95)) + (5.6, 5.6), 
 'red':(_V(11.25, 0.95)) + (5.6, 5.6), 
 'green':(_V(11.25, 11.25)) + (5.6, 5.6), 
 'yellow':(_V(0.95, 11.25)) + (5.6, 5.6)}
_BASE_C = {'blue':_V(2.35, 2.35), 
 'red':_V(12.65, 2.35),  'green':_V(12.65, 12.65), 
 'yellow':_V(2.35, 12.65)}
_BASE_D = 1.44
_BASE_SLOTS = {t: [(_BASE_C[t][0] - _BASE_D, _BASE_C[t][1] - _BASE_D), (_BASE_C[t][0] + _BASE_D, _BASE_C[t][1] - _BASE_D), (_BASE_C[t][0] - _BASE_D, _BASE_C[t][1] + _BASE_D), (_BASE_C[t][0] + _BASE_D, _BASE_C[t][1] + _BASE_D)] for t in TEAM_ORDER}

def base_slots(team):
    slots = [cell_px(c) for c in _BASE_SLOTS[team]]
    cx, cy = _BASE_C[team][0] * CELL, _BASE_C[team][1] * CELL
    for i in range(16):
        a = i * 2 * math.pi / 16 - math.pi / 4
        slots.append((cx + math.cos(a) * CELL * 1.6,
         cy + math.sin(a) * CELL * 1.6))

    return slots


BASE_SLOT_POS = {t: base_slots(t) for t in TEAM_ORDER}
_runway_selfcheck()
START_PAD = {
 'blue': (15.58, 10.12), 
 'red': (34.09, 15.61), 
 'green': (28.82, 34.09), 
 'yellow': (10.2, 28.78)}
START_PAD_PX = {t: cell_px(c) for t, c in START_PAD.items()}
PHASE_READY = "ready"

def pos_coord(team, pos):
    """棋子逻辑位置 pos -> 棋盘设计坐标。
    pos: 0..RING_N-1 环上 | RING_N..POS_DONE-1 本队跑道 | POS_DONE 中心(到达)。"""
    if pos < RING_N:
        return cell_px(RING_CELLS[ring_idx(team, pos)])
    if pos < POS_DONE:
        return RUNWAY[team][pos - RING_N]
    return CENTER


def cell_team(idx):
    """环格下标 idx 的颜色。"""
    return RING_COLORS[idx]


def compute_move(pos, steps, team=None):
    """从 pos 前进 steps 步（终点 pos=POS_DONE 需正好到达，多余步数反弹回退）。
    v9.3.2：环上 off=RING_LAST_OFF(92) 为最后一格，下一步转弯进本队跑道
    （off 92 -> pos=RING_N），不再绕行到起飞格旁瞬移。
    返回 (final_pos, 途经 pos 序列)。team 为 None 时退化为旧行为（仅测试用）。"""
    path = []
    p, direction = pos, 1
    for _ in range(steps):
        if p == POS_DONE:
            direction = -1
        else:
            if team is not None:
                if p == RING_LAST_OFF:
                    p = RING_N - 1
        p += direction
        path.append(p)

    return (
     p, path)


def extras_chain(team, final_pos, took_off=False):
    """落点附加移动链（仅环上 0..RING_N-1 触发，起飞落格不触发）：
    1. 踩中本队飞行格(off=32) -> 虚线飞跃 +24 到 off=56（本队落点），再跳同色 +4 到 60
    2. 落在本队色普通格 -> 跳 +4（v9.3.3：跳到下一个同色块，色环周期 4 格）；
       若恰好跳到飞行格 -> 再飞 +24 到 56 -> 再跳 +4
    注：off=92（直道口）不触发跳格，下一次掷骰自然转弯进跑道（v9.3.2）。
    返回 [(kind, from_pos, to_pos), ...]。"""
    if not final_pos >= RING_N:
        if took_off or final_pos == 0:
            return []
        chain = []

        def _color(off):
            return RING_COLORS[ring_idx(team, off)]

        if final_pos == FLY_FROM_OFF[team]:
            to = FLY_TO_OFF[team]
            chain.append(("fly", final_pos, to))
            chain.append(("jump", to, to + JUMP_STEP))
            return chain
        if final_pos == RING_LAST_OFF:
            return chain
    elif _color(final_pos) == team:
        j = final_pos + JUMP_STEP
        if j <= RING_LAST_OFF:
            chain.append(("jump", final_pos, j))
            if j == FLY_FROM_OFF[team]:
                to = FLY_TO_OFF[team]
                chain.append(("fly", j, to))
                chain.append(("jump", to, to + JUMP_STEP))
    return chain


def team_for_join(count):
    """按加入顺序分配：红→绿→黄→蓝 循环。count 为已加入人数。"""
    return TEAM_ORDER[count % 4]


class NetError(Exception):
    pass


def encode(obj) -> bytes:
    raw = json.dumps(obj, ensure_ascii=False, separators=(',', ':')).encode("utf-8")
    if len(raw) > 1000000:
        raise NetError("message too large")
    return struct.pack(">I", len(raw)) + raw


def decode_iter(buf: bytes):
    """从缓冲解码若干条完整消息，返回 (剩余缓冲, 消息列表)。"""
    msgs = []
    while len(buf) >= 4:
        n, = struct.unpack(">I", buf[None[:4]])
        if len(buf) < 4 + n:
            break
        msgs.append(json.loads(buf[4[:4 + n]].decode("utf-8")))
        buf = buf[(4 + n)[:None]]

    return (
     buf, msgs)


def clean_text(raw: str) -> str:
    """过滤控制字符与空白，但保留换行符与空格。
    v7：文本按导入的换行原样分行显示，换行本身不需要打（自动跳过）。
    v9.3.11：保留普通空格——此前 `ch.isspace()` 把空格也删了，导入英文
    文本后单词之间没有空格，既看不到也无法匹配打字。现在空格保留、
    需要按空格键打出；其余空白（制表符/全角空格/不间断空格等）仍过滤，
    连续空格压缩为一个。"""
    out = []
    pend = False
    for ch in raw:
        if ch == "\n":
            out.append(ch)
            pend = False
            continue
        elif ch != " " and not ch.isspace():
            if ord(ch) < 32:
                ch = " "
        elif ch == " ":
            pend = True
            continue
        if pend and out and out[-1] != "\n":
            out.append(" ")
        pend = False
        out.append(ch)

    text = "".join(out).strip("\n")
    while "\n\n\n" in text:
        text = text.replace("\n\n\n", "\n\n")

    return text[None[:MAX_TEXT]]


class TypingTracker:
    __doc__ = "打字进度追踪：位置、期望字符、校验。v9.3.5：字母区分大小写。\n    换行符自动跳过（不要求输入）。"

    def __init__(self, text=''):
        self.text = text
        self.pos = 0
        self._skip_newlines()

    def _skip_newlines(self):
        """跳过当前位置起的所有换行；打完自动从头循环。"""
        if not self.text:
            self.pos = 0
            return
        n = len(self.text)
        guard = 0
        while self.text[self.pos] == "\n":
            self.pos += 1
            if self.pos >= n:
                self.pos = 0
            guard += 1
            if guard > n:
                self.pos = 0
                break

    def expected(self):
        if self.pos < len(self.text):
            return self.text[self.pos]
        return ""

    def lines(self):
        """按导入文本的换行分行（v7：不滚动、原样分行显示）。
        返回 [(line_start, line_text), ...]；line_start 为该行在 text 中的
        起始下标，客户端据此把每行拆成 已打/未打 两段着色。"""
        out, start = [], 0
        if not self.text:
            return out
        for i, ch in enumerate(self.text):
            if ch == "\n":
                out.append((start, self.text[start[:i]]))
                start = i + 1

        out.append((start, self.text[start[:None]]))
        while out:
            out[-1][1] or out.pop()

        return out

    def feed(self, ch):
        """提交一个字符，正确返回 True 并前进；文本打完自动从头循环。
        遇到换行符位置会自动跳过（换行不需要打）。"""
        if not self.text:
            return False
        exp = self.expected()
        if exp:
            if ch == exp:
                self.pos += 1
                if self.pos >= len(self.text):
                    self.pos = 0
                self._skip_newlines()
                return True
        return False

    def remaining(self):
        return len(self.text) - self.pos


def _app_base_dir():
    """crash_log / picker_error 的落盘目录：打包后 = exe 所在目录，源码 = 脚本目录。"""
    import os
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))


CRASH_LOG = None

def log_crash(where, exc):
    """把一次崩溃的完整 traceback 追加写入 crash_log.txt（写不进去也不影响程序）。"""
    global CRASH_LOG
    import os, traceback
    try:
        if CRASH_LOG is None:
            CRASH_LOG = os.path.join(_app_base_dir(), "crash_log.txt")
        with open(CRASH_LOG, "a", encoding="utf-8") as f:
            f.write("\n===== %s %s =====\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), where))
            f.write("Python %s\n" % sys.version.split()[0])
            traceback.print_exception((type(exc)), exc, (exc.__traceback__), file=f)
    except OSError:
        pass


def run_guarded(fn, *args, **kwargs):
    """程序入口护栏：捕获一切未处理异常 → 写 crash_log.txt + 控制台打印 + 留窗。
    打包成 --noconsole 窗口 exe 时无控制台（stdin 为 None），只写 crash_log.txt；
    有交互终端时额外留窗等回车，避免报错一闪而过。SystemExit/KeyboardInterrupt 不吞。"""
    import traceback
    try:
        return fn(*args, **kwargs)
    except (KeyboardInterrupt, SystemExit):
        raise
    except BaseException as e:
        try:
            log_crash("程序崩溃（闪退原因，请把本文件发给开发者）", e)
            traceback.print_exc()
            try:
                if sys.stdin is not None:
                    if sys.stdin.isatty():
                        input("\n程序出错，详细报错已写入 crash_log.txt，按回车键关闭窗口...")
            except Exception:
                pass

            raise SystemExit(1)
        finally:
            e = None
            del e
