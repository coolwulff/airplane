/**
 * 用真实浏览器把网页版跑一遍，截图存到 shots/。
 * 跑法：node test/shot.mjs
 */
import { chromium } from 'playwright';
import { mkdirSync } from 'node:fs';
import { setTimeout as delay } from 'node:timers/promises';

const BASE = process.env.BASE || 'http://127.0.0.1:8642';
const OUT = 'shots';
mkdirSync(OUT, { recursive: true });

const browser = await chromium.launch();
const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 1 });
const page = await ctx.newPage();

const logs = [];
page.on('console', (m) => logs.push(`[${m.type()}] ${m.text()}`));
page.on('pageerror', (e) => logs.push(`[pageerror] ${e.message}`));

await page.goto(BASE, { waitUntil: 'networkidle' });
await delay(1200);
await page.screenshot({ path: `${OUT}/01-join.png` });
console.log('shot 01-join');

// 加入
await page.fill('#nameInput', '小明');
await page.click('#joinBtn');
await delay(1500);
await page.screenshot({ path: `${OUT}/02-lobby.png` });
console.log('shot 02-lobby');

// 教师端另开一页，登录并开始
const tpage = await ctx.newPage();
tpage.on('pageerror', (e) => logs.push(`[teacher pageerror] ${e.message}`));
await tpage.goto(`${BASE}/teacher`, { waitUntil: 'networkidle' });
const token = await (await fetch(`${BASE}/api/ai`)).json();
void token;
await delay(400);
await tpage.screenshot({ path: `${OUT}/03-teacher.png` });
console.log('shot 03-teacher');

console.log('\n--- console ---');
for (const l of logs) console.log(l);

await browser.close();
