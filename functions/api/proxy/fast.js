// 站内 PDF 快速分段层：把已上传到 Release 的手册按 Range 206 提供给 PDF.js。
// 未命中清单时 302 回 /pdfs/*，保持原行为，不影响其它手册。
const RELEASE_BASE = 'https://github.com/hggghbhj/gongshuku/releases/download/pdf-fast/';
const MANIFEST_PATH = '/data/fast_pdfs.json';
let pathsCache = null;
let pathsAt = 0;

async function sha256Hex(text) {
  const digest = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(text));
  return Array.from(new Uint8Array(digest), (b) => b.toString(16).padStart(2, '0')).join('');
}

async function fastPaths(context) {
  if (pathsCache && Date.now() - pathsAt < 300000) return pathsCache;
  try {
    const resp = await fetch(new URL(MANIFEST_PATH, context.request.url), { cf: { cacheTtl: 300 } });
    if (!resp.ok) return [];
    const data = await resp.json();
    pathsCache = Array.isArray(data) ? data : [];
    pathsAt = Date.now();
    return pathsCache;
  } catch (e) {
    return [];
  }
}

function corsHeaders(extra) {
  return Object.assign({
    'Access-Control-Allow-Origin': '*',
    'Access-Control-Allow-Methods': 'GET, HEAD, OPTIONS',
    'Access-Control-Expose-Headers': 'Content-Length, Content-Range, Accept-Ranges, Content-Disposition'
  }, extra || {});
}

export async function onRequestOptions() {
  return new Response(null, { status: 204, headers: corsHeaders() });
}

export async function onRequest(context) {
  const req = context.request;
  const url = new URL(req.url);
  const p = url.searchParams.get('p') || '';
  if (!p.startsWith('/pdfs/')) return new Response('bad path', { status: 400, headers: corsHeaders() });

  // 未进入快速清单：直接回原站路径，让 PDF.js 按原方式整包加载。
  const paths = await fastPaths(context);
  const key = await sha256Hex(p);
  if (!paths.includes(p)) {
    return Response.redirect(new URL(p, url.origin).toString(), 302);
  }

  const range = req.headers.get('Range') || '';
  const headers = {};
  if (range) headers.Range = range;
  const upstream = await fetch(RELEASE_BASE + key + '.pdf', {
    headers,
    redirect: 'follow',
    cf: { cacheTtl: 86400, cacheEverything: true }
  });

  const out = new Headers(corsHeaders());
  for (const name of ['content-type', 'content-length', 'content-range', 'accept-ranges', 'etag', 'last-modified']) {
    const v = upstream.headers.get(name);
    if (v) out.set(name, v);
  }
  out.set('Content-Type', 'application/pdf');
  out.set('Accept-Ranges', 'bytes');
  out.set('Cache-Control', 'public, max-age=86400');
  out.set('X-Content-Type-Options', 'nosniff');
  out.set('X-Gsk-Fast', 'release');
  return new Response(req.method === 'HEAD' ? null : upstream.body, {
    status: upstream.status,
    headers: out
  });
}