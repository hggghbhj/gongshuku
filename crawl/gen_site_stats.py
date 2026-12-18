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
import sys
import time

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT)
from classify_links import reason_str, classify_reason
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

    hard = need_login = restricted = 0
    for u, v in bad.items():
        b = str(v.get("b") or "") if isinstance(v, dict) else ""
        r = classify_reason(u, reason_str(v), b)
        if r == "need-login":
            need_login += 1
        elif r == "waf-blocked":
            restricted += 1
        else:
            hard += 1

    out = {
        "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "total": len(docs),
        "total_preview": preview,
        "unique_preview": len(seen),
        # bad_urls 保持“所有异常链接”总数；broken_urls 只算真死链（404/410/非 PDF）
        "bad_urls": len(bad),
        "broken_urls": hard,
        "need_login": need_login,
        "restricted": restricted,
    }
    os.makedirs(DATA, exist_ok=True)
    with open(os.path.join(DATA, "site_stats.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False)
    # 同步 stats.json 的全站总数，避免 health-check/过滤噪声后 total_all 与首页口径不一致
    try:
        sp = os.path.join(DATA, "stats.json")
        if os.path.exists(sp):
            st = json.load(open(sp, encoding="utf-8"))
            st["total_all"] = len(docs)
            st["brand_count"] = len({str(d.get("b") or "").strip() for d in docs if str(d.get("b") or "").strip()})
            json.dump(st, open(sp, "w", encoding="utf-8"), ensure_ascii=False)
    except Exception as e:
        print("同步 stats.total_all 失败:", e)
    print("site_stats:", out)


if __name__ == "__main__":
    main()
