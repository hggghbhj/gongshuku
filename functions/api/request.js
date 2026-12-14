// 工书库求书工单：D1 存储，公开提交/查询，管理员可改状态。
// 首次请求自动建表，避免还要在 D1 控制台手动执行 SQL。
const JSON_HEADERS = {
  'Content-Type': 'application/json;charset=utf-8',
  'Cache-Control': 'no-store',
  'X-Content-Type-Options': 'nosniff'
};
const SCHEMA_STATEMENTS = [
  "CREATE TABLE IF NOT EXISTS requests (id TEXT PRIMARY KEY, created_at TEXT NOT NULL, updated_at TEXT NOT NULL, brand TEXT NOT NULL DEFAULT '', model TEXT NOT NULL DEFAULT '', title TEXT NOT NULL DEFAULT '', note TEXT NOT NULL DEFAULT '', contact TEXT NOT NULL DEFAULT '', status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','searching','online','not_found')), source_url TEXT NOT NULL DEFAULT '', admin_note TEXT NOT NULL DEFAULT '', ip_hash TEXT NOT NULL DEFAULT '')",
  "CREATE INDEX IF NOT EXISTS idx_requests_status_created ON requests(status, created_at DESC)",
  "CREATE INDEX IF NOT EXISTS idx_requests_created ON requests(created_at DESC)",
  "CREATE INDEX IF NOT EXISTS idx_requests_brand_model ON requests(brand, model)",
  "CREATE INDEX IF NOT EXISTS idx_requests_ip_created ON requests(ip_hash, created_at DESC)",
];

let schemaReady = false;

function out(obj, status = 200) {
  return new Response(JSON.stringify(obj), { status, headers: JSON_HEADERS });
}
function clean(v, max) {
  return String(v == null ? '' : v)
    .replace(/[\u0000-\u001f\u007f]/g, ' ')
    .replace(/\s+/g, ' ')
    .trim()
    .slice(0, max);
}
async function ensureSchema(db) {
  if (schemaReady) return;
  for (const sql of SCHEMA_STATEMENTS) {
    await db.prepare(sql).run();
  }
  // 老库补 user_id：登录用户提交的工单可回到个人中心查看回复
  try { await db.prepare('ALTER TABLE requests ADD COLUMN user_id INTEGER NOT NULL DEFAULT 0').run(); } catch (e) {}
  try { await db.prepare('CREATE INDEX IF NOT EXISTS idx_requests_user ON requests(user_id, created_at DESC)').run(); } catch (e) {}
  schemaReady = true;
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
async function tokenHash(token) {
  const d = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(token));
  const b = new Uint8Array(d);
  let s = '';
  for (let i = 0; i < b.length; i++) s += String.fromCharCode(b[i]);
  return btoa(s);
}
// 轻量账号：只认 gsk_s 会话 Cookie，未登录返回 0
async function currentUserId(db, request) {
  try {
    const token = parseCookie(request, 'gsk_s');
    if (!token || token.length < 20) return 0;
    const th = await tokenHash(token);
    const row = await db.prepare(
      'SELECT user_id FROM sessions WHERE token_hash=? AND expires_at>?'
    ).bind(th, new Date().toISOString()).first();
    return row ? Number(row.user_id) || 0 : 0;
  } catch (e) { return 0; }
}
async function hashIp(ip) {
  const data = new TextEncoder().encode('gsk-request:' + ip);
  const buf = await crypto.subtle.digest('SHA-256', data);
  return [...new Uint8Array(buf)].map(b => b.toString(16).padStart(2, '0')).join('');
}
function publicRow(r) {
  return {
    ticket: r.id,
    status: r.status,
    brand: r.brand,
    model: r.model,
    title: r.title,
    created_at: r.created_at,
    updated_at: r.updated_at,
    source_url: r.status === 'online' ? (r.source_url || '') : ''
  };
}
function sameSecret(a, b) {
  a = String(a || ''); b = String(b || '');
  if (!a || a.length !== b.length) return false;
  let out = 0;
  for (let i = 0; i < a.length; i++) out |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return out === 0;
}
function isAdmin(request, env) {
  const token = request.headers.get('X-Admin-Token') || '';
  if (env.REQUEST_ADMIN_TOKEN && sameSecret(token, env.REQUEST_ADMIN_TOKEN)) return true;
  const pass = env.ADMIN_PASS || '';
  if (!pass) return false;
  const header = request.headers.get('Authorization') || '';
  if (!/^Basic\s+/i.test(header)) return false;
  try {
    const raw = atob(header.replace(/^Basic\s+/i, '').trim());
    const i = raw.indexOf(':');
    if (i < 0) return false;
    return sameSecret(raw.slice(0, i), env.ADMIN_USER || 'admin') && sameSecret(raw.slice(i + 1), pass);
  } catch (e) {
    return false;
  }
}

export async function onRequestOptions() {
  return new Response(null, {
    status: 204,
    headers: {
      'Access-Control-Allow-Methods': 'GET,POST,OPTIONS',
      'Access-Control-Allow-Headers': 'Content-Type,X-Admin-Token',
      'Access-Control-Max-Age': '86400'
    }
  });
}

export async function onRequestGet({ request, env }) {
  const url = new URL(request.url);
  if (url.searchParams.get('config') === '1') {
    return out({ enabled: !!env.DB });
  }
  if (!env.DB) return out({ ok: false, error: 'backend_not_configured' }, 503);
  try {
    await ensureSchema(env.DB);
    const ticket = clean(url.searchParams.get('ticket'), 40);
    if (ticket) {
      const row = await env.DB.prepare('SELECT * FROM requests WHERE id = ?').bind(ticket).first();
      if (!row) return out({ ok: false, error: 'not_found' }, 404);
      return out({ ok: true, request: publicRow(row) });
    }
    if (url.searchParams.get('mine') === '1') {
      const uid = await currentUserId(env.DB, request);
      if (!uid) return out({ ok: true, login: false, requests: [] });
      const rows = await env.DB.prepare(
        'SELECT * FROM requests WHERE user_id = ? ORDER BY created_at DESC LIMIT 50'
      ).bind(uid).all();
      return out({ ok: true, login: true, requests: (rows.results || []).map(r => ({
        ticket: r.id, status: r.status, brand: r.brand, model: r.model, title: r.title,
        created_at: r.created_at, updated_at: r.updated_at,
        reply: r.admin_note || '',
        source_url: r.status === 'online' ? (r.source_url || '') : ''
      })) });
    }
    if (url.searchParams.get('hot') === '1') {
      if (!isAdmin(request, env)) return out({ ok: false, error: 'forbidden' }, 403);
      const rows = await env.DB.prepare(
        `SELECT brand, model, COUNT(*) AS n,
                SUM(CASE WHEN status='online' THEN 1 ELSE 0 END) AS done,
                MAX(created_at) AS last_at
         FROM requests
         WHERE brand<>'' OR model<>'' OR title<>''
         GROUP BY brand, model
         ORDER BY n DESC, last_at DESC
         LIMIT 40`
      ).all();
      return out({ ok: true, hot: (rows.results || []).map(r => ({
        brand: r.brand || '', model: r.model || '', n: Number(r.n) || 0,
        done: Number(r.done) || 0, last_at: r.last_at || ''
      })) });
    }
    if (url.searchParams.get('admin') === '1') {
      if (!isAdmin(request, env)) return out({ ok: false, error: 'forbidden' }, 403);
      const status = clean(url.searchParams.get('status'), 20);
      const sql = status
        ? 'SELECT * FROM requests WHERE status = ? ORDER BY created_at DESC LIMIT 100'
        : 'SELECT * FROM requests ORDER BY created_at DESC LIMIT 100';
      const rows = status
        ? await env.DB.prepare(sql).bind(status).all()
        : await env.DB.prepare(sql).all();
      return out({ ok: true, requests: (rows.results || []) });
    }
    return out({ ok: false, error: 'missing_ticket' }, 400);
  } catch (e) {
    return out({ ok: false, error: 'db_error' }, 503);
  }
}

async function notifyRequest(env, payload, waitUntil) {
  const hook = env.REQ_WEBHOOK || '';
  if (!hook || !/^https?:\/\//.test(hook)) return;
  const text = '新求书工单 ' + payload.ticket + '\n品牌：' + (payload.brand || '-') +
    '\n型号：' + (payload.model || '-') + '\n说明：' + (payload.note || '-').slice(0, 300);
  const body = (env.REQ_WEBHOOK_TYPE || 'generic') === 'feishu'
    ? { msg_type: 'text', content: { text } }
    : { source: 'gongshuku', type: 'request.created', ...payload };
  const task = fetch(hook, {
    method: 'POST', headers: { 'content-type': 'application/json' },
    body: JSON.stringify(body)
  }).catch(() => {});
  if (waitUntil) waitUntil(task);
}

export async function onRequestPost({ request, env, waitUntil }) {
  if (!env.DB) return out({ ok: false, error: 'backend_not_configured' }, 503);
  const cl = Number(request.headers.get('content-length') || 0);
  if (cl > 12000) return out({ ok: false, error: 'too_large' }, 413);
  let data;
  try { data = await request.json(); } catch (e) { return out({ ok: false, error: 'bad_json' }, 400); }

  try {
    await ensureSchema(env.DB);

    // 管理员改状态：必须带 X-Admin-Token
    if (data && data.admin === true) {
      if (!isAdmin(request, env)) return out({ ok: false, error: 'forbidden' }, 403);
      const ticket = clean(data.ticket, 40);
      const status = clean(data.status, 20);
      const allowed = ['pending', 'searching', 'online', 'not_found'];
      if (!ticket || !allowed.includes(status)) return out({ ok: false, error: 'bad_params' }, 400);
      const source = clean(data.source_url, 1000);
      const note = clean(data.admin_note, 500);
      await env.DB.prepare(
        'UPDATE requests SET status = ?, source_url = ?, admin_note = ?, updated_at = ? WHERE id = ?'
      ).bind(status, source, note, new Date().toISOString(), ticket).run();
      return out({ ok: true, ticket, status });
    }

    if (data.website) return out({ ok: false, error: 'bad_request' }, 400); // 蜜罐
    const brand = clean(data.brand, 80);
    const model = clean(data.model, 120);
    const title = clean(data.title, 180);
    const note = clean(data.note, 1000);
    const contact = clean(data.contact, 120);
    if (!brand && !model && !title) return out({ ok: false, error: 'missing_keyword' }, 400);

    const ip = request.headers.get('CF-Connecting-IP') || '';
    const ipHash = ip ? await hashIp(ip) : '';
    if (ipHash) {
      const since = new Date(Date.now() - 3600 * 1000).toISOString();
      const r = await env.DB.prepare(
        'SELECT COUNT(*) AS n FROM requests WHERE ip_hash = ? AND created_at > ?'
      ).bind(ipHash, since).first();
      if (r && Number(r.n) >= 5) return out({ ok: false, error: 'rate_limited' }, 429);
    }

    const now = new Date();
    const day = now.toISOString().slice(0, 10).replace(/-/g, '');
    let ticket = '';
    for (let i = 0; i < 5; i++) {
      const rand = Array.from(crypto.getRandomValues(new Uint8Array(3)))
        .map(b => b.toString(36).toUpperCase().padStart(2, '0')).join('').slice(0, 4);
      ticket = 'GSK-' + day + '-' + rand;
      const exists = await env.DB.prepare('SELECT 1 FROM requests WHERE id = ?').bind(ticket).first();
      if (!exists) break;
      ticket = '';
    }
    if (!ticket) return out({ ok: false, error: 'try_again' }, 503);

    const finalTitle = title || [brand, model].filter(Boolean).join(' ');
    const uid = await currentUserId(env.DB, request);
    await env.DB.prepare(
      'INSERT INTO requests (id, created_at, updated_at, brand, model, title, note, contact, status, ip_hash, user_id) VALUES (?,?,?,?,?,?,?,?,?,?,?)'
    ).bind(ticket, now.toISOString(), now.toISOString(), brand, model, finalTitle, note, contact, 'pending', ipHash, uid).run();
    // 用户约定：通知只回到个人中心，不再依赖飞书 Webhook；无账号工单只存 D1 供后台处理
    if (uid && env.REQ_WEBHOOK) {
      await notifyRequest(env, { ticket, brand, model, title: finalTitle, note, at: now.toISOString() }, waitUntil);
    }
    return out({ ok: true, ticket, status: 'pending' });
  } catch (e) {
    return out({ ok: false, error: 'db_error' }, 503);
  }
}
