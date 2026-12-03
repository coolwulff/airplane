# -*- coding: utf-8 -*-
"""把旧版 exe 里的棋盘几何与规则常量导出成 JSON，供网页版 Three.js 复用。

为什么要导出而不是手抄：
  环形 100 格的坐标是「画出来的圆」（RING_CELLS 存的是归一化圆环坐标，
  用乘 CELL 换算到棋盘像素），手抄 100 个浮点数必出错，而且旧版的
  队伍方位、跑道朝向、停机坪槽位都是算出来的，肉眼抄不准。
  直接读 shim 里的真实常量，才能保证网页版和 exe 版棋盘完全一致。

运行：C:/Users/myy/.conda/envs/py37/python.exe tools/export_geometry.py
"""
import json
import marshal
import os
import sys
import types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SHIM = r'D:/小游戏/_work2/common_new.marshalled'
OUT = os.path.join(ROOT, 'server', 'geometry.json')

sys.path.insert(0, r'D:/小游戏/_work2')
shim = marshal.loads(open(SHIM, 'rb').read())
C = types.ModuleType('common')
C.__file__ = 'common.py'
sys.modules['common'] = C
exec(shim, C.__dict__)

CELL = C.CELL


def gpx(cu, cv):
    """棋盘单位坐标 → 像素坐标（与 boardview_fixed.py 完全一致）。"""
    return (cu * CELL, cv * CELL)


data = {
    'version': 'web-1',
    'cell': CELL,
    'center': list(C.CENTER),
    'ring_n': C.RING_N,
    'ring_last_off': C.RING_LAST_OFF,
    'runway_n': C.RUNWAY_N,
    'teams': list(C.TEAM_ORDER),
    'entry': dict(C.ENTRY),
    'entry_idx': dict(C._ENTRY_IDX),
    'fly_from_off': dict(C.FLY_FROM_OFF),
    'fly_to_off': dict(C.FLY_TO_OFF),
    'team_rgb': {k: list(v) for k, v in C.TEAM_RGB.items()},
    'team_cn': dict(C.TEAM_CN),
    'win_planes': C.WIN_PLANES,
    'chars_per_roll': C.CHARS_PER_ROLL,
    'base_area': {k: [list(map(float, v)) if not isinstance(v, (int, float)) else v
                      for v in vals]
                  for k, vals in C.BASE_AREA.items()} if hasattr(C, 'BASE_AREA') else {},
    # 环格：像素坐标 + 队伍色
    'ring': [],
    # 跑道：每队 11 格像素坐标
    'runway': {},
    # 停机坪：每队 20 个槽位像素坐标
    'base_slots': {},
    # 终点：每队最后一格（跑道末端）
    'goal': {},
}

for idx, (cu, cv) in enumerate(C.RING_CELLS):
    x, y = gpx(cu, cv)
    team = C.cell_team(idx) if callable(getattr(C, 'cell_team', None)) else None
    data['ring'].append({'i': idx, 'x': round(x, 2), 'y': round(y, 2),
                         'team': team})

for t in C.TEAM_ORDER:
    # 注意：RUNWAY / BASE_SLOT_POS 存的就是像素坐标（boardview 里直接当 sx,sy 用），
    # 不能再乘 CELL；而 RING_CELLS 是归一化环形坐标，必须乘 CELL。两者单位不同。
    data['runway'][t] = [{'x': round(c[0], 2), 'y': round(c[1], 2)}
                         for c in C.RUNWAY[t]]
    data['base_slots'][t] = [{'x': round(c[0], 2), 'y': round(c[1], 2)}
                             for c in C.BASE_SLOT_POS[t]]
    data['goal'][t] = data['runway'][t][-1]

# 道具与特效（网页版要和旧版一致）
data['items'] = {k: dict(v) for k, v in C.ITEM_SHOP.items()}
data['item_order'] = list(C.ITEM_ORDER)
data['auto_buy_order'] = list(C.AUTO_BUY_ORDER)
data['auto_item_cap'] = C.AUTO_ITEM_CAP
data['fx_dur'] = dict(C.FX_DUR)
data['fx_prio'] = dict(C.FX_PRIO)
data['combo_need'] = C.COMBO_NEED
data['combo_max'] = C.COMBO_MAX
data['combo_kill_chance'] = C.COMBO_KILL_CHANCE

with open(OUT, 'w', encoding='utf-8') as f:
    json.dump(data, f, ensure_ascii=False, indent=1)

print('已导出:', OUT)
print('  环格 %d 个、跑道每队 %d 格、停机坪每队 %d 槽'
      % (len(data['ring']), data['runway_n'], len(data['base_slots']['red'])))
print('  棋盘中心 %s  CELL=%s' % (data['center'], data['cell']))
print('  队伍 %s' % data['teams'])
