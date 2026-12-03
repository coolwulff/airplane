/**
 * 守护答题 + 猜拳 的浏览器端到端验证。
 *
 * 为什么要 DEBUG_CMD=1：靠打字把学生推到终点要几十轮，而且「一队到达半数即获胜」
 * 往往先结算掉，守护根本触发不到。这里用 debug_team / debug_set / debug_gdq / debug_rps
 * 把局面摆成确定的：
 *   红队 5 人（need=3），蓝队 3 人（need=2）
 *   → 蓝队阿蓝先到（1/2，不赢）成为靶子
 *   → 红队小明到达（1/3，不赢）→ 自动弹守护 → 答对 → 猜拳（敌方固定出石头）→ 出布赢 → 阿蓝回停机坪
 *   → 红队小红到达（2/3，不赢）→ 弹守护 → 故意答错 → 守护直接结束、不进猜拳
 *
 * 覆盖点：
 *   1. 到达终点后学生端「自动」弹答题窗
 *   2. 题目非空，state 里不泄露正确答案
 *   3. 答对 → 自动切到猜拳，对手名是敌方到达者
 *   4. 猜拳胜利 → 靶子被打回停机坪、挑战者 +1 击杀
 *   5. 答错 → 守护结束且不进入猜拳
 *   6. 守护窗只会弹一次（gdUsed 去重）
 */
import { chromium } from 'playwright';
import WebSocket from 'ws';
import { setTimeout as delay } from 'node:timers/promises';
import { readFileSync, mkdirSync } from 'node:fs';

const BASE = 'http://127.0.0.1:8642';
mkdirSync('shots', { recursive: true });
const TOKEN = readFileSync('teacher_token.txt', 'utf-8').trim();

const ck = [];
function check(name, ok, extra = '') {
  ck.push({ name, ok, extra });
  console.log(`  ${ok ? '✓' : '✗'} ${name}${extra ? `  ${extra}` : ''}`);
}

// ---------- 教师端页面（旁观者） ----------
const b = await chromium.launch();
const errs = [];
const tctx = await b.newContext({ viewport: { width: 1400, height: 900 } });
const t = await tctx.newPage();
t.on('pageerror', (e) => errs.push('[T]' + e.message));
t.on('dialog', (d) => d.accept());
await t.goto(`${BASE}/teacher`, { waitUntil: 'domcontentloaded' });
await delay(700);
await t.fill('#tokenInput', TOKEN, { timeout: 20000 });
await t.click('#loginBtn', { noWaitAfter: true });
await delay(900);
const loginTxt = (await t.textContent('#loginState')) || '';
check('教师登录成功', /已登录/.test(loginTxt), loginTxt.trim());

// 教师命令走纯 WS（页面上按钮太多，直接打协议更稳）
const tws = new WebSocket('ws://127.0.0.1:8642/ws');
const replies = [];
tws.on('message', (buf) => {
  const m = JSON.parse(buf.toString());
  if (m.t === 'teacher' && m.cmd) {
    const i = replies.findIndex((r) => r.cmd === m.cmd && !r.done);
    if (i >= 0) { replies[i].done = true; clearTimeout(replies[i].timer); replies[i].res(m); }
  }
});
await new Promise((r) => tws.on('open', r));
tws.send(JSON.stringify({ t: 'join', name: '教师', spectator: true }));
await delay(300);

function tc(cmd, extra = {}) {
  return new Promise((res, rej) => {
    const rec = { cmd, res, done: false };
    rec.timer = setTimeout(() => { if (!rec.done) { rec.done = true; rej(new Error(`teacher ${cmd} 超时`)); } }, 8000);
    replies.push(rec);
    tws.send(JSON.stringify({ t: 'teacher', token: TOKEN, cmd, ...extra }));
  });
}

// ---------- 学生 1：小明（真实 3D 页面） ----------
const sctx = await b.newContext({ viewport: { width: 1280, height: 780 } });
const p1 = await sctx.newPage();
p1.on('pageerror', (e) => errs.push('[S]' + e.message));
await p1.goto(BASE, { waitUntil: 'domcontentloaded' });
await delay(300);
await p1.evaluate(() => { localStorage.clear(); sessionStorage.clear(); });
await p1.goto(BASE, { waitUntil: 'domcontentloaded' });
await delay(500);
await p1.fill('#nameInput', '小明', { timeout: 20000 });
await p1.click('#joinBtn', { noWaitAfter: true });
await delay(1300);
const ming = await p1.evaluate(() => {
  const s = window.__lastState;
  const q = s && s.planes.find((x) => x.n === '小明');
  return q ? { i: q.i, tm: q.tm } : null;
});
check('小明加入成功', !!ming && ming.i > 0, JSON.stringify(ming));

// ---------- 其余学生：纯 WS，只用来凑人数 ----------
function mkBot(name) {
  return new Promise((resolve) => {
    const ws = new WebSocket('ws://127.0.0.1:8642/ws');
    const bot = { name, ws, st: null, ev: {}, done: false };
    ws.on('message', (buf) => {
      const m = JSON.parse(buf.toString());
      if (m.t === 'state') bot.st = m;
      if (m.t === 'gd_q') bot.ev.q = m;
      if (m.t === 'gd_rps') bot.ev.rps = m;
      if (m.t === 'gd_end') { bot.ev.end = m; bot.done = true; }
    });
    ws.on('open', () => { ws.send(JSON.stringify({ t: 'join', name })); setTimeout(() => resolve(bot), 650); });
  });
}
const bots = {};
for (const n of ['小红', '小刚', '丁丁', '冬冬', '阿蓝', '小蓝', '蓝蓝']) bots[n] = await mkBot(n);

const pids = await p1.evaluate(() => {
  const s = window.__lastState;
  return Object.fromEntries(s.planes.map((x) => [x.n, { i: x.i, tm: x.tm }]));
});
console.log('初始座位 =', JSON.stringify(pids));

// ---------- 开局 ----------
// 先重置：上一轮测试可能留下 phase=play 与 gdUsed 记录（守护每人每局只触发一次），
// 不清会把本轮全部断言带脏。reset 只清离线座位，所有机器人都在线，不受影响。
const rReset = await tc('reset');
check('开局前重置成功', rReset.ok === true, JSON.stringify(rReset));
await delay(500);
check('重置后回到大厅', (await p1.evaluate(() => window.__lastState.ph)) === 'lobby');
check('开局成功', (await tc('start')).ok === true);
await delay(400);

// ---------- 摆队伍：红 5（小明+小红+小刚+丁丁+冬冬），蓝 3（阿蓝+小蓝+蓝蓝） ----------
for (const n of ['小红', '小刚', '丁丁', '冬冬']) await tc('debug_team', { pid: pids[n].i, team: 'red' });
for (const n of ['阿蓝', '小蓝', '蓝蓝']) await tc('debug_team', { pid: pids[n].i, team: 'blue' });
await delay(400);

const teams = await p1.evaluate(() => {
  const s = window.__lastState;
  return { all: s.planes.map((x) => ({ n: x.n, tm: x.tm })), ph: s.ph };
});
const redN = teams.all.filter((x) => x.tm === 'red').length;
const blueN = teams.all.filter((x) => x.tm === 'blue').length;
console.log('分队 =', `红${redN} 蓝${blueN}`, JSON.stringify(teams.all));
check('红队 5 人（need=3）', redN === 5, `red=${redN}`);
check('蓝队 3 人（need=2）', blueN === 3, `blue=${blueN}`);

// ---------- 蓝队靶子先到终点（1/2 不赢） ----------
check('阿蓝到达终点', (await tc('debug_set', { pid: pids['阿蓝'].i, pos: 'done' })).ok === true);
await delay(500);
const stBlue = await p1.evaluate(() => {
  const s = window.__lastState;
  return { ph: s.ph, win: s.win, a: s.planes.find((x) => x.n === '阿蓝') };
});
check('1 人到达不判胜（仍在 play）', stBlue.ph === 'play' && !stBlue.win, `ph=${stBlue.ph}`);
check('阿蓝确实停在终点', !!stBlue.a && stBlue.a.ph === 'done', JSON.stringify(stBlue.a && { ph: stBlue.a.ph, pos: stBlue.a.pos }));

// ---------- 固定猜拳敌方出石头(0) → 小明出布必赢 ----------
const rRps = await tc('debug_rps', { v: 0 });
check('猜拳敌方固定为石头', rRps.ok === true, JSON.stringify(rRps));

// ---------- 红队小明到达（1/3 不赢）→ 应自动弹守护 ----------
check('小明到达终点', (await tc('debug_set', { pid: ming.i, pos: 'done' })).ok === true);

// 等守护窗出现，并且题目已真正到达（AI 出题是异步的，先弹窗再填题）
let gdUp = null;
for (let i = 0; i < 60; i++) {
  await delay(200);
  gdUp = await p1.evaluate(() => {
    const el = document.getElementById('guard');
    const s = window.__lastState;
    return {
      open: !el.classList.contains('hidden'),
      q: document.getElementById('gdQuestion').textContent,
      answerRow: !document.getElementById('gdAnswerRow').classList.contains('hidden'),
      rps: !document.getElementById('gdRps').classList.contains('hidden'),
      btnsEnabled: [...document.querySelectorAll('#gdAnswerRow button')].some((x) => !x.disabled),
      gd: s && s.gd ? { st: s.gd.st, hasA: 'a' in s.gd, src: s.gd.src, left: s.gd.left } : null,
      ph: s && s.ph,
    };
  });
  if (gdUp.open && (gdUp.q || '').length > 6 && gdUp.q !== '出题中…' && gdUp.btnsEnabled) break;
}
check('到达后自动弹出守护窗', !!gdUp && gdUp.open === true, JSON.stringify(gdUp && gdUp.gd));
check('先显示答题区、不是猜拳', !!gdUp && gdUp.answerRow === true && gdUp.rps === false);
check('题目已真正填充（不是「出题中…」占位）',
  !!gdUp && (gdUp.q || '').length > 6 && gdUp.q !== '出题中…', `q=${gdUp && gdUp.q}`);
check('守护阶段是 question', !!gdUp && gdUp.gd && gdUp.gd.st === 'question', JSON.stringify(gdUp && gdUp.gd));
check('state 的 gd 不泄露正确答案', !!gdUp && gdUp.gd && gdUp.gd.hasA === false, JSON.stringify(gdUp && gdUp.gd));
await p1.screenshot({ path: 'shots/20-guard-question.png' });

// ---------- 服务端侧核对题目来源 ----------
const gdq = await tc('debug_gdq', { pid: ming.i });
console.log('题目 =', gdq.q, '| 答案 =', gdq.a, '| 来源 =', gdq.src);
check('服务端已记录题目与答案', gdq.ok && typeof gdq.a === 'boolean' && (gdq.q || '').length > 2, `src=${gdq.src}`);
check('题目来源是 AI 或内置题库', gdq.src === 'ai' || gdq.src === 'fallback', gdq.src);

// ---------- 点「答对」 ----------
await p1.evaluate((ans) => {
  const want = ans === true ? 'true' : 'false';
  const btn = [...document.querySelectorAll('#gdAnswerRow button')].find((x) => x.dataset.ans === want);
  if (btn) btn.click();
}, gdq.a);
await delay(1400);

const afterAns = await p1.evaluate(() => ({
  open: !document.getElementById('guard').classList.contains('hidden'),
  rps: !document.getElementById('gdRps').classList.contains('hidden'),
  answerRow: !document.getElementById('gdAnswerRow').classList.contains('hidden'),
  enemyName: document.getElementById('gdEnemyName').textContent,
  mine: document.getElementById('gdMine').textContent,
  enemy: document.getElementById('gdEnemy').textContent,
  timer: document.getElementById('guardTimer').textContent,
}));
check('答对后自动切到猜拳界面', afterAns.rps === true, JSON.stringify(afterAns));
check('猜拳对手名已显示', (afterAns.enemyName || '').length >= 2, `对手=${afterAns.enemyName}`);
check('猜拳双方初始都是 ❔', afterAns.mine === '❔' && afterAns.enemy === '❔', `${afterAns.mine}/${afterAns.enemy}`);
check('猜拳倒计时在走', /^\d+$/.test(afterAns.timer || ''), `left=${afterAns.timer}`);
await p1.screenshot({ path: 'shots/21-guard-rps-ready.png' });

// ---------- 出布（2）赢石头（0） ----------
await p1.evaluate(() => {
  const btn = [...document.querySelectorAll('#gdPickRow button')].find((x) => x.dataset.pick === '2');
  if (btn) btn.click();
});
await delay(900);
const rps = await p1.evaluate(() => ({
  mine: document.getElementById('gdMine').textContent,
  enemy: document.getElementById('gdEnemy').textContent,
  result: document.getElementById('gdRpsResult').textContent,
}));
console.log('猜拳 =', JSON.stringify(rps));
check('我方显示布 🖐', rps.mine === '🖐', rps.mine);
check('敌方显示石头 ✊', rps.enemy === '✊', rps.enemy);
check('提示语说明获胜', /你赢了/.test(rps.result || ''), rps.result);
await p1.screenshot({ path: 'shots/22-guard-rps-win.png' });

await delay(600);
const endTxt = await p1.evaluate(() => ({
  end: document.getElementById('gdEnd').textContent,
  shown: !document.getElementById('gdEnd').classList.contains('hidden'),
}));
check('结算文案为猜拳获胜', /猜拳获胜/.test(endTxt.end || ''), `shown=${endTxt.shown} end=${endTxt.end}`);
await p1.screenshot({ path: 'shots/23-guard-end.png' });

// ---------- 靶子被打回停机坪 ----------
await delay(700);
const afterWin = await p1.evaluate(() => {
  const s = window.__lastState;
  const f = (n) => { const q = s.planes.find((x) => x.n === n); return q && { tm: q.tm, ph: q.ph, pos: q.pos, done: q.done, k: q.k, c: q.c }; };
  return { ph: s.ph, win: s.win, blue: f('阿蓝'), ming: f('小明'), lad: s.lad };
});
console.log('结算后 =', JSON.stringify(afterWin));
check('阿蓝被打回停机坪', !!afterWin.blue && afterWin.blue.ph === 'base' && afterWin.blue.pos == null, JSON.stringify(afterWin.blue));
check('小明记 1 次击杀', !!afterWin.ming && afterWin.ming.k === 1, `k=${afterWin.ming && afterWin.ming.k}`);
check('小明自己仍在终点', !!afterWin.ming && afterWin.ming.ph === 'done', afterWin.ming && afterWin.ming.ph);
check('此局未结束（红 1/3 蓝 0/2）', afterWin.ph === 'play' && !afterWin.win, `ph=${afterWin.ph}`);

// ---------- 答错分支：小红到达（红 2/3 不赢）→ 答错 → 结束且不进猜拳 ----------
// 先把靶子放回终点，若答错仍进猜拳就能被发现
await tc('debug_set', { pid: pids['阿蓝'].i, pos: 'done' });
await delay(300);

check('小红到达终点', (await tc('debug_set', { pid: pids['小红'].i, pos: 'done' })).ok === true);

// 从小红自己的 state 里拿守护 id 与题目
let redGd = null;
for (let i = 0; i < 30; i++) {
  await delay(200);
  if (bots['小红'].st && bots['小红'].st.gd && bots['小红'].st.gd.q) { redGd = bots['小红'].st.gd; break; }
}
const redPh = await p1.evaluate(() => window.__lastState.ph);
check('小红到达后仍是 play（未判胜）', redPh === 'play', `ph=${redPh}`);
check('小红也收到守护题', !!redGd && (redGd.q || '').length > 2, JSON.stringify(redGd && { st: redGd.st, q: redGd.q.slice(0, 20) }));

if (redGd) {
  const gq2 = await tc('debug_gdq', { pid: pids['小红'].i });
  const wrong = gq2.a === true ? false : true;
  bots['小红'].ws.send(JSON.stringify({ t: 'gd_ans', id: redGd.id, a: wrong }));
}
await delay(900);

const redEnd = bots['小红'].ev.end;
const redRps = bots['小红'].ev.rps;
check('答错后守护结束', !!redEnd && redEnd.result === 'wrong', JSON.stringify(redEnd));
check('答错不进猜拳', !redRps, `rps=${JSON.stringify(redRps)}`);
check('答错回传了正确答案与解释', !!redEnd && typeof redEnd.correct === 'boolean', JSON.stringify(redEnd && { correct: redEnd.correct, why: (redEnd.why || '').slice(0, 20) }));

// 小红没被弹窗（她是纯 WS），但她的座位状态应仍是 done
const redState = bots['小红'].st;
const redPlane = redState && redState.planes.find((x) => x.n === '小红');
check('小红自己仍在终点（守护失败不撤回）', !!redPlane && redPlane.ph === 'done', redPlane && redPlane.ph);

// ---------- 守护只触发一次 ----------
const mingGd = await tc('debug_gdq', { pid: ming.i });
check('同一人守护不会重复触发', mingGd.st === 'done', `st=${mingGd.st}`);

const final = await p1.evaluate(() => {
  const s = window.__lastState;
  return { ph: s.ph, win: s.win, lad: s.lad, planes: s.planes.map((x) => ({ n: x.n, tm: x.tm, ph: x.ph, pos: x.pos, done: x.done, k: x.k, c: x.c })) };
});
console.log('最终 =', JSON.stringify(final));
await t.screenshot({ path: 'shots/24-teacher-final.png' });

// ---------- 汇总 ----------
tws.close();
Object.values(bots).forEach((x) => x.ws.close());
console.log('\n页面错误 =', errs.length ? errs : '无');
const bad = ck.filter((c) => !c.ok);
console.log(`\n${bad.length ? 'FAIL' : 'ALL PASS'} —— ${ck.length - bad.length}/${ck.length} 项断言通过`);
bad.forEach((c) => console.log('  ✗', c.name, c.extra));
await b.close();
process.exit(bad.length ? 1 : 0);
