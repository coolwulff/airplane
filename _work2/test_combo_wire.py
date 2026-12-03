# -*- coding: utf-8 -*-
"""真实链路复现：Combo 为什么不显示。

走真实 client.handle_msg（非手工绑定），验证：
  A. ClientApp.__init__ 后 typing 为 None → _fc_app 没绑上
  B. 收到 welcome 新建 TypingTracker → _fc_app 丢失（本次真 bug 根因）
  C. 此时 feed() 打对 5 字 → _combo 仍然 0（combo 完全不工作）
  D. 修复后同样链路 → _combo 正确累加
"""
import os
import sys
import types
import marshal

os.environ['SDL_VIDEODRIVER'] = 'dummy'
BASE = os.path.dirname(os.path.abspath(__file__))
os.chdir(BASE)

import pygame
pygame.init()
pygame.display.set_mode((1, 1))

import build_shim as B

shim = marshal.loads(open('common_new.marshalled', 'rb').read())
C = types.ModuleType('common')
C.__file__ = 'common.py'
sys.modules['common'] = C
exec(shim, C.__dict__)

cli_co = B.load_orig_code2(r'D:/小游戏/_backup_exe_20261123/client.exe.orig', 'client')
cli = types.ModuleType('client')
cli.__file__ = 'client.py'
cli.__name__ = 'client'
exec(cli_co, cli.__dict__)

pseudo_main = types.ModuleType('__main__')
pseudo_main.__file__ = 'client.py'
pseudo_main.__dict__.update(cli.__dict__)
sys.modules['__main__'] = pseudo_main
C._patch_client_scan(pseudo_main)
C._patch_client_ui(pseudo_main)
cli.handle_msg = pseudo_main.handle_msg

FAIL = []


def check(tag, cond, extra=''):
    print('  %-46s %s %s' % (tag, 'OK' if cond else '<<< FAIL', extra))
    if not cond:
        FAIL.append(tag)


TEXT = 'abcdefghijklmnopqrstuvwxyz'


def welcome_msg():
    return {'t': 'welcome', 'ok': True, 'pid': 1, 'name': 'test', 'team': 'red',
            'slot': 0, 'text': TEXT, 'phase': 'play', 'rate': 1.0,
            'elapsed': 0.0, 'rd': 1}


print('=' * 70)
print('A. ClientApp.__init__ 之后的状态')
print('=' * 70)
app = cli.ClientApp()
check('typing 初始为 None（__init__ 里没东西可绑）', app.typing is None)
check('_combo 已初始化', int(getattr(app, '_combo', -1)) == 0)
check('_combo_para 已初始化', int(getattr(app, '_combo_para', -1)) == 0)

print()
print('=' * 70)
print('B. 收到 welcome（真实 handle_msg）→ 新建 TypingTracker')
print('=' * 70)
cli.handle_msg(app, welcome_msg(), 10.0)
check('welcome 后 typing 已建立', app.typing is not None)
bound = getattr(app.typing, '_fc_app', None)
check('tracker._fc_app 指向 app（combo 钩子的生命线）', bound is app,
      '实际=%r' % (bound,))

print()
print('=' * 70)
print('C. 真实链路打对 5 个字，看 combo 是否累加')
print('=' * 70)
for i, ch in enumerate(TEXT[:5]):
    ok = app.typing.feed(ch)
    print('    feed(%r) -> %s  _combo=%s _combo_para=%s'
          % (ch, ok, getattr(app, '_combo', None), getattr(app, '_combo_para', None)))
check('连打 5 字后 _combo >= 5', int(getattr(app, '_combo', 0) or 0) >= 5,
      '实际=%r' % (getattr(app, '_combo', 0),))

print()
print('=' * 70)
print('D. 打错一个字 → 立刻归零（连续语义）')
print('=' * 70)
app.typing.feed('Z')   # 错字
check('打错后 _combo 归零', int(getattr(app, '_combo', 0) or 0) == 0,
      '实际=%r' % (getattr(app, '_combo', 0),))

print()
print('=' * 70)
print('E. 再次收到 text 消息（重建 tracker）→ 绑定是否自愈')
print('=' * 70)
cli.handle_msg(app, {'t': 'text', 'text': 'xyz'}, 11.0)
bound2 = getattr(app.typing, '_fc_app', None)
check('text 重建后 _fc_app 仍指向 app', bound2 is app, '实际=%r' % (bound2,))
for ch in 'xyz':
    app.typing.feed(ch)
check('重建后打对 3 字 _combo 能累加', int(getattr(app, '_combo', 0) or 0) >= 3,
      '实际=%r' % (getattr(app, '_combo', 0),))

print()
print('=' * 70)
if FAIL:
    print('失败 %d 项（这就是「没有出现 COMBO 效果」的根因）：' % len(FAIL))
    for f in FAIL:
        print('  -', f)
else:
    print('Combo 链路完整：绑定自愈、连续计数正确')
print('=' * 70)
sys.exit(1 if FAIL else 0)
