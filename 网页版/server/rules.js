/**
 * 规则数据加载层。
 *
 * geometry.json / moves.json 是从旧版 exe 的 shim 里导出的真值，不是手抄的。
 * 为什么要这么做：旧版移动有「终点必须正好踩到、多余步数反弹」这种细节，
 * 手写公式必错。网页版在这里只做「查表」，保证和 exe 版逐格一致。
 */
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { dirname, join } from 'node:path';

const HERE = dirname(fileURLToPath(import.meta.url));

function loadJson(name) {
  const p = join(HERE, name);
  return JSON.parse(readFileSync(p, 'utf-8'));
}

export const GEO = loadJson('geometry.json');
export const MOVES = loadJson('moves.json');

/** 队伍顺序（红绿黄蓝），与旧版 TEAM_ORDER 一致 */
export const TEAM_ORDER = GEO.teams;
export const TEAM_CN = GEO.team_cn;
export const RING_N = MOVES.ring_n;
export const RUNWAY_N = MOVES.runway_n;
export const RUNWAY_START = MOVES.runway_start;
export const RUNWAY_END = MOVES.runway_end;
export const POS_DONE = MOVES.pos_done;
export const RING_LAST_OFF = MOVES.ring_last_off;
export const CHARS_PER_ROLL = GEO.chars_per_roll;
export const POS_DONE_LIMIT = POS_DONE;

/**
 * 某队需要几人到达终点才获胜：一半（向上取整），至少 1 人。
 * 与旧版 team_need 同口径（4人队→2，6人队→3，1人队→1）。
 */
export function teamNeed(n) {
  if (n <= 0) return 1;
  return Math.max(1, Math.floor((n + 1) / 2));
}

/** 与旧版 team_need_label 一致；n<=0 时显示 到0/0（空队不误导） */
export function teamNeedLabel(nAll, doneN) {
  return `到${doneN}/${teamNeed(nAll)}`;
}

/**
 * 查表得到一次掷骰的落点链。
 * @param {string} team 队伍
 * @param {number|null} pos 当前 pos（null=停机坪）
 * @param {'base'|'ready'|'ring'|'runway'} phase 当前阶段
 * @param {number} v 骰子点数（1..12，加速/磁铁后可能超 6）
 */
export function lookupMove(team, pos, phase, v) {
  const byTeam = MOVES.moves[team];
  if (!byTeam) return { steps: [], done: false, takeoff: false };

  const key = phase === 'base' ? 'base'
    : phase === 'ready' ? 'ready'
      : String(pos);

  const per = byTeam[key];
  if (!per) return { steps: [], done: false, takeoff: false };

  // 骰子最大 6，但加速×2 可到 12；超出表范围按 12 处理
  const vv = Math.min(12, Math.max(1, v));
  return per[String(vv)] || { steps: [], done: false, takeoff: false };
}

/** pos 对应的像素坐标（pos=111 用终点格） */
export function posCoord(team, pos) {
  const arr = MOVES.coords[team];
  if (pos >= POS_DONE) {
    return arr[POS_DONE - 1] || arr[arr.length - 1];
  }
  if (pos < 0) return arr[0];
  return arr[pos] || arr[arr.length - 1];
}

/** 停机坪第 slot 个槽位的像素坐标 */
export function baseSlot(team, slot) {
  const slots = GEO.base_slots[team] || [];
  return slots[slot % Math.max(1, slots.length)] || { x: 0, y: 0 };
}

/** 起飞待命点的像素坐标 */
export function startPad(team) {
  const p = MOVES.start_pad[team] || [0, 0];
  return { x: p[0], y: p[1] };
}

/** 环形全局格号：本队相对偏移 → 全局下标 */
export function ringIndex(team, off) {
  if (off == null || off < 0) return -1;   // 停机坪/终点不在环上，用 -1 表示「无位置」
  const entry = GEO.entry_idx[team] ?? 0;
  return (entry + off) % RING_N;
}

/**
 * 前方判定：只有目标在本队前方半圈以内才可击落。
 * d = 0 视为同格（撞机，不算前方）；0 < d <= 半圈 才是前方。
 */
export function isAhead(attacker, target) {
  if (!attacker || !attacker.plane || !target || !target.plane) return false;
  // 停机坪 pos=null、终点 pos=111 都不在环上，ringIndex 会返回 -1
  const ai = ringIndex(attacker.team, attacker.plane.pos);
  const ti = ringIndex(target.team, target.plane.pos);
  if (ai < 0 || ti < 0) return false;
  const d = (ti - ai + RING_N) % RING_N;
  return d > 0 && d <= Math.floor(RING_N / 2);
}

/** 是否已起飞（可被击落 / 可击落别人） */
export function isAirborne(p) {
  if (!p || !p.plane) return false;
  if (p.done) return false;
  return ['ready', 'ring', 'runway'].includes(p.plane.ph);
}

export const ITEMS = GEO.items;
export const ITEM_ORDER = GEO.item_order;
export const AUTO_BUY_ORDER = GEO.auto_buy_order;
export const AUTO_ITEM_CAP = GEO.auto_item_cap;
export const FX_DUR = GEO.fx_dur;
export const FX_PRIO = GEO.fx_prio;
export const COMBO_NEED = GEO.combo_need;
export const COMBO_MAX = GEO.combo_max;
