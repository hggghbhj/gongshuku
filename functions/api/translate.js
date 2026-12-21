// 工书库全文翻译接口：不保存原文/译文，按段转发到免费翻译通道并返回。
// POST { texts: ["..."], from: "auto", to: "zh-CN" }
// 说明：免费通道由站点统一提供，用户无需配置 Key；同一页面在浏览器本地按页缓存译文。

const MAX_TEXTS = 16;
const MAX_EACH = 2200;
const MAX_TOTAL = 9000;
const TARGETS = new Set(['zh-CN', 'zh-TW', 'en', 'ja', 'ko']);

function json(data, status = 200) {
  return new Response(JSON.stringify(data), {
    status,
    headers: {
      'Content-Type': 'application/json; charset=utf-8',
      'Cache-Control': 'no-store',
      'Access-Control-Allow-Origin': '*',
      'Access-Control-Allow-Headers': 'Content-Type',
      'Access-Control-Allow-Methods': 'POST, GET, OPTIONS',
    },
  });
}

async function fetchTimeout(url, options = {}, ms = 9000) {
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort('timeout'), ms);
  try {
    return await fetch(url, { ...options, signal: ctrl.signal });
  } finally {
    clearTimeout(timer);
  }
}

function sleep(ms) { return new Promise(r => setTimeout(r, ms)); }

// Google 网页翻译免费接口（按 1200 字内分段，避免 GET 过长）
async function googleOne(text, from, to) {
  const sl = from && from !== 'auto' ? from : 'auto';
  const url = 'https://translate.googleapis.com/translate_a/single?client=gtx&sl=' +
    encodeURIComponent(sl) + '&tl=' + encodeURIComponent(to) +
    '&dt=t&q=' + encodeURIComponent(text);
  const r = await fetchTimeout(url, {
    headers: {
      'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/138.0.0.0 Safari/537.36',
      'Accept': 'application/json,text/plain,*/*',
      'Accept-Language': 'zh-CN,zh;q=0.9,en;q=0.8',
    },
  }, 9000);
  if (!r.ok) throw new Error('google_http_' + r.status);
  const data = await r.json();
  if (!Array.isArray(data) || !Array.isArray(data[0])) throw new Error('google_bad_json');
  return data[0].map(seg => (Array.isArray(seg) ? String(seg[0] || '') : '')).join('');
}

function decodeEntities(s) {
  return String(s || '')
    .replace(/&lt;/g, '<').replace(/&gt;/g, '>')
    .replace(/&quot;/g, '"').replace(/&#39;|&#x27;/g, "'")
    .replace(/&#(\d+);/g, (m, n) => { try { return String.fromCodePoint(Number(n)); } catch (e) { return m; } })
    .replace(/&#x([0-9a-f]+);/gi, (m, n) => { try { return String.fromCodePoint(parseInt(n, 16)); } catch (e) { return m; } })
    .replace(/&amp;/g, '&');
}

// Google Chrome 扩展同款 translate-pa 接口（主力通道；可一次带多条文本）
async function translatePa(texts, from, to) {
  const sl = from && from !== 'auto' ? from : 'auto';
  const body = [[texts, sl, to], 'wt_lib'];
  const r = await fetchTimeout('https://translate-pa.googleapis.com/v1/translateHtml', {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json+protobuf',
      'X-Goog-API-Key': 'AIzaSyATBXajvzQLTDHEQbcpq0Ihe0vWDHmO520',
      'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/138.0.0.0 Safari/537.36',
    },
    body: JSON.stringify(body),
  }, 9000);
  if (!r.ok) throw new Error('gpa_http_' + r.status);
  const data = await r.json();
  // 常见返回：[ [译文1, 译文2, ...], ... ] 或 [ [ [译文...], ... ] ]
  const arr = Array.isArray(data) ? data[0] : null;
  if (!Array.isArray(arr)) throw new Error('gpa_bad_json');
  const out = arr.map(x => decodeEntities(Array.isArray(x) ? x.map(y => Array.isArray(y) ? y[0] : y).join('') : String(x || '')));
  if (out.length !== texts.length) throw new Error('gpa_count_' + out.length);
  return out;
}

// MyMemory 免费接口（最后兜底，免费额度有限）
async function myMemoryOne(text, from, to) {
  const src = from && from !== 'auto' ? from.split('-')[0] : 'en';
  const dst = to.split('-')[0] === 'zh' ? (to === 'zh-TW' ? 'zh-TW' : 'zh-CN') : to.split('-')[0];
  const url = 'https://api.mymemory.translated.net/get?q=' + encodeURIComponent(text.slice(0, 480)) + '&langpair=' + src + '|' + dst;
  const r = await fetchTimeout(url, { headers: { 'User-Agent': 'gongshuku/1.0' } }, 9000);
  if (!r.ok) throw new Error('mymemory_http_' + r.status);
  const data = await r.json();
  const t = data && data.responseData && data.responseData.translatedText;
  if (!t || /QUERY LENGTH LIMIT|INVALID LANGUAGE PAIR|MYMEMORY WARNING/i.test(t)) throw new Error('mymemory_bad');
  return String(t);
}

function splitForGoogle(text) {
  if (text.length <= 1200) return [text];
  const parts = [];
  let rest = text;
  while (rest.length > 1200) {
    let cut = rest.lastIndexOf('\n', 1180);
    if (cut < 500) cut = Math.max(rest.lastIndexOf('. ', 1180), rest.lastIndexOf('。', 1180), rest.lastIndexOf('; ', 1180));
    if (cut < 400) cut = 1180;
    parts.push(rest.slice(0, cut + (rest[cut] === '.' || rest[cut] === ';' ? 1 : 0)).trim());
    rest = rest.slice(cut + (rest[cut] === '.' || rest[cut] === ';' ? 1 : 0)).trim();
  }
  if (rest) parts.push(rest);
  return parts.filter(Boolean);
}

async function runPool(items, limit, worker) {
  const out = new Array(items.length);
  let next = 0;
  async function run() {
    while (next < items.length) {
      const i = next++;
      out[i] = await worker(items[i], i);
    }
  }
  await Promise.all(Array.from({ length: Math.min(limit, items.length) }, run));
  return out;
}

async function viaGoogle(texts, from, to) {
  return runPool(texts, 4, async (text) => {
    const parts = splitForGoogle(text);
    const translated = [];
    for (const part of parts) translated.push(await googleOne(part, from, to));
    return translated.join('\n');
  });
}

async function viaTranslatePa(texts, from, to) {
  // 接口单次文本不宜太长，按 1800 字一组发送
  const groups = [];
  let cur = [], len = 0;
  for (const t of texts) {
    if (cur.length && (len + t.length > 5000 || cur.length >= 8)) { groups.push(cur); cur = []; len = 0; }
    cur.push(t); len += t.length;
  }
  if (cur.length) groups.push(cur);
  const out = [];
  for (const g of groups) {
    let res;
    try { res = await translatePa(g, from, to); }
    catch (e) { res = await runPool(g, 3, t => translatePa([t], from, to).then(a => a[0])); }
    out.push(...res);
  }
  return out;
}

async function viaMyMemory(texts, from, to) {
  return runPool(texts, 2, t => myMemoryOne(t, from, to));
}

function normTexts(input) {
  if (!Array.isArray(input)) return { error: 'texts 必须是字符串数组' };
  if (!input.length || input.length > MAX_TEXTS) return { error: '单次最多翻译 ' + MAX_TEXTS + ' 段' };
  let total = 0;
  const texts = [];
  for (const raw of input) {
    if (typeof raw !== 'string') return { error: 'texts 必须是字符串数组' };
    const t = raw.replace(/\r\n?/g, '\n').trim();
    if (t.length > MAX_EACH) return { error: '单段过长（最多 ' + MAX_EACH + ' 字）' };
    total += t.length;
    texts.push(t);
  }
  if (total > MAX_TOTAL) return { error: '单次总字数不能超过 ' + MAX_TOTAL };
  return { texts };
}

async function handleTranslate(body) {
  const { texts, error } = normTexts(body && body.texts);
  if (error) return json({ ok: false, error }, 400);
  const from = typeof body.from === 'string' ? body.from.slice(0, 8) : 'auto';
  const to = TARGETS.has(body.to) ? body.to : 'zh-CN';
  const errors = [];
  const providers = [
    ['gtranslate', viaTranslatePa],
    ['google', viaGoogle],
    ['mymemory', viaMyMemory],
  ];
  for (const [name, fn] of providers) {
    try {
      const translations = await fn(texts, from, to);
      if (translations.length !== texts.length) throw new Error('count_mismatch');
      return json({ ok: true, provider: name, to, translations });
    } catch (e) {
      errors.push(name + ':' + String(e && e.message || e).slice(0, 80));
      // 通道不可用则换下一个；若只是个别段失败则重试一次完整通道
      try {
        await sleep(180);
      } catch (e) {}
    }
  }
  return json({ ok: false, error: '翻译服务暂时不可用，请稍后再试', detail: errors }, 502);
}

export async function onRequestPost(context) {
  let body;
  try { body = await context.request.json(); }
  catch (e) { return json({ ok: false, error: '请求格式错误' }, 400); }
  return handleTranslate(body);
}

export async function onRequestOptions() {
  return new Response(null, {
    status: 204,
    headers: {
      'Access-Control-Allow-Origin': '*',
      'Access-Control-Allow-Headers': 'Content-Type',
      'Access-Control-Allow-Methods': 'POST, GET, OPTIONS',
    },
  });
}

export async function onRequestGet(context) {
  const url = new URL(context.request.url);
  if (url.searchParams.get('debug') === '1') {
    const checks = {};
    try { checks.google = (await googleOne('Hello world', 'en', 'zh-CN')).slice(0, 60); }
    catch (e) { checks.google = 'ERR ' + String(e && e.message || e).slice(0, 100); }
    try { checks.gpa = (await translatePa(['Hello world'], 'en', 'zh-CN'))[0].slice(0, 60); }
    catch (e) { checks.gpa = 'ERR ' + String(e && e.message || e).slice(0, 100); }
    try { checks.mymemory = (await myMemoryOne('Hello world', 'en', 'zh-CN')).slice(0, 60); }
    catch (e) { checks.mymemory = 'ERR ' + String(e && e.message || e).slice(0, 100); }
    return json({ ok: true, checks });
  }
  return json({ ok: true, service: 'gongshuku-translate', usage: 'POST { texts: [...], from: "auto", to: "zh-CN" }' });
}
