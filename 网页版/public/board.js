/**
 * Three.js 3D 棋盘渲染层。
 *
 * 坐标系约定：旧版几何全部是「像素」，棋盘 2841×2841，中心 (1420.8,1420.8)。
 * 这里统一用 S=100 像素→1 世界单位缩放，并把中心搬到原点，方便相机对准。
 *
 * 只有一件事必须严格对齐：位置来自服务端（state 里的 x/y 就是像素坐标），
 * 客户端不做任何「自己算格号」的推断，避免和 exe 版差一格。
 */
import * as THREE from 'three';

const S = 100;                  // 像素 → 世界单位
const TILE = 0.60;              // 格子边长（cell 64px ≈ 0.64，留一点缝）
const TILE_H = 0.07;
const PLANE_SCALE = 0.52;

const rgbHex = ([r, g, b]) => `#${((1 << 24) + (r << 16) + (g << 8) + b).toString(16).slice(1)}`;

/** 让 canvas 文字贴图 usable */
function makeLabel(text, opts = {}) {
  const {
    color = '#ffffff', bg = 'rgba(8,16,28,0.72)', font = 42,
    padX = 18, padY = 10, radius = 12, border = 'rgba(140,190,255,0.35)',
  } = opts;
  const c = document.createElement('canvas');
  const ctx = c.getContext('2d');
  const f = `700 ${font}px "PingFang SC","Microsoft YaHei",sans-serif`;
  ctx.font = f;
  const w = Math.ceil(ctx.measureText(text).width);
  c.width = w + padX * 2;
  c.height = font + padY * 2;
  const x = c.getContext('2d');
  x.font = f;
  x.textBaseline = 'middle';
  x.textAlign = 'center';
  if (bg) {
    x.fillStyle = bg;
    const r = radius;
    const W = c.width; const H = c.height;
    x.beginPath();
    x.moveTo(r, 0); x.lineTo(W - r, 0); x.quadraticCurveTo(W, 0, W, r);
    x.lineTo(W, H - r); x.quadraticCurveTo(W, H, W - r, H);
    x.lineTo(r, H); x.quadraticCurveTo(0, H, 0, H - r);
    x.lineTo(0, r); x.quadraticCurveTo(0, 0, r, 0);
    x.closePath();
    x.fill();
    if (border) { x.strokeStyle = border; x.lineWidth = 3; x.stroke(); }
  }
  x.fillStyle = color;
  x.fillText(text, c.width / 2, c.height / 2 + 1);
  const tex = new THREE.CanvasTexture(c);
  tex.anisotropy = 4;
  tex.needsUpdate = true;
  return { tex, aspect: c.width / c.height };
}

function roundRect(ctx, x, y, w, h, r) {
  ctx.beginPath();
  ctx.moveTo(x + r, y); ctx.lineTo(x + w - r, y); ctx.quadraticCurveTo(x + w, y, x + w, y + r);
  ctx.lineTo(x + w, y + h - r); ctx.quadraticCurveTo(x + w, y + h, x + w - r, y + h);
  ctx.lineTo(x + r, y + h); ctx.quadraticCurveTo(x, y + h, x, y + h - r);
  ctx.lineTo(x, y + r); ctx.quadraticCurveTo(x, y, x + r, y);
  ctx.closePath();
}
void roundRect;

/** px → 世界坐标（y 轴取负，因为屏幕 y 向下、3D z 向上是「近」） */
const W = (px, py) => [(px - 1420.8) / S, (py - 1420.8) / S];

export class Board {
  constructor(container) {
    this.container = container;
    this.ready = false;
    this.planes = new Map();     // pid -> { mesh, label, target, items }
    this.fxList = [];
    this.clock = new THREE.Clock();
    this.geo = null;

    const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: false });
    renderer.setPixelRatio(Math.min(2, window.devicePixelRatio || 1));
    renderer.setSize(container.clientWidth, container.clientHeight);
    renderer.shadowMap.enabled = true;
    renderer.shadowMap.type = THREE.PCFSoftShadowMap;
    container.appendChild(renderer.domElement);
    this.renderer = renderer;

    const scene = new THREE.Scene();
    scene.background = new THREE.Color('#05080f');
    // 雾别拉太近：棋盘半径约 7.8 世界单位，相机在 33 处，
    // 原来的 (26,52) 会把整块棋盘罩成一片灰，边缘格子几乎看不见。
    scene.fog = new THREE.Fog('#070c16', 46, 105);
    this.scene = scene;

    const camera = new THREE.PerspectiveCamera(42, 1, 0.1, 200);
    this.camera = camera;

    // 相机的「家」：45° 俯视，稍偏一点角度让跑道有立体感
    this.camState = { yaw: 0, pitch: 52, dist: 33, target: new THREE.Vector3(0, 0, 0) };
    this.applyCamera();

    this.buildLights();
    this.buildGround();

    window.addEventListener('resize', () => this.onResize());
    this.onResize();

    // 鼠标/触摸拖拽旋转（学生平板也能拖）
    this.bindControls();

    this.animate();
  }

  applyCamera() {
    const { yaw, pitch, dist, target } = this.camState;
    const pr = THREE.MathUtils.degToRad(pitch);
    const yr = THREE.MathUtils.degToRad(yaw);
    this.camera.position.set(
      target.x + dist * Math.cos(pr) * Math.sin(yr),
      target.y + dist * Math.sin(pr),
      target.z + dist * Math.cos(pr) * Math.cos(yr),
    );
    this.camera.lookAt(target);
  }

  bindControls() {
    const el = this.renderer.domElement;
    let dragging = false;
    let lx = 0; let ly = 0;
    const down = (e) => {
      dragging = true;
      lx = e.clientX; ly = e.clientY;
    };
    const move = (e) => {
      if (!dragging) return;
      const dx = e.clientX - lx;
      const dy = e.clientY - ly;
      lx = e.clientX; ly = e.clientY;
      this.camState.yaw -= dx * 0.32;
      this.camState.pitch = THREE.MathUtils.clamp(this.camState.pitch + dy * 0.22, 22, 84);
      this.applyCamera();
    };
    const up = () => { dragging = false; };
    el.addEventListener('pointerdown', down);
    window.addEventListener('pointermove', move);
    window.addEventListener('pointerup', up);
    el.addEventListener('wheel', (e) => {
      e.preventDefault();
      this.camState.dist = THREE.MathUtils.clamp(this.camState.dist + e.deltaY * 0.02, 16, 60);
      this.applyCamera();
    }, { passive: false });
  }

  buildLights() {
    const s = this.scene;
    s.add(new THREE.AmbientLight(0x8fb6e0, 0.55));

    const key = new THREE.DirectionalLight(0xdfefff, 1.05);
    key.position.set(9, 20, 11);
    key.castShadow = true;
    key.shadow.mapSize.set(1024, 1024);
    const d = 18;
    key.shadow.camera.left = -d; key.shadow.camera.right = d;
    key.shadow.camera.top = d; key.shadow.camera.bottom = -d;
    key.shadow.camera.far = 60;
    key.shadow.bias = -0.0008;
    s.add(key);

    const fill = new THREE.DirectionalLight(0x30507a, 0.5);
    fill.position.set(-12, 8, -10);
    s.add(fill);

    const glow = new THREE.PointLight(0x4fd0ff, 1.4, 16, 2);
    glow.position.set(0, 1.6, 0);
    s.add(glow);
    this.centerGlow = glow;
  }

  buildGround() {
    const g = new THREE.Mesh(
      new THREE.PlaneGeometry(36, 36),
      new THREE.MeshStandardMaterial({ color: 0x0a1728, roughness: 0.92, metalness: 0.06 }),
    );
    g.rotation.x = -Math.PI / 2;
    g.position.y = -0.02;
    g.receiveShadow = true;
    this.scene.add(g);
  }

  /** port: 由 app.js 传入 /api/geo 的结果 */
  setGeometry(api) {
    this.geo = api.geo;
    this.coords = api.coords;
    this.startPad = api.start_pad;
    const g = api.geo;
    const teams = g.teams;

    this.teamHex = {};
    this.teamRGB = {};
    for (const t of teams) {
      this.teamHex[t] = rgbHex(g.team_rgb[t]);
      this.teamRGB[t] = new THREE.Color(this.teamHex[t]);
    }

    // ---- 环 ----
    const ringGroup = new THREE.Group();
    const tileGeo = new THREE.BoxGeometry(TILE, TILE_H, TILE);
    for (const cell of g.ring) {
      const [wx, wz] = W(cell.x, cell.y);
      const m = new THREE.Mesh(tileGeo, new THREE.MeshStandardMaterial({
        color: this.teamRGB[cell.team],
        roughness: 0.45,
        metalness: 0.18,
        emissive: this.teamRGB[cell.team],
        emissiveIntensity: 0.22,
      }));
      m.position.set(wx, TILE_H / 2 + 0.01, wz);
      m.castShadow = true;
      m.receiveShadow = true;
      ringGroup.add(m);

      // 格心白点（与旧版一致）
      const dot = new THREE.Mesh(
        new THREE.CircleGeometry(0.085, 12),
        new THREE.MeshBasicMaterial({ color: 0xffffff, transparent: true, opacity: 0.82 }),
      );
      dot.rotation.x = -Math.PI / 2;
      dot.position.set(wx, TILE_H + 0.012, wz);
      ringGroup.add(dot);
    }
    this.scene.add(ringGroup);

    // ---- 跑道 ----
    const runwayGroup = new THREE.Group();
    for (const t of teams) {
      for (const c of g.runway[t]) {
        const [wx, wz] = W(c.x, c.y);
        const m = new THREE.Mesh(tileGeo, new THREE.MeshStandardMaterial({
          color: this.teamRGB[t], roughness: 0.42, metalness: 0.22,
          emissive: this.teamRGB[t], emissiveIntensity: 0.3,
        }));
        m.position.set(wx, TILE_H / 2 + 0.03, wz);
        m.castShadow = true; m.receiveShadow = true;
        runwayGroup.add(m);
        const dot = new THREE.Mesh(
          new THREE.CircleGeometry(0.085, 12),
          new THREE.MeshBasicMaterial({ color: 0xffffff, transparent: true, opacity: 0.85 }),
        );
        dot.rotation.x = -Math.PI / 2;
        dot.position.set(wx, TILE_H + 0.035, wz);
        runwayGroup.add(dot);
      }
    }
    this.scene.add(runwayGroup);

    // ---- 停机坪 ----
    const baseGroup = new THREE.Group();
    for (const t of teams) {
      const slots = g.base_slots[t];
      // base_area = [左格, 上格, 宽格, 高格]，是「左上角」而不是中心。
      // 验证过：用它算出的中心 (L+W/2, T+H/2) 正好等于 20 个槽位的包围盒中心，
      // 若当成中心用，四块底板会整体向左上偏半个板宽。
      const area = g.base_area[t];
      const L = area[0] * g.cell;
      const T = area[1] * g.cell;
      const BW = area[2] * g.cell;
      const BH = area[3] * g.cell;
      const [bx, bz] = W(L + BW / 2, T + BH / 2);
      const pad = new THREE.Mesh(
        new THREE.BoxGeometry(BW / S, 0.03, BH / S),
        new THREE.MeshStandardMaterial({
          color: this.teamRGB[t], roughness: 0.8, metalness: 0.05,
          emissive: this.teamRGB[t], emissiveIntensity: 0.1,
          transparent: true, opacity: 0.3,
        }),
      );
      pad.position.set(bx, 0.005, bz);
      pad.receiveShadow = true;
      baseGroup.add(pad);

      for (const s of slots) {
        const [wx, wz] = W(s.x, s.y);
        const disc = new THREE.Mesh(
          new THREE.RingGeometry(0.11, 0.16, 20),
          new THREE.MeshBasicMaterial({ color: this.teamHex[t], transparent: true, opacity: 0.75, side: THREE.DoubleSide }),
        );
        disc.rotation.x = -Math.PI / 2;
        disc.position.set(wx, 0.03, wz);
        baseGroup.add(disc);
      }
    }
    this.scene.add(baseGroup);

    // ---- 终点（中心） ----
    const plaza = new THREE.Mesh(
      new THREE.CylinderGeometry(1.05, 1.05, 0.1, 40),
      new THREE.MeshStandardMaterial({ color: 0x157ee0, roughness: 0.35, metalness: 0.35, emissive: 0x157ee0, emissiveIntensity: 0.35 }),
    );
    plaza.position.y = 0.05;
    plaza.receiveShadow = true;
    this.scene.add(plaza);

    const plazaRing = new THREE.Mesh(
      new THREE.TorusGeometry(1.12, 0.035, 8, 48),
      new THREE.MeshBasicMaterial({ color: 0x7fe6ff }),
    );
    plazaRing.rotation.x = -Math.PI / 2;
    plazaRing.position.y = 0.11;
    this.scene.add(plazaRing);
    this.plazaRing = plazaRing;

    // 四个队的终点小旗
    for (const t of teams) {
      const [wx, wz] = W(g.goal[t].x, g.goal[t].y);
      const flag = new THREE.Mesh(
        new THREE.ConeGeometry(0.1, 0.34, 8),
        new THREE.MeshStandardMaterial({ color: this.teamRGB[t], emissive: this.teamRGB[t], emissiveIntensity: 0.5 }),
      );
      flag.position.set(wx * 0.94, 0.17, wz * 0.94);
      this.scene.add(flag);
    }

    // 「终点」文字
    const { tex, aspect } = makeLabel('终点', { color: '#ffffff', font: 40, bg: 'rgba(10,40,70,0.55)' });
    const sp = new THREE.Sprite(new THREE.SpriteMaterial({ map: tex, transparent: true, depthTest: false }));
    sp.scale.set(aspect * 0.62, 0.62, 1);
    sp.position.set(0, 0.9, 0);
    this.scene.add(sp);

    // ---- 四条「飞跃通道」虚线弧 ----
    this.buildFlyArcs();

    this.ready = true;
  }

  buildFlyArcs() {
    const g = this.geo;
    for (const t of g.teams) {
      const from = g.fly_from_off[t];
      const to = g.fly_to_off[t];
      const entry = g.entry_idx[t] ?? 0;
      const a = g.ring[(entry + from) % g.ring.length];
      const b = g.ring[(entry + to) % g.ring.length];
      const A = new THREE.Vector3((a.x - 1420.8) / S, 0.14, (a.y - 1420.8) / S);
      const B = new THREE.Vector3((b.x - 1420.8) / S, 0.14, (b.y - 1420.8) / S);

      const mid = A.clone().add(B).multiplyScalar(0.5);
      const outward = new THREE.Vector3(mid.x, 0, mid.z).normalize().multiplyScalar(1.5);
      const C = mid.add(outward);
      const curve = new THREE.QuadraticBezierCurve3(A, C, B);
      const pts = curve.getPoints(28);
      const line = new THREE.Line(
        new THREE.BufferGeometry().setFromPoints(pts),
        new THREE.LineDashedMaterial({
          color: this.teamHex[t], dashSize: 0.34, gapSize: 0.26, transparent: true, opacity: 0.55,
        }),
      );
      line.computeLineDistances();
      this.scene.add(line);

      // 箭头
      const tip = B.clone();
      const dir = curve.getTangent(1);
      const cone = new THREE.Mesh(
        new THREE.ConeGeometry(0.11, 0.3, 8),
        new THREE.MeshBasicMaterial({ color: this.teamHex[t] }),
      );
      cone.position.copy(tip);
      cone.quaternion.setFromUnitVectors(new THREE.Vector3(0, 1, 0), dir.clone().normalize());
      this.scene.add(cone);
    }
  }

  // ---------------- 飞机 ----------------
  makePlaneMesh(teamHex) {
    const group = new THREE.Group();
    const col = new THREE.Color(teamHex);

    const body = new THREE.Mesh(
      new THREE.ConeGeometry(0.17, 0.62, 10),
      new THREE.MeshStandardMaterial({ color: col, roughness: 0.32, metalness: 0.55, emissive: col, emissiveIntensity: 0.28 }),
    );
    body.rotation.x = Math.PI / 2;
    body.position.y = 0.16;
    body.castShadow = true;
    group.add(body);

    const wing = new THREE.Mesh(
      new THREE.BoxGeometry(0.62, 0.035, 0.2),
      new THREE.MeshStandardMaterial({ color: col.clone().offsetHSL(0, -0.15, 0.2), roughness: 0.5, metalness: 0.3 }),
    );
    wing.position.y = 0.14;
    wing.castShadow = true;
    group.add(wing);

    const tail = new THREE.Mesh(
      new THREE.BoxGeometry(0.1, 0.16, 0.16),
      new THREE.MeshStandardMaterial({ color: 0xffffff, roughness: 0.4, metalness: 0.2 }),
    );
    tail.position.set(0, 0.2, -0.24);
    group.add(tail);

    // 底部光晕
    const halo = new THREE.Mesh(
      new THREE.CircleGeometry(0.2, 16),
      new THREE.MeshBasicMaterial({ color: col, transparent: true, opacity: 0.34, side: THREE.DoubleSide }),
    );
    halo.rotation.x = -Math.PI / 2;
    halo.position.y = 0.012;
    group.add(halo);

    group.scale.setScalar(PLANE_SCALE * 1.9);
    return group;
  }

  ensurePlane(p) {
    let e = this.planes.get(p.i);
    if (e) {
      if (e.name !== p.n) {
        // 改名（几乎不会发生）
        e.name = p.n;
      }
      return e;
    }
    const mesh = this.makePlaneMesh(this.teamHex[p.tm] || '#ffffff');
    const [wx, wz] = W(p.x, p.y);
    mesh.position.set(wx, 0, wz);
    this.scene.add(mesh);

    const lab = makeLabel(p.n, { color: '#eaf4ff', font: 34, bg: 'rgba(8,16,28,0.7)', border: this.teamHex[p.tm] });
    const sprite = new THREE.Sprite(new THREE.SpriteMaterial({ map: lab.tex, transparent: true, depthTest: false }));
    sprite.scale.set(lab.aspect * 0.42, 0.42, 1);
    sprite.position.set(0, 1.05, 0);
    mesh.add(sprite);

    e = { mesh, sprite, name: p.n, team: p.tm };
    this.planes.set(p.i, e);
    return e;
  }

  // ---------------- 状态同步 ----------------
  syncState(st) {
    if (!this.ready) return;
    const seen = new Set();

    for (const p of st.planes) {
      seen.add(p.i);
      const e = this.ensurePlane(p);
      const [tx, tz] = W(p.x, p.y);

      if (p.act && p.act.segs && p.act.segs.length) {
        // 沿 segs 插值：用服务端给的 ta（这条动画已经播了多久）定位，
        // 中途接入（刷新/新同学进教室）也能对上，不会从头重播。
        const segs = p.act.segs;
        const elapsed = Math.max(0, Number(p.ta) || 0);
        let pos = null;

        for (let i = 0; i < segs.length; i++) {
          const s = segs[i];
          const at = s.at ?? i * s.dur;
          const a = W(s.fx ?? s.x, s.fy ?? s.y);
          const b = W(s.x, s.y);

          if (elapsed >= at + s.dur) continue;   // 这一段已经播完，试下一段

          if (elapsed >= at) {
            const k = Math.min(1, (elapsed - at) / Math.max(0.001, s.dur));
            const arc = s.kind === 'takeoff' ? 0.85 : 0.26;
            pos = [
              a[0] + (b[0] - a[0]) * k,
              0.12 + Math.sin(Math.PI * k) * arc,
              a[1] + (b[1] - a[1]) * k,
            ];
          } else {
            pos = [a[0], 0.12, a[1]];               // 还没到这一段，停在起点
          }
          break;
        }
        if (!pos) {
          const last = segs[segs.length - 1];
          const b = W(last.x, last.y);
          pos = [b[0], 0.12, b[1]];
        }

        e.mesh.position.set(pos[0], pos[1], pos[2]);

        // 朝向：正在走的那一段的方向
        const seg = segs.find((s, i) => elapsed >= (s.at ?? i * s.dur) && elapsed < (s.at ?? i * s.dur) + s.dur) || segs[0];
        if (seg) {
          const a2 = W(seg.fx ?? seg.x, seg.fy ?? seg.y);
          const b2 = W(seg.x, seg.y);
          const dx = b2[0] - a2[0]; const dz = b2[1] - a2[1];
          if (Math.abs(dx) + Math.abs(dz) > 0.001) {
            e.mesh.rotation.y = Math.atan2(dx, dz);
          }
        }
      } else {
        // 静止：平滑贴合服务端权威坐标
        e.mesh.position.x += (tx - e.mesh.position.x) * 0.28;
        e.mesh.position.z += (tz - e.mesh.position.z) * 0.28;
        e.mesh.position.y *= 0.9;
      }

      e.mesh.visible = !(p.done && p.ph === 'done' && false);
      // 到达终点后停在中心圈旁边，稍微收小一点表示「已撤离」
      e.mesh.scale.setScalar(PLANE_SCALE * 1.9 * (p.done ? 0.78 : 1));
      e.sprite.visible = true;
    }

    // 离线/消失的删除
    for (const [pid, e] of this.planes) {
      if (!seen.has(pid)) {
        this.scene.remove(e.mesh);
        this.planes.delete(pid);
      }
    }

    // ---- 特效 ----
    if (st.ex) {
      for (const pid in st.ex) {
        const ex = st.ex[pid];
        const e = this.planes.get(Number(pid));
        if (!e) continue;
        const key = `${pid}:${ex.f}:${ex.f0}`;
        if (this._fxSeen && this._fxSeen.has(key)) continue;
        if (!this._fxSeen) this._fxSeen = new Set();
        this._fxSeen.add(key);
        if (this._fxSeen.size > 400) this._fxSeen.clear();

        let pos = e.mesh.position.clone();
        if (ex.fx != null) {
          const [wx, wz] = W(ex.fx, ex.fy);
          pos = new THREE.Vector3(wx, 0.2, wz);
        }
        this.spawnFx(ex.f, pos, this.teamHex[e.team] || '#ffffff', ex.ft || 1);
      }
    }
  }

  spawnFx(name, pos, colorHex, dur) {
    if (name === 'down') {
      this.spawnRing(pos, '#ff6b5a', dur * 1.2, 2.2);
      this.spawnBurst(pos, '#ff9a5a', dur, 26);
    } else if (name === 'kill' || name === 'strike') {
      this.spawnRing(pos, '#ffd166', dur * 0.9, 1.5);
      this.spawnBurst(pos, '#ffb454', dur * 0.8, 18);
    } else if (name === 'shield') {
      this.spawnRing(pos, '#9ecbff', dur, 1.2);
    } else if (name === 'done') {
      this.spawnRing(pos, colorHex, dur * 1.3, 2.6);
      this.spawnBurst(pos, colorHex, dur, 30);
    } else if (name === 'land') {
      this.spawnRing(pos, colorHex, 0.45, 0.7);
    } else if (name === 'speed' || name === 'magnet') {
      this.spawnBurst(pos, name === 'speed' ? '#ffd166' : '#f472b6', 0.5, 10);
    } else if (name === 'hit') {
      this.spawnBurst(pos, '#ffffff', 0.35, 8);
    }
  }

  spawnRing(pos, colorHex, dur, maxR) {
    const geo = new THREE.RingGeometry(0.2, 0.26, 32);
    const mat = new THREE.MeshBasicMaterial({
      color: new THREE.Color(colorHex), transparent: true, opacity: 0.95, side: THREE.DoubleSide,
    });
    const m = new THREE.Mesh(geo, mat);
    m.rotation.x = -Math.PI / 2;
    m.position.copy(pos);
    m.position.y = 0.06;
    this.scene.add(m);
    this.fxList.push({ mesh: m, t: 0, dur, kind: 'ring', maxR });
  }

  spawnBurst(pos, colorHex, dur, n) {
    const geo = new THREE.BufferGeometry();
    const arr = new Float32Array(n * 3);
    this.fxList.push({
      mesh: null, t: 0, dur, kind: 'burst', pos: pos.clone(), n, geo, color: new THREE.Color(colorHex),
      pts: new Array(n).fill(0).map(() => {
        const th = Math.random() * Math.PI * 2;
        const ph = Math.random() * 0.9 + 0.2;
        const sp = 1.4 + Math.random() * 2.4;
        return new THREE.Vector3(Math.cos(th) * Math.cos(ph) * sp, Math.sin(ph) * sp, Math.sin(th) * Math.cos(ph) * sp);
      }),
      arr,
    });
    const mat = new THREE.PointsMaterial({ color: new THREE.Color(colorHex), size: 0.11, transparent: true, opacity: 1 });
    const p = new THREE.Points(geo, mat);
    p.position.copy(pos);
    this.scene.add(p);
    this.fxList[this.fxList.length - 1].mesh = p;
  }

  stepFx(dt) {
    for (let i = this.fxList.length - 1; i >= 0; i--) {
      const f = this.fxList[i];
      f.t += dt;
      const k = f.t / Math.max(0.001, f.dur);
      if (f.kind === 'ring') {
        const s = 1 + k * f.maxR;
        f.mesh.scale.set(s, s, s);
        f.mesh.material.opacity = Math.max(0, 0.95 * (1 - k));
      } else {
        const arr = f.arr;
        for (let j = 0; j < f.n; j++) {
          const v = f.pts[j];
          arr[j * 3] = v.x * k;
          arr[j * 3 + 1] = v.y * k - 1.8 * k * k;
          arr[j * 3 + 2] = v.z * k;
        }
        f.mesh.geometry.setAttribute('position', new THREE.BufferAttribute(arr, 3));
        f.mesh.material.opacity = Math.max(0, 1 - k);
      }
      if (k >= 1) {
        this.scene.remove(f.mesh);
        f.mesh.geometry.dispose();
        f.mesh.material.dispose();
        this.fxList.splice(i, 1);
      }
    }
  }

  onResize() {
    const w = this.container.clientWidth;
    const h = this.container.clientHeight;
    this.renderer.setSize(w, h);
    this.camera.aspect = w / h;
    this.camera.updateProjectionMatrix();
    const portrait = h > w * 1.1;
    this.camState.dist = portrait ? 42 : 33;
    this.applyCamera();
  }

  animate() {
    const tick = () => {
      requestAnimationFrame(tick);
      // 页面不可见时（切标签、老师用投影切走）不渲染：笔记本上这是实打实的省电，
      // 也让同机开多个窗口的学生机不至于互相抢 GPU。
      if (document.hidden || !this.renderer) return;
      const dt = Math.min(0.05, this.clock.getDelta());
      const t = this.clock.elapsedTime;

      this.stepFx(dt);
      if (this.plazaRing) this.plazaRing.material.opacity = 0.6 + Math.sin(t * 2) * 0.3;
      if (this.centerGlow) this.centerGlow.intensity = 1.2 + Math.sin(t * 2) * 0.4;

      this.renderer.render(this.scene, this.camera);
    };
    tick();
  }
}
