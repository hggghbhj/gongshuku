#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""品牌自动发现采集器（无人值守轮转）
读取 auto_brands.json 里的候选品牌官网，自动判断资料入口：
  1. robots.txt / 常见路径里的 sitemap，递归找 PDF；
  2. 首页与下载/资料/支持栏目做小范围 BFS，抓 PDF 链接；
  3. HEAD 校验后写入 <key>_manifest.json，并登记 auto_brands_meta.json 供建站使用。
每轮只处理最久未尝试的 N 个品牌，失败也记录时间，避免死磕同一家。
用法：python3 crawler_auto_brand.py --limit 6 [--budget 420]
"""
import argparse, json, os, re, sys, time, urllib.parse
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone, timedelta

import crawler_generic as cg

BASE = os.path.dirname(os.path.abspath(__file__))
os.chdir(BASE)
CAND_FILE = "auto_brands.json"
STATE_FILE = "auto_brand_state.json"
META_FILE = "auto_brands_meta.json"
BJ = timezone(timedelta(hours=8))

INCLUDE = re.compile(r"download|manual|pdf|资料|下载|手册|样本|document|support|service|library|resource", re.I)
CERT = re.compile(r"证书|认证|certif|rohs|reach|iso|ul\b|cb\b|专利|patent", re.I)


def now_str():
    return datetime.now(BJ).strftime("%Y-%m-%d %H:%M:%S")


def load_json(path, default):
    try:
        return json.load(open(path, encoding="utf-8"))
    except Exception:
        return default


def host_of(u):
    return urllib.parse.urlparse(u).hostname or ""


def sitemap_candidates(home, allow):
    urls = []
    # robots.txt 里声明的 sitemap 最可靠
    try:
        st, hdrs, data = cg.fetch(home.rstrip("/") + "/robots.txt", timeout=10, retries=1)
        if st == 200 and data:
            for line in data.decode("utf-8", "ignore").splitlines():
                if line.lower().startswith("sitemap:"):
                    urls.append(line.split(":", 1)[1].strip())
    except Exception:
        pass
    root = home.rstrip("/")
    for p in ("/sitemap.xml", "/sitemap_index.xml", "/sitemap.xml.gz", "/sitemap-index.xml"):
        urls.append(root + p)
    seen, out = set(), []
    for u in urls:
        if u not in seen:
            seen.add(u)
            out.append(u)
    return out[:8]


def discover_sitemap(home, allow, cap=220):
    found = []
    for sm in sitemap_candidates(home, allow):
        try:
            cg.parse_sitemap(sm, allow, found, limit=cap)
        except Exception as e:
            print("  sitemap失败 %s: %s" % (sm, e))
        if len(found) >= cap:
            break
    return found


def discover_html(start_urls, allow, max_pages=22, max_pdfs=120):
    found, seen, queue = [], set(), [(u, 0) for u in start_urls]
    pages = 0
    while queue and pages < max_pages and len(found) < max_pdfs:
        url, depth = queue.pop(0)
        if url in seen or not cg.host_ok(url, allow):
            continue
        seen.add(url)
        pages += 1
        try:
            st, hdrs, data = cg.fetch(url, timeout=12, retries=1)
        except Exception:
            continue
        if st != 200 or not data:
            continue
        ctype = (hdrs.get("Content-Type") or "").lower()
        if "pdf" in ctype:
            found.append((url, ""))
            continue
        try:
            html = data.decode("utf-8", "ignore")
        except Exception:
            continue
        for m in re.finditer(r'<a\b[^>]*href=["\']([^"\']+)["\'][^>]*>(.*?)</a>', html, re.I | re.S):
            href, text = m.group(1), re.sub(r"<[^>]+>", " ", m.group(2))
            full = urllib.parse.urljoin(url, href)
            if not cg.host_ok(full, allow):
                continue
            if cg.is_pdf_url(full):
                found.append((full, text.strip()[:90]))
            elif depth < 2 and INCLUDE.search(full):
                if full not in seen and len(queue) < 120:
                    queue.append((full, depth + 1))
        time.sleep(0.35)
    print("  HTML浏览 %d 页，命中 %d 个PDF链接" % (pages, len(found)))
    return found


def validate(found, brand, src, typ, cap=50):
    picked, seen = [], set()
    todo = []
    for url, anchor in found:
        if url in seen:
            continue
        seen.add(url)
        if CERT.search(url + " " + (anchor or "")) or cg.looks_cert(url, anchor):
            continue
        todo.append((url, anchor))
        if len(todo) >= cap * 2:
            break
    with ThreadPoolExecutor(max_workers=8) as ex:
        futs = {ex.submit(cg.head_pdf, u): (u, a) for u, a in todo}
        for fu in as_completed(futs):
            u, a = futs[fu]
            try:
                ok, size = fu.result()
            except Exception:
                ok, size = False, 0
            if not ok:
                continue
            name = cg.clean_name(u, a)
            if len(name) <= 32 and not re.search(r"[\u4e00-\u9fa5]", name):
                name = "%s %s 产品资料" % (brand, name)
            picked.append({"name": name, "url": u, "pages": 0, "type": typ,
                           "size": size, "brand": brand, "src": src})
            if len(picked) >= cap:
                break
    return picked


def crawl_one(cfg, budget=75):
    key, brand, home = cfg["key"], cfg["brand"], cfg["home"]
    allow = cfg.get("allow") or [host_of(home)]
    typ = cfg.get("type", "产品手册")
    t0 = time.time()
    print("【%s】%s" % (brand, home))
    found = discover_sitemap(home, allow)
    if len(found) < 5 and time.time() - t0 < budget:
        start = cfg.get("start") or [home]
        found += discover_html(start, allow)
    # URL 去重
    uniq, seen = [], set()
    for u, a in found:
        if u not in seen:
            seen.add(u)
            uniq.append((u, a))
    left = max(10, int(budget - (time.time() - t0)))
    picked = validate(uniq[:120], brand, cfg.get("src") or host_of(home), typ,
                      cap=min(50, max(5, left // 2)))
    manifest_path = key + "_manifest.json"
    old = load_json(manifest_path, [])
    old_urls = {x.get("url") for x in old if isinstance(x, dict)}
    new = [x for x in picked if x["url"] not in old_urls]
    if new:
        json.dump(old + new, open(manifest_path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        meta = load_json(META_FILE, {})
        meta[key] = {"b": brand, "page": home, "ty_default": typ}
        json.dump(meta, open(META_FILE, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("  校验通过 %d，新增 %d，累计 %d" % (len(picked), len(new), len(old) + len(new)))
    return len(picked), len(new), len(found)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=6)
    ap.add_argument("--budget", type=int, default=420, help="本轮总预算秒")
    ap.add_argument("--force", action="store_true", help="忽略冷却时间")
    a = ap.parse_args()

    # 先刷新“低覆盖老品牌”候选池（从 build_docs 品牌表生成）
    try:
        import subprocess
        subprocess.run([sys.executable, "gen_auto_candidates.py"], timeout=30, check=False)
    except Exception as e:
        print("刷新扩充候选池失败:", e)
    # 低覆盖老品牌优先补资料，再轮到全新品牌
    cands = load_json("auto_brands_extra.json", []) + load_json(CAND_FILE, [])
    _seen = set()
    cands = [c for c in cands if not (c["key"] in _seen or _seen.add(c["key"]))]
    state = load_json(STATE_FILE, {})
    now = time.time()
    due = []
    for c in cands:
        last = state.get(c["key"], {}).get("ts", 0)
        # 3 天冷却；失败的品牌 7 天后再试
        cool = 7 * 86400 if state.get(c["key"], {}).get("status") == "empty" else 3 * 86400
        if a.force or now - last > cool:
            due.append((last, c))
    due.sort(key=lambda x: x[0])
    todo = [c for _, c in due[:a.limit]]

    print("候选 %d 个，本轮处理 %d 个：%s" % (len(cands), len(todo), "、".join(c["brand"] for c in todo)))
    total_new = total_found = 0
    t_all = time.time()
    for c in todo:
        if time.time() - t_all > a.budget:
            print("本轮预算用尽，剩余品牌下轮继续")
            break
        st = {"ts": now, "status": "empty", "found": 0, "added": 0, "time": now_str()}
        try:
            found, added, raw = crawl_one(c)
            total_found += found
            total_new += added
            st.update({"found": found, "added": added,
                       "status": "ok" if added else ("partial" if found else "empty")})
        except Exception as e:
            st["error"] = str(e)[:200]
            print("  异常：%s" % e)
        state[c["key"]] = st
        json.dump(state, open(STATE_FILE, "w", encoding="utf-8"), ensure_ascii=False, indent=1)

    print("=" * 50)
    print("自动发现完成：新增可访问 %d 份，发现候选 %d 个" % (total_new, total_found))
    print("AUTO_NEW=%d" % total_new)


if __name__ == "__main__":
    main()
