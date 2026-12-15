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
  await db.prepare('INSERT INTO visits(day,vid,pv,first_at,last_at) VALUES(?1,?2,1,?3,?3) ON CONFLICT(day,vid) DO UPDATE SET pv=pv+1, last_at=?3')
    .bind(cstDay(0), vid, now).run();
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

  if (ADMIN_PATHS.has(url.pathname)) {
    const pass = context.env.ADMIN_PASS || '';
    if (!pass) return adminChallenge('后台未配置访问口令，已默认关闭。', 503);
    const cred = decodeBasic(context.request);
    const user = context.env.ADMIN_USER || 'admin';
    if (!cred || !same(cred.user, user) || !same(cred.pass, pass)) {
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
