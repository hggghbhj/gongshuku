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
try:
    slugs = json.load(open(os.path.join(DIST, "data", "brand_slugs.json"), encoding="utf-8"))
except Exception as e:
    print("读取品牌 slug 失败:", e)
    slugs = {}
today = datetime.date.today().isoformat()
out = ['<?xml version="1.0" encoding="UTF-8"?>',
       '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">',
       ' <url><loc>%s/</loc><lastmod>%s</lastmod><changefreq>daily</changefreq><priority>1.0</priority></url>' % (BASE, today)]
# 固定功能页：速查、品牌、系列、专题入口
for path, pr in (("lookup/", "0.9"), ("hot/", "0.8"), ("brands/", "0.8"), ("series/", "0.7"), ("tags/", "0.7")):
    out.append(' <url><loc>%s/%s</loc><changefreq>weekly</changefreq><priority>%s</priority></url>' % (BASE, path, pr))
for b, n in brands:
    slug = slugs.get(b)
    loc = "%s/brands/%s" % (BASE, slug) if slug else "%s/?q=%s" % (BASE, urllib.parse.quote(b))
    out.append(' <url><loc>%s</loc><changefreq>weekly</changefreq><priority>%s</priority></url>'
               % (loc, "0.8" if n >= 200 else "0.6"))
out.append('</urlset>')
open(os.path.join(DIST, "sitemap.xml"), "w", encoding="utf-8").write("\n".join(out))

# 文档级 sitemap：每个 PDF 一个可访问详情页，帮助搜索引擎发现长尾型号。
# 只输出有标题和 pdf 的唯一文件，避免把同一 PDF 的重复记录重复提交。
from xml.sax.saxutils import escape as _xml_escape
# 只排除真正打不开的硬死链（404/410 等）；官网需登录、WAF 限制的详情页仍可访问且有内容，继续提交收录
try:
    from classify_links import is_hard_bad
except Exception:
    def is_hard_bad(r):
        return bool(r) and r not in ("need-login", "waf-blocked")
bad = set()
try:
    _b = json.load(open(os.path.join(DIST, "data", "bad_links.json"), encoding="utf-8"))
    if isinstance(_b, list):
        for x in _b:
            if isinstance(x, dict):
                r = x.get("r") or x.get("reason") or ""
                if is_hard_bad(r):
                    bad.add(x.get("url") or x.get("pdf"))
    elif isinstance(_b, dict):
        for k, v in _b.items():
            r = v.get("r") if isinstance(v, dict) else v
            if is_hard_bad(r):
                bad.add(k)
except Exception as e:
    print("读取 bad_links 失败:", e)

doc_urls = []
seen_pdf = set()
for d in docs:
    pdf = str(d.get("pdf") or "").strip()
    title = str(d.get("t") or "").strip()
    if not pdf or not title or pdf in seen_pdf or pdf in bad:
        continue
    seen_pdf.add(pdf)
    q = urllib.parse.urlencode({"pdf": pdf, "t": title, "b": d.get("b") or "", "ty": d.get("ty") or ""})
    loc = BASE + "/doc?" + q
    lastmod = str(d.get("d") or "").strip()
    item = " <url><loc>%s</loc>" % _xml_escape(loc)
    if lastmod:
        item += "<lastmod>%s</lastmod>" % _xml_escape(lastmod)
    item += "<changefreq>monthly</changefreq><priority>0.7</priority></url>"
    doc_urls.append(item)

with open(os.path.join(DIST, "sitemap-docs.xml"), "w", encoding="utf-8") as f:
    f.write('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n')
    f.write("\n".join(doc_urls))
    f.write("\n</urlset>\n")
print("sitemap: %d 个品牌, 共 %d 条文档; 文档 sitemap %d 条" % (len(brands), len(docs), len(doc_urls)))
