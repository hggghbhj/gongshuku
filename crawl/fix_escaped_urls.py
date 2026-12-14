# -*- coding: utf-8 -*-
"""修复采集时被 JSON 转义污染的 PDF 链接（如鼎阳 support/resource/\"https:\\/\\/...）"""
import json, re, ssl, sys, urllib.request

FILES = ["dist/data/docs-3d.js"]
PREFIX = 'https://www.siglent.com/support/resource/'
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124.0 Safari/537.36"}
CTX = ssl.create_default_context()
CTX.check_hostname = False
CTX.verify_mode = ssl.CERT_NONE


def fix_url(u):
    if "\\" not in u:
        return None
    rest = u
    if rest.startswith(PREFIX):
        rest = rest[len(PREFIX):]
    rest = rest.replace("\\/", "/").replace("\\\\", "\\").replace("\\", "")
    rest = rest.strip().strip('"').strip("'")
    if rest.startswith("http://") or rest.startswith("https://"):
        return rest
    if rest.startswith("/"):
        return "https://www.siglent.com" + rest
    return None


def probe(u):
    try:
        req = urllib.request.Request(u, headers=UA)
        r = urllib.request.urlopen(req, timeout=25, context=CTX)
        head = r.read(5)
        return r.status, r.headers.get("Content-Type", ""), head[:4]
    except Exception as e:
        return getattr(e, "code", 0), type(e).__name__, b""


def main(apply=False):
    mapping = {}
    for fp in FILES:
        s = open(fp, encoding="utf-8", errors="ignore").read()
        i, j = s.index("["), s.rindex("]")
        docs = json.loads(s[i:j + 1])
        for d in docs:
            u = d.get("pdf") or ""
            nu = fix_url(u)
            if nu and nu != u:
                mapping[u] = nu

    print("待修", len(mapping))
    good = {}
    for old, new in mapping.items():
        st, ct, head = probe(new)
        if st == 200 and ("pdf" in ct.lower() or head == b"%PDF"):
            good[old] = new
            print("OK ", st, new[:100])
        else:
            print("BAD", st, ct[:20], new[:100])
    print("可修", len(good), "/", len(mapping))

    if apply and good:
        for fp in FILES:
            s = open(fp, encoding="utf-8", errors="ignore").read()
            i, j = s.index("["), s.rindex("]")
            docs = json.loads(s[i:j + 1])
            n = 0
            for d in docs:
                u = d.get("pdf") or ""
                if u in good:
                    d["pdf"] = good[u]
                    n += 1
            out = s[:i] + json.dumps(docs, ensure_ascii=False, separators=(",", ":")) + s[j + 1:]
            open(fp, "w", encoding="utf-8").write(out)
            print("写入", fp, n)
        json.dump(good, open("crawl/fixed_urls.json", "w", encoding="utf-8"),
                  ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main(apply="--apply" in sys.argv)