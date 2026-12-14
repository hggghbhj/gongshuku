// 全站正文检索：D1 FTS5（中文按字切分建索引，支持 2 字词）
// GET /api/ft?q=过载保护&limit=20
const JSON_HEADERS = {
  'Content-Type': 'application/json;charset=utf-8',
  'Cache-Control': 'no-store',
  'X-Content-Type-Options': 'nosniff',
  'Access-Control-Allow-Origin': '*'
};
function out(obj, status = 200) {
  return new Response(JSON.stringify(obj), { status, headers: JSON_HEADERS });
}
function segCJK(s) {
  return String(s).replace(/([\u3400-\u9fff])/g, ' $1 ').replace(/\s+/g, ' ').trim();
}
function termsOf(q) {
  return String(q || '').trim().toLowerCase().split(/\s+/)
    .map(x => x.replace(/["'()*:^~\\-]/g, '').trim())
    .filter(x => x && x.length <= 40)
    .slice(0, 6);
}
function matchExpr(terms) {
  const parts = [];
  for (const t of terms) {
    if (/[\u3400-\u9fff]/.test(t)) {
      const seg = Array.from(t).filter(ch => !/\s/.test(ch)).join(' ');
      parts.push('"' + seg.replace(/"/g, '') + '"');
    } else {
      parts.push(t.replace(/"/g, '') + '*');
    }
  }
  return parts.join(' AND ');
}
function pageAt(pages, at) {
  try {
    const p = typeof pages === 'string' ? JSON.parse(pages) : pages;
    if (!Array.isArray(p) || !p.length) return 0;
    let lo = 0, hi = p.length - 1;
    while (lo < hi) {
      const mid = (lo + hi + 1) >> 1;
      if ((p[mid][0] || 0) <= at) lo = mid; else hi = mid - 1;
    }
    return p[lo][1] || 0;
  } catch (e) { return 0; }
}
function makeSnippet(body, terms) {
  const low = body.toLowerCase();
  const needles = terms.map(t => /[\u3400-\u9fff]/.test(t) ? t.replace(/\s+/g, '') : t);
  let at = -1, hitTerm = '';
  for (const n of needles) {
    const i = low.indexOf(n);
    if (i >= 0 && (at < 0 || i < at)) { at = i; hitTerm = n; }
  }
  if (at < 0) at = 0;
  let cnt = 0;
  for (const n of needles) {
    let i = 0;
    while ((i = low.indexOf(n, i)) >= 0) { cnt++; i += Math.max(1, n.length); if (cnt > 9999) break; }
  }
  const st = Math.max(0, at - 60), en = Math.min(body.length, at + 220);
  let sn = (st > 0 ? '…' : '') + body.slice(st, en).replace(/\s+/g, ' ') + (en < body.length ? '…' : '');
  return { snippet: sn, count: cnt || 1, at };
}
export async function onRequestGet({ request, env }) {
  const db = env && env.DB;
  if (!db) return out({ ok: false, error: '全文索引未配置' }, 503);
  const url = new URL(request.url);
  const q = (url.searchParams.get('q') || '').slice(0, 100);
  const terms = termsOf(q);
  if (!terms.length) return out({ ok: true, hits: [], ready: true });
  const limit = Math.min(30, Math.max(1, parseInt(url.searchParams.get('limit') || '20', 10) || 20));
  try {
    let rows;
    try {
      const stmt = db.prepare(
        `SELECT d.pdf AS pdf, d.title AS title, d.brand AS brand, d.ocr AS ocr, d.pages AS pages, d.body AS body
         FROM ft_fts JOIN ft_docs d ON d.id = ft_fts.rowid
         WHERE ft_fts MATCH ? ORDER BY rank LIMIT ?`
      );
      rows = (await stmt.bind(matchExpr(terms), limit).all()).results || [];
    } catch (e) {
      return out({ ok: true, hits: [], ready: false });
    }
    const hits = [];
    for (const r of rows) {
      const s = makeSnippet(String(r.body || ''), terms);
      hits.push({
        pdf: r.pdf, t: r.title || '', b: r.brand || '', ocr: !!r.ocr,
        pg: pageAt(r.pages, s.at), cnt: s.count, sn: s.snippet
      });
    }
    return out({ ok: true, ready: true, hits });
  } catch (e) {
    return out({ ok: false, error: '检索暂时不可用' }, 500);
  }
}
