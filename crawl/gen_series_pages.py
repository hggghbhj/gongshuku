#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""生成型号/系列聚合页（P2）：把同一系列的说明书、版本、品牌放在一个静态页。

数据来自 gen_related.py 生成的 related-*.json，只收录至少有 5 份资料的型号，
避免为噪声 token 生成空壳页面。页面数量控制在可抓取范围，并输出独立 sitemap。
"""
import glob
import html
import json
import os
import re
import urllib.parse
from datetime import date

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DIST = os.path.join(ROOT, "dist")
BASE = "https://gongshuku.pages.dev"
OUT = os.path.join(DIST, "series")
MAX_ROWS = 48
MIN_DOCS = 5
MAX_LEN = 18


def esc(s):
    return html.escape(str(s or ""), quote=True)


def doc_url(row):
    q = urllib.parse.urlencode({
        "pdf": row[0], "t": row[1] or "", "b": row[2] or "",
        "ty": row[3] or "", "d": row[6] or "", "pages": str(row[7] or ""),
        "v": row[4] or "", "l": row[5] or "",
    })
    return "/doc?" + q


def display_base(title):
    """用于展示的可读系列名：保留原大小写与空格，只去掉版本/文档类型尾巴。"""
    s = str(title or "").strip()
    s = re.sub(r"\.pdf$", "", s, flags=re.I)
    s = re.sub(r"(?i)\b(?:version|ver\.?|rev\.?)\s*[0-9][0-9A-Za-z.\-]*", "", s)
    s = re.sub(r"(?i)\bv\s*[0-9]+\.[0-9]+(?:\.[0-9]+)?", "", s)
    s = re.sub(r"第\s*[0-9一二三四五六七八九十]+\s*版", "", s)
    s = re.sub(r"版本\s*[:：]?\s*[0-9A-Za-z.\-]+", "", s)
    s = re.sub(r"(?i)\b(?:19|20)\d{2}(?:[-./年]\d{1,2})?(?:[-./月]\d{1,2})?\b", "", s)
    s = re.sub(r"(?i)\b(中文|英文|中英文|cn|en)\b", "", s)
    s = re.sub(r"(?i)(使用说明书|用户手册|操作手册|安装手册|选型手册|产品手册|说明书|手册|manual|user\s*guide|instruction|datasheet)", "", s)
    s = re.sub(r"[_\-\s]+", " ", s).strip(" -_·,，。")
    return (s or str(title or "")).strip()[:80]


def host_label(pdf):
    try:
        h = urllib.parse.urlparse(str(pdf or "")).hostname or ""
        h = h.replace("www.", "")
        if h.endswith("gongshuku.pages.dev"):
            return "站内 PDF"
        return h or ("站内 PDF" if str(pdf or "").startswith("/pdfs/") else "PDF")
    except Exception:
        return "PDF"


def slug_for(token):
    s = re.sub(r"[^a-z0-9]+", "-", token.lower()).strip("-")
    return s or "series"


BLOCK_TOKENS = {
    "RS232C", "RS485", "RS422", "R410A", "R134A", "R32", "R22", "R404A",
    "ISO9001", "ISO14001", "IEC", "CE", "UL", "IP65", "IP67", "24VDC",
    "220V", "380V", "GENERATION2009", "MODBUS", "PROFINET", "PROFIBUS",
    "ETHERNET", "CANOPEN", "TCPIP", "USB", "PT100", "PT1000", "NTC", "PTC",
}


def good_token(token):
    if token in BLOCK_TOKENS:
        return False
    if not re.fullmatch(r"[A-Z0-9-]{5,%d}" % MAX_LEN, token):
        return False
    if not re.search(r"[A-Z]", token) or not re.search(r"\d", token):
        return False
    if token.isdigit() or re.fullmatch(r"(19|20)\d{2}", token):
        return False
    return True


def load_rows():
    by_token = {}
    for fp in sorted(glob.glob(os.path.join(DIST, "data", "related-*.json"))):
        try:
            data = json.load(open(fp, encoding="utf-8"))
        except Exception as e:
            print("读取失败", fp, e)
            continue
        for token, rows in data.items():
            if not good_token(token):
                continue
            clean = [r for r in rows if r and r[0] and r[1]]
            if len(clean) >= MIN_DOCS:
                by_token[token] = clean
    return by_token


def load_brand_slugs():
    try:
        return json.load(open(os.path.join(DIST, "data", "brand_slugs.json"), encoding="utf-8"))
    except Exception:
        return {}


def unique_rows(rows):
    """同一标题/版本/语言/日期的重复文件只保留一份。"""
    uniq = {}
    for r in rows:
        key = (str(r[1] or "").lower(), r[4] or "", r[5] or "", r[6] or "")
        uniq.setdefault(key, r)
    return list(uniq.values())


def filter_brand_outliers(rows):
    """同一型号 token 偶尔会误抓其他品牌的关键词；去掉明显是噪声的少数品牌。"""
    counts = {}
    for r in rows:
        brand = str(r[2] or "").strip()
        if brand:
            counts[brand] = counts.get(brand, 0) + 1
    if len(counts) <= 1:
        return rows
    threshold = max(3, int(len(rows) * 0.2))
    return [r for r in rows if not str(r[2] or "").strip() or counts.get(str(r[2]).strip(), 0) >= threshold]


def render_page(token, rows, brand_slugs):
    rows = sorted(rows, key=lambda r: (str(r[6] or ""), str(r[1] or "")), reverse=True)
    # 同一标题/版本/语言/日期的重复文件只展示一份，避免系列页看起来全是重复卡片
    rows = unique_rows(rows)
    # 按 base 归组：同型号的不同版本放在一起，组按资料量排序
    groups = {}
    for r in rows:
        key = r[8] or token
        groups.setdefault(key, []).append(r)
    ordered = sorted(groups.values(), key=lambda g: (-len(g), str(g[0][6] or "")))
    head_of = {k: g[0][1] for k, g in groups.items()}
    multi_groups = [g for g in ordered if len(g) >= 2]
    singles = [g[0] for g in ordered if len(g) == 1]
    selected = []
    used = 0
    for g in multi_groups:
        if used >= MAX_ROWS:
            break
        take = g[:MAX_ROWS - used]
        if take:
            selected.append(take)
            used += len(take)
    show_singles = singles[:max(0, MAX_ROWS - used)]

    brands = {}
    types = {}
    for r in rows:
        if r[2]:
            brands[r[2]] = brands.get(r[2], 0) + 1
        if r[3]:
            types[r[3]] = types.get(r[3], 0) + 1
    brand_txt = " / ".join("%s %d" % (k, v) for k, v in sorted(brands.items(), key=lambda kv: -kv[1])[:5])
    type_txt = " / ".join("%s %d" % (k, v) for k, v in sorted(types.items(), key=lambda kv: -kv[1])[:5])

    def doc_card(r):
        badges = []
        if r[4]:
            badges.append('<i class="v">%s</i>' % esc(r[4]))
        if r[5]:
            badges.append('<i>%s</i>' % esc(r[5]))
        if r[7]:
            badges.append('<i>%s 页</i>' % esc(r[7]))
        if r[2]:
            badges.append('<i class="b">%s</i>' % esc(r[2]))
        badges.append('<i class="src">%s</i>' % esc(host_label(r[0])))
        return '<a class="doc" href="%s"><b>%s</b><span>%s%s</span><em>%s</em></a>' % (
            esc(doc_url(r)), esc(r[1]),
            esc(r[3] or "资料"),
            (" · " + esc(r[6])) if r[6] else "",
            "".join(badges),
        )

    cards = []
    for g in selected:
        cards.append('<div class="group"><div class="group-h">%s <span>%d 份</span></div><div class="group-body">' % (
            esc(display_base(g[0][1]) or "同系列文档"), len(g)))
        cards.extend(doc_card(r) for r in g)
        cards.append("</div></div>")
    if show_singles:
        cards.append('<div class="group"><div class="group-h">其他同系列资料 <span>%d 份</span></div><div class="group-body">' % len(show_singles))
        cards.extend(doc_card(r) for r in show_singles)
        cards.append("</div></div>")

    title = "%s 系列说明书 PDF 下载_工书库" % token
    desc = "%s 系列工业说明书、选型样本、安装与故障手册，共 %d 份，覆盖 %s。支持在线预览与直达详情。" % (
        token, len(rows), brand_txt or "多个品牌")
    page_url = "%s/series/%s" % (BASE, slug_for(token))
    search_url = "/?q=" + urllib.parse.quote(token)
    return '''<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>%s</title><meta name="description" content="%s"><link rel="canonical" href="%s"><link rel="icon" href="/favicon.svg">
<meta property="og:title" content="%s"><meta property="og:description" content="%s"><meta property="og:url" content="%s">
<style>
:root{--bg:#f4f7fb;--card:#fff;--ink:#17212b;--sub:#607080;--line:#dde5ec;--brand:#0b63ce}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:14px/1.65 -apple-system,BlinkMacSystemFont,"Microsoft YaHei",sans-serif}
.wrap{max-width:980px;margin:0 auto;padding:20px 14px 50px}a{color:inherit;text-decoration:none}
.crumb{font-size:12px;color:#8a9aa8;margin-bottom:14px}.crumb a{color:var(--brand)}
.hero{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:20px;margin-bottom:16px}
h1{font-size:23px;margin:0 0 8px}.meta{color:var(--sub);font-size:13px}.types{color:#8a4b0c;font-size:12px;margin-top:6px}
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
.more{display:inline-block;margin-top:6px;color:var(--brand);font-size:13px}.foot{text-align:center;color:#8a9aa8;font-size:11px;margin-top:26px}
@media(max-width:560px){.group-body{grid-template-columns:1fr}h1{font-size:20px}.hero{padding:16px}}
</style></head><body><div class="wrap">
<div class="crumb"><a href="/">工书库</a> / <a href="/series/">系列</a> / <span>%s</span></div>
<div class="hero"><h1>%s 系列说明书</h1><div class="meta">共 %d 份资料 · 覆盖 %d 个品牌</div><div class="types">%s%s</div></div>
%s
<a class="more" href="%s">在搜索中继续筛选 %s ›</a>
<div class="foot">资料来自厂商官网或公开渠道，版权归原厂商所有。系列归组由型号 token 自动生成，可能有少量误归。</div>
</div></body></html>''' % (
        esc(title), esc(desc), page_url, esc(title), esc(desc), page_url,
        esc(token), esc(token), len(rows), len(brands),
        esc(type_txt), (" · " + esc(brand_txt)) if brand_txt else "",
        "".join(cards), search_url, esc(token))


def render_index(items):
    rows = []
    for token, rows_, count, brands in items:
        rows.append(
            '<a class="item" href="/series/%s" data-k="%s"><b>%s</b><span>%d 份 · %s</span></a>' % (
                esc(slug_for(token)), esc((token + " " + brands).lower()), esc(token), count, esc(brands or "多品牌")))
    page = '''<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>型号系列大全_工书库</title><meta name="description" content="工书库型号系列聚合页，按系列查看同一型号的多个品牌、版本与说明书。">
<link rel="canonical" href="%s/series/"><link rel="icon" href="/favicon.svg"><style>
:root{--bg:#f4f7fb;--card:#fff;--ink:#17212b;--line:#dde5ec;--brand:#0b63ce}*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:14px/1.6 -apple-system,"Microsoft YaHei",sans-serif}
.wrap{max-width:980px;margin:0 auto;padding:20px 14px 50px}a{color:inherit;text-decoration:none}h1{font-size:23px;margin-bottom:6px}.sub{color:#607080;font-size:13px;margin-bottom:14px}
input{width:100%%;padding:12px 15px;border:1px solid var(--line);border-radius:10px;font-size:14px;margin-bottom:16px;outline:none}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(210px,1fr));gap:8px}.item{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:10px 12px}.item:hover{border-color:#9dc3ef}
.item b{display:block;font-size:13px}.item span{color:#8a9aa8;font-size:11px}.crumb{font-size:12px;margin-bottom:12px}.crumb a{color:var(--brand);text-decoration:none}
.empty{color:#8a9aa8;font-size:13px;display:none}
</style></head><body><div class="wrap"><div class="crumb"><a href="/">工书库</a> / 系列</div><h1>型号系列大全</h1>
<div class="sub">共 %d 个系列，每个系列至少 5 份资料；点系列查看同型号不同品牌/版本。</div>
<input id="q" placeholder="筛选系列，如 DOP100、S71500、GD800…" oninput="filter()"><div class="grid" id="grid">%s</div><div class="empty" id="empty">没有匹配的系列</div></div>
<script>function filter(){var q=(document.getElementById('q').value||'').trim().toLowerCase(),n=0;document.querySelectorAll('.item').forEach(function(el){var ok=!q||(el.getAttribute('data-k')||'').indexOf(q)>=0;el.style.display=ok?'':'none';if(ok)n++;});document.getElementById('empty').style.display=n?'none':'block';}</script>
</body></html>''' % (BASE, len(items), "".join(rows))
    return page


def main():
    data = load_rows()
    brand_slugs = load_brand_slugs()
    os.makedirs(OUT, exist_ok=True)
    items = []
    for token, rows in sorted(data.items(), key=lambda kv: (-len(kv[1]), kv[0])):
        rows = filter_brand_outliers(unique_rows(rows))
        if len(rows) < MIN_DOCS:
            continue
        with open(os.path.join(OUT, slug_for(token) + ".html"), "w", encoding="utf-8") as f:
            f.write(render_page(token, rows, brand_slugs))
        brands = {}
        for r in rows:
            if r[2]:
                brands[r[2]] = brands.get(r[2], 0) + 1
        top = " / ".join(x[0] for x in sorted(brands.items(), key=lambda kv: -kv[1])[:2])
        items.append((token, rows, len(rows), top))
    # 清理已经不再满足条件的旧页面，避免留下空壳
    valid = {slug_for(t) + ".html" for t, _, _, _ in items}
    for fp in glob.glob(os.path.join(OUT, "*.html")):
        if os.path.basename(fp) == "index.html":
            continue
        if os.path.basename(fp) not in valid:
            os.remove(fp)
    open(os.path.join(OUT, "index.html"), "w", encoding="utf-8").write(render_index(items))

    today = date.today().isoformat()
    out = ['<?xml version="1.0" encoding="UTF-8"?>',
           '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">',
           ' <url><loc>%s/series/</loc><lastmod>%s</lastmod><changefreq>weekly</changefreq><priority>0.8</priority></url>' % (BASE, today)]
    for token, _, count, _ in items:
        out.append(' <url><loc>%s/series/%s</loc><lastmod>%s</lastmod><changefreq>weekly</changefreq><priority>%s</priority></url>' % (
            BASE, slug_for(token), today, "0.8" if count >= 20 else "0.6"))
    out.append("</urlset>")
    open(os.path.join(DIST, "sitemap-series.xml"), "w", encoding="utf-8").write("\n".join(out))
    print("系列页: %d 个，索引 1 个，sitemap %d 条" % (len(items), len(items) + 1))


if __name__ == "__main__":
    main()
