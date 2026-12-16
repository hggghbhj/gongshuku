// 详情页服务端元信息注入：让搜索引擎/分享卡片拿到每份说明书独立的标题、描述、canonical 与 JSON-LD，
// 不再只看到通用的“说明书详情 · 工书库”。前端脚本仍按原逻辑运行，读取失败时原样返回静态页。
const BASE = 'https://gongshuku.pages.dev';

function esc(s) {
  return String(s == null ? '' : s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
}
function clean(s, max) {
  s = String(s == null ? '' : s).replace(/[\u0000-\u001f\u007f]/g, ' ').replace(/\s+/g, ' ').trim();
  return s.length > max ? s.slice(0, max) : s;
}

export async function onRequest(context) {
  const res = await context.next();
  const fallback = res.clone();
  try {
    const req = context.request;
    if (req.method !== 'GET' && req.method !== 'HEAD') return res;
    const ct = res.headers.get('content-type') || '';
    if (!ct.includes('text/html')) return res;
    const url = new URL(req.url);
    const q = url.searchParams;
    const pdf = q.get('pdf') || '';
    const t = clean(q.get('t'), 120);
    if (!pdf || !t) return res;
    const b = clean(q.get('b'), 40), ty = clean(q.get('ty'), 30), sum = clean(q.get('sum'), 160);
    const d = clean(q.get('d'), 20), pages = clean(q.get('pages'), 8), size = clean(q.get('size'), 20);
    const baseTitle = t.replace(/\s*说明书\s*$/, '') || '工业设备';
    const title = ((b ? b + ' ' : '') + baseTitle + ' 说明书 PDF 下载 - 工书库').slice(0, 120);
    const kind = ty ? (/手册|说明书|指南|样本|规格|图纸|标准/.test(ty) ? ty : ty + '说明书') : '说明书';
    const desc = (t + '：' + (b || '工业设备') + ' · ' + kind + (pages ? '，' + pages + ' 页' : '') + (size ? '，' + size : '') + '，支持在线预览与官网下载。' + (sum ? ' ' + sum : '')).slice(0, 200);
    const canonical = BASE + '/doc?pdf=' + encodeURIComponent(pdf);
    let html = await res.text();
    if (!/<title>[\s\S]*?<\/title>/.test(html)) return res;
    const setAttr = (re, rep) => { if (re.test(html)) html = html.replace(re, rep); };
    setAttr(/<title>[\s\S]*?<\/title>/, '<title>' + esc(title) + '</title>');
    setAttr(/<meta name="description" content="[^"]*">/, '<meta name="description" content="' + esc(desc) + '">');
    setAttr(/<meta property="og:title" id="ogTitle" content="[^"]*">/, '<meta property="og:title" id="ogTitle" content="' + esc(title) + '">');
    setAttr(/<meta property="og:description" id="ogDesc" content="[^"]*">/, '<meta property="og:description" id="ogDesc" content="' + esc(desc) + '">');
    setAttr(/<meta property="og:url" id="ogUrl" content="[^"]*">/, '<meta property="og:url" id="ogUrl" content="' + esc(canonical) + '">');
    setAttr(/<link rel="canonical" id="canonical" href="[^"]*">/, '<link rel="canonical" id="canonical" href="' + esc(canonical) + '">');
    if (!/id="docld"/.test(html)) {
      const ld = [
        { '@context': 'https://schema.org', '@type': 'DigitalDocument', name: (b ? b + ' · ' : '') + t, description: sum || desc, url: canonical, encodingFormat: 'application/pdf', ...(pages ? { numberOfPages: parseInt(pages, 10) || undefined } : {}), ...(size ? { fileSize: size } : {}), publisher: { '@type': 'Organization', name: b || '工书库' }, isPartOf: { '@type': 'WebSite', name: '工书库', url: BASE + '/' } },
        { '@context': 'https://schema.org', '@type': 'BreadcrumbList', itemListElement: [
          { '@type': 'ListItem', position: 1, name: '首页', item: BASE + '/' },
          { '@type': 'ListItem', position: 2, name: b || '说明书', item: b ? BASE + '/?q=' + encodeURIComponent(b) : BASE + '/' },
          { '@type': 'ListItem', position: 3, name: t, item: canonical }
        ] }
      ];
      const json = JSON.stringify(ld).replace(/</g, '\\u003c');
      html = html.replace('</head>', '<script type="application/ld+json" id="docld">' + json + '</script>\n</head>');
    }
    const headers = new Headers(res.headers);
    headers.delete('content-length');
    headers.delete('content-encoding');
    headers.delete('etag');
    return new Response(html, { status: res.status, headers });
  } catch (e) {
    return fallback;
  }
}
