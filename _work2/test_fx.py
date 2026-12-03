# -*- coding: utf-8 -*-
"""特效渲染实测：用真实 pygame（headless dummy 驱动），
把 7 种特效各画一帧存 PNG，并统计非背景像素数量确认"画出来了"。
"""
import os
import sys
import marshal
import types

os.environ['SDL_VIDEODRIVER'] = 'dummy'
BASE = os.path.dirname(os.path.abspath(__file__))
os.chdir(BASE)

import pygame

shim = marshal.loads(open('common_new.marshalled', 'rb').read())
C = types.ModuleType('common')
C.__file__ = 'common.py'
sys.modules['common'] = C
exec(shim, C.__dict__)

pygame.init()
pygame.display.set_mode((400, 400))


FONT_PATH = None
for p in ('C:/Windows/Fonts/msyh.ttc', 'C:/Windows/Fonts/msyhbd.ttc',
          'C:/Windows/Fonts/simhei.ttf'):
    if os.path.exists(p):
        FONT_PATH = p
        break
print('字体:', FONT_PATH)


class Fonts:
    """复刻 boardview.Fonts（含 safe_text 过滤），用真实中文字体。"""

    def __init__(self):
        self._cache = {}

    def _f(self, size, bold):
        k = (size, bold)
        if k not in self._cache:
            f = pygame.font.Font(FONT_PATH, size)
            if bold:
                f.set_bold(True)
            self._cache[k] = f
        return self._cache[k]

    def render(self, text, size, color, bold=False):
        text = str(text) or ' '
        return self._f(size, bold).render(text, True, color)

    def draw(self, surf, text, size, color, pos, bold=False, center=False,
             anchor='topleft'):
        img = self.render(text, size, color, bold)
        r = img.get_rect()
        if center:
            r.center = pos
        else:
            setattr(r, anchor, pos)
        surf.blit(img, r)
        return r


fonts = Fonts()
OUT = 'fx_preview'
os.makedirs(OUT, exist_ok=True)

CASES = [
    ('kill', 0.35), ('hit', 0.35), ('shield', 0.4),
    ('speed', 0.4), ('magnet', 0.4), ('done', 0.6), ('land', 0.2),
]

print('%-8s %-6s %-8s %s' % ('fx', 'phase', 'px', 'png'))
ok_all = True
for nm, phase in CASES:
    surf = pygame.Surface((400, 400))
    surf.fill((176, 214, 250))          # C.SKY_BG
    app = types.SimpleNamespace(
        planes={1: {'rx': 200.0, 'ry': 200.0, 'x': 200, 'y': 200,
                    'p': 'r', 't': 'red', 'a': 0}},
        _fx_local={1: [nm, C.FX_DUR[nm], 0.0]},
    )

    def to_view(x, y):
        return (x, y)

    C._draw_fx(surf, fonts, app, phase, to_view)
    # 统计与背景不同的像素
    bg = (176, 214, 250)
    n_diff = 0
    for yy in range(0, 400, 2):
        for xx in range(0, 400, 2):
            if surf.get_at((xx, yy))[:3] != bg:
                n_diff += 1
    fn = os.path.join(OUT, '%s.png' % nm)
    pygame.image.save(surf, fn)
    ok = n_diff > 20
    ok_all = ok_all and ok
    print('%-8s %-6.2f %-8d %s %s' % (nm, phase, n_diff, fn,
                                      '' if ok else '<<< 未绘制!'))

print()
print('全部特效均绘制:', ok_all)


# 标签文字也画出来了（kill/hit 会写文字）
surf = pygame.Surface((400, 400))
surf.fill((176, 214, 250))
app = types.SimpleNamespace(
    planes={1: {'rx': 200.0, 'ry': 200.0, 'x': 200, 'y': 200, 'p': 'r',
                't': 'red', 'a': 0}},
    _fx_local={1: ['kill', 1.0, 0.0]},
)
C._draw_fx(surf, fonts, app, 0.25, lambda x, y: (x, y))
pygame.image.save(surf, os.path.join(OUT, 'kill_label.png'))

# 特效过期后被清理
app2 = types.SimpleNamespace(
    planes={1: {'rx': 200.0, 'ry': 200.0, 'x': 200, 'y': 200, 'p': 'r',
                't': 'red', 'a': 0}},
    _fx_local={1: ['land', 0.5, 0.0]},
)
s3 = pygame.Surface((50, 50))
C._draw_fx(s3, fonts, app2, 5.0, lambda x, y: (x, y))
print('过期特效已清理（_fx_local 为空）:', app2._fx_local == {})
pygame.quit()
