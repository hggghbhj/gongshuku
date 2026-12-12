// 大 PDF 的 R2 镜像读取层。
// 对象键由原始 PDF URL 的 SHA-256 决定，和 crawl/mirror_large_to_r2.py 保持一致。
// 未命中时返回 null，调用方继续走原来的厂商源站代理。

const KEY_PREFIX = 'mirror/';

async function objectKey(target) {
  const digest = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(target));
  const hex = Array.from(new Uint8Array(digest), (b) => b.toString(16).padStart(2, '0')).join('');
  return KEY_PREFIX + hex + '.pdf';
}

function parseRange(raw, size) {
  const m = /^bytes=(\d*)-(\d*)$/i.exec(String(raw || '').trim());
  if (!m || (!m[1] && !m[2])) return null;
  let start;
  let end;
  if (!m[1]) {
    const suffix = parseInt(m[2], 10);
    if (!Number.isFinite(suffix) || suffix <= 0) return { invalid: true };
    start = Math.max(0, size - suffix);
    end = size - 1;
  } else {
    start = parseInt(m[1], 10);
    end = m[2] ? parseInt(m[2], 10) : size - 1;
  }
  if (!Number.isFinite(start) || !Number.isFinite(end) || start < 0 || start >= size || start > end) {
    return { invalid: true };
  }
  return { start, end: Math.min(end, size - 1) };
}

function fileNameFor(target) {
  try {
    const name = decodeURIComponent(new URL(target).pathname.split('/').pop() || '');
    return name.replace(/[\\/:*?"<>|\r\n]/g, '_').slice(-100) || 'manual.pdf';
  } catch (e) {
    return 'manual.pdf';
  }
}

export async function serveFromR2(context, target, headOnly) {
  const bucket = context.env && context.env.PDF_BUCKET;
  if (!bucket) return null;

  const key = await objectKey(target);
  const meta = await bucket.head(key);
  if (!meta) return null;

  const request = context.request;
  const size = Number(meta.size) || 0;
  if (!size) return null;

  const rangeHeader = request.headers.get('Range') || '';
  const range = parseRange(rangeHeader, size);
  if (range && range.invalid) {
    return new Response(null, {
      status: 416,
      headers: {
        'Content-Range': 'bytes */' + size,
        'Accept-Ranges': 'bytes',
        'Cache-Control': 'no-store',
        'Access-Control-Allow-Origin': '*'
      }
    });
  }

  const headers = new Headers();
  meta.writeHttpMetadata(headers);
  headers.set('Content-Type', 'application/pdf');
  headers.set('Accept-Ranges', 'bytes');
  headers.set('Cache-Control', 'public, max-age=86400');
  headers.set('X-Content-Type-Options', 'nosniff');
  headers.set('X-Gsk-Source', 'r2');
  headers.set('Access-Control-Allow-Origin', '*');
  headers.set('Access-Control-Expose-Headers', 'Content-Length, Content-Range, Accept-Ranges, Content-Disposition');
  if (meta.httpEtag) headers.set('ETag', meta.httpEtag);
  if (meta.uploaded) headers.set('Last-Modified', new Date(meta.uploaded).toUTCString());

  const isDownload = new URL(request.url).searchParams.get('dl') === '1';
  if (isDownload) {
    headers.set('Content-Disposition', 'attachment; filename="' + fileNameFor(target) + '"');
  }

  if (headOnly) {
    headers.set('Content-Length', String(size));
    if (range) {
      headers.set('Content-Range', 'bytes ' + range.start + '-' + range.end + '/' + size);
      headers.set('Content-Length', String(range.end - range.start + 1));
      return new Response(null, { status: 206, headers });
    }
    return new Response(null, { status: 200, headers });
  }

  const object = range
    ? await bucket.get(key, { range: { offset: range.start, length: range.end - range.start + 1 } })
    : await bucket.get(key);
  if (!object) return null;

  if (range) {
    headers.set('Content-Range', 'bytes ' + range.start + '-' + range.end + '/' + size);
    headers.set('Content-Length', String(range.end - range.start + 1));
    return new Response(object.body, { status: 206, headers });
  }

  headers.set('Content-Length', String(size));
  return new Response(object.body, { status: 200, headers });
}
