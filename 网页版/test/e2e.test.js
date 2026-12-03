/**
 * 端到端联调测试：起一个真实的 HTTP+WS 服务，用几个假学生跑完整流程。
 *
 * 跑法：node test/e2e.test.js
 * 目的不是覆盖所有规则（那是 rules.test.js 的活），而是验证
 * 「网络层 + 引擎 + 时序」这一整圈没有断层：能加入、能打字、能掷骰、
 * 骰子阶段真的等 0.8 秒才落位、状态能广播、教师能控制。
 */
import { spawn } from 'node:child_process';
import { setTimeout as delay } from 'node:timers/promises';
import { join, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';
import WebSocket from 'ws';

const HERE = dirname(fileURLToPath(import.meta.url));
const ROOT = join(HERE, '..');

let pass = 0;
let fail = 0;
const failures = [];

function ck(name, cond, detail = '') {
  if (cond) { pass += 1; console.log(`  ✓ ${name}`); } else {
    fail += 1;
    failures.push(name);
    console.log(`  ✗ ${name}${detail ? `  (${detail})` : ''}`);
  }
}

const PORT = 8799;
const URL = `http://127.0.0.1:${PORT}`;

/** 一个会攒消息的假学生 */
class Student {
  constructor(name) {
    this.name = name;
    this.msgs = [];
    this.pid = null;
    this.token = null;
    this.team = null;
    this.state = null;
  }

  async join() {
    this.ws = new WebSocket(`ws://127.0.0.1:${PORT}/ws`);
    await new Promise((res, rej) => {
      this.ws.on('open', res);
      this.ws.on('error', rej);
    });
    this.ws.on('message', (buf) => {
      let m; try { m = JSON.parse(buf.toString()); } catch { return; }
      this.msgs.push(m);
      if (m.t === 'state') this.state = m;
      if (m.t === 'welcome' && m.ok) {
        this.pid = m.pid;
        this.token = m.token;
        this.team = m.team;
      }
    });
    this.send({ t: 'join', name: this.name });
    await this.waitFor((m) => m.t === 'welcome', 3000);
    return this;
  }

  send(obj) { this.ws.send(JSON.stringify(obj)); }

  waitFor(pred, ms = 3000) {
    const seen = this.msgs.find(pred);
    if (seen) return Promise.resolve(seen);
    return new Promise((res, rej) => {
      const timer = setTimeout(() => {
        this.ws.off('message', h);
        rej(new Error(`等待超时：${this.name}`));
      }, ms);
      const h = (buf) => {
        let m; try { m = JSON.parse(buf.toString()); } catch { return; }
        if (pred(m)) {
          clearTimeout(timer);
          this.ws.off('message', h);
          res(m);
        }
      };
      this.ws.on('message', h);
    });
  }

  clearMsgs() { this.msgs = []; }
  close() { try { this.ws.close(); } catch { /* ignore */ } }
}

async function main() {
  console.log('\n=== 端到端联调 ===');

  // ---- 起服务 ----
  const srv = spawn(process.execPath, ['server/index.js'], {
    cwd: ROOT,
    env: { ...process.env, PORT: String(PORT), HOST: '127.0.0.1' },
    stdio: ['ignore', 'pipe', 'pipe'],
  });
  let bootLog = '';
  srv.stdout.on('data', (d) => { bootLog += d.toString(); });
  srv.stderr.on('data', (d) => { bootLog += d.toString(); });

  let ok = false;
  for (let i = 0; i < 40; i++) {
    await delay(150);
    try {
      const r = await fetch(`${URL}/api/geo`);
      if (r.ok) { ok = true; break; }
    } catch { /* 还没起来 */ }
  }
  ck('服务启动并响应 /api/geo', ok, bootLog.slice(0, 200));
  if (!ok) { srv.kill(); process.exit(1); }

  // ---- 静态资源 ----
  const home = await fetch(`${URL}/`);
  ck('/ 返回首页', home.ok && /飞行员/.test(await home.text()));
  const tea = await fetch(`${URL}/teacher`);
  ck('/teacher 返回教师页', tea.ok && /教师控制台/.test(await tea.text()));
  const three = await fetch(`${URL}/vendor/three.module.min.js`);
  ck('three.js 可访问', three.ok && (await three.text()).length > 10000);
  const trav = await fetch(`${URL}/../package.json`);
  ck('目录穿越被挡住', trav.status === 404 || trav.status === 400, `status=${trav.status}`);

  // ---- 几何数据 ----
  const geoRes = await fetch(`${URL}/api/geo`);
  const geo = await geoRes.json();
  ck('几何含 100 环格', geo.geo.ring.length === 100);
  ck('几何含 4 队 coords', ['red', 'green', 'yellow', 'blue'].every((t) => Array.isArray(geo.coords[t])));
  ck('coords 每队 111 格', geo.coords.red.length === 111);

  // ---- 加入 ----
  const s1 = await new Student('甲').join();
  ck('甲加入成功', s1.pid > 0 && !!s1.team);
  const s2 = await new Student('乙').join();
  const s3 = await new Student('丙').join();
  const s4 = await new Student('丁').join();
  const s5 = await new Student('戊').join();

  const teams = [s1, s2, s3, s4, s5].map((s) => s.team);
  ck('5 人被均衡分到多队', new Set(teams).size >= 2, teams.join(','));

  // 重名被拒
  const dup = new WebSocket(`ws://127.0.0.1:${PORT}/ws`);
  await new Promise((res) => dup.on('open', res));
  const dupMsg = await new Promise((res) => {
    dup.on('message', (b) => {
      const m = JSON.parse(b.toString());
      if (m.t === 'welcome') res(m);
    });
    dup.send(JSON.stringify({ t: 'join', name: '甲' }));
  });
  ck('重名被拒绝', dupMsg.ok === false && /已有人使用/.test(dupMsg.err));
  dup.close();

  // ---- 教师开始比赛 ----
  const tok = (await import('node:fs')).readFileSync(join(ROOT, 'teacher_token.txt'), 'utf-8').trim();
  const teacher = new WebSocket(`ws://127.0.0.1:${PORT}/ws`);
  await new Promise((res) => teacher.on('open', res));
  const tMsgs = [];
  teacher.on('message', (b) => { try { tMsgs.push(JSON.parse(b.toString())); } catch { /* ignore */ } });
  teacher.send(JSON.stringify({ t: 'join', name: '教师A', spectator: true }));
  await delay(300);
  teacher.send(JSON.stringify({ t: 'teacher', token: 'wrong', cmd: 'start' }));
  await delay(300);
  const bad = tMsgs.find((m) => m.t === 'teacher' && m.err);
  ck('口令错误被拒', !!bad);

  teacher.send(JSON.stringify({ t: 'teacher', token: tok, cmd: 'start' }));
  await delay(500);
  ck('口令正确 → 开始比赛', tMsgs.some((m) => m.t === 'teacher' && m.ok && m.cmd === 'start'));

  // 旁观者不占座位
  const spWelcome = tMsgs.find((m) => m.t === 'welcome' && m.ok);
  ck('教师端是旁观者（不进队伍）', spWelcome && spWelcome.spectator === true && spWelcome.pid === 0,
    JSON.stringify(spWelcome || {}).slice(0, 100));
  ck('旁观者不占用学生座位', s5.state.planes.length === 5, `n=${s5.state.planes.length}`);

  // ---- 打字换掷骰 ----
  s1.clearMsgs();
  s1.send({ t: 'hits', n: 5 });
  const hok = await s1.waitFor((m) => m.t === 'hits_ok', 3000);
  ck('打 5 字 → queue=1', hok.q === 1, `q=${hok.q}`);

  // ---- 掷骰两段式：先 dice 再落位 ----
  const rollMsg = await s1.waitFor((m) => m.t === 'roll', 3000);
  ck('收到 roll 消息', !!rollMsg && rollMsg.v >= 1 && rollMsg.v <= 6, `v=${rollMsg && rollMsg.v}`);

  // roll 消息先于 state 广播发出，所以这里要等「带 act 的那一帧 state」，不能立刻读 s1.state
  let actDuringDice = null;
  try {
    const st = await s1.waitFor((m) => {
      if (m.t !== 'state') return false;
      const pl = m.planes.find((x) => x.i === s1.pid);
      return !!(pl && pl.act && pl.act.stage === 'dice');
    }, 1500);
    actDuringDice = st.planes.find((x) => x.i === s1.pid);
  } catch { actDuringDice = null; }
  ck('骰子阶段下发 act(stage=dice)', !!actDuringDice,
    actDuringDice ? JSON.stringify(actDuringDice.act).slice(0, 80) : '没等到 dice 帧');

  // 停机坪掷到 5/6 才起飞；这里等 1.5 秒看它有没有落到 base 或 ready
  await delay(1500);
  const afterMove = s1.state.planes.find((p) => p.i === s1.pid);
  ck('1.5 秒后动作已结算', !afterMove.act || afterMove.act.stage !== 'dice',
    afterMove.act ? afterMove.act.stage : 'no act');
  ck('落位后状态合法', ['base', 'ready', 'ring'].includes(afterMove.ph), `ph=${afterMove.ph}`);
  // ---- 状态广播 ----
  s2.clearMsgs();
  await delay(300);
  ck('其他人也能收到 state', s2.state && s2.state.planes.length === 5,
    `n=${s2.state ? s2.state.planes.length : 'null'}`);

  // ---- 文本热更新 ----
  teacher.send(JSON.stringify({ t: 'teacher', token: tok, cmd: 'text', text: 'hello world' }));
  const txt = await s1.waitFor((m) => m.t === 'text' && m.text === 'hello world', 2000).catch(() => null);
  ck('改文本广播到所有学生', !!txt);

  // ---- 重开一局 ----
  teacher.send(JSON.stringify({ t: 'teacher', token: tok, cmd: 'reset' }));
  await delay(600);
  const afterReset = s1.state;
  ck('重开后回到 lobby', afterReset.ph === 'lobby', `ph=${afterReset.ph}`);
  ck('重开后全员回停机坪',
    afterReset.planes.every((p) => p.ph === 'base' && p.pos === null));
  ck('重开后代币清零', afterReset.planes.every((p) => p.c === 0));

  // ---- 断线重连 ----
  const token1 = s1.token;
  const pid1 = s1.pid;
  s1.close();
  await delay(400);
  const s1b = new WebSocket(`ws://127.0.0.1:${PORT}/ws`);
  await new Promise((res) => s1b.on('open', res));
  const resumeMsg = await new Promise((res) => {
    s1b.on('message', (b) => {
      const m = JSON.parse(b.toString());
      if (m.t === 'welcome') res(m);
    });
    s1b.send(JSON.stringify({ t: 'resume', token: token1 }));
  });
  ck('断线重连成功', resumeMsg.ok === true && resumeMsg.pid === pid1 && resumeMsg.name === '甲',
    JSON.stringify(resumeMsg).slice(0, 120));
  s1b.close();

  // ---- 关服务 ----
  s2.close(); s3.close(); s4.close(); s5.close(); teacher.close();
  await delay(200);
  srv.kill('SIGTERM');
  await delay(300);

  console.log('\n==================================================================');
  if (fail) console.log(`FAILED ${fail} 项：${failures.join(' / ')}`);
  else console.log(`ALL PASS —— ${pass} 项端到端断言全部通过`);
  console.log('');
  process.exit(fail ? 1 : 0);
}

main().catch((e) => {
  console.error('测试脚本异常：', e);
  process.exit(1);
});
