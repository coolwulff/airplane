/**
 * 守护答题的 AI 出题器（火山方舟）。
 *
 * 与 exe 版 guard_ai.txt 完全同格式，直接复用同一个配置文件：
 *   key=ark-xxx
 *   url=https://ark.cn-beijing.volces.com/api/plan/v3/chat/completions
 *   model=doubao-seed-2.0-mini
 *
 * 设计取舍：
 *  - 文件 mtime 变了才重读，対局中每道题都 stat 一次，几乎零开销（老师改 key 不用重启服务）。
 *  - 没有 key / 请求失败 → 返回 null，由 game.js 回落到内置 30 题题库，学生端永远有题可答。
 *  - 超时 6 秒，超时后照旧回落，绝不把学生卡在「出题中」。
 */
import { readFileSync, statSync, existsSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const HERE = dirname(fileURLToPath(import.meta.url));

const DEFAULTS = {
  url: 'https://ark.cn-beijing.volces.com/api/plan/v3/chat/completions',
  model: 'doubao-seed-2.0-mini',
  key: '',
};

const TIMEOUT_MS = 6000;
const MAX_TOKENS = 260;

const SYSTEM = (
  '你是初中信息科技老师，为七年级学生出一道「网络知识」判断题。'
  + '只输出一个 JSON 对象，不要解释，不要 markdown 代码块。'
  + '格式必须是：{"q":"题干","a":true,"why":"一句话解释"}。'
  + 'q 必须是一句不超过 40 字、可判断对错的陈述句；a 必须是 JSON 布尔值 true 或 false；'
  + 'why 不超过 30 字。范围只限 IP 地址、域名、路由器、交换机、WiFi、带宽、协议、'
  + '网线、局域网、上网安全、防火墙、密码、云存储、浏览器等网络基础知识。'
  + '难度适合七年级，题意直白，不要挖坑，真假随机。'
);

/** 候选配置文件位置：项目根 → server 目录 → 环境变量指定 */
const CFG_CANDIDATES = [
  process.env.GUARD_AI_CFG ? resolve(process.env.GUARD_AI_CFG) : null,
  join(resolve(HERE, '..'), 'guard_ai.txt'),
  join(HERE, 'guard_ai.txt'),
].filter(Boolean);

let cache = { sig: null, cfg: null, path: null };
let lastDiag = { ok: false, detail: '尚未请求' };

/** 解析 key=value 行；容错全角冒号/等号与注释 */
function parseCfg(raw) {
  const cfg = { ...DEFAULTS };
  for (const line0 of raw.split(/\r?\n/)) {
    const line = line0.trim();
    if (!line || line.startsWith('#') || line.startsWith(';')) continue;
    const norm = line.replace(/\uff1a/g, '=').replace(/\uff1d/g, '=');
    const i = norm.indexOf('=');
    if (i <= 0) continue;
    const k = norm.slice(0, i).trim().toLowerCase();
    const v = norm.slice(i + 1).trim();
    if (!v) continue;
    if (k === 'key' || k === 'api_key' || k === 'apikey') cfg.key = v;
    else if (k === 'url' || k === 'base') cfg.url = v;
    else if (k === 'model' || k === 'model_name') cfg.model = v;
  }
  return cfg;
}

export function getConfig() {
  const path = CFG_CANDIDATES.find((p) => existsSync(p));
  if (process.env.ARK_KEY && !cache.cfg) {
    return { ...DEFAULTS, key: process.env.ARK_KEY };
  }
  if (!path) {
    cache = { sig: 'NONE', cfg: { ...DEFAULTS }, path: null };
    return cache.cfg;
  }
  let sig;
  try {
    const st = statSync(path);
    sig = `${path}|${st.mtimeMs}|${st.size}`;
  } catch {
    sig = `${path}|ERR`;
  }
  if (sig !== cache.sig) {
    try {
      cache = { sig, cfg: parseCfg(readFileSync(path, 'utf-8')), path };
    } catch {
      cache = { sig, cfg: { ...DEFAULTS }, path };
    }
  }
  return cache.cfg;
}

export function aiStatus() {
  const cfg = getConfig();
  return {
    enabled: !!cfg.key,
    model: cfg.model,
    keyMask: cfg.key ? `${cfg.key.slice(0, 6)}…${cfg.key.slice(-4)}` : '',
    cfgPath: cache.path || '(未找到 guard_ai.txt)',
    last: lastDiag,
  };
}

/** 把模型返回的文本解析成题目；任何不合规都抛错 */
export function parseQuestion(raw) {
  if (typeof raw !== 'string') throw new Error('AI content is not text');
  let text = raw.trim();
  if (text.startsWith('```')) {
    text = text.slice(3);
    if (text.trimStart().startsWith('json')) text = text.trimStart().slice(4);
    if (text.includes('```')) text = text.split('```', 1)[0];
    text = text.trim();
  }
  if (!text.startsWith('{')) {
    const i = text.indexOf('{');
    if (i >= 0) text = text.slice(i);
  }
  if (!text.endsWith('}')) {
    const i = text.lastIndexOf('}');
    if (i >= 0) text = text.slice(0, i + 1);
  }
  const obj = JSON.parse(text);
  const q = obj.q;
  const a = obj.a;
  let why = obj.why ?? '';
  if (typeof q !== 'string' || !q.trim() || q.trim().length > 100) throw new Error('bad question');
  if (typeof a !== 'boolean') throw new Error('answer must be bool');
  if (typeof why !== 'string') why = String(why);
  return { q: q.trim(), a, why: why.trim().slice(0, 80), src: 'ai' };
}

/**
 * 出一道题。永不抛错：失败返回 null，调用方回落到内置题库。
 * @returns {Promise<{q:string,a:boolean,why:string,src:'ai'}|null>}
 */
export async function fetchQuestion() {
  const cfg = getConfig();
  if (!cfg.key) {
    lastDiag = { ok: false, detail: 'guard_ai.txt 未配置 key' };
    return null;
  }
  const ac = new AbortController();
  const timer = setTimeout(() => ac.abort(), TIMEOUT_MS);
  try {
    const resp = await fetch(cfg.url, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        Authorization: `Bearer ${cfg.key}`,
      },
      body: JSON.stringify({
        model: cfg.model,
        messages: [
          { role: 'system', content: SYSTEM },
          { role: 'user', content: '请出一道判断题。' },
        ],
        max_tokens: MAX_TOKENS,
        temperature: 0.9,
      }),
      signal: ac.signal,
    });
    if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
    const obj = await resp.json();
    const content = obj?.choices?.[0]?.message?.content ?? '';
    const q = parseQuestion(content);
    lastDiag = { ok: true, detail: `模型=${cfg.model} 题目=${q.q.slice(0, 30)}` };
    return q;
  } catch (e) {
    lastDiag = { ok: false, detail: `${e.name === 'AbortError' ? 'timeout' : e.name}: ${String(e.message).slice(0, 100)}` };
    return null;
  } finally {
    clearTimeout(timer);
  }
}
