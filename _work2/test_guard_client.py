# -*- coding: utf-8 -*-
"""守护机制学生端 UI 出图与点击专项测试。"""
import os, sys, types, marshal
os.environ['SDL_VIDEODRIVER']='dummy'
BASE=r'D:/小游戏/_work2'; os.chdir(BASE); sys.path.insert(0,BASE)
import pygame; pygame.init(); screen=pygame.display.set_mode((1280,920))
import build_shim as B
shim=marshal.loads(open('common_new.marshalled','rb').read())
C=types.ModuleType('common'); C.__file__='common.py'; sys.modules['common']=C; exec(shim,C.__dict__)
bvco=B.load_orig_code2(r'D:/小游戏/_backup_exe_20261123/client.exe.orig','boardview'); bv=types.ModuleType('boardview'); bv.__file__='boardview.py'; sys.modules['boardview']=bv; exec(bvco,bv.__dict__)
cco=B.load_orig_code2(r'D:/小游戏/_backup_exe_20261123/client.exe.orig','client'); cli=types.ModuleType('client'); cli.__file__='client.py'; sys.modules['client']=cli; exec(cco,cli.__dict__)
cmain=types.ModuleType('client_main'); cmain.__file__='client.py'; cmain.__dict__.update(cli.__dict__); sys.modules['client_main']=cmain; sys.modules['__main__']=cmain; C._patch_client_ui(cmain)
fonts=bv.Fonts(); app=cli.ClientApp(); app.pid=1; app.net=types.SimpleNamespace(send=lambda obj:SENT.append(obj)); SENT=[]


def nonbg():
    n=0
    for y in range(920):
        for x in range(1280):
            if tuple(screen.get_at((x,y)))[:3] != (7,9,15): n+=1
    return n

def ck(tag, ok, detail=''):
    print('%s %s %s' % (tag,'PASS' if ok else 'FAIL',detail))
    if not ok: raise AssertionError(tag)

for name, gd in [('question', {'st':'question','id':8,'q':'路由器可以根据地址选择数据转发的路径。','left':25}),
                 ('rps', {'st':'rps','id':9,'left':22,'target':{'i':2,'n':'乙','t':'blue'},'stage':'ready'}),
                 ('result', {'st':'result','result':'win','why':'乙 被打回停机坪','you':0,'enemy':1})]:
    app._gd_client=gd; screen.fill((7,9,15)); C._draw_guard_overlay(screen,fonts,app,100.0)
    n=nonbg(); path='guard_%s.png'%name; pygame.image.save(screen,path)
    print('%s pixels=%d shot=%s'%(name,n,path)); ck(name,n>10000)

# 点击答题：先画一次生成 rect，再点击“对”
app._gd_client={'st':'question','id':12,'q':'网络协议是通信双方共同遵守的规则。','left':30}
C._draw_guard_overlay(screen,fonts,app,110.0); r=app._gd_client['_answer_rects'][0]
SENT[:]=[]; ev=pygame.event.Event(pygame.MOUSEBUTTONDOWN,{'button':1,'pos':r.center}); ck('click-answer', C._gd_client_event(app,ev,111.0) and SENT[-1]=={'t':'gd_ans','id':12,'a':True}, repr(SENT))
# 点击猜拳：重新建状态
app._gd_client={'st':'rps','id':13,'target':{'i':2,'n':'乙','t':'blue'},'stage':'ready','left':30}
C._draw_guard_overlay(screen,fonts,app,120.0); r=app._gd_client['_pick_rects'][2]
SENT[:]=[]; ev=pygame.event.Event(pygame.MOUSEBUTTONDOWN,{'button':1,'pos':r.center}); ck('click-rps', C._gd_client_event(app,ev,121.0) and SENT[-1]=={'t':'gd_pick','id':13,'pick':2}, repr(SENT))
print('ALL PASS')
