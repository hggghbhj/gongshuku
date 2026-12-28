#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""品牌自动发现采集器（无人值守轮转）
读取 auto_brands.json 里的候选品牌官网，自动判断资料入口：
  1. robots.txt / 常见路径里的 sitemap，递归找 PDF；
  2. 首页、下载/资料/支持栏目及常见路径做小范围 BFS，抓 PDF 链接；
  3. sitemap/HTML 找不到时，用 Bing site: 查询兜底；
  4. HEAD + Range GET 双重校验后写入 <key>_manifest.json，
     并登记 auto_brands_meta.json 供建站使用。
每轮只处理最久未尝试的 N 个品牌，失败也记录时间，避免死磕同一家。
用法：python3 crawler_auto_brand.py --limit 18 --workers 3 --budget 660 --per-brand 65
"""
import argparse, base64, html as html_lib, json, os, re, sys, threading, time, urllib.parse, urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed, wait, FIRST_COMPLETED
from datetime import datetime, timezone, timedelta

import crawler_generic as cg

BASE = os.path.dirname(os.path.abspath(__file__))
os.chdir(BASE)
CAND_FILE = "auto_brands.json"
SEED_FILE = "auto_brands_seed.json"
PENDING_FILE = "auto_brands_pending.json"
EXTRA_FILE = "auto_brands_extra.json"
STATE_FILE = "auto_brand_state.json"
META_FILE = "auto_brands_meta.json"
BJ = timezone(timedelta(hours=8))
META_LOCK = threading.Lock()
UA = cg.UA

INCLUDE = re.compile(r"download|manual|pdf|资料|下载|手册|样本|document|support|service|library|resource|技术|支持", re.I)
CERT = re.compile(r"证书|认证|certif|rohs|reach|iso|ul\b|cb\b|专利|patent|verordnung|regulation|directive|richtlinie", re.I)
# 品牌官网的“案例/新闻/财报”不是说明书，自动发现时直接丢弃，避免污染资料库。
JUNK = re.compile(r"case[\s_-]*study|success[\s_-]*story|impact[\s_-]*report|annual[\s_-]*report|sustainability|investor|press[\s_-]*release|news[\s_-]*release|blog|career|privacy|terms[\s_-]*of[\s_-]*use|conditions?[\s_-]*of[\s_-]*(purchase|sale)|terms?[\s_-]*(and|&)?[\s_-]*conditions|agb|allgemeine[\s_-]*gesch|esg|policy|politica|compliance|imprint|impressum|datenschutz|cookie|code[\s_-]*of[\s_-]*conduct|whistleblower|einkaufsbedingung|lieferbedingung|geschaeftsbedingung|geschäftsbedingung|weee|rücknahme|ruecknahme|takeback|disposal|entsorgung|案例|成功案例|新闻|招聘|隐私|年报|社会责任|采购|条款|政策|合规|可持续", re.I)
PRIORITY = re.compile(r"download|manual|资料|下载|手册|样本|document|support|service|library|resource", re.I)
PDF_IN_TEXT = re.compile(r'["\']([^"\']+?\.pdf(?:\?[^"\']*)?)["\']', re.I)
GENERIC_NAME = re.compile(r"^(画册样本|产品样本|样本|产品资料|资料下载|下载|说明书|产品手册|用户手册)$")
# 说明：下载中心里混着几十上百 MB 的软件安装包/图纸/视频，绝不能当页面下载读取。
BINARY_EXT = re.compile(r"\.(zip|rar|7z|exe|msi|iso|dwg|dxf|step|stp|igs|iges|docx?|xlsx?|pptx?|csv|apk|bin|img|mp4|avi|mov|mkv|mp3|wav|png|jpe?g|gif|webp|svg|css|js)(?:$|[?#])", re.I)


def now_str():
    return datetime.now(BJ).strftime("%Y-%m-%d %H:%M:%S")


def load_json(path, default):
    try:
        return json.load(open(path, encoding="utf-8"))
    except Exception:
        return default


def save_json(path, data):
    """原子写，避免采集被超时杀掉时留下半个 JSON。"""
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def host_of(u):
    return urllib.parse.urlparse(u).hostname or ""


def _entry_url(x):
    """兼容不同时期 manifest 的字段：url / u / link。"""
    if not isinstance(x, dict):
        return ""
    return x.get("url") or x.get("u") or x.get("link") or ""


def _clean_url(u):
    u = html_lib.unescape((u or "").strip())
    u = u.rstrip(").,;\"'")
    if u.startswith("//"):
        u = "https:" + u
    return urllib.parse.urldefrag(u)[0]


def sitemap_candidates(home, allow):
    urls = []
    p = urllib.parse.urlparse(home)
    root = "%s://%s" % (p.scheme or "https", p.netloc) if p.netloc else home.rstrip("/")
    # robots.txt 里声明的 sitemap 最可靠（必须取站点根，不能带 /gb/en 这类路径）
    try:
        st, hdrs, data = cg.fetch(root + "/robots.txt", timeout=5, retries=0)
        if st == 200 and data:
            for line in data.decode("utf-8", "ignore").splitlines():
                if line.lower().startswith("sitemap:"):
                    urls.append(line.split(":", 1)[1].strip())
    except Exception:
        pass
    for path in (
        "/sitemap.xml", "/sitemap_index.xml", "/sitemap.xml.gz",
        "/sitemap-index.xml", "/sitemap_index.xml.gz",
        "/wp-sitemap.xml", "/sitemap.php",
    ):
        urls.append(root + path)
    seen, out = set(), []
    for u in urls:
        u = _clean_url(u)
        if u and u not in seen:
            seen.add(u)
            out.append(u)
    return out[:5]


def discover_sitemap(home, allow, cap=260, deadline=None):
    found = []
    for sm in sitemap_candidates(home, allow):
        if deadline and time.time() > deadline:
            break
        try:
            cg.parse_sitemap(sm, allow, found, limit=cap, timeout=6, retries=0,
                             deadline=deadline)
        except Exception as e:
            print("  sitemap失败 %s: %s" % (sm, e))
        if len(found) >= cap:
            break
    return found


def _start_urls(home, cfg):
    """首页 + 常见下载/支持栏目。很多厂商没有 sitemap，但一定有下载中心。"""
    p = urllib.parse.urlparse(home)
    root = "%s://%s" % (p.scheme or "https", p.netloc) if p.netloc else home.rstrip("/")
    seeds = []
    for u in (cfg.get("start") or []):
        seeds.append(_clean_url(u))
    seeds.append(_clean_url(home))
    for pth in (
        "/download", "/downloads", "/download.html",
        "/support", "/service", "/resources", "/资料下载",
        # 中文站常见栏目（不少站点首页导航直接写“资料下载/服务与支持”）
        "/cn/download", "/cn/downloads", "/zh/download", "/zh-cn/download",
        "/zh-cn/downloads", "/support/download", "/service/download",
        "/download-center", "/downloadcenter", "/literature", "/documentation",
        "/media", "/media-center", "/news/download", "/technical-documentation",
    ):
        seeds.append(root + pth)
    seen, out = set(), []
    for u in seeds:
        if u and u not in seen and cg.host_ok(u, [host_of(home)]):
            seen.add(u)
            out.append(u)
    return out


def _fetch_page(url, timeout, max_bytes=2 * 1024 * 1024):
    """只读取小型文本/HTML 页面；遇到压缩包/安装包/图片等直接按 Content-Type 放弃。"""
    req = urllib.request.Request(url, headers=cg.HDRS)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        ctype = (r.headers.get("Content-Type") or "").lower()
        if "pdf" in ctype:
            return r.status, r.headers, b"", ctype
        if ctype and not any(x in ctype for x in ("text/", "html", "xml", "json", "javascript")):
            return r.status, r.headers, b"", ctype
        return r.status, r.headers, r.read(max_bytes), ctype


def discover_html(start_urls, allow, max_pages=26, max_pdfs=160, deadline=None):
    found, seen, queue = [], set(), [(u, 0) for u in start_urls]
    pages = 0
    while queue and pages < max_pages and len(found) < max_pdfs:
        rem = deadline - time.time() if deadline else 7
        if rem <= 0.8:
            break
        url, depth = queue.pop(0)
        url = _clean_url(url)
        if url in seen or not cg.host_ok(url, allow) or BINARY_EXT.search(urllib.parse.urlparse(url).path):
            continue
        seen.add(url)
        try:
            # 单页超时必须受品牌总预算约束；内容类型/大小也要限制，避免误下几百 MB 安装包。
            st, hdrs, data, ctype = _fetch_page(url, min(6.0, max(1.2, rem)))
        except Exception:
            continue
        if st != 200:
            continue
        if "pdf" in ctype:
            found.append((url, ""))
            continue
        pages += 1
        if not data:
            continue
        try:
            text = data[:4 * 1024 * 1024].decode("utf-8", "ignore")
        except Exception:
            continue

        # 1) 普通 <a href>，同时看链接文本，避免 /support 这种不带 download 的入口漏掉
        for m in re.finditer(r'<a\b[^>]*href=["\']([^"\']+)["\'][^>]*>(.*?)</a>', text, re.I | re.S):
            href, label = m.group(1), re.sub(r"<[^>]+>", " ", m.group(2))
            label = re.sub(r"\s+", " ", label).strip()[:90]
            # 很多下载中心按钮文字只写“下载”，真正标题放在 download/title 属性里。
            tag = m.group(0)
            dm = re.search(r'\bdownload=["\']([^"\']+)["\']', tag, re.I)
            tm = re.search(r'\b(?:title|data-title|aria-label)=["\']([^"\']+)["\']', tag, re.I)
            if dm and dm.group(1).strip():
                label = html_lib.unescape(dm.group(1)).strip()[:90]
            elif (not label or GENERIC_NAME.match(label)) and tm and tm.group(1).strip():
                label = html_lib.unescape(tm.group(1)).strip()[:90]
            full = _clean_url(urllib.parse.urljoin(url, href))
            if not cg.host_ok(full, allow):
                continue
            if cg.is_pdf_url(full):
                found.append((full, label))
            elif depth < 2 and (INCLUDE.search(full) or INCLUDE.search(label)):
                if full not in seen and len(queue) < 160:
                    # 下载中心/资料页优先于普通产品页；很多官网的下载入口
                    # 在首页导航里，但 BFS 会被几十个产品页挤到 18 页之外。
                    if PRIORITY.search(full + " " + label):
                        queue.insert(0, (full, depth + 1))
                    else:
                        queue.append((full, depth + 1))

        # 2) iframe / embed / object，很多下载中心把 PDF 放在预览器里
        for m in re.finditer(r'<(?:iframe|embed|object)\b[^>]*(?:src|data)=["\']([^"\']+)["\']', text, re.I):
            full = _clean_url(urllib.parse.urljoin(url, m.group(1)))
            if cg.host_ok(full, allow) and cg.is_pdf_url(full):
                found.append((full, ""))

        # 3) JS 字符串/JSON 里的 PDF 地址（不需要执行 JS）
        for m in PDF_IN_TEXT.finditer(text):
            full = _clean_url(urllib.parse.urljoin(url, m.group(1)))
            if cg.host_ok(full, allow) and cg.is_pdf_url(full):
                found.append((full, ""))

        # 4) 下一页/分页链接
        if depth < 2:
            for m in re.finditer(r'<a\b[^>]*href=["\']([^"\']+)["\'][^>]*>\s*(?:下一页|下页|Next|›|»|>)\s*</a>', text, re.I):
                full = _clean_url(urllib.parse.urljoin(url, m.group(1)))
                if cg.host_ok(full, allow) and full not in seen and len(queue) < 160:
                    queue.append((full, depth + 1))
        time.sleep(0.25)

    uniq, seen_pdf = [], set()
    for u, n in found:
        if u not in seen_pdf:
            seen_pdf.add(u)
            uniq.append((u, n))
    print("  HTML浏览 %d 页，命中 %d 个PDF链接" % (pages, len(uniq)))
    return uniq


def bing_pdf_urls(home, brand, allow, cap=35, deadline=None):
    """Bing site: 兜底。只保留品牌官网域名下的 PDF。"""
    host = host_of(home)
    queries = ['site:%s filetype:pdf' % host]
    if brand:
        queries.append('"%s" 说明书 filetype:pdf' % brand)
    found = []
    for q in queries:
        if deadline and time.time() > deadline:
            break
        try:
            url = "https://www.bing.com/search?q=%s&count=30" % urllib.parse.quote(q)
            req = urllib.request.Request(url, headers={
                "User-Agent": UA,
                "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
            })
            with urllib.request.urlopen(req, timeout=12) as r:
                page = r.read().decode("utf-8", "ignore")
        except Exception as e:
            print("  Bing兜底失败 %s: %s" % (q, e))
            continue
        for m in re.finditer(r'https?://[^"\'\s<>]+?\.pdf(?:\?[^"\'\s<>]*)?', page, re.I):
            u = _clean_url(m.group(0))
            if cg.host_ok(u, allow) and u not in found:
                found.append((u, ""))
            if len(found) >= cap:
                break
        # Bing 有时把真实地址包在 ?u=a1<base64> 里，和 crawler_web_pdf 同样解码。
        for enc in re.findall(r"[?&]u=a1([A-Za-z0-9_\-]+)", page):
            try:
                raw = base64.urlsafe_b64decode(enc + "=" * (-len(enc) % 4)).decode("utf-8", "ignore")
            except Exception:
                continue
            if ".pdf" not in raw.lower():
                continue
            u = _clean_url(raw)
            if cg.host_ok(u, allow) and u not in found:
                found.append((u, ""))
            if len(found) >= cap:
                break
        time.sleep(1.0)
    print("  Bing兜底命中 %d 个PDF链接" % len(found))
    return found


def playwright_pdf_urls(start_urls, allow, deadline=None, max_pages=2):
    """JS 渲染兜底：下载中心用 AJAX 拉列表时，静态 HTML 看不到 PDF。

    只在静态发现不到 5 个链接时调用，最多渲染 2 个入口页，避免拖慢整轮。
    """
    try:
        from playwright.sync_api import sync_playwright
        from pw_util import chromium_path
    except Exception:
        return []
    found = []
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True, executable_path=chromium_path(),
                                        args=["--no-sandbox"])
            page = browser.new_page(user_agent=UA)
            page.set_default_timeout(16000)
            for url in start_urls[:max_pages]:
                if deadline and time.time() > deadline:
                    break
                try:
                    page.goto(url, wait_until="domcontentloaded", timeout=16000)
                    page.wait_for_timeout(1800)
                    text = page.content()
                except Exception as e:
                    print("  Playwright失败 %s: %s" % (url, str(e)[:120]))
                    continue
                for m in re.finditer(r'<a\b[^>]*href=["\']([^"\']+)["\'][^>]*>(.*?)</a>', text, re.I | re.S):
                    label = re.sub(r"<[^>]+>", " ", m.group(2))
                    full = _clean_url(urllib.parse.urljoin(url, m.group(1)))
                    if cg.host_ok(full, allow) and cg.is_pdf_url(full):
                        found.append((full, re.sub(r"\s+", " ", label).strip()[:90]))
                for m in re.finditer(r'<(?:iframe|embed|object)\b[^>]*(?:src|data)=["\']([^"\']+)["\']', text, re.I):
                    full = _clean_url(urllib.parse.urljoin(url, m.group(1)))
                    if cg.host_ok(full, allow) and cg.is_pdf_url(full):
                        found.append((full, ""))
                for m in PDF_IN_TEXT.finditer(text):
                    full = _clean_url(urllib.parse.urljoin(url, m.group(1)))
                    if cg.host_ok(full, allow) and cg.is_pdf_url(full):
                        found.append((full, ""))
            browser.close()
    except Exception as e:
        print("  Playwright兜底失败: %s" % str(e)[:160])
    # 去重
    out, seen = [], set()
    for u, a in found:
        if u not in seen:
            seen.add(u)
            out.append((u, a))
    print("  Playwright兜底命中 %d 个PDF链接" % len(out))
    return out


def validate(found, brand, src, typ, home, cap=50, deadline=None):
    picked, seen = [], set()
    todo = []
    for url, anchor in found:
        url = _clean_url(url)
        if url in seen:
            continue
        seen.add(url)
        if CERT.search(url + " " + (anchor or "")) or cg.looks_cert(url, anchor):
            continue
        if JUNK.search(urllib.parse.unquote(url) + " " + (anchor or "")):
            continue
        todo.append((url, anchor))
        if len(todo) >= min(60, cap * 2):
            break
    if deadline and time.time() > deadline:
        return []
    if not todo:
        return picked
    # 命中 cap 或预算耗尽后立刻停止，不要把所有 HEAD 请求都等完；
    # 否则明明前几个链接已经校验通过，也会白等几十秒把单品牌预算耗光。
    ex = ThreadPoolExecutor(max_workers=12)
    futs = {}
    try:
        for u, a in todo:
            left = deadline - time.time() if deadline else 6
            if left <= 0.5:
                break
            futs[ex.submit(cg.head_pdf, u, home, min(6.0, max(1.5, left)))] = (u, a)
        wait_timeout = max(0.5, deadline - time.time()) if deadline else None
        try:
            for fu in as_completed(futs, timeout=wait_timeout):
                u, a = futs[fu]
                try:
                    ok, size = fu.result()
                except Exception:
                    ok, size = False, 0
                if not ok:
                    continue
                name = cg.clean_name(u, a)
                # 下载中心常用“画册样本/产品资料”当锚文本，改用文件名里的型号/主题。
                if GENERIC_NAME.match(name or ""):
                    fn = urllib.parse.unquote(urllib.parse.urlparse(u).path.split("/")[-1])
                    fn = re.sub(r"\.pdf$", "", fn, flags=re.I)
                    fn = re.sub(r"[-_]+", " ", fn).strip()
                    if len(fn) >= 4:
                        name = fn[:90]
                if len(name) <= 32 and not re.search(r"[\u4e00-\u9fa5]", name):
                    name = "%s %s 产品资料" % (brand, name)
                picked.append({"name": name, "url": u, "pages": 0, "type": typ,
                               "size": size, "brand": brand, "src": src})
                if len(picked) >= cap:
                    break
        except TimeoutError:
            pass
    finally:
        ex.shutdown(wait=False, cancel_futures=True)
    return picked


def crawl_one(cfg, budget=55):
    key, brand, home = cfg["key"], cfg["brand"], cfg["home"]
    allow = list(cfg.get("allow") or [])
    h = host_of(home)
    for x in (h, h[4:] if h.startswith("www.") else ""):
        if x and x not in allow:
            allow.append(x)
    typ = cfg.get("type", "产品手册")
    t0 = time.time()
    print("【%s】%s" % (brand, home))

    deadline = t0 + budget
    # 给 PDF 校验固定留出至少 20 秒；否则慢站点会让“已发现 40 多个 PDF”
    # 在预算耗尽后被直接丢弃，表现为候选总是空结果。
    sitemap_deadline = min(deadline, t0 + budget * 0.4)
    found = discover_sitemap(home, allow, deadline=sitemap_deadline)
    html_deadline = min(deadline - 20, t0 + budget * 0.68)
    if len(found) < 5 and time.time() < html_deadline:
        found += discover_html(_start_urls(home, cfg), allow, deadline=html_deadline)
    # 静态页没有结果时才走 JS 渲染/搜索兜底；两者都偏慢，剩余预算不足就跳过，
    # 不能挤掉 PDF 校验时间。
    if len(found) < 5 and deadline - time.time() > 40:
        found += playwright_pdf_urls(_start_urls(home, cfg), allow, deadline=deadline)
    if len(found) < 5 and deadline - time.time() > 32:
        found += bing_pdf_urls(home, brand, allow, deadline=deadline)

    # URL 去重
    uniq, seen = [], set()
    for u, a in found:
        u = _clean_url(u)
        if u and u not in seen:
            seen.add(u)
            uniq.append((u, a))

    left = max(0, int(deadline - time.time()))
    if left <= 0:
        picked = []
    else:
        picked = validate(uniq[:140], brand, cfg.get("src") or host_of(home), typ, home,
                          cap=min(30, max(3, left // 3)), deadline=deadline)
    manifest_path = key + "_manifest.json"
    old = load_json(manifest_path, [])
    if not isinstance(old, list):
        old = []
    old_urls = {_clean_url(_entry_url(x)) for x in old if isinstance(x, dict)}
    new = [x for x in picked if _clean_url(x["url"]) not in old_urls]
    if new:
        save_json(manifest_path, old + new)
    # 即使这次没有新增，只要校验通过或已有清单，就保证品牌元数据存在，
    # 否则 build_docs 不会把这个品牌并入站点。
    if new or picked or old:
        with META_LOCK:
            meta = load_json(META_FILE, {})
            meta[key] = {"b": brand, "page": home, "ty_default": typ}
            save_json(META_FILE, meta)
    print("  校验通过 %d，新增 %d，累计 %d" % (len(picked), len(new), len(old) + len(new)))
    return len(picked), len(new), len(found)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=18)
    ap.add_argument("--budget", type=int, default=660, help="本轮总预算秒")
    ap.add_argument("--per-brand", type=int, default=65, help="单个品牌预算秒")
    ap.add_argument("--workers", type=int, default=3, help="并发品牌数")
    ap.add_argument("--force", action="store_true", help="忽略冷却时间")
    ap.add_argument("--only", default="", help="只处理指定 key（逗号分隔），用于手动验证单个候选")
    a = ap.parse_args()

    # 先刷新“低覆盖老品牌”候选池（从 build_docs 品牌表生成）
    try:
        import subprocess
        subprocess.run([sys.executable, "gen_auto_candidates.py"], timeout=30, check=False)
    except Exception as e:
        print("刷新扩充候选池失败:", e)

    # 新品牌来源：人工名单 + 高质量种子 + 自动发现官网队列；最后补低覆盖老品牌。
    # 自动发现的新官网进入 pending 后，下一轮优先处理，不再被固定 70 个名单卡住。
    base = load_json(CAND_FILE, [])
    seed = load_json(SEED_FILE, [])
    pending = load_json(PENDING_FILE, [])
    extra = load_json(EXTRA_FILE, [])
    fresh = list(base) + list(seed) + list(pending)
    cands = []
    _seen_keys = set()
    _seen_hosts = set()
    for c in fresh + list(extra):
        key = c.get("key")
        if not key or key in _seen_keys:
            continue
        home_host = host_of(c.get("home") or "").lower()
        if home_host.startswith("www."):
            home_host = home_host[4:]
        # 同一官网只保留优先级最高的一条，避免同一站点反复占用轮转名额。
        if home_host and home_host in _seen_hosts:
            continue
        _seen_keys.add(key)
        if home_host:
            _seen_hosts.add(home_host)
        cands.append(c)
    if a.only:
        only = {x.strip() for x in a.only.split(",") if x.strip()}
        cands = [c for c in cands if c.get("key") in only or c.get("brand") in only]

    base_keys = {c.get("key") for c in fresh if c.get("key")}
    state = load_json(STATE_FILE, {})
    now = time.time()
    due = []
    for c in cands:
        st = state.get(c["key"], {})
        last = st.get("ts", 0)
        fails = int(st.get("fails", 0) or 0)
        dead = 1 if fails >= 2 else 0
        if dead:
            # 连续两轮没有可访问 PDF 的站点降权，7 天后再低频尝试
            cool = 7 * 86400
        elif st.get("status") == "empty":
            # 空结果多来自单品牌时间不足或站点临时拦截，2 天即可重试。
            cool = 2 * 86400
        elif st.get("status") == "error":
            cool = 1 * 86400
        else:
            # 成功入库后 2 天复查一次，兼顾增量更新与候选池轮转速度
            cool = 2 * 86400
        if a.force or now - last > cool:
            # 新品牌候选（种子官网/新发现官网）优先于低覆盖老品牌扩充池；死站排最后。
            due.append((dead, 0 if c["key"] in base_keys else 1, last, c))
    due.sort(key=lambda x: (x[0], x[1], x[2]))
    todo = [x[3] for x in due[:a.limit]]

    workers = max(1, int(a.workers))
    print("候选 %d 个，本轮处理 %d 个（并发 %d）：%s" % (
        len(cands), len(todo), workers, "、".join(c["brand"] for c in todo)))
    total_new = total_found = 0
    t_all = time.time()
    deadline_all = t_all + a.budget
    pending = list(todo)

    def run_one(c, budget):
        prev_fails = int(state.get(c["key"], {}).get("fails", 0) or 0)
        st = {"ts": now, "status": "empty", "found": 0, "added": 0, "time": now_str()}
        try:
            found, added, raw = crawl_one(c, budget=budget)
            st.update({"found": found, "added": added,
                       "status": "ok" if added else ("partial" if found else "empty")})
        except Exception as e:
            st["status"] = "error"
            st["error"] = str(e)[:200]
            print("  【%s】异常：%s" % (c["brand"], str(e)[:160]), flush=True)
        st["fails"] = 0 if st.get("found", 0) else prev_fails + 1
        return st

    running = {}
    with ThreadPoolExecutor(max_workers=workers) as ex:
        while pending or running:
            while pending and len(running) < workers and time.time() < deadline_all - 12:
                c = pending.pop(0)
                budget = max(15, min(a.per_brand, int(deadline_all - time.time())))
                running[ex.submit(run_one, c, budget)] = c
            if not running:
                break
            done, _ = wait(list(running), return_when=FIRST_COMPLETED)
            for fut in done:
                c = running.pop(fut)
                try:
                    st = fut.result()
                except Exception as e:
                    prev_fails = int(state.get(c["key"], {}).get("fails", 0) or 0)
                    st = {"ts": now, "status": "error", "found": 0, "added": 0,
                          "time": now_str(), "error": str(e)[:200], "fails": prev_fails + 1}
                state[c["key"]] = st
                save_json(STATE_FILE, state)
                total_found += st.get("found", 0)
                total_new += st.get("added", 0)
                print("  【%s】状态=%s，校验通过=%d，新增=%d" % (
                    c["brand"], st.get("status"), st.get("found", 0), st.get("added", 0)), flush=True)
    if pending:
        print("本轮预算用尽，剩余 %d 个品牌下轮继续" % len(pending))

    print("=" * 50)
    print("自动发现完成：新增可访问 %d 份，发现候选 %d 个，耗时 %.0fs" % (
        total_new, total_found, time.time() - t_all))
    print("AUTO_NEW=%d" % total_new)


if __name__ == "__main__":
    main()
