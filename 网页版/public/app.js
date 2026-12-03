/**
 * 学生端主逻辑：连接、输入、渲染 HUD、守护弹窗。
 *
 * 一条硬规则：客户端从不本地推进游戏状态。所有 pos / 击杀 / 代币都来自服务端 state，
 * 客户端只做两件事——把「打对几个字」告诉服务端、把收到的动画演出来。
 */
import { Board } from './board.js';
import { Typer } from './typer.js';

const $ = (id) => document.getElementById(id);

const els = {
  join: $('join'), joinBtn: $('joinBtn'), nameInput: $('nameInput'), joinErr: $('joinErr'),
  hud: $('hud'), meName: $('meName'), meTeam: $('meTeam'),
  statCoin: $('statCoin'), statQueue: $('statQueue'), statKill: $('statKill'),
  meItems: $('meItems'), teamsPanel: $('teamsPanel'), ladder: $('ladder'),
  toasts: $('toasts'), typingText: $('typingText'), progTag: $('progTag'), comboTag: $('comboTag'),
  dicePop: $('dicePop'), hintBar: $('hintBar'),
  guard: $('guard'), guardTimer: $('guardTimer'), gdQuestion: $('gdQuestion'),
  gdRps: $('gdRps'), gdMine: $('gdMine'), gdEnemy: $('gdEnemy'), gdEnemyName: $('gdEnemyName'),
  gdRpsResult: $('gdRpsResult'), gdAnswerRow: $('gdAnswerRow'), gdPickRow: $('gdPickRow'),
  gdEnd: $('gdEnd'),
  winOverlay: $('winOverlay'), winTeam: $('winTeam'), winMembers: $('winMembers'), winStats: $('winStats'),
  connBar: $('connBar'), stage: $('stage'),
};

const TEAM_CN = { red: '红队', green: '绿队', yellow: '黄队', blue: '蓝队' };
const TEAM_HEX = { red: '#e34234', green: '#43b06a', yellow: '#f6be00', blue: '#0079c1' };

let ws = null;
let board = null;
let typer = null;
let mypid = null;
let myname = '';
let myteam = '';
let joined = false;
let lastState = null;
let gdState = null;          // 当前守护窗（服务端里的 gd）
let gdDialogId = null;       // 已经打开的那个题目 id（防重复弹）
let rpsDone = false;         // 本次猜拳是否已经揭晓
let reconnectTimer = null;

// ---------------- 加入 ----------------
const savedName = localStorage.getItem('fc_name') || '';
if (savedName) els.nameInput.value = savedName;

els.joinBtn.addEventListener('click', doJoin);
els.nameInput.addEventListener('keydown', (e) => {
  if (e.key === 'Enter') doJoin();
});
els.nameInput.addEventListener('input', () => {
  els.joinErr.textContent = '';
});

function doJoin() {
  const name = els.nameInput.value.trim();
  if (name.length < 1) {
    els.joinErr.textContent = '请输入名字';
    return;
  }
  if (name.length > 5) {
    els.joinErr.textContent = '名字最多 5 个字';
    return;
  }
  els.joinBtn.disabled = true;
  els.joinErr.textContent = '';
  localStorage.setItem('fc_name', name);
  connect(name);
}

// ---------------- 连接 ----------------
function wsUrl() {
  const proto = location.protocol === 'https:' ? 'wss' : 'ws';
  return `${proto}://${location.host}/ws`;
}

function connect(name) {
  if (ws && ws.readyState <= 1) {
    try { ws.close(); } catch { /* ignore */ }
  }
  els.connBar.classList.add('hidden');
  ws = new WebSocket(wsUrl());

  ws.onopen = () => {
    const token = sessionStorage.getItem('fc_token');
    if (token && !joined) {
      ws.send(JSON.stringify({ t: 'resume', token }));
      // 24 小时内没回 welcome 就当失败，走全新加入
      setTimeout(() => {
        if (!joined && ws && ws.readyState === 1) {
          ws.send(JSON.stringify({ t: 'join', name }));
        }
      }, 600);
    } else {
      ws.send(JSON.stringify({ t: 'join', name }));
    }
  };

  ws.onmessage = (ev) => {
    let m;
    try { m = JSON.parse(ev.data); } catch { return; }
    onMsg(m);
  };

  ws.onclose = () => {
    if (!joined && !els.join.classList.contains('hidden')) {
      els.joinBtn.disabled = false;
      return;
    }
    els.connBar.classList.remove('hidden');
    typer && typer.setEnabled(false);
    if (reconnectTimer) clearTimeout(reconnectTimer);
    reconnectTimer = setTimeout(() => connect(localStorage.getItem('fc_name') || myname), 1500);
  };

  ws.onerror = () => { /* onclose 会跟着触发，这里不用管 */ };
}

function send(obj) {
  if (!ws || ws.readyState !== 1) return;
  ws.send(JSON.stringify(obj));
}

// ---------------- 消息分发 ----------------
function onMsg(m) {
  switch (m.t) {
    case 'welcome': return onWelcome(m);
    case 'state': return onState(m);
    case 'evt': return onEvent(m);
    case 'text': return onText(m);
    case 'hits_ok': return onHitsOk(m);
    case 'roll': return onRoll(m);
    case 'gd_q': return onGuardQuestion(m);
    case 'gd_rps': return onGuardRps(m);
    case 'gd_end': return onGuardEnd(m);
    case 'kicked': return onKicked();
    case 'err': return toast(`⚠ ${m.msg}`, 'info');
    default: return undefined;
  }
}

function onWelcome(m) {
  if (!m.ok) {
    els.joinBtn.disabled = false;
    els.joinErr.textContent = m.err || '加入失败';
    if (m.resumed) {
      // 座位没了，清掉旧 token 重新来
      sessionStorage.removeItem('fc_token');
    }
    return;
  }
  joined = true;
  mypid = m.pid;
  myname = m.name;
  myteam = m.team;
  sessionStorage.setItem('fc_token', m.token);
  localStorage.setItem('fc_name', m.name);

  els.join.classList.add('hidden');
  els.hud.classList.remove('hidden');
  els.meName.textContent = m.name;
  els.meTeam.textContent = TEAM_CN[m.team] || m.team;
  els.meTeam.style.color = TEAM_HEX[m.team] || '#fff';
  els.meTeam.style.borderColor = `${TEAM_HEX[m.team] || '#fff'}55`;

  typer.setEnabled(true);
  typer.setText(m.text || '');
  if (!m.resumed) toast(`加入 ${TEAM_CN[m.team]}`, 'info');
  else toast('断线重连成功', 'info');
  focusTyping();
}

function onText(m) {
  if (m.text) {
    typer.setText(m.text);
    typer.reset();
  }
}

function onHitsOk(m) {
  if (m.q != null) els.statQueue.textContent = m.q;
  if (m.combo != null) {
    if (m.combo >= 5) {
      els.comboTag.textContent = `⚡ 连击 ×${m.combo}`;
      els.comboTag.classList.remove('hidden');
    } else if (m.combo > 0) {
      els.comboTag.textContent = `连击 ${m.combo}`;
      els.comboTag.classList.remove('hidden');
    } else {
      els.comboTag.classList.add('hidden');
    }
  }
}

function onRoll(m) {
  // 暴露给自动化测试/调试点：服务端确实掷了骰时这里会有记录
  if (Array.isArray(window.__rolls)) window.__rolls.push({ v: m.v, raw: m.raw, used: m.used });
  if (m.used && m.used.length) {
    for (const k of m.used) flashItem(k);
  }
  showDice(m.v);
}

function showDice(v) {
  const face = els.dicePop.querySelector('.dice-face');
  face.textContent = String(v);
  els.dicePop.classList.remove('hidden');
  face.style.animation = 'none';
  void face.offsetWidth;
  face.style.animation = 'diceRoll .8s ease-out';
  clearTimeout(showDice._t);
  showDice._t = setTimeout(() => els.dicePop.classList.add('hidden'), 820);
}

function onEvent(m) {
  const k = m.k || 'info';
  // 商店事件：只给当事人闪一下对应道具标签，全屏 toast 照常显示队伍动态。
  // 之前 flashItem 定义了却没人调用，学生买了道具完全没反馈。
  if (k === 'shop') {
    for (const key of ['shield', 'speed', 'magnet']) {
      if (m.txt && m.txt.includes(ITEM_CN[key])) { flashItem(key); break; }
    }
  }
  toast(m.txt, k);
  if (k === 'win' && lastState && lastState.win) {
    // 胜利弹窗由 state.win 驱动，这里只留 toast
  }
}

function toast(text, kind = 'info') {
  const d = document.createElement('div');
  d.className = `toast ${kind}`;
  d.textContent = text;
  els.toasts.appendChild(d);
  setTimeout(() => d.remove(), 2900);
  // 最多显示 5 条，旧的先撤
  while (els.toasts.children.length > 5) els.toasts.firstChild.remove();
}

// ---------------- 状态 ----------------
function onState(st) {
  lastState = st;
  window.__lastState = st;   // 调试/自动化测试用，方便外部检查权威状态

  // 队伍面板（每队谁到了、谁在线）
  renderTeams(st);

  // 天梯榜
  renderLadder(st);

  // 自己
  if (st.me) {
    els.progTag.textContent = `本轮 ${st.me.prog}/${st.me.to}`;
    els.statQueue.textContent = st.me.q;
  }
  const me = st.planes.find((p) => p.i === mypid);
  if (me) {
    els.statCoin.textContent = me.c;
    els.statKill.textContent = me.k;
    renderItems(me.it);
  }

  // 3D
  board.syncState(st);

  // 守护窗
  if (st.gd) handleGuardState(st.gd);
  else if (gdState) closeGuard();

  // 胜利
  if (st.ph === 'over' && st.win) showWin(st.win);
  else if (st.ph !== 'over') els.winOverlay.classList.add('hidden');

  // 开局提示
  els.hintBar.classList.toggle('hidden', st.ph === 'play');
  if (st.ph === 'lobby') els.hintBar.textContent = '等待老师开始比赛…';
}

function renderTeams(st) {
  const grid = els.teamsPanel;
  const need = Math.ceil((st.planes.length ? 0 : 0)); void need;

  const grouped = { red: [], green: [], yellow: [], blue: [] };
  for (const p of st.planes) (grouped[p.tm] ||= []).push(p);

  let html = '<div class="teams-grid">';
  for (const t of ['red', 'green', 'yellow', 'blue']) {
    const list = grouped[t] || [];
    if (!list.length) continue;
    const doneN = list.filter((p) => p.done).length;
    const half = Math.max(1, Math.floor((list.length + 1) / 2));
    html += `<div class="team-col" style="color:${TEAM_HEX[t]}">`;
    html += `<div class="team-col-head">${TEAM_CN[t]} <span style="font-size:10px;opacity:.8">${doneN}/${half}</span></div>`;
    for (const p of list) {
      const cls = `team-member${p.done ? ' done' : ''}${p.on ? '' : ' off'}`;
      const flag = p.done ? '<span class="tm-flag">🏁</span>' : '';
      const kk = p.k > 0 ? `<span style="color:#ff9f7d">${p.k}⚔</span>` : '';
      html += `<div class="${cls}"><span>${escapeHtml(p.n)}</span><span>${kk}${flag}</span></div>`;
    }
    html += '</div>';
  }
  html += '</div>';
  grid.innerHTML = html;
}

function renderLadder(st) {
  if (!st.lad || !st.lad.length) {
    els.ladder.innerHTML = '<div class="ladder-empty">还没有击落记录</div>';
    return;
  }
  let html = '';
  st.lad.forEach((r, i) => {
    html += `<div class="ladder-row">`
      + `<span class="ladder-rank">${i + 1}</span>`
      + `<span class="ladder-name" style="color:${TEAM_HEX[r.t]}">${escapeHtml(r.n)}</span>`
      + `<span class="ladder-k">${r.k}</span>`
      + '</div>';
  });
  els.ladder.innerHTML = html;
}

function renderItems(items) {
  const order = ['shield', 'speed', 'magnet'];
  const label = { shield: '🛡护盾', speed: '⚡加速', magnet: '🧲磁铁' };
  let html = '';
  for (const k of order) {
    const n = items[k] || 0;
    if (n > 0) html += `<span class="item-chip ${k}">${label[k]} ${n}</span>`;
  }
  els.meItems.innerHTML = html;
}

/** 道具中文名，用于把商店事件映射回标签 */
const ITEM_CN = { shield: '护盾', speed: '加速', magnet: '磁铁' };

function flashItem(k) {
  const chip = els.meItems.querySelector(`.item-chip.${k}`);
  if (!chip) return;
  chip.style.transition = 'none';
  chip.style.transform = 'scale(1.35)';
  chip.style.filter = 'brightness(1.8)';
  setTimeout(() => {
    chip.style.transition = 'transform .35s, filter .35s';
    chip.style.transform = '';
    chip.style.filter = '';
  }, 30);
}

function escapeHtml(s) {
  return String(s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
}

// ---------------- 守护窗 ----------------
const FIST = ['✊', '✌', '🖐'];
const FIST_CN = ['石头', '剪刀', '布'];

function handleGuardState(gd) {
  gdState = gd;
  // 注意：答题→猜拳 是同一次守护（id 不变），所以不能只看 id 变化，
  // 必须以服务端给的 st 为准切换界面，否则答对后界面卡在答题区、学生看不到猜拳。
  if (gd.st === 'question') {
    if (gdDialogId !== gd.id || els.gdRps.classList.contains('hidden') === false) {
      gdDialogId = gd.id;
      openGuardQuestion(gd);
    } else if (gd.q) {
      els.gdQuestion.textContent = gd.q;
    }
    setGuardTimer(gd.left);
  } else if (gd.st === 'rps') {
    if (gdDialogId !== gd.id || els.gdRps.classList.contains('hidden')) {
      gdDialogId = gd.id;
      openGuardRps(gd);
    } else if (gd.targetName) {
      els.gdEnemyName.textContent = gd.targetName;
    }
    setGuardTimer(gd.left);
  }
}

function setGuardTimer(left) {
  if (left == null) return;
  els.guardTimer.textContent = String(left);
  els.guardTimer.classList.toggle('urgent', left <= 8);
}

function openGuardQuestion(gd) {
  els.guard.classList.remove('hidden');
  els.gdRps.classList.add('hidden');
  els.gdAnswerRow.classList.remove('hidden');
  els.gdPickRow.classList.add('hidden');
  els.gdEnd.classList.add('hidden');
  els.gdQuestion.classList.remove('hidden');
  els.gdQuestion.textContent = gd.q || '出题中…';
  els.gdQuestion.style.color = '';
  for (const b of els.gdAnswerRow.querySelectorAll('button')) b.disabled = !gd.q;
  rpsDone = false;
}

function openGuardRps(gd) {
  els.guard.classList.remove('hidden');
  els.gdQuestion.classList.add('hidden');
  els.gdRps.classList.remove('hidden');
  els.gdAnswerRow.classList.add('hidden');
  els.gdPickRow.classList.remove('hidden');
  els.gdEnd.classList.add('hidden');
  els.gdMine.textContent = '❔';
  els.gdEnemy.textContent = '❔';
  els.gdEnemyName.textContent = gd.targetName || '对手';
  els.gdRpsResult.textContent = '';
  els.gdRpsResult.className = 'gd-rps-result';
  for (const b of els.gdPickRow.querySelectorAll('button')) b.disabled = false;
  rpsDone = false;
}

function closeGuard() {
  els.guard.classList.add('hidden');
  gdDialogId = null;
  gdState = null;
}

els.gdAnswerRow.addEventListener('click', (e) => {
  const btn = e.target.closest('button[data-ans]');
  if (!btn || !gdState) return;
  const ans = btn.dataset.ans === 'true';
  send({ t: 'gd_ans', id: gdState.id, a: ans });
  for (const b of els.gdAnswerRow.querySelectorAll('button')) b.disabled = true;
});

els.gdPickRow.addEventListener('click', (e) => {
  const btn = e.target.closest('button[data-pick]');
  if (!btn || !gdState || rpsDone) return;
  const pk = Number(btn.dataset.pick);
  send({ t: 'gd_pick', id: gdState.id, p: pk });
  els.gdMine.textContent = FIST[pk];
  for (const b of els.gdPickRow.querySelectorAll('button')) b.disabled = true;
});

function onGuardQuestion(m) {
  // 服务端单独推的题目（AI 结果比 state 先到）
  if (!gdState || gdState.id !== m.id) {
    gdState = { st: 'question', id: m.id, q: m.q };
    gdDialogId = m.id;
  } else {
    gdState.st = 'question';
  }
  gdState.q = m.q;
  openGuardQuestion(gdState);
  setGuardTimer(m.left);
}

function onGuardRps(m) {
  // 答题→猜拳 id 不变，所以这里必须无条件切到猜拳界面，
  // 只靠「id 不同才 openGuardRps」会让答对后仍停在答题区。
  if (m.stage === 'ready') {
    if (!gdState || gdState.id !== m.id) {
      gdState = { st: 'rps', id: m.id, targetName: m.targetName };
      gdDialogId = m.id;
      openGuardRps(gdState);
    } else {
      gdState.st = 'rps';
      if (m.targetName) {
        els.gdEnemyName.textContent = m.targetName;
        gdState.targetName = m.targetName;
      }
      if (els.gdRps.classList.contains('hidden')) openGuardRps(gdState);
      if (m.left != null) setGuardTimer(m.left);
    }
    return;
  }
  if (m.stage === 'reveal') {
    rpsDone = true;
    els.gdEnemy.textContent = FIST[m.enemy];
    els.gdMine.textContent = FIST[m.mine];
    const res = m.result;
    els.gdRpsResult.className = `gd-rps-result ${res}`;
    if (res === 'draw') {
      els.gdRpsResult.textContent = `都出${FIST_CN[m.mine]}，平局！再选一次`;
      for (const b of els.gdPickRow.querySelectorAll('button')) b.disabled = false;
      setTimeout(() => { rpsDone = false; }, 400);
    } else if (res === 'win') {
      els.gdRpsResult.textContent = `你出${FIST_CN[m.mine]}，对手出${FIST_CN[m.enemy]} —— 你赢了！`;
    } else {
      els.gdRpsResult.textContent = `你出${FIST_CN[m.mine]}，对手出${FIST_CN[m.enemy]} —— 你输了`;
    }
  }
}

const GD_TXT = {
  win: '🎉 猜拳获胜！对手被打回停机坪',
  lose: '😔 猜拳落败，对手守住了',
  wrong: '❌ 答错了，守护结束',
  no_target: '🤷 答对了，但没有可挑战的敌方到达者',
  timeout: '⏰ 超时了，守护结束',
};

function onGuardEnd(m) {
  if (gdState && m.id !== gdState.id) return;
  const res = m.result || 'timeout';
  if (res === 'wrong') {
    els.gdQuestion.textContent = m.why || '答错了';
    els.gdQuestion.style.color = '#ff8b7d';
  }
  for (const b of els.gdAnswerRow.querySelectorAll('button')) b.disabled = true;
  for (const b of els.gdPickRow.querySelectorAll('button')) b.disabled = true;

  els.gdAnswerRow.classList.add('hidden');
  els.gdPickRow.classList.add('hidden');
  els.gdEnd.classList.remove('hidden');
  els.gdEnd.className = `guard-end ${res === 'win' ? 'win' : (res === 'lose' || res === 'wrong' ? 'lose' : 'neutral')}`;
  els.gdEnd.textContent = GD_TXT[res] || '守护结束';

  setTimeout(() => {
    if (!gdState || gdState.id !== m.id) return;
    closeGuard();
    els.gdEnd.classList.add('hidden');
    els.gdQuestion.style.color = '';
  }, 2200);
}

// ---------------- 胜利 ----------------
function showWin(w) {
  els.winOverlay.classList.remove('hidden');
  els.winTeam.textContent = `${w.teamCn} 获胜`;
  els.winMembers.innerHTML = w.members.map((n) => escapeHtml(n)).join('、');
  const el = w.elapsed ? `${Math.floor(w.elapsed / 60)} 分 ${Math.round(w.elapsed % 60)} 秒` : '—';
  els.winStats.textContent = `${w.members.length}/${w.total} 人到达 · 用时 ${el}`;
}

function onKicked() {
  els.connBar.classList.remove('hidden');
  els.connBar.textContent = '你被老师请离了教室';
  typer.setEnabled(false);
}

// ---------------- 输入 ----------------
function focusTyping() {
  // 用一个隐藏输入框或者直接监听 window 都可以；这里直接监听 window，简单可靠
}

window.addEventListener('keydown', (e) => {
  if (els.guard && !els.guard.classList.contains('hidden')) {
    // 守护弹窗期间不抢按键
    return;
  }
  if (!joined) return;
  if (e.ctrlKey || e.metaKey || e.altKey) return;
  if (e.key === 'Backspace' || e.key === 'Tab') {
    e.preventDefault();
    return;
  }
  if (e.key.length === 1) {
    e.preventDefault();
    typer.input(e.key);
  }
});

// 触摸屏（平板）：点一下棋盘就聚焦一个隐藏输入框
let hb = null;
function ensureHiddenInput() {
  if (hb) return hb;
  hb = document.createElement('input');
  hb.type = 'text';
  hb.autocapitalize = 'off';
  hb.autocomplete = 'off';
  hb.spellcheck = false;
  hb.style.cssText = 'position:fixed;opacity:0;pointer-events:none;left:-9999px;';
  document.body.appendChild(hb);
  hb.addEventListener('input', () => {
    const v = hb.value || '';
    hb.value = '';
    if (!v) return;
    for (const ch of v) typer.input(ch);
  });
  return hb;
}

els.stage.addEventListener('pointerdown', () => {
  if (!joined) return;
  const h = ensureHiddenInput();
  h.focus();
});
els.typingText.addEventListener('pointerdown', () => {
  if (!joined) return;
  const h = ensureHiddenInput();
  h.focus();
});

// ---------------- 启动 ----------------
async function boot() {
  board = new Board(els.stage);
  typer = new Typer(els.typingText);
  typer.onHit = (n) => send({ t: 'hits', n });
  typer.onTypo = (n) => send({ t: 'err', n });
  typer.onWrongChar = () => {};
  // 暴露给自动化测试：原文（空格是普通空格，不是 textContent 里的 nbsp）
  window.__typer = typer;

  try {
    const r = await fetch('/api/geo');
    const api = await r.json();
    board.setGeometry(api);
  } catch (e) {
    console.error('几何加载失败', e);
  }

  // 有 token 就直接尝试续上，省得每次刷新都要重输名字
  const token = sessionStorage.getItem('fc_token');
  const name = localStorage.getItem('fc_name');
  if (token && name) {
    connect(name);
  } else {
    els.nameInput.focus();
  }
}

boot();
