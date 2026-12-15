#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""按 bad_links.json 给 docs-*.js 里的条目打 dead:1 标记（来源已失效）。"""
import glob, json, os, re, urllib.parse

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BAD = os.path.join(ROOT, "dist", "data", "bad_links.json")
norm = lambda u: urllib.parse.unquote(str(u or "")).strip()

def main():
    dead = {norm(u) for u in json.load(open(BAD, encoding="utf-8"))}
    total = hit = 0
    for path in sorted(glob.glob(os.path.join(ROOT, "dist", "data", "docs-*.js"))):
        s = open(path, encoding="utf-8").read()
        i, j = s.find("["), s.rfind("]")
        if i < 0 or j < 0:
            continue
        try:
            arr = json.loads(s[i:j + 1])
        except Exception as e:
            print("skip(parse)", os.path.basename(path), e)
            continue
        n = 0
        for d in arr:
            total += 1
            if norm(d.get("pdf")) in dead:
                if not d.get("dead"):
                    d["dead"] = 1
                    n += 1
                hit += 1
        if n:
            out = s[:i] + json.dumps(arr, ensure_ascii=False, separators=(",", ":")) + s[j + 1:]
            open(path, "w", encoding="utf-8").write(out)
        print(os.path.basename(path), "marked", n, "/", len(arr))
    print("docs", total, "dead", hit)

if __name__ == "__main__":
    main()
