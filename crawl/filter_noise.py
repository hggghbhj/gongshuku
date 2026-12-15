#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""剔除与设备说明书无关的企业合规/法务/语言碎片/安装包类 PDF 条目（dist 与 crawl 暂存同时处理）。

用法：python3 crawl/filter_noise.py [--dry-run]
"""
import glob, json, os, re, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PATTERNS = [
    r"反贿|反贪|反貪|奴役|人口贩卖|人口販賣|modern slavery|human trafficking|bribery|anti-?corruption|code of conduct|行为准则|行為準則",
    r"privacy|隐私|私隱|cookie|terms of (use|service)|使用条款|使用條款|免责声明|免責聲明|legal notice|法律声明",
    r"sustainab|可持续|可持續|esg|csr|annual report|年报|年報|financial report|财报|財報|environmental report",
    r"招聘|career|job opening|newsletter|press release|新闻稿|新聞稿|展会|展會|exhibition",
    r"安装包|installer package|setup\.exe|\.exe$",
]
LANG_ONLY = re.compile(r"^(en|eng|fr|de|es|it|jp|ja|kr|ko|cn|zh|tw|ru|pt|nl|pl|tr|ar|th|vi)$", re.I)

def is_noise(title):
    t = str(title or "").strip()
    if not t:
        return True
    if LANG_ONLY.match(t):
        return True
    tl = t.lower()
    return any(re.search(p, tl) for p in PATTERNS)

def main():
    dry = "--dry-run" in sys.argv
    files = sorted(glob.glob(os.path.join(ROOT, "dist", "data", "docs-*.js")))
    files += sorted(glob.glob(os.path.join(ROOT, "crawl", "docs-*.js")))
    total = removed = 0
    for path in files:
        s = open(path, encoding="utf-8").read()
        i, j = s.find("["), s.rfind("]")
        if i < 0 or j < 0:
            continue
        try:
            arr = json.loads(s[i:j + 1])
        except Exception as e:
            print("skip", os.path.basename(path), e)
            continue
        keep = [d for d in arr if not is_noise(d.get("t"))]
        cut = len(arr) - len(keep)
        total += len(arr); removed += cut
        if cut:
            print(os.path.basename(path), "-", cut, "例:", [d.get("t", "")[:28] for d in arr if is_noise(d.get("t"))][:5])
            if not dry:
                open(path, "w", encoding="utf-8").write(
                    s[:i] + json.dumps(keep, ensure_ascii=False, separators=(",", ":")) + s[j + 1:])
    print("total", total, "removed", removed, "(dry-run)" if dry else "")

if __name__ == "__main__":
    main()
