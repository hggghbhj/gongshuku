// 收藏与搜索历史的跨设备同步码：不注册账号，用一个随机码当密钥。
// 数据量很小，直接存 D1；180 天未使用自动过期。
const JSON_HEADERS = {
  'Content-Type': 'application/json;charset=utf-8',
  'Cache-Control': 'no-store',
  'X-Content-Type-Options': 'nosniff',
  'Access-Control-Allow-Origin': '*'
};
const SCHEMA = [
  "CREATE TABLE IF NOT EXISTS sync_store (code TEXT PRIMARY KEY, data TEXT NOT NULL, updated_at TEXT NOT NULL, expires_at TEXT NOT NULL)",
  "CREATE INDEX IF NOT EXISTS idx_sync_expires ON sync_store(expires_at)"
];
let schemaReady = false;

function out(obj, status = 200) {
  return new Response(JSON.stringify(obj), { status, headers: JSON_HEADERS });
}
function cleanCode(v) {
  return String(v || '').toUpperCase().replace(/[^A-Z0-9]/g, '').slice(0, 10);
}
function newCode() {
  const alphabet = '23456789ABCDEFGHJKLMNPQRSTUVWXYZ';
  const bytes = new Uint8Array(8);
  crypto.getRandomValues(bytes);
  let s = '';
  for (let i = 0; i < bytes.length; i++) s += alphabet[bytes[i] % alphabet.length];
  return s;
}
function cleanList(v, maxItems, maxLen, urlOnly) {
  if (!Array.isArray(v)) return [];
  const outList = [];
  for (const x of v) {
    let s = String(x == null ? '' : x).trim().slice(0, maxLen);
    if (!s) continue;
    if (urlOnly && !(s.startsWith('http://') || s.startsWith('https://') || s.startsWith('/pdfs/'))) continue;
    if (!outList.includes(s)) outList.push(s);
    if (outList.length >= maxItems) break;
  }
  return outList;
}
function sanitize(body) {
  return {
    favs: cleanList(body && body.favs, 200, 2000, true),
    history: cleanList(body && body.history, 50, 100, false)
  };
}
async function ensureSchema(db) {
  if (schemaReady) return;
  for (const sql of SCHEMA) await db.prepare(sql).run();
  schemaReady = true;
}
function nowIso() {
  return new Date().toISOString();
}
function expiresIso() {
  return new Date(Date.now() + 180 * 86400 * 1000).toISOString();
}

export async function onRequestOptions() {
  return new Response(null, {
    status: 204,
    headers: {
      ...JSON_HEADERS,
      'Access-Control-Allow-Methods': 'GET,POST,OPTIONS',
      'Access-Control-Allow-Headers': 'Content-Type'
    }
  });
}

export async function onRequestGet({ request, env }) {
  const db = env && env.DB;
  if (!db) return out({ ok: false, error: '同步服务未配置数据库' }, 503);
  const code = cleanCode(new URL(request.url).searchParams.get('code'));
  if (code.length < 6) return out({ ok: false, error: '同步码格式不正确' }, 400);
  try {
    await ensureSchema(db);
    const row = await db.prepare('SELECT data, updated_at FROM sync_store WHERE code=? AND expires_at>?')
      .bind(code, nowIso()).first();
    if (!row) return out({ ok: false, error: '同步码不存在或已过期' }, 404);
    let data = {};
    try { data = JSON.parse(row.data || '{}'); } catch (e) {}
    return out({ ok: true, code, favs: data.favs || [], history: data.history || [], updated_at: row.updated_at });
  } catch (e) {
    return out({ ok: false, error: '同步服务暂时不可用' }, 500);
  }
}

export async function onRequestPost({ request, env }) {
  const db = env && env.DB;
  if (!db) return out({ ok: false, error: '同步服务未配置数据库' }, 503);
  let raw;
  try {
    raw = await request.text();
  } catch (e) {
    return out({ ok: false, error: '读取请求失败' }, 400);
  }
  if (!raw || raw.length > 120000) return out({ ok: false, error: '同步内容过大' }, 413);
  let body;
  try { body = JSON.parse(raw); } catch (e) { return out({ ok: false, error: '请求格式不正确' }, 400); }
  let code = cleanCode(body.code);
  if (code && code.length < 6) return out({ ok: false, error: '同步码格式不正确' }, 400);
  if (!code) code = newCode();
  const data = sanitize(body);
  const payload = JSON.stringify(data);
  try {
    await ensureSchema(db);
    await db.prepare('INSERT INTO sync_store(code,data,updated_at,expires_at) VALUES(?,?,?,?) ON CONFLICT(code) DO UPDATE SET data=excluded.data, updated_at=excluded.updated_at, expires_at=excluded.expires_at')
      .bind(code, payload, nowIso(), expiresIso()).run();
    return out({ ok: true, code, favs: data.favs.length, history: data.history.length });
  } catch (e) {
    return out({ ok: false, error: '同步写入失败' }, 500);
  }
}
