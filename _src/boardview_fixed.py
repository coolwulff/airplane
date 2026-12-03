# uncompyle6 version 3.9.2
# Python bytecode version base 3.7.0 (3394)
# Decompiled from: Python 3.7.16 (default, Jan 17 2023, 16:06:28) [MSC v.1916 64 bit (AMD64)]
# Embedded file name: boardview.py
"""共享渲染模块：标准飞行棋棋盘、飞机、骰子、字体、文本缓存。教师端/学生端通用。"""
import math, os, sys, pygame, common as C

# ==== BUGFIX 2026-11-23 =================================================
# 1) 闪退：导入的 txt 带 UTF-8 BOM / 零宽字符时，SDL2_ttf 渲染零宽文本
#    抛 pygame.error: Text has zero width。统一过滤并用空格兜底。
# 2) 打完卡住：打字栏只画当前行且超宽即 break，长行打完可见部分后
#    光标与剩余字符不再显示。在 clean_text 里按可视宽度自动折行。
_BAD_CHARS = frozenset([65279, 8203, 8204, 8205, 8206, 8207,
                        8288, 8289, 8290, 8291, 8292, 173,
                        6158, 1564])


def _bad_char(ch):
    o = ord(ch)
    if o in _BAD_CHARS:
        return True
    if 8232 <= o <= 8238 or 8294 <= o <= 8303:
        return True
    if 55296 <= o <= 57343:
        return True
    if o < 32 and ch not in ('\n', '\t'):
        return True
    return False


def safe_text(text):
    """过滤 BOM/零宽/控制字符；空文本用空格兜底，杜绝 zero width 异常。"""
    if not isinstance(text, str):
        text = str(text)
    text = ''.join((ch for ch in text if not _bad_char(ch) and ch not in '\r\n\t'))
    return text or ' '


def _char_units(ch):
    """可视宽度单位：中日韩/全角算 2，其余算 1。"""
    o = ord(ch)
    return 2 if o >= 4352 and (o <= 4447 or o >= 11904) else 1


def _wrap_line(line, limit=70):
    """按可视宽度折行：英文约 70 字母 / 中文约 35 字一行，优先在空格处断。"""
    out, buf, units, last_space = [], [], 0, -1
    for ch in line:
        w = _char_units(ch)
        if units + w > limit and buf:
            if last_space > 0 and ch != ' ':
                cut = last_space + 1
                out.append(''.join(buf[:cut]).rstrip(' '))
                buf = buf[cut:]
                units = sum((_char_units(c) for c in buf))
                last_space = -1
            else:
                out.append(''.join(buf).rstrip(' '))
                buf = []
                units = 0
                last_space = -1
        buf.append(ch)
        units += w
        if ch == ' ':
            last_space = len(buf) - 1
    if buf:
        out.append(''.join(buf).rstrip(' '))
    return [s for s in out if s]


def _install_text_fix():
    """给 common.clean_text 打补丁：教师端下发前清洗+折行，学生端兜底。"""
    try:
        import common as _C
        if getattr(_C, '_BUGFIX_TEXT', False):
            return
        _orig_clean = _C.clean_text

        def _clean_fixed(raw):
            txt = _orig_clean(raw)
            if not isinstance(txt, str):
                return txt
            txt = ''.join((ch for ch in txt if not _bad_char(ch)))
            lines = []
            for line in txt.split('\n'):
                lines.extend(_wrap_line(line))
            txt = '\n'.join(lines).strip('\n')
            return txt[:_C.MAX_TEXT]

        _C.clean_text = _clean_fixed
        _C._BUGFIX_TEXT = True
    except Exception:
        pass


_install_text_fix()
# ==== END BUGFIX ========================================================

ASSET_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets")
if not os.path.isdir(ASSET_DIR):
    _cand = os.path.join(os.path.dirname(sys.executable), "assets") if getattr(sys, "frozen", False) else None
    if _cand:
        if os.path.isdir(_cand):
            ASSET_DIR = _cand
FONT_CANDIDATES = ['C:/Windows/Fonts/msyh.ttc', 
 'C:/Windows/Fonts/msyhbd.ttc', 
 'C:/Windows/Fonts/simhei.ttf', 
 'C:/Windows/Fonts/simsun.ttc', 
 '/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc', 
 '/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc', 
 '/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc', 
 '/usr/share/fonts/truetype/arphic/uming.ttc']

def find_font():
    for p in FONT_CANDIDATES:
        if os.path.exists(p):
            return p


class Fonts:
    __doc__ = "带缓存的字体/文本渲染。"

    def __init__(self):
        self.path = find_font()
        self._fonts = {}
        self._surfaces = {}

    def get(self, size, bold=False):
        key = (
         size, bold)
        if key not in self._fonts:
            if self.path:
                f = pygame.font.Font(self.path, size)
                if bold:
                    f.set_bold(True)
            else:
                f = pygame.font.Font(None, size)
            self._fonts[key] = f
        return self._fonts[key]

    def render(self, text, size, color, bold=False):
        text = safe_text(text)
        key = (
         text, size, color, bold)
        if key not in self._surfaces:
            self._surfaces[key] = self.get(size, bold).render(text, True, color)
        return self._surfaces[key]

    def draw(self, surf, text, size, color, pos, bold=False, center=False, anchor='topleft'):
        img = self.render(text, size, color, bold)
        r = img.get_rect()
        if center:
            r.center = pos
        else:
            setattr(r, anchor, pos)
        surf.blit(img, r)
        return r


def load_planes():
    planes = {}
    for t in C.TEAM_ORDER:
        img = pygame.image.load(os.path.join(ASSET_DIR, f"plane_{t}.png")).convert_alpha()
        planes[t] = img

    return planes


def load_dice(team):
    faces = []
    for i in range(1, 7):
        img = pygame.image.load(os.path.join(ASSET_DIR, f"dice_{team}_{i}.png")).convert_alpha()
        faces.append(img)

    return faces


_SCALE = C.TEACHER_SCALE

def b2s(x, y):
    """棋盘设计坐标 -> 教师端窗口坐标（v9.3：内容裁剪缩放 + 偏移）。"""
    return (
     C.BOARD_X + (x - C.TEACHER_CROP_LO) * _SCALE,
     C.BOARD_Y + (y - C.TEACHER_CROP_LO) * _SCALE)


def _mix(c, w, k):
    """颜色向白色混合 k 比例"""
    return tuple((int(c[i] + (w[i] - c[i]) * k) for i in range(3)))


def _cell_rect(c):
    """格 (col,row) -> 屏幕 Rect"""
    x, y = b2s(c[0] * C.CELL, c[1] * C.CELL)
    s = C.CELL * _SCALE
    return (pygame.Rect(x, y, s, s), s)


def _draw_dashed_line(surf, color, p0, p1, dash=9, gap=7, width=3):
    """虚线段。"""
    x0, y0 = p0
    x1, y1 = p1
    d = math.hypot(x1 - x0, y1 - y0)
    if d < 1:
        return
    ux, uy = (x1 - x0) / d, (y1 - y0) / d
    t = 0.0
    while t < d:
        t2 = min(t + dash, d)
        pygame.draw.line(surf, color, (x0 + ux * t, y0 + uy * t), (
         x0 + ux * t2, y0 + uy * t2), width)
        t = t2 + gap


def _arrow(surf, color, frm, to, w=3, head=9):
    """带箭头线段（实线）。"""
    x0, y0 = frm
    x1, y1 = to
    pygame.draw.line(surf, color, (x0, y0), (x1, y1), w)
    ang = math.atan2(y1 - y0, x1 - x0)
    p1 = (x1 - math.cos(ang - 0.5) * head, y1 - math.sin(ang - 0.5) * head)
    p2 = (x1 - math.cos(ang + 0.5) * head, y1 - math.sin(ang + 0.5) * head)
    pygame.draw.polygon(surf, color, [(x1, y1), p1, p2])


def _star(surf, color, cx, cy, R):
    pts = []
    for k in range(10):
        rr = R * (1.0 if k % 2 == 0 else 0.45)
        a = -math.pi / 2 + k * math.pi / 5
        pts.append((cx + math.cos(a) * rr, cy + math.sin(a) * rr))

    pygame.draw.polygon(surf, color, pts)


def _plane_icon(surf, color, cx, cy, s, ang=0.0):
    """飞机剪影（多边形拼合），指向角度 ang（弧度，0=向右）。s 为尺寸。"""
    ca, sa = math.cos(ang), math.sin(ang)

    def rot(px_, py_):
        return (
         cx + px_ * s * ca - py_ * s * sa, cy + px_ * s * sa + py_ * s * ca)

    body = [
     rot(1.0, 0), rot(0.1, 0.32), rot(-0.65, 0.12), rot(-0.65, -0.12), rot(0.1, -0.32)]
    wing1 = [rot(0.35, 0.1), rot(-0.05, 0.95), rot(-0.45, 0.95), rot(-0.25, 0.1)]
    wing2 = [rot(0.35, -0.1), rot(-0.05, -0.95), rot(-0.45, -0.95), rot(-0.25, -0.1)]
    tail = [rot(-0.6, 0.1), rot(-1.0, 0.55), rot(-0.8, 0.08)]
    tail2 = [rot(-0.6, -0.1), rot(-1.0, -0.55), rot(-0.8, -0.08)]
    for poly in (body, wing1, wing2, tail, tail2):
        pygame.draw.polygon(surf, color, poly)


def _chevron(surf, color, x, y, horizontal, w=3):
    """走廊 chevron 箭头（飞行线路标）。horizontal=True 沿水平走廊，箭头朝 +x/+y。"""
    L = 11
    if horizontal:
        pts1 = [
         (
          x - L, y - 7), (x + 5, y), (x - L, y + 7)]
    else:
        pts1 = [
         (
          x - 7, y - L), (x, y + 5), (x + 7, y - L)]
    pygame.draw.polygon(surf, color, pts1)


def _dir_tri(surf, color, x, y, dx, dy, s):
    """指向 (dx,dy) 单位方向的小三角（飞行捷径方向标）。s 为尺寸。"""
    if dx:
        pts = [
         (
          x - dx * s, y - s * 0.62), (x + dx * s * 0.55, y),
         (
          x - dx * s, y + s * 0.62)]
    else:
        pts = [
         (
          x - s * 0.62, y - dy * s), (x, y + dy * s * 0.55),
         (
          x + s * 0.62, y - dy * s)]
    pygame.draw.polygon(surf, color, pts)


def _cloud(surf, cx, cy, s=1.0):
    """白色云朵装饰（三圆拼合 + 底板）。"""
    W_, A_ = ((255, 255, 255), 230)
    blobs = [(0, 0, 26), (26, 6, 20), (-26, 7, 18), (10, -12, 20), (-10, -11, 17)]
    for dx, dy, r in blobs:
        c = pygame.Surface((int(r * 2 * s) + 2, int(r * 2 * s) + 2), pygame.SRCALPHA)
        pygame.draw.circle(c, (W_[0], W_[1], W_[2], A_), (
         int(r * s) + 1, int(r * s) + 1), int(r * s))
        surf.blit(c, (cx + dx * s - r * s, cy + dy * s - r * s))


def _v8_scaled(cu, cv):
    """v8 花瓣格坐标 -> v9.1 大图坐标（×2 + 居中平移，与 common._V 一致）。"""
    K, OFF = (2.0, 7.2)
    return (cu * K + OFF, cv * K + OFF)


def build_board_surface():
    """v9：构建整张大棋盘表面（BOARD_SPACE x BOARD_SPACE 设计像素，1920x1920）。
    教师端整图缩小显示；客户端经摄像机裁剪局部显示。"""
    W = H = int(C.BOARD_SPACE)
    surf = pygame.Surface((W, H), pygame.SRCALPHA)
    top = (168, 212, 250)
    bot = (196, 228, 252)
    for i in range(H):
        k = i / max(1, H - 1)
        col = tuple((int(top[j] + (bot[j] - top[j]) * k) for j in range(3)))
        pygame.draw.line(surf, col, (0, i), (W, i))

    for fx, fy, s in ((0.03, 0.03, 1.1), (0.3, 0.015, 0.8), (0.55, 0.025, 1.0), (0.8, 0.015, 0.8),
                      (0.97, 0.03, 1.1), (0.02, 0.3, 0.7), (0.98, 0.32, 0.8), (0.05, 0.55, 0.9),
                      (0.5, 0.52, 0.7), (0.95, 0.55, 0.8), (0.02, 0.8, 0.7), (0.98, 0.82, 0.8),
                      (0.03, 0.97, 1.0), (0.3, 0.985, 0.8), (0.55, 0.97, 0.9), (0.8, 0.985, 0.8),
                      (0.97, 0.97, 1.0)):
        _cloud(surf, fx * W, fy * W, s * W / 1920.0)

    INK = (30, 30, 30)
    fonts = Fonts()
    cell = C.CELL

    def gpx(cu, cv):
        return (
         cu * C.CELL, cv * C.CELL)

    plane_deg = {
     'blue': 0, 'red': 90, 'green': 180, 'yellow': 270}
    for t in C.TEAM_ORDER:
        a = C.BASE_AREA[t]
        light = C.TEAM_RGB_LIGHT[t]
        dark = C.TEAM_RGB_DARK[t]
        gx, gy = a[0] * C.CELL, a[1] * C.CELL
        gw, gh = a[2] * cell, a[3] * cell
        pygame.draw.rect(surf, light, (gx, gy, gw, gh), border_radius=(int(cell * 0.3)))
        pygame.draw.rect(surf, dark, (gx, gy, gw, gh), 3, border_radius=(int(cell * 0.3)))
        for su, sv in C._BASE_SLOTS[t]:
            px_, py_ = gpx(su, sv)
            r = int(cell * 0.28)
            pygame.draw.circle(surf, (255, 255, 255), (int(px_), int(py_)), r)
            pygame.draw.circle(surf, dark, (int(px_), int(py_)), r, 2)

        px_, py_ = gpx(*C._BASE_C[t])
        _plane_icon(surf, dark, px_, py_, cell * 0.34, math.radians(plane_deg[t]))
        su, sv = C.START_PAD[t]
        px_, py_ = gpx(su, sv)
        r0 = int(cell * 0.38)
        pygame.draw.circle(surf, C.TEAM_RGB[t], (int(px_), int(py_)), r0)
        pygame.draw.circle(surf, (255, 255, 255), (int(px_), int(py_)), r0, 2)
        fonts.draw(surf, "起点", (max(8, int(cell * 0.2))), (255, 255, 255), (
         px_, py_),
          bold=True, center=True)
        e0 = C.RING_CELLS[C.ENTRY[t]]
        ex, ey = gpx(*e0)
        _draw_dashed_line(surf, (C.TEAM_RGB[t]), (px_, py_), (ex, ey), dash=7,
          gap=6,
          width=2)

    fly_idx = {C.ring_idx(t, C.FLY_FROM_OFF[t]): t for t in C.TEAM_ORDER}
    entry_idx = {C.ENTRY[t]: t for t in C.TEAM_ORDER}
    fly_ang = {'green': 180.0, 'red': 90.0, 'blue': 0.0, 'yellow': 270.0}
    for idx, (cu, cv) in enumerate(C.RING_CELLS):
        team = C.cell_team(idx)
        col = C.TEAM_RGB[team]
        cx_, cy_ = gpx(cu, cv)
        h = cell * 0.4
        rect = pygame.Rect(cx_ - h, cy_ - h, h * 2, h * 2)
        pygame.draw.rect(surf, col, rect, border_radius=(int(cell * 0.16)))
        pygame.draw.rect(surf, INK, rect, 2, border_radius=(int(cell * 0.16)))
        r = int(cell * 0.3)
        pygame.draw.circle(surf, (255, 255, 255), (int(cx_), int(cy_)), r)
        pygame.draw.circle(surf, INK, (int(cx_), int(cy_)), r, 2)
        if idx in fly_idx:
            t2 = fly_idx[idx]
            _plane_icon(surf, C.TEAM_RGB[t2], cx_, cy_, cell * 0.16, math.radians(fly_ang[t2]))

    for idx, t2 in entry_idx.items():
        cu, cv = C.RING_CELLS[idx]
        nxt = C.RING_CELLS[(idx + 1) % C.RING_N]
        cx_, cy_ = gpx(cu, cv)
        nx, ny = gpx(*nxt)
        ang = math.atan2(ny - cy_, nx - cx_)
        _plane_icon(surf, C.TEAM_RGB[t2], cx_, cy_, cell * 0.16, ang)

    for t in C.TEAM_ORDER:
        col = C.TEAM_RGB[t]
        p0 = gpx(*C.RING_CELLS[C.ring_idx(t, C.FLY_FROM_OFF[t])])
        p1 = gpx(*C.RING_CELLS[C.ring_idx(t, C.FLY_TO_OFF[t])])
        mx, my = (p0[0] + p1[0]) / 2, (p0[1] + p1[1]) / 2
        ccx, ccy = C.CENTER
        dx_, dy_ = p1[0] - p0[0], p1[1] - p0[1]
        Lc = math.hypot(dx_, dy_)
        bow = Lc * 0.13
        nx, ny = -dy_ / Lc, dx_ / Lc
        if (ccx - mx) * nx + (ccy - my) * ny < 0:
            bow = -bow
        pts = _draw_dashed_arc(surf, col, p0, p1, bow, dash=13,
          gap=10,
          width=3)
        tdx, tdy = _arc_tangent(pts, len(pts) - 1)
        a_end = math.atan2(tdy, tdx)
        tip = (p1[0] + tdx * 14, p1[1] + tdy * 14)
        l_ = (p1[0] + math.cos(a_end + 2.6) * 12, p1[1] + math.sin(a_end + 2.6) * 12)
        r_ = (p1[0] + math.cos(a_end - 2.6) * 12, p1[1] + math.sin(a_end - 2.6) * 12)
        pygame.draw.polygon(surf, col, [tip, l_, r_])
        n = len(pts)
        for k in (n * 2 // 5, n // 2, n * 3 // 5):
            ax, ay = pts[k]
            adx, ady = _arc_tangent(pts, k)
            _dir_tri(surf, col, ax, ay, adx, ady, cell * 0.24)

    ccs, cys = C.CENTER
    for t in C.TEAM_ORDER:
        col = C.TEAM_RGB[t]
        for px_, py_ in C.RUNWAY[t]:
            sx, sy = px_, py_
            h = cell * 0.4
            rect = pygame.Rect(sx - h, sy - h, h * 2, h * 2)
            pygame.draw.rect(surf, col, rect, border_radius=(int(cell * 0.16)))
            pygame.draw.rect(surf, INK, rect, 2, border_radius=(int(cell * 0.16)))
            pygame.draw.circle(surf, (255, 255, 255), (int(sx), int(sy)), int(cell * 0.3))
            pygame.draw.circle(surf, INK, (int(sx), int(sy)), int(cell * 0.3), 2)

        p0 = C.RUNWAY[t][0]
        midx2, midy2 = (p0[0] + ccs) / 2, (p0[1] + cys) / 2
        _arrow(surf, (255, 255, 255), p0, (midx2, midy2), w=3, head=10)

    R = cell * 1.9
    tri = [('blue', -90.0), ('red', 0.0), ('green', 90.0), ('yellow', 180.0)]
    for t, deg in tri:
        col = C.TEAM_RGB[t]
        a0 = math.radians(deg - 45)
        a1 = math.radians(deg + 45)
        pts = [(ccs, cys),
         (
          ccs + math.cos(a0) * R, cys + math.sin(a0) * R),
         (
          ccs + math.cos(a1) * R, cys + math.sin(a1) * R)]
        pygame.draw.polygon(surf, col, pts)
        pygame.draw.polygon(surf, INK, pts, 2)

    q = cell * 0.55
    pygame.draw.rect(surf, (21, 130, 200), (ccs - q, cys - q, q * 2, q * 2), border_radius=4)
    pygame.draw.rect(surf, INK, (ccs - q, cys - q, q * 2, q * 2), 3, border_radius=4)
    _plane_icon(surf, (255, 255, 255), ccs, cys, q * 0.62, 0.0)
    fonts.draw(surf, "终点", (max(10, int(cell * 0.24))), (255, 255, 255), (
     ccs, cys + q * 0.55),
      bold=True, center=True)
    for cu, cv, ddx, ddy in ((7.5, 12.4, 1, 0), (12.6, 7.5, 0, -1), (7.5, 2.4, -1, 0),
                             (2.4, 7.5, 0, 1)):
        x, y = gpx(*_v8_scaled(cu, cv))
        L = cell * 0.35
        pygame.draw.line(surf, (255, 255, 255), (
         x - ddx * L, y - ddy * L), (x + ddx * L, y + ddy * L), 4)
        ang = math.atan2(ddy, ddx)
        tip = (x + ddx * L, y + ddy * L)
        l_ = (tip[0] - math.cos(ang + 0.5) * 10, tip[1] - math.sin(ang + 0.5) * 10)
        r_ = (tip[0] - math.cos(ang - 0.5) * 10, tip[1] - math.sin(ang - 0.5) * 10)
        pygame.draw.polygon(surf, (255, 255, 255), [tip, l_, r_])

    return surf


def plane_stack_positions(planes_at_cell, scale=1.0):
    """同格多架飞机的堆叠偏移"""
    out = []
    n = len(planes_at_cell)
    for i, p in enumerate(planes_at_cell):
        if n == 1:
            out.append((0, 0))
        else:
            ring = i % 6
            row = i // 6
            a = ring * math.pi / 3 + 0.4
            out.append((math.cos(a) * 9 * scale, math.sin(a) * 9 * scale - row * 6 * scale))

    return out


def _arc_points(p0, p1, bow, n=32):
    """两点间弧线路径点：垂直于弦向偏移 bow（有符号），二次贝塞尔近似。
    bow>0 弧朝弦左侧（相对 p0->p1 方向）。"""
    x0, y0 = p0
    x1, y1 = p1
    mx, my = (x0 + x1) / 2, (y0 + y1) / 2
    dx, dy = x1 - x0, y1 - y0
    L = math.hypot(dx, dy)
    if L < 1:
        return [
         p0, p1]
    nx, ny = -dy / L, dx / L
    cx, cy = mx + nx * bow, my + ny * bow
    pts = []
    for i in range(n + 1):
        t = i / n
        a = (1 - t) * (1 - t)
        b = 2 * (1 - t) * t
        c_ = t * t
        pts.append((a * x0 + b * cx + c_ * x1,
         a * y0 + b * cy + c_ * y1))

    return pts


def _draw_dashed_arc(surf, color, p0, p1, bow, dash=13, gap=10, width=3):
    """虚线弧：沿贝塞尔弧长参数化画等长虚线段。"""
    pts = _arc_points(p0, p1, bow)
    seg = []
    total = 0.0
    for i in range(len(pts) - 1):
        d = math.hypot(pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1])
        seg.append(d)
        total += d

    if total < 1:
        return pts

    def point_at(s):
        acc = 0.0
        for i, d in enumerate(seg):
            if acc + d >= s:
                r = 0.0 if d < 1e-09 else (s - acc) / d
                ax, ay = pts[i]
                bx, by = pts[i + 1]
                return (ax + (bx - ax) * r, ay + (by - ay) * r)
            acc += d

        return pts[-1]

    t = 0.0
    while t < total:
        t2 = min(t + dash, total)
        a_ = point_at(t)
        b_ = point_at(t2)
        pygame.draw.line(surf, color, a_, b_, width)
        t = t2 + gap

    return pts


def _arc_tangent(pts, idx):
    """弧上 idx 处的单位切向。"""
    i0 = max(0, idx - 1)
    i1 = min(len(pts) - 1, idx + 1)
    dx, dy = pts[i1][0] - pts[i0][0], pts[i1][1] - pts[i0][1]
    L = math.hypot(dx, dy)
    if L < 1e-09:
        return (1.0, 0.0)
    return (
     dx / L, dy / L)
