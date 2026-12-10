// PDF 代理：为需要 Referer / 防盗链 / 境外访问受限的说明书提供中转。
// v3：透传 Range（支持 206 分段加载，大文件首屏更快）+ 支持 HEAD 探测 + CORS 暴露长度信息。
// v2：多轮重试（换 UA / 换 Referer / 去 Referer），提升 520/522/526/403 的命中率。
const UA_CHROME = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36';
const UA_SAFARI = 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Safari/605.1.15';

async function proxy(request, headOnly) {
  const url = new URL(request.url);
  const target = url.searchParams.get('url');
  if (!target) return new Response('Missing url', { status: 400 });
  if (!target.startsWith('http://') && !target.startsWith('https://')) {
    return new Response('Invalid url', { status: 400 });
  }

  let host = '';
  let parent = '';
  try {
    host = new URL(target).hostname;
    parent = host.replace(/^(oss|cdn|files|dl|download|static|assets|file|upload)\./, '');
  } catch (e) {
    return new Response('Invalid url', { status: 400 });
  }

  const range = request.headers.get('Range') || '';
  const attempts = [
    { ua: UA_CHROME, ref: 'https://' + host + '/' },
    { ua: UA_SAFARI, ref: 'https://' + parent + '/' },
    { ua: UA_CHROME, ref: null }
  ];

  let lastStatus = 0;
  let lastMsg = '';
  for (const a of attempts) {
    const headers = {
      'User-Agent': a.ua,
      'Accept': 'application/pdf,application/octet-stream,*/*;q=0.8',
      'Accept-Language': 'zh-CN,zh;q=0.9,en;q=0.8'
    };
    if (a.ref) headers['Referer'] = a.ref;
    if (range) headers['Range'] = range;
    try {
      const resp = await fetch(target, { method: headOnly ? 'HEAD' : 'GET', headers, redirect: 'follow' });
      if (resp.ok || resp.status === 206 || resp.status === 304) {
        const out = new Headers();
        out.set('Content-Type', resp.headers.get('content-type') || 'application/pdf');
        const cl = resp.headers.get('content-length');
        if (cl) out.set('Content-Length', cl);
        const cr = resp.headers.get('content-range');
        if (cr) out.set('Content-Range', cr);
        const ar = resp.headers.get('accept-ranges');
        if (ar) out.set('Accept-Ranges', ar);
        out.set('Access-Control-Allow-Origin', '*');
        out.set('Access-Control-Expose-Headers', 'Content-Length, Content-Range, Accept-Ranges, Content-Type');
        out.set('Cache-Control', 'public, max-age=3600');
        return new Response(headOnly ? null : resp.body, { status: resp.status, headers: out });
      }
      lastStatus = resp.status;
      lastMsg = 'upstream ' + resp.status;
    } catch (e) {
      lastMsg = e && e.message ? e.message : 'fetch failed';
    }
  }

  return new Response('预览暂不可用：' + (lastMsg || ('HTTP ' + lastStatus)), {
    status: 502,
    headers: {
      'Content-Type': 'text/plain;charset=utf-8',
      'Access-Control-Allow-Origin': '*',
      'Cache-Control': 'no-store'
    }
  });
}

export async function onRequestGet(ctx) { return proxy(ctx.request, false); }
export async function onRequestHead(ctx) { return proxy(ctx.request, true); }
