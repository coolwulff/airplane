# -*- coding: utf-8 -*-
"""common.py 补丁 shim（v9.5.1，2026-11-23）

原版 common 的 42 个函数以原字节码整体嵌入（_COMMON_ORIG_CODE 占位符在编译后
被替换为原版 module code 对象），exec 到本模块 globals() 后追加纯增量补丁。

本补丁改动（v9.6，2026-11-24）：

【0. 打 5 字掷一次骰子】（v9.5.1）
  CHARS_PER_ROLL 10 → 5。客户端与服务端均在运行时 LOAD_ATTR 读取该常量：
    客户端 run_client：prog+=1 → prog>=CHARS_PER_ROLL 时 prog-=CHARS_PER_ROLL
                      并 send({'t':'hits','n':CHARS_PER_ROLL})
    服务端 handle：    prog+=n → while prog>=CHARS_PER_ROLL: prog-=...; queue.append(1)
  因此只覆盖模块级常量即可全局生效，不必改任何函数体。

【D1. 道具全自动，学生端零点击】（v9.6 —— 修闪退）
  学生「用道具会闪退」，且 easy 修法风险高（未连接时的 app.net、控件重叠等）。
  彻底取消客户端的一切购买/使用按钮与鼠标轮询，改为服务端全自动：
    · 代币够 → 自动兑换（AUTO_BUY_ORDER: 护盾 > 加速 > 磁铁，同种上限 2 件）
    · 加速/磁铁 → 下一次掷骰自动消耗、立即生效
    · 护盾     → 被撞瞬间自动抵挡
  旧客户端的 buy/use 消息一律回提示、不处理（杜绝卡死与崩溃）。
  客户端 HUD 只显示「拥有几件 / 再几币自动获得」，纯展示无交互。

【D2. Combo 连击：连续输对 5 字触发精准打击】（v9.6，v9.6.3 改）
  用户明确「必须连续，不是累计」。断点取自 TypingTracker.feed(ch) 返回值：
    返回 True = 这个字打对了；返回 False = 打错（pos 不前进）。
  包装 feed：正确 → _combo+1、本轮进度+1，满 COMBO_NEED(5) 就发 {'t':'combo'}
  → 服务端以 30% 概率随机击落一架敌机（有动画）；打错 → _combo 立刻归零。
  ★ v9.6.3：连击【不再】多掷骰子（那会让进度跑太快，用户明确要求去掉），
    奖励改为纯「30% 概率击落」，与 CHARS_PER_ROLL 的累计计数完全解耦。
  画面：巨字 COMBO ×N（深描边+白底胶囊）、触发冲击环+12 点星屑、5 格进度条、
       连击数越高配色越炫（金→橙→红→紫→青）。

【D3. 某队「一半人」到终点即胜】（v9.6）
  原版 _check_win 用固定门槛 C.WIN_PLANES(=4)，小队永远达不到；且
  done_ps[None[:4]] 是对 None 切片（等价整个列表），名单也不准。
  改为：该队已到达人数 >= max(1, ceil(该队总人数 / 2))。winner 额外带
  need / total 字段，播报写「x/y 人到达」。

【A. 学生机找不到教师机】
  A1 多网卡定向广播：原版 NetServer 只发 255.255.255.255，Windows 会从默认
     路由网卡（VirtualBox/VMware 虚拟网卡）发出，机房 VLAN 收不到 beacon。
     实测本机广播源 IP = 192.168.56.1（虚拟网卡）——"找不到"的直接原因。
     修复：对每个本机网段的 x.x.x.255 各发一份，物理网卡所在机房必收。
  A2 跨 /24 探测：原版 unicast_probe 只扫自己前 24 位的前 32 台主机，
     教师机在隔壁网段（10.75.19.x vs 10.75.20.x）永远扫不到。
     修复：按子网掩码推算整段范围（/23 时 510 台），每帧 1 台不卡界面。
  A3 指定教师机 IP：支持 server.txt（内容如 10.75.20.59 或
     10.75.20.59:9000）放 client 目录或用户目录，第一帧直接直连。

【B. 撞机 + 代币 + 道具】
  B1 撞机判定修复：原版 `if not q.plane["pos"] is not None or q.act is None or
     q.act["stage"]=="dice"` 因 not/is not 优先级，实际等价于
     `pos 为空 or 无动作 or 掷骰中` —— 正常在环上飞行(pos 有值、stage=move)
     的敌机永远不满足条件，撞机形同虚设。改正确判定：pos 非空且同格。
  B2 击落得代币：每撞回 1 架敌机，撞人者 +1 代币；护盾可抵消一次。
  B3 道具商店：加速符(2币,骰子翻倍) / 护盾(3币,挡一次) / 磁铁(4币,额外+3格)。
  B4 特效标记：击落/被撞/加速/落地写入 fx 表，客户端据此画动画。

【C. 起飞与显示】（沿用 v9.3.3 已验证逻辑）
  C1 起飞 5/6 均可（1/6→1/3），掷 5 也奖励一次再掷。
  C2 未起飞掷 1-4 显示"差一点！未起飞"，不再误报"前进 N 格"。

实现要点：Player 用了 __slots__，运行时无法新增实例属性，因此代币/道具/特效
全部存放在 ServerCore 上的 dict 中（以 pid 为键），彻底避开 __slots__ 限制。
"""
import sys
import socket

_COMMON_ORIG_CODE = 305419896  # 占位符，编译后被替换为原版 module code
exec(_COMMON_ORIG_CODE, globals())

TCP_PORT = globals().get('TCP_PORT', 9000)
UDP_PORT = globals().get('UDP_PORT', 9100)
BCAST_INTERVAL = globals().get('BCAST_INTERVAL', 2.0)

# 打多少字掷一次骰子（原版 10）。服务端按此判断攒够次数、客户端按此显示
# 「还差 N 字 掷骰」——两边都读 C.CHARS_PER_ROLL，改这一处即可全局生效。
CHARS_PER_ROLL = 5


# ============================ A. 网络发现 ============================

def _enum_local_network():
    """枚举本机所有 IPv4 地址，返回 [(ip, prefix_len)]。

    三级兜底：默认出口 IP → 主机名解析 → ipconfig 全量解析（能拿到
    192.168.56.1 / 10.75.19.42 这类全部网卡）。
    掩码从 ipconfig 的「子网掩码」行真实解析（机房常配 /23、/22，
    若一律按 /24 会把教师机所在的相邻段整片漏掉）。
    """
    found = []

    def _add(ip, m=24):
        if not ip:
            return
        ip = str(ip).strip()
        if not ip or ip.startswith('127.') or ip == '0.0.0.0':
            return
        for i, (ex, _em) in enumerate(found):
            if ip == ex:
                if m > found[i][1]:      # 同一 IP 选更宽的掩码（/23 优于 /24）
                    found[i] = (ip, m)
                return
        found.append((ip, m))

    def _mask_to_prefix(text):
        """255.255.224.0 -> 19；解析失败返回 24。"""
        try:
            parts = [int(x) for x in text.strip().split('.')]
            if len(parts) != 4:
                return 24
            bits = ''.join(bin(p & 255)[2:].zfill(8) for p in parts)
            n = bits.count('1')
            return n if 8 <= n <= 32 else 24
        except Exception:
            return 24

    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(('8.8.8.8', 80))
        _add(s.getsockname()[0])
        s.close()
    except Exception:
        pass

    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            _add(info[4][0])
    except Exception:
        pass

    if sys.platform == 'win32':
        try:
            import subprocess
            r = subprocess.run(['ipconfig'], stdout=subprocess.PIPE,
                               stderr=subprocess.DEVNULL, timeout=8,
                               creationflags=0x08000000)   # CREATE_NO_WINDOW
            txt = r.stdout.decode('gbk', 'ignore')
            cur_ip, cur_mask = None, None
            for line in txt.splitlines():
                low = line.lower()
                if 'ipv4' in low and ':' in line:
                    cur_ip = line.rsplit(':', 1)[1].strip()
                    cur_mask = None
                elif ('subnet' in low or 'subnet mask' in low
                      or '子网掩码' in low) and ':' in line:
                    cur_mask = line.rsplit(':', 1)[1].strip()
                    if cur_ip:
                        _add(cur_ip, _mask_to_prefix(cur_mask))
                        cur_ip = None
                elif 'mask' in low and ':' in line and cur_ip:
                    # 英文系统偶见 "Mask : 255.255.224.0"
                    _add(cur_ip, _mask_to_prefix(line.rsplit(':', 1)[1].strip()))
                    cur_ip = None
            if cur_ip:
                _add(cur_ip, 24)
        except Exception:
            pass

    if not found:
        found = [('192.168.1.2', 24)]
    return found


def _broadcast_targets():
    """所有本机网段的定向广播地址 + 全局广播。

    /23 段要发 x.19.255 和 x.18.255 两个定向广播（子网只在一个 /24 边界
    内可达），因此按掩码把整段里每个广播地址都算出来。
    """
    addrs = ['255.255.255.255']
    for ip, m in _enum_local_network():
        try:
            n = [int(x) for x in ip.split('.')]
            bits = 32 - m
            base = (n[0] << 24) | (n[1] << 16) | (n[2] << 8) | n[3]
            net = base & ((0xFFFFFFFF << bits) & 0xFFFFFFFF)
            # 每个 /24 子块的广播地址
            for k in range(0, 1 << bits, 256):
                b = (net + k + 255) & 0xFFFFFFFF
                a = '%d.%d.%d.255' % ((b >> 24) & 255, (b >> 16) & 255, (b >> 8) & 255)
                if a not in addrs:
                    addrs.append(a)
        except Exception:
            pass
        a = '.'.join(ip.split('.')[:3]) + '.255'
        if a not in addrs:
            addrs.append(a)
    return addrs


def _patch_server_broadcast(main):
    """A1：广播改为群发所有本机网段的定向广播地址。"""
    NS = getattr(main, 'NetServer', None)
    if NS is None or getattr(NS, '_fc_bcast_fixed', False):
        return
    NS._fc_bcast_fixed = True

    def broadcast_beacon(self, now):
        if now - self.last_bcast < BCAST_INTERVAL:
            return
        self.last_bcast = now
        try:
            import json as _json
            pkt = _json.dumps({'t': 'fc_teacher', 'port': self.port,
                               'n': (self.core.online)()}).encode()
            port = self.bcast_addr[1]
            for a in _broadcast_targets():
                try:
                    self.usock.sendto(pkt, (a, port))
                except OSError:
                    pass
        except Exception:
            pass

    NS.broadcast_beacon = broadcast_beacon


# A3：教师机固定地址（写在代码里的默认值，2026-11-23 由 coolwulf 确认）
# 改这一行即可换教师机；也可以在 client 目录放 server.txt 覆盖，无需重新打包。
TEACHER_IP = '10.75.22.59'
TEACHER_PORT = 9000


def _read_forced_server():
    """A3：读取指定教师机地址。

    优先级：server.txt（运维临时改，无需重打包）> 内置 TEACHER_IP >
            配置文件 json（自动发现后记住的地址）
    教师机 IP 是固定的（2026-11-23 用户确认 10.75.22.59），
    因此配置文件里自动发现的地址不得反过来覆盖内置值。
    """
    import os as _os
    import json as _json
    paths = []
    try:
        base = _os.path.dirname(sys.executable) if getattr(sys, 'frozen', False) \
            else _os.path.dirname(_os.path.abspath(sys.argv[0] or '.'))
        paths.append(_os.path.join(base, 'server.txt'))
    except Exception:
        pass
    paths.append(_os.path.join(_os.path.expanduser('~'), 'server.txt'))
    for p in paths:
        try:
            if _os.path.isfile(p):
                raw = open(p, encoding='utf-8-sig', errors='ignore').read().strip()
                if not raw:
                    continue
                raw = raw.split('\n')[0].split('#')[0].strip()
                if ':' in raw:
                    host, prt = raw.split(':', 1)
                    return (host.strip(), int(prt.strip()))
                parts = raw.replace('\t', ' ').split()
                if len(parts) >= 2:
                    try:
                        return (parts[0], int(parts[1]))
                    except Exception:
                        pass
                return (raw, TCP_PORT)
        except Exception:
            continue
    # 内置固定值优先于「上次自动发现的地址」（后者可能记的是错 IP）
    try:
        cfgp = _os.path.join(_os.path.expanduser('~'), '.flyingchess_client.json')
        if _os.path.isfile(cfgp):
            cfg = _json.load(open(cfgp, encoding='utf-8'))
            cfg['server'] = [TEACHER_IP, TEACHER_PORT]   # 顺手纠正旧配置
            try:
                _json.dump(cfg, open(cfgp, 'w', encoding='utf-8'),
                          ensure_ascii=False, indent=2)
            except Exception:
                pass
    except Exception:
        pass
    return (TEACHER_IP, TEACHER_PORT)



def _scan_targets(local_ip):
    """候选扫描主机列表（整数 IP，已去掉自身与本机网卡）。

    顺序即优先级：教师机固定地址 → 教师机所在 /24 全段 →
    本机网段（按真实掩码）→ 本机相邻 /24。
    """
    out = []
    seen = set()

    def _push(a):
        if a in seen:
            return
        seen.add(a)
        out.append(a)

    n_self = None
    try:
        n_self = [int(x) for x in local_ip.split('.')]
    except Exception:
        pass

    # 教师机固定地址打头（用户确认 2026-11-23：10.75.22.59）
    try:
        t = [int(x) for x in TEACHER_IP.split('.')]
        _push((t[0] << 24) | (t[1] << 16) | (t[2] << 8) | t[3])
        # 教师机同 /24 全段
        for h in range(1, 255):
            _push((t[0] << 24) | (t[1] << 16) | (t[2] << 8) | h)
        # 教师机相邻 /24（22 -> 21、23）
        for dz in (-1, 1):
            s = t[2] + dz
            if 0 <= s <= 255:
                for h in (1, 254):
                    _push((t[0] << 24) | (t[1] << 16) | (s << 8) | h)
    except Exception:
        pass

    # 本机网段（按真实掩码）
    masklen = 24
    for ip, m in _enum_local_network():
        if ip == local_ip:
            masklen = m
            break
    if n_self is not None:
        bits = 32 - masklen
        base = (n_self[0] << 24) | (n_self[1] << 16) | (n_self[2] << 8) | n_self[3]
        net = base & ((0xFFFFFFFF << bits) & 0xFFFFFFFF)
        for a in range(net + 1, net + (1 << bits) - 1):
            _push(a)
        # 相邻 /24
        seg3 = n_self[2]
        for dz in (-1, 1):
            s = seg3 + dz
            if 0 <= s <= 255:
                for h in range(1, 255):
                    _push((n_self[0] << 24) | (n_self[1] << 16) | (s << 8) | h)

    if len(out) > 6000:
        out = out[:6000]
    return out


def _probe_wide(local_ip, port=None, state=None):
    """A2：按候选表逐台探测（每帧 1 台，0.06s 超时，不卡界面）。

    原版 unicast_probe 只扫自身前 24 位的前 32 台，教师机在隔壁段
    （10.75.19.x vs 10.75.22.x）永远扫不到。
    """
    port = port or TCP_PORT
    if not local_ip:
        return None
    if state is None:
        state = {}

    if state.get('lip') != local_ip or not state.get('list'):
        state.clear()
        state.update({'lip': local_ip, 'list': _scan_targets(local_ip),
                      'idx': 0, 'round': 0})

    lst = state['list']
    idx = state.get('idx', 0)
    if idx >= len(lst):
        state['round'] = state.get('round', 0) + 1
        if state['round'] > 3:
            return None
        idx = 0
    state['idx'] = idx + 1

    v = lst[idx]
    ip = '%d.%d.%d.%d' % ((v >> 24) & 255, (v >> 16) & 255,
                          (v >> 8) & 255, v & 255)
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        s.settimeout(0.06)
        s.connect((ip, port))
        s.close()
        state['idx'] = 0
        return (ip, port)
    except Exception:
        return None


def _patch_client_scan(main):
    """A2+A3：客户端跨网段探测 + 指定 IP 直连优先。"""
    App = getattr(main, 'ClientApp', None)
    if App is None or getattr(App, '_fc_scan_fixed', False):
        return
    App._fc_scan_fixed = True

    _orig_init = App.__init__

    def __init__(self, *a, **kw):
        _orig_init(self, *a, **kw)
        try:
            forced = _read_forced_server()
            if forced:
                self.cfg['server'] = [forced[0], forced[1]]
                self.last_probe = -1e9
        except Exception:
            pass

    App.__init__ = __init__

    def scan_step(self, now, cfg_save=True):
        # ① 广播（最快路径，教师机主动通报）
        try:
            f = self.scanner.pump_broadcast()
            if f:
                self.conn_label = '%s:%d（广播）' % (f[0], f[1])
                try:
                    if (self.try_connect)(*f):
                        if cfg_save:
                            self.cfg['server'] = [f[0], f[1]]
                            main.save_config(self.cfg)
                        return True
                except Exception:
                    pass
        except Exception:
            pass

        # ② 固定/已保存地址直连（1.5s 一轮，无广播也能连上）
        if now - self.last_probe >= 1.5:
            self.last_probe = now
            sv = self.cfg.get('server') or [TEACHER_IP, TEACHER_PORT]
            try:
                host = sv[0]
                port = int(sv[1])
                if self.try_connect(host, port):
                    self.conn_label = '%s:%d（直连）' % (host, port)
                    return True
                else:
                    self.conn_label = '%s:%d（连不上，重试中）' % (host, port)
            except Exception:
                pass

            # ③ 逐台兜底扫描（每轮 1 台，不阻塞界面）
            try:
                lip = self.scanner.get_local_ip()
                r = _probe_wide(lip, state=self._probe_state)
                if r:
                    self.conn_label = '%s:%d（扫描）' % (r[0], r[1])
                    try:
                        if (self.try_connect)(*r):
                            if cfg_save:
                                self.cfg['server'] = [r[0], r[1]]
                                main.save_config(self.cfg)
                            return True
                    except Exception:
                        pass
            except Exception:
                pass
        return False

    App.scan_step = scan_step


# ========================= B. 撞机/代币/道具 =========================

COIN_PER_KILL = 1
ITEM_SHOP = {
    'speed':  {'name': '加速符', 'short': '加速', 'cost': 2,
               'desc': '掷骰点数翻倍（最多 12），自动生效'},
    'shield': {'name': '护盾',   'short': '护盾', 'cost': 3,
               'desc': '被撞时自动抵挡一次，不掉回起点'},
    'magnet': {'name': '磁铁',   'short': '磁铁', 'cost': 4,
               'desc': '掷骰额外 +3 格，自动生效'},
}
ITEM_ORDER = ['speed', 'shield', 'magnet']

# ============ 道具全自动（v9.6，2026-11-24）============
# 学生端不再有任何购买/使用按钮，点了会崩（未连接的 app.net、控件重叠等）。
# 改为服务端在「代币够」时自动兑换、在合适时机自动消耗：
#   ① 攒够某道具的钱 → 服务端立刻扣币 +1 件（不用学生点）
#   ② 加速/磁铁 → 下一次掷骰时自动消耗（掷骰瞬间生效）
#   ③ 护盾     → 被撞瞬间自动抵挡，消耗 1 件
# 兑换优先级：护盾 > 加速 > 磁铁（护盾最能保命，先给它）。
AUTO_BUY_ORDER = ['shield', 'speed', 'magnet']

# 一次最多囤几件同种道具，避免代币全砸在一种上
AUTO_ITEM_CAP = 2


def _auto_shop(self, p, coin_get, coin_set, items_get):
    """代币够就自动兑换道具（服务端调用，无客户端参与）。

    返回本次新兑换的道具名，没兑换返回 None。
    优先级 AOTO_BUY_ORDER；某道具已达上限就试下一个。
    """
    now_coin = coin_get(p)
    for key in AUTO_BUY_ORDER:
        spec = ITEM_SHOP.get(key)
        if spec is None:
            continue
        it = items_get(p)
        if int(it.get(key, 0) or 0) >= AUTO_ITEM_CAP:
            continue
        if now_coin < spec['cost']:
            continue
        coin_set(p, now_coin - spec['cost'])
        it[key] = int(it.get(key, 0) or 0) + 1
        return key
    return None


def _patch_server_rules(main):
    """B1+B2+B3+C1：撞机修复、代币、道具、起飞。

    状态存在 ServerCore 上（_fc_coin / _fc_items / _fc_fx），以 pid 为键，
    避开 Player.__slots__ 无法新增属性的限制。
    """
    SC = getattr(main, 'ServerCore', None)
    if SC is None or getattr(SC, '_fc_rules_fixed', False):
        return
    SC._fc_rules_fixed = True

    # ---- 状态存取（全部挂在 ServerCore 上） ----
    def _init_store(self):
        if not hasattr(self, '_fc_coin'):
            self._fc_coin = {}
            self._fc_items = {}
            self._fc_fx = {}
            self._fc_fx_last = None
            # v9.7 击落天梯榜：{pid: 击落数}
            self._fc_kills = {}
            # v9.7 「谁击落了谁」：{被击落pid: 凶手pid}
            self._fc_kill_by = {}
            # v9.7 凶手名显示剩余时间 {被击落pid: 秒}
            self._fc_kill_until = {}
            # v9.8 守护机制：{pid: {'st': ..., 'qid': ..., ...}}
            self._fc_gd = {}
            self._fc_gd_seq = 0
            self._fc_gd_pending = []
            # 已到达玩家累计正确字数；每满 5 字发放一次守护挑战。
            self._fc_gd_chars = {}
            # v9.12：抢答对局 {对局id: {'a','b','q','ans','deadline','winner',...}}
            self._fc_duels = {}
            self._fc_duel_seq = 0

    def _coin(self, p):
        st = getattr(self, '_fc_coin', None)
        if not isinstance(st, dict):
            self._fc_coin = st = {}
        return int(st.get(p.pid, 0) or 0)

    def _set_coin(self, p, v):
        if not isinstance(getattr(self, '_fc_coin', None), dict):
            self._fc_coin = {}
        self._fc_coin[p.pid] = int(v)

    def _items(self, p):
        st = getattr(self, '_fc_items', None)
        if not isinstance(st, dict):
            self._fc_items = st = {}
        it = st.get(p.pid)
        if not isinstance(it, dict):
            it = {}
            st[p.pid] = it
        return it

    def _set_fx(self, p, name, dur=0.6, at=None, meta=None):
        """登记特效；at 钉住发生坐标，meta 是可选动画参数。"""
        if name in ('speed', 'magnet') or meta:
            overlays = getattr(self, '_fc_fx_overlays', None)
            if overlays is None:
                self._fc_fx_overlays = overlays = {}
            overlays[p.pid, name] = (float(dur), at, meta)
        if not isinstance(getattr(self, '_fc_fx', None), dict):
            self._fc_fx = {}
        cur = self._fc_fx.get(p.pid)
        if cur and FX_PRIO.get(name, 0) < FX_PRIO.get(cur[0], 0):
            return
        rec = [name, float(dur)]
        if at is not None:
            try:
                rec.extend((float(at[0]), float(at[1])))
            except Exception:
                pass
        if meta:
            while len(rec) < 6:
                rec.append(None)
            rec.append(dict(meta))
        self._fc_fx[p.pid] = rec

    def _strike_fx(self, attacker, target, source=None):
        if source is None:
            source = (attacker.plane.get('x'), attacker.plane.get('y'))
        impact = (target.plane.get('x'), target.plane.get('y'))
        flight = STRIKE_FLIGHT if None not in source + impact else 0.0
        _set_fx(self, attacker, 'strike', COMBO_KILL_FX_DUR, at=source,
                meta={'target': impact} if flight else None)
        return impact, flight

    SC._set_fx = _set_fx      # 挂到类上：测试与其它补丁均可直接调用
    SC._fc_coin_get = _coin
    SC._fc_items_get = _items

    # ---- v9.7 击落天梯榜 ----
    def _fc_kill_credit(self, p):
        """给击落者记 +1 击杀数。"""
        if not isinstance(getattr(self, '_fc_kills', None), dict):
            self._fc_kills = {}
        self._fc_kills[p.pid] = int(self._fc_kills.get(p.pid, 0) or 0) + 1

    def _fc_kill_count(self, p):
        st = getattr(self, '_fc_kills', None)
        if not isinstance(st, dict):
            return 0
        return int(st.get(p.pid, 0) or 0)

    def _fc_kill_ladder(self, limit=10):
        """生成天梯榜：[{pid,name,team,kills,online}]，按击杀数降序、同名按 pid 稳定。

        只列击杀数 > 0 的人，避免榜单被一堆 0 挤满（榜单要一眼看得懂）。
        返回的是普通 dict 列表，可直接 json 序列化下发给两端。
        """
        out = []
        try:
            for q in self.players.values():
                n = _fc_kill_count(self, q)
                if n <= 0:
                    continue
                out.append({'i': q.pid, 'n': q.name, 't': q.team,
                            'k': n,
                            'c': 1 if getattr(q, 'connected', False) else 0})
        except Exception:
            return []
        # 击杀多的在前；同分按 pid 升序（保证刷新时顺序不跳来跳去）
        out.sort(key=lambda r: (-r['k'], r['i']))
        return out[:limit]

    def _fc_reset_kills(self):
        """开新一局时清空榜单（_init_store 只建不重置，这里显式清）。"""
        self._fc_kills = {}
        self._fc_kill_by = {}
        self._fc_kill_until = {}

    SC._fc_kill_credit = _fc_kill_credit
    SC._fc_kill_count = _fc_kill_count
    SC._fc_kill_ladder = _fc_kill_ladder
    SC._fc_reset_kills = _fc_reset_kills

    def _fc_pick_mvp(self):
        """本局 MVP = 击落王。没人击落过（全 0）就返回 None，不播 MVP 动画。

        并列时按 pid 升序取先加入的，保证每一端算出来/刷新后都是同一个人。
        """
        try:
            best, best_n = None, 0
            for q in self.players.values():
                n = _fc_kill_count(self, q)
                if n > best_n:
                    best, best_n = q, n
            if best is None:
                return None
            return {'i': best.pid, 'n': best.name, 't': best.team, 'k': best_n}
        except Exception:
            return None

    SC._fc_pick_mvp = _fc_pick_mvp

    # ---- v9.8 守护机制：到达后答网络判断题，答对后猜拳击退敌方已到达者 ----
    # ---- v9.12 改为「限时抢答」：到达的人两两配对抢同一道题，先答对者赢 ----
    GD_Q_SECONDS = 30.0
    GD_RPS_SECONDS = 30.0
    GD_PICK_NAME = ('石头', '剪刀', '布')
    # v9.12：抢答窗口 10 秒；窗口内没人答对 → 这一轮机会直接作废
    GD_DUEL_SECONDS = 10.0
    GD_DUEL_RESULT_WINDOW = 2.2    # 结果窗：过了才能再报名

    def _gd_next_id(self):
        self._fc_gd_seq = int(getattr(self, '_fc_gd_seq', 0) or 0) + 1
        return self._fc_gd_seq

    def _gd_state(self, p):
        tab = getattr(self, '_fc_gd', None)
        if not isinstance(tab, dict):
            self._fc_gd = tab = {}
        st = tab.get(p.pid)
        if not isinstance(st, dict):
            st = {'st': 'idle'}
            tab[p.pid] = st
        return st

    def _gd_send(self, p, obj):
        try:
            if p.conn is not None:
                self.send(p.conn, obj)
        except Exception:
            pass

    def _gd_enemy_done(self, p):
        """返回随机一个已到达且非本队的敌方玩家。"""
        arr = []
        try:
            for q in self.players.values():
                if q.pid == p.pid or q.team == p.team:
                    continue
                if not getattr(q, 'done', False):
                    continue
                arr.append(q)
        except Exception:
            return None
        if not arr:
            return None
        try:
            return self.rng.choice(arr)
        except Exception:
            return arr[0]

    def _gd_begin(self, p, now):
        """已到达玩家每累计答对五字，报名参加一次抢答。

        v9.12 起守护改成「对局制」：到达终点的同学两两配对抢同一道题，
        这里只给 p 记一次报名资格，真正的配对与出题由 _gd_make_pairs 统一安排。
        """
        if (getattr(self, 'phase', '') != 'play' or not getattr(p, 'done', False)
                or p.plane.get('ph') != 'done'):
            return False
        st = _gd_state(self, p)
        if st.get('st') not in (None, 'idle', 'done') or int(st.get('queued', 0) or 0) <= 0:
            return False
        if now < st.get('next_at', 0):
            return False
        queued = int(st['queued']) - 1
        st.clear()
        if queued:
            st['queued'] = queued
        st.update({'st': 'waiting', 'signed': now})
        return True

    def _gd_duel(self, did):
        return getattr(self, '_fc_duels', {}).get(did)

    def _gd_make_pairs(self, now):
        """把报名的同学两两配对（不同队），为每一对开一场抢答。

        配对规则：随机洗牌后依次配对，同队的人不配对（往后顺延找别队的）。
        奇数时多出来的人这轮轮空 —— 他的报名机会保留，下一轮再配。
        """
        try:
            if getattr(self, 'phase', '') != 'play':
                return False
            cands = []
            for p in self.players.values():
                if not getattr(p, 'done', False) or p.plane.get('ph') != 'done':
                    continue
                if not getattr(p, 'connected', True):
                    continue
                st = _gd_state(self, p)
                if st.get('st') != 'waiting':
                    continue
                cands.append(p)
            if len(cands) < 2:
                return False
            # 随机洗牌（用服务端 rng，保证可复现）
            try:
                self.rng.shuffle(cands)
            except Exception:
                cands.sort(key=lambda q: q.pid)
            used = set()
            pairs = []
            for p in cands:
                if p.pid in used:
                    continue
                mate = None
                for q in cands:
                    if q.pid == p.pid or q.pid in used:
                        continue
                    if q.team == p.team:
                        continue          # 同队不配对
                    mate = q
                    break
                if mate is None:
                    continue              # 找不到别队的人 → 这轮轮空
                used.add(p.pid); used.add(mate.pid)
                pairs.append((p, mate))
            if not pairs:
                return False
            for a, b in pairs:
                _gd_open_duel(self, a, b, now)
            return True
        except Exception:
            return False

    def _gd_open_duel(self, a, b, now):
        """开一场抢答：双方同题，10 秒窗口。"""
        try:
            did = int(getattr(self, '_fc_duel_seq', 0) or 0) + 1
            self._fc_duel_seq = did
            # 出题：优先 AI，失败回落内置题库（异步，不阻塞主循环）
            q_obj = _gd_fallback_question(self)
            duel = {
                'id': did, 'a': a.pid, 'b': b.pid,
                'q': q_obj['q'], 'ans': bool(q_obj['a']), 'why': q_obj.get('why', ''),
                'src': 'fallback',
                'deadline': now + GD_DUEL_SECONDS,
                'winner': None, 'out': None, 'state': 'open',
            }
            self._fc_duels[did] = duel
            for p in (a, b):
                st = _gd_state(self, p)
                st.clear()
                st.update({'st': 'duel', 'duel': did, 'id': did,
                           'started': now, 'deadline': duel['deadline']})
                other = b if p is a else a
                _gd_send(self, p, {'t': 'gd_q', 'id': did, 'q': duel['q'],
                                   'left': int(GD_DUEL_SECONDS), 'src': duel['src'],
                                   'duel': did,
                                   'opponent': {'i': other.pid, 'n': other.name,
                                                't': other.team}})
            self.event('⚡ 抢答：%s VS %s（%s队 VS %s队）'
                       % (a.name, b.name, _TEAM_CN.get(a.team, a.team),
                          _TEAM_CN.get(b.team, b.team)), 'guard')
            return did
        except Exception:
            return None

    def _gd_deliver(self, p, qid, question, now):
        """兼容旧流程：AI 异步回题后投递（v9.12 的抢答用内置题库同步开题）。"""
        st = _gd_state(self, p)
        if st.get('id') != qid or st.get('st') != 'loading':
            return
        if not isinstance(question, dict) or not question.get('q'):
            question = _gd_fallback_question(self)
        st.update(question)
        st['st'] = 'question'
        # 该请求已消费，避免旧 pending 项在后续每帧重复保留。
        pending = getattr(self, '_fc_gd_pending', None)
        if isinstance(pending, list):
            self._fc_gd_pending = [x for x in pending if not (x[0] == p.pid and x[1] == qid)]
        st['deadline'] = now + GD_Q_SECONDS
        _gd_send(self, p, {'t': 'gd_q', 'id': qid, 'q': st['q'],
                           'left': int(GD_Q_SECONDS), 'src': st.get('src')})
        self.event('守护：%s 到达终点，开始网络答题' % p.name, 'guard')

    def _gd_reset_to_base(q):
        q.act = None
        q.done = False
        q.plane['ph'] = 'base'
        q.plane['pos'] = None
        try:
            q.plane['x'], q.plane['y'] = BASE_SLOT_POS[q.team][q.slot]
        except Exception:
            pass

    def _gd_drop(self, q, now):
        """不在终点：作废守护机会与字数进度；正在答题/猜拳/抢答则立即结束。每帧调用，需幂等。"""
        st = getattr(self, '_fc_gd', {}).get(q.pid)
        if not isinstance(st, dict):
            return
        if st.get('st') == 'duel':
            # 抢答中掉线/被打回：这一局对他结束（对手若还在窗口内可以继续抢）
            duel = _gd_duel(self, st.get('duel'))
            if duel is not None and duel.get('state') == 'open':
                duel['out'] = q.pid
                try:
                    _gd_send(self, q, {'t': 'gd_end', 'id': duel.get('id'),
                                       'result': 'safe', 'why': '你已离开终点',
                                       'win': 0, 'reward': ''})
                except Exception:
                    pass
                st['st'] = 'done'
                st['result'] = 'safe'
                st['why'] = '你已离开终点'
                st['next_at'] = now + GD_DUEL_RESULT_WINDOW
                try:
                    self._fc_gd_chars.pop(q.pid, None)
                except Exception:
                    pass
                return
        if st.get('st') in ('loading', 'question', 'rps'):
            _gd_finish(self, q, st, 'safe', '你已离开终点', now)
        if st.get('st') != 'idle' or st.get('queued'):
            st.pop('queued', None)
            st.clear()
            st['st'] = 'idle'
        try:
            self._fc_gd_chars.pop(q.pid, None)
        except Exception:
            pass

    def _gd_answer(self, conn, m, now):
        """抢答判定：先答对者赢；答错者出局，对手继续；窗口内都没答对 → 机会作废。"""
        p = self._by_conn(conn)
        if p is None:
            return
        st = _gd_state(self, p)
        did = st.get('duel')
        duel = _gd_duel(self, did)
        if duel is None or st.get('st') != 'duel':
            return
        if m.get('id') != did:
            return
        if duel.get('state') != 'open':
            return
        if now > float(duel.get('deadline', 0) or 0):
            _gd_close_duel(self, duel, None, 'timeout', '抢答超时，双方未答对', now)
            return
        # 已经出局的人不能再答
        if duel.get('out') == p.pid:
            return
        val = m.get('a')
        if isinstance(val, str):
            val = val.lower() in ('1', 'true', 'yes', '对')
        else:
            val = bool(val)
        correct = val == bool(duel.get('ans'))
        if not correct:
            # 答错 → 出局，对手继续抢（窗口不重置）
            duel['out'] = p.pid
            try:
                _gd_send(self, p, {'t': 'gd_miss', 'id': did, 'why': duel.get('why', '')})
            except Exception:
                pass
            other = self.players.get(duel['b'] if duel['a'] == p.pid else duel['a'])
            if other is not None:
                try:
                    _gd_send(self, other, {'t': 'gd_watch', 'id': did,
                                           'left': max(0, int(duel['deadline'] - now))})
                except Exception:
                    pass
            self.event('守护抢答：%s 答错，出局' % p.name, 'guard')
            # 对手已经出局（两人各错一次）→ 本轮结束
            if duel.get('out') is not None and duel['out'] != p.pid:
                _gd_close_duel(self, duel, None, 'fail', '双方都答错了', now)
            return
        # 答对 → 赢
        _gd_close_duel(self, duel, p.pid, 'win', '', now)

    def _gd_close_duel(self, duel, winner_pid, result, why, now):
        """结束一场抢答：发结果、结算奖励、锁定双方的机会。"""
        try:
            duel['state'] = 'closed'
            duel['winner'] = winner_pid
            winner = self.players.get(winner_pid) if winner_pid else None
            loser = None
            if winner is not None:
                other = duel['b'] if duel['a'] == winner.pid else duel['a']
                loser = self.players.get(other)
            reward = ''
            if winner is not None:
                reward = _gd_reward(self, winner, loser, now)
            for pid in (duel['a'], duel['b']):
                q = self.players.get(pid)
                if q is None:
                    continue
                st = _gd_state(self, q)
                st['st'] = 'done'
                st['result'] = result
                st['why'] = why or ''
                st['next_at'] = now + GD_DUEL_RESULT_WINDOW
                # v9.12：答完这一次，字数进度清零 —— 要重新打满 5 字才能再报名
                try:
                    self._fc_gd_chars.pop(pid, None)
                except Exception:
                    pass
                won = (winner is not None and pid == winner.pid)
                try:
                    _gd_send(self, q, {'t': 'gd_end', 'id': duel['id'],
                                       'result': result, 'why': why or '',
                                       'win': 1 if won else 0,
                                       'opponent': None,
                                       'reward': reward if won else ''})
                except Exception:
                    pass
            if winner is not None:
                self.event('🏅 抢答获胜：%s（%s队）%s'
                           % (winner.name, _TEAM_CN.get(winner.team, winner.team),
                              reward or ''), 'win')
            else:
                self.event('守护抢答：无人答对，机会作废', 'guard')
            return True
        except Exception:
            return False

    def _gd_reward(self, winner, loser, now):
        """赢家奖励：① 把一架已到终点的敌机打回停机坪 ② 让最接近终点的友机立刻抵达。

        返回给界面看的奖励说明文本。
        """
        parts = []
        try:
            # ① 踢走一架【已到达终点】的敌方飞机。
            # 优先打「不是本轮对手」的敌机 —— 把对手拽回停机坪意义不大
            # （他已经答完题了），打别的队的敌机对局势更有影响。
            # 实在没有别的敌机，才打对手。
            victim = None
            fallback_v = None
            for q in self.players.values():
                if q.pid == winner.pid or q.team == winner.team:
                    continue
                if not getattr(q, 'done', False):
                    continue
                if q.plane.get('ph') != 'done':
                    continue
                if loser is not None and q.pid == loser.pid:
                    if fallback_v is None or q.pid < fallback_v.pid:
                        fallback_v = q
                    continue
                if victim is None or q.pid < victim.pid:
                    victim = q
            if victim is None:
                victim = fallback_v
            if victim is not None:
                _fc_knock_to_base(self, victim, winner, now)
                parts.append('击落 %s' % victim.name)
            # ② 让最接近终点的友机立刻抵达
            mate = None
            for q in self.players.values():
                if q.team != winner.team or q.pid == winner.pid:
                    continue
                if getattr(q, 'done', False):
                    continue
                ph = q.plane.get('ph')
                if ph not in ('ring', 'runway'):
                    continue
                pos = q.plane.get('pos')
                if pos is None:
                    continue
                try:
                    pos = int(pos)
                except Exception:
                    continue
                if pos >= POS_DONE:
                    continue
                if mate is None or pos > mate[1]:
                    mate = (q, pos)
            if mate is not None:
                if _fc_zip_to_done(self, mate[0], mate[1], now):
                    parts.append('%s 立即抵达' % mate[0].name)
        except Exception:
            pass
        return '，'.join(parts)

    def _fc_knock_to_base(self, victim, killer, now):
        """把 victim 打回停机坪（复用击落的特效与凶手名）。"""
        try:
            impact, flight = _strike_fx(self, killer, victim)
            victim.done = False
            victim.plane['ph'] = 'base'
            victim.plane['pos'] = None
            try:
                bx, by = BASE_SLOT_POS[victim.team][victim.slot]
                victim.plane['x'], victim.plane['y'] = bx, by
            except Exception:
                pass
            duration = FX_DUR['down'] + flight
            _set_fx(self, victim, 'down', duration, at=impact,
                    meta={'delay': flight} if flight else None)
            try:
                self._fc_kill_by[victim.pid] = killer.pid
                self._fc_kill_until[victim.pid] = duration
            except Exception:
                pass
            try:
                _fc_kill_credit(self, killer)
                _set_coin(self, killer, _coin(self, killer) + COIN_PER_KILL)
            except Exception:
                pass
            try:
                _try_auto_shop(self, killer)
            except Exception:
                pass
            return True
        except Exception:
            return False

    def _fc_zip_to_done(self, q, pos, now):
        """让 q 从 pos 立刻抵达终点（沿跑道逐格冲到 POS_DONE）。

        只支持「一步到位」的情况：跑道段 pos 100..110（v = 111 - pos），
        以及环上 pos 92 / 99（v=12 能跨过跑道直达终点）。
        其余位置 v=1..12 都会反弹回退 —— 那种就不加速了（宁可不动也不出错）。
        """
        try:
            v = None
            for cand in range(1, 13):
                try:
                    fin, _path = compute_move(pos, cand, team=q.team)
                except Exception:
                    continue
                if fin == POS_DONE:
                    v = cand
                    break
            if v is None:
                return False
            segs = []
            prev = pos
            try:
                fin, path = compute_move(pos, v, team=q.team)
            except Exception:
                return False
            for nxt in path:
                try:
                    fx, fy = pos_coord(q.team, prev)
                    tx, ty = pos_coord(q.team, nxt)
                except Exception:
                    return False
                # _seg 在 server.py 里（__main__），闭包能拿到 main
                seg = main._seg('step', prev, nxt, fx, fy, tx, ty, STEP_MS)
                segs.append(seg)
                prev = nxt
            if not segs:
                return False
            segs[-1]['done'] = True
            q.act = {'v': v, 'stage': 'move', 'segs': segs, 'i': 0, 'prog': 0.0}
            q.plane['ph'] = 'runway' if pos < RING_N else 'runway'
            return True
        except Exception:
            return False

    def _gd_finish(self, p, st, result, why, now, target=None, you=None, enemy=None):
        """兼容旧流程的收尾（v9.12 的抢答走 _gd_close_duel）。"""
        st['st'] = 'done'
        st['result'] = result
        st['why'] = why or ''
        _gd_send(self, p, {'t': 'gd_end', 'id': st.get('id'),
                           'result': result, 'why': why or '',
                           'you': you, 'enemy': enemy,
                           'target': ({'i': target.pid, 'n': target.name, 't': target.team}
                                      if target is not None else None)})
        st['next_at'] = now + GD_DUEL_RESULT_WINDOW

    def _gd_pick(self, conn, m, now):
        p = self._by_conn(conn)
        if p is None:
            return
        st = _gd_state(self, p)
        if st.get('st') != 'rps' or m.get('id') != st.get('id'):
            return
        if now > float(st.get('deadline', 0) or 0):
            _gd_finish(self, p, st, 'timeout', '猜拳超时', now)
            return
        try:
            pick = int(m.get('pick'))
        except Exception:
            return
        if pick not in (0, 1, 2):
            return
        target = self.players.get(st.get('target'))
        if target is None or not target.done or target.team == p.team:
            _gd_finish(self, p, st, 'safe', '对手已不在终点', now)
            return
        # 0 石头、1 剪刀、2 布；服务端随机对手出拳，客户端只能看到揭晓结果。
        try:
            enemy_pick = self.rng.randrange(3)
        except Exception:
            enemy_pick = 0
        if pick == enemy_pick:
            _gd_send(self, p, {'t': 'gd_rps', 'id': st.get('id'), 'stage': 'draw',
                               'you': pick, 'enemy': enemy_pick,
                               'left': int(GD_RPS_SECONDS),
                               'target': {'i': target.pid, 'n': target.name, 't': target.team},
                               'choices': list(GD_PICK_NAME)})
            st['deadline'] = now + GD_RPS_SECONDS
            return
        win = (pick == 0 and enemy_pick == 1) or (pick == 1 and enemy_pick == 2) or (pick == 2 and enemy_pick == 0)
        if win:
            _gd_reset_to_base(target)
            _gd_drop(self, target, now)
            _set_fx(self, target, 'hit', 1.2)
            _gd_finish(self, p, st, 'win', '%s 被打回停机坪' % target.name, now, target, pick, enemy_pick)
            self.event('守护猜拳：%s 获胜，将 %s 打回停机坪' % (p.name, target.name), 'guard')
            return
        _gd_finish(self, p, st, 'lose', '猜拳落败，守护失败', now, target, pick, enemy_pick)
        self.event('守护猜拳：%s 落败，%s 安全守住终点' % (p.name, target.name), 'guard')

    def _gd_tick(self, now):
        """每帧只做非阻塞队列轮询和截止时间检查。"""
        # AI worker 返回结果：token=(pid, qid)。
        got = _gd_ai_poll(self, lambda: _gd_fallback_question(self))
        if got is not None:
            token, question = got
            try:
                pid, qid = token
                p = self.players.get(pid)
                if p is not None:
                    _gd_deliver(self, p, qid, question, now)
            except Exception:
                pass
        # 请求超过 AI 宽限时间仍未返回，主线程直接发内置题，不再等待。
        pending = getattr(self, '_fc_gd_pending', None)
        if isinstance(pending, list):
            keep = []
            for pid, qid, deadline in pending:
                p = self.players.get(pid)
                st = _gd_state(self, p) if p is not None else None
                if (p is not None and st.get('st') == 'loading' and
                        st.get('id') == qid and now >= deadline):
                    _gd_deliver(self, p, qid, _gd_fallback_question(self), now)
                elif p is not None and st.get('st') == 'loading':
                    keep.append((pid, qid, deadline))
            self._fc_gd_pending = keep
        # 题目/猜拳超时，保证客户端不会永久卡在全屏遮罩。
        for p in list(getattr(self, 'players', {}).values()):
            st = _gd_state(self, p)
            # 不在终点（撞机/连击/猜拳被打回、离线）→ 守护机会与进度一律作废
            if (not getattr(p, 'done', False) or p.plane.get('ph') != 'done'
                    or not getattr(p, 'connected', True)):
                _gd_drop(self, p, now)
                continue
            if getattr(self, 'phase', '') != 'play':
                if st.get('st') in ('loading', 'question', 'rps'):
                    _gd_finish(self, p, st, 'safe', '对局已结束', now)
                elif st.get('st') == 'duel':
                    duel = _gd_duel(self, st.get('duel'))
                    if duel is not None and duel.get('state') == 'open':
                        _gd_close_duel(self, duel, None, 'safe', '对局已结束', now)
                    else:
                        st['st'] = 'done'
                        st['next_at'] = now + GD_DUEL_RESULT_WINDOW
                elif st.get('st') == 'waiting':
                    # 对局结束：报名的机会作废，不再配对
                    st['st'] = 'idle'
                    st.pop('queued', None)
                continue
            # v9.12：抢答对局超时（10 秒内没人答对）→ 双方机会作废
            if st.get('st') == 'duel':
                duel = _gd_duel(self, st.get('duel'))
                if duel is None:
                    st['st'] = 'done'
                    st['next_at'] = now + GD_DUEL_RESULT_WINDOW
                elif duel.get('state') == 'open' and now >= float(duel.get('deadline', 0) or 0):
                    _gd_close_duel(self, duel, None, 'timeout', '抢答超时，双方未答对', now)
                continue
            if (st.get('st') in (None, 'idle', 'done') and st.get('queued', 0)
                    and float(st.get('next_at', 0) or 0) <= now):
                st['st'] = 'idle'
                _gd_begin(self, p, now)
            elif st.get('st') in ('question', 'rps') and now >= float(st.get('deadline', 0) or 0):
                _gd_finish(self, p, st, 'timeout',
                           '答题超时' if st.get('st') == 'question' else '猜拳超时', now)
        # v9.12：把报名的同学两两配对，开抢答对局。
        # 放在本帧最后：前面的循环已经把该报名的标成 'waiting'，这里就能直接配对。
        try:
            _gd_make_pairs(self, now)
        except Exception:
            pass

    SC._gd_tick = _gd_tick
    SC._gd_begin = _gd_begin
    SC._gd_answer = _gd_answer
    SC._gd_pick = _gd_pick
    SC._gd_reset_to_base = _gd_reset_to_base
    SC._gd_make_pairs = _gd_make_pairs
    SC._gd_close_duel = _gd_close_duel
    SC._gd_open_duel = _gd_open_duel
    SC._gd_reward = _gd_reward
    SC._gd_drop = _gd_drop
    SC._gd_duel = _gd_duel
    SC._fc_knock_to_base = _fc_knock_to_base
    SC._fc_zip_to_done = _fc_zip_to_done

    _orig_init_sc = SC.__init__

    def __init__(self, *a, **kw):
        _orig_init_sc(self, *a, **kw)
        _init_store(self)
        # E：首次启动时生成 combo.txt 模板，并读进开关/几率
        try:
            _ensure_combo_cfg_file()
        except Exception:
            pass
        try:
            _combo_cfg_refresh(self, force=True)
        except Exception:
            pass
        # v9.10：首次启动时生成 win.txt 模板，并读进获胜门槛
        try:
            _ensure_win_cfg_file()
        except Exception:
            pass
        try:
            _win_cfg_refresh(self, force=True)
        except Exception:
            pass
        # 守护 AI：没有 guard_ai.txt 就生成空模板（key 留空 → 只用内置题库）
        try:
            _ensure_gd_ai_cfg_file()
        except Exception:
            pass
        # 现场自查：设 GUARD_AI_SELFTEST=1 启动时立刻真实请求一次 AI，
        # 结果（成功 / key 未配 / HTTPS 失败具体原因）写进 guard_ai.log。
        # 不设这个变量就完全不联网，正常上课零影响。
        try:
            import os as _os
            if _os.environ.get('GUARD_AI_SELFTEST') == '1':
                _gd_ai_fetch()
        except Exception:
            pass

    SC.__init__ = __init__

    _orig_build_plan = getattr(SC, '_build_plan', None)
    _orig_finish = getattr(SC, '_finish_act', None)

    # ---------- C1 起飞 5/6 + B3 加速符/磁铁（全自动消耗） ----------
    def _build_plan(self, p, v):
        _init_store(self)
        # 每次掷骰前先看看代币够不够，够就自动补道具（学生无需操作）
        _try_auto_shop(self, p)
        ph = p.plane.get('ph')
        items = _items(self, p)
        # 加速符：非停机坪时骰子翻倍（自动消耗一个）
        if ph != 'base' and items.get('speed', 0) > 0 and v > 0:
            items['speed'] -= 1
            if items['speed'] <= 0:
                items.pop('speed', None)
            v = min(12, v * 2)
            _set_fx(self, p, 'speed', 0.9)
        # 磁铁：额外 +3 格（自动消耗一个），起飞阶段不生效
        if ph != 'base' and items.get('magnet', 0) > 0 and v > 0:
            items['magnet'] -= 1
            if items['magnet'] <= 0:
                items.pop('magnet', None)
            v = min(12, v + 3)
            _set_fx(self, p, 'magnet', 0.9)
        # C1：停机坪 5/6 均可起飞
        if ph == 'base' and 5 <= v <= 6:
            return _orig_build_plan(self, p, 6) if _orig_build_plan else None
        return _orig_build_plan(self, p, v) if _orig_build_plan else None

    # ---------- B1 撞机修复 + B2 代币 + 护盾 ----------
    def _finish_act(self, p, wasted=False, no_extra=False):
        a = p.act
        if a is None:
            return
        v = a.get('v', 0)
        # C1 兼容：掷出 5 视为 6（奖励再掷一次）
        if v == 5:
            a['v'] = 6
            v = 6

        seg = a['segs'][-1] if a.get('segs') else None
        p.act = None
        if wasted or seg is None:
            return
        if seg.get('home'):
            return

        _init_store(self)
        # ---- 撞机结算（正确判定：pos 非空且同格）----
        killed = []
        if (not no_extra) and p.plane.get('ph') == 'ring':
            land = seg.get('land')
            if land is not None:
                gi = ring_idx(p.team, land)
                for q in self.players.values():
                    if q.pid == p.pid or q.team == p.team:
                        continue
                    if q.plane.get('ph') != 'ring':
                        continue
                    qpos = q.plane.get('pos')
                    if qpos is None:
                        continue
                    if ring_idx(q.team, qpos) != gi:
                        continue
                    # 同格！
                    qi = _items(self, q)
                    if qi.get('shield', 0) > 0:
                        qi['shield'] -= 1
                        if qi['shield'] <= 0:
                            qi.pop('shield', None)
                        _set_fx(self, q, 'shield', 1.0)
                        continue
                    killed.append(q)

                if killed:
                    source = (seg.get('fx'), seg.get('fy'))
                    if None in source:
                        source = (p.plane['x'], p.plane['y'])
                    _, flight = _strike_fx(self, p, killed[0], source)
                    for q in killed:
                        hit_at = (q.plane['x'], q.plane['y'])
                        q.act = None
                        q.plane['ph'] = 'base'
                        q.plane['pos'] = None
                        bx, by = BASE_SLOT_POS[q.team][q.slot]
                        q.act = {'v': 0, 'stage': 'move',
                                 'segs': [main._seg('home', None, None,
                                                    q.plane['x'], q.plane['y'],
                                                    bx, by, 400)],
                                 'i': 0, 'prog': 0.0}
                        _set_fx(self, q, 'hit', FX_DUR['hit'] + flight, at=hit_at,
                                meta={'delay': flight} if flight else None)
                    # B2：击落得代币
                    _set_coin(self, p, _coin(self, p) + COIN_PER_KILL * len(killed))
                    _set_fx(self, p, 'kill', 1.0)
                    names = '、'.join(x.name for x in killed)
                    self.event('💥 %s 击落了 %s（+%d代币）'
                               % (p.name, names, COIN_PER_KILL * len(killed)),
                               'capture')
                    # 拿到代币立刻自动兑换（学生端无任何点击）
                    _try_auto_shop(self, p)

        # ---- 掷 6 奖励再掷一次 ----
        if v == 6 and not no_extra:
            if len(p.queue) < 99:
                p.queue.append(1)

        # ---- 落地特效 ----
        if seg.get('done'):
            _set_fx(self, p, 'done', 1.2)
        elif p.plane.get('ph') in ('ring', 'runway'):
            _set_fx(self, p, 'land', 0.5)

    SC._build_plan = _build_plan
    SC._finish_act = _finish_act

    # ---------- 道具全自动：define helper ----------
    def _try_auto_shop(self, p):
        """代币够就自动兑换一件道具，并在广播里说明（学生端不用点）。"""
        try:
            got = _auto_shop(self, p, lambda q: _coin(self, q),
                             lambda q, v: _set_coin(self, q, v),
                             lambda q: _items(self, q))
        except Exception:
            return None
        if got:
            spec = ITEM_SHOP[got]
            self.event('🎁 %s 自动兑换 %s（剩 %d 币，待触发）'
                       % (p.name, spec['name'], _coin(self, p)), 'shop')
        return got

    SC._try_auto_shop = _try_auto_shop

    # ---------- handle：仅保留兼容（学生端不再发 buy/use） ----------
    _orig_handle = getattr(SC, 'handle', None)

    def handle(self, conn, m, now=None):
        t = m.get('t') if isinstance(m, dict) else None
        if t in ('buy', 'use'):
            # v9.6：道具已全自动，客户端点按钮的旧协议一律不处理，
            # 只回一条提示，避免旧客户端卡在等待回执。
            try:
                self.send(conn, {'t': 'shop', 'ok': False,
                                 'err': '道具已改为自动获得，无需购买',
                                 'coin': 0, 'items': {}})
            except Exception:
                pass
            return
        if t == 'gd_ans':
            _gd_answer(self, conn, m, now if now is not None else __import__('time').time())
            return
        if t == 'gd_pick':
            _gd_pick(self, conn, m, now if now is not None else __import__('time').time())
            return
        if t == 'guard_hits':
            p = self._by_conn(conn)
            if p is not None and getattr(p, 'done', False) and getattr(self, 'phase', '') == 'play':
                try:
                    n = max(0, min(1, int(m.get('n', 0) or 0)))
                except Exception:
                    n = 0
                _init_store(self)
                chars = int(self._fc_gd_chars.get(p.pid, 0)) + n
                earned, self._fc_gd_chars[p.pid] = divmod(chars, CHARS_PER_ROLL)
                st = _gd_state(self, p)
                st['queued'] = int(st.get('queued', 0) or 0) + earned
                if earned:
                    _gd_begin(self, p, now if now is not None else __import__('time').time())
            return
        if t == 'hits':
            p = self._by_conn(conn)
            if p is not None and not getattr(p, 'done', False):
                if now is None:
                    import time as _t
                    now = _t.time()
                return _orig_handle(self, conn, m, now) if _orig_handle else None
            return
        if t == 'combo':
            # 连击奖励（v9.6.3）：连对 5 字【不再】多投一次骰子，
            # 只保留「按概率随机击落一架敌机」（v9.6.4 起概率与开关由 combo.txt 控制）。
            # 这样连击不会让进度跑太快，学生仍然要靠正常打字推进，
            # 连击只是一个有画面冲击力的战术奖励。
            p = self._by_conn(conn)
            if p is not None:
                try:
                    # 回执只带 q（当前排队次数），不再有 n——n 是「额外掷骰次数」，
                    # v9.6.3 起恒为 0，干脆不发了，免得旧客户端误读。
                    self.send(conn, {'t': 'combo_ok', 'q': len(p.queue)})
                except Exception:
                    pass
                # ---- 按 combo.txt 配的几率随机击落一架敌机 ----
                hit_name = None
                enable = True
                try:
                    enable, _ch = _combo_cfg_refresh(self)
                except Exception:
                    enable = COMBO_CFG_DEFAULT_ENABLE
                try:
                    hit_name = _combo_strike(self, p)
                except Exception:
                    hit_name = None
                try:
                    if hit_name and hit_name.endswith('（护盾抵挡）'):
                        self.event('⚡ %s 连击触发精准打击，%s'
                                   % (p.name, hit_name), 'combo')
                    elif hit_name:
                        self.event('⚡ %s 连击触发精准打击，击落 %s！'
                                   % (p.name, hit_name), 'combo')
                    elif not enable:
                        # 开关关闭时别播「可惜没打中」，那会让学生以为只是运气差
                        self.event('⚡ %s 连击达成（击落机制已关闭）'
                                   % (p.name,), 'combo')
                    else:
                        self.event('⚡ %s 连击达成，可惜没打中'
                                   % (p.name,), 'combo')
                except Exception:
                    pass
            return
        # 原版签名是 handle(self, conn, msg, now)，这里必须透传 now
        if now is None:
            import time as _t
            now = _t.time()
        return _orig_handle(self, conn, m, now) if _orig_handle else None

    SC.handle = handle

    # ---------- D2b：连击精准打击（开关 + 可调几率，见 combo.txt） ----------
    def _fc_is_airborne(q):
        """这台飞机是否「已经起飞」（能参与击落/被击落）。

        v9.7 规则：
          - base  = 还在停机坪，没起飞 → 不能击落别人、也不能被别人击落
          - ready = 已起飞但还停在起点待命（刚起飞、还没进环）→ 算「已起飞」
          - ring / runway = 在环线或跑道上 → 算「已起飞」
          - done  = 已到达终点 → 不算「已起飞」以外的目标
        """
        ph = (q.plane or {}).get('ph')
        if ph not in ('ready', 'ring', 'runway'):
            return False
        if getattr(q, 'done', False):
            return False
        return True

    def _fc_ring_index(q):
        """把「本队环上偏移 pos」换算成全局环格下标（-1 表示不在环上）。

        棋盘 4 队各有一个起点，pos 是相对本队起点的偏移，
        所以判断「前后」必须换算成全局下标才有可比性。

        注意：这里的 RING_N / ring_idx 取【本模块】的（原版 common 的 globals
        通过 exec 已注入本模块），不要写成 main.RING_N —— main 是 __main__，
        即 server.py，它只 `import common as C`，身上没有 RING_N，
        取不到会抛异常被外层 except 吞掉，导致前方判定永远为假。
        """
        pos = (q.plane or {}).get('pos')
        if pos is None:
            return -1
        try:
            pos = int(pos)
        except Exception:
            return -1
        # 只有 0..RING_N-1 才是环上格子；>=RING_N 已经在跑道/中心了
        if pos < 0 or pos >= RING_N:
            return -1
        try:
            return int(ring_idx(q.team, pos))
        except Exception:
            return -1

    def _fc_is_ahead(attacker, target):
        """target 是否在 attacker 的【前方】。

        v9.7 用户要求「只能击落前方的敌机」。判定基于全局环格下标：
        从攻击者所在格开始，沿环线前进方向（下标递增）走半圈以内能撞上，
        就算「前方」。也就是看两者的顺时针距离 d：
            d = (idx_t - idx_a) % RING_N
            d == 0      同格（并排，不算前方，交给撞机规则处理）
            0 < d <= N/2  前方  ✓
            d > N/2      后方  ✗
        这样「背后偷袭」就被禁止了，只有领先/同向在前的敌机才可能被击落。
        """
        ia = _fc_ring_index(attacker)
        it = _fc_ring_index(target)
        if ia < 0 or it < 0:
            # 攻击者在 ready（刚起飞待命）时 pos 为 None，无法判断方位。
            # 这种情况按「没有前方目标」处理：刚起飞还没定向，不该远程狙击。
            return False
        n = int(RING_N)
        d = (it - ia) % n
        if d == 0:
            return False        # 同格：那是撞机，不是击落
        return d <= n // 2      # 半圈以内算前方

    SC._fc_is_airborne = _fc_is_airborne
    SC._fc_ring_index = _fc_ring_index
    SC._fc_is_ahead = _fc_is_ahead

    def _combo_strike(self, p, now=None):
        """连击奖励判定：按【服务端可配】的概率随机击落一架【前方】的敌机。

        返回被击落者名字（未触发/无目标时返回 None）。

        v9.7 规则升级（用户 2026-11-24 明确）：
          1) 只能击落【前方】的敌机（不能从背后偷袭）——见 _fc_is_ahead
          2) 只有【已起飞】的人才能击落别人（停机坪上的不能狙击全场）
          3) 被击落的飞机要记录「被谁击落」，并播报出来

        v9.6.4：概率与开关由 combo.txt 控制；关掉时连随机数都不掷。
        """
        import random as _r
        # 每次击落判定前刷新一次配置（文件没改就只用 stat，不读盘）
        try:
            enable, chance = _combo_cfg_refresh(self)
        except Exception:
            enable, chance = COMBO_CFG_DEFAULT_ENABLE, COMBO_CFG_DEFAULT_CHANCE
        if not enable:
            return None
        chance = max(COMBO_CHANCE_MIN, min(COMBO_CHANCE_MAX, float(chance)))
        if chance <= 0.0:
            return None
        if _r.random() >= chance:
            return None
        # 只在 play 阶段生效
        if getattr(self, 'phase', '') != 'play':
            return None
        # ★ 规则 2：攻击者自己必须已经起飞，停机坪上的不能狙击全场
        if not _fc_is_airborne(p):
            return None
        cands = []
        for q in self.players.values():
            if q.pid == p.pid or q.team == p.team:
                continue
            # ★ 规则 2：目标也必须已起飞
            if not _fc_is_airborne(q):
                continue
            # ★ 规则 1：只能打前方的（背后偷袭一律不允许）
            if not _fc_is_ahead(p, q):
                continue
            if getattr(q, 'done', False):
                continue
            cands.append(q)
        if not cands:
            return None
        q = _r.choice(cands)
        impact, flight = _strike_fx(self, p, q)
        qi = _items(self, q)
        if qi.get('shield', 0) > 0:
            qi['shield'] -= 1
            if qi['shield'] <= 0:
                qi.pop('shield', None)
            _set_fx(self, q, 'shield', FX_DUR['shield'] + flight, at=impact,
                    meta={'delay': flight} if flight else None)
            return '%s（护盾抵挡）' % q.name
        # 真的打回起点（复用原版撞机的同一套流程，确保状态机一致）
        # ★ 规则 3：记下「谁击落了它」，客户端据此显示凶手名字。
        # 窗口取「坠落特效的时长」，保证特效还在播的时候名字一直在。
        try:
            self._fc_kill_by[q.pid] = p.pid
            self._fc_kill_until[q.pid] = FX_DUR['down'] + flight
        except Exception:
            pass
        bx, by = BASE_SLOT_POS[q.team][q.slot]
        q.act = None
        q.plane['ph'] = 'base'
        q.plane['pos'] = None
        q.act = {'v': 0, 'stage': 'move',
                 'segs': [main._seg('home', None, None,
                                    q.plane['x'], q.plane['y'],
                                    bx, by, 400)],
                 'i': 0, 'prog': 0.0}
        # 【被击落特效】钉住命中点，并在弹道飞抵后开始坠落动画
        _set_fx(self, q, 'down', FX_DUR.get('down', 1.5) + flight,
                at=impact, meta={'delay': flight} if flight else None)
        _set_coin(self, p, _coin(self, p) + COIN_PER_KILL)
        # ★ 天梯榜：击落 +1
        try:
            _fc_kill_credit(self, p)
        except Exception:
            pass
        # 拿到代币顺手自动兑换；即便 event/bcast 异常也不影响击落本身
        try:
            _try_auto_shop(self, p)
        except Exception:
            pass
        return q.name

    SC._combo_strike = _combo_strike

    # ---------- 把 coin/items/fx 带进 state ----------
    _orig_state = getattr(SC, 'build_state', None)

    def build_state(self, now):
        st = _orig_state(self, now) if _orig_state else {}
        try:
            _init_store(self)
            ex = {}
            for p in self.players.values():
                fx = self._fc_fx.get(p.pid)
                item = _fx_wire(self, p.pid, fx)
                item.update(c=_coin(self, p), it=dict(_items(self, p)))
                # v9.7：被击落时下发「凶手名」，客户端据此在特效上写「被 XX 击落」
                killer = -1
                try:
                    if isinstance(getattr(self, '_fc_kill_by', None), dict):
                        killer = self._fc_kill_by.get(p.pid, -1)
                    # 再加一道保险：凶手名只在显示窗口内下发，
                    # 免得 tick 的倒计时被一帧跳过时客户端收到过期数据。
                    ku = getattr(self, '_fc_kill_until', None)
                    if isinstance(ku, dict) and float(ku.get(p.pid, 0) or 0) <= 0:
                        killer = -1
                    if killer is not None and killer >= 0:
                        kq = self.players.get(killer)
                        if kq is not None:
                            item['kb'] = kq.name
                            item['kbi'] = int(killer)
                except Exception:
                    pass
                ex[str(p.pid)] = item
            st['ex'] = ex
            # v9.7 击落天梯榜：两端侧栏据此画榜（空列表 = 还没人击落）
            try:
                st['lad'] = _fc_kill_ladder(self)
            except Exception:
                st['lad'] = []
            # 连击击落的开关/几率一并下发：学生端面板据此决定显示什么文案
            # （关掉时不该出现「30% 几率击落敌机」这种误导提示）
            enable, chance = _combo_cfg_refresh(self)
            st['ck'] = 1 if enable else 0
            st['cp'] = int(round(max(0.0, min(1.0, chance)) * 100))
            # 守护状态发给客户端；正确答案 a 只在服务端保存，绝不下发。
            gd = {}
            for gp in self.players.values():
                gs = getattr(self, '_fc_gd', {}).get(gp.pid, {})
                if not isinstance(gs, dict):
                    continue
                item_g = {'st': gs.get('st', 'idle')}
                # v9.8：到达后的守护进度下发给学生端（再打几字换一次问答猜拳机会）
                if getattr(gp, 'done', False) and gp.plane.get('ph') == 'done':
                    item_g['gc'] = int(self._fc_gd_chars.get(gp.pid, 0) or 0)
                    item_g['gq'] = int(gs.get('queued', 0) or 0)
                if gs.get('st') == 'question':
                    item_g.update({'id': gs.get('id'), 'q': gs.get('q', ''),
                                   'left': max(0, int(float(gs.get('deadline', now)) - now)),
                                   'src': gs.get('src', 'fallback')})
                elif gs.get('st') == 'duel':
                    # v9.12：抢答对局 —— 下发对手、题目、剩余秒数。
                    # 正确答案只留在服务端，绝不下发。
                    duel = getattr(self, '_fc_duels', {}).get(gs.get('duel'))
                    if isinstance(duel, dict):
                        other = duel['b'] if duel['a'] == gp.pid else duel['a']
                        op = self.players.get(other)
                        item_g.update({
                            'id': duel.get('id'), 'q': duel.get('q', ''),
                            'duel': duel.get('id'),
                            'left': max(0, int(float(duel.get('deadline', now)) - now)),
                            'src': duel.get('src', 'fallback'),
                            'out': duel.get('out'),
                            'opponent': ({'i': op.pid, 'n': op.name, 't': op.team}
                                         if op is not None else None),
                        })
                elif gs.get('st') == 'rps':
                    tar = self.players.get(gs.get('target'))
                    item_g.update({'id': gs.get('id'),
                                   'left': max(0, int(float(gs.get('deadline', now)) - now)),
                                   'target': ({'i': tar.pid, 'n': tar.name, 't': tar.team}
                                              if tar else None),
                                   'choices': list(GD_PICK_NAME)})
                gd[str(gp.pid)] = item_g
            st['gd'] = gd
            # v9.10：每队的获胜门槛下发。客户端显示「到 x/y」用这个值，
            # 避免客户端自己算（配置只在服务端有，客户端读不到 win.txt）。
            try:
                mode, value = _win_cfg_refresh(self)
                need_map = {}
                for team in _TEAMS:
                    members = [q for q in self.players.values() if q.team == team]
                    need_map[team] = win_need_for(len(members), mode, value)
                st['need'] = need_map
                st['wm'] = 'fixed' if mode == 'fixed' else 'ratio'
                st['wv'] = int(value) if mode == 'fixed' else int(round(value * 100))
            except Exception:
                pass
        except Exception:
            pass
        return st

    SC.build_state = build_state

    _orig_roster = getattr(SC, 'build_roster', None)

    def build_roster(self):
        r = _orig_roster(self) if _orig_roster else {'t': 'roster', 'ps': []}
        try:
            _init_store(self)
            for item in (r.get('ps') or []):
                pid = item.get('i')
                for p in self.players.values():
                    if p.pid == pid:
                        item['c2'] = _coin(self, p)
                        item['it'] = dict(_items(self, p))
                        break
        except Exception:
            pass
        return r

    SC.build_roster = build_roster

    # ---------- D1 胜负判定：某队「一半人」到终点即胜 ----------
    # 原版 _check_win 用固定门槛 C.WIN_PLANES(=4)，队伍人数少时永远达不到；
    # 且 done_ps[None[:4]] 是对 None 切片（等价于整个列表），成员名单也不准。
    # 改为：该队已到达人数 >= max(1, ceil(该队总人数 / 2))。
    # 原版方法可能不存在（测试桩 / 精简 ServerCore），不能直接取属性抛 AttributeError
    _orig_check_win = getattr(SC, '_check_win', None)
    _TEAMS = list(globals().get('TEAM_ORDER') or ('red', 'blue'))
    _TEAM_CN = globals().get('TEAM_CN') or {}

    def _team_need(self, n):
        """该队需要几人到达终点。

        v9.10 起由 server/win.txt 决定（固定人数或比例），读不到就用「一半」。
        这里每次都问配置层要，因为老师可能中途改了 win.txt（热生效）。

        ★ v9.12.1 修复：必须显式带 self 参数。之前写成 _team_need(n) 却在函数体里
        引用 self —— self 是调用方 _check_win 的局部变量，对它是不可见的自由变量，
        会 NameError 被 except 吞掉 → 永远回落到「队伍一半」。
        现象就是 win.txt 写 need=3、界面显示 3，但第 2 人就判胜/或第 3 人不结算。
        """
        try:
            mode, value = _win_cfg_refresh(self)
            return win_need_for(n, mode, value)
        except Exception:
            return max(1, (int(n) + 1) // 2) if int(n) > 0 else 1

    def _check_win(self, now):
        try:
            for team in _TEAMS:
                members = [p for p in self.players.values() if p.team == team]
                n_all = len(members)
                if n_all <= 0:
                    continue
                done_ps = [p for p in members if p.done]
                need = _team_need(self, n_all)
                if len(done_ps) < need:
                    continue
                self.phase = 'over'
                names = '、'.join(p.name for p in done_ps)
                self.winner = {
                    'team': team,
                    'elapsed': self.elapsed(now),
                    'members': [p.name for p in done_ps],
                    'need': need,
                    'total': n_all,
                }
                self.event('🏆 %s 顺利安全撤离！%s获胜！（%d/%d 人到达）总用时 %s 秒'
                           % (names, _TEAM_CN.get(team, team),
                              len(done_ps), n_all, self.elapsed(now)), 'win')
                mvp = _fc_pick_mvp(self)
                if mvp:
                    self.winner['mvp'] = mvp
                    self.event('🏆 本局 MVP：%s（击落 %d 架）' % (mvp['n'], mvp['k']), 'win')
                return
        except Exception:
            # 兜底：万一结构有变，退回原版逻辑，绝不因判定崩掉对局
            if _orig_check_win is None:
                return None
            try:
                return _orig_check_win(self, now)
            except Exception:
                return None

    SC._check_win = _check_win

    # ---------- v9.10 获胜门槛配置：读 win.txt + 热重载 ----------
    # 状态挂在 ServerCore 上（_fc_win_mode / _fc_win_value / _fc_win_sig）。
    # 只有 win.txt 的 (mtime, size) 变了才重读盘，对局中每帧也不会有 IO 压力。
    def _win_cfg_refresh(self, force=False):
        """确保 self 上的门槛配置与 win.txt 一致。返回 (mode, value)。"""
        cur_sig = getattr(self, '_fc_win_sig', 'UNSET')
        if not force and cur_sig != 'UNSET':
            try:
                import os as _os
                p = getattr(self, '_fc_win_path', None)
                now_sig = None
                if p and _os.path.isfile(p):
                    st = _os.stat(p)
                    now_sig = (st.st_mtime, st.st_size)
                elif p is None:
                    p2 = _win_cfg_path()
                    if p2:
                        st = _os.stat(p2)
                        now_sig = (st.st_mtime, st.st_size)
                        p = p2
                if now_sig == cur_sig:
                    return (getattr(self, '_fc_win_mode', 'ratio'),
                            getattr(self, '_fc_win_value', WIN_CFG_DEFAULT_RATIO))
            except Exception:
                pass
        mode, value, path, sig = _read_win_cfg()
        old_mode = getattr(self, '_fc_win_mode', None)
        old_value = getattr(self, '_fc_win_value', None)
        self._fc_win_mode = mode
        self._fc_win_value = value
        self._fc_win_path = path
        self._fc_win_sig = sig if sig is not None else 'NONE'
        if old_mode is not None and (old_mode != mode or old_value != value):
            try:
                if mode == 'fixed':
                    self.event('⚙ 获胜门槛已设为 固定 %d 人到达' % int(value), 'waste')
                else:
                    self.event('⚙ 获胜门槛已设为 队伍人数的 %d%%' % int(round(value * 100)), 'waste')
            except Exception:
                pass
        return (mode, value)

    SC._win_cfg_refresh = _win_cfg_refresh

    # ---------- v9.11 起名敏感词过滤（服务端兜底） ----------
    # 客户端已经在本地拦了一道，但客户端代码可改，服务端必须再拦一次。
    _orig_join = getattr(SC, 'join', None)
    if callable(_orig_join):

        def join(self, conn, name, now):
            nm = (name or '').strip()
            if _name_is_blocked(nm):
                try:
                    self.send(conn, {'t': 'welcome', 'ok': False,
                                     'err': _name_block_reason(nm)})
                except Exception:
                    pass
                try:
                    self.event('🚫 有同学用了不合适的名字，已请其更换', 'info')
                except Exception:
                    pass
                return None
            return _orig_join(self, conn, name, now)

        SC.join = join

    # ---------- D2 「还剩 N 个位置」播报改按真实门槛 ----------
    # 原版 _apply_seg_end 里写 left = max(0, C.WIN_PLANES - team_n)，
    # WIN_PLANES 恒为 4。按「一半人」的新规则这条播报基本是死代码：
    #   4 人队：第 2 个到达就已获胜，永远播不到「还剩 2」，只有
    #           「还剩 1（第3个）」这种根本走不到的分支在源码里存在。
    #   6 人队：要 3 人到达才赢，team_n 到 3 就结束，left 永远等于 1 之后
    #           不会再变，等于不播。
    # 改成按 need - 已到达数 播报，语义才站得住：「再撤几个人就赢」。
    # 同上：原版方法可能不存在（精简 ServerCore / 测试桩），不能直接取属性
    _orig_apply_seg_end = getattr(SC, '_apply_seg_end', None)

    def _apply_seg_end(self, p, seg, now):
        # 到达终点那条分支原版会自己播一条「还剩 N 个位置」，
        # 而那句按 WIN_PLANES=4 算，跟真实门槛对不上。这里不想让它刷两条，
        # 所以在调用原版期间临时把 self.event 换成一个过滤器：
        #   - 命中「还剩 N 个位置」的那条 -> 吞掉，由下面按 need 补一条准确的
        #   - 其他事件（起飞/道具等）-> 原样透传
        # ServerCore 没有 __slots__，实例属性可以覆盖类方法；用完 in finally
        # 删掉实例属性，避免长期留着这个闭包。
        try:
            was_done = getattr(p, 'done', False)
        except Exception:
            was_done = False

        _orig_event = self.event

        def _filtered_event(txt, k='info'):
            try:
                if '还剩' in txt and '个位置' in txt:
                    return {'t': 'evt', 'k': k, 'txt': txt}   # 吞掉，不广播
            except Exception:
                pass
            return _orig_event(txt, k)

        try:
            self.event = _filtered_event
        except Exception:
            self.event = None
        try:
            r = _orig_apply_seg_end(self, p, seg, now) if _orig_apply_seg_end else None
        finally:
            try:
                del self.event           # 恢复成类方法
            except Exception:
                pass
        try:
            if not seg.get('done') or was_done:
                return r
            if getattr(self, 'phase', '') == 'over':
                return r       # 已判胜负，播报由 _check_win 负责
            if getattr(p, 'done', False) is not True:
                return r
            team = p.team
            members = [q for q in self.players.values() if q.team == team]
            n_all = len(members)
            need = _team_need(self, n_all)
            done_n = sum((1 for q in members if q.done))
            left = need - done_n
            if left > 0:
                self.event('✈ %s 安全撤离，%s再撤 %d 人即获胜（%d/%d）'
                           % (p.name, _TEAM_CN.get(team, team), left,
                              done_n, need), 'done')
            # 到达仅更新状态，不自动触发答题；机会由后续正确字数累积发放。
            _gd_state(self, p)
        except Exception:
            pass
        return r

    SC._apply_seg_end = _apply_seg_end

    # ---------- E. Combo 击落开关：读配置 + 热重载 ----------
    # 状态挂在 ServerCore 上（_fc_combo_enable / _fc_combo_chance / _fc_combo_sig）。
    # 只有 combo.txt 的 (mtime, size) 变了才重读盘，对局中每帧也不会有 IO 压力。
    def _combo_cfg_refresh(self, force=False):
        """确保 self 上的开关/几率与 combo.txt 一致。返回 (enable, chance)。"""
        cur_sig = getattr(self, '_fc_combo_sig', 'UNSET')
        if not force and cur_sig != 'UNSET':
            # 已知上次签名，先探一下文件是否变了（只 stat，不读内容）
            try:
                import os as _os
                p = getattr(self, '_fc_combo_path', None)
                now_sig = None
                if p and _os.path.isfile(p):
                    st = _os.stat(p)
                    now_sig = (st.st_mtime, st.st_size)
                elif p is None:
                    # 上次就没找到文件：再找一次，可能老师刚放进来
                    p2 = _combo_cfg_path()
                    if p2:
                        st = _os.stat(p2)
                        now_sig = (st.st_mtime, st.st_size)
                        p = p2
                if now_sig == cur_sig:
                    return (getattr(self, '_fc_combo_enable', COMBO_CFG_DEFAULT_ENABLE),
                            getattr(self, '_fc_combo_chance', COMBO_CFG_DEFAULT_CHANCE))
            except Exception:
                pass
        # 需要（重新）读取
        enable, chance, path, sig = _read_combo_cfg()
        old_enable = getattr(self, '_fc_combo_enable', None)
        old_chance = getattr(self, '_fc_combo_chance', None)
        self._fc_combo_enable = enable
        self._fc_combo_chance = chance
        self._fc_combo_path = path
        self._fc_combo_sig = sig if sig is not None else 'NONE'
        # 配置变了就播报一句（老师改完文件能立刻在战况里看到反馈）
        if old_enable is not None and (old_enable != enable or
                                       abs((old_chance or 0) - chance) > 1e-6):
            try:
                if enable:
                    self.event('⚙ 连击击落已设为 开启 · 概率 %d%%' % int(round(chance * 100)))
                else:
                    self.event('⚙ 连击击落已设为 关闭', 'waste')
            except Exception:
                pass
        return (enable, chance)

    SC._combo_cfg_refresh = _combo_cfg_refresh

    # ---------- 特效计时衰减 ----------
    _orig_tick = getattr(SC, 'tick', None)

    def tick(self, now):
        r = _orig_tick(self, now) if _orig_tick else None
        try:
            _init_store(self)
            last = self._fc_fx_last
            dt = 0.0 if last is None else max(0.0, min(0.3, now - last))
            self._fc_fx_last = now
            for pid in list(self._fc_fx.keys()):
                ent = self._fc_fx[pid]
                ent[1] -= dt
                if ent[1] <= 0:
                    self._fc_fx.pop(pid, None)
                    # 主特效播完，附带那条「同时生效」的旁注也一起撤掉，
                    # 否则客户端会一直顶着「加速符 同时生效」的小横幅。
                    ex2 = getattr(self, '_fc_fx_extra', None)
                    if isinstance(ex2, dict):
                        ex2.pop(pid, None)
            overlays = getattr(self, '_fc_fx_overlays', {})
            for key, overlay in list(overlays.items()):
                left = overlay[0] - dt
                if left <= 0:
                    overlays.pop(key, None)
                else:
                    overlays[key] = (left, overlay[1], overlay[2])
            # v9.7：「被谁击落」的凶手名显示窗口与特效同寿。
            # 这里做倒计时，到点把 _fc_kill_by / _fc_kill_until 一起清掉，
            # 否则下一局 / 下一次起飞还会顶着「被某某击落」的旧文案。
            ku = getattr(self, '_fc_kill_until', None)
            if isinstance(ku, dict) and ku:
                kb = getattr(self, '_fc_kill_by', None)
                for pid in list(ku.keys()):
                    try:
                        ku[pid] = float(ku[pid]) - dt
                    except Exception:
                        ku.pop(pid, None)
                        continue
                    if ku[pid] <= 0.0:
                        ku.pop(pid, None)
                        if isinstance(kb, dict):
                            kb.pop(pid, None)
        except Exception:
            pass
        # 守护机制：AI 结果轮询、答题/猜拳超时检查，全程非阻塞。
        try:
            _gd_tick(self, now)
        except Exception:
            pass
        # 对局中热重载 combo.txt（只 stat，文件没变就几乎零开销）
        try:
            _combo_cfg_refresh(self)
        except Exception:
            pass
        # v9.10：对局中热重载 win.txt（老师改完存盘即生效）
        try:
            _win_cfg_refresh(self)
        except Exception:
            pass
        # 教师端天梯榜：server_ui 是在 run_server 内部才 import 的，
        # common 加载时它还不存在，所以每帧查一次 sys.modules（挂上后立刻短路）
        try:
            _fc_teacher_ui_hook()
        except Exception:
            pass
        return r

    SC.tick = tick

    # ---------- v9.7：开新一局时清空击落天梯榜 ----------
    # reset_round 是「重开一局」的入口（教师端点按钮走这条，胜负结束自动
    # 也走它）。榜单必须跟着新局归零，否则上一局的击杀数会一直压在新局头上。
    _orig_reset = getattr(SC, 'reset_round', None)

    def _fc_rebalance_teams(self):
        """按上一局的击落数重新分队，让各队尽量均衡。

        均衡的两个目标（按优先级）：
          1) 人数均衡：每队人数尽量相同（这是课堂的主诉求，别让某队 8 人另��队 1 人）。
          2) 击落分散：击落多的人分散到各队，别让「击落王」带着整队战绩扎堆。

        算法：把玩家按击落数从高到低排（同分按 pid 升序，保证每次结果一致），
        依次把每个人放进「当前最空」的队 —— 空 = 人数最少，人数相同则看击落负载。
        击落多的人先分，所以会优先被放进人少的队，自然就散开了。

        注意：一个人 10 杀时，任何分法都会有一队是 10 —— 这是没法消除的，
        真正能做的是「另外三个队人数尽量多」，让他的优势不至于带崩整局。

        换队后必须重算 slot（停机坪槽位），否则两个不同队的人会占同一个格子。
        """
        try:
            players = list(self.players.values())
            if len(players) < 2:
                return False
            teams = list(_TEAMS)
            if len(teams) < 2:
                return False
            load = dict((t, 0) for t in teams)
            cnt = dict((t, 0) for t in teams)
            # 击落多的先排，再按「蛇形」发牌：A,B,C,D,A,B,C,D…
            # 这样人数必然均衡（每人依次发一张牌），
            # 而每一轮都会把强弱打散 —— 同队里第 1 名和第 5 名碰到一起，
            # 各队的击落总量自然拉平。
            order = sorted(players, key=lambda q: (-_fc_kill_count(self, q), q.pid))
            changed = False
            n_teams = len(teams)
            for i, p in enumerate(order):
                tgt = teams[i % n_teams]
                load[tgt] += _fc_kill_count(self, p)
                cnt[tgt] += 1
                if p.team != tgt:
                    p.team = tgt
                    changed = True
            # 重排 slot：同队内按 pid 升序，slot 从 0 开始，保证不重号
            for t in teams:
                mem = sorted([p for p in self.players.values() if p.team == t],
                             key=lambda q: q.pid)
                for i, p in enumerate(mem):
                    if getattr(p, 'slot', None) != i:
                        p.slot = i
                        changed = True
            # 坐标要跟着换：停在停机坪的挪到新队自己的槽位
            for p in self.players.values():
                try:
                    if (p.plane or {}).get('ph') == 'base':
                        bx, by = BASE_SLOT_POS[p.team][p.slot]
                        p.plane['x'], p.plane['y'] = bx, by
                except Exception:
                    pass
            if changed:
                try:
                    self.event('🔄 新一轮重新分队（按上一轮击落数均衡）', 'info')
                except Exception:
                    pass
            return changed
        except Exception:
            return False

    def reset_round(self):
        r = _orig_reset(self) if _orig_reset else None
        try:
            _init_store(self)
            # v9.11：重开一轮时按击落数重新分队（要在清空击杀数之前做，
            # 否则读到的都是 0，分队就没依据了）
            _fc_rebalance_teams(self)
            _fc_reset_kills(self)
            self._fc_gd_chars = {}
            self._fc_gd = {}
            self._fc_gd_pending = []
            # v9.12：抢答对局也要跟着新局清空
            self._fc_duels = {}
            # 顺手把代币/道具/特效也归位？——不。代币是学生「上局战果」，
            # 原版留着了就当攒着，这里不动，避免改变既有玩法平衡。
        except Exception:
            pass
        return r

    SC.reset_round = reset_round
    SC._fc_rebalance_teams = _fc_rebalance_teams


# ========================= C. 起飞与显示 =========================

# ---- v9.7 学生端侧栏重排版：把战况播报让一截给「击落天梯榜」----
# 原版侧栏（WINDOW_H=920, TYPEBAR_H=118）：
#   骰子区  DICE_Y=46  .. 186
#   战况    LOG_Y=194  .. 494（LOG_H=300，一次能显示 13 行）
#   队伍    TEAM_Y2=502 .. 794（队伍统计 4 行用完 ty+152）
# 实测学生一次也看不完 13 行日志，300 太高了；而天梯榜只剩 98px（3 行）。
# 把 LOG_H 300→240（日志仍能显示 10 行，够用），天梯榜就从 3 行变 7 行。
# 只改这两个模块级常量，不改任何函数体 —— client.py 里 draw_team_area
# 读的是 C.LOG_H / C.TEAM_Y2（运行时 LOAD_ATTR），改了即全局生效。
LOG_H = 240
TEAM_Y2 = LOG_Y + LOG_H + 8      # 与原版同一公式，跟着 LOG_H 一起下移

STRIKE_FLIGHT = 0.28
# v9.7 新增 'down'：被连击击落（独立于 'strike' 的「连击开火」提示，
# 因为被击落的是【受害者】，要画坠落/浓烟/凶手名，视觉完全不同）
FX_DUR = {'kill': 1.0, 'hit': 1.0, 'shield': 1.0, 'speed': 0.9,
          'magnet': 0.9, 'done': 1.2, 'land': 0.5, 'strike': 1.2,
          'down': 1.5}
FX_COLOR = {'kill': (255, 170, 20), 'hit': (240, 60, 50),
            'shield': (40, 150, 230), 'speed': (0, 170, 210),
            'magnet': (150, 70, 220), 'done': (255, 190, 40),
            'land': (255, 255, 255), 'strike': (255, 120, 30),
            'down': (255, 96, 64)}

# 文本色：棋盘是浅蓝天空，亮黄/亮青做文字看不清，改用深色 + 浅色描边
FX_TEXT = {'kill': (168, 88, 0), 'hit': (150, 20, 20),
           'shield': (10, 70, 140), 'speed': (0, 96, 130),
           'magnet': (86, 30, 140), 'done': (150, 96, 0),
           'strike': (156, 44, 0), 'down': (172, 24, 24)}

# 特效优先级：同一个人同时只能挂一条特效（_set_fx 按 pid 唯一），
# 被后到的低优先级特效不该把正在播的高优先级顶掉。
# 数值越大越「重要」：被击落 > 撤离 > 连击击落 > 护盾 > 加速 > 磁铁 > 落地。
# 加速符和磁铁同优先级（都是道具），后到的那个赢 —— 但会记进 _fc_fx_extra
# 一并下发，客户端在屏幕中央补一条「同时生效」的小横幅，学生不会以为没生效。
FX_PRIO = {'down': 90, 'done': 80, 'strike': 70, 'kill': 60, 'hit': 55,
           'shield': 40, 'speed': 30, 'magnet': 30, 'land': 10}


# ========================= F. 守护机制：AI 网络判断题 =========================
# AI 只负责「出一道题」，规则判定仍由服务端完成。网络请求放到独立 daemon
# 线程，ServerCore.tick 只做 queue.get_nowait()，因此火山方舟卡顿、超时或
# 断网都不会阻塞打字/掷骰主循环。AI 失败时回退到下面的内置题库。
GD_AI_URL_DEFAULT = 'https://ark.cn-beijing.volces.com/api/plan/v3/chat/completions'
GD_AI_MODEL_DEFAULT = 'doubao-seed-2.0-mini'
GD_AI_TIMEOUT = 6.0
GD_AI_MAX_TOKENS = 260

# 刻意不在代码里放 key：教师端和学生端是同一份补丁，写死在源码里等于把 key
# 编译进学生端 client.exe，随时可能被扒出来。改为只从 server.exe 同目录的
# guard_ai.txt 读取；读不到就只用内置题库，游戏功能完全不受影响。
GD_AI_CFG_FILE = 'guard_ai.txt'
GD_AI_KEY = ''

# 题库故意使用七年级网络基础常识，题干是陈述句，答案是服务端 bool。
# why 是答题后的简短反馈；AI 不可用时体验仍完整。
GD_FALLBACK_QUESTIONS = (
    ('同一个局域网中的设备可以通过交换机互相通信。', True, '交换机负责连接局域网内的多台设备。'),
    ('IP 地址可以用来标识网络中的设备。', True, 'IP 地址用于区分网络中的设备。'),
    ('路由器只能连接同一个局域网中的电脑。', False, '路由器可以连接不同的网络。'),
    ('域名比 IP 地址更方便人们记忆。', True, '域名是便于记忆的网络地址名称。'),
    ('WiFi 一定比网线传输速度快。', False, '速度受设备、信号和网络环境等因素影响。'),
    ('浏览器可以用来访问网页。', True, '浏览器是访问和显示网页的软件。'),
    ('带宽越大，网络在理想条件下可承载的数据量通常越大。', True, '带宽表示单位时间内可传输的数据量。'),
    ('防火墙可以帮助阻止部分未授权的网络访问。', True, '防火墙用于按规则控制网络访问。'),
    ('所有网络密码都应该设置成自己的生日。', False, '生日容易被猜到，不适合作为安全密码。'),
    ('HTTPS 通常比 HTTP 多了一层加密保护。', True, 'HTTPS 使用加密保护传输内容。'),
    ('交换机和路由器的作用完全相同。', False, '交换机主要连接局域网设备，路由器连接不同网络。'),
    ('上传是把本地设备的数据发送到网络上的过程。', True, '上传方向是从本地设备到网络或服务器。'),
    ('下载是把网络上的数据保存或接收到本地设备。', True, '下载方向是从网络到本地设备。'),
    ('只要连接了 WiFi，就一定可以访问互联网。', False, 'WiFi 可能只是连接了局域网，未必接入互联网。'),
    ('同一台电脑可以同时连接多个网络。', True, '电脑可以通过多个网卡或网络接口连接多个网络。'),
    ('二维码中可能包含网址等网络信息。', True, '二维码可以编码网址、文字等信息。'),
    ('公共 WiFi 可以随意输入身份证号和密码。', False, '公共网络存在安全风险，应谨慎输入敏感信息。'),
    ('网络协议是通信双方共同遵守的规则。', True, '协议规定了通信的格式和过程。'),
    ('服务器可以为客户端提供网页或数据等服务。', True, '服务器为其他设备提供网络服务。'),
    ('客户端和服务器只能通过无线网络通信。', False, '客户端和服务器也可以通过网线等有线网络通信。'),
    ('MAC 地址和 IP 地址是完全相同的概念。', False, 'MAC 地址是网卡标识，IP 地址是网络层地址。'),
    ('物联网设备也可能需要接入网络。', True, '许多物联网设备依靠网络传输数据和接受控制。'),
    ('网络延迟越小，交互操作通常越及时。', True, '延迟表示数据往返或传输所需的时间。'),
    ('把文件发给别人之前不需要确认收件人。', False, '确认收件人可减少信息误发和泄露。'),
    ('云存储可以让用户通过网络访问保存的文件。', True, '云存储把文件保存在远程服务器上。'),
    ('同一个 IP 地址在任何网络中都一定对应同一台设备。', False, '地址可能由网络动态分配，且不同网络可重复使用。'),
    ('网络钓鱼常通过伪造网页或消息骗取用户信息。', True, '钓鱼攻击常伪装成可信来源窃取信息。'),
    ('文件下载速度只由电脑硬盘速度决定。', False, '还会受到带宽、服务器和网络拥堵等因素影响。'),
    ('路由器可以根据地址选择数据转发的路径。', True, '路由器依据路由信息转发数据包。'),
    ('在网页地址栏输入网址后，浏览器会尝试访问对应网站。', True, '浏览器会按网址请求网站资源。'),
)

GD_AI_SYSTEM = (
    '你是初中信息科技老师，为七年级学生出一道「网络知识」判断题。'
    '只输出一个 JSON 对象，不要解释，不要 markdown 代码块。'
    '格式必须是：{"q":"题干","a":true,"why":"一句话解释"}。'
    'q 必须是一句不超过 40 字、可判断对错的陈述句；a 必须是 JSON 布尔值 true 或 false；'
    'why 不超过 30 字。范围只限 IP 地址、域名、路由器、交换机、WiFi、带宽、协议、'
    '网线、局域网、上网安全、防火墙、密码、云存储、浏览器等网络基础知识。'
    '难度适合七年级，题意直白，不要挖坑，真假随机。'
)


def _gd_fallback_question(self):
    """从内置题库取一道题；优先使用 ServerCore.rng 保证测试可复现。"""
    try:
        rng = getattr(self, 'rng', None)
        i = rng.randrange(len(GD_FALLBACK_QUESTIONS)) if rng else 0
    except Exception:
        i = 0
    q, a, why = GD_FALLBACK_QUESTIONS[i]
    return {'q': q, 'a': bool(a), 'why': why, 'src': 'fallback'}


def _gd_parse_question(raw):
    """解析 AI 返回，严格校验后才让它进入游戏状态。"""
    import json as _json
    if not isinstance(raw, str):
        raise ValueError('AI content is not text')
    text = raw.strip()
    if text.startswith('```'):
        text = text[3:]
        if text.lstrip().startswith('json'):
            text = text.lstrip()[4:]
        if '```' in text:
            text = text.split('```', 1)[0]
        text = text.strip()
    if not text.startswith('{'):
        i = text.find('{')
        if i >= 0:
            text = text[i:]
    if not text.endswith('}'):
        i = text.rfind('}')
        if i >= 0:
            text = text[:i + 1]
    obj = _json.loads(text)
    q = obj.get('q')
    a = obj.get('a')
    why = obj.get('why') or ''
    if not isinstance(q, str) or not q.strip() or len(q.strip()) > 100:
        raise ValueError('bad question')
    if not isinstance(a, bool):
        raise ValueError('answer must be bool')
    if not isinstance(why, str):
        why = str(why)
    return {'q': q.strip(), 'a': a, 'why': why.strip()[:80], 'src': 'ai'}


def _gd_ai_cfg_path():
    """guard_ai.txt 只在 server.exe 同目录查找（与 combo.txt 同一约定）。

    不查 cwd：老师可能从别处启动 exe，cwd 里若有同名文件会读到意料外内容。
    """
    import os as _os
    try:
        if getattr(sys, 'frozen', False):
            base = _os.path.dirname(sys.executable)
        else:
            base = _os.path.dirname(_os.path.abspath(sys.argv[0] or '.'))
        p = _os.path.join(base, GD_AI_CFG_FILE)
        return p if _os.path.isfile(p) else None
    except Exception:
        return None


_GD_AI_CFG_CACHE = {'sig': None, 'val': None}


def _gd_ai_cfg():
    """读取 AI 配置，带 mtime 缓存；任何异常都回落成「无 key」的安全状态。

    返回 (url, key, model)；key 为空表示不启用 AI，只用内置题库。
    支持 key / url / model 三种键，容忍中文全角冒号与行尾注释。
    """
    import os as _os
    try:
        p = _gd_ai_cfg_path()
        if not p:
            return (GD_AI_URL_DEFAULT, '', GD_AI_MODEL_DEFAULT)
        st = _os.stat(p)
        sig = (st.st_mtime, st.st_size)
        if _GD_AI_CFG_CACHE['sig'] == sig:
            return _GD_AI_CFG_CACHE['val']
        url, key, model = GD_AI_URL_DEFAULT, '', GD_AI_MODEL_DEFAULT
        with open(p, 'rb') as f:
            raw = f.read().decode('utf-8-sig', 'ignore')
        for line in raw.replace('\uff1a', '=').replace('\uff1d', '=').splitlines():
            line = line.split('#', 1)[0].strip()
            if not line or '=' not in line:
                continue
            k, v = line.split('=', 1)
            k = k.strip().lower()
            v = v.strip().strip('"').strip("'")
            if k in ('key', 'api_key', 'apikey', 'token'):
                key = v
            elif k in ('url', 'endpoint', 'api'):
                if v.startswith('http'):
                    url = v
            elif k in ('model', 'modelname', 'model_name'):
                if v:
                    model = v
        val = (url, key, model)
        _GD_AI_CFG_CACHE['sig'] = sig
        _GD_AI_CFG_CACHE['val'] = val
        return val
    except Exception:
        return (GD_AI_URL_DEFAULT, '', GD_AI_MODEL_DEFAULT)


def _gd_ai_cfg_template():
    """首次运行时写给老师的 AI 配置模板（带中文注释）。"""
    return (
        '# ===== 守护机制「AI 网络判断题」设置（教师端）=====\n'
        '# 把下面 key 的值改成你自己的火山方舟 API Key，保存即生效。\n'
        '# 不填 key 也能玩：守护答题会自动使用程序内置的 30 道网络判断题。\n'
        '# 以 # 开头的是注释；等号两边可以带空格。\n'
        '\n'
        '# key：火山方舟 API Key（必填项，留空则只用内置题库）\n'
        'key = \n'
        '\n'
        '# url：接口地址（一般不用改）\n'
        'url = https://ark.cn-beijing.volces.com/api/plan/v3/chat/completions\n'
        '\n'
        '# model：模型名称（一般不用改）\n'
        'model = doubao-seed-2.0-mini\n'
    )


def _gd_ai_diag(state, detail=''):
    """把最近一次 AI 出题尝试的结果写到 server.exe 同目录的 guard_ai.log。

    为什么需要它：AI 失败是**静默回退**到内置题库的，现场看不出区别。
    coolwulf 排查「AI 到底有没有在出题」时，有这个日志就能一眼定位——
    是 key 没配、HTTPS 加载不了，还是接口报错 / 超时。
    只记最后一次，文件固定几行，不会越积越大。
    """
    import os as _os
    import time as _time
    try:
        if getattr(sys, 'frozen', False):
            base = _os.path.dirname(sys.executable)
        else:
            base = _os.path.dirname(_os.path.abspath(sys.argv[0] or '.'))
        p = _os.path.join(base, 'guard_ai.log')
        ts = _time.strftime('%Y-%m-%d %H:%M:%S')
        with open(p, 'w', encoding='utf-8') as f:
            f.write('时间：%s\n结果：%s\n说明：%s\n' % (ts, state, detail))
    except Exception:
        pass


def _ensure_gd_ai_cfg_file():
    """没有 guard_ai.txt 就在 server.exe 同目录生成一份空模板；已存在不覆盖。"""
    import os as _os
    try:
        if getattr(sys, 'frozen', False):
            base = _os.path.dirname(sys.executable)
        else:
            base = _os.path.dirname(_os.path.abspath(sys.argv[0] or '.'))
        p = _os.path.join(base, GD_AI_CFG_FILE)
        if _os.path.isfile(p):
            return p
        with open(p, 'w', encoding='utf-8') as f:
            f.write(_gd_ai_cfg_template())
        return p
    except Exception:
        return None


def _gd_ai_fetch():
    """在线程中执行一次 HTTPS 请求；任何异常都统一返回 None。"""
    try:
        import json as _json
        import urllib.request as _urlreq
        url, key, model = _gd_ai_cfg()
        if not key:
            _gd_ai_diag('no-key', 'guard_ai.txt 未配置 key')
            return None
        body = {'model': model,
                'messages': [{'role': 'system', 'content': GD_AI_SYSTEM},
                             {'role': 'user', 'content': '请出一道判断题。'}],
                'max_tokens': GD_AI_MAX_TOKENS,
                'temperature': 0.9}
        req = _urlreq.Request(
            url, data=_json.dumps(body).encode('utf-8'),
            headers={'Content-Type': 'application/json',
                     'Authorization': 'Bearer ' + key}, method='POST')
        with _urlreq.urlopen(req, timeout=GD_AI_TIMEOUT) as resp:
            obj = _json.loads(resp.read().decode('utf-8'))
        content = obj.get('choices', [{}])[0].get('message', {}).get('content', '')
        q = _gd_parse_question(content)
        _gd_ai_diag('ok', '模型=%s 题目=%s' % (model, q.get('q', '')[:30]))
        return q
    except Exception as e:
        _gd_ai_diag('failed', '%s: %s' % (type(e).__name__, str(e)[:120]))
        return None


def _gd_ai_init(self):
    """惰性启动一个 AI worker；无守护请求时不创建线程。"""
    if getattr(self, '_fc_gd_ai_ready', False):
        return
    import queue as _queue
    import threading as _threading
    self._fc_gd_ai_q = _queue.Queue(maxsize=1)
    self._fc_gd_ai_out = _queue.Queue()
    self._fc_gd_ai_ready = True
    self._fc_gd_ai_busy = False

    def _worker():
        while True:
            token = self._fc_gd_ai_q.get()
            if token is None:
                return
            result = _gd_ai_fetch()
            try:
                self._fc_gd_ai_out.put_nowait((token, result))
            except Exception:
                pass

    th = _threading.Thread(target=_worker, name='guard-ai', daemon=True)
    th.start()
    self._fc_gd_ai_thread = th


def _gd_ai_request(self, token):
    """提交一道题；返回 False 表示当前已有请求，避免重复消耗 API。"""
    _gd_ai_init(self)
    if getattr(self, '_fc_gd_ai_busy', False):
        return False
    try:
        self._fc_gd_ai_q.put_nowait(token)
    except Exception:
        return False
    self._fc_gd_ai_busy = True
    return True


def _gd_ai_poll(self, fallback_factory=None):
    """主线程取 worker 结果。返回 (token, question) 或 None。"""
    if not getattr(self, '_fc_gd_ai_ready', False):
        return None
    try:
        token, result = self._fc_gd_ai_out.get_nowait()
    except Exception:
        return None
    self._fc_gd_ai_busy = False
    if result is None:
        result = fallback_factory() if fallback_factory else None
    return token, result


# ========================= D. Combo 连击（连续正确，非累计） =========================
# 2026-11-24 明确：必须「连续」输对，打错一个字立刻断、归零。
# 断点取自 TypingTracker.feed(ch) 的返回值：True=这个字对，False=错（pos 不前进）。
# 连击满 COMBO_NEED 字 → 触发「精准打击」（30% 概率击落一架敌机）。
# ★ v9.6.3：不再多掷骰子——那会让整体进度跑太快，用户要求去掉。
# 与服端 CHARS_PER_ROLL 的累计计数完全解耦（combo 不再碰 queue）。
COMBO_NEED = 5          # 连对几个字触发
COMBO_MAX = 99          # 连击显示上限（防数字过长撑破布局）

# D2b（2026-11-24 新增）连击附带「精准打击」：
# 触发连击时，按概率额外随机击落一架敌机（服务端判定、服务端执行），
# 客户端只负责画爆炸动画。连击的唯一收益就是它——不掷骰，进度不被催快。
COMBO_KILL_CHANCE = 0.30     # 默认击落概率（可被 combo.txt 覆盖）
COMBO_KILL_FX_DUR = 1.2      # 击落动画时长（比普通 kill 略长，看得清）

# ========================= E. Combo 击落：服务端开关 + 可调几率 =========================
# 需求（2026-11-24 coolwulf）：「把 combo 击落机制做成服务端的开关并且可调几率」。
#
# 设计取舍（为什么用 txt 配置文件而不是加界面按钮）：
#   server_ui.py 的反编译产物本身有语法错（`COME_FROM` / `LOAD_GLOBAL` 处解析失败），
#   无法重编译进去，所以「在教师端面板上加旋钮」这条路走不通。
#   改为 combo.txt：放在 server.exe 同目录，教师用记事本就能改，
#   而且**改完立刻生效、不用重开对局**（mtime 变了就重读）。
#
# 文件格式（键=值，一行一个，# 开头为注释，大小写不敏感）：
#     enable = 1        # 1/on/true/yes 开启；0/off/false/no 关闭
#     chance = 0.30     # 击落概率 0~1（写 30 或 30% 也认，会自动换算）
#
# 缺文件 / 写坏 / 越界 → 一律回落到默认值，绝不让老师因为改配置把课上崩。
COMBO_CFG_FILE = 'combo.txt'
COMBO_CFG_DEFAULT_ENABLE = True
COMBO_CFG_DEFAULT_CHANCE = COMBO_KILL_CHANCE
COMBO_CHANCE_MIN = 0.0
COMBO_CHANCE_MAX = 1.0


def _combo_cfg_path():
    """combo.txt 的查找路径：只认 exe 同目录（不查 cwd）。

    为什么不去 cwd 找：教师端可能从别的地方启动（比如从 U 盘根目录直接拖
    exe 出来跑），cwd 里若恰有同名文件会被误读，老师会一头雾水。
    唯一权威位置就是「server.exe 旁边」，说清楚、不会错。
    """
    import os as _os
    try:
        if getattr(sys, 'frozen', False):
            base = _os.path.dirname(sys.executable)
        else:
            base = _os.path.dirname(_os.path.abspath(sys.argv[0] or '.'))
        p = _os.path.join(base, COMBO_CFG_FILE)
        if _os.path.isfile(p):
            return p
        return None
    except Exception:
        return None


def _parse_chance(raw):
    """把 '0.3' / '30' / '30%' / '0.30' 统一解析成 0~1 的浮点。失败返回 None。
    经验规则：值 > 1 就当成百分数（30 → 0.30），≤1 当小数。"""
    try:
        s = str(raw).strip()
        if not s:
            return None
        pct = s.endswith('%')
        if pct:
            s = s[:-1].strip()
        v = float(s)
        if pct or v > 1.0:
            v = v / 100.0
        if v < 0.0:
            v = 0.0
        if v > 1.0:
            v = 1.0
        return v
    except Exception:
        return None


def _parse_bool(raw):
    """把 1/0/on/off/true/false/yes/no/开/关 解析成 bool。失败返回 None。"""
    s = str(raw).strip().lower()
    if s in ('1', 'on', 'true', 'yes', 'y', 'open', '开', '启用', '开启'):
        return True
    if s in ('0', 'off', 'false', 'no', 'n', 'close', '关', '关闭', '禁用'):
        return False
    return None


def _read_combo_cfg():
    """读 combo.txt。返回 (enable, chance, path, sig)。

    sig 是 (mtime, size) 元组，用于判断文件是否被改过（热重载）。
    任何异常都不抛，一律回落默认值。
    """
    import os as _os
    p = _combo_cfg_path()
    enable = COMBO_CFG_DEFAULT_ENABLE
    chance = COMBO_CFG_DEFAULT_CHANCE
    sig = None
    if not p:
        return (enable, chance, None, sig)
    try:
        stinfo = _os.stat(p)
        sig = (stinfo.st_mtime, stinfo.st_size)
        with open(p, 'r', encoding='utf-8-sig', errors='ignore') as f:
            for line in f:
                line = line.split('#', 1)[0].strip()
                if not line or '=' not in line:
                    continue
                k, v = line.split('=', 1)
                k = k.strip().lower().replace('-', '_')
                v = v.strip()
                if k in ('enable', 'on', 'switch', 'enabled', 'kill'):
                    b = _parse_bool(v)
                    if b is not None:
                        enable = b
                elif k in ('chance', 'rate', 'prob', 'probability', 'p', '几率', '概率'):
                    c = _parse_chance(v)
                    if c is not None:
                        chance = c
    except Exception:
        return (COMBO_CFG_DEFAULT_ENABLE, COMBO_CFG_DEFAULT_CHANCE, p, sig)
    return (enable, chance, p, sig)

def _combo_cfg_template():
    """首次运行时写给老师的默认配置文件（带中文注释，照着改就行）。"""
    return (
        '# ===== Combo 连击「精准击落」设置（教师端）=====\n'
        '# 改完保存即可生效，不用重启对局，也不用重新打开程序。\n'
        '# 以 # 开头的是注释，删掉或留着都不影响。\n'
        '\n'
        '# enable：总开关。1 = 开启，0 = 关闭（关掉后连击不再击落任何敌机）\n'
        'enable = 1\n'
        '\n'
        '# chance：连击达成时击落敌机的概率。0 ~ 1 之间，也可以写百分数。\n'
        '#   0.30 或 30%  → 三成几率\n'
        '#   0.50 或 50    → 一半几率\n'
        '#   0             → 永远打不中（等同于关闭）\n'
        'chance = 0.30\n'
    )


def _ensure_combo_cfg_file():
    """没有 combo.txt 时自动生成一份默认的，方便老师直接改。已存在则不覆盖。"""
    import os as _os
    try:
        p = _combo_cfg_path()
        if p:
            return p          # 已经有了，不动它
        # 没有：往 exe 同目录（或工作目录）写一份
        if getattr(sys, 'frozen', False):
            base = _os.path.dirname(sys.executable)
        else:
            base = _os.path.dirname(_os.path.abspath(sys.argv[0] or '.'))
        p = _os.path.join(base, COMBO_CFG_FILE)
        if _os.path.isfile(p):
            return p
        with open(p, 'w', encoding='utf-8') as f:
            f.write(_combo_cfg_template())
        return p
    except Exception:
        return None


# ===================== v9.10 获胜门槛可调（win.txt） =====================
# 老师想改「几个同学到终点算赢」时，不再需要改程序 —— 改 server 目录里的
# win.txt，存盘即生效（热重载），不用重启对局，也不用重新打开程序。
#
# 两种写法：
#   need = 3      → 固定人数：任何队都要 3 人到达才赢
#   need = 50%    → 比例：队伍人数的一半（向上取整），至少 1 人
#   need = half   → 同 50%（英文写法）
# 缺文件 / 写坏 → 回落到「一半」（与旧版行为一致），绝不让课上崩。
WIN_CFG_FILE = 'win.txt'
WIN_CFG_DEFAULT_RATIO = 0.5
WIN_NEED_MIN = 1
WIN_NEED_MAX = 20


def _win_cfg_path():
    """win.txt 只认 exe 同目录（不查 cwd），理由同 combo.txt：唯一权威位置。"""
    import os as _os
    try:
        if getattr(sys, 'frozen', False):
            base = _os.path.dirname(sys.executable)
        else:
            base = _os.path.dirname(_os.path.abspath(sys.argv[0] or '.'))
        p = _os.path.join(base, WIN_CFG_FILE)
        if _os.path.isfile(p):
            return p
        return None
    except Exception:
        return None


def _parse_win_need(raw):
    """把 win.txt 里的 need 值解析成 ('ratio', 0.5) 或 ('fixed', 3)。

    '50%' / '0.5' / 'half' → 比例；'3' / '3人' → 固定人数。
    经验规则：带 % 或 0~1 之间的小数 → 比例；整数 → 固定人数。
    允许带单位（「3 人」「3人」），老师手写时最容易这么写。
    """
    try:
        s = str(raw).strip()
        if not s:
            return None
        # 去掉常见单位词，剩下的才是数字
        for unit in ('人', '名', '个', '位'):
            s = s.replace(unit, '')
        s = s.strip()
        if not s:
            return None
        if s.endswith('%'):
            try:
                v = float(s[:-1].strip()) / 100.0
            except Exception:
                return None
            if v <= 0.0:
                return None
            if v > 1.0:
                v = 1.0
            return ('ratio', v)
        low = s.lower()
        if low in ('half', '一半', '半数'):
            return ('ratio', 0.5)
        if low in ('all', '全员', '全部'):
            return ('ratio', 1.0)
        v = float(s)
        if v <= 0.0:
            return None
        if v < 1.0:                 # 0.5 这类小数按比例理解
            return ('ratio', v)
        n = int(round(v))
        if n < WIN_NEED_MIN:
            return None
        if n > WIN_NEED_MAX:
            n = WIN_NEED_MAX
        return ('fixed', n)
    except Exception:
        return None


def _read_win_cfg():
    """读 win.txt。返回 (mode, value, path, sig)。

    mode: 'ratio' | 'fixed'；value: 比例(0~1) 或 固定人数。
    sig 是 (mtime, size)，用于热重载判断。任何异常都不抛。
    """
    import os as _os
    p = _win_cfg_path()
    mode, value, sig = 'ratio', WIN_CFG_DEFAULT_RATIO, None
    if not p:
        return (mode, value, None, sig)
    try:
        st = _os.stat(p)
        sig = (st.st_mtime, st.st_size)
        with open(p, 'r', encoding='utf-8-sig', errors='ignore') as f:
            for line in f:
                line = line.split('#', 1)[0].split(';', 1)[0].strip()
                if not line or '=' not in line:
                    continue
                k, v = line.split('=', 1)
                k = k.strip().lower().replace('-', '_')
                if k in ('need', 'n', 'count', 'win', '人数', '门槛', '获胜人数'):
                    r = _parse_win_need(v)
                    if r is not None:
                        mode, value = r
    except Exception:
        return ('ratio', WIN_CFG_DEFAULT_RATIO, p, sig)
    return (mode, value, p, sig)


def _win_cfg_template():
    """首次运行时写给老师的默认配置文件。"""
    return (
        '# ===== 获胜门槛设置（教师端）=====\n'
        '# 改完保存即可生效，不用重启对局，也不用重新打开程序。\n'
        '# 以 # 开头的是注释。\n'
        '\n'
        '# need：几个同学到终点算这一队赢。两种写法：\n'
        '#   3      → 固定 3 人（不管这队一共几个人）\n'
        '#   50%    → 队伍人数的一半（向上取整，最少 1 人）\n'
        '#   half   → 同 50%\n'
        '#   all    → 全员到达才算赢\n'
        '# 例：班上有 12 人，4 队各 3 人，写 2 就是「每队 2 人到达即获胜」。\n'
        'need = 50%\n'
    )


def _ensure_win_cfg_file():
    """没有 win.txt 时自动生成默认的。已存在则不覆盖（不冲掉老师改过的值）。"""
    import os as _os
    try:
        if _win_cfg_path():
            return _win_cfg_path()
        if getattr(sys, 'frozen', False):
            base = _os.path.dirname(sys.executable)
        else:
            base = _os.path.dirname(_os.path.abspath(sys.argv[0] or '.'))
        p = _os.path.join(base, WIN_CFG_FILE)
        if _os.path.isfile(p):
            return p
        with open(p, 'w', encoding='utf-8') as f:
            f.write(_win_cfg_template())
        return p
    except Exception:
        return None


def win_need_for(n_all, mode=None, value=None):
    """按门槛配置算出该队需要几人到达终点。

    mode/value 为 None 时用「一半」（旧版默认），保证双端在没读到配置时口径一致。
    n_all<=0 时返回 1（空队也要有个数，但显示时另行处理成 0）。
    """
    try:
        n_all = int(n_all)
    except Exception:
        n_all = 0
    if mode is None or value is None:
        mode, value = 'ratio', WIN_CFG_DEFAULT_RATIO
    if n_all <= 0:
        return 1
    if mode == 'fixed':
        try:
            n = int(value)
        except Exception:
            n = 1
        if n < WIN_NEED_MIN:
            n = WIN_NEED_MIN
        if n > n_all:          # 门槛比全队还大 → 全员到达才行
            n = n_all
        return n
    try:
        ratio = float(value)
    except Exception:
        ratio = WIN_CFG_DEFAULT_RATIO
    if ratio <= 0.0:
        ratio = WIN_CFG_DEFAULT_RATIO
    if ratio > 1.0:
        ratio = 1.0
    return max(WIN_NEED_MIN, int((n_all * ratio + 0.999999) // 1))


# ===================== v9.11 起名敏感词过滤 =====================
# 学生端输入名字时先在本地拦一道（不把名字发出去），服务端再拦一道兜底。
# 两端用同一张表、同一条规则，所以「本地没拦、服务端拦了」的情况不会出现。
#
# 过滤方式：包含即拒。表里放的是词根（含常见变体），不做同音字/拼音识别 ——
# 课堂场景下够用，而且不会误伤太多正常名字。
BLOCK_WORDS = (
    # 脏话与侮辱性词
    '傻', 'sb', '傻逼', '傻比', '沙比', '煞笔', '弱智', '智障', '白痴', '白痴',
    '蠢', '笨蛋', '蠢货', '废物', '垃圾', '脑残', '脑瘫', '智障', '低能',
    '去死', '死吧', '滚蛋', '滚开', '滚', '妈的', '他妈', '你妈', '我操',
    '草泥马', '卧槽', '尼玛', '狗屎', '王八', '龟儿子', '杂种', '婊子', '贱人',
    '婊', '贱', '逼', '屌', '鸡巴', 'jb', 'cnm', 'nmsl', 'wc', 'tmd', 'dck',
    # 涉政 / 涉黄 / 涉毒等课堂绝不能出现的内容
    'fuck', 'shit', 'bitch', 'asshole', 'bastard', 'dick', 'porn',
    '习近平', '共产党', '天安门', '台湾独立', '法轮', '六四', '文化大革命',
    '法轮功', '习近平万岁', '毛泽东', '中共',
    '色情', '裸照', '约炮', '做爱', '性交', '阴道', '阴茎', '乳头', '情色',
    '毒品', '冰毒', '海洛因', '摇头丸', '大麻', '麻古', '吸毒',
    '赌博', '博彩', ' casino',
    # 明显的作弊/辱骂课堂用语
    '作弊', '外挂', '破解', 'fuckyou',
)
# 过滤时先把这些字符去掉再比对，免得「你妈」「你 妈」这类绕写法漏掉
_BLOCK_STRIP = (' ', '　', '_', '-', '.', '·', '*', '~', '!', '！', '@', '#', '$', '%', '^', '&')


def _name_is_blocked(name):
    """名字含敏感词则返回 True。"""
    try:
        s = str(name or '')
    except Exception:
        return False
    if not s:
        return False
    low = s.lower()
    for ch in _BLOCK_STRIP:
        low = low.replace(ch, '')
    if not low:
        return False
    for w in BLOCK_WORDS:
        wl = w.lower()
        if wl in low:
            return True
    return False


def _name_block_reason(name):
    """给学生的提示文案（不点名具体是哪个词）。"""
    return '这个名字不合适，换一个吧'


COMBO_COLORS = [
    (255, 196, 60),     # 5-9   金
    (255, 130, 60),     # 10-19 橙
    (240, 70, 90),      # 20-29 红
    (200, 70, 220),     # 30-39 紫
    (60, 190, 255),     # 40+   青
]


def _combo_color(n):
    """连击数 → 主色。越高越炫。"""
    if n < 10:
        return COMBO_COLORS[0]
    if n < 20:
        return COMBO_COLORS[1]
    if n < 30:
        return COMBO_COLORS[2]
    if n < 40:
        return COMBO_COLORS[3]
    return COMBO_COLORS[4]


def _draw_combo(screen, fonts, app, now):
    """酷炫连击画面：深色霓虹面板 + 巨字 + 冲击环 + 星屑 + 进度条。

    设计要点（关键：棋盘上方是浅蓝天空，浅底上任何光效都会"糊"掉，
    所以这里一律先铺一块半透明深色面板，让霓虹彩光真正亮起来）：
      - 深色圆角面板 + 彩色霓虹外发光 + 扫光 + 内衬高光
      - 巨字彩色 + 深色描边 + 金属高光
      - 5 格进度条加大加亮，点亮格带光晕与顶部高光
      - 每触发一次（_combo_pop 窗口 0.6s）放大回弹 + 冲击环 + 星屑飞散
      - 连击 >= 5 才显示，避免干扰正常打字
    """
    import pygame as _pg
    import math as _m

    n = int(getattr(app, '_combo', 0) or 0)
    if n < COMBO_NEED:
        return
    n = min(n, COMBO_MAX)
    px = getattr(app, '_combo_para', 0)    # 0~COMBO_NEED-1 本轮进度
    pop = getattr(app, '_combo_pop', -9.0)  # 上次触发时刻
    dt = now - pop
    col = _combo_color(n)

    # ---- 位置：棋盘上方（天空区，不压底部打字栏）----
    cx = VIEW_X + VIEW_W / 2.0
    cy = VIEW_Y + 100.0

    # 触发瞬间的放大回弹：1.0 → 1.34 → 1.0
    if 0.0 <= dt < 0.60:
        k = dt / 0.60
        scale = 1.0 + 0.34 * _m.sin(_m.pi * min(1.0, k * 1.3))
    else:
        scale = 1.0 + 0.03 * _m.sin(now * 3.0)

    # 轻微摇摆：连击越高幅度越大（最多 ±3px），增加"活着"的感觉
    wob = _m.sin(now * 7.5) * min(3.0, 0.8 + n / 18.0)

    txt = 'COMBO ×%d' % n
    base_sz = 34 + min(20, n // 4)
    sz = max(18, int(base_sz * scale))
    img = fonts.render(txt, sz, col, bold=True)
    w, h = img.get_size()

    # ---- 底部提示文案（v9.6.4：几率与开关跟随服务端 combo.txt）----
    # 关键：para 满 COMBO_NEED 会立刻归零，所以 left 永远不会等于 0。
    # 达成提示只能挂在「触发瞬间」的窗口里（与放大回弹同一窗口 0.6s）。
    need = COMBO_NEED
    left = max(0, need - px)
    # 达成瞬间（just_hit 窗口）进度条应该全亮：para 那一刻已被归零，
    # 直接按 px 画会全是空格子，看起来像「归零」而不是「打满触发」。
    ck_just = 0.0 <= dt < 0.60
    px_fill = need if ck_just else px
    # 开关/几率由服务端 state 里的 ck/cp 下发；没有该字段时按默认 30% 显示
    ck_on = bool(getattr(app, '_ck_enable', True))
    try:
        ck_pct = int(getattr(app, '_ck_chance', 30) or 0)
    except Exception:
        ck_pct = 30
    ck_pct = max(0, min(100, ck_pct))
    just_hit = ck_just
    if not ck_on:
        hint = '击落机制已关闭'
        hcol = (150, 158, 176)
    elif just_hit:
        hint = '连击达成！%d%% 几率击落敌机' % ck_pct
        hcol = (126, 255, 168)
    elif ck_pct <= 0:
        hint = '再连对 %d 字 （击落概率 0%%）' % (left if left > 0 else need)
        hcol = (208, 216, 232)
    else:
        hint = '再连对 %d 字 触发精准打击' % (left if left > 0 else need)
        hcol = (208, 216, 232)
    himg = fonts.render(hint, 14, hcol, bold=True)
    hw, hh = himg.get_size()

    # ---- 版面计算（面板大小随字宽自适应，提示文案也必须算进去，否则会溢出）----
    pad_x, pad_y = 26, 12
    bw, bh, gap = 26, 10, 8
    prog_w = need * bw + (need - 1) * gap
    hint_h = 20
    inner_w = max(w, prog_w, hw)
    panel_w = inner_w + pad_x * 2
    panel_h = pad_y * 2 + h + 12 + bh + 10 + hint_h

    cxi = int(cx + wob)
    cyi = int(cy)

    # ---- 霓虹外发光：多层扩张的彩色圆角矩形 ----
    # 注意：pygame 的 draw.rect 在 SRCALPHA 表面上直接【替换】像素、不做混合，
    # 所以每层必须先画到临时 surface，再 blit 上去，才叠得出渐变光晕。
    pad_o = 44
    gw, gh = panel_w + pad_o * 2, panel_h + pad_o * 2
    glow = _pg.Surface((gw, gh), _pg.SRCALPHA)
    for i in range(8, 0, -1):
        e = i * 5
        a = int(96 * (1.0 - i / 9.0))
        lay = _pg.Surface((gw, gh), _pg.SRCALPHA)
        _pg.draw.rect(lay, (col[0], col[1], col[2], a),
                      (pad_o - e, pad_o - e, panel_w + e * 2, panel_h + e * 2),
                      0, border_radius=18 + e)
        glow.blit(lay, (0, 0))
    screen.blit(glow, (cxi - panel_w // 2 - pad_o, cyi - panel_h // 2 - pad_o))

    # ---- 深色底板（玻璃感：深底 + 彩衬 + 霓虹边框）----
    panel = _pg.Surface((panel_w, panel_h), _pg.SRCALPHA)
    panel.fill((8, 10, 22, 236))
    # 内衬彩光：单独一层 blit（混合），不能用 draw.rect 直接填（会替换掉深底）
    inner = _pg.Surface((panel_w, panel_h), _pg.SRCALPHA)
    _pg.draw.rect(inner, (col[0], col[1], col[2], 34),
                  inner.get_rect().inflate(-6, -6), 0, border_radius=15)
    panel.blit(inner, (0, 0))
    # 顶部渐亮（玻璃反光）：逐行 alpha 递减，blit 时混合
    top = _pg.Surface((panel_w - 6, max(8, panel_h // 2)), _pg.SRCALPHA)
    for yy in range(top.get_height()):
        aa = int(50 * (1.0 - yy / float(max(1, top.get_height() - 1))))
        _pg.draw.line(top, (255, 255, 255, aa), (0, yy), (top.get_width(), yy))
    panel.blit(top, (3, 3))
    # 霓虹边框 + 内侧白线
    _pg.draw.rect(panel, (col[0], col[1], col[2], 240), panel.get_rect(), 2,
                  border_radius=18)
    _pg.draw.rect(panel, (255, 255, 255, 80),
                  panel.get_rect().inflate(-6, -6), 1, border_radius=15)
    panel_r = panel.get_rect(center=(cxi, cyi))
    screen.blit(panel, panel_r)

    # ---- 斜向扫光：一条半透明白带循环扫过面板 ----
    sweep = (now * 0.72) % 1.8
    if sweep < 1.0:
        k = sweep / 1.0
        sw_w = max(24, int(panel_w * 0.30))
        bar = _pg.Surface((sw_w, panel_h - 10), _pg.SRCALPHA)
        # 横向高斯式渐变（中间亮、两侧淡），做出"扫"的感觉
        for xx in range(sw_w):
            t = xx / float(max(1, sw_w - 1))
            aa = int(64 * (1.0 - abs(t - 0.5) * 2.0))
            _pg.draw.line(bar, (255, 255, 255, aa), (xx, 0),
                          (xx, bar.get_height()))
        bx = panel_r.x - sw_w + int((panel_w + sw_w) * k)
        # 裁剪到面板内，避免扫光溢出面板外
        screen.set_clip(panel_r.inflate(-4, -4))
        screen.blit(bar, (bx, panel_r.y + 5))
        screen.set_clip(None)

    # ---- 冲击环（只在触发瞬间）----
    if 0.0 <= dt < 0.60:
        k = dt / 0.60
        rr = int(panel_w * 0.34 + 150 * k)
        lw = max(1, int(7 * (1.0 - k)))
        ring = _pg.Surface((rr * 2 + 16, rr * 2 + 16), _pg.SRCALPHA)
        _pg.draw.circle(ring, (col[0], col[1], col[2], int(200 * (1 - k))),
                        (rr + 8, rr + 8), rr, lw)
        screen.blit(ring, (int(cxi - rr - 8), int(cyi - rr - 8)))

    # ---- 星屑：触发瞬间沿圆周飞散 ----
    if 0.0 <= dt < 0.60:
        k = dt / 0.60
        for i in range(14):
            a = i * 6.2832 / 14 + 0.4
            rr = panel_w * 0.42 + 96 * k
            sx = cxi + _m.cos(a) * rr
            sy = cyi + _m.sin(a) * rr * 0.62
            s = max(1, int(6 * (1.0 - k) + 1))
            star = _pg.Surface((s * 2 + 2, s * 2 + 2), _pg.SRCALPHA)
            _pg.draw.circle(star, (col[0], col[1], col[2], int(240 * (1 - k))),
                            (s + 1, s + 1), s)
            screen.blit(star, (int(sx - s - 1), int(sy - s - 1)))

    # ---- 巨字：深描边（7×7 菱形）+ 彩色主体 + 金属高光 ----
    tx = panel_r.centerx - w // 2
    ty = panel_r.y + pad_y
    edge = (18, 10, 3)
    edge_img = fonts.render(txt, sz, edge, bold=True)
    for dx in (-3, -2, -1, 0, 1, 2, 3):
        for dy in (-3, -2, -1, 0, 1, 2, 3):
            if dx == 0 and dy == 0:
                continue
            if abs(dx) + abs(dy) > 4:
                continue
            screen.blit(edge_img, (tx + dx, ty + dy))
    screen.blit(img, (tx, ty))
    # 金属高光：字上部 1/3 压白
    hi = _pg.Surface((w, max(2, h // 3)), _pg.SRCALPHA)
    hi.fill((255, 255, 255, 58))
    screen.blit(hi, (tx, ty + 2))

    # ---- 进度条：5 格，点亮已连对的字（带光晕 + 顶部高光）----
    bx0 = panel_r.centerx - prog_w // 2
    by0 = ty + h + 12
    for i in range(need):
        rx = bx0 + i * (bw + gap)
        cell = (rx, by0, bw, bh)
        if i < px_fill:
            # 点亮格：光晕强度随时间脉动，显得"活"
            pulse = 0.72 + 0.28 * _m.sin(now * 4.2 + i * 0.9)
            gl2 = _pg.Surface((bw + 18, bh + 14), _pg.SRCALPHA)
            _pg.draw.rect(gl2, (col[0], col[1], col[2], int(150 * pulse)),
                          gl2.get_rect(), 0, border_radius=8)
            screen.blit(gl2, (rx - 9, by0 - 7))
            _pg.draw.rect(screen, col, cell, 0, border_radius=4)
            _pg.draw.rect(screen, (255, 255, 255),
                          (rx + 3, by0 + 2, bw - 6, 3), 0, border_radius=2)
        else:
            _pg.draw.rect(screen, (46, 52, 74), cell, 0, border_radius=4)
            _pg.draw.rect(screen, (108, 120, 148), cell, 1, border_radius=4)

    # ---- 底部提示（复用上面算好的 hint/himg，别再重算一遍）----
    screen.blit(himg, (panel_r.centerx - hw // 2, by0 + bh + 8))



def _fx_label(screen, fonts, txt, size, key, cx, cy, bold=False):
    """在浅色棋盘上能看清的特效文字：深色底条 + 描边字。"""
    import pygame as _pg
    col = FX_TEXT.get(key, (30, 30, 30))
    img = fonts.render(txt, size, col, bold=bold)
    w, h = img.get_size()
    pad = 4
    bg = _pg.Surface((w + pad * 2, h + pad), _pg.SRCALPHA)
    bg.fill((255, 255, 255, 205))
    r = bg.get_rect(center=(int(cx), int(cy)))
    screen.blit(bg, r)
    screen.blit(img, (r.x + pad, r.y + pad // 2))


def _fx_label_dark(screen, fonts, txt, size, col, cx, cy, bold=True):
    """深底白字标签（用于「被 XXX 击落」这类需要强调的红底提示）。"""
    import pygame as _pg
    img = fonts.render(txt, size, (255, 250, 246), bold=bold)
    w, h = img.get_size()
    pad = 5
    bg = _pg.Surface((w + pad * 2, h + pad * 2), _pg.SRCALPHA)
    import pygame as _pg2
    _pg2.draw.rect(bg, (col[0], col[1], col[2], 226),
                   bg.get_rect(), 0, border_radius=6)
    _pg2.draw.rect(bg, (255, 235, 220), bg.get_rect(), 1, border_radius=6)
    r = bg.get_rect(center=(int(cx), int(cy)))
    screen.blit(bg, r)
    screen.blit(img, (r.x + pad, r.y + pad))


def _draw_down_fx(screen, fonts, x, y, k, el, killer_name):
    """【被击落】特效（v9.7 新增，独立于 strike 的「开火」提示）。

    视觉语言刻意和 strike 区分开：
      strike = 橙黄色、向外扩张的「瞄准/开火」——攻击者视角
      down   = 暗红+浓烟、向下坠落的「被打下来」——受害者视角
    并附一条「被 XX 击落」的红底标签，回答「谁干的」。
    """
    import pygame as _pg
    import math as _m
    # 1) 暗红冲击环：快速外扩、快速淡出（0→0.55 段）
    kk = min(1.0, k / 0.55) if k < 0.55 else 1.0
    if k < 0.55:
        rr = 12 + 74 * kk
        aa = int(230 * (1.0 - kk))
        if aa > 0:
            ring = _pg.Surface((int(rr * 2 + 8), int(rr * 2 + 8),), _pg.SRCALPHA)
            _pg.draw.circle(ring, (255, 70, 40, aa),
                            (int(rr + 4), int(rr + 4)), int(rr),
                            max(1, int(6 * (1.0 - kk))))
            screen.blit(ring, (int(x - rr - 4), int(y - rr - 4)))
    # 2) 机体碎片：8 块不规则小块向外飞散并下坠（受重力，越往后越往下）
    for i in range(8):
        a = i * 0.7854 + 0.35
        sp = 26 + 46 * k
        px = x + _m.cos(a) * sp
        py = y + _m.sin(a) * sp * 0.7 + 34 * (k * k)      # 重力下坠
        s = max(1, int(5 * (1.0 - k) + 1))
        frag = _pg.Surface((s * 2 + 2, s * 2 + 2), _pg.SRCALPHA)
        _pg.draw.rect(frag, (60, 40, 38, int(240 * (1.0 - k))),
                      (1, 1, s * 2, s * 2), 0, border_radius=2)
        _pg.draw.rect(frag, (255, 150, 60, int(220 * (1.0 - k))),
                      (1, 1, s * 2, max(1, s // 2)), 0, border_radius=2)
        screen.blit(frag, (int(px - s - 1), int(py - s - 1)))
    # 3) 浓烟：3 团深灰圆，向左上斜飘、边升边扩散、边淡出。
    #    参数刻意做小（半径 8→26）且偏左上方 —— 原来是半径 10→40 且基本居中，
    #    叠在一起糊成一大坨灰球，反而把坠落主体盖住，看着像"雾"不像"烟"。
    for i in range(3):
        ph = i * 0.26
        kk2 = min(1.0, k + ph)
        rr = 8 + 18 * kk2
        # 越快越淡：原 (1-kk2) 线性到 1.0 才归零，拖到最后还留一片灰
        aa = int(135 * max(0.0, 1.0 - kk2) ** 1.35)
        if aa <= 0:
            continue
        smoke = _pg.Surface((int(rr * 2 + 6), int(rr * 2 + 6)), _pg.SRCALPHA)
        _pg.draw.circle(smoke, (58, 54, 58, aa),
                        (int(rr + 3), int(rr + 3)), int(rr))
        # 向左上飘：x 往左偏、y 往上升，三团错开成一条斜烟柱。
        # x 偏移做小（14 而非 26）——偏太远会和中间的坠机虚线脱节，
        # 看起来像两个不相干的元素。
        screen.blit(smoke, (int(x - rr - 3 - 14 * kk2 - i * 4),
                            int(y - rr - 3 - 34 * kk2)))
    # 3b) 余烬火星：4 点暗红小火星，后半段（k>0.45）才出现并向上飘，
    #     免得消散期整块画面变空、失去"刚被打下来"的余温感。
    if k > 0.45:
        kk3 = (k - 0.45) / 0.55 if k < 1.0 else 1.0
        for i in range(4):
            ex = x + (i - 1.5) * 15 + 8 * kk3
            ey = y - 12 - 46 * kk3 - i * 7
            aa3 = int(230 * (1.0 - kk3) ** 0.8)
            if aa3 <= 0:
                continue
            r2 = max(1, int(3 * (1.0 - kk3) + 1))
            emb = _pg.Surface((r2 * 2 + 2, r2 * 2 + 2), _pg.SRCALPHA)
            _pg.draw.circle(emb, (255, 120, 50, aa3), (r2 + 1, r2 + 1), r2)
            screen.blit(emb, (int(ex - r2 - 1), int(ey - r2 - 1)))
    # 4) 坠机轨迹：一条从原位向下的暗红虚线
    for i in range(5):
        seg_y = y + 10 + i * 9
        aa = int(200 * (1.0 - k))
        if aa <= 0:
            break
        _pg.draw.line(screen, (190, 60, 40),
                      (int(x + i * 2), int(seg_y)),
                      (int(x + i * 2 + 2), int(seg_y + 5)), 2)
    # 5) 「被 XXX 击落」红底标签：向上飘出
    txt = ('被 %s 击落' % killer_name) if killer_name else '被击落'
    _fx_label_dark(screen, fonts, txt, 17, (156, 30, 24),
                   x, y - 54 - 26 * k, bold=True)


# 每队需要几人到达终点：一半，向上取整，至少 1 人。
# 与 _patch_server_rules 里的 _team_need 保持同一口径 —— 那边定义在闭包里
# 拿不到，所以在模块作用域再放一份，供双端绘制时换算分母。
def team_need(n):
    try:
        n = int(n)
    except Exception:
        return 1
    if n <= 0:
        return 1
    return max(1, (n + 1) // 2)


def team_need_label(n_all, done_n, need=None):
    """侧栏「到 x/y」的显示文本（双端共用）。

    y 用该队实际需要的到达人数，而不是写死的 WIN_PLANES。
    0 人的队 y 显示 0 —— 空队伍没有「需要几人到达」这回事，
    显示 0/1 会让老师以为这队还差一个人才能赢，纯属误导。

    v9.10：need 可显式传入（服务端按 win.txt 算好后随 state 下发），
    这样客户端显示的门槛与服务端判定用的门槛永远是同一个数。
    """
    try:
        n_all = int(n_all)
        done_n = int(done_n)
    except Exception:
        return '到0/0'
    if n_all <= 0:
        return '到0/0'
    if need is None:
        need = team_need(n_all)
    else:
        try:
            need = int(need)
        except Exception:
            need = team_need(n_all)
    return '到%d/%d' % (done_n, need)


def _wrap_text(fonts, txt, size, color, maxw):
    """按像素宽度折行（中文无空格，只能逐字累加）。

    返回列表，最多 2 行；第二行末尾超宽再加省略号。
    用于侧栏这种窄条里放长播报 —— 单行截断会把关键信息（队名/人名）切掉。
    """
    out, cur = [], ''
    for ch in txt:
        if fonts.render(cur + ch, size, color).get_width() > maxw:
            if out:
                # 已经有第一行，第二行也放不下 -> 截断并收工
                while cur and fonts.render(cur + '…', size, color).get_width() > maxw:
                    cur = cur[:-1]
                out.append(cur + '…')
                return out[:2]
            out.append(cur)
            cur = ch.lstrip() or ch
        else:
            cur += ch
    if cur:
        out.append(cur)
    return out[:2]


# ---------- v9.9 结算 MVP 动画（每局结束、结算名单之前全屏播，双端共用） ----------
MVP_DUR = 8.0          # 总时长（秒）
MVP_FADE = 1.0         # 末尾淡出时长（秒）：这段时间名单在底下渐显
MVP_MINE = None        # 本端学生的 pid：由学生端设置，用于显示「就是你！」


def _alpha_scale(surf, k):
    """把一张 SRCALPHA 表面的整体不透明度乘以 k（0..1），原地修改。

    注意 BLEND_RGBA_MULT 是四通道同时相乘：fill 的 alpha 给 0 会把整张图
    乘成全透明（奖杯一度因此完全看不见）。这里 RGB 与 alpha 分两步乘。
    """
    import pygame as _pg
    k = max(0.0, min(1.0, float(k)))
    if k >= 0.999:
        return surf
    v = int(255 * k)
    surf.fill((v, v, v, 255), special_flags=_pg.BLEND_RGBA_MULT)
    return surf


def _ease_out(k):
    k = max(0.0, min(1.0, k))
    return 1.0 - (1.0 - k) ** 3


def _back_out(k):
    """带回弹的缓动：用于奖杯/名字「弹出来」那一下。"""
    k = max(0.0, min(1.0, k))
    s = 1.9
    return 1.0 + (s + 1.0) * (k - 1.0) ** 3 + s * (k - 1.0) ** 2


def _mvp_confetti(i, t, w, h):
    """第 i 片彩带在 t 时刻的位置/颜色/尺寸。纯函数：同一时刻每端算出同一画面。"""
    import math
    seed = (i * 2654435761) % 100000
    x0 = ((seed * 7919) % 1000) / 1000.0 * w
    delay = ((seed * 104729) % 1000) / 1000.0 * 2.2
    speed = 170.0 + ((seed * 65537) % 1000) / 1000.0 * 210.0
    sway = 26.0 + ((seed * 4099) % 1000) / 1000.0 * 38.0
    tt = max(0.0, t - delay)
    if tt <= 0.0:
        return None
    y = -20.0 + speed * tt
    if y > h + 30.0:
        return None
    x = x0 + math.sin(tt * (2.0 + (i % 5) * 0.4) + i) * sway
    cols = ((255, 209, 102), (255, 138, 128), (128, 222, 196), (140, 190, 255), (240, 170, 255))
    c = cols[i % len(cols)]
    wob = math.sin(tt * 7.0 + i * 1.7)
    size = (10, 6) if i % 3 else (7, 7)
    return (x, y, c, size, wob)


def _draw_mvp(screen, fonts, mvp, t, box, mine_pid=None):
    """在 box=(x,y,w,h) 内绘制 MVP 动画的第 t 秒画面。

    mvp = 服务端 winner['mvp'] = {'i','n','t','k'}；t < 0 或 >= MVP_DUR 时整段不画。
    时间轴：
      0.0–1.2  暗幕压下 + 两束聚光灯从左右扫向中央
      1.0–2.0  奖杯从下方升起并回弹放大
      1.6–2.6  「本局 MVP」标题逐字亮起
      2.4–3.2  名字弹出 + 队色光环扩散
      3.0–     彩带持续飘落；数据条依次滑入
      7.0–8.0  整体淡出，露出下面的结算名单
    """
    import pygame as _pg
    import math as _m
    if not mvp or t < 0.0 or t >= MVP_DUR:
        return
    bx, by, bw, bh = box
    cx, cy = bx + bw // 2, by + bh // 2

    fade_in = _ease_out(t / 0.9)
    # 淡出按 1 - ease_in(k)：先慢后快，前半段元素基本保持可见，后半月迅速隐去
    if t < MVP_DUR - MVP_FADE:
        fade_out = 1.0
    else:
        q = (t - (MVP_DUR - MVP_FADE)) / MVP_FADE
        fade_out = 1.0 - q * q

    # ---- 1. 暗幕：接近不透明（底下是棋盘；名单此时还没画，不会有文字透出来） ----
    ov = _pg.Surface((bw, bh), _pg.SRCALPHA)
    ov.fill((6, 8, 16, int(246 * fade_in * fade_out)))
    screen.blit(ov, (bx, by))

    # ---- 2. 聚光灯：两束光柱从画面外左右上方斜射，会聚在主体上 ----
    sweep = _ease_out(t / 1.2)
    pulse = 0.82 + 0.18 * _m.sin(t * 3.0)
    light = _pg.Surface((bw, bh), _pg.SRCALPHA)
    focus_y = by + int(bh * 0.40)          # 光斑中心：奖杯与名字之间
    for side in (-1, 1):
        fx = cx + side * int(bw * 0.30 * (1.0 - sweep))     # 从会聚点向外扫开
        src_x = cx + side * int(bw * 0.62)
        pts = [(src_x - 14, by - 10), (src_x + 14, by - 10),
               (fx + int(bw * 0.15), focus_y + int(bh * 0.20)),
               (fx - int(bw * 0.15), focus_y + int(bh * 0.20))]
        _pg.draw.polygon(light, (255, 240, 190, int(40 * pulse * fade_in * fade_out)), pts)
    # 主体周围的圆形光晕
    _pg.draw.circle(light, (255, 236, 170, int(64 * pulse * fade_in * fade_out)),
                    (cx, focus_y), int(bh * 0.34 * min(1.0, 0.4 + sweep * 0.6)))
    screen.blit(light, (bx, by))

    # ---- 3. 奖杯：从下方升起 + 回弹（底座落在标题上方） ----
    cup_cy = by + int(bh * 0.19)           # 奖杯中心
    title_y = by + int(bh * 0.355)         # 标题中心
    name_y = by + int(bh * 0.52)           # 名字中心
    rows_y = by + int(bh * 0.63)           # 第一条数据条顶边
    if t > 1.0:
        up = _ease_out((t - 1.0) / 0.9)
        pop = _back_out((t - 1.6) / 0.5) if t > 1.6 else 1.0
        sc = max(0.05, up * pop)
        tw = int(bw * 0.15 * sc)
        th = int(bh * 0.19 * sc)
        cup = _pg.Surface((max(2, tw * 2), max(2, th * 2)), _pg.SRCALPHA)
        ox, oy = tw, int(th * 1.7)
        gold, dark, hi = (255, 196, 56), (176, 118, 20), (255, 240, 180)
        lw = max(1, tw // 40)
        # 杯身（梯形）+ 杯口
        body = [(ox - tw // 3, oy - th), (ox + tw // 3, oy - th),
                (ox + tw // 5, oy - th // 3), (ox - tw // 5, oy - th // 3)]
        _pg.draw.polygon(cup, gold, body)
        _pg.draw.polygon(cup, dark, body, lw)
        _pg.draw.ellipse(cup, gold, (ox - tw // 2, oy - th - th // 12, tw, th // 5))
        _pg.draw.ellipse(cup, dark, (ox - tw // 2, oy - th - th // 12, tw, th // 5), lw)
        # 高光
        _pg.draw.line(cup, hi, (ox - tw // 5, oy - th + th // 8), (ox - tw // 7, oy - th // 3),
                      max(1, tw // 22))
        # 双耳
        ear = (tw // 3, th // 3)
        _pg.draw.arc(cup, gold, (ox - tw // 2 - ear[0] // 2, oy - th + th // 10, ear[0], ear[1]),
                     1.25, 4.4, max(2, tw // 18))
        _pg.draw.arc(cup, gold, (ox + tw // 2 - ear[0] // 2, oy - th + th // 10, ear[0], ear[1]),
                     -1.9, 1.25, max(2, tw // 18))
        # 杯柄 + 底座
        _pg.draw.rect(cup, dark, (ox - tw // 12, oy - th // 3, tw // 6, th // 5))
        _pg.draw.rect(cup, gold, (ox - tw // 4, oy - th // 6, tw // 2, th // 7), border_radius=4)
        _pg.draw.rect(cup, dark, (ox - tw // 3, oy - th // 12, tw * 2 // 3, th // 8), border_radius=4)
        # 奖杯上的五角星
        if tw > 40:
            r = tw // 9
            pts = []
            for i in range(10):
                rr = r if i % 2 == 0 else r * 0.45
                a = -_m.pi / 2 + i * _m.pi / 5
                pts.append((ox + rr * _m.cos(a), oy - th * 2 // 3 + rr * _m.sin(a)))
            _pg.draw.polygon(cup, (255, 250, 220), pts)
        _alpha_scale(cup, fade_out)
        # 杯身纵向范围是 (oy-th*1.08 .. oy)，让它的中点落在 cup_cy
        screen.blit(cup, (cx - ox, cup_cy - (oy - th // 2) + int((1.0 - up) * 90)))

    # ---- 4. 标题「本局 MVP」：从下方浮起并亮起 ----
    # fonts.render 返回的是缓存里的 surface，不能原地改 alpha；文字统一画到临时层再整体缩放。
    title = '本 局 M V P'
    if t > 1.6:
        size = max(24, int(bh * 0.052))
        k = _ease_out((t - 1.6) / 0.45)
        layer = _pg.Surface((bw, size * 2), _pg.SRCALPHA)
        col = (255, int(226 + 29 * k), int(140 + 115 * k))
        fonts.draw(layer, title, size, (120, 84, 20), (cx - bx, size + (1.0 - k) * 26),
                   bold=True, center=True)
        fonts.draw(layer, title, size, col, (cx - bx, size + (1.0 - k) * 26),
                   bold=True, center=True)
        _alpha_scale(layer, fade_out)
        screen.blit(layer, (bx, title_y - size))

    # ---- 5. 名字：弹出 + 队色光环 ----
    if t > 2.4:
        team = mvp.get('t')
        tcol = TEAM_RGB.get(team, (255, 255, 255))
        k = max(0.0, min(1.0, _back_out((t - 2.4) / 0.55)))
        if k > 0.05:
            # 光环：两道队色圆环从名字向外扩散
            for ph in (0.0, 0.35):
                kk = max(0.0, min(1.0, (t - 2.4 - ph) / 1.4))
                if kk <= 0.0 or kk >= 1.0:
                    continue
                rr = int(bh * 0.12 + bh * 0.40 * _ease_out(kk))
                ring = _pg.Surface((rr * 2 + 8, rr * 2 + 8), _pg.SRCALPHA)
                _pg.draw.circle(ring, tcol + (int(200 * (1 - kk)),), (rr + 4, rr + 4), rr,
                                max(2, int(7 * (1 - kk))))
                _alpha_scale(ring, fade_out)
                screen.blit(ring, (cx - rr - 4, name_y - rr - 4))
            # 椭圆光晕
            hw, hh = int(bw * 0.30), int(bh * 0.11)
            halo = _pg.Surface((hw * 2, hh * 2), _pg.SRCALPHA)
            for j in range(8):
                f = (j + 1) / 8.0
                _pg.draw.ellipse(halo, tcol + (16,),
                                 (hw - int(hw * 0.96 * f), hh - int(hh * 0.96 * f),
                                  int(hw * 1.92 * f), int(hh * 1.92 * f)))
            _alpha_scale(halo, fade_out)
            screen.blit(halo, (cx - hw, name_y - hh))
            # 名字：深色描边 + 队色主体，弹回式放大
            name = mvp.get('n') or '?'
            nsize = int(bh * 0.088 * k)
            if nsize > 4:
                nimg = fonts.render(name, nsize, tcol, bold=True)
                edge = fonts.render(name, nsize, (14, 10, 4), bold=True)
                nw, nh = nimg.get_size()
                layer = _pg.Surface((nw + 8, nh + 8), _pg.SRCALPHA)
                for dx in (-3, 0, 3):
                    for dy in (-3, 0, 3):
                        if dx or dy:
                            layer.blit(edge, (4 + dx, 4 + dy))
                layer.blit(nimg, (4, 4))
                _alpha_scale(layer, fade_out)
                screen.blit(layer, layer.get_rect(center=(cx, name_y)))

    # ---- 6. 数据条：依次滑入 ----
    tcn = TEAM_CN.get(mvp.get('t'), '')
    if tcn.endswith('队'):
        tcn = tcn[:-1]
    rows = [('击落', '%d 架' % int(mvp.get('k') or 0), (255, 209, 102)),
            ('队伍', '%s队' % tcn if tcn else '—', TEAM_RGB.get(mvp.get('t'), (255, 255, 255)))]
    if mine_pid is not None and mvp.get('i') == mine_pid:
        rows.append(('身份', '就是你！', (150, 240, 170)))
    for i, (lab, val, col) in enumerate(rows):
        k = _ease_out((t - 3.0 - i * 0.35) / 0.5)
        if k <= 0.0:
            continue
        bar_w, bar_h = int(bw * 0.42), max(26, int(bh * 0.045))
        ry = rows_y + i * (bar_h + 8)
        rx = cx - bar_w // 2 + int((1.0 - k) * 120)
        pad = max(10, bar_h // 2 - 2)
        lsize = max(13, int(bar_h * 0.50))
        vsize = max(14, int(bar_h * 0.56))
        bar = _pg.Surface((bar_w, bar_h), _pg.SRCALPHA)
        _pg.draw.rect(bar, (22, 28, 46, 210), (0, 0, bar_w, bar_h), border_radius=bar_h // 3)
        _pg.draw.rect(bar, col + (190,), (0, 0, bar_w, bar_h), 2, border_radius=bar_h // 3)
        # 左侧标签、右侧数值，各留内边距
        fonts.draw(bar, lab, lsize, (170, 178, 196), (pad, bar_h // 2), anchor='midleft')
        fonts.draw(bar, val, vsize, col, (bar_w - pad, bar_h // 2), bold=True, anchor='midright')
        _alpha_scale(bar, fade_out)
        screen.blit(bar, (rx, ry))

    # ---- 7. 彩带 ----
    if t > 3.0:
        for i in range(60):
            c = _mvp_confetti(i, t - 3.0, bw, bh)
            if c is None:
                continue
            x, y, col, size, wob = c
            s = _pg.Surface((size[0] + 4, size[1] + 4), _pg.SRCALPHA)
            ww = max(2, int(size[0] * abs(wob)))
            _pg.draw.rect(s, col + (235,), (2, 2, ww, size[1]), border_radius=2)
            _alpha_scale(s, fade_out)
            screen.blit(s, (int(bx + x), int(by + y)))


def _draw_kill_ladder(screen, fonts, rows, x, y, w, h, now, me_pid=None,
                      compact=False, title='击落天梯榜'):
    """击落天梯榜（双端共用同一套画法）。

    rows  = 服务端 st['lad']：[{i,n,t,k,c}]，按击杀数降序、只含 k>0 的人
    compact=True 用于学生端侧栏的窄条（行高 20），False 用于教师端大面板。

    高度自适应：不够放满 10 行时先把行高从 30 压到 22（垫底 18），
    只有压到最扁还放不下才截断 —— 老师最需要的是「有多少人上榜」，
    而不是每行 30px 的留白。
    """
    import pygame as _pg
    _pg.draw.rect(screen, (30, 34, 48), (x, y, w, h), border_radius=10)
    _pg.draw.rect(screen, (58, 48, 44), (x, y, w, h), 1, border_radius=10)

    if not isinstance(rows, list):
        rows = []
    ts = 13 if compact else 16
    fonts.draw(screen, title, ts, (255, 190, 110), (x + 8, y + (5 if compact else 8)))
    # 右上角：总击落数（一个数字就够，别堆太多信息）
    tot = 0
    for r in rows:
        try:
            tot += int(r.get('k', 0) or 0)
        except Exception:
            pass
    tag = '共 %d 击落' % tot
    tw = fonts.render(tag, 11 if compact else 12, (170, 178, 196)).get_width()
    fonts.draw(screen, tag, 11 if compact else 12, (170, 178, 196),
               (x + w - tw - 8, y + (6 if compact else 10)))

    top = y + (20 if compact else 30)
    avail = h - (top - y) - (4 if compact else 8)
    if compact:
        lh = 20
    else:
        # 大面板：先按理想行高 30，放不下就一路压到 18
        lh = 30
        if avail // lh < len(rows):
            lh = max(18, min(30, avail // max(1, min(len(rows), 10))))
    max_rows = max(0, avail // lh)
    if not rows:
        fonts.draw(screen, '还没有人击落敌机', 11 if compact else 13,
                   (128, 134, 148), (x + 8, top))
        return
    MEDAL = {1: (255, 214, 64), 2: (198, 206, 220), 3: (206, 140, 84)}
    shown = rows[:max_rows]
    for i, r in enumerate(shown):
        ry = top + i * lh
        rank = i + 1
        rcol = MEDAL.get(rank, (128, 136, 158))
        try:
            pid = int(r.get('i'))
        except Exception:
            pid = -1
        mine = me_pid is not None and pid == me_pid
        if mine:
            _pg.draw.rect(screen, (48, 62, 40), (x + 5, ry, w - 10, lh - 2),
                          border_radius=5)
            _pg.draw.rect(screen, (140, 220, 120), (x + 5, ry, w - 10, lh - 2), 1,
                          border_radius=5)
        # 名次徽章（半径随行高收缩，免得行高压到 18 时徽章上下溢出行底）
        _pg.draw.circle(screen, rcol, (x + 16, ry + lh // 2 - 1),
                        7 if compact else max(6, min(9, lh // 2 - 1)))
        fonts.draw(screen, str(rank), 10 if compact else 12, (20, 22, 30),
                   (x + 16, ry + lh // 2 - 2), center=True, bold=True)
        # 队色小方块
        team = r.get('t')
        tcol = TEAM_RGB.get(team, (150, 156, 172))
        _pg.draw.rect(screen, tcol, (x + 27, ry + lh // 2 - 5, 4, 10),
                      border_radius=2)
        # 名字（超宽就截断加省略号）
        nm = str(r.get('n') or '?')
        # 字号跟着行高走，垂直居中 —— 否则行高被压到 18 时 14 号字会顶到下一行
        nsz = 11 if compact else max(11, min(14, lh - 5))
        ncol = (240, 244, 255) if (r.get('c') or mine) else (150, 156, 172)
        maxw = w - (46 if compact else 78)
        if fonts.render(nm, nsz, ncol).get_width() > maxw:
            acc = ''
            for ch in nm:
                if fonts.render(acc + ch + '…', nsz, ncol).get_width() > maxw:
                    break
                acc += ch
            nm = acc + '…'
        fonts.draw(screen, nm, nsz, ncol,
                   (x + 36, ry + (lh - nsz) // 2 - 1))
        # 击杀数（胶囊高度也随行高收，最矮 14）
        ktxt = '×%d' % int(r.get('k', 0) or 0)
        kh = 16 if compact else max(14, min(16, lh - 4))
        kw = fonts.render(ktxt, 11 if compact else 14, (20, 22, 30)).get_width()
        bx = x + w - kw - (12 if compact else 18)
        _pg.draw.rect(screen, (255, 150, 60),
                      (bx - 5, ry + (lh - kh) // 2, kw + 10, kh), border_radius=8)
        fonts.draw(screen, ktxt, 11 if compact else 13, (36, 20, 8),
                   (bx, ry + (lh - kh) // 2 + 2), bold=True)

    # 溢出行数提示：还有 N 人没显示（避免老师以为榜被截断是 bug）
    rest = len(rows) - len(shown)
    if rest > 0:
        tag2 = '还有 %d 人…' % rest
        tw2 = fonts.render(tag2, 11 if compact else 12, (150, 156, 172)).get_width()
        fonts.draw(screen, tag2, 11 if compact else 12, (150, 156, 172),
                   (x + w - tw2 - 8, top + len(shown) * lh + 1))


def _draw_item_banner(screen, fonts, app, now):
    """屏幕中央的「道具同时生效」横幅。

    为什么需要它：服务端一个人同时只能挂一条特效（_fc_fx 按 pid 唯一），
    一次掷骰消耗两个道具时，只播优先级最高的那条。学生看到只播了磁铁，
    会以为加速符没生效白买了。服务端把另一条塞进 state.ex[pid]['f2']
    一并下发，这里在视口顶部中央打一条小横幅说明「另一个也生效了」，
    播放 1.2 秒后淡出。
    """
    import pygame as _pg
    ex = getattr(app, 'exe', None) or {}
    me = ex.get(str(getattr(app, 'pid', ''))) or {}
    extra = me.get('f2')
    if not isinstance(extra, list) or not extra:
        return
    # 用「这次 f2 内容变了」判断是否重置计时，避免服务端每 0.1s 重发时
    # 横幅永远播不完（内容不变就继续沿用上一个起点）。
    sig = tuple(sorted(str(x) for x in extra))
    last_sig = getattr(app, '_item_banner_sig', None)
    if sig != last_sig:
        app._item_banner_sig = sig
        app._item_banner_t0 = now
    t0 = getattr(app, '_item_banner_t0', now)
    el = now - t0
    BAN_DUR = 1.2
    if el >= BAN_DUR:
        return
    k = el / BAN_DUR
    alpha = 1.0 - k * k          # 后段加速淡出
    names = []
    for key in extra:
        spec = ITEM_SHOP.get(key)
        if spec:
            names.append(spec['name'])
        else:
            names.append(str(key))
    txt = '%s 同时生效' % '、'.join(names)
    fs = 16
    tw = fonts.render(txt, fs, (255, 255, 255)).get_width()
    bw, bh = tw + 26, 28
    bx = VIEW_X + VIEW_W // 2 - bw // 2
    by = VIEW_Y + 14
    # 背景和描边都画在带 alpha 的离屏 Surface 上，这样淡出是整体的：
    # 直接 pygame.draw.rect 画到 screen 时 4 元组颜色里的 alpha 会被忽略，
    # 会出现「文字淡没了但边框还亮着」的残影。
    s = _pg.Surface((bw, bh), _pg.SRCALPHA)
    s.fill((24, 40, 64, int(210 * alpha)))
    _pg.draw.rect(s, (120, 190, 240, int(200 * alpha)),
                  (0, 0, bw, bh), 1, border_radius=6)
    screen.blit(s, (bx, by))
    col = (int(200 * alpha), int(235 * alpha), int(255 * alpha))
    # center=True 时 pos 是文字矩形的中心，必须给几何中心，给顶部会让字顶出边框
    fonts.draw(screen, txt, fs, col, (bx + bw // 2, by + bh // 2),
               center=True, bold=True)


def _fx_wire(core, pid, fx):
    item = {'f': fx[0] if fx else '', 'ft': round(fx[1], 2) if fx else 0}
    extras = [v for k, v in getattr(core, '_fc_fx_overlays', {}).items()
              if isinstance(k, tuple) and k[0] == pid]
    for name, dur, at, meta in extras:
        item.setdefault('fv', []).append(
            {'n': name, 'left': round(dur, 2), 'at': at, 'meta': meta or {}})
    if fx and len(fx) >= 4 and fx[2] is not None and fx[3] is not None:
        item.update(fx=round(fx[2], 1), fy=round(fx[3], 1))
    if fx and len(fx) >= 7:
        item['fm'] = fx[6]
    return item


def _read_fx_state(ex, now, store):
    """按服务端剩余时间还原相位，允许同一架飞机叠加道具和连击特效。"""
    for key, item in ex.items():
        try:
            pid = int(key)
            name = item.get('f')
            overlays = item.get('fv') or []
            names = {fx['n'] for fx in overlays}
            if name and name not in names:
                overlays = list(overlays) + [{'n': name, 'left': item.get('ft'),
                                               'at': (item.get('fx'), item.get('fy')),
                                               'meta': item.get('fm') or {}}]
            for fx in overlays:
                nm = fx['n']
                left = float(fx['left'] or 0)
                if left <= 0:
                    continue
                meta = fx.get('meta') or {}
                dur = FX_DUR.get(nm, 0.6) + float(meta.get('delay', 0))
                x, y = fx.get('at') or (None, None)
                entry = [nm, dur, now - max(0.0, dur - left), x, y, item.get('kb') or '']
                if meta:
                    entry.append(meta)
                store[pid if nm == name else (pid, nm)] = entry
            # 主特效变更后清掉旧槽位，避免主层与叠加层重复绘图。
            for slot in list(store):
                if isinstance(slot, tuple) and slot == (pid, name):
                    store.pop(slot)
        except (ValueError, TypeError, KeyError, AttributeError):
            continue


def _draw_strike_bolt(screen, x, y, tx, ty, progress):
    """沿短弧飞行的能量星，尾迹跟随弹头。"""
    import math
    import pygame
    lift = min(46, max(18, math.hypot(tx - x, ty - y) * 0.13))
    points = []
    for i in range(9):
        q = max(0.0, progress - 0.32 * (8 - i) / 8)
        points.append((int(x + (tx - x) * q),
                       int(y + (ty - y) * q - lift * math.sin(math.pi * q))))
    for i in range(8):
        if points[i] != points[i + 1]:
            pygame.draw.line(screen, (185, 68, 20), points[i], points[i + 1], 3 + i)
            pygame.draw.line(screen, (255, 196, 76), points[i], points[i + 1], 1 + i // 2)
    bx, by = points[-1]
    dx = tx - x
    dy = ty - y - lift * math.pi * math.cos(math.pi * progress)
    length = math.hypot(dx, dy)
    ux, uy = (dx / length, dy / length) if length else (0.0, -1.0)
    tail = (int(bx - 11 * ux), int(by - 11 * uy))
    tip = (int(bx + 6 * ux), int(by + 6 * uy))
    pygame.draw.line(screen, (226, 89, 21), tail, tip, 10)
    pygame.draw.line(screen, (255, 198, 72), tail, tip, 6)
    pygame.draw.circle(screen, (255, 248, 191), tip, 3)


def _draw_fx(screen, fonts, app, now, to_view):
    """在飞机图层之上绘制击落爆炸 / 被撞碎裂 / 护盾环 / 加速尾焰 / 磁铁漩涡 /
    撤离星光 / 落地白环。全部用 pygame.draw 实时绘制，无额外素材依赖。"""
    import pygame as _pg
    import math as _m
    store = getattr(app, '_fx_local', None)
    if not isinstance(store, dict):
        return
    dead = []
    for slot, ent in list(store.items()):
        pid = slot[0] if isinstance(slot, tuple) else slot
        nm, dur, t0 = ent[0], ent[1], ent[2]
        el = now - t0
        if el >= dur:
            dead.append(slot)
            continue
        # 若服务端下发了坐标快照（ent[3], ent[4]），优先用它：
        # 击落/爆炸类特效必须钉在发生位置，否则目标飞回停机坪时爆炸会漂走。
        if len(ent) >= 5 and ent[3] is not None and ent[4] is not None:
            # 服务端可能把坐标序列化为字符串（json 往返后类型不定），
            # 这里强制转 float；转不动就回落到实时坐标，绝不让渲染崩。
            try:
                x, y = to_view(float(ent[3]), float(ent[4]))
            except Exception:
                x, y = None, None
            if x is None:
                pl = app.planes.get(pid)
                if pl is None:
                    continue
                _rx = pl.get('rx')
                if _rx is None:
                    _rx = pl.get('x')
                _ry = pl.get('ry')
                if _ry is None:
                    _ry = pl.get('y')
                if _rx is None or _ry is None:
                    continue
                x, y = to_view(_rx, _ry)
        else:
            pl = app.planes.get(pid)
            if pl is None:
                continue
            # 坐标取值做 None 兜底：上游若给 None（异常 state），特效直接跳过，
            # 绝不因为一个特效把整帧渲染带崩。
            _rx = pl.get('rx')
            if _rx is None:
                _rx = pl.get('x')
            _ry = pl.get('ry')
            if _ry is None:
                _ry = pl.get('y')
            if _rx is None or _ry is None:
                continue
            x, y = to_view(_rx, _ry)
        info = ent[6] if len(ent) >= 7 and isinstance(ent[6], dict) else {}
        target = info.get('target')
        if nm == 'strike' and target:
            if el < STRIKE_FLIGHT:
                tx, ty = to_view(*target)
                _draw_strike_bolt(screen, x, y, tx, ty, el / STRIKE_FLIGHT)
                continue
            continue
        delay = info.get('delay', 0.0)
        if el < delay:
            continue
        el -= delay
        k = el / (dur - delay)
        col = FX_COLOR.get(nm, (255, 255, 255))

        if nm in ('kill', 'hit', 'strike'):
            # 爆炸：抖动环 + 放射碎片
            r0 = 10 + 62 * k
            lw = max(1, int(5 * (1.0 - k)))
            if nm == 'strike':
                r0 = 14 + 86 * k          # 精准打击：范围更大更醒目
            _pg.draw.circle(screen, col, (int(x), int(y)), int(r0), lw)
            n_sh = 14 if nm in ('kill', 'strike') else 10
            ln = 8 + 26 * k
            for i in range(n_sh):
                a = i * 6.2832 / n_sh + (0.7 if nm == 'kill' else 0.0)
                sx = x + _m.cos(a) * r0
                sy = y + _m.sin(a) * r0
                ex = x + _m.cos(a) * (r0 + ln)
                ey = y + _m.sin(a) * (r0 + ln)
                _pg.draw.line(screen, col, (int(sx), int(sy)),
                              (int(ex), int(ey)), max(1, lw))
            if nm == 'hit':
                # 红闪遮罩（局部圆，低透明度）
                hs = _pg.Surface((120, 120), _pg.SRCALPHA)
                _pg.draw.circle(hs, (255, 70, 60, int(90 * (1.0 - k))), (60, 60), 58)
                screen.blit(hs, (int(x) - 60, int(y) - 60))
            if nm == 'strike':
                # 精准打击（连击附带）：瞄准环 + 十字星芒 + 双冲击波
                # 1) 收缩的瞄准环：从大缩到中心，像锁定目标
                aim = 46 * (1.0 - k) + 5
                lw2 = max(1, int(3 * (1.0 - k) + 1))
                _pg.draw.circle(screen, (255, 220, 120), (int(x), int(y)),
                                int(aim), lw2)
                # 2) 十字星芒：4 条由中心向外拉长的亮线
                ray = 18 + 54 * k
                for ang in (0.0, 1.5708, 3.1416, 4.7124):
                    a0 = (int(x + _m.cos(ang) * (ray * 0.22)),
                          int(y + _m.sin(ang) * (ray * 0.22)))
                    a1 = (int(x + _m.cos(ang) * ray),
                          int(y + _m.sin(ang) * ray))
                    _pg.draw.line(screen, (255, 240, 190), a0, a1,
                                  max(1, int(4 * (1.0 - k))))
                # 3) 双冲击波：错相的橙色圆环向外扩散
                for ph in (0.0, 0.45):
                    kk = min(1.0, k + ph)
                    rr = 20 + 92 * kk
                    aa = int(170 * (1.0 - kk))
                    if aa <= 0:
                        continue
                    wv = _pg.Surface((int(rr * 2 + 8), int(rr * 2 + 8)),
                                     _pg.SRCALPHA)
                    _pg.draw.circle(wv, (255, 130, 40, aa),
                                    (int(rr + 4), int(rr + 4)), int(rr),
                                    max(1, int(5 * (1.0 - kk))))
                    screen.blit(wv, (int(x - rr - 4), int(y - rr - 4)))
                _fx_label(screen, fonts, '连击 · 精准击落', 17, 'strike',
                          x, y - 58 - 22 * k, bold=True)
            elif nm == 'kill':
                _fx_label(screen, fonts, '击落 +1', 18, 'kill',
                          x, y - 52 - 20 * k, bold=True)
            else:
                _fx_label(screen, fonts, '被撞回起点', 15, 'hit',
                          x, y - 50 - 16 * k)

        elif nm == 'down':
            # v9.7【被击落】：只有连击击落才走这条。
            # 与 strike 的视觉语义刻意分开：strike 是「开火」（挂攻击者），
            # down 是「被打下来」（挂受害者，带凶手名）。
            kb_name = ''
            try:
                if len(ent) >= 6:
                    kb_name = ent[5] or ''
            except Exception:
                kb_name = ''
            _draw_down_fx(screen, fonts, x, y, k, el, kb_name)

        elif nm == 'shield':
            # 蓝色护盾先闪亮，再向外荡开一圈反冲。
            bubble = _pg.Surface((128, 128), _pg.SRCALPHA)
            pts = [(64 + int(_m.cos(i * _m.pi / 3) * 38),
                    64 + int(_m.sin(i * _m.pi / 3) * 38)) for i in range(6)]
            fade = 1.0 - k
            _pg.draw.polygon(bubble, (32, 117, 244, int(115 * fade)), pts)
            _pg.draw.polygon(bubble, (24, 85, 206, int(255 * fade)), pts, 6)
            _pg.draw.polygon(bubble, (192, 246, 255, int(255 * fade)), pts, 2)
            _pg.draw.circle(bubble, (33, 130, 249, int(225 * fade)), (64, 64),
                            int(39 + 22 * k), 3)
            screen.blit(bubble, (int(x) - 64, int(y) - 64))
            _fx_label(screen, fonts, '护盾抵挡', 14, 'shield', x, y - 53, bold=True)

        elif nm == 'speed':
            # 加速：三段梯形尾焰 + 速度线 + 火花
            for i in range(5):
                off = (i - 2) * 6
                ln = 44 * (1.0 - k) + 18
                a0 = (int(x + off * 0.6), int(y + 14))
                a1 = (int(x + off * 0.6), int(y + 14 + ln))
                _pg.draw.line(screen, (0, 170, 210), a0, a1, 3)
                _pg.draw.line(screen, (120, 235, 255),
                              (a0[0], a0[1] + 4), (a1[0], a1[1] - 4), 1)
            for i in range(8):
                a = 3.3 + i * 0.36
                rr = 20 + 34 * k
                px = int(x + _m.cos(a) * rr)
                py = int(y + _m.sin(a) * rr)
                _pg.draw.circle(screen, (0, 120, 160), (px, py),
                                max(1, int(3 * (1.0 - k) + 1)))
            _fx_label(screen, fonts, '消耗加速 · 点数 ×2', 13, 'speed', x, y + 47)

        elif nm == 'magnet':
            # 紫色引力井与弯曲吸附轨迹；三枚光点逐步收束到机体。
            rr = 28 + 4 * _m.sin(el * 7)
            ring = _pg.Surface((110, 110), _pg.SRCALPHA)
            center = (55, 55)
            _pg.draw.circle(ring, (112, 37, 190, int(115 * (1 - k))), center,
                            int(rr), 10)
            _pg.draw.circle(ring, (166, 83, 245, int(245 * (1 - k * 0.35))),
                            center, int(rr), 2)
            _pg.draw.circle(ring, (224, 188, 255, 210), center, 7)
            screen.blit(ring, (int(x) - 55, int(y) - 55))
            for i in range(3):
                a = el * (3.2 + i * 0.35) + i * 2.094
                progress = min(1.0, 0.18 + k * 1.08 + i * 0.09)
                start_r = 84
                px = x + _m.cos(a) * start_r * (1 - progress)
                py = y + _m.sin(a) * start_r * (1 - progress) - 22 * _m.sin(progress * _m.pi)
                _pg.draw.line(screen, (112, 38, 170), (int(px), int(py)),
                              (int(x), int(y)), 2)
                _pg.draw.circle(screen, (151, 69, 218), (int(px), int(py)), 6)
                _pg.draw.circle(screen, (239, 216, 255), (int(px), int(py)), 3)
            for i in range(8):
                a = el * 3.2 + i * 0.7854
                px = int(x + _m.cos(a) * (rr + 7))
                py = int(y + _m.sin(a) * (rr + 7))
                _pg.draw.line(screen, col, (int(x + _m.cos(a) * rr),
                                             int(y + _m.sin(a) * rr)), (px, py), 2)
            _fx_label(screen, fonts, '磁铁吸附 · +3', 14, 'magnet', x, y - 55)

        elif nm == 'done':
            # 撤离：金色扩散光环 + 五角星上浮 + 文字
            ring = 18 + 70 * k
            lw = max(1, int(4 * (1.0 - k)))
            _pg.draw.circle(screen, (255, 236, 150), (int(x), int(y)),
                            int(ring), lw)
            _pg.draw.circle(screen, (255, 250, 210), (int(x), int(y)),
                            int(10 + 34 * k), max(1, lw - 1))
            for i in range(6):
                a = i * 1.0472 + el * 2.2
                rr = 22 + 26 * k
                px = x + _m.cos(a) * rr
                py = y + _m.sin(a) * rr
                s = max(2, int(7 * (1.0 - k) + 2))
                _pg.draw.polygon(screen, (255, 240, 160), [
                    (int(px), int(py - s)), (int(px + s * 0.7), int(py)),
                    (int(px - s * 0.7), int(py))])
            _fx_label(screen, fonts, '撤离成功', 18, 'done',
                      x, y - 58 - 18 * k, bold=True)

        elif nm == 'land':
            # 落地：白色 + 浅蓝双层扩散环
            _pg.draw.circle(screen, (255, 255, 255), (int(x), int(y)),
                            int(8 + 26 * k), 3)
            _pg.draw.circle(screen, (150, 205, 245), (int(x), int(y)),
                            int(4 + 40 * k), 1)

    for slot in dead:
        store.pop(slot, None)


def _install_combo_hook(main):
    """Combo 连击核心：包装 TypingTracker.feed。

    为什么包 feed 而不是改 run_client 字节码：
      run_client 里 `ok = app.typing.feed(ch)` 已经现成地把「这个字对不对」
      算出来了，ok 就是唯一断点依据。包 feed 能拿到 ch 与返回值，且：
        · 正确（True）→ 连击 +1，本轮进度 +1；满 COMBO_NEED 就触发精准打击、归零重来
        · 错误（False）→ 连击立刻归零（这就是 coolwulf 强调的「连续」而非「累计」）
      不改动任何原函数体，风险最低。
    """
    TT = globals().get('TypingTracker')
    if TT is None or getattr(TT, '_fc_combo_hooked', False):
        return
    TT._fc_combo_hooked = True

    _orig_feed = TT.feed

    def feed(self, ch):
        ok = _orig_feed(self, ch)
        # 连击状态挂在 app 上；app 通过 tracker._fc_app 反查（见下方绑定）
        try:
            app = getattr(self, '_fc_app', None)
            if app is None:
                return ok
            if ok:
                try:
                    # 已到达终点（服务端 planes 里 p=='d'）：每个正确字单独上报，
                    # 累计 5 字换一次问答猜拳机会，不影响普通打字进度。
                    if getattr(app, 'phase', '') == 'play' and \
                            getattr(app, 'planes', {}).get(getattr(app, 'pid', None), {}).get('p') == 'd':
                        app.net.send({'t': 'guard_hits', 'n': 1})
                        return ok
                except Exception:
                    pass
                cnt = int(getattr(app, '_combo', 0) or 0) + 1
                app._combo = min(cnt, COMBO_MAX + 1)
                if cnt > int(getattr(app, '_combo_best', 0) or 0):
                    app._combo_best = cnt
                para = int(getattr(app, '_combo_para', 0) or 0) + 1
                if para >= COMBO_NEED:
                    # 连对满一轮 → 触发连击奖励（v9.6.3 起只有 30% 击落，不再多掷）
                    app._combo_para = 0
                    _combo_trigger(app)
                else:
                    app._combo_para = para
            else:
                # 打错：连击断，立刻归零（连续而非累计）
                app._combo = 0
                app._combo_para = 0
        except Exception:
            pass
        return ok

    TT.feed = feed

    # ★ 双保险（v9.6.1）★ 原版 handle_msg 的 welcome / text 分支会新建
    # TypingTracker(app.text)，新对象身上没有 _fc_app。这里包住 __init__：
    # 若同一 app 已有一个绑好的旧 tracker，新建时直接把 app 引用继承过去
    # （用模块级"最近一次绑定的 app"作中转，不依赖参数）。
    _orig_init = TT.__init__

    def _init_new(self, *a, **kw):
        _orig_init(self, *a, **kw)
        try:
            app = globals().get('_FC_LAST_APP')
            if app is not None:
                self._fc_app = app
        except Exception:
            pass

    TT.__init__ = _init_new
    TT._fc_init_hooked = True


def _fc_bind_app(app):
    """把 app 记为「最近一次绑定的 app」并绑到当前 tracker 上（供 __init__ 继承）。"""
    try:
        globals()['_FC_LAST_APP'] = app
    except Exception:
        pass
    try:
        ty = getattr(app, 'typing', None)
        if ty is not None:
            ty._fc_app = app
    except Exception:
        pass


def _combo_trigger(app):
    """连击满一轮：触发连击奖励（v9.6.3 起【只】有 30% 概率击落敌机）。

    v9.6.3 改动：不再申请「额外掷骰机会」——那会让进度跑太快。
    现在这里只做两件事：
      1) 记下触发时刻，驱动客户端那套酷炫的连击画面（放大回弹/冲击环/星屑）
      2) 给服务端发一条 combo 通知，由服务端判定 30% 击落、并广播结果
    断线时静默失败——不弹窗、不闪退。
    """
    try:
        import time as _t
        app._combo_pop = _t.time()
    except Exception:
        pass
    try:
        net = getattr(app, 'net', None)
        if net is not None:
            net.send({'t': 'combo'})
    except Exception:
        pass


def _draw_guard_hint(screen, fonts, app):
    """已到达终点：把打字区右下角原本的「还差 N 字 掷骰」换成守护挑战进度。

    原版 draw_typing_area 按掷骰进度画那个框，但到达后已不能再掷骰，
    继续显示「还差 2 字 掷骰」会让学生以为还能走棋。这里原位盖一块，
    告诉他们「再打几个字可以再挑战一次」。
    """
    import pygame as _pg
    try:
        if getattr(app, 'phase', '') != 'play' or getattr(app, 'state', None) != getattr(app, 'ST_GAME', None):
            return
        if getattr(app, 'planes', {}).get(getattr(app, 'pid', None), {}).get('p') != 'd':
            return
        chars, queued = getattr(app, '_gd_prog', (0, 0))
    except Exception:
        return
    need = max(0, int(CHARS_PER_ROLL) - int(chars))
    bar_y = WINDOW_H - TYPEBAR_H
    box_x = WINDOW_W - 292
    box = (box_x, bar_y + 14, 280, 44)
    _pg.draw.rect(screen, (255, 255, 255), box, border_radius=10)
    col = (186, 92, 232) if need else (52, 170, 110)
    _pg.draw.rect(screen, col, box, 2, border_radius=10)
    if need:
        txt = '再打 %d 字 获得挑战机会' % need
    else:
        txt = '挑战机会已就绪'
    if queued:
        txt += ' · 排队%d' % queued
    fonts.draw(screen, txt, 15 if queued else 17, col, (box_x + 140, bar_y + 36),
               bold=True, center=True)


def _gd_client_send(app, obj):
    try:
        net = getattr(app, 'net', None)
        if net is not None:
            net.send(obj)
    except Exception:
        pass


def _gd_wrap_text(fonts, text, size, max_w):
    words = list(str(text))
    rows, cur = [], ''
    for ch in words:
        test = cur + ch
        if cur and fonts.render(test, size, (255, 255, 255)).get_width() > max_w:
            rows.append(cur); cur = ch
        else:
            cur = test
    if cur:
        rows.append(cur)
    return rows or ['']


def _draw_guard_overlay(screen, fonts, app, now):
    """学生端守护全屏层：答题窗与猜拳动画均在原棋盘上方绘制。"""
    import pygame as _pg
    gd = getattr(app, '_gd_client', None)
    if not isinstance(gd, dict) or gd.get('st') not in ('question', 'miss', 'waiting', 'rps', 'result'):
        return
    sw, sh = screen.get_size()
    shade = _pg.Surface((sw, sh), _pg.SRCALPHA)
    shade.fill((5, 10, 24, 218))
    screen.blit(shade, (0, 0))
    st = gd.get('st')
    if st == 'waiting':
        # 已作答，等对方/服务器判定
        box = _pg.Rect(110, 150, sw - 220, 500)
        _pg.draw.rect(screen, (20, 32, 60), box, border_radius=12)
        _pg.draw.rect(screen, (90, 190, 245), box, 2, border_radius=12)
        fonts.draw(screen, '已作答，等待判定…', 30, (255, 210, 120),
                   (box.centerx, box.centery - 10), center=True, bold=True)
        fonts.draw(screen, '对手如果先答对，你就输了', 17, (190, 200, 218),
                   (box.centerx, box.centery + 34), center=True)
        gd['_answer_rects'] = ()
    elif st in ('question', 'miss'):
        # 中央答题窗（v9.12 抢答：显示对手 + 10 秒倒计时 + 先答对者获胜）
        box = _pg.Rect(110, 150, sw - 220, 500)
        _pg.draw.rect(screen, (20, 32, 60), box, border_radius=12)
        _pg.draw.rect(screen, (90, 190, 245), box, 2, border_radius=12)
        op = gd.get('opponent') or {}
        if op:
            fonts.draw(screen, '⚡ 限时抢答 · %s（%s）' % (
                op.get('n', '?'), TEAM_CN.get(op.get('t'), op.get('t', ''))),
                24, (255, 210, 120), (box.centerx, box.top + 26), center=True, bold=True)
            fonts.draw(screen, '先答对者获胜：踢走一架敌机 + 队友立即抵达', 15,
                       (170, 190, 215), (box.centerx, box.top + 62), center=True)
        else:
            fonts.draw(screen, '守护机制 · 网络判断题', 26, (150, 225, 255),
                       (box.centerx, box.top + 42), center=True, bold=True)
        left = max(0, int(gd.get('left', 0)))
        # 抢答只有 10 秒，倒计时用醒目的红色并放大
        hot = left <= 3
        fonts.draw(screen, '抢答倒计时 %02d 秒' % left, 24 if hot else 20,
                   (255, 90, 90) if hot else (255, 200, 120),
                   (box.right - 22, box.top + 18), anchor='topright', bold=True)
        rows = _gd_wrap_text(fonts, gd.get('q', ''), 23, box.width - 80)
        y = box.top + 140
        for row in rows:
            fonts.draw(screen, row, 23, (245, 248, 255), (box.centerx, y), center=True)
            y += 38
        bw, bh, gap = 230, 76, 34
        by = box.bottom - 135
        r0 = _pg.Rect(box.centerx - bw - gap // 2, by, bw, bh)
        r1 = _pg.Rect(box.centerx + gap // 2, by, bw, bh)
        if st == 'miss':
            # 我答错了 → 出局，等对方结果
            fonts.draw(screen, '你答错了，已出局', 30, (255, 150, 140),
                       (box.centerx, box.centery - 10), center=True, bold=True)
            fonts.draw(screen, '等待对手的结果…', 18, (200, 208, 224),
                       (box.centerx, box.centery + 30), center=True)
            gd['_answer_rects'] = ()
        else:
            for rect, label, col in ((r0, '对', (30, 150, 115)), (r1, '错', (190, 80, 80))):
                _pg.draw.rect(screen, col, rect, border_radius=10)
                _pg.draw.rect(screen, (220, 245, 255), rect, 2, border_radius=10)
                fonts.draw(screen, label, 30, (255, 255, 255), rect.center, center=True, bold=True)
            gd['_answer_rects'] = (r0, r1)
            tip = '答对就赢！' if not gd.get('watching') else '对手已出局，你继续抢答！'
            fonts.draw(screen, tip, 15, (170, 190, 215),
                       (box.centerx, box.bottom - 32), center=True)
    elif st == 'rps':
        box = _pg.Rect(70, 90, sw - 140, sh - 170)
        _pg.draw.rect(screen, (18, 28, 54), box, border_radius=12)
        _pg.draw.rect(screen, (245, 180, 65), box, 3, border_radius=12)
        fonts.draw(screen, '守护挑战 · 猜拳', 30, (255, 220, 130),
                   (box.centerx, box.top + 45), center=True, bold=True)
        tar = gd.get('target') or {}
        fonts.draw(screen, '对手：%s（%s队）' % (tar.get('n', '未知'),
                   TEAM_CN.get(tar.get('t'), tar.get('t', ''))), 20,
                   (220, 230, 245), (box.centerx, box.top + 90), center=True)
        left = max(0, int(gd.get('left', 0)))
        fonts.draw(screen, '请选择出拳  %02d 秒' % left, 18,
                   (255, 220, 120) if left > 8 else (255, 110, 110),
                   (box.centerx, box.top + 130), center=True)
        labels = ('石头', '剪刀', '布')
        bw, bh, gap = 190, 150, 28
        total = bw * 3 + gap * 2
        bx = box.centerx - total // 2
        by = box.centery - 30
        rects = []
        icons = ('拳', '剪', '布')
        for i, label in enumerate(labels):
            rect = _pg.Rect(bx + i * (bw + gap), by, bw, bh)
            rects.append(rect)
            col = ((130, 82, 45), (120, 70, 125), (40, 115, 145))[i]
            _pg.draw.rect(screen, col, rect, border_radius=12)
            _pg.draw.rect(screen, (230, 240, 255), rect, 2, border_radius=12)
            fonts.draw(screen, icons[i], 42, (255, 255, 255), (rect.centerx, rect.top + 55), center=True)
            fonts.draw(screen, label, 20, (255, 255, 255), (rect.centerx, rect.bottom - 34), center=True, bold=True)
        gd['_pick_rects'] = rects
        if gd.get('stage') == 'reveal':
            fonts.draw(screen, '你：%s     对手：%s' %
                       (labels[int(gd.get('you', 0))], labels[int(gd.get('enemy', 0))]),
                       25, (255, 240, 170), (box.centerx, box.bottom - 48), center=True, bold=True)
    elif st == 'result':
        result = gd.get('result', '')
        won = int(gd.get('win', 0) or 0) == 1
        if result == 'win':
            msg = '抢答成功！'
        elif result == 'timeout':
            msg = '抢答超时，没人答对'
        elif result == 'fail':
            msg = '双方都答错了'
        elif result == 'wrong':
            msg = '答题未通过'
        elif result == 'safe':
            msg = gd.get('why') or '本次挑战结束'
        else:
            msg = gd.get('why') or '挑战结束'
        col = (110, 240, 160) if won else (255, 190, 120)
        fonts.draw(screen, msg, 34, col, (sw // 2, sh // 2 - 40), center=True, bold=True)
        # v9.12：奖励说明（踢落敌机 / 队友抵达）
        reward = gd.get('reward') or ''
        if reward:
            fonts.draw(screen, '奖励：%s' % reward, 24, (255, 235, 170),
                       (sw // 2, sh // 2 + 6), center=True, bold=True)
        op = gd.get('opponent') or {}
        if op:
            fonts.draw(screen, '对手：%s（%s）' % (op.get('n', '?'),
                       TEAM_CN.get(op.get('t'), op.get('t', ''))),
                       19, (200, 210, 226), (sw // 2, sh // 2 + 42), center=True)
        fonts.draw(screen, '重新连打 5 个字可再抢答', 17, (205, 215, 235),
                   (sw // 2, sh // 2 + 84), center=True)


def _gd_client_event(app, ev, now):
    """处理被守护层消费的鼠标事件；返回是否消费。"""
    import pygame as _pg
    gd = getattr(app, '_gd_client', None)
    if not isinstance(gd, dict) or ev.type != _pg.MOUSEBUTTONDOWN or ev.button != 1:
        return False
    pos = ev.pos
    if gd.get('st') == 'question':
        for i, rect in enumerate(gd.get('_answer_rects', ())):
            if rect.collidepoint(pos):
                _gd_client_send(app, {'t': 'gd_ans', 'id': gd.get('id'), 'a': bool(i == 0)})
                gd['st'] = 'waiting'
                gd['sent'] = now
                return True
    elif gd.get('st') == 'waiting':
        # 已作答，等服务端回结果（抢答：可能判我赢、判我出局、或对方答对）
        return True
    elif gd.get('st') == 'rps' and gd.get('stage') not in ('reveal', 'waiting'):
        for i, rect in enumerate(gd.get('_pick_rects', ())):
            if rect.collidepoint(pos):
                _gd_client_send(app, {'t': 'gd_pick', 'id': gd.get('id'), 'pick': i})
                gd['stage'] = 'reveal'
                gd['sent'] = now
                return True
    return False


def _patch_client_ui(main):
    """C2 骰子显示 + 代币/道具 HUD + Combo 连击 + 击落特效。

    v9.6（2026-11-24）：道具改为服务端全自动，客户端不再有任何购买/使用
    按钮与鼠标轮询——彻底去掉点击导致的闪退可能。
    """
    if getattr(main, '_fc_ui_fixed', False):
        return
    main._fc_ui_fixed = True

    # ---------- 1. Combo：包装 TypingTracker.feed 统计「连续」正确 ----------
    _install_combo_hook(main)

    App = getattr(main, 'ClientApp', None)
    if App is not None:
        _ainit = App.__init__

        def _ainit_new(self, *a, **kw):
            _ainit(self, *a, **kw)
            try:
                self.coin = 0
                self.items = {}
                self.fx_me = ''
                self.exe = {}
                self.shop_rects = {}
                self._fx_local = {}
                self._coin_prev = 0
                self._coin_pulse = -9.0
                # Combo 状态
                self._combo = 0          # 当前连续正确字数
                self._combo_para = 0     # 本轮进度（0..COMBO_NEED-1）
                self._combo_pop = -9.0   # 上次触发时刻（驱动放大动画）
                self._combo_best = 0     # 本局最高连击
                # 连击击落机制状态（由服务端 state 的 ck/cp 下发刷新）
                self._ck_enable = True   # 服务端是否开启击落
                self._ck_chance = 30     # 击落概率（百分数，用于面板文案）
                # v9.7 击落天梯榜：[{i,n,t,k,c}]，由服务端 state 的 lad 下发
                self._kill_ladder = []
                # v9.7.2 道具「同时生效」横幅的计时状态（内容变了才重置）
                self._item_banner_sig = None
                self._item_banner_t0 = -9.0
                # v9.11：起名敏感词提示（由 __setattr__ 过滤触发）
                self._name_block_msg = ''
                # 把 app 绑到打字计数器上，供 feed 包装反查
                # （__init__ 时 typing 通常是 None，绑不上也没关系：
                #   handle_msg 收 welcome 时新建 tracker，__init__ 包装会继承此处的 app）
                _fc_bind_app(self)
            except Exception:
                pass

        App.__init__ = _ainit_new

        # ---------- v9.11 起名敏感词：客户端本地拦截 ----------
        # 原版 run_client 里是 `app.name += ch`（字节码直接操作属性），
        # 改它要动字节码、风险高。改成拦 __setattr__：赋值时若新名字含敏感词
        # 就拒绝这次赋值（那一字进不去），并记一条提示给 draw_name 显示。
        # 服务端还会再拦一次，所以即使客户端被改也拦得住。
        _orig_setattr = App.__setattr__

        def _setattr_new(self, key, value):
            if key == 'name':
                try:
                    if _name_is_blocked(value):
                        _orig_setattr(self, '_name_block_msg', _name_block_reason(value))
                        try:
                            import time as _t
                            _orig_setattr(self, '_name_block_t0', _t.monotonic())
                        except Exception:
                            pass
                        return          # 拒绝这次赋值，保留原名
                except Exception:
                    pass
            return _orig_setattr(self, key, value)

        App.__setattr__ = _setattr_new

    # 解析 state 的 ex，刷新本地 coin/items
    _orig_handle_msg = getattr(main, 'handle_msg', None)
    if callable(_orig_handle_msg):
        def handle_msg(app, m, now):
            r = _orig_handle_msg(app, m, now)
            try:
                # ★ Combo 绑定自愈（v9.6.1 关键修复）★
                # 原版 handle_msg 在 welcome / text 分支会【新建】TypingTracker：
                #     app.typing = C.TypingTracker(app.text)
                # 新建的对象身上没有 _fc_app，combo 钩子的反查链就断了
                # （feed 里 `app is None: return ok` 直接提前退出 → 连击永远不计数）。
                # 而 ClientApp.__init__ 时 typing 还是 None，也绑不上。
                # 所以：每次 handle_msg 之后都重新绑一次，谁新建就绑谁，链永不丢。
                _fc_bind_app(app)
            except Exception:
                pass
            try:
                t = m.get('t')
                if t == 'state':
                    # 连击击落开关同步（服务端 combo.txt 下发）
                    try:
                        app._ck_enable = bool(m.get('ck', 1))
                        _cp = m.get('cp', None)
                        if _cp is not None:
                            app._ck_chance = max(0, min(100, int(_cp)))
                    except Exception:
                        pass
                    # v9.7：击落天梯榜（服务端 st['lad']）
                    try:
                        lad = m.get('lad')
                        app._kill_ladder = lad if isinstance(lad, list) else []
                    except Exception:
                        app._kill_ladder = []
                    # v9.10：各队获胜门槛（服务端按 win.txt 算好后下发）
                    try:
                        nd = m.get('need')
                        app._need_map = nd if isinstance(nd, dict) else {}
                    except Exception:
                        app._need_map = {}
                    # v9.11：重开一轮后服务端会重新分队，客户端要跟着换队色。
                    # 原版只在 welcome 里设一次 app.team，重分后不更新的话
                    # 标题和骰子颜色会一直停在旧队。
                    try:
                        for pl in (m.get('planes') or []):
                            if int(pl.get('i', -1)) == int(getattr(app, 'pid', -2)):
                                nt = pl.get('t')
                                if nt and nt != getattr(app, 'team', None):
                                    app.team = nt
                                    app.join_msg = '已加入 %s' % TEAM_CN.get(nt, nt)
                                break
                    except Exception:
                        pass
                    # v9.8：到达后的守护进度（再打几字换一次问答猜拳机会）
                    try:
                        g = (m.get('gd') or {}).get(str(app.pid)) or {}
                        app._gd_prog = (int(g.get('gc', 0) or 0), int(g.get('gq', 0) or 0))
                    except Exception:
                        app._gd_prog = (0, 0)
                if t == 'state' and isinstance(m.get('ex'), dict):
                    me = m['ex'].get(str(app.pid)) or {}
                    prev_c = int(getattr(app, 'coin', 0) or 0)
                    app.coin = int(me.get('c', 0) or 0)
                    if app.coin > prev_c:
                        app._coin_pulse = now          # HUD 金币脉冲
                    app.items = dict(me.get('it') or {})
                    app.fx_me = me.get('f') or ''
                    app.exe = m['ex']
                    _read_fx_state(m['ex'], now, app._fx_local)
                elif t == 'shop' and m.get('ok'):
                    app.coin = int(m.get('coin', app.coin) or 0)
                    app.items = dict(m.get('items') or {})
                    app._coin_pulse = now
                    nl = getattr(app, 'log', None)
                    if isinstance(nl, list) and m.get('name'):
                        nl.append('买到 %s' % m['name'])
                # v9.8 守护协议：客户端只保存当前题/对手/动画状态，答案永不来自 state。
                # v9.12 抢答：gd_q 带对手和 10 秒倒计时。
                elif t == 'gd_q':
                    app._gd_client = {'st': 'question', 'id': m.get('id'),
                                      'q': m.get('q', ''), 'left': int(m.get('left', 30) or 0),
                                      'src': m.get('src', 'fallback'), 'since': now,
                                      'duel': m.get('duel'),
                                      'opponent': m.get('opponent'),
                                      'out': m.get('out')}
                elif t == 'gd_miss':
                    # 我答错了 → 出局，等对方的结果
                    gd = getattr(app, '_gd_client', None)
                    if not isinstance(gd, dict):
                        gd = {}
                        app._gd_client = gd
                    gd.update({'st': 'miss', 'id': m.get('id'),
                               'why': m.get('why', ''), 'missed': True})
                elif t == 'gd_watch':
                    # 对手出局 → 我继续抢答，窗口不重置
                    gd = getattr(app, '_gd_client', None)
                    if not isinstance(gd, dict):
                        gd = {}
                        app._gd_client = gd
                    gd.update({'st': 'question', 'left': int(m.get('left', 0) or 0),
                               'watching': True})
                elif t == 'gd_rps':
                    gd = getattr(app, '_gd_client', None)
                    if not isinstance(gd, dict):
                        gd = {}
                        app._gd_client = gd
                    gd.update({'st': 'rps', 'id': m.get('id'), 'stage': m.get('stage', 'ready'),
                               'left': int(m.get('left', 30) or 0),
                               'target': m.get('target') or gd.get('target'),
                               'choices': m.get('choices') or ['石头', '剪刀', '布']})
                    if m.get('stage') in ('draw', 'reveal'):
                        gd.update({'you': m.get('you', 0), 'enemy': m.get('enemy', 0)})
                elif t == 'gd_end':
                    gd = getattr(app, '_gd_client', None)
                    if not isinstance(gd, dict):
                        gd = {}
                        app._gd_client = gd
                    gd.update({'st': 'result', 'result': m.get('result', ''),
                               'why': m.get('why', ''), 'target': m.get('target'),
                               'you': m.get('you'), 'enemy': m.get('enemy'),
                               'win': m.get('win', 0),
                               'reward': m.get('reward', ''),
                               'opponent': m.get('opponent') or gd.get('opponent'),
                               'result_t': now})
            except Exception:
                pass
            return r

        main.handle_msg = handle_msg

    # 守护遮罩必须在棋盘、侧栏、打字区之后绘制，不能放在 clip 的飞机图层内。
    design_game = getattr(main, 'draw_game', None)
    if callable(design_game):
        def draw_game(screen, fonts, board, planes_img, dice_img, app, now):
            design_game(screen, fonts, board, planes_img, dice_img, app, now)
            try:
                _draw_guard_hint(screen, fonts, app)
            except Exception:
                pass
            try:
                _draw_guard_overlay(screen, fonts, app, now)
                global _GD_ACTIVE_APP
                _GD_ACTIVE_APP = app
                gd = getattr(app, '_gd_client', None)
                if isinstance(gd, dict) and gd.get('st') == 'result' and now - float(gd.get('result_t', now)) > 2.8:
                    app._gd_client = None
            except Exception:
                pass
        main.draw_game = draw_game

    # ---------- v9.11 起名提示：把「这个名字不合适」画在起名界面上 ----------
    design_name = getattr(main, 'draw_name', None)
    if callable(design_name):

        def draw_name(screen, fonts, app, now):
            design_name(screen, fonts, app, now)
            try:
                msg = getattr(app, '_name_block_msg', '')
                if not msg:
                    return
                import pygame as _pg
                # 提示显示 3 秒后自动消失，学生改正即可
                t0 = getattr(app, '_name_block_t0', 0.0)
                if now - t0 > 3.0:
                    app._name_block_msg = ''
                    return
                sw = screen.get_width()
                fonts.draw(screen, msg, 19, (255, 150, 140), (sw // 2, 400),
                           center=True, bold=True)
            except Exception:
                pass

        main.draw_name = draw_name

    # 原始 run_client 直接读取 pygame.event.get。用一层窄拦截消费答题/猜拳按钮，
    # 其余事件原样返回；这样不触碰反编译后有坏行的主循环。
    global _GD_EVENT_HOOKED, _GD_ACTIVE_APP
    if not globals().get('_GD_EVENT_HOOKED', False):
        _GD_EVENT_HOOKED = True
        _GD_ACTIVE_APP = None
        try:
            import pygame as _pg
            _gd_orig_event_get = _pg.event.get
            def _gd_event_get(*a, **kw):
                events = _gd_orig_event_get(*a, **kw)
                app = globals().get('_GD_ACTIVE_APP')
                if app is None:
                    return events
                out = []
                import time as _time
                tnow = _time.monotonic()
                for ev in events:
                    if _gd_client_event(app, ev, tnow):
                        continue
                    out.append(ev)
                return out
            _pg.event.get = _gd_event_get
        except Exception:
            pass

    # 特效绘制：包住飞机图层，复用它的 to_view 坐标映射
    design_planes = getattr(main, 'draw_planes_client', None)
    if callable(design_planes):
        def draw_planes_client(screen, fonts, planes_img, app, now,
                               tlx=0.0, tly=0.0, off_x=0, off_y=0):
            design_planes(screen, fonts, planes_img, app, now, tlx, tly, off_x, off_y)
            try:
                sc = CAM_SCALE

                def to_view(x, y):
                    return (VIEW_X + off_x + x * sc - tlx,
                            VIEW_Y + off_y + y * sc - tly)

                _draw_fx(screen, fonts, app, now, to_view)
                _draw_combo(screen, fonts, app, now)   # Combo 连击画面
                _draw_item_banner(screen, fonts, app, now)  # 道具同时生效横幅
            except Exception:
                pass

        main.draw_planes_client = draw_planes_client

    # 骰子区（原逻辑 + HUD + 商店按钮）
    design_dice = getattr(main, 'draw_dice_area', None)
    if callable(design_dice):
        def draw_dice_area(screen, fonts, dice_img, app, now):
            design_dice(screen, fonts, dice_img, app, now)
            try:
                import pygame as _pg
                import math as _m
                sx, sw = SIDE_X, SIDE_W
                dy, dh = DICE_Y, DICE_H
                coin = int(getattr(app, 'coin', 0) or 0)

                # ---- 代币行（顶部空白带 dy+4..dy+24）----
                pulse = 0.0
                p0 = getattr(app, '_coin_pulse', -9.0)
                if now - p0 < 0.45:
                    pulse = 1.0 - (now - p0) / 0.45          # 1→0
                size = 15 + int(4 * pulse)                  # 金币增加时放大
                gold = (255, 214, 64)
                # 脉冲时叠加一圈光晕
                if pulse > 0.05:
                    gs = _pg.Surface((28, 28), _pg.SRCALPHA)
                    _pg.draw.circle(gs, (255, 220, 100, int(150 * pulse)), (14, 14),
                                    int(11 + 5 * (1 - pulse)))
                    screen.blit(gs, (sx + 12, dy + 8))
                _pg.draw.circle(screen, gold, (sx + 22, dy + 15), 6)
                _pg.draw.circle(screen, (255, 245, 200), (sx + 20, dy + 13), 3)
                fonts.draw(screen, '× %d' % coin, size, gold, (sx + 33, dy + 15),
                           center=False, anchor='midleft')

                # ---- 道具行（紧随代币右侧）----
                items = getattr(app, 'items', {}) or {}
                ix = sx + 96
                for key in ITEM_ORDER:
                    n = int(items.get(key, 0) or 0)
                    if n <= 0:
                        continue
                    spec = ITEM_SHOP[key]
                    tag = '%s×%d' % (spec['short'], n)
                    w = fonts.render(tag, 12, (180, 230, 255)).get_width()
                    _pg.draw.rect(screen, (40, 62, 86),
                                  (ix - 3, dy + 6, w + 6, 18), border_radius=5)
                    fonts.draw(screen, tag, 12, (180, 230, 255), (ix, dy + 8))
                    ix += w + 10

                # ---- 道具说明区（纯展示，无任何按钮 / 无鼠标交互）----
                # v9.6：道具全部由服务端自动获得并自动生效，学生端只显示状态。
                # 几何约束：骰子区声明高度 DICE_H=140（dy=46 → 186），而下一块
                # 战况播报面板固定从 LOG_Y=194 起画。原来的排版（标题 146 /
                # 按钮 162..182 / 提示 188..201）底边 201 已经越过 194，
                # 「再 N 币自动获得 XX」这行被播报面板压掉半截。
                # 现在整块上移并压缩行距，保证全部内容落在 186 以内，
                # 与播报面板之间留出 8px 以上空隙。
                by = dy + dh - 56
                fonts.draw(screen, '道具自动生效', 11, (150, 200, 240), (sx + 8, by))
                by += 14
                for i, key in enumerate(ITEM_ORDER):
                    spec = ITEM_SHOP[key]
                    n = int(items.get(key, 0) or 0)
                    have = n > 0
                    tag = '%s %d' % (spec['short'], n) if have else spec['short']
                    tw = fonts.render(tag, 11, (255, 255, 255)).get_width()
                    bx = sx + 8 + i * 88
                    bg = (52, 96, 74) if have else (44, 48, 62)
                    _pg.draw.rect(screen, bg, (bx, by, 82, 20), border_radius=5)
                    _pg.draw.rect(screen, (96, 150, 118) if have else (62, 66, 80),
                                  (bx, by, 82, 20), 1, border_radius=5)
                    fonts.draw(screen, tag, 11,
                               (210, 255, 224) if have else (128, 134, 148),
                               (bx + (82 - tw) // 2, by + 4))

                # 代币攒够会自动兑换，提示还差多少
                nxt = None
                for key in AUTO_BUY_ORDER:
                    spec = ITEM_SHOP[key]
                    if int(items.get(key, 0) or 0) >= AUTO_ITEM_CAP:
                        continue
                    if coin < spec['cost']:
                        nxt = (key, spec, spec['cost'] - coin)
                        break
                ty = by + 24
                if nxt:
                    key, spec, need = nxt
                    fonts.draw(screen, '再 %d 币自动获得 %s' % (need, spec['name']),
                               11, (200, 215, 235), (sx + 8, ty))
                else:
                    fonts.draw(screen, '道具已满，继续击落攒币', 11,
                               (170, 190, 210), (sx + 8, ty))
            except Exception:
                pass

        main.draw_dice_area = draw_dice_area

    # ---------- v9.7 学生端侧栏：天梯榜 + 到达分母修正 ----------
    # 侧栏实测布局（SIDE_X=1000, SIDE_W=270, WINDOW_H=920, TYPEBAR_H=118）：
    #   日志  LOG_Y=194 .. 434（LOG_H 300→240，日志 13 行→10 行，够用）
    #   队伍  TEAM_Y2=442 .. 794（原版画 4 行队伍 + 底部「待掷骰」）
    #   队伍内容实际只用到 470..600，底部「待掷骰」在 772，
    #   所以 604..768 这段空白 —— 天梯榜就塞这里，不挤任何原有内容。
    #
    # 为什么不直接包 design_team 而自己重画整块：
    # 原版第 732 行写死 f"到{done_n}/{C.WIN_PLANES}"，分母恒为 4，
    # 而真实获胜门槛是「一半人」——4 人队 2 人就赢，学生却看到「到2/4」
    # 以为还差两人。要改这行只有两个办法：改常量 WIN_PLANES（会连带
    # 影响服务端 _apply_seg_end 的播报，且它是个全局量、不同队需要不同
    # 分母，本质做不到）或者自己重画这块。这里选后者。
    design_team = getattr(main, 'draw_team_area', None)
    if callable(design_team):

        def draw_team_area(screen, fonts, app, now):
            import pygame as _pg
            try:
                sx, sw = SIDE_X, SIDE_W
                # ---- 上半：战况播报（完整照抄原版逻辑，只改几何来源）
                ly, lh_area = LOG_Y, LOG_H
                _pg.draw.rect(screen, (30, 34, 48), (sx, ly, sw, lh_area),
                              border_radius=10)
                fonts.draw(screen, '战况播报', 14, (255, 210, 120),
                           (sx + 12, ly + 8))
                K_COL = {'takeoff': (140, 220, 255), 'depart': (140, 220, 255),
                         'capture': (255, 150, 130), 'jump': (190, 200, 220),
                         'fly': (190, 200, 220), 'done': (150, 240, 170),
                         'progress': (150, 240, 170), 'win': (255, 230, 120),
                         'join': (170, 200, 255), 'leave': (170, 176, 190),
                         'start': (255, 255, 255), 'waste': (150, 158, 176),
                         'combo': (255, 190, 90), 'items': (170, 230, 255),
                         'guard': (120, 235, 255),
                         'info': (200, 206, 224)}
                lg = getattr(app, 'log', None) or []
                fs, row_lh = 13, 20
                area_top = ly + 30
                area_bottom = ly + lh_area - 8
                max_rows = max(1, (area_bottom - area_top) // row_lh)
                rows = lg[-max_rows:] if len(lg) > max_rows else lg
                yy = area_top
                for _t, k, txt in rows:
                    if yy + row_lh > area_bottom + 2:
                        break
                    col = K_COL.get(k, K_COL['info'])
                    if fonts.render(txt, fs, col).get_width() > sw - 24:
                        acc = ''
                        for ch in txt:
                            if fonts.render(acc + ch + '…', fs, col).get_width() \
                                    > sw - 24:
                                break
                            acc += ch
                        txt = acc + '…'
                    screen.blit(fonts.render(txt, fs, col), (sx + 12, yy))
                    yy += row_lh

                # ---- 下半：各队人数 / 到达（分母改成真实门槛）
                ty = TEAM_Y2
                th = WINDOW_H - TYPEBAR_H - ty - 8
                if th < 60:
                    return
                _pg.draw.rect(screen, (30, 34, 48), (sx, ty, sw, th),
                              border_radius=10)
                y = ty + 8
                fonts.draw(screen, '各队人数 / 到达', 14, (170, 178, 196),
                           (sx + 12, y))
                y += 24
                roster = getattr(app, 'roster', None) or {}
                for team in TEAM_ORDER:
                    members = [p for p in roster.values() if p.get('t') == team]
                    n_all = len(members)
                    need = team_need(n_all)
                    done_n = sum((1 for p in members if p.get('d')))
                    online_n = sum((1 for p in members if p.get('c')))
                    col = TEAM_RGB.get(team, (150, 156, 172))
                    _pg.draw.rect(screen, (36, 40, 56), (sx + 10, y, sw - 20, 28),
                                  border_radius=6)
                    _pg.draw.rect(screen, col, (sx + 10, y, 5, 28),
                                  border_radius=6)
                    fonts.draw(screen, TEAM_CN.get(team, team), 15,
                               (240, 244, 255), (sx + 24, y + 5))
                    fonts.draw(screen, '%d人(在%d)' % (n_all, online_n), 13,
                               (200, 206, 224), (sx + 82, y + 6))
                    # 到达 x/need —— need 是该队实际需要的到达人数
                    # v9.10：门槛由服务端按 win.txt 算好后下发（客户端读不到配置文件）
                    need_map = getattr(app, '_need_map', None) or {}
                    need_v = need_map.get(team)
                    if need_v is None:
                        need_v = team_need(n_all)
                    full = n_all > 0 and done_n >= need_v
                    dcol = (150, 240, 170) if full else (170, 178, 196)
                    fonts.draw(screen, team_need_label(n_all, done_n, need_v), 13, dcol,
                               (sx + sw - 68, y + 6))
                    y += 32
                fonts.draw(screen, '待掷骰 %d 次' % int(getattr(app, 'queue_len', 0)),
                           13, (150, 158, 176), (sx + 12, ty + th - 22))

                # ---- 天梯榜：各队面板底下的空白段
                # 高度按上榜人数自适应（至少按 3 人算，避免人数一变面板就跳），
                # 而不是一股脑占满剩余空间 —— 只上 4 人却留一大片空榜很难看。
                rows_l = getattr(app, '_kill_ladder', None) or []
                ly2 = y + 4
                lh_max = (ty + th - 26) - ly2
                n_show = max(3, min(10, len(rows_l) or 3))
                lh2 = min(lh_max, 20 + n_show * 20 + 4)
                if lh2 >= 60:
                    _draw_kill_ladder(screen, fonts, rows_l, sx + 10, ly2,
                                      sw - 20, lh2, now,
                                      me_pid=getattr(app, 'pid', None),
                                      compact=True)
            except Exception:
                # 兜底：自己这张画崩了就退回原版（原版至少不会白屏）
                try:
                    design_team(screen, fonts, app, now)
                except Exception:
                    pass

        main.draw_team_area = draw_team_area

    # ---------- 学生端结算画面：撤离名单不再被截断到 4 人 ----------
    # 原版 draw_win_client 里写 members[None:C.WIN_PLANES]，即只取前 4 个名字
    # （字节码确认是 BUILD_SLICE 2 → members[None:4]，合法切片但会截断）。
    # 10 人队要 5 人到达才赢，第 5 个名字被静默丢掉，结算画面就成了
    # 「只有 4 个人撤离」，和真实战果对不上。
    #
    # 为什么不「先调原版再覆盖那行」：
    #   ① 覆盖条带要把棋盘压暗一块（底色只能近似黑幕，肉眼能看出接缝）；
    #   ② 原版那行被截断的字已经画上去了，覆盖再多画一层属于自找麻烦；
    #   ③ 原版「获胜队伍（N 人）」处的名字列表也受 cols*per_col=30 限制。
    # 所以这里整块自绘，一次画完，不调原版。
    design_win = getattr(main, 'draw_win_client', None)
    if callable(design_win):

        def draw_win_client(screen, fonts, app, now):
            import pygame as _pg
            w = getattr(app, 'win', None)
            if not w:
                return
            area = _pg.Rect(VIEW_X, VIEW_Y, VIEW_W, VIEW_H)
            # v9.9 结算 MVP 动画：对局结束先全屏播 ~8 秒，再露出下面的获胜名单。
            # 播放期间【不画名单】—— 名单的大号白字会从暗幕底下透出来和奖杯糊在一起；
            # 最后 1 秒 MVP 整层淡出，名单在底下渐显。
            # 起播时刻按「首次看到这个 MVP」记，刷新/中途接入不会从头重播也不会卡住。
            mvp = w.get('mvp')
            mt = None
            if mvp:
                key = (w.get('team'), mvp.get('i'), w.get('elapsed'))
                if getattr(app, '_mvp_key', None) != key:
                    app._mvp_key = key
                    app._mvp_t0 = now
                el = now - float(getattr(app, '_mvp_t0', now))
                if 0.0 <= el < MVP_DUR:
                    mt = el
            if mt is not None and mt < MVP_DUR - MVP_FADE:
                _draw_mvp(screen, fonts, mvp, mt, (area.x, area.y, area.w, area.h),
                          mine_pid=getattr(app, 'pid', None))
                return

            def _mvp_fade():
                """名单已画好；若正处在 MVP 最后的淡出段，把 MVP 叠在上面收尾。"""
                if mt is not None:
                    _draw_mvp(screen, fonts, mvp, mt, (area.x, area.y, area.w, area.h),
                              mine_pid=getattr(app, 'pid', None))

            ov = _pg.Surface((area.w, area.h), _pg.SRCALPHA)
            ov.fill((10, 12, 20, 200))
            screen.blit(ov, area.topleft)
            cx = area.centerx
            col = TEAM_RGB.get(w.get('team'), (255, 255, 255))
            fonts.draw(screen, '游戏结束', 46, (255, 255, 255),
                       (cx, VIEW_Y + 90), bold=True, center=True)

            members = w.get('members') or []
            if members:
                # 全量名单，超宽就折行（最多 2 行）
                txt = '%s 顺利安全撤离！' % '、'.join(members)
                lines = _wrap_text(fonts, txt, 28, col, area.w - 60)
                yy = VIEW_Y + (160 if len(lines) == 1 else 144)
                for line in lines:
                    fonts.draw(screen, line, 28, col, (cx, yy),
                               bold=True, center=True)
                    yy += 36

            # 「— 红队 获胜 —」+ 用时 + 恭喜：原版在「有 members」时也会接着画
            # （字节码 154 的 POP_JUMP_IF_FALSE 目标是 216，216 起的正是这一串，
            #  不是 else 分支），所以这里无条件画，与原版行为一致。
            fonts.draw(screen, '— %s 获胜 —' % TEAM_CN.get(w.get('team'), ''),
                       26, col, (cx, VIEW_Y + 205), bold=True, center=True)
            el = w.get('elapsed') or 0.0
            fonts.draw(screen, '总耗时 %d 分 %.1f 秒' % (int(el // 60), el % 60),
                       20, (255, 230, 160), (cx, VIEW_Y + 245), center=True)
            if getattr(app, 'pid', None) is not None:
                if getattr(app, 'team', '') == w.get('team'):
                    fonts.draw(screen, '恭喜你们队获胜！', 24, col,
                               (cx, VIEW_Y + 280), center=True)
                else:
                    fonts.draw(screen, '下次再接再厉！', 18, (170, 176, 190),
                               (cx, VIEW_Y + 280), center=True)

            # 全队名单：到达的打 √ 并高亮
            roster = getattr(app, 'roster', None) or {}
            all_members = [p for p in roster.values() if p.get('t') == w.get('team')]
            if not all_members:
                _mvp_fade()
                return
            all_members.sort(key=(lambda p: (0 if p.get('d') else 1,
                                             p.get('i', 0))))
            fonts.draw(screen, '获胜队伍（%d 人）：' % len(all_members), 16,
                       (210, 216, 232), (cx, VIEW_Y + 315), center=True)
            cols, per_col = 5, 6
            w0, h0 = 150, 26
            y0 = VIEW_Y + 345
            for i, p in enumerate(all_members[:cols * per_col]):
                px = cx + (i % cols - (cols - 1) / 2) * w0
                py = y0 + (i // cols) * h0
                mark = '√ ' if p.get('d') else ''
                fonts.draw(screen, '%s%s' % (mark, p.get('n', '?')), 15,
                           col if p.get('d') else (170, 176, 190),
                           (px, py), center=True)
            if len(all_members) > cols * per_col:
                fonts.draw(screen, '… 共%d人' % len(all_members), 14,
                           (150, 156, 170),
                           (cx, y0 + per_col * h0 + 4), center=True)
            _mvp_fade()

        main.draw_win_client = draw_win_client

    # ---------- v9.7 教师端侧栏：击落天梯榜 ----------
    # server_ui.py 的反编译产物有语法错（COME_FROM / LOAD_GLOBAL 处解析失败），
    # 物理上无法重编译，所以教师端只能在运行时包装 TeacherUI.draw 做增量绘制。
    # server_ui 是在 run_server 内部 `from server_ui import TeacherUI` 才导入的，
    # 这里拿不到；改由 ServerCore.tick 每帧检查一次（见 _fc_teacher_ui_hook）。
    try:
        _fc_teacher_ui_hook()
    except Exception:
        pass


# ============================ 教师端天梯榜（运行时挂载） ============================

def _draw_teacher_teams(screen, fonts, core, x, y, w):
    """教师端 play 阶段的「各队情况」面板。

    原版 TeacherUI.draw 只在 phase != 'play' 时才画队伍统计，
    对局进行中老师反而看不到各队进度 —— 这里补上，并顺手把分母改成
    真实的获胜门槛 team_need(该队人数)，而不是写死的 WIN_PLANES=4。

    返回本面板占用到的底部 y，供下面接天梯榜。
    """
    import pygame as _pg
    h = 24 + 4 * 32 + 6
    _pg.draw.rect(screen, (30, 34, 48), (x, y, w, h), border_radius=10)
    fonts.draw(screen, '各队情况', 15, (170, 178, 196), (x + 10, y + 6))
    yy = y + 30
    for team in TEAM_ORDER:
        members = [p for p in core.players.values() if p.team == team]
        n_all = len(members)
        # v9.10：门槛与判定同源 —— 服务端 core 上就是配置算出来的 mode/value
        try:
            need = win_need_for(n_all,
                                getattr(core, '_fc_win_mode', 'ratio'),
                                getattr(core, '_fc_win_value', WIN_CFG_DEFAULT_RATIO))
        except Exception:
            need = team_need(n_all)
        done_n = sum((1 for p in members if p.done))
        online_n = sum((1 for p in members if getattr(p, 'connected', False)))
        ready_n = sum((1 for p in members
                       if (p.plane or {}).get('ph') == 'ready'))
        tcol = TEAM_RGB.get(team, (150, 156, 172))
        _pg.draw.rect(screen, (36, 40, 56), (x + 8, yy, w - 16, 28),
                      border_radius=6)
        _pg.draw.rect(screen, tcol, (x + 8, yy, 5, 28), border_radius=6)
        fonts.draw(screen, TEAM_CN.get(team, team), 15, (240, 244, 255),
                   (x + 20, yy + 5))
        fonts.draw(screen, '%d人(在线%d)' % (n_all, online_n), 12,
                   (200, 206, 224), (x + 78, yy + 7))
        # 到达 done/need：need 是该队实际需要的到达人数（服务端按 win.txt 算）
        # 进度满了就变绿，老师一眼能看出哪队已达标
        full = n_all > 0 and done_n >= need
        col = (150, 240, 170) if full else (170, 178, 196)
        txt = team_need_label(n_all, done_n, need)
        if ready_n:
            txt += ' 起%d' % ready_n
        fonts.draw(screen, txt, 12, col, (x + w - 100, yy + 7))
        yy += 32
    return y + h


def _draw_teacher_ladder(ui, screen, now):
    """教师端 play 阶段的完整侧栏：各队情况 + 击落天梯榜 + 战况播报。

    原版 TeacherUI.draw 只在 `phase != 'play'` 时才画侧栏控件，
    play 阶段侧栏是【整片空】的。v9.7 第一版把天梯榜从 56 直接铺到 456，
    等于把这块本来就该显示「各队情况」的地方整片占掉 —— 老师在对局中
    反而看不到各队进度，比原来更糟。现在按真实需求重排：

      56 .. 约190   各队情况（人数/在线/到达 x/need/起飞数）  ← 老师最关心
      约198 .. 450  击落天梯榜（10 行自适应行高）
      458 .. 底部    战况播报
    """
    import pygame as _pg
    core = getattr(ui, 'core', None)
    fonts = getattr(ui, 'fonts', None)
    if core is None or fonts is None:
        return
    if getattr(core, 'phase', '') != 'play':
        return
    sx, sw = SIDE_X, SIDE_W
    x, w = sx + 10, sw - 20

    # 先把整个侧栏铺一遍底色。
    # 原版 play 阶段侧栏虽“空”，但底下的飞机图层没有 clip，会在侧栏
    # 边缘漏出零星的队色小三角；再加上圆角面板（border_radius=10）的
    # 圆弧外侧本来就不填色，那些残留就会从缝里透出来。一次铺底全盖住。
    try:
        _pg.draw.rect(screen, SKY_COLOR, (sx, TOPBAR_H, sw,
                                          WINDOW_H - TOPBAR_H), 0)
    except Exception:
        pass

    # ---- 1) 各队情况（原版 play 阶段完全没有，这里补上）
    y0 = TOPBAR_H + 14
    y_after_teams = _draw_teacher_teams(screen, fonts, core, x, y0, w)

    # ---- 2) 击落天梯榜：高度跟着实际上榜人数走，多出来的全给播报 ----
    # 固定 260px 高会留一大片空榜，既难看又挤掉播报。改成按人数算高度：
    #   非 compact 版内部布局 = 标题 30 + 行 × lh + 底 8
    # 至少留 3 行（1~3 人上榜时面板大小不变，避免人数一变面板就跳）。
    rows = []
    try:
        rows = core._fc_kill_ladder(limit=10)
    except Exception:
        rows = []
    lad_y = y_after_teams + 8
    n_show = max(3, min(10, len(rows) or 3))
    lh_ideal = 30 if n_show <= 8 else 26        # 9~10 人时略压行高
    lad_h = 30 + n_show * lh_ideal + 8
    # 别把播报挤没：最多占到「侧栏底 - 150px 播报区」
    lad_h = min(lad_h, WINDOW_H - TYPEBAR_H - lad_y - 150 - 12)
    if lad_h >= 80:
        _draw_kill_ladder(screen, fonts, rows, x, lad_y, w, lad_h, now,
                          me_pid=None, compact=False)

    # ---- 3) 战况播报（吃掉剩余高度）
    log_y = lad_y + max(80, lad_h) + 8
    log_h = WINDOW_H - TYPEBAR_H - log_y - 12
    if log_h < 80:
        return
    _pg.draw.rect(screen, (24, 28, 42), (x, log_y, w, log_h),
                  border_radius=8)
    fonts.draw(screen, '战况播报', 13, (255, 210, 120), (x + 8, log_y + 6))
    K_COL = {'takeoff': (140, 220, 255), 'depart': (140, 220, 255),
             'capture': (255, 150, 130), 'jump': (190, 200, 220),
             'fly': (190, 200, 220), 'done': (150, 240, 170),
             'progress': (150, 240, 170), 'win': (255, 230, 120),
             'join': (170, 200, 255), 'leave': (170, 176, 190),
             'start': (255, 255, 255), 'waste': (150, 158, 176),
                         'combo': (255, 190, 90), 'items': (170, 230, 255),
                         'guard': (120, 235, 255),
                 'info': (200, 206, 224)}
    lg = getattr(ui, 'log', None) or []
    fs, row_lh = 12, 18
    area_top = log_y + 26
    area_bottom = log_y + log_h - 6
    max_rows = max(1, (area_bottom - area_top) // row_lh)
    rows_txt = lg[-max_rows:] if len(lg) > max_rows else lg
    yy = area_top
    for _t, k, txt in rows_txt:
        if yy + row_lh > area_bottom + 2:
            break
        col = K_COL.get(k, K_COL['info'])
        # 播报超宽就折两行 —— 单行截断会把队名/人名这类关键信息切掉，
        # 而这正是老师扫播报时最想看到的部分。
        lines = _wrap_text(fonts, txt, fs, col, w - 14)
        for j, line in enumerate(lines):
            if yy + row_lh > area_bottom + 2:
                break
            screen.blit(fonts.render(line, fs, col), (x + 8, yy))
            yy += row_lh


def _fc_teacher_ui_hook():
    """幂等地包装 TeacherUI.draw（server_ui 一导入就挂上）。

    调用时机：common 加载时一次 + ServerCore.tick 每帧一次。
    tick 里调用是必要的 —— `from server_ui import TeacherUI` 发生在
    run_server 内部（common 早已加载完），此时模块还不存在。
    每帧只在 sys.modules 里查一次 dict，代价可忽略；挂上后立起标记不再查。
    """
    if getattr(sys.modules.get('__main__'), '_fc_teacher_ui_patched', False):
        return True
    su = sys.modules.get('server_ui')
    if su is None:
        return False
    TUI = getattr(su, 'TeacherUI', None)
    if TUI is None:
        return False
    if getattr(TUI, '_fc_ladder_patched', False):
        m = sys.modules.get('__main__')
        if m is not None:
            m._fc_teacher_ui_patched = True
        return True
    _orig_draw = TUI.draw
    _orig_planes = getattr(TUI, '_draw_planes', None)
    if callable(_orig_planes):
        def draw_planes(self, screen):
            _orig_planes(self, screen)
            if self.core.phase != 'play':
                return
            try:
                import pygame
                from types import SimpleNamespace
                from boardview import b2s
                now = self._fc_fx_now
                ex = {}
                planes = {}
                for pid, p in self.core.players.items():
                    planes[pid] = p.plane
                    fx = getattr(self.core, '_fc_fx', {}).get(pid)
                    item = _fx_wire(self.core, pid, fx)
                    attacker = self.core.players.get(getattr(self.core, '_fc_kill_by', {}).get(pid))
                    if attacker is not None:
                        item['kb'] = attacker.name
                    ex[pid] = item
                app = SimpleNamespace(planes=planes, _fx_local={})
                _read_fx_state(ex, now, app._fx_local)
                old_clip = screen.get_clip()
                screen.set_clip(old_clip.clip(pygame.Rect(BOARD_X, BOARD_Y, BOARD_SIZE, BOARD_SIZE)))
                try:
                    _draw_fx(screen, self.fonts, app, now, b2s)
                finally:
                    screen.set_clip(old_clip)
            except Exception:
                pass
        TUI._draw_planes = draw_planes

    def draw(self, screen, board, now):
        self._fc_fx_now = now
        _orig_draw(self, screen, board, now)
        try:
            _draw_teacher_ladder(self, screen, now)
        except Exception:
            # 天梯榜是增量装饰，任何异常都不能影响教师端主画面
            pass
        # v9.9 结算 MVP 动画：对局结束后在棋盘区全屏播 ~8 秒（投屏用），与学生端同步同一画面
        try:
            w = getattr(self.core, 'winner', None)
            mvp = w.get('mvp') if isinstance(w, dict) else None
            if mvp and getattr(self.core, 'phase', '') == 'over':
                key = (w.get('team'), mvp.get('i'), w.get('elapsed'))
                if getattr(self, '_fc_mvp_key', None) != key:
                    self._fc_mvp_key = key
                    self._fc_mvp_t0 = now
                area = screen.get_rect()
                _draw_mvp(screen, self.fonts, mvp, now - float(self._fc_mvp_t0),
                          (0, 0, area.w, area.h), mine_pid=None)
        except Exception:
            pass

    TUI.draw = draw
    TUI._fc_ladder_patched = True
    m = sys.modules.get('__main__')
    if m is not None:
        m._fc_teacher_ui_patched = True
    return True


# ============================ 入口 ============================
# Combo 钩子在模块导入期就装好：它只包 TypingTracker.feed（纯增量），
# 不依赖 __main__ / ClientApp，早装晚装都一样，早装更稳（客户端/服务端/测试
# 三条路径都能生效，不会因为 _patch_client_ui 未触发而失效）。
try:
    _install_combo_hook(None)
except Exception:
    pass

_orig_run_guarded = run_guarded


def run_guarded(fn, *args, **kwargs):
    """补丁入口：启动时对 __main__ 注入全部修复，再走原护栏。"""
    try:
        main = sys.modules.get('__main__')
        if main is not None:
            _patch_server_broadcast(main)
            _patch_client_scan(main)
            _patch_server_rules(main)
            _patch_client_ui(main)
    except Exception:
        import traceback
        traceback.print_exc()
    return _orig_run_guarded(fn, *args, **kwargs)
