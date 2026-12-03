# -*- coding: utf-8 -*-
"""学生端结算画面：撤离名单不再被截断到 4 人（v9.7.1 实测）。

原版 draw_win_client 真字节码是 members[None:4]（BUILD_SLICE 2），
只列前 4 个到达者。本脚本用「拦截 fonts.draw」的方式验证：
  L1  原版：6 人名单只画出前 4 个（复现问题）
  L2  包装后：6 人名单全部画出
  L3  包装后：10 人名单全部画出
  L4  包装后：名字超宽时折行（不溢出画面）
  L5  包装后：无 members 时不画撤离行，但仍画「获胜」与用时
  L6  包装后：roster 名字列表按「到达优先」排序，√ 标记正确
  L7  包装后的暗色遮罩是一整块，没有覆盖条带留下的接缝
"""
import os
import sys
import types
import marshal

os.environ['SDL_VIDEODRIVER'] = 'dummy'
BASE = os.path.dirname(os.path.abspath(__file__))
os.chdir(BASE)
sys.path.insert(0, BASE)

import pygame
pygame.init()
screen = pygame.display.set_mode((1280, 920))

import build_shim as B

shim = marshal.loads(open('common_new.marshalled', 'rb').read())
C = types.ModuleType('common')
C.__file__ = 'common.py'
sys.modules['common'] = C
exec(shim, C.__dict__)

bv_co = B.load_orig_code2(r'D:/小游戏/_backup_exe_20261123/client.exe.orig', 'boardview')
bv = types.ModuleType('boardview')
bv.__file__ = 'D:/小游戏/client/boardview.py'
sys.modules['boardview'] = bv
exec(bv_co, bv.__dict__)

cli_co = B.load_orig_code2(r'D:/小游戏/_backup_exe_20261123/client.exe.orig', 'client')
cli = types.ModuleType('client')
cli.__file__ = 'client.py'
sys.modules['client'] = cli
exec(cli_co, cli.__dict__)

main = types.ModuleType('__main__')
main.__file__ = 'client.py'
main.__dict__.update(cli.__dict__)
sys.modules['__main__'] = main

FAIL = []
CALLS = []


def check(tag, ok, detail=''):
    print('  %-52s %s %s' % (tag, 'PASS' if ok else 'FAIL', detail))
    if not ok:
        FAIL.append(tag)


fonts = bv.Fonts()
real_draw = fonts.draw


real_render = bv.Fonts.render


def draw(*a, **kw):
    # fonts.draw(screen, txt, size, color, pos, ...) —— screen 在 a[0]
    if len(a) >= 5 and isinstance(a[1], str):
        CALLS.append({'txt': a[1], 'size': a[2], 'pos': a[4]})
    elif isinstance(kw.get('txt'), str):
        CALLS.append({'txt': kw['txt'], 'size': kw.get('size'),
                      'pos': kw.get('pos')})
    return real_draw(*a, **kw)


fonts.draw = draw


class App(object):
    pass


def mk_app(members, roster=None, pid=1, team='red'):
    app = App()
    app.win = {'team': 'red', 'elapsed': 123.4, 'members': members,
               'need': 3, 'total': 6}
    app.roster = roster or {}
    app.pid = pid
    app.team = team
    app.phase = 'over'
    app.planes = {}
    app.log = []
    app.items = {}
    app.coin = 0
    app.queue_len = 0
    app.typing = None
    app.prog = 0
    app.wpm = 0
    app.acc = 0
    app._kill_ladder = []
    return app


def render(app, fn):
    del CALLS[:]
    screen.fill((0, 0, 0))
    fn(screen, fonts, app, 6.0)
    return list(CALLS)


def names_line(calls, size=28):
    got = [c['txt'] for c in calls if c['size'] == size]
    return got[0] if got else None


print('=' * 76)
print('L1  原版：撤离名单只列前 4 个（复现问题）')
print('=' * 76)
six = ['A1', 'B2', 'C3', 'D4', 'E5', 'F6']
out = render(mk_app(six), cli.draw_win_client)
line = names_line(out)
print('  原版 6 人 -> %r' % line)
check('原版只画了前 4 个（问题确认）', line == 'A1、B2、C3、D4 顺利安全撤离！', repr(line))
check('原版丢了 E5/F6', 'E5' not in (line or '') and 'F6' not in (line or ''), repr(line))

print()
print('=' * 76)
print('L2/L3  包装后：全量名单')
print('=' * 76)
C._patch_client_ui(main)
check('draw_win_client 已换成自绘版',
      main.draw_win_client is not cli.draw_win_client)

out6 = render(mk_app(six), main.draw_win_client)
line6 = names_line(out6)
print('  包装 6 人 -> %r' % line6)
check('6 人全部列出（含 E5/F6）',
      all(n in (line6 or '') for n in six), repr(line6))
check('6 人名单位于同一行（未折行）', out6 and names_line(out6) is not None
      and len([c for c in out6 if c['size'] == 28]) == 1,
      '28号字共 %d 次' % len([c for c in out6 if c['size'] == 28]))

ten = ['A%d' % i for i in range(1, 11)]
out10 = render(mk_app(ten), main.draw_win_client)
line10 = names_line(out10)
n28 = len([c for c in out10 if c['size'] == 28])
joined = ' '.join(c['txt'] for c in out10 if c['size'] == 28)
print('  包装 10 人 -> 28号字 %d 行' % n28)
for c in out10:
    if c['size'] == 28:
        print('     %r' % c['txt'])
check('10 人全部列出（一个不丢）',
      all(n in joined for n in ten), '缺: %s' % [n for n in ten if n not in joined])

print()
print('=' * 76)
print('L4  名字超宽时折行，不溢出画面')
print('=' * 76)
long_members = ['超长名字同学%02d' % i for i in range(1, 9)]
outL = render(mk_app(long_members), main.draw_win_client)
n28L = [c for c in outL if c['size'] == 28]
print('  8 个长名字 -> %d 行' % len(n28L))
fw = max(fonts.render(c['txt'], c['size'], (0, 0, 0)).get_width()
         for c in n28L)
for c in n28L:
    print('     %r' % c['txt'])
check('折成 2 行（不超过设定上限）', 1 <= len(n28L) <= 2, '%d 行' % len(n28L))
check('每行宽度不超出视口（留 30px 边距）', fw <= C.VIEW_W - 60,
      '最宽 %d / 上限 %d' % (fw, C.VIEW_W - 60))

print()
print('=' * 76)
print('L5  无 members 时不画撤离行，但「获胜/用时」照画')
print('=' * 76)
outN = render(mk_app([]), main.draw_win_client)
txts = [c['txt'] for c in outN]
check('没有「顺利安全撤离」行', not any('撤离' in t for t in txts), str(txts[:4]))
check('仍画「— 红队 获胜 —」', any('获胜 —' in t for t in txts))
check('仍画「总耗时」', any('总耗时' in t for t in txts))
check('仍画「游戏结束」', any(t == '游戏结束' for t in txts))

print()
print('=' * 76)
print('L6  获胜队伍名单：到达优先排序 + √ 标记')
print('=' * 76)
roster = {
    1: {'t': 'red', 'i': 0, 'n': '甲', 'd': 0},
    2: {'t': 'red', 'i': 1, 'n': '乙', 'd': 1},
    3: {'t': 'red', 'i': 2, 'n': '丙', 'd': 0},
    4: {'t': 'red', 'i': 3, 'n': '丁', 'd': 1},
    5: {'t': 'blue', 'i': 0, 'n': '戊', 'd': 1},
}
outR = render(mk_app(['乙', '丁'], roster=roster), main.draw_win_client)
all_names = [c['txt'] for c in outR if c['size'] == 15]
print('  15号字（名单项）= %r' % all_names)
check('名单只含红队（不混入蓝队戊）',
      all('戊' not in t for t in all_names), str(all_names))
check('到达者带 √', any(t.startswith('√') for t in all_names), str(all_names))
check('未到达者无 √', any(not t.startswith('√') for t in all_names), str(all_names))
check('排序：√ 的排在前', all_names[0].startswith('√'), str(all_names[:2]))
check('队伍人数行显示 4 人', any('4 人' in c['txt'] for c in outR),
      str([c['txt'] for c in outR if c['size'] == 16]))

print()
print('=' * 76)
print('L7  暗色遮罩整块一致（没有覆盖条带留下的接缝）')
print('=' * 76)
app = mk_app(['张三', '李四'])
del CALLS[:]
screen.fill((0, 0, 0))
main.draw_win_client(screen, fonts, app, 6.0)
# 取遮罩区域内几个不同高度的空白点，颜色应完全一致（全是半透明黑压在黑底上）
pts = [(300, 300), (300, 340), (300, 380), (300, 500), (300, 700)]
vals = []
for x, y in pts:
    vals.append(tuple(screen.get_at((x, y)))[:3])
print('  采样点颜色 = %r' % (vals,))
check('遮罩区各高度颜色一致（无接缝）', len(set(vals)) == 1, str(vals))

print()
print('=' * 76)
if FAIL:
    print('失败 %d 项：' % len(FAIL))
    for f in FAIL:
        print('  -', f)
    sys.exit(1)
print('全部通过：结算名单全量显示 / 折行 / 排序 / 无接缝')
print('=' * 76)
sys.exit(0)
