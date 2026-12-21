#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""按 bad_links.json 给 docs-*.js 里的条目打 dead:1 标记（来源确实失效）。

只给硬坏链（404/410/notpdf 等）打 dead:1；
need-login（官网需登录）/ waf-blocked（官网限制自动访问）不算死链，若之前打过 dead 会清掉，
前端改用“需登录 / 官网限制”标签展示。
"""
import glob, json, os, re, sys, urllib.parse

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BAD = os.path.join(ROOT, "dist", "data", "bad_links.json")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from classify_links import reason_str, classify_reason, is_hard_bad  # noqa: E402

norm = lambda u: urllib.parse.unquote(str(u or "")).strip()


def main():
    raw = json.load(open(BAD, encoding="utf-8"))
    dead_map = {}
    for u, v in raw.items():
        brand = str(v.get("b") or "") if isinstance(v, dict) else ""
        r = classify_reason(u, reason_str(v), brand)
        dead_map[norm(u)] = r
    total = hit = cleared = 0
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
        dirty = False
        for d in arr:
            total += 1
            r = dead_map.get(norm(d.get("pdf")))
            if r and is_hard_bad(r):
                hit += 1
                if not d.get("dead"):
                    d["dead"] = 1
                    n += 1
                    dirty = True
            else:
                # 已恢复正常、被替换或不在坏链名单里的记录，一律清除旧的 dead 标记，
                # 避免旧巡检留下的死链标记一直挂在页面上。
                if d.pop("dead", None):
                    cleared += 1
                    dirty = True
        if dirty:
            out = s[:i] + json.dumps(arr, ensure_ascii=False, separators=(",", ":")) + s[j + 1:]
            open(path, "w", encoding="utf-8").write(out)
        print(os.path.basename(path), "marked", n, "/", len(arr))
    print("docs", total, "dead", hit, "cleared", cleared)


if __name__ == "__main__":
    main()