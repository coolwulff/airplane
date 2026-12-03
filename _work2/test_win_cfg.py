# -*- coding: utf-8 -*-
"""v9.10 获胜门槛可调（win.txt）专项测试。必须用 Python 3.7 运行。"""
import os, sys, types, marshal, random, shutil, tempfile
os.environ['SDL_VIDEODRIVER'] = 'dummy'
BASE = r'D:/小游戏/_work2'; os.chdir(BASE); sys.path.insert(0, BASE)
import build_shim as B
shim = marshal.loads(open('common_new.marshalled', 'rb').read())
C = types.ModuleType('common'); C.__file__ = 'common.py'; sys.modules['common'] = C; exec(shim, C.__dict__)

FAIL = []
def ck(tag, cond, extra=''):
    print('  %-56s %s %s' % (tag, 'PASS' if cond else 'FAIL', extra))
    if not cond: FAIL.append(tag)

print('W1 need 值解析（固定人数 / 比例 / 关键字）')
cases = [
    ('3', ('fixed', 3)), ('3 人', ('fixed', 3)), ('  3  ', ('fixed', 3)),
    ('50%', ('ratio', 0.5)), ('50 %', ('ratio', 0.5)), ('0.5', ('ratio', 0.5)),
    ('half', ('ratio', 0.5)), ('一半', ('ratio', 0.5)), ('all', ('ratio', 1.0)),
    ('全员', ('ratio', 1.0)), ('100%', ('ratio', 1.0)),
    ('2', ('fixed', 2)), ('20', ('fixed', 20)), ('99', ('fixed', 20)),
    ('0', None), ('-1', None), ('abc', None), ('', None), (None, None),
]
for raw, want in cases:
    got = C._parse_win_need(raw)
    ck('解析 %r -> %r' % (raw, want), got == want, 'got=%r' % (got,))

print('W2 门槛计算 win_need_for')
ck('W2.1 4人队 50% -> 2', C.win_need_for(4, 'ratio', 0.5) == 2)
ck('W2.2 5人队 50% -> 3（向上取整）', C.win_need_for(5, 'ratio', 0.5) == 3)
ck('W2.3 1人队 -> 1', C.win_need_for(1, 'ratio', 0.5) == 1)
ck('W2.4 0人队 -> 1', C.win_need_for(0, 'ratio', 0.5) == 1)
ck('W2.5 固定 2：4人队 -> 2', C.win_need_for(4, 'fixed', 2) == 2)
ck('W2.6 固定 2：1人队 -> 1（不能超过队人数）', C.win_need_for(1, 'fixed', 2) == 1)
ck('W2.7 固定 3：12人队 -> 3', C.win_need_for(12, 'fixed', 3) == 3)
ck('W2.8 全员：4人队 -> 4', C.win_need_for(4, 'ratio', 1.0) == 4)
ck('W2.9 默认（不传）= 一半', C.win_need_for(4) == 2 and C.win_need_for(6) == 3)
ck('W2.10 比例 0.34：9人队 -> 4', C.win_need_for(9, 'ratio', 0.34) == 4)

print('W3 win.txt 读取 / 热生效 / 容错')
TMP = tempfile.mkdtemp()
WINP = os.path.join(TMP, 'win.txt')
def write_win(text):
    with open(WINP, 'w', encoding='utf-8') as f: f.write(text)
# 让 _win_cfg_path 指向临时目录
orig_path = C._win_cfg_path
C._win_cfg_path = lambda: WINP if os.path.isfile(WINP) else None
try:
    write_win('# 注释\nneed = 3\n')
    mode, value, p, sig = C._read_win_cfg()
    ck('W3.1 读到 need=3 -> fixed 3', (mode, value) == ('fixed', 3), '%r %r' % (mode, value))
    write_win('need = 50%\n')
    mode2, value2, _, _ = C._read_win_cfg()
    ck('W3.2 改成 50% 立刻生效', (mode2, value2) == ('ratio', 0.5), '%r %r' % (mode2, value2))
    write_win('garbage!!!\n')
    mode3, value3, _, _ = C._read_win_cfg()
    ck('W3.3 乱码内容回落「一半」', (mode3, value3) == ('ratio', 0.5), '%r %r' % (mode3, value3))
    write_win('need = 2\n')
    mode4, _, _, _ = C._read_win_cfg()
    ck('W3.4 键名/注释/多余行都容忍', mode4 == 'fixed')
    write_win('need = 3 ; 行尾分号注释\n')
    mode5, value5, _, _ = C._read_win_cfg()
    ck('W3.5 分号注释被忽略', (mode5, value5) == ('fixed', 3), '%r %r' % (mode5, value5))
    os.remove(WINP)
    mode6, value6, _, _ = C._read_win_cfg()
    ck('W3.6 文件消失回落「一半」', (mode6, value6) == ('ratio', 0.5), '%r %r' % (mode6, value6))
finally:
    C._win_cfg_path = orig_path
    shutil.rmtree(TMP, ignore_errors=True)

print('W4 服务端判定与下发用同一门槛')
co = B.load_orig_code2(r'D:/小游戏/_backup_exe_20261123/server.exe.orig', 'server')
srv = types.ModuleType('server'); srv.__file__ = 'server.py'; sys.modules['server'] = srv; exec(co, srv.__dict__)
main = types.ModuleType('__main__'); main.__file__ = 'server.py'; main.__dict__.update(srv.__dict__); sys.modules['__main__'] = main
C._patch_server_rules(main); srv.ServerCore = main.ServerCore
TMP2 = tempfile.mkdtemp(); WINP2 = os.path.join(TMP2, 'win.txt')
with open(WINP2, 'w', encoding='utf-8') as f: f.write('need = 3\n')
orig_path2 = C._win_cfg_path
C._win_cfg_path = lambda: WINP2
try:
    core = srv.ServerCore(lambda *a: None, lambda *a: None, rng=random.Random(3))
    core.phase = 'play'; core.players = {}; core.start_s = 0.0
    core._fc_win_mode = 'fixed'; core._fc_win_value = 3; core._fc_win_sig = 'X'
    core._fc_win_path = WINP2
    ps = []
    for i in range(6):
        p = srv.Player(i + 1, 'P%d' % (i + 1), 'red', i); p.connected = True; core.players[i + 1] = p; ps.append(p)
    # 6 人队，固定 3 人门槛：2 人到达不赢
    ps[0].done = True; ps[1].done = True
    core._check_win(10.0)
    ck('W4.1 6人队固定门槛3：2人到达不获胜', core.phase == 'play', core.phase)
    ps[2].done = True
    core._check_win(11.0)
    ck('W4.2 第3人到达即获胜', core.phase == 'over', core.phase)
    ck('W4.3 winner.need=3', core.winner.get('need') == 3, repr(core.winner.get('need')))
    st = core.build_state(11.0)
    ck('W4.4 state 下发每队门槛 need', st.get('need', {}).get('red') == 3, repr(st.get('need')))
    ck('W4.5 state 带门槛模式 wm/wv', st.get('wm') == 'fixed' and st.get('wv') == 3, '%r %r' % (st.get('wm'), st.get('wv')))
    # 改成比例后热生效（6 人队一半 = 3，与固定 3 相同；这里用 30% → 门槛 2 才能区分）
    with open(WINP2, 'w', encoding='utf-8') as f: f.write('need = 30%\n')
    core._win_cfg_refresh(force=True)
    st2 = core.build_state(11.0)
    ck('W4.6 改 win.txt 为 30% → 6人队门槛 2', st2.get('need', {}).get('red') == 2, repr(st2.get('need')))
    core.phase = 'play'
    with open(WINP2, 'w', encoding='utf-8') as f: f.write('need = 2\n')
    core._win_cfg_refresh(force=True)
    st3 = core.build_state(11.0)
    ck('W4.7 改成固定 2 立即生效', st3.get('need', {}).get('red') == 2, repr(st3.get('need')))
    ck('W4.8 wm/wv 跟随配置', st3.get('wm') == 'fixed' and st3.get('wv') == 2, '%r %r' % (st3.get('wm'), st3.get('wv')))
finally:
    C._win_cfg_path = orig_path2
    shutil.rmtree(TMP2, ignore_errors=True)

print('W4b ★回归：固定门槛3，4人队（一半=2，能与回落区分）——第2人不胜、第3人立刻胜')
TMP3 = tempfile.mkdtemp(); WINP3 = os.path.join(TMP3, 'win.txt')
with open(WINP3, 'w', encoding='utf-8') as f: f.write('need = 3\n')
C._win_cfg_path = lambda: WINP3
try:
    core = srv.ServerCore(lambda *a: None, lambda *a: None, rng=random.Random(9))
    core.phase = 'play'; core.players = {}; core.start_s = 0.0
    core._win_cfg_refresh(force=True)
    ck('W4b.0 配置确实是 fixed 3（不是回落一半）',
       (core._fc_win_mode, core._fc_win_value) == ('fixed', 3),
       repr((core._fc_win_mode, core._fc_win_value)))
    ps = []
    for i in range(4):                      # 4 人绿队：一半=2，固定=3 → 必须 3 人才胜
        p = srv.Player(i + 1, '绿%d' % (i + 1), 'green', i)
        p.connected = True; core.players[i + 1] = p; ps.append(p)
    ck('W4b.1 need=3（4人队按固定值，不按一半）',
       C.win_need_for(4, core._fc_win_mode, core._fc_win_value) == 3)

    # 第 1、2 人到达：不能获胜（修复前这里会因 NameError 回落一半=2 而误判胜）
    for i, p in enumerate(ps[:2], 1):
        p.done = True; p.plane['ph'] = 'done'; p.plane['pos'] = C.POS_DONE
        core._check_win(20.0 + i)
    ck('W4b.2 第2人到达仍在进行中', core.phase == 'play', core.phase)
    ck('W4b.3 尚未生成 winner', core.winner is None, repr(core.winner))

    # 第 3 人到达：必须立刻获胜（用户现象正是这里不结算）
    ps[2].done = True; ps[2].plane['ph'] = 'done'; ps[2].plane['pos'] = C.POS_DONE
    core._check_win(24.0)
    ck('W4b.4 第3人到达立刻 phase=over', core.phase == 'over', core.phase)
    ck('W4b.5 winner.need=3 且胜队是 green',
       core.winner and core.winner.get('need') == 3 and core.winner.get('team') == 'green',
       repr(core.winner))
    # 真实到达路径 _apply_seg_end（v9.8+ 的判胜入口）也要按固定门槛
    core2 = srv.ServerCore(lambda *a: None, lambda *a: None, rng=random.Random(9))
    core2.phase = 'play'; core2.players = {}; core2.start_s = 0.0
    core2._win_cfg_refresh(force=True)
    ps2 = []
    for i in range(4):
        p = srv.Player(i + 1, '绿%d' % (i + 1), 'green', i)
        p.connected = True; core2.players[i + 1] = p; ps2.append(p)
    for i, p in enumerate(ps2, 1):
        p.act = {'i': 0, 'prog': 0.0, 'segs': [{
            'tp': C.POS_DONE, 'tx': 1420.8, 'ty': 1420.8, 'done': True, 'ang': 0}]}
        core2._apply_seg_end(p, p.act['segs'][0], 30.0 + i)
        if i < 3:
            ck('W4b.7.%d _apply_seg_end 第%d人不胜' % (i, i), core2.phase == 'play', core2.phase)
        else:
            ck('W4b.8 _apply_seg_end 第3人立刻胜', core2.phase == 'over', core2.phase)
    ck('W4b.9 state 下发 need=3 与判胜口径一致',
       core2.build_state(34.0).get('need', {}).get('green') == 3,
       repr(core2.build_state(34.0).get('need')))
finally:
    C._win_cfg_path = orig_path2
    shutil.rmtree(TMP3, ignore_errors=True)

print('W5 客户端显示用下发的门槛（口径一致）')
ck('W5.1 team_need_label 显式 need', C.team_need_label(6, 2, 3) == '到2/3', C.team_need_label(6, 2, 3))
ck('W5.2 不传 need 时回落默认（一半）', C.team_need_label(6, 2) == '到2/3', C.team_need_label(6, 2))
ck('W5.3 空队仍是 到0/0', C.team_need_label(0, 0, 3) == '到0/0', C.team_need_label(0, 0, 3))

print()
if FAIL:
    print('失败 %d 项：%s' % (len(FAIL), FAIL)); sys.exit(1)
print('ALL PASS')
