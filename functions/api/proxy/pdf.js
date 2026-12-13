// PDF 代理：为需要 Referer / 防盗链 / 境外访问受限的说明书提供中转。
// v4：边缘缓存分块响应（Range 请求按块缓存 1 小时），重复打开/翻页不再回源；
//     透传 Range 支持 206 分段加载；支持 HEAD 探测；CORS 暴露长度信息。
// v2：多轮重试（换 UA / 换 Referer / 去 Referer），提升 520/522/526/403 的命中率。
import { ALLOWED_HOSTS } from './hosts.js';
import { serveFromR2 } from './r2.js';
import { serveFromRelease } from './release.js';

const UA_CHROME = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36';
const UA_SAFARI = 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Safari/605.1.15';
const CACHE_MAX_BYTES = 4 * 1024 * 1024;
const CACHE_FULL_MAX_BYTES = 8 * 1024 * 1024;
const MAX_BYTES = 48 * 1024 * 1024;
// 单次回源 7 秒、整体 16 秒：厂家源站挂起时尽快失败并给出官网入口，
// 避免手机端白等 1~2 分钟。
const FETCH_TIMEOUT_MS = 7000;
const TOTAL_BUDGET_MS = 16000;   // 单份文件上限，防止被当成免费大文件中转


// 大文件首次请求常见 Range: bytes=0-（开放式）。源站若返回整包 61MB，
// 代理会因 MAX_BYTES 直接 413，手机端表现为“几十页 PDF 根本打不开”。
// 把开放式/超大 Range 收敛为 256KB 分块，让 PDF.js 按需继续取后续分块。
const RANGE_CHUNK = 256 * 1024;
const DOWNLOAD_DAILY_LIMIT = 300;

function capRange(raw){
  const m = /^bytes=(\d+)-(\d*)$/i.exec(String(raw || '').trim());
  if(!m) return raw;
  const start = parseInt(m[1], 10);
  let end = m[2] ? parseInt(m[2], 10) : start + RANGE_CHUNK - 1;
  if(!isFinite(start) || start < 0) return raw;
  if(!isFinite(end) || end < start) return raw;
  if(end - start + 1 > RANGE_CHUNK) end = start + RANGE_CHUNK - 1;
  return 'bytes=' + start + '-' + end;
}

// 匿名下载限流：只限制 dl=1 的整包下载，不影响在线预览的 Range 分块。
// D1 做原子自增；D1 未绑定或 SQL 异常时 fail-open，不能因为限流把正常下载挡掉。
async function downloadQuotaResponse(context) {
  const url = new URL(context.request.url);
  if (url.searchParams.get('dl') !== '1') return null;
  const db = context.env && context.env.DB;
  if (!db) return null;
  const ip = context.request.headers.get('CF-Connecting-IP') || '';
  if (!ip) return null;
  try {
    const digest = await crypto.subtle.digest('SHA-256', new TextEncoder().encode('gsk-dl:' + ip));
    const id = Array.from(new Uint8Array(digest)).slice(0, 12).map(b => b.toString(16).padStart(2, '0')).join('');
    // 强制按北京时间切日，避免用户本地时区不同导致额度重置时间混乱。
    const bj = new Date(Date.now() + 8 * 3600 * 1000);
    const day = bj.toISOString().slice(0, 10);
    const row = await db.prepare(
      "INSERT INTO download_quota (day, ip_hash, used, updated_at) VALUES (?, ?, 1, datetime('now')) " +
      "ON CONFLICT(day, ip_hash) DO UPDATE SET used = used + 1, updated_at = datetime('now') RETURNING used"
    ).bind(day, id).first();
    const used = row ? Number(row.used || 0) : 0;
    if (used > DOWNLOAD_DAILY_LIMIT) {
      const next = Date.UTC(bj.getUTCFullYear(), bj.getUTCMonth(), bj.getUTCDate() + 1) - 8 * 3600 * 1000;
      return new Response('今日下载次数已达上限（' + DOWNLOAD_DAILY_LIMIT + ' 次），请明天再试或直接到品牌官网下载。', {
        status: 429,
        headers: {
          'Content-Type': 'text/plain;charset=utf-8',
          'Cache-Control': 'no-store',
          'Retry-After': String(Math.max(60, Math.ceil((next - Date.now()) / 1000))),
          'Access-Control-Allow-Origin': '*'
        }
      });
    }
  } catch (e) {
    // 限流是保护措施，不是可用性前提；D1 异常时继续放行。
  }
  return null;
}

function hostAllowed(h){
  if(!h) return false;
  if(/^(localhost|127\.|10\.|192\.168\.|169\.254\.|0\.0\.0\.0)/i.test(h)) return false;
  for(const a of ALLOWED_HOSTS){ if(h===a || h.endsWith('.'+a)) return true; }
  return false;
}   // 单块超过 4MB 不缓存，避免占用边缘存储

function cacheKeyFor(url, range) {
  // Cache API 只按 URL 建键，必须把 Range 编进查询参数，避免不同分块互相串用
  const u = new URL(url.toString());
  u.searchParams.set('_r', range || 'full');
  u.searchParams.set('_v', '3');
  return new Request(u.toString(), { method: 'GET' });
}

// 手动跟随 302：西门子等源站会跳到 OSS 签名地址，Cloudflare 的自动跟随会丢掉 Range，
// 结果把 18MB 整包拉下来直到 7 秒超时；这里保留 Range 头逐跳解析 Location。
async function fetchFollowing(tgt, opts, maxHops = 4) {
  let current = tgt;
  for (let i = 0; i < maxHops; i++) {
    const resp = await fetch(current, { ...opts, redirect: 'manual' });
    if (![301, 302, 303, 307, 308].includes(resp.status)) return resp;
    const loc = resp.headers.get('location');
    if (!loc) return resp;
    let next;
    try { next = new URL(loc, current); } catch (e) { return resp; }
    if (next.protocol !== 'http:' && next.protocol !== 'https:') return resp;
    if (/^(localhost|127\.|10\.|192\.168\.|169\.254\.|0\.0\.0\.0)/i.test(next.hostname)) return resp;
    current = next.toString();
  }
  return new Response('too many redirects', { status: 502 });
}

async function proxy(context, headOnly) {
  const { request } = context;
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

  if(!hostAllowed(host)) {
    return new Response('该来源不在允许代理的名单内', { status: 403, headers: {'Content-Type':'text/plain;charset=utf-8','Cache-Control':'no-store'} });
  }

  if (!headOnly) {
    const quota = await downloadQuotaResponse(context);
    if (quota) return quota;
  }

  // 已镜像到 R2 的大文件优先走对象存储，支持 Range/HEAD；未命中再回源。
  try {
    const r2Response = await serveFromR2(context, target, headOnly);
    if (r2Response) return r2Response;
  } catch (e) {
    // 绑定未配置或对象读取失败时静默回退，不能影响普通 PDF 代理。
    console.warn('r2 mirror unavailable:', e && e.message ? e.message : e);
  }

  // R2 未开通时的免费回退：GitHub Releases 镜像，命中后由本函数中转。
  try {
    const releaseResponse = await serveFromRelease(context, target, headOnly);
    if (releaseResponse) return releaseResponse;
  } catch (e) {
    console.warn('release mirror unavailable:', e && e.message ? e.message : e);
  }

  const isDownload = url.searchParams.get('dl') === '1';
  const forceFull = url.searchParams.get('full') === '1';
  // 浏览器原生 PDF 查看器（桌面 iframe / 直接打开）会发起普通导航请求，
  // 不认「客户端没要 Range、服务端却回 206」的响应，必须回完整 200。
  // PDF.js 的 fetch 请求会带 Range 和 Sec-Fetch-Dest: empty，继续按块走。
  const dest = (request.headers.get('Sec-Fetch-Dest') || '').toLowerCase();
  const isNavigation = dest === 'iframe' || dest === 'document' || dest === 'embed' || dest === 'object';
  let range = isNavigation ? '' : capRange(request.headers.get('Range') || '');
  const cache = caches.default;
  const ckey = cacheKeyFor(new URL(target), range);

  if (!headOnly && forceFull) {
    // 整包请求只接受完整的 200 缓存，绝不把旧的分块 206 当整包返回
    try {
      const fullKey = cacheKeyFor(new URL(target), '');
      const hit = await cache.match(fullKey);
      if (hit) {
        const status = parseInt(hit.headers.get('X-Gsk-Status') || '200', 10);
        const cr = hit.headers.get('X-Gsk-Content-Range') || '';
        const body = await hit.arrayBuffer();
        if (status === 200 && !cr && body.byteLength > 0) {
          const h = new Headers(hit.headers);
          h.delete('X-Gsk-Status'); h.delete('X-Gsk-Content-Range');
          h.set('X-Gsk-Cache', 'HIT');
          return new Response(body, { status: 200, headers: h });
        }
      }
    } catch (e) {}
  }
  if (!headOnly && !forceFull) {
    try {
      let hit = await cache.match(ckey);
      // 分段请求也尝试命中之前缓存的整包，命中后返回 200 全文件；
      // 浏览器/PDF.js 允许服务端忽略 Range，第二次打开可立即开始渲染。
      let fullHit = null;
      if (!hit && range) {
        fullHit = await cache.match(cacheKeyFor(new URL(target), ''));
        if (fullHit) {
          const fullBody = await fullHit.arrayBuffer();
          const total = fullBody.byteLength;
          const m = /^bytes=(\d+)-(\d*)$/i.exec(range);
          if (m) {
            const start = parseInt(m[1], 10);
            let end = m[2] ? parseInt(m[2], 10) : total - 1;
            if (end >= total) end = total - 1;
            if (start <= end && start < total) {
              const h = new Headers(fullHit.headers);
              h.delete('X-Gsk-Status'); h.delete('X-Gsk-Content-Range');
              h.set('X-Gsk-Cache', 'HIT');
              h.set('Content-Range', 'bytes ' + start + '-' + end + '/' + total);
              h.set('Content-Length', String(end - start + 1));
              return new Response(fullBody.slice(start, end + 1), { status: 206, headers: h });
            }
          }
        }
      }
      if (hit) {
        const h = new Headers(hit.headers);
        const storedStatus = parseInt(h.get('X-Gsk-Status') || '200', 10);
        const storedRange = h.get('X-Gsk-Content-Range') || '';
        h.delete('X-Gsk-Status'); h.delete('X-Gsk-Content-Range');
        h.set('X-Gsk-Cache', 'HIT');
        if (storedRange) h.set('Content-Range', storedRange);
        const body = await hit.arrayBuffer();
        return new Response(body, { status: storedStatus, headers: h });
      }
    } catch (e) {}
  }

  // gongkong 系列源站对 Safari UA + 主域 Referer 明显更快：
  // 过去先试 Chrome 会先白等 7 秒。这里按主机调整顺序。
  const isGongkong = /(^|\.)gongkong\.com$/i.test(host);
  const attempts = isGongkong ? [
    { ua: UA_SAFARI, ref: 'https://' + parent + '/' },
    { ua: UA_CHROME, ref: 'https://' + host + '/' }
  ] : [
    { ua: UA_CHROME, ref: 'https://' + host + '/' },
    { ua: UA_SAFARI, ref: 'https://' + parent + '/' }
  ];

  // 部分厂商源站用了私有 CA（如火山引擎 ALB 自签证书），边缘 TLS 校验会报 526，
  // 此时降级用 http 回源；文件是公开 PDF，服务端取回后再套 HTTPS 给浏览器。
  const targets = [target];
  if (target.startsWith('https://')) targets.push('http://' + target.slice(8));

  let lastStatus = 0;
  let lastMsg = '';
  const startedAt = Date.now();
  let hardStop = false;
  for (const tgt of targets) { for (const a of attempts) {
    if (hardStop) break;
    const remain = TOTAL_BUDGET_MS - (Date.now() - startedAt);
    if (remain < 800) { hardStop = true; break; }
    const tgtHost = new URL(tgt).hostname;
    const headers = {
      'User-Agent': a.ua,
      'Accept': 'application/pdf,application/octet-stream,*/*;q=0.8',
      'Accept-Language': 'zh-CN,zh;q=0.9,en;q=0.8'
    };
    if (a.ref) headers['Referer'] = (tgt.startsWith('http://') ? 'http://' : 'https://') + tgtHost + '/';
    if (range) headers['Range'] = range;
    try {
      const timeoutMs = Math.max(1200, Math.min(FETCH_TIMEOUT_MS, remain));
      const resp = await fetchFollowing(tgt, { method: headOnly ? 'HEAD' : 'GET', headers, signal: (typeof AbortSignal!=='undefined' && AbortSignal.timeout) ? AbortSignal.timeout(timeoutMs) : undefined });
      if (resp.status === 200 || resp.status === 206 || resp.status === 304) {
        const out = new Headers();
        out.set('Content-Type', resp.headers.get('content-type') || 'application/pdf');
        const cl = resp.headers.get('content-length');
        if (cl) out.set('Content-Length', cl);
        const cr = resp.headers.get('content-range');
        if (cr) out.set('Content-Range', cr);
        const ar = resp.headers.get('accept-ranges');
        if (ar) out.set('Accept-Ranges', ar);
        // 部分源站支持 Range 但不回 Accept-Ranges，pdf.js 会因此退化成整包下载
        else if (resp.status === 206 || (range && cr)) out.set('Accept-Ranges', 'bytes');
        out.set('X-Content-Type-Options', 'nosniff');
        out.set('Cache-Control', 'public, max-age=86400');
        if (url.searchParams.get('dl') === '1') {
          let fn = 'manual.pdf';
          try { fn = decodeURIComponent(new URL(tgt).pathname.split('/').pop() || '') || fn; } catch (e) {}
          fn = fn.replace(/[\\/:*?"<>|\r\n]/g, '_').slice(-80) || 'manual.pdf';
          out.set('Content-Disposition', 'attachment; filename="' + fn + '"');
        }

        if (headOnly) return new Response(null, { status: resp.status, headers: out });

        const len = cl ? parseInt(cl, 10) : 0;
        if(len > MAX_BYTES){ return new Response('文件过大，请到官网下载', { status: 413, headers: {'Content-Type':'text/plain;charset=utf-8','Cache-Control':'no-store'} }); }
        // 小文件整包缓存；部分源站忽略 Range 返回 200，也按整包缓存，
        // 让同一份说明书第二次打开直接命中边缘缓存。
        if (len > 0 && len <= CACHE_FULL_MAX_BYTES && (resp.status === 200 || (!range && resp.status !== 206))) {
          const buf = await resp.arrayBuffer();
          const finalResp = new Response(buf, { status: resp.status, headers: out });
          try {
            const fullKey = cacheKeyFor(new URL(target), '');
            const ch = new Headers(out);
            ch.set('X-Gsk-Status', String(resp.status));
            const cr2 = resp.headers.get('content-range') || '';
            if (cr2) ch.set('X-Gsk-Content-Range', cr2);
            const cacheResp = new Response(buf, { status: 200, headers: ch });
            if (context.waitUntil) context.waitUntil(cache.put(fullKey, cacheResp).catch(function () {}));
            else await cache.put(fullKey, cacheResp).catch(function () {});
          } catch (e) {}
          return finalResp;
        }
        if (range && resp.status === 206 && len > 0 && len <= CACHE_MAX_BYTES) {
          // Cloudflare Cache API 不接受 206，这里把分块存成 200 并附带原始状态信息，
          // 命中时再还原成 206，客户端看到的仍是标准分段响应。
          const buf = await resp.arrayBuffer();
          const finalResp = new Response(buf, { status: resp.status, headers: out });
          try {
            const ch = new Headers(out);
            ch.set('X-Gsk-Status', '206');
            ch.set('X-Gsk-Content-Range', cr || '');
            const cacheResp = new Response(buf, { status: 200, headers: ch });
            if (context.waitUntil) context.waitUntil(cache.put(ckey, cacheResp).catch(function () {}));
            else await cache.put(ckey, cacheResp).catch(function () {});
          } catch (e) {}
          return finalResp;
        }
        return new Response(resp.body, { status: resp.status, headers: out });
      }
      lastStatus = resp.status;
      lastMsg = 'upstream ' + resp.status;
      if (resp.status === 404 || resp.status === 410) { hardStop = true; break; }
    } catch (e) {
      lastMsg = e && e.message ? e.message : 'fetch failed';
    }
  } }

  if (headOnly && (lastStatus === 404 || lastStatus === 410)) {
    return new Response(null, { status: lastStatus, headers: { 'Cache-Control': 'no-store', 'Access-Control-Allow-Origin': '*' } });
  }
  return new Response('预览暂不可用：' + (lastMsg || ('HTTP ' + lastStatus)), {
    status: 502,
    headers: {
      'Content-Type': 'text/plain;charset=utf-8',
      'Cache-Control': 'no-store'
    }
  });
}

export async function onRequestGet(context) { return proxy(context, false); }
export async function onRequestHead(context) { return proxy(context, true); }
