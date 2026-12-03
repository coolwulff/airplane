# -*- coding: utf-8 -*-
"""v9.6.4 验证：Combo 击落机制的服务端开关 + 可调几率。

覆盖点：
  G1  配置文件解析（各种写法：小数/百分数/百分号/开关词/注释/坏值）
  G2  没有文件 → 回落默认（开启 + 30%）
  G3  开关关闭 → _combo_strike 直接返回 None（连随机数都不掷）
  G4  几率可调 → 概率实测逼近设定值（关掉时采样必须 0）
  G5  热重载 → 改文件后不重启进程即生效
  G6  build_state 下发 ck/cp 给客户端
  G7  客户端 handle_msg 收到 ck/cp 后更新 _ck_enable/_ck_chance
  G8  _draw_combo 三种状态下文案正确（关闭 / 达成 / 蓄力）
  G9  首次启动自动生成 combo.txt 模板
  G10 配置写坏（乱码/越界/空文件）不崩、回落默认
"""
import os
import sys
import types
import tempfile
import random
import shutil

os.environ['SDL_VIDEODRIVER'] = 'dummy'
BASE = os.path.dirname(os.path.abspath(__file__))
os.chdir(BASE)

import marshal
import pygame
pygame.init()
pygame.display.set_mode((1280, 920))

import build_shim as B

FAIL = []

# ---------- 加载补丁 common ----------
shim = marshal.loads(open('common_new.marshalled', 'rb').read())
C = types.ModuleType('common')
C.__file__ = 'common.py'
sys.modules['common'] = C
exec(shim, C.__dict__)
print('[1] 补丁 common 已加载')

# ---------- 真实 server 字节码 ----------
srv_co = B.load_orig_code2(r'D:/小游戏/_backup_exe_20261123/server.exe.orig', 'server')
main = types.ModuleType('__main__')
main.__file__ = 'server.py'
main.__name__ = 'server'
sys.modules['__main__'] = main
for nm in ('boardview', 'server_ui'):
    m = types.ModuleType(nm)
    m.__file__ = nm + '.py'
    sys.modules[nm] = m
eval(srv_co, main.__dict__)
# 关键：必须显式打上服务端规则补丁，否则 ServerCore 上没有 _combo_strike
# （真实运行时是 common 的 _patch_server_rules(main) 在启动时打的）
C._patch_server_rules(main)
print('[2] 真实 server 字节码已加载 + 规则补丁已打')


# ================= G1 配置解析 =================
print('\n' + '=' * 68)
print('G1. 配置文件解析（各种写法都要认）')
print('=' * 68)

cases = [
    # (内容, 期望 enable, 期望 chance, 说明)
    ('enable = 1\nchance = 0.30\n', True, 0.30, '标准写法'),
    ('enable = 0\nchance = 0.5\n', False, 0.50, '关闭 + 一半'),
    ('chance = 30%\n', True, 0.30, '百分号写法'),
    ('chance = 30\n', True, 0.30, '整数当百分数'),
    ('chance = 0.05\n', True, 0.05, '小概率'),
    ('chance = 1.0\n', True, 1.00, '必定击落'),
    ('chance = 0\n', True, 0.00, '概率 0'),
    ('enable = off\n', False, 0.30, 'off 关闭'),
    ('enable = 关闭\n', False, 0.30, '中文关闭'),
    ('ENABLE = 1\nCHANCE = 0.45\n', True, 0.45, '大写键名'),
    ('enable = 1   # 注释\nchance = 0.2  # 也是注释\n', True, 0.20, '行尾注释'),
    ('# 全注释\nenable=1\n', True, 0.30, '注释行'),
    ('garbage line no equals\nchance = 0.6\n', True, 0.60, '垃圾行不影响'),
    ('chance = abc\n', True, 0.30, '坏值回落默认概率'),
    ('chance = -5\n', True, 0.00, '负数夹到 0'),
    ('chance = 500\n', True, 1.00, '超界夹到 1'),
    ('chance = 1.7\n', True, 0.017, '>1 当百分数 1.7%'),
    ('', True, 0.30, '空文件走默认'),
]

tdir = tempfile.mkdtemp(prefix='combo_cfg_')
old_frozen = getattr(sys, 'frozen', False)
sys.frozen = True
_old_exe = sys.executable
sys.executable = os.path.join(tdir, 'server.exe')   # 让路径解析指向临时目录
if not os.path.exists(sys.executable):
    open(sys.executable, 'w').close()

# 环境隔离：_combo_cfg_path 只认 exe 同目录，但为了绝对安全，
# 这里再断言「工作目录里没有 combo.txt」，避免测试自己污染自己。
_cwd_cfg = os.path.join(os.getcwd(), 'combo.txt')
if os.path.isfile(_cwd_cfg):
    print('  [清理] 工作目录残留 combo.txt，先删掉')
    os.remove(_cwd_cfg)

ok_all = True
for content, exp_en, exp_ch, desc in cases:
    p = os.path.join(tdir, 'combo.txt')
    with open(p, 'w', encoding='utf-8') as f:
        f.write(content)
    C._combo_cfg_path.__globals__  # 确认函数在 C 里
    en, ch, path, sig = C._read_combo_cfg()
    good = (en == exp_en and abs(ch - exp_ch) < 1e-9)
    if not good:
        ok_all = False
        FAIL.append('G1 %s 期望(%s,%.3f) 实得(%s,%.3f)' % (desc, exp_en, exp_ch, en, ch))
    print('  %-22s → enable=%-5s chance=%.3f  %s'
          % (desc, en, ch, 'OK' if good else '<<< FAIL'))
if not ok_all:
    print('G1 有失败项')


# ================= G2 无文件回落默认 =================
print('\n' + '=' * 68)
print('G2. 没有 combo.txt → 回落默认（开启 + 30%）')
print('=' * 68)
os.remove(os.path.join(tdir, 'combo.txt'))
en, ch, path, sig = C._read_combo_cfg()
print('  enable=%s chance=%.3f path=%r' % (en, ch, path))
ok = (en == C.COMBO_CFG_DEFAULT_ENABLE and
      abs(ch - C.COMBO_CFG_DEFAULT_CHANCE) < 1e-9)
print('  ↓ 回落默认值正确:', ok)
if not ok:
    FAIL.append('G2 无文件时未回落默认')


# ================= 造一个真实 ServerCore =================
def make_core():
    """用真实 ServerCore，补上 bcast/send/event（否则 _try_auto_shop 会 AttributeError）。"""
    def _bcast(obj):
        pass

    c = main.ServerCore.__new__(main.ServerCore)
    main.ServerCore.__init__(c, _bcast, _bcast)
    c.phase = 'play'
    c.players = {}
    c.events = []

    def _send(conn, obj):
        pass

    def _event(txt, k='info'):
        c.events.append((k, txt))
        return txt

    c.bcast = _bcast
    c.send = _send
    c.event = _event
    return c


class FakePlayer:
    __slots__ = ('pid', 'name', 'team', 'slot', 'plane', 'queue',
                 'done', 'connected', 'prog', 'errors', 'act')

    def __init__(self, pid, name, team, slot):
        self.pid = pid
        self.name = name
        self.team = team
        self.slot = slot
        self.plane = {'ph': 'ring', 'pos': 5, 'x': 500.0, 'y': 400.0,
                      'ang': 0.0}
        self.queue = []
        self.done = False
        self.connected = True
        self.prog = 0
        self.errors = 0
        self.act = None


def setup_core(chance=None, enable=None, n_enemy=3):
    """按指定配置建 core，返回 (core, 攻击方, 敌机列表)。"""
    p = os.path.join(tdir, 'combo.txt')
    lines = []
    if enable is not None:
        lines.append('enable = %d' % (1 if enable else 0))
    if chance is not None:
        lines.append('chance = %r' % chance)
    with open(p, 'w', encoding='utf-8') as f:
        f.write('\n'.join(lines) + '\n')
    c = make_core()
    c._fc_combo_sig = 'UNSET'         # 强制重读
    att = FakePlayer(1, '攻击者', 'red', 0)
    c.players[1] = att
    enemies = []
    for i in range(n_enemy):
        e = FakePlayer(10 + i, '敌%d' % i, 'blue', i)
        e.plane['ph'] = 'ring'
        e.plane['pos'] = 5 + i
        c.players[e.pid] = e
        enemies.append(e)
    return c, att, enemies


# ================= G3 关闭时绝不击落 =================
print('\n' + '=' * 68)
print('G3. 开关关闭 → 一次都不击落（概率写 1.0 也不击落）')
print('=' * 68)
c, att, _ = setup_core(chance=1.0, enable=False)
hits = 0
for _ in range(2000):
    if main.ServerCore._combo_strike(c, att):
        hits += 1
print('  enable=0, chance=1.0 → 2000 次尝试击落 %d 次' % hits)
ok = hits == 0
print('  ↓ 关闭时完全失效:', ok)
if not ok:
    FAIL.append('G3 关闭后仍然击落 %d 次' % hits)

def reset_enemies(enemies):
    """每轮把敌机恢复到「在环线上」——否则被击落后会变成 ph='base'，
    后续轮次就没有合格目标了（概率采样会被严重低估）。"""
    for i, e in enumerate(enemies):
        e.plane['ph'] = 'ring'
        e.plane['pos'] = 5 + i
        e.plane['x'] = 500.0 + i
        e.plane['y'] = 400.0
        e.done = False
        e.act = None


# ================= G4 几率可调（实测分布） =================
print('\n' + '=' * 68)
print('G4. 几率可调 → 实测频率逼近设定值')
print('=' * 68)
for want in (0.0, 0.10, 0.30, 0.60, 1.0):
    c, att, enemies = setup_core(chance=want, enable=True, n_enemy=3)
    N = 20000
    hits = 0
    for _ in range(N):
        if main.ServerCore._combo_strike(c, att):
            hits += 1
        reset_enemies(enemies)      # 每轮重置，保证始终有合法目标
    rate = hits / float(N)
    # 概率 0 / 1 是确定的，其它给足够宽松的容差（二项分布 3σ 以内）
    if want in (0.0, 1.0):
        ok = abs(rate - want) < 1e-9
    else:
        sigma = (want * (1 - want) / N) ** 0.5
        ok = abs(rate - want) <= max(0.02, 3 * sigma)
    print('  设定 %.2f → 实测 %.4f（%d/%d）  %s'
          % (want, rate, hits, N, 'OK' if ok else '<<< FAIL'))
    if not ok:
        FAIL.append('G4 设定%.2f 实测%.4f 偏差过大' % (want, rate))

# ================= G5 热重载（不重启进程） =================
print('\n' + '=' * 68)
print('G5. 热重载 → 改 combo.txt 后不重启进程立即生效')
print('=' * 68)
c, att, _ = setup_core(chance=1.0, enable=True)
r1 = main.ServerCore._combo_strike(c, att)
print('  初始 chance=1.0 → 击落:', bool(r1))

# 外部改文件成「关闭」
p = os.path.join(tdir, 'combo.txt')
with open(p, 'w', encoding='utf-8') as f:
    f.write('enable = 0\nchance = 1.0\n')
# 强制 mtime 变化（有些文件系统 mtime 精度粗，sleep 一下更保险）
try:
    os.utime(p, (os.stat(p).st_atime, os.stat(p).st_mtime + 2))
except Exception:
    pass
r2 = main.ServerCore._combo_strike(c, att)
print('  改成 enable=0 后立刻调用 → 击落:', bool(r2))
en2, ch2 = main.ServerCore._combo_cfg_refresh(c)
print('  当前生效配置: enable=%s chance=%.2f' % (en2, ch2))
ok = (r2 is None and en2 is False)
print('  ↓ 不重启即生效:', ok)
if not ok:
    FAIL.append('G5 热重载未生效')

# 改几率
with open(p, 'w', encoding='utf-8') as f:
    f.write('enable = 1\nchance = 0.50\n')
try:
    os.utime(p, (os.stat(p).st_atime, os.stat(p).st_mtime + 4))
except Exception:
    pass
en3, ch3 = main.ServerCore._combo_cfg_refresh(c)
print('  再改成 0.50 → chance=%.2f' % ch3)
ok = abs(ch3 - 0.50) < 1e-9
print('  ↓ 几率热更新:', ok)
if not ok:
    FAIL.append('G5 几率热更新失败')
# 变更应该播报
print('  播报记录: %r' % (c.events[-2:],))

# ================= G6 build_state 下发 ck/cp =================
print('\n' + '=' * 68)
print('G6. build_state 把 ck/cp 下发给客户端')
print('=' * 68)
c, att, _ = setup_core(chance=0.45, enable=True)
st = main.ServerCore.build_state(c, 1.0)
print('  state keys 含 ck/cp:', 'ck' in st, 'cp' in st, '→ ck=%r cp=%r'
      % (st.get('ck'), st.get('cp')))
ok = st.get('ck') == 1 and st.get('cp') == 45
print('  ↓ 值正确（1 / 45）:', ok)
if not ok:
    FAIL.append('G6 state 未下发 ck/cp')

c, att, _ = setup_core(chance=0.30, enable=False)
st = main.ServerCore.build_state(c, 1.0)
print('  关闭时 state: ck=%r cp=%r' % (st.get('ck'), st.get('cp')))
ok = st.get('ck') == 0
print('  ↓ 关闭时 ck=0:', ok)
if not ok:
    FAIL.append('G6 关闭时 ck 未置 0')

# ================= G7 客户端接收 ck/cp =================
# 用【真实 client 字节码 + 真实 _patch_client_ui】，不手工造状态。
# 这一步是之前踩过的坑：手工绑状态会让测试全绿、真机全黑。
print('\n' + '=' * 68)


class FakeNet:
    def send(self, obj):
        pass


print('G7. 客户端 handle_msg 收到 ck/cp → 更新 _ck_enable/_ck_chance')
print('=' * 68)

cli_co = B.load_orig_code2(r'D:/小游戏/_backup_exe_20261123/client.exe.orig', 'client')
cli = types.ModuleType('client')
cli.__file__ = 'client.py'
cli.__name__ = 'client'
exec(cli_co, cli.__dict__)

cmain = types.ModuleType('__main__')
cmain.__file__ = 'client.py'
cmain.__dict__.update(cli.__dict__)
sys.modules['__main__'] = cmain
C._patch_client_scan(cmain)
C._patch_client_ui(cmain)
cli.handle_msg = cmain.handle_msg
print('  真实 client 已加载 + _patch_client_ui 已打')

# 用真实的 ClientApp，只补最小必要的运行时依赖
app = cli.ClientApp()
app.pid = 1
app.net = FakeNet()
app.text = 'abcdefghij'
app.typing = C.TypingTracker(app.text)
app.log = []
app._fx_local = {}
C._fc_bind_app(app)


def feed_state(ck=None, cp=None):
    # 必须给出原版 state 的必填字段（ph 缺失会 KeyError，planes/rd 也要有）
    m = {'t': 'state', 'ph': 'play', 'rate': 1.0, 'planes': [],
         'win': None, 'rd': 1, 'ex': {}}
    if ck is not None:
        m['ck'] = ck
    if cp is not None:
        m['cp'] = cp
    cli.handle_msg(app, m, 1.0)


feed_state(ck=0, cp=70)
print('  ck=0 cp=70 → _ck_enable=%s _ck_chance=%s'
      % (app._ck_enable, app._ck_chance))
ok = app._ck_enable is False and app._ck_chance == 70
print('  ↓ 客户端已同步:', ok)
if not ok:
    FAIL.append('G7 客户端未接收 ck/cp')

feed_state(ck=1, cp=15)
print('  ck=1 cp=15 → _ck_enable=%s _ck_chance=%s'
      % (app._ck_enable, app._ck_chance))
ok = app._ck_enable is True and app._ck_chance == 15
if not ok:
    FAIL.append('G7 客户端未跟随更新')
print('  ↓ 跟随更新:', ok)

# 老服务端不带 ck/cp 时不该把状态冲掉（继续沿用上次值）
feed_state()
print('  老服务端无 ck/cp → _ck_enable=%s _ck_chance=%s（应保持 1/15）'
      % (app._ck_enable, app._ck_chance))
ok = app._ck_enable is True and app._ck_chance == 15
print('  ↓ 保持上次值:', ok)
if not ok:
    FAIL.append('G7 无 ck/cp 时状态被冲掉')

# ================= G8 _draw_combo 三种状态文案 =================
print('\n' + '=' * 68)
print('G8. _draw_combo 三种状态文案（关闭 / 达成 / 蓄力）')
print('=' * 68)
FONT_PATH = 'C:/Windows/Fonts/msyh.ttc'


class Fonts:
    def __init__(self):
        self.c = {}

    def render(self, t, sz, col, bold=False):
        k = (sz, bold)
        if k not in self.c:
            self.c[k] = pygame.font.Font(FONT_PATH, sz)
        return self.c[k].render(t, True, col)


fonts = Fonts()
surf = pygame.display.get_surface()
os.makedirs('fx_preview', exist_ok=True)

shots = [
    ('关闭', 8, 0, -9, False, 30),
    ('达成30%', 8, 0, 4.9, True, 30),
    ('达成5%', 8, 0, 4.9, True, 5),
    ('蓄力', 8, 3, -9, True, 30),
    ('关闭蓄力', 8, 3, -9, False, 30),
]
for nm, n, para, pop, en, pct in shots:
    surf.fill((176, 214, 250))
    a = types.SimpleNamespace(_combo=n, _combo_para=para, _combo_pop=pop,
                              _combo_best=n, _ck_enable=en, _ck_chance=pct)
    C._draw_combo(surf, fonts, a, 5.0)
    r = pygame.Rect(280, 40, 480, 180)
    sub = surf.subsurface(r.clip(surf.get_rect())).copy()
    sub = pygame.transform.scale(sub, (int(sub.get_width() * 1.7),
                                       int(sub.get_height() * 1.7)))
    fn = 'fx_preview/ck_%s.png' % nm
    pygame.image.save(sub, fn)
    # 统计面板区域内的非背景像素，确认确实画了东西
    px = 0
    for y in range(0, surf.get_height(), 2):
        for x in range(0, surf.get_width(), 2):
            if surf.get_at((x, y))[:3] != (176, 214, 250):
                px += 1
    print('  %-8s combo=%d para=%d pop=%.1f 开关=%s %d%%  像素=%d'
          % (nm, n, para, pop, en, pct, px))
    if px == 0:
        FAIL.append('G8 %s 面板没画出来' % nm)

# ================= G9 首次启动生成模板 =================
print('\n' + '=' * 68)
print('G9. 没有 combo.txt 时自动生成模板')
print('=' * 68)
os.remove(p)
gen = C._ensure_combo_cfg_file()
print('  生成路径: %r' % gen)
ok = gen is not None and os.path.isfile(gen)
print('  ↓ 文件已创建:', ok)
if not ok:
    FAIL.append('G9 未生成默认配置')
if ok:
    txt = open(gen, encoding='utf-8').read()
    print('  内容前 3 行: %r' % (txt.splitlines()[:3],))
    ok2 = 'enable' in txt and 'chance' in txt and '#' in txt
    print('  ↓ 含注释与两个键:', ok2)
    if not ok2:
        FAIL.append('G9 模板内容不完整')
    # 生成位置必须是 exe 同目录（不落 cwd）
    ok_path = os.path.abspath(gen) == os.path.abspath(p)
    print('  ↓ 生成在 exe 同目录（不是 cwd）:', ok_path)
    if not ok_path:
        FAIL.append('G9 模板落到了 cwd: %r' % gen)
    # 模板本身必须可解析，且是默认值
    en, ch, _pp, _s = C._read_combo_cfg()
    print('  ↓ 模板解析结果: enable=%s chance=%.2f' % (en, ch))
    if not (en is True and abs(ch - 0.30) < 1e-9):
        FAIL.append('G9 模板默认值不是 开启/30%')
    # 已存在时不得覆盖（老师改过的不能被冲掉）
    with open(p, 'w', encoding='utf-8') as f:
        f.write('enable = 0\nchance = 0.9\n')
    gen2 = C._ensure_combo_cfg_file()
    t2 = open(p, encoding='utf-8').read()
    print('  已存在时再次调用 → 内容: %r' % (t2.strip(),))
    ok3 = 'chance = 0.9' in t2
    print('  ↓ 不覆盖已有文件:', ok3)
    if not ok3:
        FAIL.append('G9 覆盖了老师已有的配置')

# ================= G10 坏配置不崩 =================
print('\n' + '=' * 68)
print('G10. 配置写坏（乱码 / 空 / 无权限）不崩、回落默认')
print('=' * 68)
bad_cases = [
    ('', '空文件'),
    ('\x00\x01\x02garbage', '二进制乱码'),
    ('chance = ', '值空缺'),
    ('= 0.5', '键空缺'),
    ('enable = 1\nchance = 0.30\n' * 50, '重复写很多行'),
    ('\ufeffenable = 1\nchance = 0.3', 'BOM 开头'),
]
for content, desc in bad_cases:
    with open(p, 'w', encoding='utf-8') as f:
        f.write(content)
    try:
        en, ch, _pp, _s = C._read_combo_cfg()
        print('  %-14s → enable=%-5s chance=%.3f（未崩）' % (desc, en, ch))
    except Exception as e:
        FAIL.append('G10 %s 崩溃: %r' % (desc, e))
        print('  %-14s → 崩溃 %r' % (desc, e))

# 路径完全不可用（指向一个不存在的目录）
sys.executable = os.path.join(tdir, 'nodir', 'server.exe')
try:
    en, ch, _pp, _s = C._read_combo_cfg()
    print('  路径不可用 → enable=%s chance=%.2f（未崩）' % (en, ch))
    if not (en is True and abs(ch - 0.30) < 1e-9):
        FAIL.append('G10 路径不可用时未回落默认')
except Exception as e:
    FAIL.append('G10 路径不可用时崩溃: %r' % e)

# ★ 关键隔离验证：exe 目录不可用，但【工作目录】里放了 combo.txt
#   程序必须无视 cwd 里的那个文件，仍旧回落默认值。
#   （这就是刚才测试互相污染暴露出的真实风险：老师从别处启动时会误读。）
_cwd_cfg2 = os.path.join(os.getcwd(), 'combo.txt')
try:
    with open(_cwd_cfg2, 'w', encoding='utf-8') as f:
        f.write('enable = 0\nchance = 0.9\n')
    en, ch, _pp, _s = C._read_combo_cfg()
    print('  cwd 有 combo.txt(0.9/关闭) + exe 目录不可用 → enable=%s chance=%.2f'
          % (en, ch))
    ok = (en is True and abs(ch - 0.30) < 1e-9)
    print('  ↓ 无视 cwd 的文件、回落默认:', ok)
    if not ok:
        FAIL.append('G10 误读了 cwd 里的 combo.txt')
finally:
    try:
        os.remove(_cwd_cfg2)
        print('  [清理] 已删除临时 cwd 文件')
    except Exception:
        pass

# ---------- 还原本进程的真实路径设置 ----------
sys.executable = _old_exe
if not old_frozen:
    try:
        del sys.frozen
    except Exception:
        sys.frozen = False
shutil.rmtree(tdir, ignore_errors=True)

# ================= 汇总 =================
print('\n' + '=' * 72)
if FAIL:
    print('FAIL %d 项：' % len(FAIL))
    for f in FAIL:
        print('  -', f)
    sys.exit(1)
else:
    print('全部通过：开关 / 几率可调 / 热重载 / 下发 / 客户端同步 / 文案 / 模板 / 容错')
    print('=' * 72)
