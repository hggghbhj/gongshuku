#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""生成站内统计快照，统一首页与 /api/status 的口径。

首页的“可在线预览”是按 DOCS 里每条记录的 pdf 字段实时计算的；
/api/status 之前拿 stats.total（自动采集库）冒充 total_preview，导致
首页显示 20,526、状态接口显示 17,723。这里直接按同一规则扫描分片，
生成 dist/data/site_stats.json，供状态接口读取。
"""
import glob
import json
import os
import re
import time

ROOT = os.path.dirname(os.path.abspath(__file__))
DIST = os.path.normpath(os.path.join(ROOT, "..", "dist"))
DATA = os.path.join(DIST, "data")


def load_docs():
    docs = []
    for path in sorted(glob.glob(os.path.join(DATA, "docs-*.js"))):
        try:
            text = open(path, encoding="utf-8").read()
        except Exception:
            continue
        left = text.find("[")
        right = text.rfind("]")
        if left < 0 or right <= left:
            continue
        try:
            part = json.loads(text[left:right + 1])
        except Exception as e:
            print("跳过无法解析的分片:", os.path.basename(path), e)
            continue
        if isinstance(part, list):
            docs.extend(part)
    return docs


def main():
    docs = load_docs()
    bad = {}
    bp = os.path.join(DATA, "bad_links.json")
    if os.path.exists(bp):
        try:
            bad = json.load(open(bp, encoding="utf-8"))
        except Exception:
            bad = {}
    if not isinstance(bad, dict):
        bad = {}

    preview = 0
    seen = set()
    for d in docs:
        url = str(d.get("pdf") or "")
        if not url:
            continue
        # 与前端 canPreviewUrl 保持同一规则
        if not (url.startswith("/pdfs/") or re.search(r"\.pdf(\?|#|$)", url, re.I)):
            continue
        if url in bad:
            continue
        preview += 1
        seen.add(url)

    out = {
        "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "total": len(docs),
        "total_preview": preview,
        "unique_preview": len(seen),
        "bad_urls": len(bad),
    }
    os.makedirs(DATA, exist_ok=True)
    with open(os.path.join(DATA, "site_stats.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False)
    print("site_stats:", out)


if __name__ == "__main__":
    main()
