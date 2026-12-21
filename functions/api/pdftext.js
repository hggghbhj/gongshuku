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
  if (!/^\/pdfs\/[A-Za-z0-9._%\-/]+\.pdf$/i.test(pdf) || pdf.includes('..')) {
    return out({ ok: false, error: '仅支持站内 /pdfs/ 手册' }, 400);
  }
  const db = context.env.DB;
  if (!db) return out({ ok: false, error: 'fulltext unavailable' }, 503);
  let row;
  try {
    row = await db.prepare('SELECT pdf,title,ocr,body,chars FROM ft_docs WHERE pdf=?1').bind(pdf).first();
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
  if (markers.length) {
    for (let i = 0; i < markers.length; i++) {
      const start = markers[i].end;
      const stop = i + 1 < markers.length ? markers[i + 1].at : body.length;
      const text = body.slice(start, stop).trim();
      if (text) pages.push({ n: markers[i].n, text });
    }
  } else {
    const text = body.trim();
    if (text) pages.push({ n: 1, text });
  }
  // 控制响应体积（D1 单行可到 MB 级），超长手册截断后由前端继续翻译已返回部分
  let chars = 0;
  const limited = [];
  for (const p of pages) {
    if (chars + p.text.length > 380000) break;
    limited.push(p);
    chars += p.text.length;
  }
  return out({
    ok: true,
    pdf: row.pdf,
    title: row.title || '',
    ocr: !!row.ocr,
    pages: limited,
    truncated: limited.length < pages.length,
  });
}
