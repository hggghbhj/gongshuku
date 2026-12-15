#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""扫描各品牌 manifest，建立「原始外链 -> 站内 PDF 路径」映射。

只收录真实存在、大小合理、文件头是 %PDF 的文件，避免把下载失败的空壳当成镜像。
输出 crawl/local_mirror.json，供 build_docs.py 在入库时替换成站内地址。
"""
import glob
import json
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "crawl", "local_mirror.json")
MIN_SIZE = 2000
# 单份上限 1MB：超过的仍走外链，控制部署体积与上传耗时
MAX_SIZE = 1024 * 1024


def norm(f):
    f = f.replace("\\", "/")
    for pre in ("dist/", "./"):
        if f.startswith(pre):
            f = f[len(pre):]
    if not f.startswith("pdfs/"):
        f = "pdfs/" + f.lstrip("/")
    return f


def main():
    mirror = {}
    for fp in glob.glob(os.path.join(ROOT, "crawl", "*_manifest.json")) + \
            glob.glob(os.path.join(ROOT, "crawl", "*_manifest.json.bak")):
        if fp.endswith(".bak"):
            continue
        try:
            data = json.load(open(fp, encoding="utf-8"))
        except Exception:
            continue
        if not isinstance(data, list):
            continue
        for x in data:
            u = (x.get("url") or x.get("u") or "").strip()
            f = x.get("file") or ""
            if not u or not f or not u.lower().startswith("http"):
                continue
            nf = norm(f)
            p = os.path.join(ROOT, "dist", nf)
            if not os.path.isfile(p):
                continue
            size = os.path.getsize(p)
            if size < MIN_SIZE or size > MAX_SIZE:
                continue
            try:
                with open(p, "rb") as fh:
                    if fh.read(4) != b"%PDF":
                        continue
            except Exception:
                continue
            mirror[u] = nf

    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(mirror, f, ensure_ascii=False, separators=(",", ":"))
    files = set(mirror.values())
    total = sum(os.path.getsize(os.path.join(ROOT, "dist", p)) for p in files)
    print(f"镜像映射 {len(mirror)} 条 / {len(files)} 个文件 / {total/1e9:.2f} GB")


if __name__ == "__main__":
    main()