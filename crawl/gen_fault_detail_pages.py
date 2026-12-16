#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""生成故障码详情页（P2 #14）：/fault/{型号}/{故障码}

每个故障/报警码一页：含义、处理说明、所在手册与页码、跳转阅读器对应页、同手册全部故障码、
同型号全部资料。同时生成 /fault/ 索引页与 sitemap-faults.xml，写入 robots.txt。
"""
import glob
import html
import json
import os
import re
import shutil
import urllib.parse
from collections import defaultdict
from datetime import date

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DIST = os.path.join(ROOT, "dist")
DATA = os.path.join(DIST, "data")
OUT = os.path.join(DIST, "fault")
BASE = "https://gongshuku.pages.dev"


def esc(s):
    return html.escape(str(s or ""), quote=True)


def slugify(s):
    return re.sub(r"[^a-z0-9]+", "-", str(s or "").lower()).strip("-") or "x"


def norm_token(s):
    return re.sub(r"[^A-Z0-9]", "", str(s or "").upper())


def truncate(s, n):
    s = re.sub(r"\s+", " ", str(s or "")).strip()
    return s if len(s) <= n else s[:n].rstrip() + "…"


def mreader_url(pdf, title, brand, page):
    q = urllib.parse.urlencode({"pdf": pdf, "title": title, "brand": brand, "page": page})
    return "/mreader?" + q


def model_links_index():
    """已生成的型号聚合页：归一化型号 token -> [路径]"""
    idx = defaultdict(list)
    for fp in glob.glob(os.path.join(DIST, "model", "*", "*.html")):
        parts = fp.replace(os.sep, "/").split("/")
        if len(parts) < 2:
            continue
        tok = norm_token(parts[-1][:-5])
        path = "/model/%s/%s" % (parts[-2], parts[-1][:-5])
        idx[tok].append(path)
    return idx


def find_model_pages(model, brand_slug, midx):
    parts = [p for p in re.split(r"[/,，、\s]+", str(model or "")) if p]
    cands = []
    whole = norm_token(model)
    if whole:
        cands.append(whole)
    for p in parts:
        n = norm_token(p)
        if n and n not in cands:
            cands.append(n)
    # “CDS500/CDS510” 这类组合页面路径可能用连字符
    combo = norm_token("-".join(parts))
    if combo and combo not in cands:
        cands.append(combo)
    out = []
    for tok in cands:
        for path in midx.get(tok, []):
            if path not in out:
                out.append(path)
    if brand_slug:
        out.sort(key=lambda p: 0 if ("/%s/" % brand_slug) in p else 1)
    return out


def page_shell(title, desc, canonical, body, ld=None):
    ld_html = ""
    if ld:
        ld_html = '<script type="application/ld+json">%s</script>' % json.dumps(ld, ensure_ascii=False).replace("</", "<\\/")
    return '''<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>%s</title><meta name="description" content="%s"><link rel="canonical" href="%s"><link rel="icon" href="/favicon.svg">
<meta property="og:title" content="%s"><meta property="og:description" content="%s"><meta property="og:url" content="%s"><meta property="og:type" content="article">
%s
<style>
:root{--bg:#f4f7fb;--card:#fff;--ink:#17212b;--sub:#607080;--line:#dde5ec;--brand:#0b63ce}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:14px/1.7 -apple-system,BlinkMacSystemFont,"Microsoft YaHei",sans-serif}
.wrap{max-width:920px;margin:0 auto;padding:20px 14px 50px}a{color:inherit;text-decoration:none}
.crumb{font-size:12px;color:#8a9aa8;margin-bottom:14px}.crumb a{color:var(--brand)}
.hero{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:20px;margin-bottom:14px}
.hero h1{font-size:24px;margin:0 0 8px;line-height:1.4}.hero h1 b{color:#c2410c;font-family:ui-monospace,Menlo,Consolas,monospace}
.tags{display:flex;gap:6px;flex-wrap:wrap;margin:8px 0 0}.tag{font-size:11px;background:#eef5ff;color:#0b4ea2;border:1px solid #d6e6ff;border-radius:999px;padding:2px 8px}
.sec{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:16px 18px;margin-bottom:12px}
.sec h2{font-size:15px;margin:0 0 8px}.desc{font-size:15px;color:#23374a;white-space:pre-wrap;margin:0}
.btn{display:inline-block;background:#0b63ce;color:#fff;border-radius:9px;padding:9px 16px;font-size:14px;margin-top:12px}
.btn:hover{background:#0954b0}.meta{color:var(--sub);font-size:13px}.meta b{color:#334}
.grid{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:6px;margin-top:6px}
.fc{display:flex;gap:5px;align-items:baseline;padding:5px 8px;border:1px solid var(--line);border-radius:7px;font-size:12px;min-width:0}
.fc:hover{border-color:#9dc3ef;background:#f8fbff}.fc.cur{background:#fff4e5;border-color:#f0c48a}.fc b{color:#0b63ce;white-space:nowrap}.fc span{color:#607080;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.links a{display:inline-block;margin:4px 8px 0 0;color:var(--brand);font-size:13px}
.foot{text-align:center;color:#8a9aa8;font-size:11px;margin-top:24px}
@media(max-width:560px){.grid{grid-template-columns:repeat(2,minmax(0,1fr))}.hero h1{font-size:20px}.sec{padding:13px 14px}}
</style></head><body><div class="wrap">
%s
<div class="foot">故障码来自对应说明书，版权归原厂商所有。处理设备前请断电并遵循手册安全说明。</div>
</div></body></html>''' % (
        esc(title), esc(desc), esc(canonical), esc(title), esc(desc), esc(canonical), ld_html, body)


def main():
    faults = json.load(open(os.path.join(DATA, "faults.json"), encoding="utf-8"))
    docs = faults.get("docs") or []
    try:
        slugs = json.load(open(os.path.join(DATA, "brand_slugs.json"), encoding="utf-8"))
    except Exception:
        slugs = {}
    midx = model_links_index()

    if os.path.exists(OUT):
        shutil.rmtree(OUT)
    os.makedirs(OUT)
    today = date.today().isoformat()
    sitemap_urls = [' <url><loc>%s/fault/</loc><lastmod>%s</lastmod><changefreq>weekly</changefreq><priority>0.8</priority></url>' % (BASE, today)]
    total = 0
    index_groups = []

    for doc in docs:
        model = str(doc.get("m") or "").strip()
        brand = str(doc.get("b") or "").strip()
        dtitle = str(doc.get("t") or "").strip()
        pdf = str(doc.get("pdf") or "").strip()
        flist = doc.get("faults") or []
        if not model or not flist:
            continue
        mslug = slugify(model)
        mdir = os.path.join(OUT, mslug)
        os.makedirs(mdir, exist_ok=True)
        brand_slug = slugs.get(brand) or ""
        related_models = find_model_pages(model, brand_slug, midx)
        # 同型号的所有码（用于底部互链）
        chips = []
        for f in flist:
            c = str(f.get("c") or "")
            cslug = slugify(c)
            cur = False
            chips.append((c, str(f.get("n") or ""), cslug))
        for f in flist:
            code = str(f.get("c") or "")
            name = str(f.get("n") or "").strip() or "故障/报警"
            cslug = slugify(code)
            desc_raw = str(f.get("d") or "").strip()
            page = f.get("pg") or 1
            aliases = [str(x) for x in (f.get("k") or []) if str(x) != code]
            url = "%s/fault/%s/%s" % (BASE, mslug, cslug)
            murl = mreader_url(pdf, dtitle, brand, page)

            title = "%s %s 故障码 %s：%s_工书库" % (brand, model, code, name)
            desc = truncate("%s %s 故障码 %s（%s）含义与处理：%s" % (brand, model, code, name, desc_raw or "见说明书原文"), 155)

            chips_html = "".join(
                '<a class="fc%s" href="/fault/%s/%s"><b>%s</b><span>%s</span></a>' % (
                    " cur" if cslug == cslug and c == code else "", esc(mslug), esc(cs), esc(c), esc(n))
                for c, n, cs in chips)

            alias_html = ""
            if aliases:
                alias_html = '<div class="meta" style="margin-top:6px">同义写法：%s</div>' % esc(" / ".join(aliases))

            links = ['<a href="%s">在搜索中查看 %s %s ›</a>' % (esc("/?q=" + urllib.parse.quote((brand + " " + model).strip())), esc(brand), esc(model))]
            for mu in related_models[:2]:
                links.append('<a href="%s">%s %s 型号全部资料 ›</a>' % (esc(mu), esc(brand), esc(model)))
            links.append('<a href="/faults?q=%s">故障码速查中搜索 %s ›</a>' % (esc(urllib.parse.quote(code)), esc(code)))
            if brand_slug:
                links.append('<a href="/brands/%s">%s 品牌主页 ›</a>' % (esc(brand_slug), esc(brand)))

            body = []
            body.append('<div class="crumb"><a href="/">工书库</a> / <a href="/faults">故障码速查</a> / <a href="/fault/%s/">%s</a> / <span>%s</span></div>' % (
                esc(mslug), esc(model), esc(code)))
            body.append('<div class="hero"><h1>%s %s 故障码 <b>%s</b>：%s</h1>' % (
                esc(brand), esc(model), esc(code), esc(name)))
            body.append('<div class="meta">%s</div>' % esc(dtitle))
            tags = ['<span class="tag">%s</span>' % esc(brand), '<span class="tag">%s</span>' % esc(model),
                    '<span class="tag">第 %s 页</span>' % esc(page)]
            for ty in [doc.get("ty") or ""]:
                if ty:
                    tags.append('<span class="tag">%s</span>' % esc(ty))
            body.append('<div class="tags">%s</div></div>' % "".join(tags))
            body.append('<div class="sec"><h2>故障码 %s 是什么意思 / 怎么处理</h2><p class="desc">%s</p>%s'
                        '<a class="btn" href="%s">打开说明书第 %s 页 →</a></div>' % (
                            esc(code), esc(desc_raw or "说明书未给出详细说明，请点击下方按钮查看原文。"), alias_html, esc(murl), esc(page)))
            body.append('<div class="sec links"><h2>相关内容</h2>%s</div>' % "".join(links))
            body.append('<div class="sec"><h2>%s %s 全部故障码 <span style="font-weight:400;color:#8a9aa8;font-size:12px">共 %d 个</span></h2><div class="grid">%s</div></div>' % (
                esc(brand), esc(model), len(chips), chips_html))

            ld = [
                {"@context": "https://schema.org", "@type": "TechArticle",
                 "headline": "%s %s 故障码 %s：%s" % (brand, model, code, name),
                 "description": truncate(desc_raw or name, 300),
                 "url": url, "inLanguage": "zh-CN",
                 "about": {"@type": "Product", "name": "%s %s" % (brand, model), "brand": {"@type": "Brand", "name": brand}},
                 "isPartOf": {"@type": "WebSite", "name": "工书库", "url": BASE + "/"},
                 "publisher": {"@type": "Organization", "name": "工书库"}},
                {"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
                    {"@type": "ListItem", "position": 1, "name": "工书库", "item": BASE + "/"},
                    {"@type": "ListItem", "position": 2, "name": "故障码速查", "item": BASE + "/faults"},
                    {"@type": "ListItem", "position": 3, "name": "%s %s" % (brand, model), "item": BASE + "/fault/%s/" % mslug},
                    {"@type": "ListItem", "position": 4, "name": code, "item": url}]}
            ]
            with open(os.path.join(mdir, cslug + ".html"), "w", encoding="utf-8") as fp:
                fp.write(page_shell(title, desc, url, "".join(body), ld))
            sitemap_urls.append(' <url><loc>%s</loc><lastmod>%s</lastmod><changefreq>monthly</changefreq><priority>0.6</priority></url>' % (url, today))
            total += 1

        # 型号故障码索引页 /fault/{model}/
        idx_title = "%s %s 故障码大全_工书库" % (brand, model)
        idx_desc = "%s %s 全部 %d 个故障/报警码：逐条含义、处理说明与说明书页码直达。" % (brand, model, len(flist))
        idx_url = "%s/fault/%s/" % (BASE, mslug)
        idx_chips = "".join('<a class="fc" href="/fault/%s/%s"><b>%s</b><span>%s</span></a>' % (
            esc(mslug), esc(cs), esc(c), esc(n)) for c, n, cs in chips)
        hero = ('<div class="crumb"><a href="/">工书库</a> / <a href="/faults">故障码速查</a> / <span>%s %s</span></div>'
                '<div class="hero"><h1>%s %s 故障码大全</h1><div class="meta">共 %d 个故障/报警码 · 手册：%s</div></div>') % (
            esc(brand), esc(model), esc(brand), esc(model), len(flist), esc(dtitle))
        secs = '<div class="sec"><div class="grid">%s</div></div>' % idx_chips
        links = ""
        for mu in related_models[:2]:
            links += '<a href="%s">%s %s 型号全部资料 ›</a> ' % (esc(mu), esc(brand), esc(model))
        if brand_slug:
            links += '<a href="/brands/%s">%s 品牌主页 ›</a> ' % (esc(brand_slug), esc(brand))
        links += '<a href="/faults?q=%s">故障码速查搜索 ›</a>' % esc(urllib.parse.quote(model))
        secs += '<div class="sec links"><h2>相关内容</h2>%s</div>' % links
        ld = {"@context": "https://schema.org", "@type": "CollectionPage", "name": idx_title, "description": idx_desc, "url": idx_url}
        with open(os.path.join(mdir, "index.html"), "w", encoding="utf-8") as fp:
            fp.write(page_shell(idx_title, idx_desc, idx_url, hero + secs, ld))
        sitemap_urls.append(' <url><loc>%s</loc><lastmod>%s</lastmod><changefreq>monthly</changefreq><priority>0.7</priority></url>' % (idx_url, today))
        index_groups.append((brand, model, mslug, len(flist), dtitle))
        print("  %s %s: %d 码" % (brand, model, len(flist)))

    # ===== 总索引页 /fault/ =====
    cards = []
    for brand, model, mslug, n, dtitle in sorted(index_groups, key=lambda x: (-x[3], x[0], x[1])):
        cards.append('<a class="mcard" href="/fault/%s/"><b>%s %s</b><span>%d 个故障码 · %s</span></a>' % (
            esc(mslug), esc(brand), esc(model), n, esc(truncate(dtitle, 46))))
    idx_html = ('<div class="crumb"><a href="/">工书库</a> / <span>故障码详情</span></div>'
                '<div class="hero"><h1>故障码详情大全</h1><div class="meta">覆盖 %d 份手册、%d 个故障/报警码 · 每个码一页，含含义、处理与说明书页码直达</div></div>'
                '<div class="mcards">%s</div>') % (len(index_groups), total, "".join(cards))
    idx_css = '<style>.mcards{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px}.mcard{background:#fff;border:1px solid var(--line);border-radius:10px;padding:10px 13px;display:block}.mcard:hover{border-color:#9dc3ef}.mcard b{display:block;font-size:14px}.mcard span{display:block;font-size:11px;color:#8a9aa8;margin-top:3px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}@media(max-width:560px){.mcards{grid-template-columns:1fr}}</style>'
    idx_title = "故障码详情大全_工书库"
    idx_desc = "工书库故障码大全：%d 份手册、%d 个故障/报警码，逐个给出含义、处理说明与说明书页码直达。" % (len(index_groups), total)
    with open(os.path.join(OUT, "index.html"), "w", encoding="utf-8") as fp:
        fp.write(page_shell(idx_title, idx_desc, BASE + "/fault/", idx_html + idx_css.replace("<style>", "").replace("</style>", ""), {
            "@context": "https://schema.org", "@type": "CollectionPage", "name": idx_title, "description": idx_desc, "url": BASE + "/fault/"}))

    # ===== sitemap + robots =====
    with open(os.path.join(DIST, "sitemap-faults.xml"), "w", encoding="utf-8") as fp:
        fp.write('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n')
        fp.write("\n".join(sitemap_urls))
        fp.write("\n</urlset>\n")
    rb = os.path.join(DIST, "robots.txt")
    if os.path.exists(rb):
        txt = open(rb, encoding="utf-8").read()
        line = "Sitemap: %s/sitemap-faults.xml" % BASE
        if line not in txt:
            if not txt.endswith("\n"):
                txt += "\n"
            txt += line + "\n"
            open(rb, "w", encoding="utf-8").write(txt)
    print("完成: %d 个故障码详情页 + %d 个型号故障索引页 + 1 个总索引, sitemap %d 条" % (
        total, len(index_groups), len(sitemap_urls)))


if __name__ == "__main__":
    main()
