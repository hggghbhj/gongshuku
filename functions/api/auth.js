// 工书库轻量账号：用户名 + 密码 + 一次性恢复码，不收集邮箱/手机号。
// 数据仍存 D1；登录后用会话 Cookie 自动同步收藏与搜索历史，老的同步码可导入合并。
const JSON_HEADERS = {
  'Content-Type': 'application/json;charset=utf-8',
  'Cache-Control': 'no-store',
  'X-Content-Type-Options': 'nosniff'
};
const SESSION_COOKIE = 'gsk_s';
const SESSION_DAYS = 90;
const PBKDF2_ITER = 50000;
const ALPHABET = '23456789ABCDEFGHJKLMNPQRSTUVWXYZ';

const SCHEMA = [
  `CREATE TABLE IF NOT EXISTS users (
     id INTEGER PRIMARY KEY AUTOINCREMENT,
     username TEXT NOT NULL,
     uname_lower TEXT NOT NULL UNIQUE,
     pass_hash TEXT NOT NULL,
     recovery_hash TEXT NOT NULL,
     created_at TEXT NOT NULL,
     last_login TEXT
   )`,
  `CREATE TABLE IF NOT EXISTS sessions (
     token_hash TEXT PRIMARY KEY,
     user_id INTEGER NOT NULL,
     created_at TEXT NOT NULL,
     expires_at TEXT NOT NULL
   )`,
  `CREATE INDEX IF NOT EXISTS idx_sessions_user ON sessions(user_id)`,
  `CREATE INDEX IF NOT EXISTS idx_sessions_exp ON sessions(expires_at)`,
  `CREATE TABLE IF NOT EXISTS user_data (
     user_id INTEGER PRIMARY KEY,
     data TEXT NOT NULL,
     updated_at TEXT NOT NULL
   )`,
  `CREATE TABLE IF NOT EXISTS auth_limits (
     key TEXT NOT NULL,
     ts INTEGER NOT NULL
   )`,
  `CREATE INDEX IF NOT EXISTS idx_auth_limits ON auth_limits(key, ts)`,
  `CREATE TABLE IF NOT EXISTS sync_store (
     code TEXT PRIMARY KEY,
     data TEXT NOT NULL,
     updated_at TEXT NOT NULL,
     expires_at TEXT NOT NULL
   )`
];
let schemaReady = false;

function out(obj, status = 200, extra = {}) {
  return new Response(JSON.stringify(obj), { status, headers: { ...JSON_HEADERS, ...extra } });
}
function nowIso() { return new Date().toISOString(); }
function isoAfter(ms) { return new Date(Date.now() + ms).toISOString(); }
function b64(buf) {
  const b = new Uint8Array(buf);
  let s = '';
  for (let i = 0; i < b.length; i++) s += String.fromCharCode(b[i]);
  return btoa(s);
}
function unb64(s) {
  const bin = atob(s);
  const b = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) b[i] = bin.charCodeAt(i);
  return b;
}
function randStr(n) {
  const bytes = new Uint8Array(n);
  crypto.getRandomValues(bytes);
  let s = '';
  for (let i = 0; i < n; i++) s += ALPHABET[bytes[i] % ALPHABET.length];
  return s;
}
function recoveryCode() {
  const raw = randStr(12);
  return raw.slice(0, 4) + '-' + raw.slice(4, 8) + '-' + raw.slice(8, 12);
}
function cleanRecovery(v) {
  return String(v || '').toUpperCase().replace(/[^A-Z0-9]/g, '').slice(0, 12);
}
function cleanUser(v) {
  return String(v || '').trim().slice(0, 20);
}
function lowerUser(v) { return cleanUser(v).toLowerCase(); }
function validUser(v) { return /^[A-Za-z0-9_\u4e00-\u9fa5-]{3,20}$/.test(cleanUser(v)); }
function validPass(v) { return typeof v === 'string' && v.length >= 8 && v.length <= 72; }

async function pbkdf2(password, salt, iter = PBKDF2_ITER) {
  const key = await crypto.subtle.importKey('raw', new TextEncoder().encode(password), 'PBKDF2', false, ['deriveBits']);
  const bits = await crypto.subtle.deriveBits({ name: 'PBKDF2', salt, iterations: iter, hash: 'SHA-256' }, key, 256);
  return new Uint8Array(bits);
}
async function hashPassword(password) {
  const salt = crypto.getRandomValues(new Uint8Array(16));
  const h = await pbkdf2(password, salt);
  return `pbkdf2$${PBKDF2_ITER}$${b64(salt)}$${b64(h)}`;
}
async function verifyPassword(password, stored) {
  try {
    const [algo, iter, saltB64, hashB64] = String(stored || '').split('$');
    if (algo !== 'pbkdf2') return false;
    const salt = unb64(saltB64);
    const h = await pbkdf2(password, salt, parseInt(iter, 10) || PBKDF2_ITER);
    const want = unb64(hashB64);
    if (h.length !== want.length) return false;
    let diff = 0;
    for (let i = 0; i < h.length; i++) diff |= h[i] ^ want[i];
    return diff === 0;
  } catch (e) { return false; }
}
async function tokenHash(token) {
  const d = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(token));
  return b64(d);
}
async function ensureSchema(db) {
  if (schemaReady) return;
  for (const sql of SCHEMA) await db.prepare(sql).run();
  schemaReady = true;
}
function cleanList(v, maxItems, maxLen, urlOnly) {
  if (!Array.isArray(v)) return [];
  const list = [];
  for (const x of v) {
    let s = String(x == null ? '' : x).trim().slice(0, maxLen);
    if (!s) continue;
    if (urlOnly && !(s.startsWith('http://') || s.startsWith('https://') || s.startsWith('/pdfs/'))) continue;
    if (!list.includes(s)) list.push(s);
    if (list.length >= maxItems) break;
  }
  return list;
}
function sanitize(body) {
  return {
    favs: cleanList(body && body.favs, 200, 2000, true),
    history: cleanList(body && body.history, 50, 100, false)
  };
}
function parseCookie(request, name) {
  const raw = request.headers.get('Cookie') || '';
  for (const part of raw.split(';')) {
    const i = part.indexOf('=');
    if (i < 0) continue;
    if (part.slice(0, i).trim() === name) return part.slice(i + 1).trim();
  }
  return '';
}
function cookieHeader(token, maxAge) {
  return `${SESSION_COOKIE}=${token}; Path=/; Max-Age=${maxAge}; HttpOnly; Secure; SameSite=Lax`;
}
async function rateLimit(db, key, limit, windowSec) {
  const now = Math.floor(Date.now() / 1000);
  await db.prepare('DELETE FROM auth_limits WHERE ts < ?').bind(now - 3600).run();
  const row = await db.prepare('SELECT COUNT(*) AS n FROM auth_limits WHERE key=? AND ts>=?')
    .bind(key, now - windowSec).first();
  if ((row && row.n || 0) >= limit) return false;
  await db.prepare('INSERT INTO auth_limits(key,ts) VALUES(?,?)').bind(key, now).run();
  return true;
}
async function currentUser(db, request) {
  const token = parseCookie(request, SESSION_COOKIE);
  if (!token || token.length < 20) return null;
  const th = await tokenHash(token);
  const row = await db.prepare(`SELECT u.id,u.username,u.created_at,s.expires_at
    FROM sessions s JOIN users u ON u.id=s.user_id
    WHERE s.token_hash=? AND s.expires_at>?`).bind(th, nowIso()).first();
  if (!row) return null;
  return { id: row.id, username: row.username, created_at: row.created_at };
}
async function readJson(request) {
  const raw = await request.text();
  if (!raw || raw.length > 150000) return null;
  try { return JSON.parse(raw); } catch (e) { return null; }
}
async function loadData(db, userId) {
  const row = await db.prepare('SELECT data FROM user_data WHERE user_id=?').bind(userId).first();
  let data = { favs: [], history: [] };
  if (row) { try { data = JSON.parse(row.data); } catch (e) {} }
  return { favs: data.favs || [], history: data.history || [] };
}
async function saveData(db, userId, data) {
  await db.prepare('INSERT INTO user_data(user_id,data,updated_at) VALUES(?,?,?) ON CONFLICT(user_id) DO UPDATE SET data=excluded.data, updated_at=excluded.updated_at')
    .bind(userId, JSON.stringify(data), nowIso()).run();
}
async function mergeSync(db, userId, code) {
  const c = String(code || '').toUpperCase().replace(/[^A-Z0-9]/g, '').slice(0, 10);
  if (c.length < 6) return { merged: false };
  const row = await db.prepare('SELECT data FROM sync_store WHERE code=? AND expires_at>?').bind(c, nowIso()).first();
  if (!row) return { merged: false };
  let incoming = {};
  try { incoming = JSON.parse(row.data || '{}'); } catch (e) {}
  const cur = await loadData(db, userId);
  const favs = [...new Set([...(cur.favs || []), ...((incoming.favs) || [])])].slice(0, 200);
  const history = [...new Set([...((incoming.history) || []), ...(cur.history || [])])].slice(0, 50);
  await saveData(db, userId, { favs, history });
  return { merged: true, favs: favs.length, history: history.length };
}

export async function onRequestOptions() {
  return new Response(null, { status: 204, headers: { ...JSON_HEADERS, 'Access-Control-Allow-Methods': 'GET,POST,OPTIONS', 'Access-Control-Allow-Headers': 'Content-Type' } });
}

export async function onRequestGet({ request, env }) {
  const db = env && env.DB;
  if (!db) return out({ ok: false, error: '账号服务未配置数据库' }, 503);
  try {
    await ensureSchema(db);
    const u = await currentUser(db, request);
    if (!u) return out({ ok: true, user: null });
    const data = await loadData(db, u.id);
    return out({ ok: true, user: { name: u.username, created_at: u.created_at }, data });
  } catch (e) {
    return out({ ok: false, error: '账号服务暂时不可用' }, 500);
  }
}

export async function onRequestPost({ request, env }) {
  const db = env && env.DB;
  if (!db) return out({ ok: false, error: '账号服务未配置数据库' }, 503);
  const body = await readJson(request);
  if (!body) return out({ ok: false, error: '请求格式不正确' }, 400);
  const action = String(body.action || '');
  const ip = request.headers.get('CF-Connecting-IP') || 'x';
  try {
    await ensureSchema(db);
    if (action === 'register') {
      if (!(await rateLimit(db, 'reg:' + ip, 5, 3600))) return out({ ok: false, error: '注册过于频繁，请稍后再试' }, 429);
      const name = cleanUser(body.u);
      if (!validUser(name)) return out({ ok: false, error: '用户名需 3–20 位，仅限中英文、数字、下划线或短横线' }, 400);
      if (!validPass(body.p)) return out({ ok: false, error: '密码至少 8 位' }, 400);
      const low = name.toLowerCase();
      const exist = await db.prepare('SELECT id FROM users WHERE uname_lower=?').bind(low).first();
      if (exist) return out({ ok: false, error: '该用户名已被使用' }, 409);
      const passHash = await hashPassword(body.p);
      const rec = recoveryCode();
      const recHash = await hashPassword(cleanRecovery(rec));
      const ins = await db.prepare('INSERT INTO users(username,uname_lower,pass_hash,recovery_hash,created_at) VALUES(?,?,?,?,?)')
        .bind(name, low, passHash, recHash, nowIso()).run();
      const uid = ins.meta && ins.meta.last_row_id;
      if (!uid) return out({ ok: false, error: '注册失败' }, 500);
      let merged = { merged: false };
      if (body.code) { try { merged = await mergeSync(db, uid, body.code); } catch (e) {} }
      const token = randStr(32);
      await db.prepare('INSERT INTO sessions(token_hash,user_id,created_at,expires_at) VALUES(?,?,?,?)')
        .bind(await tokenHash(token), uid, nowIso(), isoAfter(SESSION_DAYS * 86400000)).run();
      const data = await loadData(db, uid);
      return out({ ok: true, user: { name }, recovery: rec, data }, 200, { 'Set-Cookie': cookieHeader(token, SESSION_DAYS * 86400) });
    }
    if (action === 'login') {
      if (!(await rateLimit(db, 'login:' + ip, 10, 600))) return out({ ok: false, error: '尝试过于频繁，请 10 分钟后再试' }, 429);
      const low = lowerUser(body.u);
      if (!low || !validPass(body.p)) return out({ ok: false, error: '用户名或密码不正确' }, 401);
      const row = await db.prepare('SELECT id,username,pass_hash FROM users WHERE uname_lower=?').bind(low).first();
      if (!row || !(await verifyPassword(body.p, row.pass_hash))) return out({ ok: false, error: '用户名或密码不正确' }, 401);
      let merged = { merged: false };
      if (body.code) { try { merged = await mergeSync(db, row.id, body.code); } catch (e) {} }
      await db.prepare('UPDATE users SET last_login=? WHERE id=?').bind(nowIso(), row.id).run();
      const token = randStr(32);
      await db.prepare('INSERT INTO sessions(token_hash,user_id,created_at,expires_at) VALUES(?,?,?,?)')
        .bind(await tokenHash(token), row.id, nowIso(), isoAfter(SESSION_DAYS * 86400000)).run();
      const data = await loadData(db, row.id);
      return out({ ok: true, user: { name: row.username }, data }, 200, { 'Set-Cookie': cookieHeader(token, SESSION_DAYS * 86400) });
    }
    if (action === 'logout') {
      const token = parseCookie(request, SESSION_COOKIE);
      if (token) { try { await db.prepare('DELETE FROM sessions WHERE token_hash=?').bind(await tokenHash(token)).run(); } catch (e) {} }
      return out({ ok: true }, 200, { 'Set-Cookie': `${SESSION_COOKIE}=; Path=/; Max-Age=0; HttpOnly; Secure; SameSite=Lax` });
    }
    if (action === 'reset') {
      if (!(await rateLimit(db, 'reset:' + ip, 5, 3600))) return out({ ok: false, error: '操作过于频繁' }, 429);
      const low = lowerUser(body.u);
      const rec = cleanRecovery(body.recovery);
      if (!low || rec.length !== 12 || !validPass(body.p)) return out({ ok: false, error: '参数不完整' }, 400);
      const row = await db.prepare('SELECT id,recovery_hash FROM users WHERE uname_lower=?').bind(low).first();
      if (!row) return out({ ok: false, error: '用户名或恢复码不正确' }, 401);
      if (!(await verifyPassword(rec, row.recovery_hash))) return out({ ok: false, error: '用户名或恢复码不正确' }, 401);
      const newRec = recoveryCode();
      await db.prepare('UPDATE users SET pass_hash=?,recovery_hash=? WHERE id=?')
        .bind(await hashPassword(body.p), await hashPassword(cleanRecovery(newRec)), row.id).run();
      await db.prepare('DELETE FROM sessions WHERE user_id=?').bind(row.id).run();
      return out({ ok: true, user: { name: cleanUser(body.u) }, recovery: newRec });
    }
    const u = await currentUser(db, request);
    if (!u) return out({ ok: false, error: '请先登录' }, 401);
    if (action === 'save') {
      const data = sanitize(body);
      await saveData(db, u.id, data);
      return out({ ok: true, favs: data.favs.length, history: data.history.length });
    }
    if (action === 'import') {
      const r = await mergeSync(db, u.id, body.code);
      if (!r.merged) return out({ ok: false, error: '同步码不存在或已过期' }, 404);
      const data = await loadData(db, u.id);
      return out({ ok: true, ...r, data });
    }
    return out({ ok: false, error: '未知操作' }, 400);
  } catch (e) {
    return out({ ok: false, error: '账号服务暂时不可用' }, 500);
  }
}
