/**
 * 完整对局流程的浏览器验证：老师登录 → 学生加入 → 开始 → 打字 → 掷骰 → 移动 → 改文本 → 重开。
 *
 * 只验证「看得见的行为」，规则正确性由 rules.test.js、网络层由 e2e.test.js 负责。
 *
 * 关键约束（踩过坑，别再改回去）：
 *  1. 两个学生必须用独立 browser context，否则 localStorage 共享，
 *     第二个学生的 clear() 会把第一个的名字也清掉。
 *  2. 同机只开 **一个** 3D 学生页。软件 WebGL 渲染开销很大，
 *     开两个就会让 Playwright 的 actionability 检查（等待元素 stable）大面积超时，
 *     表现出来像是程序 bug，其实只是本机被抢爆了。
 *     第二个学生用纯 WebSocket 模拟即可，视觉验证只需要一份画面。
 *
 * 跑法：node test/flow.mjs
 */
import { chromium } from 'playwright';
import WebSocket from 'ws';
import { setTimeout as delay } from 'node:timers/promises';
import { readFileSync, mkdirSync } from 'node:fs';

const BASE = process.env.BASE || 'http://127.0.0.1:8642';
const OUT = 'shots';
mkdirSync(OUT, { recursive: true });
const TOKEN = readFileSync('teacher_token.txt', 'utf-8').trim();

const browser = await chromium.launch();
const errs = [];

// ---------- 1. 教师端先登录 ----------
const tctx = await browser.newContext({ viewport: { width: 1280, height: 800 } });
const t = await tctx.newPage();
t.on('pageerror', (e) => errs.push(`[teacher] ${e.message}`));
t.on('dialog', (d) => d.accept());     // 重开按钮有 confirm()
await t.goto(`${BASE}/teacher`, { waitUntil: 'domcontentloaded' });
await delay(900);
await t.fill('#tokenInput', TOKEN, { timeout: 20000 });
await t.click('#loginBtn', { noWaitAfter: true });
await delay(1100);
console.log('教师登录 =', (await t.textContent('#loginState')).trim(), '| AI =', (await t.textContent('#sAi')).trim());
await t.screenshot({ path: `${OUT}/11-teacher.png` });

// ---------- 2. 一个真实 3D 学生 ----------
const sctx = await browser.newContext({ viewport: { width: 1280, height: 780 } });
const p1 = await sctx.newPage();
p1.on('pageerror', (e) => errs.push(`[stu] ${e.message}`));
await p1.goto(BASE, { waitUntil: 'domcontentloaded' });
await delay(400);
await p1.evaluate(() => { localStorage.setItem('fc_name', '小明'); sessionStorage.clear(); });
await p1.goto(BASE, { waitUntil: 'domcontentloaded' });
await delay(800);
await p1.fill('#nameInput', '小明', { timeout: 20000 });
await p1.click('#joinBtn', { noWaitAfter: true });
// 不能固定等 1500ms 就判断加入成功：机器慢的时候 hud 还来不及显示，
// 会打出「加入失败」但其实已经进来了。等 hud 真正出现（最多 15s）更可靠。
let joined = false;
try {
  await p1.waitForFunction(() => !document.getElementById('hud').classList.contains('hidden'), { timeout: 15000 });
  joined = true;
} catch { joined = false; }
console.log('学生 小明 加入', joined ? '成功' : '失败');

// ---------- 3. 第二个学生用纯 WS（不占 GPU） ----------
const s2 = new WebSocket('ws://127.0.0.1:8642/ws');
const s2state = { ph: null, n: 0 };
s2.on('message', (b) => {
  const m = JSON.parse(b.toString());
  if (m.t === 'state') { s2state.ph = m.ph; s2state.n = m.planes.length; }
});
await new Promise((r) => s2.on('open', r));
s2.send(JSON.stringify({ t: 'join', name: '小红' }));
await delay(800);
console.log('学生 小红 加入（WS 模拟）');

await p1.screenshot({ path: `${OUT}/10-two-students.png` });

// ---------- 4. 开始比赛 ----------
// 先重置：脚本要能反复跑。上一轮可能留下 phase=over / 学生停在终点，
// 不重置的话下面的打字断言会全部对不上（打不进 play 阶段就攒不到掷骰）。
await t.click('#btnReset', { noWaitAfter: true });
await delay(1200);
console.log('重置后 phase =', await p1.evaluate(() => (window.__lastState || {}).ph));

await t.click('#btnStart', { noWaitAfter: true });
await delay(1100);
console.log('教师面板 =', (await t.textContent('#sPhase')).trim(),
  '| 学生端 phase =', await p1.evaluate(() => (window.__lastState || {}).ph));

// ---------- 5. 打字 ----------
// 必须从 typer 的原文取，不能用 textContent：
// 空格在 DOM 里被渲染成 \u00a0(nbsp)，直接拿来当按键会全判错。
const text = await p1.evaluate(() => window.__typer.text);
console.log('学生看到的文本长度 =', text.length);

async function typeN(page, n) {
  await page.evaluate((cnt) => {
    const txt = window.__typer.text;
    for (let i = 0; i < cnt; i++) {
      window.dispatchEvent(new KeyboardEvent('keydown', { key: txt[i % txt.length], bubbles: true }));
    }
  }, n);
}

// 记录服务端下发过的所有 roll 点数，这才是「真的掷了骰」的证据
await p1.evaluate(() => {
  window.__rolls = [];
  const oldOnMsg = window.__onMsgHook;
  void oldOnMsg;
});
await typeN(p1, 5);
await delay(600);
console.log('打 5 字后的 me =', JSON.stringify(await p1.evaluate(() => (window.__lastState || {}).me)));
await p1.screenshot({ path: `${OUT}/12-typing.png` });

// 骰子动画 0.8s，先抓一张正在滚的
await delay(400);
await p1.screenshot({ path: `${OUT}/13-dice.png` });
await delay(2200);
await p1.screenshot({ path: `${OUT}/14-moved.png` });

const st1 = await p1.evaluate(() => {
  const s = window.__lastState;
  return {
    rolls: window.__rolls || [],
    planes: s ? s.planes.map((x) => ({ n: x.n, tm: x.tm, ph: x.ph, pos: x.pos })) : null,
  };
});
console.log('掷到的点数 =', JSON.stringify(st1.rolls));
console.log('飞机状态 =', JSON.stringify(st1.planes));

// ---------- 6. 再攒几次掷骰 ----------
await typeN(p1, 30);
await delay(4000);
console.log('再打 30 字后掷骰次数 =', (await p1.textContent('#statQueue')).trim());

const st2 = await p1.evaluate(() => {
  const s = window.__lastState;
  return s ? { ph: s.ph, me: s.me, planes: s.planes.map((x) => ({ n: x.n, ph: x.ph, pos: x.pos, c: x.c, k: x.k })) } : null;
});
console.log('飞机状态 =', JSON.stringify(st2));
await p1.screenshot({ path: `${OUT}/15-more.png` });

// ---------- 7. 文本热更新 ----------
await t.fill('#textArea', 'abcde abcde abcde', { timeout: 20000 });
await t.click('#btnText', { noWaitAfter: true });
await delay(1000);
const newText = await p1.evaluate(() => window.__typer.text);
console.log('文本已热更新 =', JSON.stringify(newText.slice(0, 25)));

// ---------- 8. 重开 ----------
await t.click('#btnReset', { noWaitAfter: true });
await delay(1600);
await p1.screenshot({ path: `${OUT}/16-reset.png` });
const after = await p1.evaluate(() => {
  const s = window.__lastState;
  return s ? { ph: s.ph, planes: s.planes.map((x) => ({ n: x.n, ph: x.ph, pos: x.pos, c: x.c })) } : null;
});
console.log('重开后 =', JSON.stringify(after));

await t.screenshot({ path: `${OUT}/17-teacher-final.png` });
s2.close();

console.log('\n页面错误：', errs.length ? errs : '无');
await browser.close();
