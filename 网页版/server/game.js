/**
 * 游戏核心（权威服务端）。
 *
 * 设计原则：
 *  1. 一切判定都在服务端。客户端只负责画动画和上报「我打了几个字」「我选了哪个拳」。
 *  2. 移动用查表（rules.js 的 lookupMove），不自己算，保证与 exe 版逐格一致。
 *  3. 不使用 setTimeout 驱动逻辑，由单一 tick 循环推进，避免多人并发时状态错乱。
 *
 * 与旧版的关键对齐点：
 *  - 停机坪 5/6 都能起飞（旧版把 5 当 6）
 *  - 环上最后一格 off=92，下一步转弯进跑道
 *  - 终点必须正好踩到，多余步数反弹
 *  - 某队到达人数 >= ceil(队伍人数/2) 即获胜
 *  - 道具自动购买、自动生效，学生无需操作
 *  - Combo 连对 5 字触发，按概率击落前方敌机
 *  - 被击落 → 回停机坪；护盾可挡一次
 */
import {
  TEAM_ORDER, TEAM_CN, RING_N, RUNWAY_START, POS_DONE,
  CHARS_PER_ROLL, teamNeed, lookupMove, posCoord, baseSlot,
  startPad, isAhead, isAirborne, ITEMS, AUTO_BUY_ORDER, AUTO_ITEM_CAP,
  FX_DUR, COMBO_NEED, COMBO_MAX, GEO,
} from './rules.js';

const PHASE = {
  BASE: 'base', READY: 'ready', RING: 'ring', RUNWAY: 'runway', DONE: 'done',
};

// 动画时长（秒）。服务端按这些值算 endAt，到点才结算，保证「动画演完才落子」
// ANIM_SPEED 只用于调试/自动化测试：设成 10 就是十倍速，正常启动不受影响。
const SPEED = Math.max(1, Number(process.env.ANIM_SPEED) || 1);
const DICE_DUR = 0.8 / SPEED;      // 骰子滚动
const STEP_DUR = 0.34 / SPEED;     // 环上每格
const TAKEOFF_DUR = 0.9 / SPEED;   // 停机坪起飞到待命点

let nextPid = 1;

class Player {
  constructor(name, team, slot, conn) {
    this.pid = nextPid++;
    this.name = name;
    this.team = team;
    this.slot = slot;
    this.conn = conn;
    this.connected = true;
    this.done = false;

    this.prog = 0;          // 已打对字数（累计到 CHARS_PER_ROLL 给一次掷骰）
    this.queue = 0;         // 待掷骰次数
    this.combo = 0;         // 连续打对字数
    this.errors = 0;

    this.coin = 0;          // 代币
    this.items = {};        // {shield:n, speed:n, magnet:n}
    this.kills = 0;

    const s = baseSlot(team, slot);
    this.plane = { ph: PHASE.BASE, pos: null, x: s.x, y: s.y };

    // 动画状态：客户端按 segs 逐段播放；服务端只记「正在移动」
    this.act = null;

    // 近期特效（客户端播放用）
    this.fx = null;
    this.fxExtra = [];
  }

  get airborne() { return isAirborne(this); }
}

class Game {
  constructor(opts = {}) {
    this.phase = 'lobby';       // lobby | play | over
    this.players = new Map();
    this.round = 1;
    this.winner = null;
    this.startAt = 0;
    this.text = opts.text || DEFAULT_TEXT;
    this.events = [];           // 待广播的事件队列
    this.now = 0;

    // 击落相关
    this.kills = new Map();     // pid -> 击杀数
    this.killBy = new Map();    // 被击落pid -> 凶手pid
    this.killUntil = new Map(); // pid -> 剩余秒

    // 守护相关
    this.gd = new Map();        // pid -> 守护状态
    this.gdSeq = 0;
    this.gdPending = new Map(); // pid -> 等待中的机会数
    this.gdProgress = new Map(); // pid -> 到达后累计的余数字数

    // Combo 设置
    this.comboEnable = opts.comboEnable !== false;
    this.comboChance = typeof opts.comboChance === 'number' ? opts.comboChance : 0.3;

    // 守护出题器（可注入，测试时替换为同步题库）
    this.questionProvider = opts.questionProvider || null;
    this.rpsRandom = opts.rpsRandom || Math.random;
    this.random = opts.random || Math.random;
  }

    // ---------- 玩家加入 / 离开 ----------
  addPlayer(name, conn) {
    // 队伍分配：优先补人数最少的队，保持四队均衡
    const counts = TEAM_ORDER.map((t) => {
      let n = 0;
      for (const p of this.players.values()) if (p.team === t) n++;
      return { t, n };
    });
    const team = counts.sort((a, b) => a.n - b.n)[0].t;
    const slot = counts.find((c) => c.t === team).n;

    const p = new Player(name, team, slot, conn);
    this.players.set(p.pid, p);
    return p;
  }

  removePlayer(pid) {
    const p = this.players.get(pid);
    if (p) {
      // 不直接删除：保留在列表里显示「离线」，重开一局才清
      p.connected = false;
    }
  }

  // ---------- 打字上报 ----------
  /**
   * 客户端只上报「打对了几个字」，服务端负责累计与连击判定。
   * @param {number} n 本次打对的字数（1..50）
   */
  onHits(p, n) {
    if (this.phase !== 'play' || !p || !p.connected) return;
    n = Math.floor(n);
    if (!(n > 0)) return;
    if (n > 50) n = 50;

    if (p.done && p.plane.ph === PHASE.DONE) {
      const total = (this.gdProgress.get(p.pid) || 0) + n;
      this.gdProgress.set(p.pid, total % CHARS_PER_ROLL);
      this.gdPending.set(p.pid, (this.gdPending.get(p.pid) || 0) + Math.floor(total / CHARS_PER_ROLL));
      this.maybeStartGuard(p);
      this.sendTo(p.pid, { t: 'hits_ok', g: total % CHARS_PER_ROLL, q: p.queue, combo: p.combo });
      return;
    }

    const before = p.combo;
    p.combo = Math.min(COMBO_MAX, p.combo + n);
    p.prog += n;
    while (p.prog >= CHARS_PER_ROLL) {
      p.prog -= CHARS_PER_ROLL;
      p.queue += 1;
    }

    // 连击满 5 字触发的次数（一次上报可能跨过多个 5）
    const trig = Math.floor(p.combo / COMBO_NEED) - Math.floor(before / COMBO_NEED);
    for (let i = 0; i < trig; i++) {
      if (p.combo < COMBO_NEED) break;
      this.onCombo(p);
    }

    this.sendTo(p.pid, { t: 'hits_ok', g: p.prog, q: p.queue, combo: p.combo });
  }

  /** 打错一个字：连击立刻归零（连续正确才算连击） */
  onTypo(p, n = 1) {
    if (!p) return;
    p.combo = 0;
    p.errors += Math.max(1, Math.floor(n));
  }

  // ---------- 掷骰 ----------
  /**
   * 只掷点数、不落位（道具消耗与特效在这一步完成）。
   * 拆成两步是为了让客户端先把「骰子滚动」演完，再收到落点链，
   * 否则画面会出现「影子先飞、骰子后滚」的错位。
   */
  rollDice(p) {
    // 1..6
    const raw = 1 + Math.floor(this.random() * 6);
    // 停机坪 5/6 都算起飞（旧版把 5 当 6）
    let v = raw;
    if (p.plane.ph === PHASE.BASE && v === 5) v = 6;

    const used = [];

    // 道具：加速符 ×2（最多 12），磁铁 +3（最多 12）
    if (p.plane.ph !== PHASE.BASE) {
      if ((p.items.speed || 0) > 0 && v > 0) {
        p.items.speed -= 1;
        if (p.items.speed <= 0) delete p.items.speed;
        v = Math.min(12, v * 2);
        used.push('speed');
        this.setFx(p, 'speed', FX_DUR.speed);
      }
      if ((p.items.magnet || 0) > 0 && v > 0) {
        p.items.magnet -= 1;
        if (p.items.magnet <= 0) delete p.items.magnet;
        v = Math.min(12, v + 3);
        used.push('magnet');
        this.setFx(p, 'magnet', FX_DUR.magnet);
      }
    }

    return { v, raw, used };
  }

  /** 掷骰并立刻落位（测试/简化调用用；网络层走 beginRoll + tick 两段式） */
  roll(p) {
    const r = this.rollDice(p);
    this.movePlane(p, r.v);
    return r;
  }

  /**
   * 第一段：只滚骰子。把 p.act 停在 dice 阶段，tick 到点后再算落点。
   * 返回 { v, raw, used }，网络层把这个 v 下发给客户端播骰子动画。
   */
  beginRoll(p) {
    const r = this.rollDice(p);
    p.act = { v: r.v, raw: r.raw, stage: 'dice', segs: [], t0: this.now, endAt: this.now + DICE_DUR };
    return r;
  }

  /**
   * 推进一个玩家的动作状态机，由单一 tick 循环调用。
   * 返回 true 表示这一帧状态有变化（网络层据此决定是否下发）。
   */
  advance(p) {
    const act = p.act;
    if (!act) return false;
    if (this.now < act.endAt) return false;
    if (act.stage === 'dice') {
      this.movePlane(p, act.v);
      return true;
    }
    this.finishMove(p);
    return true;
  }

  /** 主循环：所有玩家的动作 + 排队掷骰 + 守护超时。now 用毫秒单调时间 */
  tick(now) {
    this.now = now / 1000;
    let dirty = false;

    for (const p of this.players.values()) {
      if (p.act) {
        if (this.advance(p)) dirty = true;
        continue;
      }
      // 没有动作在播，且攒下了掷骰次数 → 开下一轮
      if (this.phase !== 'play' || !p.connected || p.queue <= 0) continue;
      if (![PHASE.BASE, PHASE.READY, PHASE.RING, PHASE.RUNWAY].includes(p.plane.ph)) continue;
      p.queue -= 1;
      const r = this.beginRoll(p);
      this.sendTo(p.pid, {
        t: 'roll', i: p.pid, v: r.v, raw: r.raw, used: r.used,
        n: p.name, team: p.team, q: p.queue, el: this.elapsed(),
      });
      if (r.used.length) this.pushEvent('item', `🎁 ${p.name} 的${r.used.map((k) => ITEMS[k].name).join('+')}生效，点数变 ${r.v}`);
      dirty = true;
    }

    if (this.checkGuardTimeout()) dirty = true;
    for (const p of this.players.values()) {
      const st = this.gd.get(p.pid);
      if (st?.st === 'done' && this.now >= st.nextAt) {
        if (this.maybeStartGuard(p)) dirty = true;
      }
    }
    return dirty;
  }

  /** 守护答题/猜拳超时检查，超时自动收尾，绝不把学生卡在全屏遮罩 */
  checkGuardTimeout() {
    let dirty = false;
    for (const [pid, st] of this.gd) {
      if (st.st !== 'question' && st.st !== 'rps') continue;
      if (this.now <= st.deadline) continue;
      const p = this.players.get(pid);
      const wasQuestion = st.st === 'question';
      st.st = 'done';
      st.result = 'timeout';
      st.nextAt = this.now + 2.2;
      if (p) {
        this.sendTo(pid, { t: 'gd_end', id: st.id, result: 'timeout' });
        this.pushEvent('guard', `守护：${p.name}${wasQuestion ? '答题超时' : '猜拳超时'}`);
      }
      dirty = true;
    }
    return dirty;
  }

  /** 执行一次移动，把落点链存进 p.act 供客户端播动画 */
  movePlane(p, v) {
    const ph = p.plane.ph;
    const pos = p.plane.pos;

    // 停机坪：只有 5/6 起飞，飞到待命点
    if (ph === PHASE.BASE) {
      if (v < 5) {
        p.act = { v, stage: 'move', segs: [], wasted: true, t0: this.now, endAt: this.now + 0.5 };
        return;
      }
      const pad = startPad(p.team);
      p.act = {
        v,
        stage: 'move',
        segs: [{ kind: 'takeoff', from: null, to: null, x: pad.x, y: pad.y, dur: TAKEOFF_DUR, ready: true }],
        final: null,
        t0: this.now,
        endAt: this.now + TAKEOFF_DUR,
      };
      return;
    }

    const mv = lookupMove(p.team, pos, ph === PHASE.READY ? 'ready' : (pos < RUNWAY_START ? 'ring' : 'runway'), v);
    const segs = [];
    let prev = ph === PHASE.READY ? null : pos;
    // 时间轴：每段的 at 是相对起点的偏移，客户端按此排动画；endAt 给服务端到点结算
    let at = 0;

    for (const q of mv.steps) {
      const a = prev === null ? startPad(p.team) : posCoord(p.team, prev);
      const b = q >= POS_DONE ? posCoord(p.team, POS_DONE - 1) : posCoord(p.team, q);
      segs.push({
        kind: 'step', from: prev, to: q,
        x: b.x, y: b.y, fx: a.x, fy: a.y,
        dur: STEP_DUR,
        at,
        jump: false,
      });
      at += STEP_DUR;
      prev = q;
    }

    p.act = {
      v,
      stage: 'move',
      segs,
      final: mv.steps.length ? mv.steps[mv.steps.length - 1] : pos,
      done: mv.done,
      t0: this.now,
      endAt: this.now + Math.max(0.4, at),
    };
  }

  /** 动画播完，落定到实际位置（服务端权威） */
  finishMove(p) {
    const act = p.act;
    if (!act) return;
    p.act = null;

    if (act.wasted) return;

    // 起飞：进入 ready
    if (act.segs && act.segs[0] && act.segs[0].kind === 'takeoff') {
      p.plane.ph = PHASE.READY;
      p.plane.pos = null;
      const pad = startPad(p.team);
      p.plane.x = pad.x;
      p.plane.y = pad.y;
      this.pushEvent('takeoff', `✈ ${p.name} 起飞了！`);
      return;
    }

    if (!act.segs.length) return;

    const final = act.final;
    if (final >= POS_DONE) {
      this.arriveDone(p);
      return;
    }

    p.plane.pos = final;
    p.plane.ph = final < RING_N ? PHASE.RING : PHASE.RUNWAY;
    const c = posCoord(p.team, final);
    p.plane.x = c.x;
    p.plane.y = c.y;
    this.setFx(p, 'land', FX_DUR.land);
    this.resolveCollision(p);
  }

  /** 到达终点 */
  arriveDone(p) {
    p.plane.ph = PHASE.DONE;
    p.plane.pos = POS_DONE;
    p.done = true;
    const need = teamNeedFor(this, p.team);
    const doneN = countDone(this, p.team);
    this.pushEvent('done', `✈ ${p.name} 安全撤离，${TEAM_CN[p.team]}再撤 ${Math.max(0, need - doneN)} 人即获胜（${doneN}/${need}）`);
    this.setFx(p, 'done', FX_DUR.done);
    this.gdProgress.delete(p.pid);
    this.gdPending.delete(p.pid);
    this.checkWin();
  }

  // ---------- 调试（仅 DEBUG_CMD=1 时由 index.js 调用） ----------
  /** 直接把某人摆到环上/跑道/终点，用于自动化测试与课堂演示 */
  debugPlace(p, dest) {
    p.act = null;
    if (dest === 'done') {
      p.plane.pos = POS_DONE;
      p.plane.ph = PHASE.DONE;
      this.arriveDone(p);
      return;
    }
    const n = Number(dest);
    if (n >= POS_DONE) {
      p.plane.pos = POS_DONE;
      p.plane.ph = PHASE.DONE;
      this.arriveDone(p);
      return;
    }
    const c = posCoord(p.team, n);
    p.plane.pos = n;
    p.plane.ph = n < RING_N ? PHASE.RING : PHASE.RUNWAY;
    p.plane.x = c.x;
    p.plane.y = c.y;
    this.clearGuard(p);
    p.done = false;
    this.resolveCollision(p);
  }

  /** 加代币并立刻结算自动购买（测试道具链路用） */
  debugAddCoin(p, n) {
    p.coin += Number(n) || 0;
    if (p.coin < 0) p.coin = 0;
    this.tryAutoShop(p);
  }

  /** 换队（保持座位号，停机坪坐标跟着重算） */
  debugSetTeam(p, team) {
    p.team = team;
    const s = baseSlot(team, p.slot);
    if (p.plane.ph === PHASE.BASE) { p.plane.x = s.x; p.plane.y = s.y; }
    else if (p.plane.ph === PHASE.READY) {
      const pad = startPad(team);
      p.plane.x = pad.x; p.plane.y = pad.y;
    } else if (p.plane.pos != null && p.plane.pos < POS_DONE) {
      const c = posCoord(team, p.plane.pos);
      p.plane.x = c.x; p.plane.y = c.y;
    }
  }

  // ---------- 撞机 / 击落 ----------
  resolveCollision(p) {
    if (p.plane.ph !== PHASE.RING || p.plane.pos == null) return;
    for (const q of this.players.values()) {
      if (q === p || q.team === p.team) continue;
      if (q.plane.ph !== PHASE.RING || q.plane.pos == null) continue;
      if (q.done) continue;
      // 同格 = 撞机。全局格号比较
      const pi = ringIndexGlobal(p.team, p.plane.pos);
      const qi = ringIndexGlobal(q.team, q.plane.pos);
      if (pi !== qi) continue;

      // 对方有护盾 → 挡下，自己不掉
      if ((q.items.shield || 0) > 0) {
        q.items.shield -= 1;
        if (q.items.shield <= 0) delete q.items.shield;
        this.setFx(q, 'shield', FX_DUR.shield);
        this.setFx(p, 'hit', FX_DUR.hit);
        this.pushEvent('shield', `🛡 ${q.name} 的护盾挡下了 ${p.name} 的撞击`);
        continue;
      }

      // 击落：对方回停机坪，自己 +1 击杀 +1 币
      this.knockDown(p, q, 'collide');
    }
  }

  /** 把 victim 打回停机坪，记凶手 */
  knockDown(killer, victim, reason) {
    const slot = baseSlot(victim.team, victim.slot);
    const oldPos = victim.plane.pos;
    const oc = oldPos != null ? posCoord(victim.team, oldPos) : null;

    this.clearGuard(victim);
    victim.done = false;
    victim.plane.ph = PHASE.BASE;
    victim.plane.pos = null;
    victim.plane.x = slot.x;
    victim.plane.y = slot.y;

    this.setFx(victim, 'down', FX_DUR.down, oc ? { x: oc.x, y: oc.y } : null);
    this.setFx(killer, 'strike', FX_DUR.strike);

    this.kills.set(killer.pid, (this.kills.get(killer.pid) || 0) + 1);
    this.killBy.set(victim.pid, killer.pid);
    this.killUntil.set(victim.pid, FX_DUR.down);

    killer.coin += 1;
    this.tryAutoShop(killer);

    const msg = reason === 'combo'
      ? `⚡ ${killer.name} 连击触发精准打击，击落 ${victim.name}！`
      : `💥 ${killer.name} 击落了 ${victim.name}（+1代币）`;
    this.pushEvent(reason === 'combo' ? 'combo' : 'kill', msg);
  }

  // ---------- Combo 击落 ----------
  onCombo(p) {
    if (this.phase !== 'play') return null;
    if (!this.comboEnable) return null;
    if (this.random() >= this.comboChance) {
      this.pushEvent('info', `⚡ ${p.name} 连击达成，可惜没打中`);
      return null;
    }
    const target = this.pickAheadTarget(p);
    if (!target) return null;
    if ((target.items.shield || 0) > 0) {
      target.items.shield -= 1;
      if (target.items.shield <= 0) delete target.items.shield;
      this.setFx(target, 'shield', FX_DUR.shield);
      this.setFx(p, 'strike', FX_DUR.strike);
      this.pushEvent('info', `⚡ ${p.name} 连击命中，${target.name} 用护盾挡下了`);
      return null;
    }
    this.knockDown(p, target, 'combo');
    return target;
  }

  /** 随机挑一个「前方且已起飞」的敌机 */
  pickAheadTarget(p) {
    // 攻击者必须自己也在环上、且已起飞，否则没有「前方」可言
    if (!isAirborne(p)) return null;
    const cands = [];
    for (const q of this.players.values()) {
      if (q === p || q.team === p.team) continue;
      if (!isAirborne(q)) continue;
      if (!isAhead(p, q)) continue;
      cands.push(q);
    }
    if (!cands.length) return null;
    return cands[Math.floor(this.random() * cands.length)];
  }

  // ---------- 道具自动购买 ----------
  tryAutoShop(p) {
    let guard = 0;
    while (guard++ < 8) {
      let bought = null;
      for (const key of AUTO_BUY_ORDER) {
        const cap = AUTO_ITEM_CAP;
        const have = p.items[key] || 0;
        const cost = ITEMS[key].cost;
        if (have >= cap) continue;
        if (p.coin < cost) continue;
        p.coin -= cost;
        p.items[key] = have + 1;
        bought = key;
        break;
      }
      if (!bought) break;
      this.setFx(p, bought, 0.9);
      this.pushEvent('shop', `🎁 ${p.name} 自动获得 ${ITEMS[bought].name}（剩 ${p.coin} 币，已自动生效）`);
    }
  }

  // ---------- 特效 ----------
  setFx(p, name, dur, at) {
    const prio = GEO.fx_prio[name] ?? 0;
    const cur = p.fx;
    if (!cur || (GEO.fx_prio[cur.name] ?? 0) < prio) {
      if (cur) p.fxExtra.push({ name: cur.name, dur: cur.dur });
      p.fx = { name, dur, t0: this.now };
      if (at) { p.fx.x = at.x; p.fx.y = at.y; }
    } else {
      p.fxExtra.push({ name, dur });
    }
    // 附加特效去重，最多留 4 个
    p.fxExtra = p.fxExtra.slice(-4);
  }

  // ---------- 胜负 ----------
  checkWin() {
    for (const team of TEAM_ORDER) {
      const members = [...this.players.values()].filter((q) => q.team === team);
      if (!members.length) continue;
      const donePs = members.filter((q) => q.done);
      const need = teamNeed(members.length);
      if (donePs.length < need) continue;
      this.phase = 'over';
      for (const p of this.players.values()) this.clearGuard(p);
      this.winner = {
        team,
        teamCn: TEAM_CN[team],
        members: donePs.map((q) => q.name),
        need,
        total: members.length,
        elapsed: this.elapsed(),
      };
      this.pushEvent('win', `🏆 ${donePs.map((q) => q.name).join('、')} 安全撤离！${TEAM_CN[team]}获胜！（${donePs.length}/${members.length} 人到达）`);
      return;
    }
  }

  elapsed() {
    if (!this.startAt) return 0;
    return Math.max(0, this.now - this.startAt);
  }

  // ---------- 守护机制 ----------
  clearGuard(p) {
    this.gd.delete(p.pid);
    this.gdPending.delete(p.pid);
    this.gdProgress.delete(p.pid);
  }

  maybeStartGuard(p) {
    if (this.phase !== 'play' || !p.done || p.plane.ph !== PHASE.DONE) return false;
    const current = this.gd.get(p.pid);
    if (current && (current.st !== 'done' || this.now < current.nextAt)) return false;
    const pending = this.gdPending.get(p.pid) || 0;
    if (!pending) return false;
    this.gdPending.set(p.pid, pending - 1);
    const id = ++this.gdSeq;
    const st = {
      st: 'question', id, pid: p.pid,
      started: this.now, deadline: this.now + 30,
      q: '', a: null, why: '', src: 'pending',
    };
    this.gd.set(p.pid, st);

    // 出题：优先 AI，失败回落内置题库（异步，不阻塞主循环）
    const finish = (qObj) => {
      const cur = this.gd.get(p.pid);
      if (this.phase !== 'play' || !p.done || p.plane.ph !== PHASE.DONE
        || !cur || cur.id !== id || cur.st !== 'question') return;
      cur.q = qObj.q; cur.a = qObj.a; cur.why = qObj.why || '';
      cur.src = qObj.src || 'fallback';
      cur.deadline = this.now + 30;
      this.sendTo(p.pid, { t: 'gd_q', id, q: cur.q, left: 30, src: cur.src });
    };

    if (this.questionProvider) {
      Promise.resolve(this.questionProvider())
        .then((q) => finish(q || fallbackQuestion(this.random)))
        .catch(() => finish(fallbackQuestion(this.random)));
    } else {
      finish(fallbackQuestion(this.random));
    }
    return true;
  }

  gdAnswer(p, id, answer) {
    if (this.phase !== 'play' || !p.done || p.plane.ph !== PHASE.DONE) return;
    const st = this.gd.get(p.pid);
    if (!st || st.id !== id || st.st !== 'question' || typeof st.a !== 'boolean') return;
    if (this.now > st.deadline) return;

    if (answer !== st.a) {
      st.st = 'done'; st.result = 'wrong'; st.nextAt = this.now + 2.2;
      this.sendTo(p.pid, { t: 'gd_end', id, result: 'wrong', correct: st.a, why: st.why });
      this.pushEvent('guard', `守护：${p.name} 答错了，守护结束`);
      return;
    }

    // 答对：随机挑一名已到达的敌方同学
    const targets = [...this.players.values()].filter(
      (q) => q.team !== p.team && q.done && q.connected,
    );
    if (!targets.length) {
      st.st = 'done'; st.result = 'no_target'; st.nextAt = this.now + 2.2;
      this.sendTo(p.pid, { t: 'gd_end', id, result: 'no_target', why: '没有可挑战的敌方到达者' });
      this.pushEvent('guard', `守护：${p.name} 答题正确，但没有可挑战的敌方到达者`);
      return;
    }

    const target = targets[Math.floor(this.random() * targets.length)];
    st.st = 'rps'; st.target = target.pid; st.deadline = this.now + 30;
    st.myPick = null; st.enemyPick = null;
    this.sendTo(p.pid, {
      t: 'gd_rps', id, stage: 'ready',
      targetName: target.name, targetTeam: TEAM_CN[target.team], left: 30,
    });
    this.pushEvent('guard', `守护：${p.name} 答题正确，挑战 ${target.name} 猜拳`);
  }

  gdPick(p, id, pick) {
    if (this.phase !== 'play' || !p.done || p.plane.ph !== PHASE.DONE) return;
    const st = this.gd.get(p.pid);
    if (!st || st.id !== id || st.st !== 'rps') return;
    if (this.now > st.deadline) return;
    if (![0, 1, 2].includes(pick)) return;

    const target = this.players.get(st.target);
    if (!target || !target.done || target.plane.ph !== PHASE.DONE || target.team === p.team) {
      st.st = 'done'; st.result = 'no_target'; st.nextAt = this.now + 2.2;
      this.sendTo(p.pid, { t: 'gd_end', id, result: 'no_target' });
      return;
    }
    const enemy = Math.floor(this.rpsRandom() * 3);
    st.myPick = pick;
    st.enemyPick = enemy;

    // 0 石头 1 剪刀 2 布；胜 = (my - enemy + 3) % 3 === 2 ? 等等，重新用标准规则
    // 石头胜剪刀、剪刀胜布、布胜石头
    const winMap = { 0: 1, 1: 2, 2: 0 };
    const isWin = winMap[pick] === enemy;
    const isDraw = pick === enemy;

    this.sendTo(p.pid, {
      t: 'gd_rps', id, stage: 'reveal',
      mine: pick, enemy,
      result: isDraw ? 'draw' : (isWin ? 'win' : 'lose'),
    });

    if (isDraw) {
      // 平局：保持 rps 状态，允许重选
      st.deadline = this.now + 30;
      this.pushEvent('guard', `守护猜拳：${p.name} 与 ${target ? target.name : '对手'} 平局，重新来`);
      return;
    }

    if (isWin && target) {
      this.knockDown(p, target, 'guard');
      st.st = 'done'; st.result = 'win'; st.nextAt = this.now + 2.2;
      this.sendTo(p.pid, { t: 'gd_end', id, result: 'win', targetName: target.name });
      this.pushEvent('guard', `守护猜拳：${p.name} 获胜，将 ${target.name} 打回停机坪`);
    } else {
      st.st = 'done'; st.result = 'lose'; st.nextAt = this.now + 2.2;
      this.sendTo(p.pid, { t: 'gd_end', id, result: 'lose', targetName: target ? target.name : '' });
      this.pushEvent('guard', `守护猜拳：${p.name} 落败，${target ? target.name : '对手'} 守住了`);
    }
  }

  // ---------- 事件与下发 ----------
  pushEvent(kind, txt) {
    this.events.push({ t: 'evt', k: kind, txt });
  }

  drainEvents() {
    const out = this.events.slice();
    this.events = [];
    return out;
  }

  sendTo(pid, msg) {
    const p = this.players.get(pid);
    if (p && p.send) p.send(msg);
  }

  /** 某个玩家看到的 state（含自己的守护窗，不含别人答案） */
  stateFor(pid) {
    const me = this.players.get(pid);
    const planes = [];
    const ex = {};

    for (const p of this.players.values()) {
      const item = {
        i: p.pid, n: p.name, tm: p.team,
        ph: p.plane.ph, pos: p.plane.pos,
        x: Math.round(p.plane.x * 100) / 100,
        y: Math.round(p.plane.y * 100) / 100,
        c: p.coin, it: { ...p.items },
        done: p.done, on: p.connected ? 1 : 0,
        k: this.kills.get(p.pid) || 0,
      };
      // 正在移动：下发动画段，客户端据此播动画（ta=已经播了多少秒，用于中途接入对齐）
      if (p.act) {
        item.act = p.act;
        item.ta = Math.round(Math.max(0, this.now - p.act.t0) * 1000) / 1000;
      }
      planes.push(item);

      const e = {};
      if (p.fx) e.f = p.fx.name, e.ft = p.fx.dur, e.f0 = p.fx.t0;
      if (p.fx && p.fx.x != null) { e.fx = p.fx.x; e.fy = p.fx.y; }
      if (p.fxExtra && p.fxExtra.length) e.f2 = p.fxExtra.map((x) => x.name);
      const kb = this.killBy.get(p.pid);
      if (kb) {
        const killer = this.players.get(kb);
        if (killer) { e.kb = killer.name; e.kbi = kb; }
      }
      if (Object.keys(e).length) ex[p.pid] = e;
    }

    const guard = this.gd.get(pid);
    let gd = null;
    if (guard) {
      gd = { st: guard.st, id: guard.id };
      if (guard.st === 'question') {
        gd.q = guard.q;
        gd.left = Math.max(0, Math.round(guard.deadline - this.now));
        gd.src = guard.src;
      }
      if (guard.st === 'rps' && guard.target) {
        const t = this.players.get(guard.target);
        gd.targetName = t ? t.name : '';
        gd.targetTeam = t ? TEAM_CN[t.team] : '';
        gd.left = Math.max(0, Math.round(guard.deadline - this.now));
      }
      if (guard.st === 'done') { gd.result = guard.result; }
    }

    // 天梯榜
    const lad = [...this.players.values()]
      .filter((p) => (this.kills.get(p.pid) || 0) > 0)
      .sort((a, b) => (this.kills.get(b.pid) - this.kills.get(a.pid)) || (a.pid - b.pid))
      .slice(0, 10)
      .map((p) => ({
        i: p.pid, n: p.name, t: p.team,
        k: this.kills.get(p.pid) || 0, c: p.coin,
      }));

    const meItem = me ? planes.find((x) => x.i === me.pid) : null;

    return {
      t: 'state',
      ph: this.phase,
      rd: this.round,
      el: Math.round(this.elapsed() * 10) / 10,
      planes,
      ex,
      gd,
      lad,
      ck: this.comboEnable ? 1 : 0,
      cp: Math.round(this.comboChance * 100),
      win: this.winner,
      me: meItem ? { prog: me.done ? (this.gdProgress.get(me.pid) || 0) : me.prog, combo: me.combo, q: me.queue, to: CHARS_PER_ROLL } : null,
    };
  }
}

// ---------- 内部工具 ----------
const DEFAULT_TEXT =
  'The quick brown fox jumps over the lazy dog. Pack my box with five dozen liquor jugs. '
  + 'How vexingly quick daft zebras jump! Sphinx of black quartz judge my vow.';

function ringIndexGlobal(team, off) {
  const base = GEO.entry_idx[team] ?? 0;
  return (base + off) % RING_N;
}

function teamNeedFor(game, team) {
  const n = [...game.players.values()].filter((p) => p.team === team).length;
  return teamNeed(n);
}

function countDone(game, team) {
  return [...game.players.values()].filter((p) => p.team === team && p.done).length;
}

/** 内置题库（与旧版 30 道同源），AI 不可用时保证体验完整 */
const FALLBACK = [
  ['同一个局域网中的设备可以通过交换机互相通信。', true, '交换机负责连接局域网内的多台设备。'],
  ['IP 地址可以用来标识网络中的设备。', true, 'IP 地址用于区分网络中的设备。'],
  ['路由器只能连接同一个局域网中的电脑。', false, '路由器可以连接不同的网络。'],
  ['域名比 IP 地址更方便人们记忆。', true, '域名是便于记忆的网络地址名称。'],
  ['WiFi 一定比网线传输速度快。', false, '速度受设备、信号和网络环境等因素影响。'],
  ['浏览器可以用来访问网页。', true, '浏览器是访问和显示网页的软件。'],
  ['带宽越大，网络在理想条件下可承载的数据量通常越大。', true, '带宽表示单位时间内可传输的数据量。'],
  ['防火墙可以帮助阻止部分未授权的网络访问。', true, '防火墙用于按规则控制网络访问。'],
  ['所有网络密码都应该设置成自己的生日。', false, '生日容易被猜到，不适合作为安全密码。'],
  ['HTTPS 通常比 HTTP 多了一层加密保护。', true, 'HTTPS 使用加密保护传输内容。'],
  ['交换机和路由器的作用完全相同。', false, '交换机主要连接局域网设备，路由器连接不同网络。'],
  ['上传是把本地设备的数据发送到网络上的过程。', true, '上传方向是从本地设备到网络或服务器。'],
  ['下载是把网络上的数据保存或接收到本地设备。', true, '下载方向是从网络到本地设备。'],
  ['只要连接了 WiFi，就一定可以访问互联网。', false, 'WiFi 可能只是连接了局域网，未必接入互联网。'],
  ['同一台电脑可以同时连接多个网络。', true, '电脑可以通过多个网卡或网络接口连接多个网络。'],
  ['二维码中可能包含网址等网络信息。', true, '二维码可以编码网址、文字等信息。'],
  ['公共 WiFi 可以随意输入身份证号和密码。', false, '公共网络存在安全风险，应谨慎输入敏感信息。'],
  ['网络协议是通信双方共同遵守的规则。', true, '协议规定了通信的格式和过程。'],
  ['服务器可以为客户端提供网页或数据等服务。', true, '服务器为其他设备提供网络服务。'],
  ['客户端和服务器只能通过无线网络通信。', false, '客户端和服务器也可以通过网线等有线网络通信。'],
  ['MAC 地址和 IP 地址是完全相同的概念。', false, 'MAC 地址是网卡标识，IP 地址是网络层地址。'],
  ['物联网设备也可能需要接入网络。', true, '许多物联网设备依靠网络传输数据和接受控制。'],
  ['网络延迟越小，交互操作通常越及时。', true, '延迟表示数据往返或传输所需的时间。'],
  ['把文件发给别人之前不需要确认收件人。', false, '确认收件人可减少信息误发和泄露。'],
  ['云存储可以让用户通过网络访问保存的文件。', true, '云存储把文件保存在远程服务器上。'],
  ['同一个 IP 地址在任何网络中都一定对应同一台设备。', false, '地址可能由网络动态分配，且不同网络可重复使用。'],
  ['网络钓鱼常通过伪造网页或消息骗取用户信息。', true, '钓鱼攻击常伪装成可信来源窃取信息。'],
  ['文件下载速度只由电脑硬盘速度决定。', false, '还会受到带宽、服务器和网络拥堵等因素影响。'],
  ['路由器可以根据地址选择数据转发的路径。', true, '路由器依据路由信息转发数据包。'],
  ['把路由器放在金属柜里不会影响 WiFi 信号。', false, '金属会屏蔽和干扰无线信号。'],
];

export function fallbackQuestion(rnd = Math.random) {
  const [q, a, why] = FALLBACK[Math.floor(rnd() * FALLBACK.length)];
  return { q, a, why, src: 'fallback' };
}

export { PHASE, FALLBACK, DEFAULT_TEXT };
export default Game;
