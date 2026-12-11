# -*- coding: utf-8 -*-
"""按品牌生成 sitemap，提升搜索引擎收录（纯静态站，无需后端）。"""
import json, os, glob, urllib.parse, datetime

DIST = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "dist")
BASE = "https://gongshuku.pages.dev"

docs = []
for fp in sorted(glob.glob(os.path.join(DIST, "data", "docs-*.js"))):
    txt = open(fp, encoding="utf-8").read()
    i, j = txt.find("["), txt.rfind("]")
    if i < 0 or j <= i:
        continue
    try:
        docs.extend(json.loads(txt[i:j+1]))
    except Exception as e:
        print("解析失败", fp, e)

cnt = {}
for d in docs:
    b = (d.get("b") or "").strip()
    if b:
        cnt[b] = cnt.get(b, 0) + 1

brands = sorted(cnt.items(), key=lambda x: -x[1])
today = datetime.date.today().isoformat()
out = ['<?xml version="1.0" encoding="UTF-8"?>',
       '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">',
       ' <url><loc>%s/</loc><lastmod>%s</lastmod><changefreq>daily</changefreq><priority>1.0</priority></url>' % (BASE, today)]
for b, n in brands:
    out.append(' <url><loc>%s/?q=%s</loc><changefreq>weekly</changefreq><priority>%s</priority></url>'
               % (BASE, urllib.parse.quote(b), "0.8" if n >= 200 else "0.6"))
out.append('</urlset>')
open(os.path.join(DIST, "sitemap.xml"), "w", encoding="utf-8").write("\n".join(out))
print("sitemap: %d 个品牌, 共 %d 条文档" % (len(brands), len(docs)))
