/**
 * 规则一致性测试：网页版引擎 vs 旧版 exe 的已知行为。
 *
 * 这些断言值不是随手写的，全部来自旧版真实运行结果：
 *   - 4人队 2 人到即胜、6人队 3 人到即胜、1人队 1 人到即胜
 *   - 停机坪 5/6 均可起飞
 *   - 直道口 off=92 下一步进跑道
 *   - 终点必须正好踩到，多余步数反弹（pos=108 掷 6 停在 108）
 *   - 前方半圈内才能击落，背后偷袭无效
 */
import Game, { fallbackQuestion, PHASE } from '../server/game.js';
import {
  teamNeed, lookupMove, ringIndex, isAhead, isAirborne, GEO,
  RING_N, POS_DONE, CHARS_PER_ROLL,
} from '../server/rules.js';

let pass = 0, fail = 0;
const fails = [];

function ck(tag, cond, detail = '') {
  if (cond) { pass++; console.log(`  ✓ ${tag}`); }
  else { fail++; fails.push(tag); console.log(`  ✗ ${tag}  ${detail}`); }
}

function mkGame(opts = {}) {
  // 固定随机源，让测试可复现
  let s = 42;
  const rnd = () => { s = (s * 1103515245 + 12345) % 2147483648; return s / 2147483648; };
  const g = new Game({
    random: rnd,
    rpsRandom: rnd,
    questionProvider: null,
    ...opts,
  });
  return g;
}

function addN(g, team, n, namePrefix = 'P') {
  const ps = [];
  for (let i = 0; i < n; i++) {
    const p = g.addPlayer(`${namePrefix}${i + 1}`, null);
    // 强制指定队伍（addPlayer 会自动分配，测试里需要确定性）
    p.team = team;
    p.slot = i;
    ps.push(p);
  }
  return ps;
}

console.log('='.repeat(66));
console.log('W. 网页版规则一致性');
console.log('='.repeat(66));

// ---------- W1 半数取胜门槛 ----------
console.log('\nW1. 每队需要几人到达（一半，向上取整）');
const cases = [
  [1, 1], [2, 1], [3, 2], [4, 2], [5, 3], [6, 3], [7, 4], [8, 4],
  [9, 5], [10, 5], [20, 10],
];
for (const [n, want] of cases) {
  ck(`${n} 人队需 ${want} 人`, teamNeed(n) === want, `got ${teamNeed(n)}`);
}
ck('teamNeed(0) 不崩且为 1', teamNeed(0) === 1);
ck('全区间为 ceil(n/2)', Array.from({ length: 20 }, (_, i) => teamNeed(i + 1))
  .every((v, i) => v === Math.max(1, Math.floor((i + 2) / 2))));

// ---------- W2 移动表关键规则 ----------
console.log('\nW2. 移动规则（查表与旧版一致）');
const m1 = lookupMove('red', null, 'base', 3);
ck('停机坪掷3 不起飞', m1.steps.length === 0 && m1.takeoff === false);
const m2 = lookupMove('red', null, 'base', 6);
ck('停机坪掷6 起飞', m2.takeoff === true && m2.ready === true);
const m3 = lookupMove('red', null, 'base', 5);
ck('停机坪掷5 也能起飞（旧版把5当6）', m3.takeoff === true);

const straight = lookupMove('red', 92, 'ring', 6);
ck('直道口 off=92 掷6 进跑道（不是绕圈）',
  straight.steps[0] === 100, `第一步 ${straight.steps[0]}`);

const bounce = lookupMove('red', 108, 'runway', 6);
ck('跑道 pos=108 掷6 反弹回 108',
  bounce.steps[bounce.steps.length - 1] === 108, `末步 ${bounce.steps.at(-1)}`);
ck('反弹路径确实先到终点再退回',
  bounce.steps.includes(POS_DONE), `path ${bounce.steps}`);

const exact = lookupMove('red', 99, 'ring', 12);
ck('pos=99 掷12 正好到达终点', exact.done === true && exact.steps.at(-1) === POS_DONE);

// ---------- W3 环形几何与前方判定 ----------
console.log('\nW3. 前方判定');
ck('ringIndex(red,0) 等于入口格', ringIndex('red', 0) === GEO.entry_idx.red);
const fake = (team, pos, done = false) => ({ team, done, plane: { ph: pos == null ? 'base' : 'ring', pos } });
const a = fake('red', 10);
ck('正前方 +1 可击落', isAhead(a, fake('blue', 86)) === true);
ck('同格不算前方', isAhead(a, fake('blue', 85)) === false);
ck('正后方不可击落', isAhead(a, fake('blue', 84)) === false);
ck('半圈边界 +50 算前方', isAhead(a, fake('blue', 35)) === true);
ck('过半圈 +51 不算前方', isAhead(a, fake('blue', 36)) === false);
ck('停机坪目标不可被击落', isAhead(a, fake('blue', null)) === false);

// ---------- W4 起飞状态 ----------
console.log('\nW4. 已起飞判定');
ck('base 不算起飞', isAirborne(fake('red', null)) === false);
ck('ready 算起飞', isAirborne({ team: 'red', done: false, plane: { ph: 'ready', pos: null } }) === true);
ck('ring 算起飞', isAirborne(fake('red', 5)) === true);
ck('done 不算起飞', isAirborne({ team: 'red', done: true, plane: { ph: 'done', pos: POS_DONE } }) === false);

// ---------- W5 打字换掷骰 ----------
console.log('\nW5. 打 5 字换一次掷骰');
const g = mkGame(); g.phase = 'play';
const p = g.addPlayer('甲', null);
g.onHits(p, 4);
ck('打 4 字 queue=0', p.queue === 0, `queue=${p.queue}`);
g.onHits(p, 1);
ck('第 5 字 queue=1', p.queue === 1, `prog=${p.prog} queue=${p.queue}`);
g.onHits(p, 11);
ck('再打 11 字 → 累计 3 次 + 余 1',
  p.queue === 3 && p.prog === 1, `prog=${p.prog} queue=${p.queue}`);
ck('CHARS_PER_ROLL=5', CHARS_PER_ROLL === 5);

// ---------- W6 半数取胜真实流程 ----------
console.log('\nW6. 到达与获胜');
const g6 = mkGame(); g6.phase = 'play';
const reds = addN(g6, 'red', 4);
const blues = addN(g6, 'blue', 4);
reds[0].done = true; reds[0].plane.ph = PHASE.DONE; reds[0].plane.pos = POS_DONE;
g6.checkWin();
ck('4人队 1 人到 → 未胜', g6.phase === 'play', `phase=${g6.phase}`);
reds[1].done = true; reds[1].plane.ph = PHASE.DONE; reds[1].plane.pos = POS_DONE;
g6.checkWin();
ck('4人队 2 人到 → 获胜', g6.phase === 'over' && g6.winner?.team === 'red',
  `phase=${g6.phase} winner=${g6.winner?.team}`);
ck('winner 带 need/total', g6.winner?.need === 2 && g6.winner?.total === 4);
ck('winner members 只含到达者', g6.winner?.members.length === 2);

const g1 = mkGame(); g1.phase = 'play';
const solo = addN(g1, 'red', 1);
solo[0].done = true; solo[0].plane.ph = PHASE.DONE; solo[0].plane.pos = POS_DONE;
g1.checkWin();
ck('1人队 1 人到即胜（旧版会卡死）', g1.phase === 'over');

// ---------- W7 撞机 + 护盾 ----------
console.log('\nW7. 撞机与护盾');
const gc = mkGame(); gc.phase = 'play';
const r = gc.addPlayer('红甲', null); r.team = 'red'; r.slot = 0;
const b = gc.addPlayer('蓝乙', null); b.team = 'blue'; b.slot = 0;
r.plane.ph = 'ring'; r.plane.pos = 10;
b.plane.ph = 'ring'; b.plane.pos = 10;
// 构造同格（用全局格号一致的 pos）
const sameGlobal = (() => {
  for (let bp = 0; bp < RING_N; bp++) {
    if (ringIndex('blue', bp) === ringIndex('red', 10)) return bp;
  }
  return null;
})();
b.plane.pos = sameGlobal;
gc.resolveCollision(r);
ck('同格撞机 → 对方回停机坪', b.plane.ph === PHASE.BASE && b.done === false,
  `ph=${b.plane.ph}`);
ck('撞机者 +1 击杀', (gc.kills.get(r.pid) || 0) === 1);
ck('撞机者 +1 代币', r.coin >= 1, `coin=${r.coin}`);
ck('被击落记录凶手', gc.killBy.get(b.pid) === r.pid);

// 护盾挡下
b.items.shield = 1;
b.plane.ph = 'ring'; b.plane.pos = sameGlobal;
const coinBefore = r.coin;
gc.resolveCollision(r);
ck('护盾挡下 → 目标仍在环上', b.plane.ph === 'ring', `ph=${b.plane.ph}`);
ck('护盾被消耗', (b.items.shield || 0) === 0);
ck('护盾挡下不加代币', r.coin === coinBefore, `${coinBefore} -> ${r.coin}`);

// ---------- W8 击落不回停机坪的边界 ----------
console.log('\nW8. Combo 只打前方已起飞敌机');
const gg = mkGame(); gg.phase = 'play'; gg.comboEnable = true; gg.comboChance = 1;
const me = gg.addPlayer('我', null); me.team = 'red'; me.slot = 0;
me.plane.ph = 'ring'; me.plane.pos = 10;
const front = gg.addPlayer('前', null); front.team = 'blue'; front.slot = 0;
front.plane.ph = 'ring'; front.plane.pos = 86;
const back = gg.addPlayer('后', null); back.team = 'blue'; back.slot = 1;
back.plane.ph = 'ring'; back.plane.pos = 84;
const onBase = gg.addPlayer('坪', null); onBase.team = 'blue'; onBase.slot = 2;
onBase.plane.ph = PHASE.BASE;
const mate = gg.addPlayer('友', null); mate.team = 'red'; mate.slot = 1;
mate.plane.ph = 'ring'; mate.plane.pos = 20;

const hit = gg.onCombo(me);
ck('只打到前方敌机', hit && hit.name === '前', `hit=${hit?.name}`);
ck('不会打后方敌机', back.plane.ph === 'ring');
ck('不会打停机坪敌机', onBase.plane.ph === PHASE.BASE);
ck('不会打同队', mate.plane.ph === 'ring');

// 无目标时安全
const gg2 = mkGame(); gg2.phase = 'play'; gg2.comboChance = 1;
const only = gg2.addPlayer('孤', null); only.team = 'red'; only.slot = 0;
only.plane.ph = 'ring'; only.plane.pos = 0;
ck('无目标时返回 null 不崩', gg2.onCombo(only) === null);

// ---------- W9 道具自动购买 ----------
console.log('\nW9. 道具自动兑换');
const gi = mkGame(); gi.phase = 'play';
const ip = gi.addPlayer('币', null); ip.team = 'red'; ip.slot = 0;
ip.coin = 3;
gi.tryAutoShop(ip);
ck('3 币 → 自动兑换护盾（最贵优先）', (ip.items.shield || 0) === 1, `items=${JSON.stringify(ip.items)}`);
ck('3 币花光', ip.coin === 0, `coin=${ip.coin}`);

const ip2 = gi.addPlayer('币2', null); ip2.team = 'red'; ip2.slot = 1;
ip2.coin = 2;
gi.tryAutoShop(ip2);
ck('2 币买不起护盾(3) → 买加速(2)', (ip2.items.speed || 0) === 1);

const ip3 = gi.addPlayer('币3', null); ip3.team = 'red'; ip3.slot = 2;
ip3.coin = 1;
gi.tryAutoShop(ip3);
ck('1 币不够最便宜(2) → 不兑换', Object.keys(ip3.items).length === 0 && ip3.coin === 1);

const ip4 = gi.addPlayer('币4', null); ip4.team = 'red'; ip4.slot = 3;
ip4.coin = 100;
gi.tryAutoShop(ip4);
ck('每种道具上限 2 个', (ip4.items.shield || 0) <= 2 && (ip4.items.speed || 0) <= 2
  && (ip4.items.magnet || 0) <= 2, `items=${JSON.stringify(ip4.items)}`);

// ---------- W10 守护机制 ----------
console.log('\nW10. 守护机制');
const gd = mkGame(); gd.phase = 'play';
const gP = gd.addPlayer('守护者', null); gP.team = 'red'; gP.slot = 0;
gP.done = true; gP.plane.ph = PHASE.DONE; gP.plane.pos = POS_DONE;
const gT = gd.addPlayer('靶子', null); gT.team = 'blue'; gT.slot = 0;
gT.done = true; gT.plane.ph = PHASE.DONE; gT.plane.pos = POS_DONE;

gd.onHits(gP, 5);
const st = gd.gd.get(gP.pid);
ck('到达后打 5 字触发答题', st && st.st === 'question', `st=${st?.st}`);
ck('题目已出', typeof st.q === 'string' && st.q.length > 0, `q=${st.q}`);
ck('答案不为空（服务端持有）', typeof st.a === 'boolean');

const state = gd.stateFor(gP.pid);
ck('state 不泄露正确答案', state.gd && !('a' in state.gd), `gd=${JSON.stringify(state.gd)}`);

gd.gdAnswer(gP, st.id, !st.a);
ck('答错 → 守护结束', gd.gd.get(gP.pid).st === 'done'
  && gd.gd.get(gP.pid).result === 'wrong');

// 第二名到达者答对 → 进入猜拳
const g2p = gd.addPlayer('守护者2', null); g2p.team = 'red'; g2p.slot = 1;
g2p.done = true; g2p.plane.ph = PHASE.DONE; g2p.plane.pos = POS_DONE;
gd.onHits(g2p, 5);
const st2 = gd.gd.get(g2p.pid);
gd.gdAnswer(g2p, st2.id, st2.a);
const st2b = gd.gd.get(g2p.pid);
ck('答对 → 进入猜拳', st2b.st === 'rps', `st=${st2b.st}`);
ck('选中的是已到达的敌方', st2b.target === gT.pid, `target=${st2b.target}`);

// 猜拳胜利 → 对方回停机坪
gd.rpsRandom = () => 0; // 敌方固定出石头(0)
const winId = st2b.id;
gd.gdPick(g2p, winId, 2); // 我出布(2) 胜石头
ck('猜拳胜利 → 敌方回停机坪', gT.plane.ph === PHASE.BASE && gT.done === false,
  `ph=${gT.plane.ph} done=${gT.done}`);
ck('敌方 pos 清空', gT.plane.pos === null);
ck('猜拳结果标记 win', gd.gd.get(g2p.pid).result === 'win');

// 平局保持 rps
const gd3 = mkGame(); gd3.phase = 'play';
const d1 = gd3.addPlayer('平1', null); d1.team = 'red'; d1.slot = 0;
d1.done = true; d1.plane.ph = PHASE.DONE; d1.plane.pos = POS_DONE;
const d2 = gd3.addPlayer('平2', null); d2.team = 'blue'; d2.slot = 0;
d2.done = true; d2.plane.ph = PHASE.DONE; d2.plane.pos = POS_DONE;
gd3.onHits(d1, 5);
const s3 = gd3.gd.get(d1.pid);
gd3.gdAnswer(d1, s3.id, s3.a);
gd3.rpsRandom = () => 2 / 3; // 敌方出布(2)：floor(2/3*3)=2
gd3.gdPick(d1, s3.id, 2); // 我也出布 → 平局
ck('平局仍在 rps 状态可重选', gd3.gd.get(d1.pid).st === 'rps');
gd3.gdPick(d1, s3.id, 0); // 石头 vs 布 → 输
ck('再选石头落败', gd3.gd.get(d1.pid).result === 'lose');

// 无敌方到达者
const gd4 = mkGame(); gd4.phase = 'play';
const lone = gd4.addPlayer('孤守', null); lone.team = 'red'; lone.slot = 0;
lone.done = true; lone.plane.ph = PHASE.DONE; lone.plane.pos = POS_DONE;
gd4.onHits(lone, 5);
const s4 = gd4.gd.get(lone.pid);
gd4.gdAnswer(lone, s4.id, s4.a);
ck('答对但无对手 → no_target', gd4.gd.get(lone.pid).result === 'no_target');

// 多次机会在当前答题结束后依次触发
const gd5 = mkGame(); gd5.phase = 'play';
const once = gd5.addPlayer('多次', null); once.team = 'red'; once.slot = 0;
once.done = true; once.plane.ph = PHASE.DONE; once.plane.pos = POS_DONE;
gd5.onHits(once, 4);
ck('不足 5 字不出题', !gd5.gd.has(once.pid));
gd5.onHits(once, 12);
ck('累计 16 字保留两个等待机会及余 1 字', gd5.gdPending.get(once.pid) === 2 && gd5.gdProgress.get(once.pid) === 1);
for (let i = 0; i < 3; i++) {
  const s = gd5.gd.get(once.pid);
  ck(`第 ${i + 1} 次机会开始`, s?.st === 'question' && s.id === i + 1);
  gd5.gdAnswer(once, s.id, !s.a);
  gd5.tick((gd5.now + 2.3) * 1000);
}
ck('机会全部消费且不重复触发', gd5.gdSeq === 3 && gd5.gdPending.get(once.pid) === 0);
gd5.onHits(once, 4);
ck('余数字数可累积获得新机会', gd5.gdSeq === 4);
gd5.knockDown(gT, once, 'guard');
ck('离开终点清除守护和余数', !gd5.gd.has(once.pid) && !gd5.gdPending.has(once.pid) && !gd5.gdProgress.has(once.pid));

const endGame = mkGame(); endGame.phase = 'play';
const endPlayer = endGame.addPlayer('终局', null);
endPlayer.done = true; endPlayer.plane.ph = PHASE.DONE; endPlayer.plane.pos = POS_DONE;
endGame.onHits(endPlayer, 10);
const endId = endGame.gd.get(endPlayer.pid).id;
endGame.checkWin();
endGame.gdAnswer(endPlayer, endId, true);
endGame.tick(100000);
ck('比赛结束清除机会并拒绝后续答题', endGame.phase === 'over' && !endGame.gd.has(endPlayer.pid) && !endGame.gdPending.has(endPlayer.pid) && endGame.gdSeq === 1);

const arrived = mkGame(); arrived.phase = 'play';
const ap = arrived.addPlayer('到达', null); ap.team = 'red';
for (let i = 0; i < 2; i++) arrived.addPlayer(`队友${i}`, null).team = 'red';
arrived.onHits(ap, 4);
arrived.arriveDone(ap);
ck('到达终点不自动出题且之前的字不计入守护', !arrived.gd.has(ap.pid) && arrived.phase === 'play');
arrived.onHits(ap, 1);
ck('到达后首字不足以出题', !arrived.gd.has(ap.pid));

// ---------- W11 内置题库 ----------
console.log('\nW11. 内置题库');
const fq = fallbackQuestion(() => 0);
ck('题库出题结构完整', typeof fq.q === 'string' && typeof fq.a === 'boolean' && fq.why);
ck('题库标记 src=fallback', fq.src === 'fallback');

// ---------- W12 天梯榜 ----------
console.log('\nW12. 天梯榜');
const gl = mkGame(); gl.phase = 'play';
const l1 = gl.addPlayer('杀神', null); l1.team = 'red'; l1.slot = 0;
const l2 = gl.addPlayer('普通', null); l2.team = 'blue'; l2.slot = 0;
gl.kills.set(l1.pid, 7); gl.kills.set(l2.pid, 2);
const st12 = gl.stateFor(l1.pid);
ck('榜只含 k>0 的人', st12.lad.length === 2, `len=${st12.lad.length}`);
ck('按击杀降序', st12.lad[0].k === 7 && st12.lad[0].n === '杀神');
ck('榜首带队伍字段', st12.lad[0].t === 'red');

const gl2 = mkGame(); gl2.phase = 'play';
gl2.addPlayer('零杀', null);
const st13 = gl2.stateFor([...gl2.players.values()][0].pid);
ck('0 杀不入榜', st13.lad.length === 0);

// ---------- 汇总 ----------
console.log('\n' + '='.repeat(66));
if (fail === 0) {
  console.log(`ALL PASS —— ${pass} 项断言全部通过`);
} else {
  console.log(`FAILED ${fail} 项：${fails.join(' / ')}`);
  console.log(`通过 ${pass} 项`);
  process.exitCode = 1;
}
