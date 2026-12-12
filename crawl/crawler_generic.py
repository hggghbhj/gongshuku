#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""通用说明书采集器（配置驱动）
支持两种发现方式：
  sitemap —— 递归读取 sitemap / sitemapindex（含 .gz），筛出 PDF 链接，适合有公开资料库的官网；
  html    —— 从下载中心/资料页出发做小范围广度遍历，收集 <a href> 里的 PDF。
特性：robots.txt 合规、限速、只收 PDF（HEAD 校验 content-type）、过滤证书/模板、增量合并 manifest。
用法：python3 crawler_generic.py --site mornsun [--limit 30]
"""
import argparse, gzip, io, json, os, re, sys, time, urllib.parse, urllib.request, urllib.robotparser
import xml.etree.ElementTree as ET

BASE = os.path.dirname(os.path.abspath(__file__))
CONFIG = os.path.join(BASE, "sites.json")
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
HDRS = {"User-Agent": UA, "Accept": "text/html,application/xml,application/pdf,*/*;q=0.8", "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8"}
SKIP_WORDS = ("证书", "认证", "certificate", "certif", "rohs", "reach", "ul.pdf", "cb.pdf", "ce.pdf", "iso", "fcc", "专利", "patent")
JUNK_TITLE = re.compile(r"^(下载|点击下载|pdf|download|更多|详情|查看)$", re.I)

_robots = {}
def robots_ok(url):
    try:
        p = urllib.parse.urlparse(url); host = p.scheme + "://" + p.netloc
        if host not in _robots:
            rp = urllib.robotparser.RobotFileParser(); rp.set_url(host + "/robots.txt")
            try: rp.read()
            except Exception: rp = None
            _robots[host] = rp
        rp = _robots[host]
        return True if rp is None else rp.can_fetch(UA, url)
    except Exception:
        return True

def fetch(url, timeout=25, retries=2):
    last = None
    for i in range(retries + 1):
        try:
            req = urllib.request.Request(url, headers=HDRS)
            with urllib.request.urlopen(req, timeout=timeout) as r:
                data = r.read()
                if (r.headers.get("Content-Encoding") or "").lower() == "gzip" or url.endswith(".gz"):
                    try: data = gzip.decompress(data)
                    except Exception: pass
                return r.status, r.headers, data
        except Exception as e:
            last = e; time.sleep(1.2 * (i + 1))
    return 0, {}, b""

def is_pdf_url(u):
    p = urllib.parse.urlparse(u).path.lower()
    return p.endswith(".pdf") or "/pdf/" in p or "/pdfs/" in p

def clean_name(u, anchor=""):
    name = re.sub(r"\s+", " ", (anchor or "")).strip()
    if len(name) < 3 or JUNK_TITLE.match(name):
        fn = urllib.parse.unquote(urllib.parse.urlparse(u).path.split("/")[-1])
        name = re.sub(r"\.pdf$", "", fn, flags=re.I).replace("_", " ").replace("-", " ").strip()
    return name[:90]

def looks_cert(u, name):
    s = (u + " " + name).lower()
    return any(w in s for w in SKIP_WORDS) or "xxxx" in s

def parse_sitemap(url, allow, out, depth=0, seen=None, limit=10000,
                  timeout=25, retries=2, deadline=None):
    seen = seen or set()
    if url in seen or len(out) >= limit or depth > 2:
        return
    if deadline and time.time() > deadline:
        return
    seen.add(url)
    st, hdrs, data = fetch(url, timeout=timeout, retries=retries)
    if st != 200 or not data: return
    try: root = ET.fromstring(data)
    except Exception: return
    tag = root.tag.split("}")[-1]
    locs = [e.text.strip() for e in root.iter() if e.tag.split("}")[-1] == "loc" and e.text]
    if tag == "sitemapindex":
        for loc in locs:
            if deadline and time.time() > deadline:
                return
            # 兼容 ?page=N / sitemap.php 这类不以下缀 .xml 结尾的子地图
            if ("sitemap" in loc.lower() or loc.lower().endswith((".xml", ".xml.gz"))) and host_ok(loc, allow):
                parse_sitemap(loc, allow, out, depth + 1, seen, limit,
                              timeout=timeout, retries=retries, deadline=deadline)
        return
    for loc in locs:
        if deadline and time.time() > deadline:
            return
        if is_pdf_url(loc) and host_ok(loc, allow):
            out.append((loc, ""))
            if len(out) >= limit: return

def host_ok(u, allow):
    try:
        h = urllib.parse.urlparse(u).hostname or ""
        return any(h == a or h.endswith("." + a) for a in allow)
    except Exception:
        return False

def crawl_html(site, out, limit):
    start = site.get("start") or []
    allow = site.get("allow") or []
    include = re.compile(site.get("include") or r"download|manual|pdf|资料|下载|手册|样本|document", re.I)
    queue = [(u, 0) for u in start]
    seen = set()
    while queue and len(out) < limit:
        url, depth = queue.pop(0)
        if url in seen: continue
        seen.add(url)
        if not host_ok(url, allow) or not robots_ok(url): continue
        st, hdrs, data = fetch(url)
        if st != 200 or not data: continue
        ctype = (hdrs.get("Content-Type") or "").lower()
        if "pdf" in ctype:
            out.append((url, "")); continue
        try: html = data.decode("utf-8", "ignore")
        except Exception: continue
        for m in re.finditer(r'<a\b[^>]*href=["\']([^"\']+)["\'][^>]*>(.*?)</a>', html, re.I | re.S):
            href, text = m.group(1), re.sub(r"<[^>]+>", "", m.group(2))
            full = urllib.parse.urljoin(url, href)
            if not host_ok(full, allow): continue
            if is_pdf_url(full):
                out.append((full, text.strip()[:90]))
            elif depth < site.get("depth", 2) and include.search(full):
                queue.append((full, depth + 1))
        time.sleep(site.get("delay", 0.6))

def head_pdf(url, referer=None, timeout=20):
    """校验 PDF 可访问。

    很多厂商站（尤其国内 CDN/WAF）会拒绝 HEAD，或者 HEAD 不返回
    Content-Length。原来的实现只要 HEAD 失败就判死，自动发现因此漏掉大量
    明明可以下载的说明书。这里先 HEAD，失败后用 Range GET 读文件头，
    以 ``%PDF-`` 作为最终判据；不会把 HTML 下载页误收成 PDF。
    """
    headers = dict(HDRS)
    if referer:
        headers["Referer"] = referer
    # 1) HEAD：便宜，先试。
    try:
        req = urllib.request.Request(url, headers=headers, method="HEAD")
        with urllib.request.urlopen(req, timeout=timeout) as r:
            ct = (r.headers.get("Content-Type") or "").lower()
            cl = int(r.headers.get("Content-Length") or 0)
            if r.status == 200 and "pdf" in ct:
                return True, cl
    except Exception:
        pass
    # 2) GET 前 1KB：兼容 405/403/无 Content-Length 的源站。
    try:
        headers["Range"] = "bytes=0-1023"
        req = urllib.request.Request(url, headers=headers, method="GET")
        with urllib.request.urlopen(req, timeout=timeout) as r:
            if r.status not in (200, 206):
                return False, 0
            ct = (r.headers.get("Content-Type") or "").lower()
            chunk = r.read(1024)
            if not chunk.startswith(b"%PDF-") and "pdf" not in ct:
                return False, 0
            cr = r.headers.get("Content-Range") or ""
            size = 0
            if "/" in cr:
                try:
                    size = int(cr.rsplit("/", 1)[1])
                except Exception:
                    size = 0
            if not size:
                try:
                    size = int(r.headers.get("Content-Length") or 0)
                except Exception:
                    size = 0
            return True, size
    except Exception:
        return False, 0

def run_site(key, limit=None):
    sites = json.load(open(CONFIG, encoding="utf-8"))
    site = next((s for s in sites if s["key"] == key), None)
    if not site:
        print("未找到站点配置:", key); return 1
    brand, src = site["brand"], site.get("src") or ""
    manifest = os.path.join(BASE, site.get("manifest") or (key + "_manifest.json"))
    old = []
    if os.path.exists(manifest):
        try: old = json.load(open(manifest, encoding="utf-8"))
        except Exception: old = []
    old_urls = {x.get("url") for x in old}
    cap = limit or site.get("max_docs", 300)
    found = []
    if site.get("mode") == "sitemap":
        parse_sitemap(site["sitemap"], site.get("allow") or [], found, limit=cap * 4)
    else:
        crawl_html(site, found, cap * 4)
    # 去重 + 过滤 + 校验
    picked, seen = [], set(old_urls)
    for url, anchor in found:
        if url in seen or looks_cert(url, anchor): continue
        seen.add(url)
        ok, size = head_pdf(url)
        if not ok: continue
        name = clean_name(url, anchor)
        if len(name) <= 32 and not re.search(r"[\u4e00-\u9fa5]", name):
            name = "%s %s 产品规格书" % (brand, name)
        picked.append({"name": name, "url": url, "pages": 0, "type": site.get("type", "产品样本"),
                       "size": size, "brand": brand, "src": src})
        if len(picked) >= cap: break
        time.sleep(site.get("delay", 0.25))
    merged = old + picked
    json.dump(merged, open(manifest, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("%s: 发现 %d，新增 %d，累计 %d -> %s" % (brand, len(found), len(picked), len(merged), os.path.basename(manifest)))
    return 0

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--site", required=True)
    ap.add_argument("--limit", type=int)
    a = ap.parse_args()
    sys.exit(run_site(a.site, a.limit))
