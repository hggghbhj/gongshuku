// 工书库文档热度：只记录匿名聚合的浏览/下载次数，不保存访客身份。
// 前端用 sendBeacon 上报，失败不影响阅读；D1 首次请求自动建表。
const HEADERS = {
  'Content-Type': 'application/json;charset=utf-8',
  'Cache-Control': 'no-store',
  'X-Content-Type-Options': 'nosniff'
};
const SCHEMA = [
  "CREATE TABLE IF NOT EXISTS doc_stats (doc_key TEXT PRIMARY KEY, pdf TEXT NOT NULL DEFAULT '', title TEXT NOT NULL DEFAULT '', brand TEXT NOT NULL DEFAULT '', views INTEGER NOT NULL DEFAULT 0, downloads INTEGER NOT NULL DEFAULT 0, updated_at TEXT NOT NULL)",
  "CREATE INDEX IF NOT EXISTS idx_doc_stats_heat ON doc_stats(views, downloads)",
  "CREATE INDEX IF NOT EXISTS idx_doc_stats_updated ON doc_stats(updated_at)"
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
function validPdf(u) {
  return /^https?:\/\//i.test(u) || /^\/(pdfs?|manuals?)\//i.test(u);
}
async function keyOf(pdf) {
  const buf = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(pdf));
  return [...new Uint8Array(buf)].map(b => b.toString(16).padStart(2, '0')).join('');
}
async function ensure(db) {
  if (ready) return;
  for (const sql of SCHEMA) await db.prepare(sql).run();
  ready = true;
}

export async function onRequestOptions() {
  return new Response(null, {
    status: 204,
    headers: {
      'Access-Control-Allow-Methods': 'GET,POST,OPTIONS',
      'Access-Control-Allow-Headers': 'Content-Type',
      'Access-Control-Max-Age': '86400'
    }
  });
}

export async function onRequestGet({ request, env }) {
  const url = new URL(request.url);
  if (url.searchParams.get('config') === '1') return out({ enabled: !!env.DB });
  if (!env.DB) return out({ ok: false, error: 'backend_not_configured' }, 503);
  try {
    await ensure(env.DB);
    if (url.searchParams.get('top') === '1') {
      const limit = Math.min(500, Math.max(1, parseInt(url.searchParams.get('limit') || '100', 10) || 100));
      const rows = await env.DB.prepare(
        'SELECT pdf, title, brand, views, downloads FROM doc_stats WHERE pdf <> \'\' ORDER BY (views + downloads * 3) DESC, downloads DESC, views DESC LIMIT ?'
      ).bind(limit).all();
      return out({ ok: true, docs: rows.results || [] });
    }
    const pdf = clean(url.searchParams.get('pdf'), 2000);
    if (!pdf || !validPdf(pdf)) return out({ ok: false, error: 'bad_pdf' }, 400);
    const key = await keyOf(pdf);
    const row = await env.DB.prepare('SELECT pdf, title, brand, views, downloads FROM doc_stats WHERE doc_key = ?').bind(key).first();
    return out({ ok: true, doc: row || { pdf, views: 0, downloads: 0 } });
  } catch (e) {
    return out({ ok: false, error: 'db_error' }, 503);
  }
}

export async function onRequestPost({ request, env }) {
  if (!env.DB) return out({ ok: false, error: 'backend_not_configured' }, 503);
  const len = Number(request.headers.get('content-length') || 0);
  if (len > 4096) return out({ ok: false, error: 'too_large' }, 413);
  let data;
  try { data = await request.json(); } catch (e) { return out({ ok: false, error: 'bad_json' }, 400); }
  const action = clean(data && data.action, 12);
  const pdf = clean(data && data.pdf, 2000);
  if (action !== 'view' && action !== 'download') return out({ ok: false, error: 'bad_action' }, 400);
  if (!pdf || !validPdf(pdf)) return out({ ok: false, error: 'bad_pdf' }, 400);
  const title = clean(data && data.title, 160);
  const brand = clean(data && data.brand, 60);
  const views = action === 'view' ? 1 : 0;
  const downloads = action === 'download' ? 1 : 0;
  try {
    await ensure(env.DB);
    const key = await keyOf(pdf);
    await env.DB.prepare(
      'INSERT INTO doc_stats (doc_key, pdf, title, brand, views, downloads, updated_at) VALUES (?,?,?,?,?,?,?) ' +
      'ON CONFLICT(doc_key) DO UPDATE SET ' +
      'views = doc_stats.views + excluded.views, ' +
      'downloads = doc_stats.downloads + excluded.downloads, ' +
      'pdf = excluded.pdf, ' +
      'title = CASE WHEN excluded.title <> \'\' THEN excluded.title ELSE doc_stats.title END, ' +
      'brand = CASE WHEN excluded.brand <> \'\' THEN excluded.brand ELSE doc_stats.brand END, ' +
      'updated_at = excluded.updated_at'
    ).bind(key, pdf, title, brand, views, downloads, new Date().toISOString()).run();
    return out({ ok: true });
  } catch (e) {
    return out({ ok: false, error: 'db_error' }, 503);
  }
}
