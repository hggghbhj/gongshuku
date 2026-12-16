# -*- coding: utf-8 -*-
"""给缺少文件大小的说明书补 Content-Length / Content-Range。

只发 HEAD 或 Range: bytes=0-0，不下载 PDF 正文；确认 Content-Type 含 pdf
后才记录大小，避免把厂家 404 页面的 HTML 长度当成 PDF 大小。
结果写入 crawl/size_map.json，由 build_docs.py 合并进 docs-3 分片。
"""
import argparse
import glob
import json
import os
import random
import re
import urllib.parse
import time
from concurrent.futures import ThreadPoolExecutor
import meta_fail

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DIST = os.path.join(ROOT, "dist")
MAP = os.path.join(ROOT, "crawl", "size_map.json")
BAD = os.path.join(DIST, "data", "bad_links.json")
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124.0 Safari/537.36"


def load_docs():
    docs = []
    for fp in sorted(glob.glob(os.path.join(DIST, "data", "docs-*.js"))):
        s = open(fp, encoding="utf-8").read()
        i, j = s.find("["), s.rfind("]")
        if i < 0 or j <= i:
            continue
        try:
            docs += json.loads(s[i:j + 1])
        except Exception:
            pass
    return docs


def load_map():
    try:
        data = json.load(open(MAP, encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def write_map(data):
    tmp = MAP + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
    os.replace(tmp, MAP)


def parse_size(headers):
    cr = headers.get("content-range") or ""
    m = re.search(r"/(\d+)\s*$", cr)
    if m:
        return int(m.group(1))
    cl = headers.get("content-length") or ""
    if cl.isdigit():
        return int(cl)
    return 0


def size_one(url, timeout=(5, 10)):
    """返回 (bytes, reason)。bytes=0 表示没探到。"""
    try:
        import requests
    except Exception as e:
        return 0, "no_requests"
    headers = {"User-Agent": UA, "Range": "bytes=0-0", "Accept": "application/pdf,*/*"}
    try:
        host = urllib.parse.urlsplit(url).netloc
        if host:
            headers["Referer"] = "https://" + host + "/"
    except Exception:
        pass
    try:
        r = requests.get(url, headers=headers, timeout=timeout, allow_redirects=True, stream=True)
        try:
            ct = (r.headers.get("content-type") or "").lower()
            status = r.status_code
            n = parse_size(r.headers)
        finally:
            r.close()
        if status not in (200, 206):
            return 0, "http-%d" % status
        if "pdf" not in ct:
            return 0, "notpdf"
        if 1024 < n < 2 * 1024 * 1024 * 1024:
            return n, "pdf"
        return 0, "unknown-length"
    except Exception as e:
        return 0, type(e).__name__


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=300, help="本轮最多探测多少条；0=全部")
    ap.add_argument("--workers", type=int, default=24)
    ap.add_argument("--refresh", action="store_true", help="忽略已有映射重新探测")
    ap.add_argument("--host", default="", help="只处理指定域名的链接（运维定向补全用）")
    args = ap.parse_args()

    docs = load_docs()
    sizes = load_map()
    bad = set()
    try:
        bad = set(json.load(open(BAD, encoding="utf-8")).keys())
    except Exception:
        pass

    failures = meta_fail.load()
    todo, seen = [], set()
    for d in docs:
        u = str(d.get("pdf") or "").strip()
        if not u or u in seen or u in bad:
            continue
        seen.add(u)
        if d.get("size") and not args.refresh:
            continue
        if not re.search(r"\.pdf(?:$|[?#])", u, re.I):
            continue
        if args.host and urllib.parse.urlsplit(u).netloc != args.host:
            continue
        if u in sizes and not args.refresh:
            continue
        if not args.refresh and meta_fail.is_failed(failures, u):
            continue
        todo.append(u)
    # 分片按品牌排序，前几百条常集中在同一个站点；随机化后小批量也能覆盖不同源站。
    random.seed(20261213)
    random.shuffle(todo)
    if args.limit > 0:
        todo = todo[:args.limit]
    print("待补大小 %d 条，已有映射 %d 条，失败缓存 %d 条" % (len(todo), len(sizes), len(failures)), flush=True)

    hit = 0

    def work(u):
        return u, size_one(u)

    if todo:
        with ThreadPoolExecutor(max_workers=max(1, args.workers)) as ex:
            for i, (u, (n, why)) in enumerate(ex.map(work, todo), 1):
                if n:
                    sizes[u] = n
                    failures.pop(u, None)
                    hit += 1
                else:
                    meta_fail.record(failures, u, why)
                if i % 200 == 0:
                    write_map(sizes)
                    meta_fail.save(failures)
                    print("  进度 %d/%d，命中 %d" % (i, len(todo), hit), flush=True)
    write_map(sizes)
    saved = meta_fail.save(failures)
    print("失败缓存 %d 条" % len(saved))
    print("写入 %s：%d 条（本轮命中 %d）" % (MAP, len(sizes), hit))


if __name__ == "__main__":
    main()
