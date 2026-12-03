/**
 * 网页版服务入口：一个端口同时提供静态页面 + WebSocket。
 *
 * 为什么不用两个端口：教室里 wifi 热点常锁跨端口访问，学生也只会记一个地址。
 * 一个端口 = 老师只要报一个 http://192.168.x.x:8642 就行。
 */
import { createServer } from 'node:http';
import { readFile, stat } from 'node:fs/promises';
import { existsSync, readFileSync, writeFileSync } from 'node:fs';
import { extname, join, normalize, resolve, dirname, sep } from 'node:path';
import { fileURLToPath } from 'node:url';
import { createHash } from 'node:crypto';
import { WebSocketServer } from 'ws';

import Game, { PHASE, DEFAULT_TEXT } from './game.js';
import { fetchQuestion, aiStatus } from './ai.js';
import { GEO, MOVES, TEAM_CN, baseSlot, POS_DONE } from './rules.js';
import { networkInterfaces } from 'node:os';

const HERE = dirname(fileURLToPath(import.meta.url));
const ROOT = resolve(HERE, '..');
const PUBLIC = join(ROOT, 'public');
const THREE_FILE = join(ROOT, 'node_modules', 'three', 'build', 'three.module.min.js');

const PORT = Number(process.env.PORT || 8642);
const HOST = process.env.HOST || '0.0.0.0';
// 调试命令开关：只有显式设 DEBUG_CMD=1 才开放 debug_set / debug_team。
// 上课正常启动（npm start）不会设它，学生端也没有任何途径触发。
const DEBUG_CMD = process.env.DEBUG_CMD === '1';

const MIME = {
  '.html': 'text/html; charset=utf-8',
  '.js': 'text/javascript; charset=utf-8',
  '.mjs': 'text/javascript; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.json': 'application/json; charset=utf-8',
  '.png': 'image/png',
  '.jpg': 'image/jpeg',
  '.svg': 'image/svg+xml',
  '.ico': 'image/x-icon',
  '.woff2': 'font/woff2',
};

// ---------- 教师口令 ----------
// 目的是防止学生乱按「重置/开始」，不是防黑客。首次启动生成随机口令并打印到控制台。
const TOKEN_FILE = join(ROOT, 'teacher_token.txt');
let TEACHER_TOKEN = '';
function loadTeacherToken() {
  if (existsSync(TOKEN_FILE)) {
    TEACHER_TOKEN = readFileSync(TOKEN_FILE, 'utf-8').trim();
  }
  if (!TEACHER_TOKEN) {
    TEACHER_TOKEN = createHash('sha1').update(String(Date.now())).digest('hex').slice(0, 8);
    writeFileSync(TOKEN_FILE, `${TEACHER_TOKEN}\n`, 'utf-8');
  }
}

// ---------- 游戏实例 ----------
const game = new Game({
  questionProvider: () => fetchQuestion(),
  comboEnable: true,
  comboChance: GEO.combo_kill_chance ?? 0.3,
  text: DEFAULT_TEXT,
});

/** 猜拳随机源原始引用，debug_rps 恢复时用 */
const RPS_ORIG = game.rpsRandom;
const telemetry = { started: Date.now(), totalJoins: 0 };

/** 玩家 pid -> ws。放在 Game 外面，重新加入时可换绑 */
const pidConn = new Map();
/** 重连令牌 -> pid */
const resumeMap = new Map();

function makeToken() {
  return createHash('sha1')
    .update(`${Date.now()}-${Math.random()}-${telemetry.totalJoins}`)
    .digest('hex')
    .slice(0, 12);
}

function sendObj(ws, obj) {
  if (ws.readyState !== ws.OPEN) return;
  try {
    ws.send(JSON.stringify(obj));
  } catch { /* 连接已断，忽略 */ }
}

/** 把一条消息发给所有人（含本人） */
function bcast(obj) {
  const text = JSON.stringify(obj);
  for (const ws of wss.clients) {
    if (ws.readyState === ws.OPEN && (ws.pid || ws.spectator)) ws.send(text);
  }
}

/**
 * 广播状态。80 人时全量 JSON 每月约 100KB/次、10Hz，直接 stringify 会有点压力，
 * 所以先把「大家都一样」的部分（planes/ex/lad/…) 序列化一次，再给每人拼上自己的 me/gd。
 */
function pushStateToAll() {
  if (wss.clients.size === 0) return;
  const base = game.stateFor(null);
  const head = JSON.stringify({ ...base, me: undefined, gd: undefined }).slice(0, -1);
  for (const ws of wss.clients) {
    if (ws.readyState !== ws.OPEN) continue;
    // 旁观者（教师投影）只知道公共状态
    if (ws.spectator || !ws.pid) {
      ws.send(`${head},${JSON.stringify({ me: null, gd: null }).slice(1)}`);
      continue;
    }
    const st = game.stateFor(ws.pid);
    const tail = JSON.stringify({ me: st.me, gd: st.gd });
    ws.send(`${head},${tail.slice(1)}`);
  }
}

// ---------- WebSocket ----------
const wss = new WebSocketServer({ noServer: true });

wss.on('connection', (ws) => {
  ws.isAlive = true;
  ws.pid = null;
  ws.on('pong', () => { ws.isAlive = true; });

  ws.on('message', (buf) => {
    let m;
    try {
      m = JSON.parse(buf.toString());
    } catch {
      return;
    }
    if (!m || typeof m.t !== 'string') return;
    try {
      handleMsg(ws, m);
    } catch (e) {
      sendObj(ws, { t: 'err', msg: String(e.message || e) });
    }
  });

  ws.on('close', () => {
    const pid = ws.pid;
    if (!pid) return;
    pidConn.delete(pid);
    game.removePlayer(pid);
    pushStateToAll();
  });
});
function handleMsg(ws, m) {
  switch (m.t) {
    case 'join': return onJoin(ws, m);
    case 'resume': return onResume(ws, m);
    case 'hits': return onHits(ws, m);
    case 'err': {
      const p = game.players.get(ws.pid);
      if (p) game.onTypo(p, m.n || 1);
      return;
    }
    case 'gd_ans': {
      const p = game.players.get(ws.pid);
      if (p) game.gdAnswer(p, m.id, m.a === true || m.a === 'true' || m.a === 1);
      return;
    }
    case 'gd_pick': {
      const p = game.players.get(ws.pid);
      if (p) game.gdPick(p, m.id, Number(m.p));
      return;
    }
    case 'teacher': return onTeacher(ws, m);
    default: break;
  }
}

function cleanName(raw) {
  const s = String(raw ?? '').replace(/\s+/g, '').trim();
  return s;
}

function onJoin(ws, m) {
  if (ws.pid || ws.spectator) return;       // 已加入，忽略重复

  const name = cleanName(m.name);

  // 教师端/投影端：只看不改，不占座位、不进队伍、不算胜负。
  // 若不这么处理，老师会被分到某个队，并且「到半数」时把老师也算进分母。
  if (m.spectator) {
    ws.spectator = true;
    sendObj(ws, {
      t: 'welcome', ok: true, pid: 0, spectator: true,
      name: name || '观察者', team: null, teamCn: '', slot: -1,
      ph: game.phase, text: game.text,
    });
    sendObj(ws, game.stateFor(null));
    return;
  }

  if (name.length < 1 || name.length > 5) {
    return sendObj(ws, { t: 'welcome', ok: false, err: '名字需要 1~5 个字符' });
  }
  if (game.players.size >= 80) {
    return sendObj(ws, { t: 'welcome', ok: false, err: '教室已满员（80 人）' });
  }

  // 同名处理：如果那个名字的人在离线状态，就把座位还给他（当作重连），
  // 否则会出现「页面关掉后名字永久被占、同名同学再也进不来」的死锁。
  for (const p of game.players.values()) {
    if (p.name !== name) continue;
    if (p.connected) {
      return sendObj(ws, { t: 'welcome', ok: false, err: '这个名字已有人使用' });
    }
    // 接管旧座位：进度/代币/位置全部保留，只换一条连接
    p.connected = true;
    p.send = (msg) => sendObj(ws, msg);
    ws.pid = p.pid;
    pidConn.set(p.pid, ws);
    const tk = makeToken();
    resumeMap.set(tk, p.pid);
    sendObj(ws, {
      t: 'welcome', ok: true, pid: p.pid, token: tk, resumed: true,
      name: p.name, team: p.team, teamCn: TEAM_CN[p.team], slot: p.slot,
      ph: game.phase, text: game.text,
    });
    game.pushEvent('join', `🔌 ${p.name} 重新连上了`);
    pushStateToAll();
    return undefined;
  }

  const p = game.addPlayer(name, () => {});
  p.send = (msg) => sendObj(ws, msg);
  ws.pid = p.pid;
  pidConn.set(p.pid, ws);
  telemetry.totalJoins += 1;

  const token = makeToken();
  resumeMap.set(token, p.pid);
  sendObj(ws, {
    t: 'welcome', ok: true, pid: p.pid, token,
    name: p.name, team: p.team, teamCn: TEAM_CN[p.team], slot: p.slot,
    ph: game.phase, text: game.text,
  });
  game.pushEvent('join', `👋 ${p.name} 加入 ${TEAM_CN[p.team]}`);
  pushStateToAll();
}

function onResume(ws, m) {
  if (ws.pid) return;
  const pid = resumeMap.get(String(m.token || ''));
  if (!pid) return sendObj(ws, { t: 'welcome', ok: false, err: '断线重连过期，请重新输名字' });
  const p = game.players.get(pid);
  if (!p) return sendObj(ws, { t: 'welcome', ok: false, err: '这个座位已经没有了' });
  p.connected = true;
  p.send = (msg) => sendObj(ws, msg);
  ws.pid = pid;
  pidConn.set(pid, ws);
  sendObj(ws, {
    t: 'welcome', ok: true, pid, token: m.token, resumed: true,
    name: p.name, team: p.team, teamCn: TEAM_CN[p.team], slot: p.slot,
    ph: game.phase, text: game.text,
  });
  pushStateToAll();
}

function onHits(ws, m) {
  const p = game.players.get(ws.pid);
  if (!p) return;
  game.onHits(p, Number(m.n) || 0);
}

function onTeacher(ws, m) {
  if (String(m.token || '') !== TEACHER_TOKEN) {
    return sendObj(ws, { t: 'teacher', ok: false, err: '口令不对' });
  }
  const cmd = String(m.cmd || '');
  const p = game.players.get(ws.pid);

  if (cmd === 'status') {
    return sendObj(ws, {
      t: 'teacher', ok: true, cmd: 'status',
      ph: game.phase, rd: game.round,
      n: game.players.size,
      online: [...game.players.values()].filter((q) => q.connected).length,
      ai: aiStatus(),
      text: game.text,
      combo: !!game.comboEnable,
      chance: game.comboChance,
      win: game.winner,
      ports: PORT,
    });
  }
  if (cmd === 'start') {
    if (game.phase === 'lobby') {
      game.phase = 'play';
      game.startAt = game.now;
      game.pushEvent('info', '🚀 比赛开始，打字换掷骰！');
      pushStateToAll();
    }
    return sendObj(ws, { t: 'teacher', ok: true, cmd: 'start' });
  }
  if (cmd === 'reset') {
    gameReset();
    return sendObj(ws, { t: 'teacher', ok: true, cmd: 'reset' });
  }
  if (cmd === 'text') {
    const txt = String(m.text || '').trim();
    if (!txt) return sendObj(ws, { t: 'teacher', ok: false, err: '文本不能为空' });
    game.text = txt;
    bcast({ t: 'text', text: txt });
    return sendObj(ws, { t: 'teacher', ok: true, cmd: 'text' });
  }
  if (cmd === 'combo') {
    game.comboEnable = !!m.on;
    game.comboChance = Math.max(0, Math.min(1, Number(m.chance) ?? game.comboChance));
    return sendObj(ws, { t: 'teacher', ok: true, cmd: 'combo', on: game.comboEnable, chance: game.comboChance });
  }
  if (cmd === 'aistat') {
    return sendObj(ws, { t: 'teacher', ok: true, cmd: 'aistat', ai: aiStatus() });
  }
  if (cmd === 'ai_test') {
    fetchQuestion().then((q) => {
      sendObj(ws, { t: 'teacher', ok: !!q, cmd: 'ai_test', q, ai: aiStatus() });
    });
    return;
  }
  if (cmd === 'kick') {
    const target = game.players.get(Number(m.pid));
    if (target) {
      target.connected = false;
      const sock = pidConn.get(target.pid);
      if (sock) {
        sendObj(sock, { t: 'kicked' });
        try { sock.close(); } catch { /* 已断 */ }
      }
      pidConn.delete(target.pid);
      game.pushEvent('info', `🚪 ${target.name} 被请离了教室`);
      pushStateToAll();
    }
    return sendObj(ws, { t: 'teacher', ok: !!target, cmd: 'kick' });
  }

  // 调试命令：仅 DEBUG_CMD=1 时开放。用于自动化测试与课堂演示，
  // 直接把某人摆到环上/跑道/终点，省去几十轮打字。
  // 正常启动不设这个环境变量，命令一律拒绝，学生端也无法触发。
  if (cmd === 'debug_set') {
    if (!DEBUG_CMD) return sendObj(ws, { t: 'teacher', ok: false, cmd, err: '调试命令未开启' });
    const target = game.players.get(Number(m.pid));
    if (!target) return sendObj(ws, { t: 'teacher', ok: false, err: '找不到这个学生' });
    const dest = String(m.pos === 'done' ? 'done' : Number(m.pos));
    if (dest !== 'done') {
      const n = Number(dest);
      if (!Number.isInteger(n) || n < 0 || n > POS_DONE) {
        return sendObj(ws, { t: 'teacher', ok: false, err: 'pos 必须是 0..111 或 done' });
      }
    }
    game.debugPlace(target, dest);
    pushStateToAll();
    return sendObj(ws, { t: 'teacher', ok: true, cmd: 'debug_set', name: target.name, pos: dest });
  }
  if (cmd === 'debug_team') {
    if (!DEBUG_CMD) return sendObj(ws, { t: 'teacher', ok: false, cmd, err: '调试命令未开启' });
    const target = game.players.get(Number(m.pid));
    if (!target) return sendObj(ws, { t: 'teacher', ok: false, err: '找不到这个学生' });
    const tm = String(m.team || '');
    if (!['red', 'blue', 'green', 'yellow'].includes(tm)) {
      return sendObj(ws, { t: 'teacher', ok: false, err: '队伍必须是 red/blue/green/yellow' });
    }
    game.debugSetTeam(target, tm);
    pushStateToAll();
    return sendObj(ws, { t: 'teacher', ok: true, cmd: 'debug_team', name: target.name, team: tm });
  }
  // 读某人当前守护题的正确答案（学生端 state 里故意不含 a，测试才需要）
  if (cmd === 'debug_gdq') {
    if (!DEBUG_CMD) return sendObj(ws, { t: 'teacher', ok: false, cmd, err: '调试命令未开启' });
    const target = game.players.get(Number(m.pid));
    const st = target ? game.gd.get(target.pid) : null;
    return sendObj(ws, {
      t: 'teacher', ok: true, cmd: 'debug_gdq',
      st: st ? st.st : null, q: st ? st.q : '', a: st ? st.a : null, src: st ? st.src : '',
    });
  }
  // 固定猜拳敌方出拳，让测试可复现（0 石头 / 1 剪刀 / 2 布；-1 恢复随机）
  if (cmd === 'debug_rps') {
    if (!DEBUG_CMD) return sendObj(ws, { t: 'teacher', ok: false, cmd, err: '调试命令未开启' });
    const v = Number(m.v);
    if (![-1, 0, 1, 2].includes(v)) {
      return sendObj(ws, { t: 'teacher', ok: false, err: 'v 必须是 -1/0/1/2' });
    }
    if (v < 0) {
      game.rpsRandom = RPS_ORIG;
    } else {
      game.rpsRandom = () => (v + 0.001) / 3;  // floor(x*3) === v
    }
    return sendObj(ws, { t: 'teacher', ok: true, cmd: 'debug_rps', v, fixed: v >= 0 });
  }
  // 加代币（触发自动购买）——测试道具链路用
  if (cmd === 'debug_coin') {
    if (!DEBUG_CMD) return sendObj(ws, { t: 'teacher', ok: false, cmd, err: '调试命令未开启' });
    const target = game.players.get(Number(m.pid));
    if (!target) return sendObj(ws, { t: 'teacher', ok: false, err: '找不到这个学生' });
    const n = Number(m.n || 0);
    if (!Number.isFinite(n)) return sendObj(ws, { t: 'teacher', ok: false, err: 'n 必须是数字' });
    game.debugAddCoin(target, n);
    pushStateToAll();
    return sendObj(ws, {
      t: 'teacher', ok: true, cmd: 'debug_coin',
      name: target.name, coin: target.coin, items: { ...target.items },
    });
  }
  return sendObj(ws, { t: 'teacher', ok: false, err: `未知命令 ${cmd}` });
}

function gameReset() {
  game.round += 1;
  game.phase = 'lobby';
  game.winner = null;
  game.startAt = 0;
  game.kills.clear();
  game.killBy.clear();
  game.killUntil.clear();
  game.gd.clear();
  game.gdPending.clear();
  game.gdProgress.clear();
  game.events = [];
  for (const [pid, p] of game.players) {
    if (!p.connected) {
      game.players.delete(pid);
      resumeMap.forEach((v, k) => { if (v === pid) resumeMap.delete(k); });
      continue;
    }
    p.prog = 0; p.queue = 0; p.combo = 0; p.errors = 0;
    p.done = false; p.act = null; p.fx = null; p.fxExtra = [];
    p.coin = 0; p.items = {}; p.kills = 0;
    const s = baseSlot(p.team, p.slot);
    p.plane = { ph: PHASE.BASE, pos: null, x: s.x, y: s.y };
  }
  game.pushEvent('info', `🔁 新一局开始（第 ${game.round} 局）`);
  pushStateToAll();
  bcast({ t: 'roster', ps: [...game.players.values()].map((q) => ({ i: q.pid, n: q.name, t: q.team, on: q.connected ? 1 : 0 })) });
}

// ---------- 主循环 ----------
const TICK_MS = 40;         // 逻辑 25Hz
const STATE_MS = 100;       // 全量状态 10Hz（局域网足够，客户端有插值）

let lastState = 0;
function loop() {
  const now = performance.now();
  game.tick(now);

  // 事件广播（增量，触发即发）
  const evts = game.drainEvents();
  if (evts.length) {
    for (const e of evts) bcast(e);
  }

  if (now - lastState >= STATE_MS) {
    lastState = now;
    pushStateToAll();
  }
  setTimeout(loop, TICK_MS);
}

// ---------- HTTP ----------
/** 防目录穿越：解析后必须仍在 PUBLIC 之下 */
function safePath(urlPath) {
  const rel = decodeURIComponent(urlPath.split('?')[0]);
  const norm = normalize(rel).replace(/^([/\\])+/, '');
  const full = join(PUBLIC, norm);
  if (full !== PUBLIC && !full.startsWith(PUBLIC + sep)) return null;
  return full;
}

async function serveFile(res, filePath, cache) {
  try {
    const st = await stat(filePath);
    if (!st.isFile()) throw new Error('not file');
    const body = await readFile(filePath);
    res.writeHead(200, {
      'Content-Type': MIME[extname(filePath).toLowerCase()] || 'application/octet-stream',
      'Content-Length': body.length,
      'Cache-Control': cache || 'no-cache',
    });
    res.end(body);
  } catch {
    res.writeHead(404, { 'Content-Type': 'text/plain; charset=utf-8' });
    res.end('404 Not Found');
  }
}

const server = createServer(async (req, res) => {
  const url = req.url || '/';

  // 浏览器会自动请求 favicon，给它一个内置图标，避免日志里一片 404
  if (url === '/favicon.ico') {
    res.writeHead(204);
    return res.end();
  }

  // 静态资源
  if (url.startsWith('/vendor/three.module.min.js')) {
    return serveFile(res, THREE_FILE, 'public, max-age=604800');
  }

  // 几何数据（客户端要用它画棋盘）
  if (url.startsWith('/api/geo')) {
    const payload = JSON.stringify({
      geo: GEO,
      start_pad: MOVES.start_pad,
      coords: compactCoords(),
      v: GEO.version,
    });
    res.writeHead(200, { 'Content-Type': 'application/json; charset=utf-8', 'Cache-Control': 'no-cache' });
    return res.end(payload);
  }

  if (url.startsWith('/api/ai')) {
    res.writeHead(200, { 'Content-Type': 'application/json; charset=utf-8' });
    return res.end(JSON.stringify(aiStatus()));
  }

  // 首页 / 教师页
  // 注意要用精确匹配（只认 /teacher 或 /teacher/），
  // 否则 /teacher.js 会被这条规则截走、返回 HTML，浏览器直接报 MIME 错误。
  let filePath;
  const p = url.split('?')[0];
  if (p === '/' || p === '/index.html') filePath = join(PUBLIC, 'index.html');
  else if (p === '/teacher' || p === '/teacher/' || p === '/teacher.html') filePath = join(PUBLIC, 'teacher.html');
  else filePath = safePath(url);

  if (!filePath) {
    res.writeHead(400);
    return res.end('bad path');
  }
  return serveFile(res, filePath);
});

/** 每队 coords 只保留 pos 0..110 的坐标（终点单独给），压缩体积 */
function compactCoords() {
  const out = {};
  for (const t of GEO.teams) {
    const arr = MOVES.coords[t] || [];
    out[t] = arr.slice(0, 111).map((c) => [Math.round(c.x * 10) / 10, Math.round(c.y * 10) / 10]);
    out[`${t}_goal`] = [Math.round(GEO.goal[t].x * 10) / 10, Math.round(GEO.goal[t].y * 10) / 10];
  }
  return out;
}

server.on('upgrade', (req, socket, head) => {
  const url = req.url || '';
  if (!url.startsWith('/ws')) {
    socket.destroy();
    return;
  }
  wss.handleUpgrade(req, socket, head, (ws) => wss.emit('connection', ws, req));
});

// 心跳：断线学生太多会拖慢广播，30 秒清一次僵尸连接
setInterval(() => {
  for (const ws of wss.clients) {
    if (ws.isAlive === false) { ws.terminate(); continue; }
    ws.isAlive = false;
    try { ws.ping(); } catch { /* 已断 */ }
  }
}, 30000);

loadTeacherToken();

server.listen(PORT, HOST, () => {
  const lan = lanAddresses();
  console.log('');
  console.log('  飞行员打字棋 · 网页版已启动');
  console.log('  ─────────────────────────────────');
  console.log(`  教师端： http://localhost:${PORT}/teacher`);
  for (const a of lan) console.log(`  学生端： http://${a}:${PORT}/   （同一 wifi）`);
  console.log(`  教师口令：${TEACHER_TOKEN}   （存在 teacher_token.txt）`);
  const ai = aiStatus();
  console.log(`  AI 出题：${ai.enabled ? `已启用 ${ai.model}` : '未配置 key，用内置 30 题题库'}`);
  console.log('  ─────────────────────────────────');
  console.log('');
  loop();
});

function lanAddresses() {
  try {
    const nets = networkInterfaces();
    return Object.values(nets).flat()
      .filter((n) => n && n.family === 'IPv4' && !n.internal)
      .map((n) => n.address);
  } catch {
    return [];
  }
}

export { game, server, wss };
