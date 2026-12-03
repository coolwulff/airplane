# -*- coding: utf-8 -*-
"""v9.9 结算 MVP（击落王）专项测试：评选口径 + 双端动画时序。必须用 Python 3.7。"""
import os, sys, types, marshal, random
os.environ['SDL_VIDEODRIVER'] = 'dummy'
BASE = r'D:/小游戏/_work2'; os.chdir(BASE); sys.path.insert(0, BASE)
import pygame; pygame.init()
import build_shim as B
shim = marshal.loads(open('common_new.marshalled', 'rb').read())
C = types.ModuleType('common'); C.__file__ = 'common.py'; sys.modules['common'] = C; exec(shim, C.__dict__)
co = B.load_orig_code2(r'D:/小游戏/_backup_exe_20261123/server.exe.orig', 'server')
srv = types.ModuleType('server'); srv.__file__ = 'server.py'; sys.modules['server'] = srv; exec(co, srv.__dict__)
main = types.ModuleType('__main__'); main.__file__ = 'server.py'; main.__dict__.update(srv.__dict__); sys.modules['__main__'] = main
C._patch_server_rules(main); srv.ServerCore = main.ServerCore

FAIL = []
def ck(tag, cond, extra=''):
    print('  %-52s %s %s' % (tag, 'PASS' if cond else 'FAIL', extra))
    if not cond: FAIL.append(tag)

def mkcore():
    core = srv.ServerCore(lambda *a: None, lambda *a: None, rng=random.Random(1))
    core.phase = 'play'; core.players = {}; core.start_s = 0.0
    return core
def add(core, pid, name, team, kills=0, done=False):
    p = srv.Player(pid, name, team, pid % 20); p.connected = True; p.done = done
    if done: p.plane['ph'] = 'done'
    core.players[pid] = p
    if kills: core._fc_kill_credit.__self__ if False else [core._fc_kill_credit(p) for _ in range(kills)]
    return p

print('M1 评选：击落最多者，全 0 不播，并列取先加入的')
core = mkcore()
add(core, 1, '甲', 'red', 1); add(core, 2, '乙', 'blue', 3); add(core, 3, '丙', 'green', 3); add(core, 4, '丁', 'yellow', 2)
m = core._fc_pick_mvp(); ck('M1.1 击落 3 的乙当选（并列取 pid 小）', m == {'i': 2, 'n': '乙', 't': 'blue', 'k': 3}, repr(m))
core = mkcore(); [add(core, i, 'p%d' % i, 'red') for i in range(1, 5)]
ck('M1.2 全员 0 击落 → None（不播）', core._fc_pick_mvp() is None)
ck('M1.3 没有玩家 → None', mkcore()._fc_pick_mvp() is None)

print('M2 判定胜负时 MVP 写进 winner，并随 state 下发')
core = mkcore()
add(core, 1, '甲', 'red', 2, done=True); add(core, 2, '乙', 'red', 0, done=True); add(core, 3, '丙', 'blue', 5)
core._check_win(10.0)
ck('M2.1 phase=over', core.phase == 'over')
ck('M2.2 winner.mvp 是丙（击落 5）', core.winner.get('mvp') == {'i': 3, 'n': '丙', 't': 'blue', 'k': 5}, repr(core.winner.get('mvp')))
st = core.build_state(10.0)
ck('M2.3 state.win.mvp 可下发（json 可序列化）', st['win'].get('mvp', {}).get('n') == '丙')
import json; json.dumps(st, ensure_ascii=False); ck('M2.4 state 整体可 json 序列化', True)

print('M3 全员 0 击落获胜：winner 不带 mvp（客户端不播）')
core = mkcore(); add(core, 1, '甲', 'red', 0, done=True); add(core, 2, '乙', 'red')
core._check_win(10.0)
ck('M3.1 1 人队 1 人到达即胜，且无 mvp', core.phase == 'over' and 'mvp' not in core.winner, repr(core.winner))

print('M4 动画绘制：各时刻不抛异常、时间轴首尾为空')
bv = types.ModuleType('boardview'); bv.__file__ = 'boardview.py'; sys.modules['boardview'] = bv
exec(B.load_orig_code2(r'D:/小游戏/_backup_exe_20261123/client.exe.orig', 'boardview'), bv.__dict__)
fonts = bv.Fonts()
screen = pygame.display.set_mode((1000, 760))
def ink(t, mine=None, region=None):
    """区域平均亮度（0..255）。暗幕铺满后「非黑像素数」恒定不变，只有亮度能反映淡入淡出。"""
    screen.fill((0, 0, 0)); C._draw_mvp(screen, fonts, m, t, (0, 0, 1000, 760), mine_pid=mine)
    x0, y0, x1, y1 = region or (0, 0, 1000, 760)
    tot = n = 0
    for x in range(x0, x1, 4):
        for y in range(y0, y1, 4):
            r, g, b = screen.get_at((x, y))[:3]; tot += r + g + b; n += 3
    return tot / float(max(1, n))
ROWS = (280, 470, 720, 610)       # 数据条区域（学生端 1000×760 布局）
CUP = (400, 40, 600, 230)         # 奖杯区域（学生端 1000×760 布局）
ck('M4.1 t<0 不画（全黑）', ink(-0.5) == 0)
ck('M4.2 t>=MVP_DUR 不画（全黑）', ink(C.MVP_DUR) == 0 and ink(C.MVP_DUR + 3) == 0)
ck('M4.3 t=0 全透明，随后暗幕淡入', ink(0.0) == 0 and ink(0.45) > 0 and ink(1.5) > ink(0.45),
   '0.0=%.1f 0.45=%.1f 1.5=%.1f' % (ink(0.0), ink(0.45), ink(1.5)))
b99, b16 = ink(0.99, region=CUP), ink(1.6, region=CUP)
ck('M4.4 奖杯 1.0s 前不在场（仅背景），1.6s 明显变亮（金色）', b16 > b99 * 1.25,
   '0.99s=%.1f 1.6s=%.1f' % (b99, b16))
ck('M4.5 mvp=None / 空 dict 不画也不崩',
   C._draw_mvp(screen, fonts, None, 3.0, (0, 0, 1000, 760)) is None and
   C._draw_mvp(screen, fonts, {}, 3.0, (0, 0, 1000, 760)) is None)
ck('M4.6 非 MVP 学生：与不传 mine 相同', ink(5.0, 99) == ink(5.0, None))
ck('M4.7 MVP 本人：数据条区域多一行「就是你！」，更亮', ink(5.0, 2, ROWS) > ink(5.0, None, ROWS),
   '%.2f > %.2f' % (ink(5.0, 2, ROWS), ink(5.0, None, ROWS)))
full, tail = ink(5.0), ink(C.MVP_DUR - 0.15)
ck('M4.8 结束前整体淡出', tail < full * 0.75, '5.0s=%.2f 7.85s=%.2f' % (full, tail))
big = pygame.Surface((1280, 920)); big.fill((0, 0, 0))
C._draw_mvp(big, fonts, m, 4.5, (0, 0, 1280, 920), mine_pid=2)
lit = sum(1 for x in range(0, 1280, 8) for y in range(0, 920, 8) if big.get_at((x, y))[:3] != (0, 0, 0))
ck('M4.9 教师端全屏 1280×920 可绘制且有画面', lit > 1000, 'lit=%d' % lit)

print()
if FAIL:
    print('失败 %d 项：%s' % (len(FAIL), FAIL)); sys.exit(1)
print('ALL PASS')
