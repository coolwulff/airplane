# -*- coding: utf-8 -*-
"""v9.11 起名敏感词过滤专项测试。必须用 Python 3.7 运行。"""
import os, sys, types, marshal, random
os.environ['SDL_VIDEODRIVER'] = 'dummy'
BASE = r'D:/小游戏/_work2'; os.chdir(BASE); sys.path.insert(0, BASE)
import pygame; pygame.init()
import build_shim as B
shim = marshal.loads(open('common_new.marshalled', 'rb').read())
C = types.ModuleType('common'); C.__file__ = 'common.py'; sys.modules['common'] = C; exec(shim, C.__dict__)

FAIL = []
def ck(tag, cond, extra=''):
    print('  %-52s %s %s' % (tag, 'PASS' if cond else 'FAIL', extra))
    if not cond: FAIL.append(tag)

print('N1 敏感词判定')
blocked = ['傻逼', '你妈', '草泥马', 'fuck', 'NMSL', '滚蛋', '王八', '作弊',
           '习近平', '色情', '毒品', '赌博', '傻', '贱', '废物', '脑残']
for w in blocked:
    ck('拦下 %r' % w, C._name_is_blocked(w))
ok = ['小明', '马杨暘', '李雷', '韩梅梅', '王强', '张三', '刘洋', '陈静',
      '小天使', '奥特曼', '柯南', '班长', '学习委员', '阿飞', '小明同学']
for w in ok:
    ck('放行 %r' % w, not C._name_is_blocked(w))

print('N2 绕写写法也要拦')
for w in ['你 妈', '你_妈', '你-妈', '你.妈', '你！妈', '傻-逼', 'F U C K', 'fuc k']:
    ck('拦下绕写 %r' % w, C._name_is_blocked(w))
ck('空名不拦（由原版长度校验处理）', not C._name_is_blocked(''))
ck('None 不拦', not C._name_is_blocked(None))

print('N3 服务端 join 拦截（绕过客户端直接发 join 也拦得住）')
co = B.load_orig_code2(r'D:/小游戏/_backup_exe_20261123/server.exe.orig', 'server')
srv = types.ModuleType('server'); srv.__file__ = 'server.py'; sys.modules['server'] = srv; exec(co, srv.__dict__)
main = types.ModuleType('__main__'); main.__file__ = 'server.py'; main.__dict__.update(srv.__dict__); sys.modules['__main__'] = main
C._patch_server_rules(main); srv.ServerCore = main.ServerCore
SENT = []
core = srv.ServerCore(lambda c, o: SENT.append(o), lambda o: None, rng=random.Random(1))
core.phase = 'lobby'; core.players = {}
r = core.join(object(), '傻逼小明', 100.0)
ck('N3.1 服务端拒绝敏感名', r is None and SENT and SENT[-1].get('ok') is False, repr(SENT[-1] if SENT else None))
ck('N3.2 提示文案不含具体词', '傻' not in (SENT[-1].get('err') or '') and '不合适' in (SENT[-1].get('err') or ''),
   repr(SENT[-1].get('err')))
ck('N3.3 玩家没被加入', len(core.players) == 0, len(core.players))
r2 = core.join(object(), '小明', 101.0)
ck('N3.4 正常名仍能加入', r2 is not None and len(core.players) == 1, len(core.players))
ck('N3.5 正常名 welcome.ok=True', SENT[-1].get('ok') is True, repr(SENT[-1]))

print('N4 客户端本地拦截（名字里那一字进不去）')
cli = types.ModuleType('client'); cli.__file__ = 'client.py'; sys.modules['client'] = cli
exec(B.load_orig_code2(r'D:/小游戏/_backup_exe_20261123/client.exe.orig', 'client'), cli.__dict__)
cm = types.ModuleType('client_main'); cm.__file__ = 'client.py'; cm.__dict__.update(cli.__dict__)
sys.modules['client_main'] = cm; sys.modules['__main__'] = cm
C._patch_client_ui(cm)
app = cm.ClientApp()
app.name = '小明'
ck('N4.1 正常名可赋值', app.name == '小明', app.name)
app.name = '小明傻逼'
ck('N4.2 含敏感词的名字被拒绝', app.name == '小明', app.name)
ck('N4.3 有提示文案', bool(getattr(app, '_name_block_msg', '')), getattr(app, '_name_block_msg', ''))
app.name = '李雷'
ck('N4.4 改正后能再赋值', app.name == '李雷', app.name)

print('N5 客户端起名界面画出提示')
fonts = None
bv = types.ModuleType('boardview'); bv.__file__ = 'boardview.py'; sys.modules['boardview'] = bv
exec(B.load_orig_code2(r'D:/小游戏/_backup_exe_20261123/client.exe.orig', 'boardview'), bv.__dict__)
fonts = bv.Fonts()
screen = pygame.display.set_mode((1280, 920))
app2 = cm.ClientApp(); app2.name = '小明'
app2._name_block_msg = C._name_block_reason('傻逼')
app2._name_block_t0 = 100.0
screen.fill((24, 28, 40))
cm.draw_name(screen, fonts, app2, 100.5)
lit = sum(1 for x in range(0, 1280, 4) for y in range(380, 425, 4)
          if screen.get_at((x, y))[:3] != (24, 28, 40))
ck('N5.1 提示文字已画出', lit > 20, 'lit=%d' % lit)
cm.draw_name(screen, fonts, app2, 104.0)      # 超过 3 秒应自动消失
ck('N5.2 3 秒后提示自动清除', not app2._name_block_msg, repr(app2._name_block_msg))

print()
if FAIL:
    print('失败 %d 项：%s' % (len(FAIL), FAIL)); sys.exit(1)
print('ALL PASS')
