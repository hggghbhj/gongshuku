// 工书库搜索词统计：只累计关键词热度，不保存 IP、账号或设备信息。
// 公开 POST 记录一次搜索；后台 GET top=1 读取热门词，需管理员 Basic Auth。
const HEADERS = {
  'Content-Type': 'application/json;charset=utf-8',
  'Cache-Control': 'no-store',
  'X-Content-Type-Options': 'nosniff'
};
const SCHEMA = [
  "CREATE TABLE IF NOT EXISTS search_terms (term TEXT PRIMARY KEY, hits INTEGER NOT NULL DEFAULT 0, last_at TEXT NOT NULL)",
  "CREATE INDEX IF NOT EXISTS idx_search_terms_hits ON search_terms(hits DESC)"
];
let ready = false;

function out(obj, status = 200) {
  return new Response(JSON.stringify(obj), { status, headers: HEADERS });
}
function clean(v, max) {
  return String(v == null ? '' : v)
    .replace(/[\u0000-\u001f\u007f]/g, ' ')
    .replace(/\s+/g, ' ')
    .trim()
    .slice(0, max);
}
function sameSecret(a, b) {
  a = String(a || ''); b = String(b || '');
  if (!a || a.length !== b.length) return false;
  let d = 0;
  for (let i = 0; i < a.length; i++) d |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return d === 0;
}
function isAdmin(request, env) {
  const token = request.headers.get('X-Admin-Token') || '';
  if (env.REQUEST_ADMIN_TOKEN && sameSecret(token, env.REQUEST_ADMIN_TOKEN)) return true;
  const pass = env.ADMIN_PASS || '';
  if (!pass) return false;
  const h = request.headers.get('Authorization') || '';
  if (!/^Basic\s+/i.test(h)) return false;
  try {
    const raw = atob(h.replace(/^Basic\s+/i, '').trim());
    const i = raw.indexOf(':');
    if (i < 0) return false;
    return sameSecret(raw.slice(0, i), env.ADMIN_USER || 'admin') && sameSecret(raw.slice(i + 1), pass);
  } catch (e) { return false; }
}
async function ensure(db) {
  if (ready) return;
  for (const sql of SCHEMA) await db.prepare(sql).run();
  ready = true;
}

export async function onRequestOptions() {
  return new Response(null, { status: 204, headers: {
    'Access-Control-Allow-Methods': 'GET,POST,OPTIONS',
    'Access-Control-Allow-Headers': 'Content-Type,X-Admin-Token',
    'Access-Control-Max-Age': '86400'
  }});
}

export async function onRequestGet({ request, env }) {
  const url = new URL(request.url);
  if (url.searchParams.get('config') === '1') return out({ enabled: !!env.DB });
  if (!env.DB) return out({ ok: false, error: 'backend_not_configured' }, 503);
  if (url.searchParams.get('top') !== '1') return out({ ok: false, error: 'bad_request' }, 400);
  if (!isAdmin(request, env)) return out({ ok: false, error: 'forbidden' }, 403);
  try {
    await ensure(env.DB);
    const limit = Math.min(50, Math.max(1, parseInt(url.searchParams.get('limit') || '30', 10) || 30));
    const rows = await env.DB.prepare(
      'SELECT term, hits, last_at FROM search_terms ORDER BY hits DESC, last_at DESC LIMIT ?'
    ).bind(limit).all();
    return out({ ok: true, terms: rows.results || [] });
  } catch (e) { return out({ ok: false, error: 'db_error' }, 503); }
}

export async function onRequestPost({ request, env }) {
  if (!env.DB) return out({ ok: false, error: 'backend_not_configured' }, 503);
  const len = Number(request.headers.get('content-length') || 0);
  if (len > 2048) return out({ ok: false, error: 'too_large' }, 413);
  let data;
  try { data = await request.json(); } catch (e) { return out({ ok: false, error: 'bad_json' }, 400); }
  const term = clean(data && data.q, 80).toLowerCase();
  if (term.length < 2) return out({ ok: false, error: 'too_short' }, 400);
  try {
    await ensure(env.DB);
    await env.DB.prepare(
      'INSERT INTO search_terms (term, hits, last_at) SELECT ?, 1, ? WHERE (SELECT COUNT(*) FROM search_terms) < 200000 ' +
      'ON CONFLICT(term) DO UPDATE SET hits = search_terms.hits + 1, last_at = excluded.last_at'
    ).bind(term, new Date().toISOString()).run();
    return out({ ok: true });
  } catch (e) { return out({ ok: false, error: 'db_error' }, 503); }
}
