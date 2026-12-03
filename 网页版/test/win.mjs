/**
 * 胜利弹窗 + 天梯榜 + 道具自动购买 的浏览器验证。
 *
 * 为什么单独一个脚本：这三种界面的触发条件都很「极端」——
 *   胜利：某队到达人数到半数（红队 3 人 need=2，让 2 人到）
 *   天梯：必须有击落（撞机或尝守护击杀）
 *   道具：代币够 2 币才会自动买（1 次击落 +1 币）
 * 靠真打字一局要打十几分钟，用 DEBUG_CMD 直接摆局面。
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

// status 应回填 combo 开关与概率（之前是空的）
const st = await tc('status');
check('status 回填 combo 开关', typeof st.combo === 'boolean', `combo=${st.combo}`);
check('status 回填概率（0~1）', typeof st.chance === 'number' && st.chance >= 0 && st.chance <= 1, `chance=${st.chance}`);
check('概率输入框已显示数值',
  (await t.inputValue('#comboChance')) !== '', `值=${await t.inputValue('#comboChance')}`);
const aiTxt = await t.textContent('#aiResult');
check('AI 状态文案不重复模型名', ((aiTxt || '').match(/doubao/g) || []).length <= 1, aiTxt);

// ---------- 小明（真实页面） ----------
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

function mkBot(name) {
  return new Promise((resolve) => {
    const ws = new WebSocket('ws://127.0.0.1:8642/ws');
    const bot = { name, ws, st: null };
    ws.on('message', (buf) => { const m = JSON.parse(buf.toString()); if (m.t === 'state') bot.st = m; });
    ws.on('open', () => { ws.send(JSON.stringify({ t: 'join', name })); setTimeout(() => resolve(bot), 650); });
  });
}
const bots = {};
for (const n of ['小红', '小刚', '阿蓝', '小蓝']) bots[n] = await mkBot(n);

const pids = await p1.evaluate(() => Object.fromEntries(window.__lastState.planes.map((x) => [x.n, x.i])));

await tc('reset');
await delay(400);
await tc('start');
await delay(400);

// 红 3（小明/小红/小刚 need=2），蓝 2（阿蓝/小蓝 need=1）
for (const n of ['小红', '小刚']) await tc('debug_team', { pid: pids[n], team: 'red' });
for (const n of ['阿蓝', '小蓝']) await tc('debug_team', { pid: pids[n], team: 'blue' });
await delay(400);
const tm = await p1.evaluate(() => window.__lastState.planes.map((x) => ({ n: x.n, tm: x.tm })));
const redN = tm.filter((x) => x.tm === 'red').length;
check('红队 3 人（need=2）', redN === 3, `red=${redN} ${JSON.stringify(tm)}`);

// ---------- 道具自动购买：让小明攒到 2 币 ----------
// 一次撞机击落 +1 币；同格撞机需要两人落在同一全局格。
// 更稳的做法：让小明连续击落两次 → 2 币 → 自动买护盾
// 先放一个蓝队靶子到小明所在格的同一全局格
// 全局格 = (entry_idx + off) % 100。用 debug_set 让小蓝和小明同 off，若同队则不同全局格。
// 这里改走守护击杀：小明到终点 → 守护 → 猜拳赢 → +1 币。重复两次不可能（守护每局一次）。
// 因此道具验证改为「直接给代币」的调试路径不存在，改用撞机：
// 让小明与小蓝同「全局格」，需要两人的 entry_idx+off 相同 → 不同队同 off 就不同格。
// 于是用同队不同人撞不了（同队不撞）。结论：撞机只能靠几何巧合，不可控。
// → 道具验证改用「代入币」的调试命令（见 debug_coin）。
const coin1 = await tc('debug_coin', { pid: pids['小明'], n: 2 });
check('调试加币成功', coin1.ok === true, JSON.stringify(coin1));
await delay(1500);

const shop = await p1.evaluate(() => {
  const s = window.__lastState;
  const me = s.planes.find((x) => x.n === '小明');
  return {
    coin: me && me.c,
    items: me && me.it,
    chips: document.getElementById('meItems').innerHTML,
  };
});
console.log('道具 =', JSON.stringify(shop));
check('2 币自动买了加速符（最优先且最便宜）',
  !!shop.items && shop.items.speed >= 1, `items=${JSON.stringify(shop.items)} coin=${shop.coin}`);
check('买完代币归零', shop.coin === 0, `coin=${shop.coin}`);
check('加速符图标已出现在 HUD', /加速/.test(shop.chips || ''), (shop.chips || '').slice(0, 60));
await p1.screenshot({ path: 'shots/30-items.png' });

// ---------- 天梯榜：制造一次击落 ----------
// 用连击击落最可控：comboEnable + chance=100%，让小明 combo 到 5 且前方有敌机。
// 靶子必须用「本来就是蓝队」的阿蓝，不能把红队的人换过去——
// 换走会让红队只剩 2 人（need 从 2 变 1），后面的胜利测试前提就跑偏了。
await tc('combo', { on: true, chance: 1 });
await delay(200);
await tc('debug_set', { pid: pids['阿蓝'], pos: 20 });
await tc('debug_set', { pid: pids['小明'], pos: 10 });
await delay(600);

const before = await p1.evaluate(() => {
  const s = window.__lastState;
  return { lad: s.lad, ming: s.planes.find((x) => x.n === '小明'), hong: s.planes.find((x) => x.n === '阿蓝') };
});
console.log('击落前 =', JSON.stringify(before));

// 打 6 个字触发一次 Combo（COMBO_NEED=5）
await p1.evaluate(() => {
  const txt = window.__typer.text;
  for (let i = 0; i < 6; i++) window.dispatchEvent(new KeyboardEvent('keydown', { key: txt[i % txt.length], bubbles: true }));
});
await delay(1800);
const afterCombo = await p1.evaluate(() => {
  const s = window.__lastState;
  const f = (n) => { const q = s.planes.find((x) => x.n === n); return q && { tm: q.tm, ph: q.ph, pos: q.pos, k: q.k, c: q.c }; };
  return { lad: s.lad, ming: f('小明'), tgt: f('阿蓝'), ladderHtml: document.getElementById('ladder').innerHTML };
});
console.log('连击后 =', JSON.stringify(afterCombo));
check('小明连击击落了阿蓝', !!afterCombo.ming && afterCombo.ming.k >= 1, `k=${afterCombo.ming && afterCombo.ming.k}`);
check('阿蓝被打回停机坪', !!afterCombo.tgt && afterCombo.tgt.ph === 'base', JSON.stringify(afterCombo.tgt));
check('天梯榜出现记录', Array.isArray(afterCombo.lad) && afterCombo.lad.length >= 1, JSON.stringify(afterCombo.lad));
check('天梯榜 DOM 已渲染人名',
  /小明/.test(afterCombo.ladderHtml || '') && !/还没有击落记录/.test(afterCombo.ladderHtml || ''),
  (afterCombo.ladderHtml || '').slice(0, 80));
await p1.screenshot({ path: 'shots/31-ladder.png' });

// ---------- 胜利弹窗 ----------
// 红队 3 人 need=2：小明 + 小刚都到终点 → 2/3 → 红队获胜
await tc('debug_set', { pid: pids['小明'], pos: 'done' });
await tc('debug_set', { pid: pids['小刚'], pos: 'done' });
await delay(1500);

const win = await p1.evaluate(() => {
  const s = window.__lastState;
  return {
    ph: s.ph,
    w: s.win,
    overlay: !document.getElementById('winOverlay').classList.contains('hidden'),
    team: document.getElementById('winTeam').textContent,
    members: document.getElementById('winMembers').textContent,
    stats: document.getElementById('winStats').textContent,
  };
});
console.log('胜利 =', JSON.stringify(win));
check('比赛结算为 over', win.ph === 'over', `ph=${win.ph}`);
check('state 里有 winner', !!win.w && win.w.teamCn, JSON.stringify(win.w && { t: win.w.teamCn, n: win.w.need, total: win.w.total, m: win.w.members }));
check('获胜队是红队且 need=2/共 3 人', win.w && win.w.teamCn === '红队' && win.w.need === 2 && win.w.total === 3,
  JSON.stringify(win.w && { need: win.w.need, total: win.w.total }));
check('胜利弹窗已显示', win.overlay === true);
check('弹窗写了获胜队伍', /红/.test(win.team || ''), win.team);
check('弹窗列出两名到达成员', /小明/.test(win.members || '') && /小刚/.test(win.members || ''), win.members);
check('弹窗显示到达比与用时', /2\/3 人到达/.test(win.stats || '') && /用时/.test(win.stats || ''), win.stats);
await p1.screenshot({ path: 'shots/32-win.png' });
await t.screenshot({ path: 'shots/33-teacher-over.png' });

tws.close(); Object.values(bots).forEach((x) => x.ws.close());
console.log('\n页面错误 =', errs.length ? errs : '无');
const bad = ck.filter((c) => !c.ok);
console.log(`\n${bad.length ? 'FAIL' : 'ALL PASS'} —— ${ck.length - bad.length}/${ck.length} 项断言通过`);
bad.forEach((c) => console.log('  ✗', c.name, c.extra));
await b.close();
process.exit(bad.length ? 1 : 0);
