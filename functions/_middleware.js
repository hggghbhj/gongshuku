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
  return context.next();
}
