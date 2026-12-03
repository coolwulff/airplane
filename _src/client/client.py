# uncompyle6 version 3.9.2
# Python bytecode version base 3.7.0 (3394)
# Decompiled from: Python 3.7.16 (default, Jan 17 2023, 16:06:28) [MSC v.1916 64 bit (AMD64)]
# Embedded file name: client.py
"""打字飞行棋 · 学生端（客户端）
- 自动扫描教师机（UDP 广播 + 本网段单播探测）+ 已保存地址直连
- 输名字界面（≤5字符）→ 打字主界面
- 打字区模仿「金山打字通」：白底文本区、当前字符蓝色高亮、已打变色，
  底部统计条（时间/速度/进度/正确率）。
- v7：中文输入走系统 IME 组合输入（TEXTINPUT 事件），拼音串不占用
  输入框显示——SDL_IME_SHOW_UI=1 让候选窗跟随光标，组合中的拼音
  不进入打字/昵称文本。
- v9.3.13（融合「打字塔防对抗赛」客户端的输入法方案）：
  ① 预选词拼音显示：消费 TEXTEDITING 事件，组合中的拼音串自绘在
    打字栏上方 / 名字框内（黄色带下划线）——即使系统候选框不显示，
    玩家也看得到自己敲的拼音；
  ② 输入法候选窗位置可调：每帧把锚点矩形告诉系统输入法
    （set_text_input_rect），x 跟随真实打字/输入光标，y 用常量
    IME_ANCHOR_Y 锚到打字栏上方（候选框不压进打字文本区挡字）；
  ③ 调用输入法双保险：环境变量 SDL_IME_SHOW_UI=1 之外，再用
    ctypes 直接调 SDL_SetHint 强制开启（部分 SDL 版本只设环境
    变量不生效）；
  ④ 组合期保护：拼音组合中 / 刚上屏 0.4 秒内，回车=选词、
    退格=删拼音，归输入法处理，不触发加入对局等业务动作。
"""
import argparse, json, os, socket, sys, time

def _enable_hidpi():
    """v9.3.8：改调 common 公共版（三重 API 强化 + 模块导入期已先声明一次）。"""
    C._enable_hidpi()


os.environ.setdefault("SDL_IME_SHOW_UI", "1")
import pygame, common as C
CONFIG_PATH = os.path.join(os.path.expanduser("~"), ".flyingchess_client.json")

def _force_ime_hints():
    """v9.3.13：用 ctypes 直接调 SDL_SetHint 强制开启「显示输入法 UI」
    (SDL_IME_SHOW_UI=1)。实测部分 Windows / SDL 版本上只设环境变量不
    生效（SDL 提示读取时机差异），直接写 SDL 提示更可靠；旧版 SDL 不
    认识该提示会自动忽略，不影响运行。（移植自「打字塔防对抗赛」）"""
    try:
        import ctypes, glob as _glob
        pdir = os.path.dirname(pygame.__file__)
        candidates = [
         os.path.join(pdir, "SDL2.dll")]
        candidates += _glob.glob(os.path.join(pdir, ".libs", "*SDL2*"))
        candidates += _glob.glob(os.path.join(pdir, "pygame.libs", "*SDL2*"))
        candidates += ["SDL2.dll"] if os.name == "nt" else [
         "libSDL2-2.0.so.0", "libSDL2-2.0.so"]
        lib = None
        for path in candidates:
            try:
                lib = ctypes.CDLL(path)
                break
            except OSError:
                continue

        if lib is None:
            return
        lib.SDL_SetHint.argtypes = [
         ctypes.c_char_p, ctypes.c_char_p]
        lib.SDL_SetHint.restype = ctypes.c_int
        lib.SDL_SetHint(b'SDL_IME_SHOW_UI', b'1')
    except Exception:
        pass


_force_ime_hints()
IME_ANCHOR_Y = C.WINDOW_H - C.TYPEBAR_H - 110
IME_COMP_COLOR = (255, 214, 64)
_TEXTEDITING = getattr(pygame, "TEXTEDITING", None)

def load_config():
    try:
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def save_config(cfg):
    try:
        with open(CONFIG_PATH, "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False)
    except Exception:
        pass


class Net:
    __doc__ = "学生端 TCP 客户端。"

    def __init__(self):
        self.sock = None
        self.buf = b''
        self.alive = False

    def connect(self, host, port, timeout=1.5):
        try:
            self.close()
        except Exception:
            pass

        try:
            s = socket.create_connection((host, port), timeout=timeout)
            s.setblocking(False)
            s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            self.sock = s
            self.buf = b''
            self.alive = True
            return True
        except Exception:
            self.alive = False
            return False

    def close(self):
        self.alive = False
        if self.sock:
            try:
                self.sock.close()
            except Exception:
                pass

            self.sock = None

    def send(self, obj):
        return self.alive and self.sock or None
        try:
            data = C.encode(obj)
            self.sock.sendall(data)
        except Exception:
            self.alive = False

    def pump(self):
        """非阻塞读所有可用消息，返回消息列表。"""
        return self.alive and self.sock or []
        msgs_all = []
        while 1:
            try:
                data = self.sock.recv(65536)
            except BlockingIOError:
                break
            except Exception:
                self.alive = False
                break

            if not data:
                self.alive = False
                break
            self.buf += data
            self.buf, msgs = C.decode_iter(self.buf)
            msgs_all.extend(msgs)
            if len(self.buf) > 1000000:
                self.alive = False
                break

        return msgs_all


class Scanner:
    __doc__ = "自动扫描教师机：UDP 监听广播 + 保存地址重试 + 网段单播探测。"

    def __init__(self):
        self.usock = None
        self.found = None
        self.last_probe = 0

    def start_listen(self):
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            s.bind(("", C.UDP_PORT))
            s.setblocking(False)
            self.usock = s
        except Exception:
            self.usock = None

    def pump_broadcast(self):
        if self.usock is None:
            return
        while True:
            try:
                data, addr = self.usock.recvfrom(4096)
            except BlockingIOError:
                return
            except Exception:
                return
            else:
                try:
                    pkt = json.loads(data.decode())
                    if pkt.get("t") == "fc_teacher":
                        self.found = (
                         addr[0], int(pkt.get("port", C.TCP_PORT)))
                        return self.found
                except Exception:
                    continue

    def get_local_ip(self):
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.connect(('8.8.8.8', 80))
            ip = s.getsockname()[0]
            s.close()
            return ip
        except Exception:
            return


def unicast_probe(local_ip, port=C.TCP_PORT, max_hosts=32, state=None):
    """探测本网段主机（广播被屏蔽时的慢路径）。
    v8：增量化——每帧最多探测 1 台主机（约 0.08s），跨帧续跑不阻塞界面；
    state 为 dict（跨帧保存进度）：{"prefix","next","local_ip"}。返回 found 或 None。"""
    if not local_ip:
        return
    if state is None:
        state = {}
    prefix = local_ip.rsplit(".", 1)[0]
    if state.get("prefix") != prefix or state.get("local_ip") != local_ip:
        state["prefix"] = prefix
        state["local_ip"] = local_ip
        state["next"] = 1
    i = state.get("next", 1)
    if i > max_hosts:
        return
    state["next"] = i + 1
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        s.settimeout(0.08)
        s.connect((f"{prefix}.{i}", port))
        s.close()
        state["next"] = 1
        return (f"{prefix}.{i}", port)
    except Exception:
        return


def _typing_cursor_x(app, fonts):
    """v9.3.13：打字区当前光标 x = 当前行已打对字符总宽度之后
    （与 draw_typing_area 的绘制规则一致，拼音跟随这里显示）。"""
    x0 = 26
    return app.typing is None or app.typing.text or x0
    cur = app.typing.pos
    lines = app.typing.lines()
    li = 0
    for i, (ls, _lt) in enumerate(lines):
        if ls <= cur:
            li = i
        else:
            break

    ls, lt = lines[li]
    x = x0
    for j in range(min(cur - ls, len(lt))):
        x += fonts.render(lt[j], 22, (0, 0, 0)).get_width()

    return x


def _ime_cursor_rect(app, fonts):
    """当前输入焦点的光标矩形（屏幕坐标）——IMF 候选窗跟随位置。
    v9.3.13：名字框按真实渲染字宽跟随输入末尾；打字界面 x 跟随
    打字进度、y 锚到打字栏上方 IME_ANCHOR_Y（候选框不挡打字文本）。"""
    try:
        if app.state == app.ST_NAME:
            r = pygame.Rect(C.WINDOW_W // 2 - 260, 330, 520, 56)
            w = fonts.render(app.name, 26, (0, 0, 0)).get_width()
            return pygame.Rect(r.x + 18 + w, r.y + 12, 4, 32)
        if app.state == app.ST_GAME:
            cx = _typing_cursor_x(app, fonts)
            return pygame.Rect(min(cx, C.WINDOW_W - 40), IME_ANCHOR_Y, 4, 32)
    except Exception:
        pass

    return pygame.Rect(C.WINDOW_W // 2, C.WINDOW_H // 2, 20, 30)


def _update_ime_rect(app, fonts):
    """每帧把 IME 光标位置告诉 SDL（部分平台需要反复设置）。"""
    try:
        pygame.key.set_text_input_rect(_ime_cursor_rect(app, fonts))
    except Exception:
        pass


def _ime_busy(app, now):
    """v9.3.13：拼音组合中 / 刚上屏（0.4 秒保护期）——此时回车=选词、
    退格=删拼音，归输入法处理，不触发加入对局/删名字等业务动作。"""
    return bool(app.ime_comp) or now < app.ime_active_until


class ClientApp:
    ST_SCAN, ST_NAME, ST_GAME, ST_OVER = ('scan', 'name', 'game', 'over')

    def __init__(self):
        self.state = self.ST_SCAN
        self.net = Net()
        self.scanner = Scanner()
        self.cfg = load_config()
        self.name = ""
        self.team = None
        self.pid = None
        self.text = ""
        self.typing = None
        self.prog = 0
        self.queue_len = 0
        self.last_probe = 0
        self._probe_state = {}
        self.evt = None
        self.log = []
        self.log_max = 14
        self.planes = {}
        self.last_draw_t = 0.0
        self.phase = "lobby"
        self.rate = 1.0
        self.round = 0
        self.win = None
        self.roll = None
        self.last_v = 6
        self.roster = {}
        self.wrong_flash = 0
        self.ime_comp = ""
        self.ime_active_until = 0.0
        self.conn_label = ""
        self.join_msg = ""
        self.confirm_quit = False
        self.confirm_quit_until = 0
        self.start_typing_t = None
        self.typed_total = 0
        self.typed_total_all = 0
        self.last_stats = (0, 0, 100.0, 0)

    def typing_stats(self, now):
        """返回 (用时秒, 速度字/分, 正确率%, 完成度%)。"""
        if self.typing is None:
            return (0, 0, 100.0, 0)
        else:
            done_n = self.typing.pos
            total = len(self.typing.text)
            if self.start_typing_t is None:
                el = 0.0
            else:
                el = max(0.0, now - self.start_typing_t)
        speed = int(done_n / el * 60) if el > 1.0 else 0
        acc = 100.0
        if self.typed_total_all > 0:
            acc = round(self.typed_total / self.typed_total_all * 100.0, 1)
        pct = round(done_n / total * 100, 1) if total else 0.0
        return (el, speed, acc, pct)


def run_clientParse error at or near `LOAD_DICTCOMP' instruction at offset 126


def scan_step(self, now, cfg_save=True):
    """扫描阶段一步：广播优先，然后保存地址，最后网段探测。"""
    f = self.scanner.pump_broadcast()
    if f:
        self.conn_label = f"{f[0]}:{f[1]}（广播）"
        if (self.try_connect)(*f):
            if cfg_save:
                self.cfg["server"] = list(f)
                save_config(self.cfg)
            return True
    if now - self.last_probe >= 3.0:
        self.last_probe = now
        sv = self.cfg.get("server")
        if sv:
            host, port = sv[0], int(sv[1])
            if self.try_connect(host, port):
                self.conn_label = f"{host}:{port}（已保存）"
                return True
        else:
            lip = self.scanner.get_local_ip()
            r = unicast_probe(lip, state=(self._probe_state))
            if r:
                self.conn_label = f"{r[0]}:{r[1]}（扫描）"
                if (self.try_connect)(*r):
                    if cfg_save:
                        self.cfg["server"] = list(r)
                        save_config(self.cfg)
                    return True
    return False


ClientApp.scan_step = scan_step
ClientApp.try_connect = lambda self, host, port: self.net.connect(host, port)

def handle_msg(app, m, now):
    t = m.get("t")
    if t == "welcome":
        if m.get("ok"):
            app.pid = m["pid"]
            app.team = m["team"]
            app.text = m["text"]
            app.phase = m["phase"]
            app.rate = m.get("rate", 1.0)
            app.typing = C.TypingTracker(app.text)
            app.state = app.ST_GAME
            app.join_msg = f"已加入 {C.TEAM_CN[app.team]}"
            rd = m.get("rd", 0)
            if rd != app.round:
                app.round = rd
                app.log = []
                app.roll = None
                app.last_v = 6
                app.queue_len = 0
            app.prog = 0
            app.start_typing_t = None
            app.typed_total = 0
            app.typed_total_all = 0
        else:
            app.state = app.ST_NAME
            app.join_msg = f'加入失败：{m.get("err", "未知错误")}'
    else:
        if t == "text":
            app.text = m["text"]
            app.typing = C.TypingTracker(app.text)
            app.start_typing_t = None
        else:
            if t == "hits_ok":
                app.prog = m.get("g", 0)
                app.queue_len = m.get("q", 0)
            else:
                if t == "roll":
                    mine = m.get("i") == app.pid
                    if not mine:
                        return
                        app.last_v = m["v"]
                        if "q" in m:
                            app.queue_len = m["q"]
                        app.roll = {'v':m["v"], 
                         'until':now + (C.DICE_MS / 1000.0),  'name':(m.get)("n", ""), 
                         'team':(m.get)("team"),  'mine':mine, 
                         'el':(m.get)("el")}
                    else:
                        pass
    if t == "rate":
        app.rate = m["rate"]
    else:
        if t == "evt":
            k = m.get("k", "info")
            txt = m.get("txt", "")
            if txt:
                app.log.append((now, k, txt))
                if len(app.log) > app.log_max:
                    app.log = app.log[(-app.log_max)[:None]]
            app.evt = (
             txt, now + 2.5)
        else:
            if t == "state":
                prev_phase = app.phase
                app.phase = m["ph"]
                app.rate = m.get("rate", app.rate)
                for pl in m.get("planes", []):
                    old = app.planes.get(pl["i"])
                    if old is not None and "rx" in old:
                        pl["rx"], pl["ry"] = old["rx"], old["ry"]
                    else:
                        pl["rx"], pl["ry"] = float(pl["x"]), float(pl["y"])
                    pl.setdefault("a", 0)
                    app.planes[pl["i"]] = pl

                app.win = m.get("win")
                rd = m.get("rd", 0)
                if rd != app.round:
                    app.round = rd
                    app.state = app.ST_GAME if app.pid is not None else app.state
                    app.log = []
                    app.roll = None
                    app.last_v = 6
                    app.queue_len = 0
                    app.prog = 0
                if app.phase == "over" and app.win:
                    app.state = app.ST_OVER if app.pid is not None else app.state
            else:
                if t == "roster":
                    app.roster = {p["i"]: p for p in m["ps"]}


def draw_scan(screen, fonts, elapsed):
    screen.fill((24, 28, 40))
    fonts.draw(screen, "打字飞行棋 · 学生端", 36, (255, 255, 255), (
     C.WINDOW_W // 2, 250),
      bold=True, center=True)
    dots = "." * (1 + int(elapsed * 2) % 3)
    fonts.draw(screen, f"正在自动寻找教师机{dots}", 24, (170, 200, 255), (
     C.WINDOW_W // 2, 330),
      center=True)
    fonts.draw(screen, "请确认教师端已打开（本程序无需任何输入）", 16, (150, 156, 176),
      (C.WINDOW_W // 2, 380), center=True)
    sv = load_config().get("server")
    if sv:
        fonts.draw(screen, f"上次连接：{sv[0]}:{sv[1]}（自动重试中）", 15, (120, 128, 150),
          (C.WINDOW_W // 2, 420), center=True)


def draw_name(screen, fonts, app, now):
    screen.fill((24, 28, 40))
    fonts.draw(screen, "给自己起个名字吧", 40, (255, 255, 255), (
     C.WINDOW_W // 2, 210),
      bold=True, center=True)
    fonts.draw(screen, "请输入用户名（最多5个字），按回车键 <Enter> 加入对局", 19, (176, 182, 200),
      (C.WINDOW_W // 2, 290), center=True)
    r = pygame.Rect(C.WINDOW_W // 2 - 260, 330, 520, 56)
    pygame.draw.rect(screen, (44, 50, 70), r, border_radius=10)
    border_col = (120, 200, 255)
    pygame.draw.rect(screen, border_col, r, 3, border_radius=10)
    fonts.draw(screen, app.name + ("|" if int(now * 2) % 2 == 0 else ""), 26, (255,
                                                                               255,
                                                                               255), (r.x + 18, r.y + 12))
    if app.ime_comp:
        base_w = fonts.render(app.name, 26, (255, 255, 255)).get_width()
        comp = fonts.render(app.ime_comp, 20, IME_COMP_COLOR)
        cx = r.x + 18 + base_w
        if cx + comp.get_width() > r.right - 60:
            cx = max(r.x + 18, r.right - 60 - comp.get_width())
        cy = r.y + 16
        screen.blit(comp, (cx, cy))
        pygame.draw.line(screen, IME_COMP_COLOR, (
         cx, cy + comp.get_height()), (
         cx + comp.get_width(), cy + comp.get_height()))
    n = len(app.name)
    c_col = (120, 200, 255) if n < C.NAME_MAX else (255, 120, 120)
    fonts.draw(screen, f"{n}/{C.NAME_MAX}", 16, c_col, (r.right - 52, r.y + 8))
    if app.join_msg:
        col = (120, 220, 140) if "已" in app.join_msg[None[:2]] else (255, 170, 120)
        fonts.draw(screen, (app.join_msg), 17, col, (
         C.WINDOW_W // 2, 420),
          center=True)
    fonts.draw(screen, f"教师机地址：{app.conn_label}", 15, (120, 220, 140), (
     C.WINDOW_W // 2, 460),
      center=True)
    fonts.draw(screen, "学生端自动扫描教师机并连接 · 断线后可重新加入（进度保留）", 14, (140, 146, 166),
      (C.WINDOW_W // 2, 500), center=True)


def _fmt_hms(sec):
    sec = int(sec)
    return f"{sec // 3600:02d}:{sec % 3600 // 60:02d}:{sec % 60:02d}"


def draw_typing_area(screen, fonts, app, now):
    """底部打字栏（横贯窗口下方，金山打字通风格）：白底文本区、
    当前字符蓝色高亮、已打字符绿色、待打灰色；
    v6：左侧不再显示队伍/昵称；v7：删掉橙色小方框进度段（任务5）、
    文本按导入换行原样分行显示（任务6，不再横向滚动）。"""
    bar_y = C.WINDOW_H - C.TYPEBAR_H
    pygame.draw.rect(screen, (245, 247, 250), (0, bar_y, C.WINDOW_W, C.TYPEBAR_H))
    pygame.draw.rect(screen, (30, 34, 48), (0, bar_y, C.WINDOW_W, 4))
    need = max(0, C.CHARS_PER_ROLL - app.prog)
    box_x = C.WINDOW_W - 292
    pygame.draw.rect(screen, (255, 255, 255), (box_x, bar_y + 14, 280, 44), border_radius=10)
    pygame.draw.rect(screen, (28, 108, 235), (box_x, bar_y + 14, 280, 44), 2, border_radius=10)
    if need == 0:
        fonts.draw(screen, "可以掷骰！", 18, (28, 108, 235), (
         box_x + 140, bar_y + 24),
          bold=True, center=True)
    else:
        fonts.draw(screen, f"还差 {need} 字 掷骰", 17, (28, 108, 235), (
         box_x + 140, bar_y + 24),
          bold=True, center=True)
    text_x = 12
    text_y = bar_y + 14
    text_w = box_x - text_x - 14
    text_h = 44
    pygame.draw.rect(screen, (255, 255, 255), (text_x, text_y, text_w, text_h), border_radius=8)
    pygame.draw.rect(screen, (150, 158, 172), (text_x, text_y, text_w, text_h), 1,
      border_radius=8)
    app.typing is None or app.typing.text or fonts.draw(screen, "等待教师导入打字文本…", 15, (170,
                                                                                    176,
                                                                                    190), (
     text_x + 14, text_y + 13))
    return
    fs = 22
    lh = 30
    cur = app.typing.pos
    lines = app.typing.lines()
    li = 0
    for i, (ls, _lt) in enumerate(lines):
        if ls <= cur:
            li = i
        else:
            break

    lo = li
    hi = li + 1
    x0 = text_x + 14
    yline = text_y + 7
    max_x = text_x + text_w - 14
    typed_col = (26, 148, 79)
    cur_col = (28, 108, 235)
    rest_col = (120, 126, 140)
    wrong = app.wrong_flash > now
    for i in range(lo, hi):
        ls, lt = lines[i]
        x = x0
        y = yline + (i - lo) * lh
        for j, ch in enumerate(lt):
            gi = ls + j
            if gi < cur:
                img = fonts.render(ch, fs, typed_col)
                if x + img.get_width() > max_x:
                    break
                screen.blit(img, (x, y))
                x += img.get_width()
            elif gi == cur:
                bgc = (235, 80, 80) if wrong else cur_col
                img_bg = fonts.render(ch, fs, bgc)
                bw2 = max(20, img_bg.get_width() + 4)
                pygame.draw.rect(screen, bgc, (x, y - 3, bw2, fs + 8), border_radius=3)
                screen.blit(fonts.render(ch, fs, (255, 255, 255)), (
                 x + (bw2 - img_bg.get_width()) // 2, y))
                x += bw2
            else:
                img = fonts.render(ch, fs, rest_col)
                if x + img.get_width() > max_x:
                    break
                screen.blit(img, (x, y))
                x += img.get_width()

    if app.ime_comp:
        comp = fonts.render(app.ime_comp, 16, IME_COMP_COLOR)
        cx = _typing_cursor_x(app, fonts)
        if cx + comp.get_width() > C.WINDOW_W - 8:
            cx = C.WINDOW_W - 8 - comp.get_width()
        cy = bar_y - 30
        screen.blit(comp, (cx, cy))
        pygame.draw.line(screen, IME_COMP_COLOR, (
         cx, cy + comp.get_height()), (
         cx + comp.get_width(), cy + comp.get_height()))


def draw_dice_area(screen, fonts, dice_img, app, now):
    """骰子区（半宽 270 版）：掷骰动画 + 待掷次数。"""
    sx, sw = C.SIDE_X, C.SIDE_W
    dy, dh = C.DICE_Y, C.DICE_H
    pygame.draw.rect(screen, (30, 34, 48), (sx, dy, sw, dh), border_radius=10)
    cx = sx + 56
    cy = dy + dh // 2
    dsz = 88
    if app.roll and now < app.roll["until"]:
        import random as _r
        remain = app.roll["until"] - now
        face = _r.randint(1, 6) if remain > 0.15 else app.roll["v"]
        team = app.roll["team"] or app.team
        img = dice_img.get(team, dice_img["red"])[face - 1]
        img2 = pygame.transform.scale(img, (dsz, dsz))
        r2 = img2.get_rect(center=(cx, cy))
        screen.blit(img2, r2)
        pre = "你" if app.roll["mine"] else app.roll["name"]
        fonts.draw(screen, f"{pre}", 16, (255, 255, 255), (sx + sw - 120, dy + 30))
        fonts.draw(screen, "掷骰中…", 15, (200, 206, 224), (sx + sw - 120, dy + 54))
        if app.roll["mine"]:
            fonts.draw(screen, f"待掷 {app.queue_len} 次", 14, (255, 210, 120), (
             sx + sw - 120, dy + 78))
    elif app.roll and now < app.roll["until"] + 1.2:
        team = app.roll["team"] or app.team
        img = dice_img.get(team, dice_img["red"])[app.roll["v"] - 1]
        img2 = pygame.transform.scale(img, (dsz, dsz))
        r2 = img2.get_rect(center=(cx, cy))
        screen.blit(img2, r2)
        pre = "你" if app.roll["mine"] else app.roll["name"]
        v = app.roll["v"]
        act = "掷出6！起飞" if v == 6 else f"前进 {v} 格"
        fonts.draw(screen, f"{pre}", 16, (255, 255, 255), (sx + sw - 120, dy + 30))
        fonts.draw(screen, act, 15, (255, 230, 150), (sx + sw - 120, dy + 54))
    else:
        v_last = app.last_v if (1 <= app.last_v <= 6) else 6
        img = dice_img.get(app.team, dice_img["red"])[v_last - 1]
        img2 = pygame.transform.scale(img, (dsz, dsz))
        r2 = img2.get_rect(center=(cx, cy))
        screen.blit(img2, r2)
        tip = "等待教师开始…" if app.phase == "lobby" else f"待掷骰 {app.queue_len} 次"
        fonts.draw(screen, tip, 14, (200, 206, 224), (sx + sw - 116, dy + dh // 2 - 10))


def draw_team_area(screen, fonts, app, now):
    """v7 右栏：上半「战况播报」滚动日志（任务9）+ 下半各队统计。
    行距 lh=20（13 号字 + 7px 行距），超出自动滚动、最旧的滚出。"""
    sx, sw = C.SIDE_X, C.SIDE_W
    ly, lh_area = C.LOG_Y, C.LOG_H
    pygame.draw.rect(screen, (30, 34, 48), (sx, ly, sw, lh_area), border_radius=10)
    fonts.draw(screen, "战况播报", 14, (255, 210, 120), (sx + 12, ly + 8))
    K_COL = {
     'takeoff': (140, 220, 255), 'depart': (140, 220, 255), 
     'capture': (255, 150, 130), 'jump': (190, 200, 220), 
     'fly': (190, 200, 220), 'done': (150, 240, 170), 
     'progress': (150, 240, 170), 'win': (255, 230, 120), 
     'join': (170, 200, 255), 'leave': (170, 176, 190), 
     'start': (255, 255, 255), 'waste': (150, 158, 176), 
     'info': (200, 206, 224)}
    rows = app.log[(-30)[:None]]
    fs = 13
    lh = 20
    area_top = ly + 30
    area_h = lh_area - 38
    max_rows = area_h // lh
    if len(rows) > max_rows:
        rows = rows[(-max_rows)[:None]]
    y = area_top
    for _t, k, txt in rows:
        col = K_COL.get(k, K_COL["info"])
        img = fonts.render(txt, fs, col)
        if img.get_width() > sw - 24:
            acc = ""
            for ch in txt:
                if fonts.render(acc + ch + "…", fs, col).get_width() > sw - 24:
                    break
                acc += ch

            txt = acc + "…"
        screen.blit(fonts.render(txt, fs, col), (sx + 12, y))
        y += lh

    ty = C.TEAM_Y2
    th = C.WINDOW_H - C.TYPEBAR_H - ty - 8
    if th > 60:
        pygame.draw.rect(screen, (30, 34, 48), (sx, ty, sw, th), border_radius=10)
        y = ty + 8
        fonts.draw(screen, "各队人数 / 到达", 14, (170, 178, 196), (sx + 12, y))
        y += 24
        for team in C.TEAM_ORDER:
            members = [p for p in app.roster.values() if p.get("t") == team]
            done_n = sum((1 for p in members if p.get("d")))
            online_n = sum((1 for p in members if p.get("c")))
            col = C.TEAM_RGB[team]
            pygame.draw.rect(screen, (36, 40, 56), (sx + 10, y, sw - 20, 28), border_radius=6)
            pygame.draw.rect(screen, col, (sx + 10, y, 5, 28), border_radius=6)
            fonts.draw(screen, C.TEAM_CN[team], 15, (240, 244, 255), (sx + 24, y + 5))
            fonts.draw(screen, f"{len(members)}人(在{online_n})", 13, (200, 206, 224), (
             sx + 82, y + 6))
            fonts.draw(screen, f"到{done_n}/{C.WIN_PLANES}", 13, (170, 178, 196), (
             sx + sw - 68, y + 6))
            y += 32

        fonts.draw(screen, f"待掷骰 {app.queue_len} 次", 13, (150, 158, 176), (
         sx + 12, ty + th - 22))


def draw_game(screen, fonts, board, planes_img, dice_img, app, now):
    dt = max(0.0, min(0.1, now - getattr(app, "last_draw_t", now)))
    app.last_draw_t = now
    k = 1.0 - pow(2.718281828, -dt / 0.06)
    for pl in app.planes.values():
        try:
            pl["rx"] += (pl["x"] - pl["rx"]) * k
            pl["ry"] += (pl["y"] - pl["ry"]) * k
        except KeyError:
            pl["rx"], pl["ry"] = float(pl["x"]), float(pl["y"])

    cam_x, cam_y = cam_center(app)
    tlx, tly, vw, vh, off_x, off_y = C.clamp_cam(cam_x, cam_y)
    view_area = pygame.Rect(C.VIEW_X, C.VIEW_Y, C.VIEW_W, C.VIEW_H)
    screen.set_clip(view_area)
    screen.fill(C.SKY_BG, view_area)
    sub = board.subsurface(pygame.Rect(int(tlx), int(tly), vw, vh))
    screen.blit(sub, (C.VIEW_X + off_x, C.VIEW_Y + off_y))
    draw_planes_client(screen, fonts, planes_img, app, now, tlx, tly, off_x, off_y)
    screen.set_clip(None)
    pygame.draw.rect(screen, (24, 28, 40), (0, 0, C.WINDOW_W, C.TOPBAR_H))
    tcol = C.TEAM_RGB.get(app.team, (255, 255, 255))
    fonts.draw(screen, f'打字飞行棋 · {app.name}（{C.TEAM_CN.get(app.team, "")}）', 19, tcol, (14,
                                                                                        11))
    phase_txt = {'lobby':"等待教师开始",  'play':"对局进行中",  'over':"对局结束"}[app.phase]
    fonts.draw(screen, phase_txt, 15, (190, 196, 214), (330, 13))
    if app.wrong_flash > now:
        fonts.draw(screen, "打错了", 15, (255, 120, 120), (440, 13))
    total_n = len(app.roster)
    fonts.draw(screen, f"教室 {total_n} 人", 15, (255, 210, 120), (
     C.SIDE_X + C.SIDE_W - 180, 13))
    qr = getattr(app, "_btn_quit_rect", None)
    if qr is not None:
        hov = qr.collidepoint(pygame.mouse.get_pos())
        pygame.draw.rect(screen, ((74, 82, 112) if hov else (56, 62, 86)), qr,
          border_radius=6)
        pygame.draw.rect(screen, (255, 150, 130), qr, 1, border_radius=6)
        fonts.draw(screen, "退出应用", 13, (255, 200, 190), (qr.center),
          center=True)
    draw_typing_areascreenfontsappnow
    draw_dice_area(screen, fonts, dice_img, app, now)
    draw_team_areascreenfontsappnow
    if app.phase == "over":
        if app.win:
            draw_win_clientscreenfontsappnow


def draw_planes_client(screen, fonts, planes_img, app, now, tlx=0.0, tly=0.0, off_x=0, off_y=0):
    """v9 摄像机视角：把设计坐标映射到视口屏幕坐标。
    屏幕坐标 = VIEW + (设计*CAM_SCALE - topleft) + off。
    tlx/tly 为大图（预缩放后）上视口左上角；off 为小图补边偏移。
    摄像机为 None 时（旧接口）退化为教师窗口坐标。"""
    sc = C.CAM_SCALE

    def to_view(x, y):
        return (
         C.VIEW_X + off_x + x * sc - tlx,
         C.VIEW_Y + off_y + y * sc - tly)

    cells = {}
    for pid, pl in app.planes.items():
        cells.setdefault((pl["p"], pl["o"]), []).append((pid, pl))

    for (ph, pos), group in sorted(cells.items()):
        offsets = BV_plane_offsets(len(group))
        for (pid, pl), (ox, oy) in zip(group, offsets):
            if ph in ('b', 'y'):
                if pid != app.pid:
                    continue
            x, y = to_view(pl.get("rx", pl["x"]), pl.get("ry", pl["y"]))
            img = _plane_rot(planes_img, pl["t"], pl.get("a", 0))
            r = img.get_rect(center=(x + ox, y + oy))
            screen.blit(img, r)
            if ph not in ('b', 'y', 'd'):
                nm = app.roster.get(pid, {}).get("n", str(pid))
                tag = fonts.render(nm, 13, (255, 255, 255))
                bg = pygame.Surface((tag.get_width() + 6, 17), pygame.SRCALPHA)
                bg.fill((0, 0, 0, 130))
                bg.blit(tag, (3, 1))
                screen.blit(bg, (r.centerx - tag.get_width() // 2 - 3, r.y - 18))

    for team in C.TEAM_ORDER:
        base_list = [pl for pid, pl in app.planes.items() if pl["p"] == "b" if pl["t"] == team]
        ready_list = [pl for pid, pl in app.planes.items() if pl["p"] == "y" if pl["t"] == team]
        if base_list:
            tx = C._BASE_C[team][0] * C.CELL
            ty = (C.BASE_AREA[team][1] + 0.33) * C.CELL
            x0, y0 = to_view(tx, ty)
            fonts.draw(screen, f"待起飞 {len(base_list)}", 12, (255, 255, 255), (
             x0, y0))
        if ready_list:
            sx, sy = C.START_PAD_PX[team]
            x0, y0 = to_view(sx, sy - 0.52 * C.CELL)
            fonts.draw(screen, f"待命 {len(ready_list)}", 12, (255, 255, 255), (
             x0, y0))


_rot_cache = {}

def _plane_rot(planes_img, team, ang):
    """v9.3.2：按机头朝向角旋转飞机图；(team, ang) 级缓存避免每帧 rotate。"""
    ang = int(ang or 0)
    key = (team, ang)
    img = _rot_cache.get(key)
    if img is None:
        base = planes_img[team]
        img = base if ang == 0 else pygame.transform.rotate(base, ang)
        _rot_cache[key] = img
    return img


def BV_plane_offsets(n):
    import math
    out = []
    for i in range(n):
        if n == 1:
            out.append((0, 0))
        else:
            a = i % 6 * math.pi / 3 + 0.4
            row = i // 6
            out.append((math.cos(a) * 9, math.sin(a) * 9 - row * 6))

    return out


def BV_b2s(x, y):
    import boardview as BV
    return BV.b2s(x, y)


def cam_center(app):
    """摄像机中心（设计像素坐标）。v9：
    - 己机在外环/跑道：以己机坐标为中心（镜头跟随、飞机居中）
    - 己机在机场/起点待命/已到达/尚未有坐标：锚定本队起点圆"""
    pl = app.planes.get(app.pid)
    if pl is not None:
        if pl.get("p") in ('r', 'u'):
            return (
             pl.get("rx", pl["x"]), pl.get("ry", pl["y"]))
    team = app.team
    if team in C.START_PAD_PX:
        return C.START_PAD_PX[team]
    return C.CENTER


def draw_win_client(screen, fonts, app, now):
    w = app.win
    if not w:
        return
    area = pygame.Rect(C.VIEW_X, C.VIEW_Y, C.VIEW_W, C.VIEW_H)
    ov = pygame.Surface((area.w, area.h), pygame.SRCALPHA)
    ov.fill((10, 12, 20, 200))
    screen.blit(ov, area.topleft)
    cx = area.centerx
    col = C.TEAM_RGB[w["team"]]
    fonts.draw(screen, "游戏结束", 46, (255, 255, 255), (
     cx, C.VIEW_Y + 90),
      bold=True, center=True)
    members = w.get("members") or []
    if members:
        names = "、".join(members[None[:C.WIN_PLANES]])
        fonts.draw(screen, f"{names} 顺利安全撤离！", 28, col, (
         cx, C.VIEW_Y + 160),
          bold=True, center=True)
    else:
        fonts.draw(screen, f'— {C.TEAM_CN[w["team"]]} 获胜 —', 26, col, (
         cx, C.VIEW_Y + 205),
          bold=True, center=True)
        el = w["elapsed"]
        fonts.draw(screen, f"总耗时 {int(el // 60)} 分 {el % 60:.1f} 秒", 20, (255, 230,
                                                                          160),
          (cx, C.VIEW_Y + 245), center=True)
        if app.pid is not None:
            if app.team == w["team"]:
                fonts.draw(screen, "恭喜你们队获胜！", 24, col, (
                 cx, C.VIEW_Y + 280),
                  center=True)
            else:
                fonts.draw(screen, "下次再接再厉！", 18, (170, 176, 190), (
                 cx, C.VIEW_Y + 280),
                  center=True)
    all_members = [p for p in app.roster.values() if p.get("t") == w["team"]]
    if all_members:
        all_members.sort(key=(lambda p: (0 if p.get("d") else 1, p.get("i", 0))))
        fonts.draw(screen, f"获胜队伍（{len(all_members)} 人）：", 16, (210, 216, 232), (
         cx, C.VIEW_Y + 315),
          center=True)
        cols = 5
        per_col = 6
        w0, h0 = (150, 26)
        y0 = C.VIEW_Y + 345
        for i, p in enumerate(all_members[None[:cols * per_col]]):
            px = cx + (i % cols - (cols - 1) / 2) * w0
            py = y0 + i // cols * h0
            mark = "√ " if p.get("d") else ""
            fonts.draw(screen, f'{mark}{p.get("n", "?")}', 15, (col if p.get("d") else (170,
                                                                                        176,
                                                                                        190)),
              (px, py), center=True)

        if len(all_members) > cols * per_col:
            fonts.draw(screen, f"… 共{len(all_members)}人", 14, (150, 156, 170), (
             cx, y0 + per_col * h0 + 4),
              center=True)


def smoke_test_client():
    """v9.3.7 打包自检（学生端）：窗口尺寸 / 素材路径。
    供 Windows 打包后运行 `client.exe --smoke-test` 一键验收。"""
    import json, boardview as BV
    res = {'app':"client", 
     'frozen':bool(getattr(sys, "frozen", False)),  'checks':{}}
    try:
        _enable_hidpi()
        import pygame
        pygame.init()
        screen = pygame.display.set_mode((C.WINDOW_W, C.WINDOW_H))
        pygame.display.set_caption("打字飞行棋 · 打包自检")
        got = screen.get_size()
        res["checks"]["window"] = {'expected':[
          C.WINDOW_W, C.WINDOW_H], 
         'actual':list(got),  'pass':list(got) == [C.WINDOW_W, C.WINDOW_H]}
        try:
            import os as _os
            res["checks"]["assets"] = {'dir':BV.ASSET_DIR,  'exists':(_os.path.isdir)(BV.ASSET_DIR),  'pass':(_os.path.isdir)(BV.ASSET_DIR)}
            BV.load_planes()
            res["checks"]["assets"]["planes_loaded"] = True
        except Exception as e:
            try:
                res["checks"]["assets"] = {'pass':False, 
                 'err':str(e)}
            finally:
                e = None
                del e

        pygame.display.quit()
    except Exception as e:
        try:
            res["checks"]["window"] = {'pass':False, 
             'err':str(e)}
        finally:
            e = None
            del e

    try:
        dpi = C.get_dpi_awareness_info()
        if dpi.get("available"):
            ok = dpi.get("awareness") == 2
            res["checks"]["dpi"] = {'pass':ok, 
             'awareness':(dpi.get)("awareness"), 
             'system_dpi':(dpi.get)("system_dpi"), 
             'scale_pct':(dpi.get)("scale_pct"), 
             'err':None if ok else ("awareness=%s 非 PER_MONITOR，窗口会被系统位图放大" % dpi.get("awareness"))}
        else:
            res["checks"]["dpi"] = {'pass':True, 
             'note':"非 Windows 平台，跳过"}
    except Exception as e:
        try:
            res["checks"]["dpi"] = {'pass':False, 
             'err':str(e)}
        finally:
            e = None
            del e

    res["pass"] = all((c.get("pass") for c in res["checks"].values()))
    try:
        import os as _os
        out = _os.path.join(_os.path.dirname(sys.executable) if getattr(sys, "frozen", False) else _os.path.dirname(_os.path.abspath(__file__)), "smoke_result.json")
        with open(out, "w", encoding="utf-8") as f:
            json.dump(res, f, ensure_ascii=False, indent=2)
    except Exception:
        pass

    print(json.dumps(res, ensure_ascii=False))
    return res["pass"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--debug", action="store_true", help="本地调试（不经网络）")
    ap.add_argument("--smoke-test", action="store_true", help="打包自检：窗口尺寸/素材路径，结果写 smoke_result.json")
    args = ap.parse_args()
    if args.smoke_test:
        ok = smoke_test_client()
        sys.exit(0 if ok else 1)
    C.run_guarded(run_client)


if __name__ == "__main__":
    main()