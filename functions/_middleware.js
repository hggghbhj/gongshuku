// 站点边缘中间件：
// 1) 手机浏览器不内嵌 PDF，统一把阅读器切到 Canvas 版；
// 2) 求书后台 /admin 在服务端做 HTTP Basic 登录，未配置口令时默认关闭，不再只靠前端令牌框。
const ADMIN_PATHS = new Set(['/admin', '/admin/', '/admin.html', '/admin/index.html']);

function decodeBasic(request) {
  const header = request.headers.get('Authorization') || '';
  if (!/^Basic\s+/i.test(header)) return null;
  try {
    const raw = atob(header.replace(/^Basic\s+/i, '').trim());
    const i = raw.indexOf(':');
    if (i < 0) return null;
    return { user: raw.slice(0, i), pass: raw.slice(i + 1) };
  } catch (e) {
    return null;
  }
}

function same(a, b) {
  a = String(a || ''); b = String(b || '');
  if (a.length !== b.length) return false;
  let out = 0;
  for (let i = 0; i < a.length; i++) out |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return out === 0;
}


// ===== 访客统计（第一方 Cookie + D1 按天去重）=====
const VISIT_COOKIE = 'gsk_v';
const BOT_RE = /bot|crawl|spider|slurp|headless|python-requests|curl\/|wget|scrapy|httpclient|okhttp|java\/|go-http/i;
let visitSchemaReady = false;

function getCookie(request, name) {
  const raw = request.headers.get('Cookie') || '';
  const m = raw.match(new RegExp('(?:^|;\\s*)' + name + '=([^;]+)'));
  return m ? m[1] : '';
}
function cstDay(offsetDays = 0) {
  const now = Date.now() + 8 * 3600e3 - offsetDays * 86400e3;
  return new Date(now).toISOString().slice(0, 10);
}
function shouldCount(request, url) {
  if (request.method !== 'GET') return false;
  const p = url.pathname;
  if (p.startsWith('/api/') || p.startsWith('/pdfs/') || p.startsWith('/vendor/') || ADMIN_PATHS.has(p)) return false;
  if (/\.(js|css|png|jpe?g|webp|svg|ico|json|xml|txt|woff2?|map|pdf)$/i.test(p)) return false;
  const accept = request.headers.get('accept') || '';
  if (!accept.includes('text/html')) return false;
  const mode = request.headers.get('sec-fetch-mode') || '';
  const dest = request.headers.get('sec-fetch-dest') || '';
  if (mode !== 'navigate' && dest !== 'document') return false;
  const ua = request.headers.get('user-agent') || '';
  if (!ua || BOT_RE.test(ua)) return false;
  return true;
}
async function recordVisit(db, vid) {
  if (!visitSchemaReady) {
    await db.prepare('CREATE TABLE IF NOT EXISTS visits (day TEXT NOT NULL, vid TEXT NOT NULL, pv INTEGER NOT NULL DEFAULT 1, first_at TEXT NOT NULL, last_at TEXT NOT NULL, PRIMARY KEY(day,vid))').run();
    await db.prepare('CREATE INDEX IF NOT EXISTS idx_visits_day ON visits(day)').run();
    visitSchemaReady = true;
  }
  const now = new Date().toISOString();
  // 单日最多 3 万行，防止被脚本刷爆 D1 写入
  try {
    await db.prepare('INSERT INTO visits(day,vid,pv,first_at,last_at) SELECT ?1,?2,1,?3,?3 WHERE (SELECT COUNT(*) FROM visits WHERE day=?1) < 30000 ON CONFLICT(day,vid) DO UPDATE SET pv=pv+1, last_at=?3')
      .bind(cstDay(0), vid, now).run();
  } catch (e) {
    await db.prepare('INSERT INTO visits(day,vid,pv,first_at,last_at) VALUES(?1,?2,1,?3,?3) ON CONFLICT(day,vid) DO UPDATE SET pv=pv+1, last_at=?3')
      .bind(cstDay(0), vid, now).run();
  }
}


// ===== 后台登录限速（D1，按 IP 哈希计数）=====
let guardReady = false;
async function ipKey(request) {
  const ip = request.headers.get('CF-Connecting-IP') || request.headers.get('X-Forwarded-For') || 'unknown';
  try {
    const buf = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(ip));
    return Array.from(new Uint8Array(buf)).slice(0, 8).map(b => b.toString(16).padStart(2, '0')).join('');
  } catch (e) { return 'na'; }
}
async function guardCheck(env, key) {
  if (!env.DB || !key) return false;
  if (!guardReady) {
    await env.DB.prepare('CREATE TABLE IF NOT EXISTS admin_guard (ip TEXT NOT NULL, ts INTEGER NOT NULL)').run();
    await env.DB.prepare('CREATE INDEX IF NOT EXISTS idx_admin_guard ON admin_guard(ip, ts)').run();
    guardReady = true;
  }
  const row = await env.DB.prepare('SELECT COUNT(*) AS c FROM admin_guard WHERE ip = ?1 AND ts > ?2').bind(key, Date.now() - 10 * 60e3).first();
  return !!(row && row.c >= 10);
}
async function guardFail(env, key) {
  if (!env.DB || !key) return;
  try {
    await env.DB.prepare('INSERT INTO admin_guard(ip, ts) VALUES(?1, ?2)').bind(key, Date.now()).run();
    if (Math.random() < 0.05) await env.DB.prepare('DELETE FROM admin_guard WHERE ts < ?1').bind(Date.now() - 86400e3).run();
  } catch (e) {}
}

function adminChallenge(message, status = 401) {
  return new Response(message, {
    status,
    headers: {
      'Content-Type': 'text/html;charset=utf-8',
      'Cache-Control': 'no-store',
      'X-Robots-Tag': 'noindex, nofollow',
      ...(status === 401 ? { 'WWW-Authenticate': 'Basic realm="gongshuku-admin", charset="UTF-8"' } : {})
    }
  });
}

export async function onRequest(context) {
  const url = new URL(context.request.url);

  if (ADMIN_PATHS.has(url.pathname) || url.pathname.startsWith('/api/admin/')) {
    const pass = context.env.ADMIN_PASS || '';
    if (!pass) return adminChallenge('后台未配置访问口令，已默认关闭。', 503);
    const key = await ipKey(context.request);
    if (await guardCheck(context.env, key)) {
      return new Response('尝试次数过多，请 10 分钟后再试。', { status: 429, headers: { 'Content-Type': 'text/html;charset=utf-8', 'Cache-Control': 'no-store', 'Retry-After': '600' } });
    }
    const cred = decodeBasic(context.request);
    const user = context.env.ADMIN_USER || 'admin';
    if (!cred || !same(cred.user, user) || !same(cred.pass, pass)) {
      await guardFail(context.env, key);
      return adminChallenge('需要管理员账号才能访问。');
    }
    const res = await context.next();
    const out = new Response(res.body, { status: res.status, statusText: res.statusText, headers: res.headers });
    out.headers.set('Cache-Control', 'no-store');
    out.headers.set('X-Robots-Tag', 'noindex, nofollow');
    return out;
  }

  if (url.pathname === '/reader' || url.pathname === '/reader.html') {
    const ua = context.request.headers.get('user-agent') || '';
    const mobile = /Android|iPhone|iPad|iPod|Mobile|Quark|VivoBrowser|MicroMessenger|UCBrowser|MiuiBrowser|HuaweiBrowser/i.test(ua);
    const force = url.searchParams.get('mobile') === '1';
    const desktop = url.searchParams.get('desktop') === '1';
    if ((mobile || force) && !desktop) {
      const dest = new URL('/mreader', url);
      dest.search = url.search;
      return new Response(null, {
        status: 302,
        headers: { Location: dest.toString(), 'Cache-Control': 'no-store', Vary: 'User-Agent' }
      });
    }
  }
  if (shouldCount(context.request, url) && context.env.DB) {
    let vid = getCookie(context.request, VISIT_COOKIE);
    let fresh = false;
    if (!/^[a-f0-9]{16,40}$/i.test(vid)) {
      vid = Array.from(crypto.getRandomValues(new Uint8Array(16))).map(b => b.toString(16).padStart(2, '0')).join('');
      fresh = true;
    }
    const db = context.env.DB;
    const task = recordVisit(db, vid).catch(() => {});
    if (context.waitUntil) context.waitUntil(task); else await task;
    const res = await context.next();
    if (fresh) res.headers.append('Set-Cookie', VISIT_COOKIE + '=' + vid + '; Path=/; Max-Age=31536000; HttpOnly; SameSite=Lax');
    return res;
  }
  return context.next();
}
