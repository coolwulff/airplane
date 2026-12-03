# uncompyle6 version 3.9.2
# Python bytecode version base 3.7.0 (3394)
# Decompiled from: Python 3.7.16 (default, Jan 17 2023, 16:06:28) [MSC v.1916 64 bit (AMD64)]
# Embedded file name: server_ui.py
"""教师端 UI：右侧控制面板（导入/开始/倍速输入/人数统计）+ 结算画面。
按用户要求：倍速为输入框（无预设按钮）；不显示详细玩家信息，只显示人数；
导入文本弹出系统文件选择框（v5）。
v9.3.14（参考「打字塔防对抗赛」修复打包后导入闪退）：打包后不再用进程内
tkinter 弹文件框——pygame 窗口与 tkinter 同进程混用，在部分 Windows 机器上
会从系统底层直接崩死进程（访问冲突，Python 的 try/except 接不住），表现为
"点导入文本就闪退"。改为 Windows 系统原生「打开文件」对话框（ctypes
comdlg32），三级保险：① 带属主句柄 ② 无属主重试 ③ PowerShell WinForms 兜底，
每次尝试结果留档程序目录 picker_error.txt 便于远程定位。"""
import json, os, subprocess, sys, tempfile, time, pygame, common as C, boardview as BV
BTN_COLORS = {'idle':(56, 62, 86), 
 'hover':(74, 82, 112),  'press':(40, 45, 64)}
DIALOG_LAST_ERR = ""

def _pick_log(msg):
    """「选择文件」每次尝试的结果追加到程序目录 picker_error.txt，便于远程定位。
    frozen 时写到 exe 所在目录，源码运行写到脚本目录；写失败静默（不能弄崩游戏）。
    （移植自塔防 _pick_log）"""
    try:
        base = os.path.dirname(sys.executable) if getattr(sys, "frozen", False) else os.path.dirname(os.path.abspath(__file__))
        with open((os.path.join(base, "picker_error.txt")), "a", encoding="utf-8") as f:
            f.write("[%s] %s\r\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), msg))
    except Exception:
        pass


def _game_hwnd():
    """在主线程里取游戏窗口句柄（SDL/pygame 的窗口 API 只允许主线程调用）。
    无头/展示场景返回 None；任何失败都只是"没有属主"，不影响弹框本身。"""
    try:
        info = pygame.display.get_wm_info()
        return info.get("window") or None
    except Exception:
        return


def _pick_native_win32(use_owner=True, owner_hwnd=None):
    """Windows 原生「打开文件」对话框（comdlg32 GetOpenFileNameW，ctypes 调用）。
    不依赖 tkinter、不需要 python 子进程 → PyInstaller 打包成 exe 后也能用。
    （移植自塔防 _win32_pick_file）
    owner_hwnd：主线程取好的游戏窗口句柄（对话框显示为游戏窗口的子窗口，置顶不丢）。
    返回 (结果, 错误详情)：结果 = 所选路径 / ''=用户取消 / None=失败。"""
    if os.name != "nt":
        return (None, '非 Windows 平台，无原生对话框')
    try:
        import ctypes
        from ctypes import wintypes

        class OPENFILENAMEW(ctypes.Structure):
            _fields_ = [
             (
              "lStructSize", wintypes.DWORD),
             (
              "hwndOwner", wintypes.HWND),
             (
              "hInstance", wintypes.HINSTANCE),
             (
              "lpstrFilter", wintypes.LPCWSTR),
             (
              "lpstrCustomFilter", wintypes.LPWSTR),
             (
              "nMaxCustFilter", wintypes.DWORD),
             (
              "nFilterIndex", wintypes.DWORD),
             (
              "lpstrFile", wintypes.LPWSTR),
             (
              "nMaxFile", wintypes.DWORD),
             (
              "lpstrFileTitle", wintypes.LPWSTR),
             (
              "nMaxFileTitle", wintypes.DWORD),
             (
              "lpstrInitialDir", wintypes.LPCWSTR),
             (
              "lpstrTitle", wintypes.LPCWSTR),
             (
              "Flags", wintypes.DWORD),
             (
              "nFileOffset", wintypes.WORD),
             (
              "nFileExtension", wintypes.WORD),
             (
              "lpstrDefExt", wintypes.LPCWSTR),
             (
              "lCustData", wintypes.LPARAM),
             (
              "lpfnHook", ctypes.c_void_p),
             (
              "lpTemplateName", wintypes.LPCWSTR),
             (
              "pvReserved", ctypes.c_void_p),
             (
              "dwReserved", wintypes.DWORD),
             (
              "FlagsEx", wintypes.DWORD)]

        OFN_HIDEREADONLY = 4
        OFN_NOCHANGEDIR = 8
        OFN_PATHMUSTEXIST = 2048
        OFN_FILEMUSTEXIST = 4096
        OFN_EXPLORER = 524288
        OFN_DONTADDTORECENT = 33554432
        com_ok = False
        try:
            hr = ctypes.windll.ole32.OleInitialize(None)
            com_ok = hr in (0, 1)
        except Exception as e:
            try:
                return (
                 None, ("COM init: " + repr(e))[None[:160]])
            finally:
                e = None
                del e

        try:
            hwnd = owner_hwnd if use_owner else None
            buf = ctypes.create_unicode_buffer(2080)
            ofn = OPENFILENAMEW()
            ofn.lStructSize = ctypes.sizeof(OPENFILENAMEW)
            ofn.hwndOwner = hwnd
            fbuf = ctypes.create_unicode_buffer("文本文件\x00*.txt\x00所有文件\x00*.*\x00")
            ofn.lpstrFilter = ctypes.cast(fbuf, wintypes.LPCWSTR)
            ofn.lpstrFile = ctypes.cast(buf, wintypes.LPWSTR)
            ofn.nMaxFile = len(buf)
            ofn.lpstrTitle = "选择打字文本文件"
            ofn.Flags = OFN_EXPLORER | OFN_FILEMUSTEXIST | OFN_PATHMUSTEXIST | OFN_HIDEREADONLY | OFN_NOCHANGEDIR | OFN_DONTADDTORECENT
            if not ctypes.windll.comdlg32.GetOpenFileNameW(ctypes.byref(ofn)):
                cd = ctypes.windll.comdlg32.CommDlgExtendedError()
                if cd:
                    return (
                     None, "CommDlgExtendedError=%d" % cd)
                return ('', '')
            return (
             buf.value, "")
        finally:
            if com_ok:
                try:
                    ctypes.windll.ole32.OleUninitialize()
                except Exception:
                    pass

    except Exception as e:
        try:
            return (
             None, repr(e)[None[:160]])
        finally:
            e = None
            del e


def _pick_native_ps():
    """第三级兜底：PowerShell + .NET 自带 WinForms「打开文件」对话框。
    完全绕开 ctypes / comdlg32（Win7~Win11 系统都自带 PowerShell，机房可用性最高）。
    中文路径用 Base64 输出，彻底避开控制台码页乱码。（移植自塔防 _ps_pick_file）
    返回约定与 _pick_native_win32 一致：(路径 / ''=取消 / None=失败, 错误详情)。"""
    try:
        ps = "Add-Type -AssemblyName System.Windows.Forms;$d = New-Object System.Windows.Forms.OpenFileDialog;$d.Filter = '文本文件|*.txt|所有文件|*.*';$d.Title = '选择打字文本文件';$r = $d.ShowDialog();if ($r -ne [System.Windows.Forms.DialogResult]::OK) { exit 0 };[Convert]::ToBase64String([System.Text.Encoding]::UTF8.GetBytes($d.FileName))"
        kwargs = {}
        if os.name == "nt":
            kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        out = (subprocess.run)(['powershell', '-NoProfile', '-STA', '-Command', ps], stdout=subprocess.PIPE, 
         stderr=subprocess.PIPE, **kwargs)
        if out.returncode != 0:
            tail = out.stderr.decode("utf-8", "replace").strip()[(-120)[:None]]
            return (None, ("PowerShell rc=%d %s" % (out.returncode, tail))[None[:160]])
        txt = out.stdout.strip()
        if not txt:
            return ('', '')
        import base64
        path = base64.b64decode(txt).decode("utf-8", "replace")
        return (path or "", "")
    except Exception as e:
        try:
            return (
             None, ("PowerShell: " + repr(e))[None[:160]])
        finally:
            e = None
            del e


def _pick_dialog_frozen():
    """v9.3.14：打包后（sys.frozen）弹系统文件选择框——塔防三级方案：
    ① ctypes 原生对话框（带游戏窗口属主） ② 无属主重试 ③ PowerShell 兜底。
    彻底不在本进程碰 tkinter（pygame + tkinter 同进程在部分 Windows 机器上
    底层崩死，try/except 接不住，表现为点「导入」闪退）。
    返回所选路径（取消返回 None）；三级全失败抛 RuntimeError（含失败原因）。"""
    hwnd = _game_hwnd()
    p, why = _pick_native_win32(use_owner=True, owner_hwnd=hwnd)
    _pick_log("ctypes(带属主) => %r 原因=%r" % (p, why))
    if p is None:
        p2, why2 = _pick_native_win32(use_owner=False)
        _pick_log("ctypes(无属主) => %r 原因=%r" % (p2, why2))
        if p2 is None:
            p3, why3 = _pick_native_ps()
            _pick_log("powershell 兜底 => %r 原因=%r" % (p3, why3))
            if p3 is None:
                raise RuntimeError((why or why2 or why3 or "未知错误")[None[:160]])
            p = p3
        else:
            p = p2
    return p or None


def pick_text_file():
    """弹出系统文件选择对话框，返回所选文件路径（取消返回 None）。
    源码运行：独立进程跑 tkinter，避免与 pygame 主循环/主线程冲突；
    打包后（sys.frozen）：exe 无法以 `-c` 启动 helper，改为进程内直弹。"""
    global DIALOG_LAST_ERR
    DIALOG_LAST_ERR = ""
    if getattr(sys, "frozen", False):
        try:
            return _pick_dialog_frozen()
        except Exception as e:
            try:
                DIALOG_LAST_ERR = str(e)[None[:160]]
                return
            finally:
                e = None
                del e

    helper = '\nimport json, sys\ntry:\n    import tkinter as tk\n    from tkinter import filedialog\n    root = tk.Tk()\n    root.withdraw()\n    root.attributes("-topmost", True)\n    path = filedialog.askopenfilename(\n        title="选择打字文本文件",\n        filetypes=[("文本文件", "*.txt"), ("所有文件", "*.*")])\n    root.destroy()\n    print(json.dumps({"ok": True, "path": path}))\nexcept Exception as e:\n    print(json.dumps({"ok": False, "err": str(e)}))\n'
    try:
        r = subprocess.run([sys.executable, "-c", helper], capture_output=True,
          text=True,
          timeout=600)
        for line in r.stdout.splitlines():
            line = line.strip()
            if line.startswith("{"):
                d = json.loads(line)
                if d.get("ok") and d.get("path"):
                    return d["path"]

        return
    except Exception as e:
        try:
            DIALOG_LAST_ERR = str(e)
            return
        finally:
            e = None
            del e


class Button:

    def __init__(self, rect, text, key, enabled=True, size=20):
        self.rect = pygame.Rect(rect)
        self.text = text
        self.key = key
        self.enabled = enabled
        self.size = size

    def draw(self, surf, fonts, mouse):
        col = BTN_COLORS["idle" if self.enabled else "press"]
        if self.enabled:
            if self.rect.collidepoint(mouse):
                col = BTN_COLORS["hover"]
        pygame.draw.rect(surf, col, (self.rect), border_radius=8)
        border = (120, 200, 255) if self.enabled else (90, 90, 100)
        pygame.draw.rect(surf, border, (self.rect), 2, border_radius=8)
        fonts.draw(surf, (self.text), (self.size), (235, 240, 250), (self.rect.center),
          bold=True, center=True)


class TeacherUI:

    def __init__(self, core, net, fonts, ip, text_path):
        self.core = core
        self.net = net
        self.fonts = fonts
        self.ip = ip
        self.text_path = text_path
        sx, sw = C.SIDE_X, C.SIDE_W
        bw = (sw - 20) // 2
        self.btn_import = Button((sx + 10, 58, bw, 34), "导入TXT文本", "import", size=16)
        self.btn_start = Button((sx + 10 + bw + 10, 58, bw, 34), "开始对局", "start", size=16)
        self.btn_reset = Button((sx + 10, 98, (sw - 30) // 2, 34), "重开一局", "reset", size=16)
        self.btn_quit = Button((sx + 10 + (sw - 30) // 2 + 10, 98,
         (sw - 30) // 2, 34),
          "退出应用", "quit", size=16)
        self.btn_quit_confirm = None
        self.rate_input = pygame.Rect(sx + 10, 172, 120, 32)
        self.rate_input_active = False
        self.rate_input_text = "1.0"
        self.btns = [self.btn_import, self.btn_start, self.btn_reset, self.btn_quit]
        self.msg = ""
        self.msg_until = 0
        self.confirm_quit = False
        self.confirm_quit_until = 0
        self.log = []
        self.log_max = 16
        self._orig_event = core.event

    def _hook_event(self):
        """把 core.event 包一层：广播照发，同时留一份进教师端滚动日志。"""

        def wrapped(txt, k='info'):
            msg = self._orig_event(txt, k)
            now = time.monotonic()
            self.log.append((now, k, txt))
            if len(self.log) > self.log_max:
                self.log = self.log[(-self.log_max)[:None]]
            return msg

        self.core.event = wrapped

    def toast(self, txt, now):
        self.msg = txt
        self.msg_until = now + 2.5

    def handle(self, e, now):
        if e.type == pygame.MOUSEBUTTONDOWN and e.button == 1:
            if self.confirm_quit:
                if self._btn_qyes.rect.collidepoint(e.pos):
                    self.on_button("quit_yes", now)
                    return
                self.confirm_quit = False
                return
            for b in self.btns:
                if b.rect.collidepoint(e.pos):
                    self.on_button(b.key, now)
                    return

            if self.rate_input.collidepoint(e.pos):
                self.rate_input_active = True
            else:
                if self.rate_input_active:
                    self.apply_rate()
                self.rate_input_active = False
        else:
            if e.type == pygame.KEYDOWN and self.rate_input_active:
                if e.key == pygame.K_RETURN:
                    self.apply_rate()
                    self.rate_input_active = False
            elif e.key == pygame.K_BACKSPACE:
                self.rate_input_text = self.rate_input_text[None[:-1]]
            else:
                if not e.unicode or e.unicode.isdigit() or e.unicode == ".":
                    if len(self.rate_input_text) < 5:
                        self.rate_input_text += e.unicode
                else:
                    if e.type == pygame.KEYDOWN:
                        if self.confirm_quit:
                            if e.key == pygame.K_ESCAPE:
                                self.confirm_quit = False

    def apply_rate(self):
        if self.core.set_rate(self.rate_input_text):
            self.toast(f"倍速已设为 {self.core.rate:g}x", time.monotonic())
        else:
            self.toast("倍速需在 0.1 ~ 3.0 之间", time.monotonic())
            self.rate_input_text = f"{self.core.rate:g}"

    def on_buttonParse error at or near `LOAD_GLOBAL' instruction at offset 552

    def draw(self, screen, board, now):
        F = self.fonts
        cache = getattr(self, "_board_small", None)
        if cache is None or cache[0] is not board:
            _lo = int(C.TEACHER_CROP_LO)
            _side = int(C.TEACHER_CROP_SIDE)
            crop = board.subsurface(pygame.Rect(_lo, _lo, _side, _side))
            small = pygame.transform.smoothscale(crop, (C.BOARD_SIZE, C.BOARD_SIZE))
            cache = (board, small)
            self._board_small = cache
        screen.fill(C.SKY_COLOR)
        screen.blit(cache[1], (C.BOARD_X, C.BOARD_Y))
        sx, sw = C.SIDE_X, C.SIDE_W
        pygame.draw.rect(screen, (24, 28, 40), (0, 0, C.WINDOW_W, C.TOPBAR_H))
        phase_txt = {'lobby':"等待开始",  'play':"对局中",  'over':"已结束"}[self.core.phase]
        F.draw(screen, f"打字飞行棋 · 教师端  |  {phase_txt}  |  本机 {self.ip}:{C.TCP_PORT}", 19, (220,
                                                                                          226,
                                                                                          240), (14,
                                                                                                 11))
        F.draw(screen, "更多作品请关注小红书号：366715891 昵称：微机室小匠", 19, (255, 0, 0), (550, 11))
        online = self.core.online()
        F.draw(screen, f"在线 {online} 人", 17, (255, 210, 120), (sx + sw - 100, 12))
        if self.core.phase == "play":
            el = self.core.elapsed(now)
            t_el = f"用时 {int(el // 60)}分{int(el % 60):02d}秒"
            w_el = F.render(t_el, 17, (255, 255, 255)).get_width()
            F.draw(screen, t_el, 17, (255, 210, 120), (sx + sw - 100 - 15 - w_el, 12))
        else:
            pygame.draw.rect(screen, (30, 34, 48), (
             sx, 50, sw, C.WINDOW_H - 50),
              border_radius=10)
            self.btn_import.enabled = self.core.phase == "lobby"
            self.btn_start.enabled = self.core.phase == "lobby"
            self.btn_reset.enabled = self.core.phase != "lobby"
            for b in self.btns:
                b.draw(screen, F, pygame.mouse.get_pos())

            F.draw(screen, f"打字文本：{len(self.core.text)} 字", 14, (170, 178, 196), (sx + 10, 140))
            F.draw(screen, "移动倍速 0.1~3.0 回车生效", 13, (170, 178, 196), (sx + 10, 152))
            r = self.rate_input
            col = (60, 66, 90) if self.rate_input_active else (44, 50, 70)
            pygame.draw.rect(screen, col, r, border_radius=8)
            border = (120, 200, 255) if self.rate_input_active else (80, 86, 108)
            pygame.draw.rect(screen, border, r, 2, border_radius=8)
            F.draw(screen, self.rate_input_text + ("_" if self.rate_input_active else ""), 19, (255,
                                                                                                255,
                                                                                                255), (r.x + 12, r.y + 6))
            F.draw(screen, f"当前 {self.core.rate:g}x", 14, (130, 220, 160), (
             r.right + 10, r.y + 7))
            joined = len(self.core.players)
            pygame.draw.rect(screen, (36, 42, 60), (sx + 10, 216, sw - 20, 40), border_radius=8)
            F.draw(screen, f"已加入 {joined} 人 · 在线 {online} 人", 18, (240, 244, 255),
              (sx + 20, 224), bold=True)
            F.draw(screen, f"上限 {C.MAX_PLAYERS} 人 · 每队至多 20 人", 12, (150, 158, 176), (sx + 20, 250))
            y = 268
            F.draw(screen, "队伍统计", 15, (170, 178, 196), (sx + 10, y))
            y += 24
            for team in C.TEAM_ORDER:
                members = [p for p in self.core.players.values() if p.team == team]
                online_n = sum((1 for p in members if p.connected))
                done_n = sum((1 for p in members if p.done))
                ready_n = sum((1 for p in members if p.plane["ph"] == "ready"))
                tcol = C.TEAM_RGB[team]
                pygame.draw.rect(screen, (36, 40, 56), (sx + 10, y, sw - 20, 28), border_radius=6)
                pygame.draw.rect(screen, tcol, (sx + 10, y, 5, 28), border_radius=6)
                F.draw(screen, C.TEAM_CN[team], 15, (240, 244, 255), (sx + 22, y + 5))
                F.draw(screen, f"{len(members)}人(在线{online_n})", 12, (200, 206, 224), (sx + 82, y + 7))
                extra = f" 起{ready_n}" if ready_n else ""
                F.draw(screen, f"到达{done_n}/{C.WIN_PLANES}{extra}", 12, (170, 178,
                                                                         196), (
                 sx + sw - 96, y + 7))
                y += 32

            log_y = y + 8
            log_h = C.WINDOW_H - C.TYPEBAR_H - log_y - 12
            if log_h > 80:
                pygame.draw.rect(screen, (24, 28, 42), (sx + 10, log_y, sw - 20, log_h), border_radius=8)
                F.draw(screen, "战况播报", 13, (255, 210, 120), (sx + 20, log_y + 6))
                K_COL = {'takeoff': (140, 220, 255), 'depart': (140, 220, 255), 
                 'capture': (255, 150, 130), 'jump': (190, 200, 220), 
                 'fly': (190, 200, 220), 'done': (150, 240, 170), 
                 'progress': (150, 240, 170), 'win': (255, 230, 120), 
                 'join': (170, 200, 255), 'leave': (170, 176, 190), 
                 'start': (255, 255, 255), 'waste': (150, 158, 176), 
                 'info': (200, 206, 224)}
                fs = 13
                lh = 20
                area_top = log_y + 26
                max_rows = (log_h - 32) // lh
                rows = self.log[(-max(1, max_rows))[:None]]
                yy = area_top
                for _t, k, txt in rows:
                    col = K_COL.get(k, K_COL["info"])
                    img = F.render(txt, fs, col)
                    if img.get_width() > sw - 40:
                        acc = ""
                        for ch in txt:
                            if F.render(acc + ch + "…", fs, col).get_width() > sw - 40:
                                break
                            acc += ch

                        txt = acc + "…"
                    screen.blit(F.render(txt, fs, col), (sx + 20, yy))
                    yy += lh

            if now < self.msg_until:
                F.draw(screen, self.msg, 15, (255, 220, 130), (sx + 10, C.WINDOW_H - 34))
            self._draw_planes(screen)
            if self.core.phase == "over":
                self._draw_win(screen, now)
            if self.confirm_quit:
                if now > self.confirm_quit_until:
                    self.confirm_quit = False
                else:
                    ov = pygame.Surface((C.WINDOW_W, C.WINDOW_H), pygame.SRCALPHA)
                    ov.fill((10, 12, 20, 140))
                    screen.blit(ov, (0, 0))
                    box_w, box_h = (360, 170)
                    bx = C.WINDOW_W // 2 - box_w // 2
                    by = C.WINDOW_H // 2 - box_h // 2 - 30
                    pygame.draw.rect(screen, (30, 34, 48), (bx, by, box_w, box_h), border_radius=12)
                    pygame.draw.rect(screen, (255, 150, 130), (bx, by, box_w, box_h), 2,
                      border_radius=12)
                    F.draw(screen, "确认退出应用？", 24, (255, 255, 255), (
                     C.WINDOW_W // 2, by + 34),
                      bold=True, center=True)
                    F.draw(screen, "退出后学生端将断开连接", 14, (170, 176, 190), (
                     C.WINDOW_W // 2, by + 64),
                      center=True)
                    self._btn_qyes.draw(screen, F, pygame.mouse.get_pos())
                    self._btn_qno.draw(screen, F, pygame.mouse.get_pos())

    def _draw_planes(self, screen):
        cells = {}
        order = sorted((self.core.players.values()), key=(lambda p: p.pid))
        for p in order:
            cells.setdefault((p.plane["ph"], p.plane["pos"]), []).append(p)

        for (ph, pos), group in cells.items():
            offsets = BV.plane_stack_positions(group)
            for p, (ox, oy) in zip(group, offsets):
                x, y = BV.b2s(p.plane["x"], p.plane["y"])
                img = self._plane_img(p.team, p.plane["ang"])
                r = img.get_rect(center=(x + ox * 0.9, y + oy * 0.9))
                screen.blit(img, r)
                if ph not in ('base', 'ready', 'done'):
                    F = p.done or self.fonts
                    tag = F.render(p.name, 13, (255, 255, 255))
                    bg = pygame.Surface((tag.get_width() + 6, 17), pygame.SRCALPHA)
                    bg.fill((0, 0, 0, 130))
                    bg.blit(tag, (3, 1))
                    screen.blit(bg, (r.centerx - tag.get_width() // 2 - 3, r.y - 18))

    _plane_cache = {}

    def _plane_img(self, team, ang=None):
        key = (team, ang)
        if key not in self._plane_cache:
            base = self._plane_cache.get((team, None))
            if base is None:
                base = pygame.transform.scale(BV.load_planes()[team], (34, 34))
                self._plane_cache[(team, None)] = base
            if ang in (None, 0):
                img = base
            else:
                img = pygame.transform.rotate(base, ang)
                img = img.convert_alpha()
            self._plane_cache[key] = img
        return self._plane_cache[key]

    def _draw_win(self, screen, now):
        area = pygame.Rect(C.BOARD_X, C.BOARD_Y, C.BOARD_SIZE, C.BOARD_SIZE)
        ov = pygame.Surface((area.w, area.h), pygame.SRCALPHA)
        ov.fill((10, 12, 20, 200))
        screen.blit(ov, area.topleft)
        F = self.fonts
        w = self.core.winner
        if not w:
            return
        cx = area.centerx
        col = C.TEAM_RGB[w["team"]]
        F.draw(screen, "游戏结束", 44, (255, 255, 255), (
         cx, area.y + 70),
          bold=True, center=True)
        members = w.get("members") or []
        if members:
            names = "、".join(members[None[:C.WIN_PLANES]])
            F.draw(screen, f"{names} 顺利安全撤离！", 26, col, (
             cx, area.y + 135),
              bold=True, center=True)
        F.draw(screen, f'— {C.TEAM_CN[w["team"]]} 获胜 —', 24, col, (
         cx, area.y + 175),
          bold=True, center=True)
        el = w["elapsed"]
        F.draw(screen, f"总耗时 {int(el // 60)} 分 {el % 60:.1f} 秒", 18, (255, 230, 160),
          (cx, area.y + 210), center=True)
        all_members = [p for p in self.core.players.values() if p.team == w["team"]]
        all_members.sort(key=(lambda p: (0 if p.done else 1, p.pid)))
        F.draw(screen, f"获胜队伍（{len(all_members)} 人，{sum((1 for p in all_members if p.done))} 架到达）：", 16,
          (210, 216, 232), (cx, area.y + 245), center=True)
        y = area.y + 275
        cols = 4
        w0, h0 = (170, 30)
        shown = 0
        for i, p in enumerate(all_members):
            if i >= cols * 8:
                break
            px = cx + (i % cols - (cols - 1) / 2) * w0
            py = y + i // cols * h0
            mark = "√ " if p.done else ""
            F.draw(screen, f"{mark}{p.name}", 16, (col if p.done else (170, 176, 190)),
              (px, py), center=True)
            shown += 1

        if len(all_members) > shown:
            F.draw(screen, f"...等 {len(all_members)} 人", 14, (150, 156, 170), (
             cx, y + (shown + cols - 1) // cols * h0 + 4),
              center=True)
        F.draw(screen, "点击右侧「重开一局」开始下一轮", 16, (160, 166, 184),
          (cx, area.bottom - 36), center=True)