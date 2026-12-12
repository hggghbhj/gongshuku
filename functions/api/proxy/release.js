// GitHub Releases 大 PDF 镜像读取层（R2 未开通时的免费回退）。
// 对象名同样使用原始 PDF URL 的 SHA-256；命中后由 Pages Function 中转，
// 浏览器仍请求同源 /api/proxy/pdf，不把 GitHub 的跨域/限速问题暴露给 PDF.js。

const RELEASE_BASE = 'https://github.com/hggghbhj/gongshuku/releases/download/pdf-mirror/';
const MANIFEST_PATH = '/data/release_keys.json';
let manifestCache = null;
let manifestAt = 0;

async function sha256Hex(text) {
  const digest = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(text));
  return Array.from(new Uint8Array(digest), (b) => b.toString(16).padStart(2, '0')).join('');
}

async function mirroredKeys(context) {
  if (manifestCache && Date.now() - manifestAt < 300000) return manifestCache;
  try {
    const resp = await fetch(new URL(MANIFEST_PATH, context.request.url), { cf: { cacheTtl: 300 } });
    if (!resp.ok) return [];
    const data = await resp.json();
    manifestCache = Array.isArray(data) ? data : [];
    manifestAt = Date.now();
    return manifestCache;
  } catch (e) {
    return [];
  }
}

function fileNameFor(target) {
  try {
    const name = decodeURIComponent(new URL(target).pathname.split('/').pop() || '');
    return name.replace(/[\\/:*?"<>|\r\n]/g, '_').slice(-100) || 'manual.pdf';
  } catch (e) {
    return 'manual.pdf';
  }
}

export async function serveFromRelease(context, target, headOnly) {
  const key = await sha256Hex(target);
  const keys = await mirroredKeys(context);
  if (!keys.includes(key)) return null;

  const assetUrl = RELEASE_BASE + key + '.pdf';
  const request = context.request;
  const isDownload = new URL(request.url).searchParams.get('dl') === '1';
  const range = request.headers.get('Range') || '';

  // 详情页的 HEAD 探测只需要确认镜像存在，不必真的回 GitHub 拉文件头。
  if (headOnly) {
    return new Response(null, {
      status: 200,
      headers: {
        'Content-Type': 'application/pdf',
        'Accept-Ranges': 'bytes',
        'Cache-Control': 'public, max-age=86400',
        'X-Gsk-Source': 'github-release',
        'Access-Control-Allow-Origin': '*',
        'Access-Control-Expose-Headers': 'Content-Length, Content-Range, Accept-Ranges, Content-Disposition'
      }
    });
  }

  const upstreamHeaders = {};
  if (range) upstreamHeaders.Range = range;
  const resp = await fetch(assetUrl, { headers: upstreamHeaders, redirect: 'follow', cf: { cacheTtl: 0 } });
  if (!resp.ok) return null;

  const headers = new Headers();
  for (const name of ['content-type', 'content-length', 'content-range', 'accept-ranges', 'etag', 'last-modified']) {
    const value = resp.headers.get(name);
    if (value) headers.set(name, value);
  }
  headers.set('Content-Type', 'application/pdf');
  headers.set('Accept-Ranges', 'bytes');
  headers.set('Cache-Control', 'public, max-age=86400');
  headers.set('X-Content-Type-Options', 'nosniff');
  headers.set('X-Gsk-Source', 'github-release');
  headers.set('Access-Control-Allow-Origin', '*');
  headers.set('Access-Control-Expose-Headers', 'Content-Length, Content-Range, Accept-Ranges, Content-Disposition');
  if (isDownload) headers.set('Content-Disposition', 'attachment; filename="' + fileNameFor(target) + '"');

  return new Response(resp.body, { status: resp.status, headers });
}
