# -*- coding: utf-8 -*-
"""common.py 补丁 shim（v9.3.3，2026-11-23）
原版 common 的 42 个函数以原字节码整体嵌入（_COMMON_ORIG_CODE 占位符
在编译后被替换为原版 module code 对象），exec 到本模块 globals 后，
再追加纯增量补丁：
  1) 起飞几率：原版仅掷 6 可起飞(1/6)——改为 5/6 均可(1/3)，
     且掷出 5 与 6 一样奖励一次额外掷骰。
  2) 显示：飞机未起飞时掷出 1-4 点，学生端骰子区误显示"前进 N 格"
     (飞机实际没动)。改为显示"差一点！未起飞"。
原理：借 run_guarded(程序唯一入口)时机，对 __main__ 里的
ServerCore / draw_dice_area 做包装替换，不改动任何原有逻辑。
"""
import sys

_COMMON_ORIG_CODE = 305419896  # 占位符，编译后被替换为原版 module code
exec(_COMMON_ORIG_CODE, globals())


def _patch_server_takeoff(main):
    ServerCore = getattr(main, 'ServerCore', None)
    if ServerCore is None or getattr(ServerCore, '_tkoff_patched', False):
        return
    ServerCore._tkoff_patched = True
    _orig_build_plan = ServerCore._build_plan
    _orig_finish_act = ServerCore._finish_act

    def _build_plan(self, p, v):
        if p.plane['ph'] == 'base' and 5 <= v <= 6:
            return _orig_build_plan(self, p, 6)
        return _orig_build_plan(self, p, v)

    def _finish_act(self, p, wasted=False, no_extra=False):
        a = p.act
        if a is not None and a.get('v') == 5:
            a['v'] = 6
        return _orig_finish_act(self, p, wasted, no_extra)

    ServerCore._build_plan = _build_plan
    ServerCore._finish_act = _finish_act


def _patch_client_dice(main):
    if not hasattr(main, 'draw_dice_area') or not hasattr(main, 'draw_game'):
        return
    if getattr(main, '_tkoff_patched', False):
        return
    main._tkoff_patched = True

    def draw_dice_area(screen, fonts, dice_img, app, now):
        """骰子区（补丁版）：起飞判定 5/6；未起飞不再误显示"前进 N 格"。"""
        import pygame
        sx, sw = SIDE_X, SIDE_W
        dy, dh = DICE_Y, DICE_H
        pygame.draw.rect(screen, (30, 34, 48), (sx, dy, sw, dh), border_radius=10)
        cx = sx + 56
        cy = dy + dh // 2
        dsz = 88
        if app.roll and now < app.roll['until']:
            import random as _r
            remain = app.roll['until'] - now
            face = _r.randint(1, 6) if remain > 0.15 else app.roll['v']
            team = app.roll['team'] or app.team
            img = dice_img.get(team, dice_img['red'])[face - 1]
            img2 = pygame.transform.scale(img, (dsz, dsz))
            r2 = img2.get_rect(center=(cx, cy))
            screen.blit(img2, r2)
            pre = '你' if app.roll['mine'] else app.roll['name']
            fonts.draw(screen, pre, 16, (255, 255, 255), (sx + sw - 120, dy + 30))
            fonts.draw(screen, '掷骰中…', 15, (200, 206, 224), (sx + sw - 120, dy + 54))
            if app.roll['mine']:
                fonts.draw(screen, '待掷 %d 次' % app.queue_len, 14, (255, 210, 120), (sx + sw - 120, dy + 78))
            if 'base' not in app.roll:
                app.roll['base'] = (app.planes.get(app.pid) or {}).get('p') == 'b'
        elif app.roll and now < app.roll['until'] + 1.2:
            team = app.roll['team'] or app.team
            img = dice_img.get(team, dice_img['red'])[app.roll['v'] - 1]
            img2 = pygame.transform.scale(img, (dsz, dsz))
            r2 = img2.get_rect(center=(cx, cy))
            screen.blit(img2, r2)
            pre = '你' if app.roll['mine'] else app.roll['name']
            v = app.roll['v']
            if app.roll.get('base'):
                act = '掷出%d！起飞' % v if v >= 5 else '差一点！未起飞'
            else:
                act = '前进 %d 格' % v
            fonts.draw(screen, pre, 16, (255, 255, 255), (sx + sw - 120, dy + 30))
            fonts.draw(screen, act, 15, (255, 230, 150), (sx + sw - 120, dy + 54))
        else:
            v_last = app.last_v if 1 <= app.last_v <= 6 else 6
            img = dice_img.get(app.team, dice_img['red'])[v_last - 1]
            img2 = pygame.transform.scale(img, (dsz, dsz))
            r2 = img2.get_rect(center=(cx, cy))
            screen.blit(img2, r2)
            tip = '等待教师开始…' if app.phase == 'lobby' else '待掷骰 %d 次' % app.queue_len
            fonts.draw(screen, tip, 14, (200, 206, 224), (sx + sw - 116, dy + dh // 2 - 10))

    main.draw_dice_area = draw_dice_area


_orig_run_guarded = run_guarded


def run_guarded(fn, *args, **kwargs):
    """补丁入口：程序启动时对 __main__ 注入起飞/显示修复，再走原护栏。"""
    try:
        main = sys.modules.get('__main__')
        if main is not None:
            _patch_server_takeoff(main)
            _patch_client_dice(main)
    except Exception:
        import traceback
        traceback.print_exc()
    return _orig_run_guarded(fn, *args, **kwargs)
