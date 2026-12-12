// 工书库文档纠错/失效反馈：D1 持久化，公开提交，管理员可查询。
const JSON_HEADERS = {
  'Content-Type': 'application/json;charset=utf-8',
  'Cache-Control': 'no-store',
  'X-Content-Type-Options': 'nosniff'
};
const SCHEMA = [
  "CREATE TABLE IF NOT EXISTS corrections (id TEXT PRIMARY KEY, created_at TEXT NOT NULL, url TEXT NOT NULL DEFAULT '', brand TEXT NOT NULL DEFAULT '', title TEXT NOT NULL DEFAULT '', reason TEXT NOT NULL DEFAULT '', note TEXT NOT NULL DEFAULT '', contact TEXT NOT NULL DEFAULT '', status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open','fixed','ignored')), ip_hash TEXT NOT NULL DEFAULT '')",
  "CREATE INDEX IF NOT EXISTS idx_corrections_status_created ON corrections(status, created_at DESC)",
  "CREATE INDEX IF NOT EXISTS idx_corrections_ip_created ON corrections(ip_hash, created_at DESC)"
];
let ready = false;
function out(o, s = 200) { return new Response(JSON.stringify(o), { status: s, headers: JSON_HEADERS }); }
function clean(v, n) { return String(v == null ? '' : v).replace(/[\u0000-\u001f\u007f]/g, ' ').replace(/\s+/g, ' ').trim().slice(0, n); }
async function ensure(db) { if (ready) return; for (const sql of SCHEMA) await db.prepare(sql).run(); ready = true; }
async function hashIp(ip) { const b = await crypto.subtle.digest('SHA-256', new TextEncoder().encode('gsk-correct:' + ip)); return [...new Uint8Array(b)].map(x => x.toString(16).padStart(2, '0')).join(''); }
function same(a, b) { a = String(a || ''); b = String(b || ''); if (!a || a.length !== b.length) return false; let d = 0; for (let i = 0; i < a.length; i++) d |= a.charCodeAt(i) ^ b.charCodeAt(i); return d === 0; }
function isAdmin(req, env) {
  if (env.REQUEST_ADMIN_TOKEN && same(req.headers.get('X-Admin-Token'), env.REQUEST_ADMIN_TOKEN)) return true;
  const pass = env.ADMIN_PASS || ''; if (!pass) return false;
  const h = req.headers.get('Authorization') || ''; if (!/^Basic\s+/i.test(h)) return false;
  try { const raw = atob(h.replace(/^Basic\s+/i, '').trim()); const i = raw.indexOf(':'); if (i < 0) return false; return same(raw.slice(0, i), env.ADMIN_USER || 'admin') && same(raw.slice(i + 1), pass); } catch (e) { return false; }
}
export async function onRequestOptions() {
  return new Response(null, { status: 204, headers: { 'Access-Control-Allow-Methods': 'GET,POST,OPTIONS', 'Access-Control-Allow-Headers': 'Content-Type,X-Admin-Token', 'Access-Control-Max-Age': '86400' } });
}
export async function onRequestGet({ request, env }) {
  const u = new URL(request.url);
  if (u.searchParams.get('config') === '1') return out({ enabled: !!env.DB });
  if (!env.DB) return out({ ok: false, error: 'backend_not_configured' }, 503);
  try {
    await ensure(env.DB);
    if (u.searchParams.get('admin') !== '1') return out({ ok: false, error: 'missing_admin' }, 400);
    if (!isAdmin(request, env)) return out({ ok: false, error: 'forbidden' }, 403);
    const status = clean(u.searchParams.get('status'), 20);
    const q = status ? env.DB.prepare('SELECT * FROM corrections WHERE status = ? ORDER BY created_at DESC LIMIT 100').bind(status) : env.DB.prepare('SELECT * FROM corrections ORDER BY created_at DESC LIMIT 100');
    const r = await q.all();
    return out({ ok: true, corrections: r.results || [] });
  } catch (e) { return out({ ok: false, error: 'db_error' }, 503); }
}
export async function onRequestPost({ request, env }) {
  if (!env.DB) return out({ ok: false, error: 'backend_not_configured' }, 503);
  const len = Number(request.headers.get('content-length') || 0);
  if (len > 8192) return out({ ok: false, error: 'too_large' }, 413);
  try {
    const d = await request.json().catch(() => ({}));
    if (d.admin) {
      if (!isAdmin(request, env)) return out({ ok: false, error: 'forbidden' }, 403);
      const id = clean(d.id, 40), status = clean(d.status, 20);
      if (!id || ['open', 'fixed', 'ignored'].indexOf(status) < 0) return out({ ok: false, error: 'bad_params' }, 400);
      await ensure(env.DB);
      await env.DB.prepare('UPDATE corrections SET status = ? WHERE id = ?').bind(status, id).run();
      return out({ ok: true });
    }
    const url = clean(d.url, 2000), brand = clean(d.brand, 60), title = clean(d.title, 160);
    const reason = clean(d.reason, 40) || '其他', note = clean(d.note, 800), contact = clean(d.contact, 120);
    if (!url || !/^https?:\/\//i.test(url)) return out({ ok: false, error: 'bad_url' }, 400);
    await ensure(env.DB);
    const ip = request.headers.get('CF-Connecting-IP') || request.headers.get('X-Forwarded-For') || 'unknown';
    const iph = await hashIp(ip.split(',')[0].trim());
    const recent = await env.DB.prepare("SELECT COUNT(*) n FROM corrections WHERE ip_hash = ? AND created_at > strftime('%Y-%m-%dT%H:%M:%fZ','now','-1 hour')").bind(iph).first();
    if (recent && recent.n >= 20) return out({ ok: false, error: 'rate_limited' }, 429);
    const now = new Date().toISOString();
    const rnd = Math.random().toString(36).slice(2, 6).toUpperCase();
    const id = 'FIX-' + now.slice(0, 10).replace(/-/g, '') + '-' + rnd;
    await env.DB.prepare('INSERT INTO corrections (id,created_at,url,brand,title,reason,note,contact,status,ip_hash) VALUES (?,?,?,?,?,?,?,?,?,?)')
      .bind(id, now, url, brand, title, reason, note, contact, 'open', iph).run();
    return out({ ok: true, id });
  } catch (e) { return out({ ok: false, error: 'db_error' }, 503); }
}
