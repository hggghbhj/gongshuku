# -*- coding: utf-8 -*-
"""给缺少页数的说明书补真实页数。

只处理能直取到 PDF 的链接：先探测 Content-Type/Content-Length，确认是 PDF 且
不超过 --max-mb 才下载完整文件，再用 pypdf 读取页数。探测失败、HTML 下载页、
403/404、超大文件全部跳过，不猜、不编造。结果写入 crawl/pages_map.json。
"""
import argparse
import glob
import io
import json
import os
import random
import re
import urllib.parse
import logging
import time
from concurrent.futures import ThreadPoolExecutor
import meta_fail

logging.getLogger("pypdf").setLevel(logging.ERROR)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DIST = os.path.join(ROOT, "dist")
MAP = os.path.join(ROOT, "crawl", "pages_map.json")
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


def load_json(path, default):
    try:
        data = json.load(open(path, encoding="utf-8"))
        return data if isinstance(data, dict) else default
    except Exception:
        return default


def write_map(data):
    tmp = MAP + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
    os.replace(tmp, MAP)


def parse_total(headers):
    cr = headers.get("content-range") or ""
    m = re.search(r"/(\d+)\s*$", cr)
    if m:
        return int(m.group(1))
    cl = headers.get("content-length") or ""
    return int(cl) if cl.isdigit() else 0


def page_one(url, max_bytes, timeout=(5, 15)):
    """返回 (页数, 原因)。页数=0 表示没拿到。"""
    try:
        import requests
        from pypdf import PdfReader
    except Exception as e:
        return 0, "no_dep"
    headers = {"User-Agent": UA, "Accept": "application/pdf,*/*", "Range": "bytes=0-0"}
    try:
        host = urllib.parse.urlsplit(url).netloc
        if host:
            headers["Referer"] = "https://" + host + "/"
    except Exception:
        pass
    # 先探测类型和总大小，避免把大文件整包拉下来
    try:
        r = requests.get(url, headers=headers, timeout=timeout, stream=True, allow_redirects=True)
        try:
            status = r.status_code
            ct = (r.headers.get("content-type") or "").lower()
            total = parse_total(r.headers)
        finally:
            r.close()
        if status not in (200, 206):
            return 0, "http-%d" % status
        if "pdf" not in ct:
            return 0, "notpdf"
        if total and total > max_bytes:
            return 0, "too-big"
    except Exception as e:
        return 0, type(e).__name__

    # 快路径：只取前 1.5MB 解析页树 /Count（线性化 PDF 的目录通常在文件头），
    # 避免为了一行页数把整本 10MB 手册拉下来。
    try:
        fast_headers = {"User-Agent": UA, "Accept": "application/pdf,*/*",
                        "Referer": headers.get("Referer", ""), "Range": "bytes=0-1572863"}
        r = requests.get(url, headers=fast_headers, timeout=timeout, stream=True, allow_redirects=True)
        try:
            if r.status_code in (200, 206):
                part = bytearray()
                for chunk in r.iter_content(64 * 1024):
                    part.extend(chunk)
                    if len(part) > 1600000:
                        break
                raw = bytes(part)
                if raw.startswith(b"%PDF"):
                    m = re.search(rb"/Type\s*/Pages[^>]{0,300}?/Count\s+(\d+)", raw, re.S)
                    if not m:
                        m = re.search(rb"/Count\s+(\d+)[^>]{0,300}?/Type\s*/Pages", raw, re.S)
                    if m:
                        n = int(m.group(1))
                        if 0 < n < 20000:
                            return n, "range-ok"
        finally:
            r.close()
    except Exception:
        pass

    # 探测通过后下载整包；设置硬上限，防止服务端忽略 Range 或长度不准
    try:
        r = requests.get(url, headers={"User-Agent": UA, "Accept": "application/pdf,*/*",
                                       "Referer": headers.get("Referer", "")},
                         timeout=timeout, stream=True, allow_redirects=True)
        try:
            if r.status_code != 200:
                return 0, "get-%d" % r.status_code
            buf = bytearray()
            for chunk in r.iter_content(64 * 1024):
                if not chunk:
                    continue
                buf.extend(chunk)
                if len(buf) > max_bytes:
                    return 0, "too-big-stream"
            raw = bytes(buf)
        finally:
            r.close()
        if not raw.startswith(b"%PDF"):
            return 0, "notpdf-body"
        pages = len(PdfReader(io.BytesIO(raw), strict=False).pages)
        if 0 < pages < 20000:
            return pages, "ok"
        return 0, "bad-pages"
    except Exception as e:
        return 0, type(e).__name__


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=400, help="本轮最多处理多少条；0=全部")
    ap.add_argument("--workers", type=int, default=16)
    ap.add_argument("--max-mb", type=float, default=12)
    ap.add_argument("--host", default="", help="只处理指定域名的链接（运维定向补全用）")
    args = ap.parse_args()
    max_bytes = int(args.max_mb * 1024 * 1024)

    docs = load_docs()
    pages = load_json(MAP, {})
    bad = set(load_json(BAD, {}).keys())
    failures = meta_fail.load()
    todo, seen = [], set()
    for d in docs:
        u = str(d.get("pdf") or "").strip()
        if not u or u in seen or u in bad:
            continue
        seen.add(u)
        if d.get("pages"):
            continue
        if not re.search(r"\.pdf(?:$|[?#])", u, re.I):
            continue
        if args.host and urllib.parse.urlsplit(u).netloc != args.host:
            continue
        if u in pages:
            continue
        if meta_fail.is_failed(failures, u):
            continue
        todo.append(u)
    random.seed(20261213)
    random.shuffle(todo)
    # 按域名轮转，避免一轮全打在同一家源站
    by_host = {}
    for u in todo:
        by_host.setdefault(urllib.parse.urlsplit(u).netloc, []).append(u)
    ordered = []
    while any(by_host.values()):
        for h in list(by_host):
            if by_host[h]:
                ordered.append(by_host[h].pop(0))
    todo = ordered[:args.limit] if args.limit > 0 else ordered
    print("待补页数 %d 条，已有映射 %d 条，失败缓存 %d 条" % (len(todo), len(pages), len(failures)), flush=True)

    hit = 0
    reasons = {}
    def work(u):
        return u, page_one(u, max_bytes)

    if todo:
        with ThreadPoolExecutor(max_workers=max(1, args.workers)) as ex:
            for i, (u, (n, why)) in enumerate(ex.map(work, todo), 1):
                reasons[why] = reasons.get(why, 0) + 1
                if n:
                    pages[u] = n
                    failures.pop(u, None)
                    hit += 1
                else:
                    meta_fail.record(failures, u, why)
                if i % 25 == 0:
                    write_map(pages)
                    meta_fail.save(failures)
                    print("  进度 %d/%d，命中 %d，%s" % (i, len(todo), hit, reasons), flush=True)
    write_map(pages)
    saved = meta_fail.save(failures)
    print("失败缓存 %d 条（命中失败的链接 7 天内跳过，超时类 2 天后重试）" % len(saved))
    print("写入 %s：%d 条（本轮命中 %d，原因 %s）" % (MAP, len(pages), hit, reasons))


if __name__ == "__main__":
    main()
