# uncompyle6 version 3.9.2
# Python bytecode version base 3.7.0 (3394)
# Decompiled from: Python 3.7.16 (default, Jan 17 2023, 16:06:28) [MSC v.1916 64 bit (AMD64)]
# Embedded file name: server.py
"""打字飞行棋 · 教师端（服务器）
- ServerCore: 纯逻辑（无 UI），可被集成测试直接驱动
- run_server(): selectors 网络 + pygame 教师界面
"""
import argparse, collections, json, os, random, selectors, socket, sys, time

def _enable_hidpi():
    """v9.3.8：改调 common 公共版（三重 API 强化 + 模块导入期已先声明一次）。"""
    C._enable_hidpi()


import common as C

def _seg_ang(fx, fy, tx, ty):
    """v9.3.2：seg 移动方向 -> 飞机 rotate 角（机头默认朝下=90°）。"""
    import math
    if tx == fx:
        if ty == fy:
            return
    return int(round(90 - math.degrees(math.atan2(ty - fy, tx - fx))))


def _seg(kind, from_pos, to_pos, fx, fy, tx, ty, dur):
    return {'kind':kind, 
     'fp':from_pos,  'tp':to_pos,  'fx':fx, 
     'fy':fy,  'tx':tx,  'ty':ty,  'dur':dur / 1000.0,  'ang':_seg_ang(fx, fy, tx, ty)}


class Player:
    __slots__ = ('pid', 'name', 'team', 'conn', 'prog', 'queue', 'errors', 'connected',
                 'done', 'slot', 'act', 'plane')

    def __init__(self, pid, name, team, slot):
        self.pid = pid
        self.name = name
        self.team = team
        self.conn = None
        self.prog = 0
        self.queue = collections.deque()
        self.errors = 0
        self.connected = False
        self.done = False
        self.slot = slot
        self.act = None
        bx, by = C.BASE_SLOT_POS[team][slot]
        self.plane = {'ph':"base",  'pos':None,  'x':bx,  'y':by,  'ang':C.PLANE_ANG_BASE}


class ServerCore:
    __doc__ = "服务器规则引擎。send(conn,obj)/bcast(obj) 由网络壳注入。"

    def __init__(self, send_func, bcast_func, rng=None):
        self.send = send_func
        self.bcast = bcast_func
        self.rng = rng or random.Random()
        self.players = {}
        self.join_counter = 0
        self.pid_next = 1
        self.phase = "lobby"
        self.text = ""
        self.rate = 1.0
        self.start_s = None
        self.winner = None
        self.round = 1
        self._last = None
        self._last_state = 0.0
        self._last_roster = 0.0

    def event(self, txt, k='info'):
        msg = {'t':"evt", 
         'k':k,  'txt':txt}
        self.bcast(msg)
        return msg

    def elapsed(self, now):
        if self.start_s is None:
            return 0.0
        return round(now - self.start_s, 1)

    def online(self):
        return sum((1 for p in self.players.values() if p.connected))

    def join(self, conn, name, now):
        name = (name or "").strip()
        if not name or len(name) > C.NAME_MAX:
            self.send(conn, {'t':"welcome",  'ok':False,  'err':"名字需要1~5个字符"})
            return
        for p in self.players.values():
            if p.name == name:
                p.conn = p.connected or conn
                p.connected = True
                self.send(conn, self._welcome(p))
                self._bcast_roster()
                return p

        if any((p.name == name and p.connected for p in self.players.values())):
            self.send(conn, {'t':"welcome",  'ok':False,  'err':"这个名字已有人使用"})
            return
        if self.online() >= C.MAX_PLAYERS:
            self.send(conn, {'t':"welcome",  'ok':False,  'err':"教室已满员(80人)"})
            return
        team = C.team_for_join(self.join_counter)
        team_n = sum((1 for p in self.players.values() if p.team == team))
        if team_n >= 20:
            self.send(conn, {'t':"welcome",  'ok':False,  'err':"该队伍已满20人"})
            return
        p = Player(self.pid_next, name, team, team_n)
        self.pid_next += 1
        self.join_counter += 1
        p.conn = conn
        p.connected = True
        self.players[p.pid] = p
        self.send(conn, self._welcome(p))
        self._bcast_roster()
        return p

    def _welcome(self, p):
        return {'t':"welcome", 
         'ok':True,  'pid':p.pid,  'name':p.name,  'team':p.team, 
         'slot':p.slot,  'text':self.text,  'phase':self.phase, 
         'rate':self.rate,  'elapsed':(self.elapsed)(time.time()), 
         'rd':self.round}

    def disconnect(self, conn):
        for p in self.players.values():
            if p.conn is conn:
                p.connected = False
                p.conn = None
                self._bcast_roster()
                return

    def handle(self, conn, msg, now):
        t = msg.get("t")
        if t == "join":
            self.join(conn, msg.get("name", ""), now)
        else:
            if t == "hits":
                p = self._by_conn(conn)
                if p is None:
                    return
                    n = int(msg.get("n", 0))
                    if n <= 0 or n > 50:
                        return
                    p.prog += n
                    while p.prog >= C.CHARS_PER_ROLL:
                        p.prog -= C.CHARS_PER_ROLL
                        if len(p.queue) < 99:
                            p.queue.append(1)

                    self.send(conn, {'t':"hits_ok",  'g':p.prog,  'q':len(p.queue)})
                else:
                    pass
        if t == "err_typing":
            p = self._by_conn(conn)
            if p is not None:
                p.errors += int(msg.get("n", 1))

    def _by_conn(self, conn):
        for p in self.players.values():
            if p.conn is conn and p.connected:
                return p

    def _bcast_roster(self):
        self.bcast(self.build_roster())

    def set_text(self, txt):
        txt = C.clean_text(txt)
        if not txt:
            return False
        if self.phase != "lobby":
            return False
        self.text = txt
        self.bcast({'t':"text",  'text':txt})
        return True

    def start(self, now):
        return self.phase != "lobby" or self.text or False
        self.phase = "play"
        self.start_s = now
        return True

    def reset_round(self):
        self.round += 1
        self.phase = "lobby"
        self.winner = None
        self.start_s = None
        for p in self.players.values():
            p.prog = 0
            p.queue.clear()
            p.errors = 0
            p.done = False
            p.act = None
            bx, by = C.BASE_SLOT_POS[p.team][p.slot]
            p.plane = {'ph':"base",  'pos':None,  'x':bx,  'y':by,  'ang':C.PLANE_ANG_BASE}

        self._bcast_roster()

    def set_rate(self, r):
        try:
            r = float(r)
        except (TypeError, ValueError):
            return False
        else:
            if not C.MIN_RATE <= r <= C.MAX_RATE:
                return False
                self.rate = r
                self.bcast({'t':"rate",  'rate':r})
                return True

    def _build_plan(self, p, v):
        team = p.team
        ph = p.plane["ph"]
        pos = p.plane["pos"]
        segs = []
        if ph == "base":
            if v != 6:
                return []
            fx, fy = p.plane["x"], p.plane["y"]
            tx, ty = C.START_PAD_PX[team]
            segs.append(_seg("takeoff", None, None, fx, fy, tx, ty, C.TAKEOFF_MS))
            segs[-1]["ready"] = True
            segs[-1]["land"] = None
            return segs
        if ph == "ready":
            fx, fy = p.plane["x"], p.plane["y"]
            t0x, t0y = C.pos_coord(team, 0)
            segs.append(_seg("step", None, 0, fx, fy, t0x, t0y, C.STEP_MS))
            segs[-1]["depart"] = True
            prev = 0
            for q in range(1, v):
                qfx, qfy = C.pos_coord(team, prev)
                qtx, qty = C.pos_coord(team, q)
                segs.append(_seg("step", prev, q, qfx, qfy, qtx, qty, C.STEP_MS))
                prev = q

            final = v - 1
            if final == 0:
                segs[-1]["land"] = 0
                return segs
            for kind, fp, tp in C.extras_chain(team, final):
                fx2, fy2 = C.pos_coord(team, fp)
                tx2, ty2 = C.pos_coord(team, tp)
                dur = C.JUMP_MS if kind == "jump" else C.FLY_MS
                segs.append(_seg(kind, fp, tp, fx2, fy2, tx2, ty2, dur))
                final = tp

            segs[-1]["land"] = final
            return segs
        if ph not in ('ring', 'runway') or pos is None:
            return []
        final, path = C.compute_move(pos, v, team=team)
        prev = pos
        for q in path:
            fx, fy = C.pos_coord(team, prev)
            tx, ty = C.pos_coord(team, q)
            segs.append(_seg("step", prev, q, fx, fy, tx, ty, C.STEP_MS))
            prev = q

        if final == C.POS_DONE:
            segs[-1]["done"] = True
        else:
            if ph == "ring":
                for kind, fp, tp in C.extras_chain(team, final):
                    fx, fy = C.pos_coord(team, fp)
                    tx, ty = C.pos_coord(team, tp)
                    dur = C.JUMP_MS if kind == "jump" else C.FLY_MS
                    segs.append(_seg(kind, fp, tp, fx, fy, tx, ty, dur))
                    final = tp

            segs[-1]["land"] = final if final != C.POS_DONE else None
            return segs

    def tick(self, now):
        if self._last is None:
            self._last = now
        dt = max(0.0, min(0.25, now - self._last))
        self._last = now
        for p in self.players.values():
            if not (p.plane["ph"] == "done" or p.connected):
                continue
            if p.act is None:
                if self.phase == "play":
                    if p.queue:
                        if p.plane["ph"] in ('base', 'ready', 'ring', 'runway'):
                            p.queue.popleft()
                            v = self.rng.randint(1, 6)
                            p.act = {'v':v,  'stage':"dice",  'until':now + (C.DICE_MS / 1000.0)}
                            el = self.elapsed(now)
                            self.send(p.conn, {'t':"roll",  'i':p.pid,  'v':v,  'n':p.name, 
                             'team':p.team,  'el':el,  'q':len(p.queue)})
                            continue
                        a = p.act
                        if a["stage"] == "dice":
                            if now >= a["until"]:
                                segs = self._build_plan(p, a["v"])
                                if not segs:
                                    self._finish_act(p, wasted=True)
                        else:
                            a["stage"] = "move"
                            a["segs"] = segs
                            a["i"] = 0
                            a["prog"] = 0.0
                            continue
                    seg = a["segs"][a["i"]]
                    a["prog"] += dt * self.rate / seg["dur"]
                    guard = 0
                    while p.act is not None and p.act["stage"] == "move" and a["prog"] >= 1.0 and guard < 8:
                        guard += 1
                        carry = a["prog"] - 1.0
                        self._apply_seg_end(p, seg, now)
                        if p.act is not None and p.act["stage"] == "move":
                            a["prog"] = carry
                            seg = a["segs"][a["i"]]

                    if p.act is not None and p.act["stage"] == "move":
                        seg2 = p.act["segs"][p.act["i"]]
                        t = min(1.0, max(0.0, p.act["prog"]))
                        tt = t * t * (3 - 2 * t)
                        p.plane["x"] = seg2["fx"] + (seg2["tx"] - seg2["fx"]) * tt
                        p.plane["y"] = seg2["fy"] + (seg2["ty"] - seg2["fy"]) * tt
                        if seg2.get("ang") is not None:
                            p.plane["ang"] = seg2["ang"]

        state_int = 0.1 if self.phase == "play" else 0.5
        if now - self._last_state >= state_int:
            self._last_state = now
            self.bcast(self.build_state(now))
        if now - self._last_roster >= 2.0:
            self._last_roster = now
            self._bcast_roster()

    def _apply_seg_end(self, p, seg, now):
        if seg["tp"] is not None:
            p.plane["pos"] = seg["tp"]
            if seg["tp"] < C.RING_N:
                p.plane["ph"] = "ring"
            else:
                if seg["tp"] < C.POS_DONE:
                    p.plane["ph"] = "runway"
        p.plane["x"], p.plane["y"] = seg["tx"], seg["ty"]
        if seg.get("done"):
            p.plane["ph"] = "done"
            p.plane["pos"] = C.POS_DONE
            p.done = True
            team_n = sum((1 for q in self.players.values() if q.team == p.team if q.done))
            left = max(0, C.WIN_PLANES - team_n)
            if left > 0:
                self.event(f"✈ {p.name} 安全撤离，还剩 {left} 个位置", "done")
            self._check_win(now)
            self._finish_act(p, no_extra=True)
            return
        if seg.get("ready"):
            p.plane["ph"] = "ready"
            p.plane["pos"] = None
        else:
            if seg.get("depart"):
                self.event(f"✈ {p.name} 起飞了！", "takeoff")
            p.act["i"] += 1
            p.act["prog"] = 0.0
            if p.act["i"] >= len(p.act["segs"]):
                if any((s.get("ready") for s in p.act["segs"])):
                    p.act = None
                    return
                self._finish_act(p)

    def _finish_act(self, p, wasted=False, no_extra=False):
        a = p.act
        if a is None:
            return
        v = a.get("v", 0)
        seg = a["segs"][-1] if a.get("segs") else None
        p.act = None
        if wasted or seg is None:
            return
        if seg.get("home"):
            return
        if not no_extra:
            if p.plane["ph"] == "ring":
                land = seg.get("land")
                if land is not None:
                    gi = C.ring_idx(p.team, land)
                    victims = []
                    for q in self.players.values():
                        if q.pid != p.pid:
                            if q.team != p.team:
                                if q.plane["ph"] == "ring":
                                    if not q.plane["pos"] is not None or q.act is None or q.act["stage"] == "dice":
                                        if C.ring_idx(q.team, q.plane["pos"]) == gi:
                                            victims.append(q)

                    for q in victims:
                        q.act = None
                        q.plane["ph"] = "base"
                        q.plane["pos"] = None
                        bx, by = C.BASE_SLOT_POS[q.team][q.slot]
                        q.act = {'v':0,  'stage':"move",  'segs':[
                          _seg("home", None, None, q.plane["x"], q.plane["y"], bx, by, 400)], 
                         'i':0, 
                         'prog':0.0}

                    if victims:
                        names = "、".join((v.name for v in victims))
                        self.event(f"💥 {p.name} 把 {names} 撞回了起点", "capture")
        if v == 6:
            if not no_extra:
                if len(p.queue) < 99:
                    p.queue.append(1)

    def _check_win(self, now):
        for team in C.TEAM_ORDER:
            done_ps = [p for p in self.players.values() if p.team == team if p.done]
            if len(done_ps) >= C.WIN_PLANES:
                self.phase = "over"
                names = "、".join((p.name for p in done_ps[None[:C.WIN_PLANES]]))
                self.winner = {'team':team,  'elapsed':(self.elapsed)(now),  'members':[p.name for p in done_ps[None[:C.WIN_PLANES]]]}
                self.event(f"🏆 {names} 顺利安全撤离！{C.TEAM_CN[team]}获胜！总用时 {self.elapsed(now)} 秒", "win")
                return

    def build_state(self, now):
        planes = []
        for p in self.players.values():
            pl = p.plane
            planes.append({'i':p.pid,  't':p.team,  'p':{
              'base': '"b"', 'ready': '"y"', 'ring': '"r"', 
              'runway': '"u"', 'done': '"d"'}[pl["ph"]], 
             'o':pl["pos"], 
             'x':int(pl["x"]),  'y':int(pl["y"]),  'a':pl["ang"], 
             's':p.slot, 
             'c':1 if (p.connected) else 0})

        return {'t':"state", 
         'ph':self.phase,  'el':(self.elapsed)(now),  'rate':self.rate, 
         'planes':planes,  'win':self.winner,  'rd':self.round}

    def build_roster(self):
        ps = []
        for p in self.players.values():
            ps.append({'i':p.pid,  'n':p.name,  't':p.team,  'g':p.prog, 
             'q':len(p.queue),  'd':1 if (p.done) else 0, 
             'c':1 if (p.connected) else 0, 
             'e':p.errors})

        return {'t':"roster", 
         'ps':ps}


def get_local_ip():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(('8.8.8.8', 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "127.0.0.1"


SAMPLE_TEXT = "The quick brown fox jumps over the lazy dog. Pack my box with five dozen liquor jugs. How vexingly quick daft zebras jump! Sphinx of black quartz judge my vow. Bright vixens jump dozy fowl quack. Jackdaws love my big sphinx of quartz."

class NetServer:
    __doc__ = "selectors TCP 服务 + UDP 广播 + ServerCore"

    def __init__(self, core, port=C.TCP_PORT, bcast_port=C.UDP_PORT):
        self.core = core
        self.port = port
        self.sel = selectors.DefaultSelector()
        lsock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        lsock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        lsock.bind(("", port))
        lsock.listen(128)
        lsock.setblocking(False)
        self.sel.register(lsock, selectors.EVENT_READ, ('listen', None))
        self.conns = {}
        self.usock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.usock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        self.bcast_addr = ("255.255.255.255", bcast_port)
        self.last_bcast = 0.0

    def broadcast_beacon(self, now):
        if now - self.last_bcast < C.BCAST_INTERVAL:
            return
        self.last_bcast = now
        try:
            pkt = json.dumps({'t':"fc_teacher",  'port':self.port,  'n':(self.core.online)()}).encode()
            self.usock.sendto(pkt, self.bcast_addr)
        except OSError:
            pass

    def _send_raw(self, conn, data: bytes):
        st = self.conns.get(conn)
        if st is None:
            return
        st["out"] += data
        self._flush(conn)

    def _flush(self, conn):
        st = self.conns.get(conn)
        return st is None or st["out"] or None
        try:
            n = conn.send(st["out"])
            st["out"] = st["out"][n[:None]]
        except BlockingIOError:
            pass
        except OSError:
            self.drop(conn)

    def send(self, conn, obj):
        if conn in self.conns:
            self._send_raw(conn, C.encode(obj))

    def bcast(self, obj):
        data = C.encode(obj)
        for conn, st in list(self.conns.items()):
            if st["player"] is not None or obj.get("t") in ('roster', 'state', 'evt'):
                self._send_raw(conn, data)

    def drop(self, conn):
        st = self.conns.pop(conn, None)
        if st is None:
            return
        try:
            self.sel.unregister(conn)
        except Exception:
            pass

        try:
            conn.close()
        except Exception:
            pass

        if st["player"] is not None:
            self.core.disconnect(conn)

    def pump(self, now, timeout=0.02):
        events = self.sel.select(timeout=timeout)
        for key, _mask in events:
            tag, conn = key.data
            if tag == "listen":
                try:
                    while True:
                        c, _addr = key.fileobj.accept()
                        c.setblocking(False)
                        self.conns[c] = {'buf':b'',  'out':b'',  'player':None}
                        self.sel.register(c, selectors.EVENT_READ, ("conn", c))

                except BlockingIOError:
                    pass

            else:
                try:
                    data = conn.recv(65536)
                except BlockingIOError:
                    continue
                except OSError:
                    self.drop(conn)
                    continue

                if not data:
                    self.drop(conn)
                    continue
                st = self.conns[conn]
                st["buf"] += data
                if len(st["buf"]) > 1000000:
                    self.drop(conn)
                    continue
                st["buf"], msgs = C.decode_iter(st["buf"])
                for m in msgs:
                    if not isinstance(m, dict):
                        continue
                    self.core.handle(conn, m, now)
                    pl = self.core._by_conn(conn)
                    if pl is not None:
                        st["player"] = pl
                    if m.get("t") == "join" and st["player"] is None and conn in self.conns:
                        self._flush(conn)
                        st["reject"] = True

        for conn, st in list(self.conns.items()):
            if st["out"]:
                self._flush(conn)
            if len(st["out"]) > 2000000:
                self.drop(conn)


def run_server(headless=False, text_path=None, port=C.TCP_PORT, uport=None):
    """服务器主循环。headless=True 用于集成测试/无显示环境。"""
    core = ServerCore(NetServer.send, NetServer.bcast)
    net = NetServer(core, port=port, bcast_port=(uport if uport else C.UDP_PORT))
    core.send = net.send
    core.bcast = net.bcast
    if text_path and os.path.exists(text_path):
        with open(text_path, "r", encoding="utf-8", errors="ignore") as f:
            if not core.set_text(f.read()):
                print("文本加载失败(仅大厅可导入)")
    else:
        if not os.path.exists("打字文本.txt"):
            with open("打字文本.txt", "w", encoding="utf-8") as f:
                f.write(SAMPLE_TEXT)
        with open("打字文本.txt", "r", encoding="utf-8") as f:
            core.set_text(f.read())
    ip = get_local_ip()
    print(f"[server] listening {ip}:{port} | udp bcast every {C.BCAST_INTERVAL}s")
    if headless:
        try:
            while True:
                now = time.monotonic()
                net.pump(now)
                core.tick(now)
                net.broadcast_beacon(now)
                time.sleep(0.01)

        except KeyboardInterrupt:
            return

    _enable_hidpi()
    import pygame, boardview as BV
    pygame.init()
    screen = pygame.display.set_mode((C.WINDOW_W, C.WINDOW_H))
    pygame.display.set_caption("打字飞行棋 · 教师端")
    clock = pygame.time.Clock()
    fonts = BV.Fonts()
    board = BV.build_board_surface()
    from server_ui import TeacherUI
    ui = TeacherUI(core, net, fonts, ip, text_path or "打字文本.txt")
    ui._hook_event()
    running = True
    while running:
        now = time.monotonic()
        for e in pygame.event.get():
            if e.type == pygame.QUIT:
                running = False
            else:
                ui.handle(e, now)

        net.pump(now, timeout=0)
        core.tick(now)
        net.broadcast_beacon(now)
        ui.draw(screen, board, now)
        pygame.display.flip()
        clock.tick(60)

    pygame.quit()


def smoke_test_serverParse error at or near `COME_FROM' instruction at offset 1262_1


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--headless", action="store_true")
    ap.add_argument("--smoke-test", action="store_true", help="打包自检：窗口尺寸/素材路径/导入对话框，结果写 smoke_result.json")
    ap.add_argument("--port", type=int, default=(C.TCP_PORT))
    ap.add_argument("--uport", type=int, default=None, help="UDP 广播端口(默认 9100)")
    ap.add_argument("--text", default=None)
    args = ap.parse_args()
    if args.smoke_test:
        ok = smoke_test_server()
        sys.exit(0 if ok else 1)
    C.run_guarded(run_server, headless=(args.headless), text_path=(args.text), port=(args.port),
      uport=(args.uport))
