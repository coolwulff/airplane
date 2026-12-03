# -*- coding: utf-8 -*-
"""导出真实移动轨迹表（直接调用旧版 compute_move / extras_chain，不自己推导）。

为什么必须调用旧函数而不是手写公式：
  旧版移动有三条容易写错的规则：
    1. 终点 pos=111 必须**正好踩到**，多出的步数要「反弹倒退」回到 111 以内
       （pos=108 掷 6 → 109,110,111,110,109,108，最终停在 108）
    2. 环上最后一格是 off=92，下一步转弯进跑道（pos=100），不是绕圈
    3. 落点若踩中本队飞行格/同色格，会追加「飞跃 +24」「跳 +4」段
  这些都在 compute_move / extras_chain 里，手写必错。直接导出真值。
"""
import json
import marshal
import os
import sys
import types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SHIM = r'D:/小游戏/_work2/common_new.marshalled'
OUT = os.path.join(ROOT, 'server', 'moves.json')

sys.path.insert(0, r'D:/小游戏/_work2')
shim = marshal.loads(open(SHIM, 'rb').read())
C = types.ModuleType('common')
C.__file__ = 'common.py'
sys.modules['common'] = C
exec(shim, C.__dict__)

RING_N = C.RING_N
POS_DONE = C.POS_DONE
RUNWAY_N = C.RUNWAY_N
RUNWAY_START = RING_N
RUNWAY_END = RING_N + RUNWAY_N - 1

teams = list(C.TEAM_ORDER)
table = {}

for team in teams:
    tb = {}

    # --- 停机坪：只有 5/6 才起飞，飞到起点待命（ready），不前进 ---
    for v in range(1, 13):
        if 5 <= v <= 6:
            tb.setdefault('base', {})[str(v)] = {
                'steps': [], 'done': False, 'takeoff': True, 'ready': True,
            }
        else:
            tb.setdefault('base', {})[str(v)] = {
                'steps': [], 'done': False, 'takeoff': False,
            }

    # --- 已起飞待命（ready）：从起点出发，走 v 格 ---
    for v in range(1, 13):
        final, path = C.compute_move(0, v, team=team)
        steps = list(path)
        # ready 出发时若落点触发跳格，也要接上
        if final < RING_N:
            for kind, fp, tp in C.extras_chain(team, final):
                steps.append(tp)
                final = tp
        tb.setdefault('ready', {})[str(v)] = {
            'steps': steps, 'done': final >= POS_DONE,
        }

    # --- 环上各格 / 跑道上各格 ---
    for pos in range(0, RUNWAY_START + RUNWAY_N):
        per = {}
        for v in range(1, 13):
            final, path = C.compute_move(pos, v, team=team)
            steps = list(path)
            if final >= POS_DONE:
                per[str(v)] = {'steps': steps, 'done': True}
                continue
            # 只有「在环上」才追加跳格，跑道上不再跳
            if pos < RING_N:
                for kind, fp, tp in C.extras_chain(team, final):
                    steps.append(tp)
                    final = tp
            per[str(v)] = {'steps': steps, 'done': final >= POS_DONE}
        tb[str(pos)] = per

    table[team] = tb

payload = {
    'ring_n': RING_N,
    'runway_n': RUNWAY_N,
    'runway_start': RUNWAY_START,
    'runway_end': RUNWAY_END,
    'pos_done': POS_DONE,
    'ring_last_off': C.RING_LAST_OFF,
    'teams': teams,
    'moves': table,
    # 逐格坐标：pos 0..110 的像素位置（前端做插值动画要用）
    'coords': {t: [{'x': round(C.pos_coord(t, i)[0], 2),
                    'y': round(C.pos_coord(t, i)[1], 2)}
                   for i in range(0, POS_DONE)] for t in teams},
    'start_pad': {t: [round(v, 2) for v in C.START_PAD_PX[t]] for t in teams},
}

with open(OUT, 'w', encoding='utf-8') as f:
    json.dump(payload, f, ensure_ascii=False, separators=(',', ':'))

print('已导出:', OUT)
print('  pos 0..%d + 终点 %d，每队 %d 种起点 × 12 点数'
      % (RUNWAY_END, POS_DONE, len(table[teams[0]])))

print('\n关键规则自检（红队）：')
checks = [
    ('base', '3', '停机坪掷3 不起飞'),
    ('base', '6', '停机坪掷6 起飞待命'),
    ('ready', '3', '待命掷3 出发到 3'),
    ('92', '6', '直道口掷6 进跑道'),
    ('99', '12', '最后一格掷12 正好到终点'),
    ('108', '6', '跑道中段掷6 反弹'),
]
for key, v, label in checks:
    d = table['red'][key][v]
    print('  %-22s pos=%-5s v=%-2s -> steps=%s done=%s'
          % (label, key, v, d['steps'], d['done']))
