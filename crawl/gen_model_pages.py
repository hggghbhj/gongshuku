#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""生成型号聚合页（P2 #13）：/model/{品牌slug}/{型号}

把同一品牌下同一型号的说明书聚在一页：全部手册/样本、故障码直达、同品牌相关型号。
只收录至少有 2 份资料的品牌+型号组合，避免空壳页。同时生成 /model/ 索引页与
sitemap-models.xml，并写入 robots.txt。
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
OUT = os.path.join(DIST, "model")
BASE = "https://gongshuku.pages.dev"
MIN_DOCS = 2

from gen_related import model_tokens  # noqa: E402


def esc(s):
    return html.escape(str(s or ""), quote=True)


def norm_token(s):
    return re.sub(r"[^A-Z0-9]", "", str(s or "").upper())


def doc_url(d):
    q = urllib.parse.urlencode({
        "pdf": d.get("pdf") or "", "t": d.get("t") or "", "b": d.get("b") or "",
        "ty": d.get("ty") or "", "d": d.get("d") or "", "size": d.get("size") or "",
        "l": d.get("l") or "", "v": d.get("v") or "", "src": d.get("src") or "",
        "pages": d.get("pages") or "", "sum": str(d.get("sum") or "")[:300],
    })
    return "/doc?" + q


def host_label(pdf):
    try:
        h = urllib.parse.urlparse(str(pdf or "")).hostname or ""
        h = h.replace("www.", "")
        if h.endswith("gongshuku.pages.dev"):
            return "站内 PDF"
        return h or ("站内 PDF" if str(pdf or "").startswith("/pdfs/") else "PDF")
    except Exception:
        return "PDF"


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


def good_token(tok):
    if not tok or len(tok) < 4:
        return False
    if not re.search(r"[A-Z]", tok) or not re.search(r"\d", tok):
        return False
    if re.fullmatch(r"(19|20)\d{2}", tok):
        return False
    # 排除 V202401 这类日期/版本号
    if re.fullmatch(r"V(19|20)\d{4,}", tok):
        return False
    return True


def type_rank(ty):
    ty = str(ty or "")
    if re.search(r"样本|选型|宣传|彩页", ty):
        return 4
    if re.search(r"使用手册|用户手册|操作手册|产品手册|说明书|手册|指南|规格|安装", ty):
        return 1
    if re.search(r"软件|图纸|案例|培训|程序", ty):
        return 3
    return 2


def doc_sort_key(d):
    return (type_rank(d.get("ty")), "" if d.get("d") else "~", str(d.get("d") or ""), str(d.get("t") or ""))


def fault_links(fault_docs):
    """把匹配到该型号的故障码拼成跳转卡片（直达手册对应页）。"""
    out = []
    seen = set()
    for fd in fault_docs:
        pdf = fd.get("pdf") or ""
        title = fd.get("t") or ""
        brand = fd.get("b") or ""
        for f in fd.get("faults") or []:
            code = str(f.get("c") or "")
            key = (pdf, code)
            if not code or key in seen:
                continue
            seen.add(key)
            name = str(f.get("n") or "").strip()
            fpath = "/fault/%s/%s/" % (
                re.sub(r"[^a-z0-9]+", "-", str(fd.get("m") or "").lower()).strip("-") or "model",
                re.sub(r"[^a-z0-9]+", "-", code.lower()).strip("-") or "code")
            out.append('<a class="fc" href="%s"><b>%s</b><span>%s</span></a>' % (
                esc(fpath), esc(code), esc(name or "故障/报警")))
    return out


def page_shell(title, desc, canonical, crumb, body, ld=None):
    ld_html = ""
    if ld:
        ld_html = '<script type="application/ld+json">%s</script>' % json.dumps(ld, ensure_ascii=False).replace("</", "<\\/")
    return '''<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>%s</title><meta name="description" content="%s"><link rel="canonical" href="%s"><link rel="icon" href="/favicon.svg">
<meta property="og:title" content="%s"><meta property="og:description" content="%s"><meta property="og:url" content="%s"><meta property="og:type" content="website">
%s
<style>
:root{--bg:#f4f7fb;--card:#fff;--ink:#17212b;--sub:#607080;--line:#dde5ec;--brand:#0b63ce}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:14px/1.65 -apple-system,BlinkMacSystemFont,"Microsoft YaHei",sans-serif}
.wrap{max-width:980px;margin:0 auto;padding:20px 14px 50px}a{color:inherit;text-decoration:none}
.crumb{font-size:12px;color:#8a9aa8;margin-bottom:14px}.crumb a{color:var(--brand)}
.hero{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:20px;margin-bottom:16px}
h1{font-size:23px;margin:0 0 8px}.meta{color:var(--sub);font-size:13px}.types{color:#8a4b0c;font-size:12px;margin-top:6px}
h2{font-size:16px;margin:18px 0 10px}
.group{background:var(--card);border:1px solid var(--line);border-radius:12px;margin-bottom:12px;overflow:hidden}
.group-h{padding:10px 13px;background:#f8fbff;border-bottom:1px solid var(--line);font-size:13px;font-weight:600}
.group-h span{float:right;color:#8a9aa8;font-weight:400;font-size:11px}
.group-body{padding:8px;display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:7px}
.doc{display:block;background:#fff;border:1px solid var(--line);border-radius:9px;padding:10px 12px;min-width:0}
.doc:hover{border-color:#9dc3ef;background:#f8fbff}.doc b{display:block;font-size:13px;line-height:1.45;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.doc span{display:block;color:#8a9aa8;font-size:11px;margin-top:4px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.doc em{display:flex;gap:4px;flex-wrap:wrap;margin-top:6px;font-style:normal}
.doc i{font-style:normal;font-size:10px;color:#607080;background:#f0f4f8;border-radius:4px;padding:1px 5px}
.doc i.v{color:#0b63ce;background:#eaf3ff}.doc i.b{color:#8a4b0c;background:#fff3e5}.doc i.src{color:#607080;background:#f7f9fb}
.faults{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:14px 16px;margin-bottom:14px}
.fgrid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:6px}
.fc{display:flex;gap:6px;align-items:baseline;padding:5px 8px;border:1px solid var(--line);border-radius:7px;font-size:12px;min-width:0}
.fc:hover{border-color:#9dc3ef;background:#f8fbff}.fc b{color:#0b63ce;white-space:nowrap}.fc span{color:#607080;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.chips{display:flex;gap:6px;flex-wrap:wrap;margin:0 0 14px}
.chip{border:1px solid var(--line);background:#fff;border-radius:999px;padding:4px 10px;font-size:12px;color:#425469}
.chip:hover{border-color:#9dc3ef;color:var(--brand)}.chip em{font-style:normal;color:#9aa8b5;font-size:10px;margin-left:3px}
.more{display:inline-block;margin-top:6px;color:var(--brand);font-size:13px}.foot{text-align:center;color:#8a9aa8;font-size:11px;margin-top:26px}
.model-list{columns:4;column-gap:14px;background:#fff;border:1px solid var(--line);border-radius:12px;padding:14px 16px}
.model-list a{display:block;font-size:12px;padding:2px 0;color:#2c3e50;break-inside:avoid}.model-list a:hover{color:var(--brand)}
.model-list em{font-style:normal;color:#9aa8b5;font-size:10px;margin-left:3px}
@media(max-width:560px){.group-body{grid-template-columns:1fr}.fgrid{grid-template-columns:repeat(2,minmax(0,1fr))}.model-list{columns:2}h1{font-size:20px}.hero{padding:16px}}
</style></head><body><div class="wrap">
%s
%s
<div class="foot">资料来自厂商官网或公开渠道，版权归原厂商所有。型号归组按标题中的型号自动识别，可能有少量误归。</div>
</div></body></html>''' % (
        esc(title), esc(desc), esc(canonical), esc(title), esc(desc), esc(canonical),
        ld_html, crumb, body)


def doc_card(d):
    badges = []
    if d.get("ty"):
        badges.append('<i class="t">%s</i>' % esc(d.get("ty")))
    if d.get("v"):
        badges.append('<i class="v">%s</i>' % esc(d.get("v")))
    if d.get("l"):
        badges.append('<i>%s</i>' % esc(d.get("l")))
    if d.get("pages"):
        badges.append('<i>%s 页</i>' % esc(d.get("pages")))
    badges.append('<i class="src">%s</i>' % esc(host_label(d.get("pdf"))))
    return '<a class="doc" href="%s"><b>%s</b><span>%s%s</span><em>%s</em></a>' % (
        esc(doc_url(d)), esc(d.get("t") or "未命名资料"),
        esc(d.get("b") or ""), (" · " + esc(d.get("d"))) if d.get("d") else "",
        "".join(badges))


def main():
    docs = load_docs()
    slugs = json.load(open(os.path.join(DATA, "brand_slugs.json"), encoding="utf-8"))
    try:
        faults = json.load(open(os.path.join(DATA, "faults.json"), encoding="utf-8"))
    except Exception:
        faults = {"docs": []}

    # ===== 1. 品牌+型号分组 =====
    groups = defaultdict(dict)  # (brand, token) -> {pdf|title: doc}
    for d in docs:
        brand = str(d.get("b") or "").strip()
        title = str(d.get("t") or "").strip()
        if not brand or brand == "其他品牌" or not title or not d.get("pdf"):
            continue
        if brand not in slugs:
            continue
        for tok in model_tokens(title):
            if good_token(tok):
                groups[(brand, tok)].setdefault(str(d.get("pdf") or title), d)

    # 跨品牌误归过滤：例如“基恩士 IV-H × 西门子 S7-1200 连接指南”会把 S71200 归到基恩士；
    # 若同一 token 在其他品牌拥有压倒性更多的资料（>= 当前品牌 3 倍），当前品牌不单独建页。
    token_brand_counts = defaultdict(lambda: defaultdict(int))
    for (b, tok), v in groups.items():
        token_brand_counts[tok][b] = len(v)

    # ===== 2. 故障码索引：品牌+型号 token =====
    fmap = defaultdict(list)
    for fd in faults.get("docs") or []:
        fb = str(fd.get("b") or "").strip()
        mm = str(fd.get("m") or "").strip()
        toks = set()
        for part in re.split(r"[/,，、\s]+", mm):
            n = norm_token(part)
            if good_token(n):
                toks.add(n)
        for t in model_tokens(mm):
            if good_token(t):
                toks.add(t)
        # 与文档品牌名对齐：精确 / 包含
        brands = [b for b in slugs if b == fb or (fb and (b.startswith(fb) or fb.startswith(b)))]
        for b in brands:
            for t in toks:
                fmap[(b, t)].append(fd)
    # 去重
    for k in list(fmap):
        seen = set(); arr = []
        for fd in fmap[k]:
            if id(fd) not in seen:
                seen.add(id(fd)); arr.append(fd)
        fmap[k] = arr

    # 选出建页组合：同品牌下 >=2 份资料，或 1 份资料但带故障码；跨品牌误归剔除
    pages = {}
    for (b, tok), v in groups.items():
        others = [n for ob, n in token_brand_counts[tok].items() if ob != b]
        if others and max(others) >= len(v) * 3:
            continue
        if len(v) >= MIN_DOCS or (b, tok) in fmap:
            pages[(b, tok)] = list(v.values())
    print("型号聚合页: %d 个（>=%d 份资料或有故障码；原始组合 %d）" % (len(pages), MIN_DOCS, len(groups)))

    # ===== 3. 同品牌型号清单（相关型号） =====
    by_brand = defaultdict(list)
    for (b, tok), arr in pages.items():
        by_brand[b].append((tok, len(arr)))
    for b in by_brand:
        by_brand[b].sort(key=lambda x: (-x[1], x[0]))

    # ===== 4. 渲染页面 =====
    if os.path.exists(OUT):
        shutil.rmtree(OUT)
    os.makedirs(OUT)
    today = date.today().isoformat()
    sitemap_urls = [' <url><loc>%s/model/</loc><lastmod>%s</lastmod><changefreq>weekly</changefreq><priority>0.8</priority></url>' % (BASE, today)]
    total_pages = 0
    for (brand, tok), arr in sorted(pages.items(), key=lambda kv: (-len(kv[1]), kv[0][0], kv[0][1])):
        bslug = slugs[brand]
        tslug = tok.lower()
        arr = sorted(arr, key=doc_sort_key)
        rel_dir = os.path.join(OUT, bslug)
        os.makedirs(rel_dir, exist_ok=True)
        page_url = "%s/model/%s/%s" % (BASE, bslug, tslug)
        brand_url = "/brands/%s" % bslug
        search_url = "/?q=" + urllib.parse.quote(brand + " " + tok)

        types = defaultdict(int)
        for d in arr:
            if d.get("ty"):
                types[d.get("ty")] += 1
        type_txt = " / ".join("%s %d" % (k, v) for k, v in sorted(types.items(), key=lambda kv: -kv[1])[:5])

        cards = []
        for g in arr[:60]:
            cards.append(doc_card(g))
        docs_html = '<div class="group"><div class="group-h">%s 资料 <span>%d 份</span></div><div class="group-body">%s</div></div>' % (
            esc(brand + " " + tok), len(arr), "".join(cards))

        # 故障码
        fd_list = fmap.get((brand, tok), [])
        fc_html = ""
        n_codes = 0
        if fd_list:
            fl = fault_links(fd_list)[:60]
            n_codes = len(fl)
            if fl:
                fc_html = ('<section class="faults" id="faults"><h2>%s %s 故障/报警码 <span style="font-size:12px;color:#8a9aa8;font-weight:400">共 %d 个 · 点码看含义与手册页码</span></h2>'
                           '<div class="fgrid">%s</div></section>') % (esc(brand), esc(tok), len(fl), "".join(fl))

        # 相关型号
        rel = [(t, n) for t, n in by_brand.get(brand, []) if t != tok][:14]
        rel_html = ""
        if rel:
            rel_html = '<h2>%s 其他型号</h2><div class="chips">%s</div><a class="more" href="%s">查看 %s 品牌全部资料 ›</a>' % (
                esc(brand),
                "".join('<a class="chip" href="/model/%s/%s">%s<em>%d 份</em></a>' % (
                    esc(bslug), esc(t.lower()), esc(t), n) for t, n in rel),
                brand_url, esc(brand))

        title = "%s %s 说明书 PDF 下载_故障码_工书库" % (brand, tok)
        desc = "%s %s 型号共收录 %d 份说明书%s，覆盖 %s。支持在线预览与直达详情。" % (
            brand, tok, len(arr), ("及 %d 个故障/报警码" % n_codes) if n_codes else "", type_txt or "多个类型")
        crumb = '<div class="crumb"><a href="/">工书库</a> / <a href="%s">%s</a> / <span>%s</span></div>' % (
            esc(brand_url), esc(brand), esc(tok))
        hero = ('<div class="hero"><h1>%s %s 说明书</h1>'
                '<div class="meta">共 %d 份资料%s · <a style="color:#0b63ce" href="%s">在搜索中筛选 ›</a></div>'
                '<div class="types">%s</div></div>') % (
            esc(brand), esc(tok), len(arr),
            (" · %d 个故障码" % n_codes) if n_codes else "", esc(search_url), esc(type_txt))
        ld = [
            {"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
                {"@type": "ListItem", "position": 1, "name": "工书库", "item": BASE + "/"},
                {"@type": "ListItem", "position": 2, "name": brand, "item": BASE + brand_url},
                {"@type": "ListItem", "position": 3, "name": "%s %s" % (brand, tok), "item": page_url}]},
            {"@context": "https://schema.org", "@type": "ItemList", "name": "%s %s 说明书" % (brand, tok),
             "numberOfItems": len(arr), "itemListElement": [
                 {"@type": "ListItem", "position": i + 1, "name": d.get("t") or "", "url": BASE + doc_url(d)}
                 for i, d in enumerate(arr[:30])]}
        ]
        html_text = page_shell(title, desc, page_url, crumb, hero + docs_html + fc_html + rel_html, ld)
        with open(os.path.join(rel_dir, tslug + ".html"), "w", encoding="utf-8") as f:
            f.write(html_text)
        sitemap_urls.append(' <url><loc>%s</loc><lastmod>%s</lastmod><changefreq>monthly</changefreq><priority>0.6</priority></url>' % (page_url, today))
        total_pages += 1

    # ===== 5. 型号索引页 =====
    sections = []
    for b in sorted(by_brand, key=lambda x: (-sum(n for _, n in by_brand[x]), x)):
        items = by_brand[b]
        links = "".join('<a href="/model/%s/%s">%s<em>%d</em></a>' % (
            esc(slugs[b]), esc(t.lower()), esc(t), n) for t, n in items)
        sections.append('<h2>%s <span style="font-weight:400;color:#8a9aa8;font-size:12px">%d 个型号</span></h2><div class="model-list">%s</div>' % (
            esc(b), len(items), links))
    idx_title = "全部型号说明书索引_工书库"
    idx_desc = "按品牌与型号浏览工业说明书：%d 个品牌、%d 个型号的资料聚合页，含故障码与相关型号。" % (len(by_brand), total_pages)
    idx_ld = {"@context": "https://schema.org", "@type": "CollectionPage", "name": idx_title, "description": idx_desc, "url": BASE + "/model/"}
    idx_crumb = '<div class="crumb"><a href="/">工书库</a> / <span>型号索引</span></div>'
    idx_hero = '<div class="hero"><h1>型号说明书索引</h1><div class="meta">%d 个品牌 · %d 个型号聚合页</div></div>' % (len(by_brand), total_pages)
    with open(os.path.join(OUT, "index.html"), "w", encoding="utf-8") as f:
        f.write(page_shell(idx_title, idx_desc, BASE + "/model/", idx_crumb, idx_hero + "".join(sections), idx_ld))

    # ===== 6. sitemap + robots =====
    with open(os.path.join(DIST, "sitemap-models.xml"), "w", encoding="utf-8") as f:
        f.write('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n')
        f.write("\n".join(sitemap_urls))
        f.write("\n</urlset>\n")
    rb = os.path.join(DIST, "robots.txt")
    if os.path.exists(rb):
        txt = open(rb, encoding="utf-8").read()
        line = "Sitemap: %s/sitemap-models.xml" % BASE
        if line not in txt:
            if not txt.endswith("\n"):
                txt += "\n"
            txt += line + "\n"
            open(rb, "w", encoding="utf-8").write(txt)
    print("完成: %d 个型号页 + 1 个索引页, sitemap-models %d 条, 品牌 %d" % (total_pages, len(sitemap_urls), len(by_brand)))


if __name__ == "__main__":
    main()
