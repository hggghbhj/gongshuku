#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把 pages_map.json / size_map.json 回填到历史分片 docs-1.js、docs-2.js。

build_docs.py 只重写 docs-3*，历史分片此前永远拿不到补全结果；本脚本只补
缺失字段，不改已有值，也不重排顺序。无变化时不会写文件。
"""
import glob
import json
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DIST = os.path.join(ROOT, "dist")


def load_map(name):
    p = os.path.join(ROOT, "crawl", name)
    try:
        d = json.load(open(p, encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def main():
    pages = load_map("pages_map.json")
    sizes = load_map("size_map.json")
    total = 0
    for fp in sorted(glob.glob(os.path.join(DIST, "data", "docs-[12].js"))):
        s = open(fp, encoding="utf-8").read()
        m = re.search(r"DOCS\s*=\s*DOCS\.concat\((\[.*\])\)\s*;?\s*$", s, re.S)
        if not m:
            print("跳过（格式未识别）：", os.path.basename(fp))
            continue
        docs = json.loads(m.group(1))
        changed = 0
        for d in docs:
            u = str(d.get("pdf") or "").strip()
            if not u:
                continue
            n = pages.get(u)
            if n and not d.get("pages"):
                d["pages"] = n
                changed += 1
            sz = sizes.get(u)
            if sz and not d.get("size"):
                d["size"] = sz
                changed += 1
        if changed:
            prefix = s[:m.start(1)]
            suffix = s[m.end(1):]
            body = json.dumps(docs, ensure_ascii=False, separators=(",", ":"))
            tmp = fp + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                f.write(prefix + body + suffix)
            os.replace(tmp, fp)
            total += changed
            print("%s：回填 %d 处" % (os.path.basename(fp), changed))
        else:
            print("%s：无新增可回填字段" % os.path.basename(fp))
    print("历史分片元数据回填完成，共 %d 处" % total)


if __name__ == "__main__":
    main()
