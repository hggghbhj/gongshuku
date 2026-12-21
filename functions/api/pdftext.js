// 站内手册正文（含扫描版 OCR）读取：供全文翻译优先复用已有文字层，避免重复下载整份 PDF。
// GET /api/pdftext?pdf=/pdfs/xxxx.pdf
const JSON_HEADERS = {
  'Content-Type': 'application/json; charset=utf-8',
  'Cache-Control': 'public, max-age=300',
  'X-Content-Type-Options': 'nosniff',
  'Access-Control-Allow-Origin': '*',
};
function out(obj, status = 200) {
  return new Response(JSON.stringify(obj), { status, headers: JSON_HEADERS });
}

export async function onRequestGet(context) {
  const url = new URL(context.request.url);
  let pdf = String(url.searchParams.get('pdf') || '').trim();
  try { pdf = decodeURIComponent(pdf); } catch (e) {}
  if (!pdf || pdf.length > 600 || !(/^\/pdfs\/[A-Za-z0-9._%\-/]+\.pdf$/i.test(pdf) || /^https?:\/\//i.test(pdf))) {
    return out({ ok: false, error: '缺少有效的手册地址' }, 400);
  }
  const db = context.env.DB;
  if (!db) return out({ ok: false, error: 'fulltext unavailable' }, 503);
  let row;
  try {
    row = await db.prepare('SELECT pdf,title,ocr,body,pages,chars FROM ft_docs WHERE pdf=?1').bind(pdf).first();
  } catch (e) {
    return out({ ok: false, error: 'fulltext query failed' }, 500);
  }
  if (!row || !row.body) return out({ ok: false, error: 'not indexed' }, 404);

  const body = String(row.body || '');
  const markers = [];
  const re = /\[第(\d+)页\]/g;
  let m;
  while ((m = re.exec(body))) markers.push({ n: parseInt(m[1], 10), at: m.index, end: re.lastIndex });
  const pages = [];
  let totalPages = 0;
  let indexedTruncated = false;
  if (markers.length) {
    totalPages = markers.length;
    for (let i = 0; i < markers.length; i++) {
      const start = markers[i].end;
      const stop = i + 1 < markers.length ? markers[i + 1].at : body.length;
      const text = body.slice(start, stop).trim();
      pages.push({ n: markers[i].n, text });
    }
  } else {
    // 普通文字层：pages 是 [[页起点偏移, 页码], ...]；正文可能已截断到 15000 字
    let starts = [];
    try {
      const p = typeof row.pages === 'string' ? JSON.parse(row.pages) : row.pages;
      if (Array.isArray(p)) starts = p.filter(x => Array.isArray(x) && Number.isFinite(Number(x[0])) && Number.isFinite(Number(x[1])))
        .map(x => [Math.max(0, Number(x[0])), Number(x[1])])
        .sort((a, b) => a[0] - b[0]);
    } catch (e) {}
    if (starts.length > 1) {
      totalPages = starts.length;
      for (let i = 0; i < starts.length; i++) {
        const from = starts[i][0];
        if (from >= body.length) { indexedTruncated = true; break; }
        const to = i + 1 < starts.length ? Math.min(starts[i + 1][0], body.length) : body.length;
        const text = body.slice(from, to).trim();
        pages.push({ n: starts[i][1], text });
      }
    } else {
      const text = body.trim();
      if (text) pages.push({ n: 1, text });
      totalPages = 1;
    }
  }
  // 控制响应体积（D1 单行可到 MB 级）
  let chars = 0;
  const limited = [];
  for (const p of pages) {
    if (limited.length >= 600) break;
    if (p.text && chars + p.text.length > 380000) break;
    limited.push(p);
    chars += p.text.length || 0;
  }
  const truncated = indexedTruncated || limited.length < pages.length || (totalPages > 0 && limited.length < totalPages);
  return out({
    ok: true,
    pdf: row.pdf,
    title: row.title || '',
    ocr: !!row.ocr,
    pages: limited,
    total_pages: totalPages || limited.length,
    truncated,
  });
}
