#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""提交站点 URL 到 IndexNow（Bing / Yandex / Seznam 等共用）。"""
import json, os, random, re, sys, urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOST = "gongshuku.pages.dev"
KEY = open(os.path.join(ROOT, ".indexnow_key")).read().strip()
LIMIT = int(sys.argv[1]) if len(sys.argv) > 1 else 200

def sitemap_urls():
    urls = []
    for name in ("sitemap.xml", "sitemap-hot.xml", "sitemap-brands.xml", "sitemap-tags.xml"):
        p = os.path.join(ROOT, "dist", name)
        if not os.path.exists(p):
            continue
        urls += re.findall(r"<loc>([^<]+)</loc>", open(p, encoding="utf-8").read())
    seen, out = set(), []
    for u in urls:
        u = u.strip()
        if u and u not in seen:
            seen.add(u); out.append(u)
    return out

def main():
    urls = sitemap_urls()
    random.shuffle(urls)
    batch = urls[:LIMIT]
    payload = {"host": HOST, "key": KEY, "keyLocation": f"https://{HOST}/{KEY}.txt", "urlList": batch}
    req = urllib.request.Request(
        "https://api.indexnow.org/indexnow",
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json; charset=utf-8"},
        method="POST")
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            print("HTTP", r.status, "submitted", len(batch))
    except urllib.error.HTTPError as e:
        print("HTTP", e.code, e.read()[:300])

if __name__ == "__main__":
    main()
