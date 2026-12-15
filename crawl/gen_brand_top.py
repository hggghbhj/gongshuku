#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""生成详情页“同品牌资料”轻量索引：每个品牌最多 30 条，兼顾覆盖率与加载体积。"""
import glob
import json
import os
from collections import defaultdict

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "dist", "data")
OUT = os.path.join(DATA, "brand-top.json")


def load_docs():
    docs = []
    for fp in sorted(glob.glob(os.path.join(DATA, "docs-*.js"))):
        try:
            txt = open(fp, encoding="utf-8").read()
            i, j = txt.find("["), txt.rfind("]")
            if i >= 0 and j > i:
                docs.extend(json.loads(txt[i:j + 1]))
        except Exception as e:
            print("读取失败", fp, e)
    return docs


def main():
    groups = defaultdict(list)
    for d in load_docs():
        b = str(d.get("b") or "").strip()
        if not b or not d.get("pdf"):
            continue
        groups[b].append({
            "t": d.get("t") or "说明书",
            "pdf": d.get("pdf"),
            "ty": d.get("ty") or "",
            "size": d.get("size") or "",
            "d": str(d.get("d") or ""),
        })
    out = {}
    for b, rows in groups.items():
        rows.sort(key=lambda x: (x["d"], x["pdf"]), reverse=True)
        out[b] = rows[:30]
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, separators=(",", ":"))
    print("品牌索引:", len(out), "个品牌,", sum(len(v) for v in out.values()), "条,", os.path.getsize(OUT), "bytes")


if __name__ == "__main__":
    main()
