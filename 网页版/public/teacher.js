/**
 * 教师控制台。
 *
 * 桌面端操作，不走学生端那套打字逻辑，所以不用 Three.js，纯表格 + 按钮。
 * 需要口令才能改状态（防止学生乱点「重开」），口令存在 teacher_token.txt。
 */
const $ = (id) => document.getElementById(id);

const TEAM_CN = { red: '红队', green: '绿队', yellow: '黄队', blue: '蓝队' };
const TEAM_HEX = { red: '#e34234', green: '#43b06a', yellow: '#f6be00', blue: '#0079c1' };

let ws = null;
let token = sessionStorage.getItem('fc_teacher_token') || '';
let joined = false;
let mypid = null;
let last = null;
let manualReconnect = false;   // 手动重连时抑制 onclose 的自动重连，避免开出两条连接

if (token) $('tokenInput').value = token;

$('loginBtn').addEventListener('click', () => {
  token = $('tokenInput').value.trim();
  if (!token) return;
  sessionStorage.setItem('fc_teacher_token', token);
  joined = false;
  mypid = null;
  manualReconnect = true;
  connect();
});

$('tokenInput').addEventListener('keydown', (e) => {
  if (e.key === 'Enter') $('loginBtn').click();
});

$('btnStart').addEventListener('click', () => cmd({ cmd: 'start' }));
$('btnReset').addEventListener('click', () => {
  if (confirm('确定重开一局？所有进度、代币、击杀都会清空。')) cmd({ cmd: 'reset' });
});
$('btnRefresh').addEventListener('click', () => cmd({ cmd: 'status' }));

$('btnText').addEventListener('click', () => {
  const text = $('textArea').value.trim();
  if (!text) return;
  cmd({ cmd: 'text', text });
});
$('btnCombo').addEventListener('click', () => {
  cmd({ cmd: 'combo', on: $('comboOn').value === '1', chance: Number($('comboChance').value) / 100 });
});
$('btnAi').addEventListener('click', () => {
  $('aiResult').textContent = '请求中…';
  cmd({ cmd: 'ai_test' });
});

function wsUrl() {
  const proto = location.protocol === 'https:' ? 'wss' : 'ws';
  return `${proto}://${location.host}/ws`;
}

function connect() {
  if (ws && ws.readyState <= 1) { try { ws.close(); } catch { /* ignore */ } }
  ws = new WebSocket(wsUrl());
  ws.onopen = () => {
    // 教师端是旁观者：不进队伍、不占座位、不算胜负分母，但能看到全部状态
    ws.send(JSON.stringify({ t: 'join', name: '教师', spectator: true }));
  };
  ws.onmessage = (ev) => {
    let m; try { m = JSON.parse(ev.data); } catch { return; }
    onMsg(m);
  };
  ws.onclose = () => {
    setLoginState('已断开', 'off');
    joined = false;
    if (manualReconnect) { manualReconnect = false; return; }
    setTimeout(connect, 1500);
  };
}

function cmd(obj) {
  // 这两个是用户主动点按钮才会走到的分支，用 alert 提示是可以的
  // （与 onTeacherReply 里的后台回调不同，那里绝不能弹窗）
  if (!token) { alert('请先输入教师口令'); return; }
  if (!ws || ws.readyState !== 1) { alert('连接已断开，稍候再试'); return; }
  ws.send(JSON.stringify({ t: 'teacher', token, ...obj }));
}

function onMsg(m) {
  switch (m.t) {
    case 'welcome':
      if (m.ok) {
        joined = true;
        mypid = m.pid;
        // 只有确实带了口令才去查状态；没登录就查会拿到「口令不对」，
        // 早期版本用 alert 弹这个错，会把整页卡住（背景请求不该阻塞界面）
        if (token) {
          setLoginState('已登录', 'on');
          cmd({ cmd: 'status' });
        } else {
          setLoginState('未登录', 'off');
        }
      } else {
        setLoginState('连接异常', 'off');
      }
      return;
    case 'state': return onState(m);
    case 'evt': return addLog(m.txt, m.k);
    case 'text':
      $('textArea').value = m.text || '';
      $('textState').textContent = '已生效';
      $('textState').className = 'pill on';
      return;
    case 'teacher': return onTeacherReply(m);
    default: return undefined;
  }
}

function setLoginState(txt, cls) {
  $('loginState').textContent = txt;
  $('loginState').className = `pill ${cls}`;
}

function onTeacherReply(m) {
  if (m.err) {
    // 用行内提示代替 alert：后台轮询不该弹窗，否则会挡住按钮点击
    setLoginState(m.err === '口令不对' ? '未登录' : '出错', 'off');
    if (m.err !== '口令不对') addLog(`⚠ ${m.err}`, 'info');
    return;
  }
  if (m.cmd === 'status') {
    $('sAi').textContent = m.ai && m.ai.enabled ? '在线' : '内置题库';
    // ai.last.detail 本身已含「模型=xxx」，这里不要再拼一遍模型名
    $('aiResult').textContent = m.ai
      ? (m.ai.enabled ? (m.ai.last ? m.ai.last.detail : '') : '未配置 key，使用内置题库')
      : '';
    if (m.text) $('textArea').value = m.text;
    // 回填连击开关与概率，否则输入框一直是空的，老师看不出当前设置
    if (typeof m.combo === 'boolean') $('comboOn').value = m.combo ? '1' : '0';
    if (typeof m.chance === 'number') $('comboChance').value = Math.round(m.chance * 100);
    return;
  }
  if (m.cmd === 'ai_test') {
    $('aiResult').textContent = m.q
      ? `✅ ${m.q.q}（答案：${m.q.a ? '对' : '错'}）`
      : `❌ 失败：${m.ai ? m.ai.last.detail : '未知'}`;
    return;
  }
  if (m.cmd === 'start') addLog('老师开始了比赛', 'info');
  if (m.cmd === 'reset') addLog('老师重开了一局', 'info');
  if (m.cmd === 'text') { $('textState').textContent = '已生效'; $('textState').className = 'pill on'; }
}

function onState(st) {
  last = st;
  const online = st.planes.filter((p) => p.on).length;
  $('sOnline').textContent = online;
  $('sTotal').textContent = st.planes.length;
  $('sPhase').textContent = { lobby: '候场', play: '进行中', over: '已结束' }[st.ph] || st.ph;
  $('sRound').textContent = st.rd;
  const el = Math.round(st.el || 0);
  $('sElapsed').textContent = `${Math.floor(el / 60)}:${String(el % 60).padStart(2, '0')}`;

  // 各队
  const grouped = { red: [], green: [], yellow: [], blue: [] };
  for (const p of st.planes) (grouped[p.tm] ||= []).push(p);
  let html = '';
  for (const t of ['red', 'green', 'yellow', 'blue']) {
    const list = grouped[t] || [];
    if (!list.length) {
      html += `<div class="tcol" style="opacity:.45"><h4 style="color:${TEAM_HEX[t]}">${TEAM_CN[t]}<span>空</span></h4></div>`;
      continue;
    }
    const doneN = list.filter((p) => p.done).length;
    const half = Math.max(1, Math.floor((list.length + 1) / 2));
    html += `<div class="tcol"><h4 style="color:${TEAM_HEX[t]}">${TEAM_CN[t]}<span>${doneN}/${half}</span></h4>`;
    for (const p of list) {
      const cls = `tmem${p.done ? ' done' : ''}${p.on ? '' : ' off'}`;
      const k = p.k > 0 ? ` <span style="color:#ff9f7d">${p.k}⚔</span>` : '';
      const c = ` <span style="color:#9fd8ff">${p.c}币</span>`;
      html += `<div class="${cls}" data-pid="${p.i}"><span>${esc(p.n)}${k}${c}</span>`
        + `<button class="tact" data-kick="${p.i}">踢</button></div>`;
    }
    html += '</div>';
  }
  $('teamsBox').innerHTML = html;

  // 绑定踢人
  for (const b of $('teamsBox').querySelectorAll('[data-kick]')) {
    b.addEventListener('click', () => {
      const pid = Number(b.dataset.kick);
      if (confirm(`确定请离这位同学？`)) cmd({ cmd: 'kick', pid });
    });
  }

  if (st.ph === 'over' && st.win) {
    $('sPhase').textContent = `已结束（${st.win.teamCn}）`;
  }
}

function addLog(txt, kind = 'info') {
  const d = document.createElement('div');
  d.className = kind;
  const t = new Date();
  d.textContent = `${String(t.getHours()).padStart(2, '0')}:${String(t.getMinutes()).padStart(2, '0')}:${String(t.getSeconds()).padStart(2, '0')}  ${txt}`;
  const box = $('logBox');
  box.appendChild(d);
  while (box.children.length > 200) box.firstChild.remove();
  box.scrollTop = box.scrollHeight;
}

function esc(s) {
  return String(s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
}

function fillUrl() {
  const host = location.hostname;
  $('urlHint').innerHTML = `学生端地址：<a class="link" href="http://${host}:${location.port}/">http://${host}:${location.port}/</a>`
    + ' —— 让同一 wifi 的学生在浏览器里打开这个地址，输名字就能玩。';
}
fillUrl();
connect();
