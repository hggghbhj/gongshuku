#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""生成品牌聚合页（P1）：每个品牌一个静态可收录页面，提升长尾搜索入口。"""
import glob
import hashlib
import html
import json
import os
import re
import urllib.parse
from datetime import date

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DIST = os.path.join(ROOT, 'dist')
BASE = 'https://gongshuku.pages.dev'

# 常见品牌用可读英文路径；其余用稳定短哈希，避免中文路径在部分 CDN 上出问题。
SLUGS = {
    '西门子': 'siemens', 'ABB': 'abb', '汇川': 'inovance', '英威腾': 'invt',
    '繁易': 'flexem', '步科': 'kinco', '台达电子': 'delta', '台达': 'delta',
    '三菱电机': 'mitsubishi', '松下电器': 'panasonic', '丹佛斯': 'danfoss',
    '欧姆龙': 'omron', '施耐德': 'schneider', '正泰': 'chint', '德力西': 'delixi',
    '信捷电气': 'xinje', '雷赛智能': 'leisai', '正弦电气': 'sinee',
    '精创电气': 'elitech', '昆仑通态': 'mcgs', '威纶通': 'weintek',
    '汇川技术': 'inovance', '禾川': 'hechuan', '欧瑞': 'eura',
    '普传': 'powtran', '金田': 'jintian', '顾美': 'coolmay',
    '艾莫迅': 'amsamotion', '鼎阳': 'siglent', '亚德客': 'airtac',
    '合信': 'cotrust', '亿维': 'unimat', '显控': 'samkoon',
    '海为': 'haiwell', '和利时': 'hollysys', '倍福': 'beckhoff',
    '基恩士': 'keyence', '富士': 'fuji', '安川': 'yaskawa',
    '松下': 'panasonic', '三菱': 'mitsubishi', '其他品牌': 'other',
}


def esc(s):
    return html.escape(str(s or ''), quote=True)


def load_docs():
    docs = []
    for fp in sorted(glob.glob(os.path.join(DIST, 'data', 'docs-*.js'))):
        try:
            txt = open(fp, encoding='utf-8').read()
            i, j = txt.find('['), txt.rfind(']')
            if i >= 0 and j > i:
                docs.extend(json.loads(txt[i:j + 1]))
        except Exception as e:
            print('读取失败', fp, e)
    return docs


def slug_for(brand):
    if brand in SLUGS:
        return SLUGS[brand]
    s = re.sub(r'[^a-z0-9]+', '-', brand.lower()).strip('-')
    if s and len(s) <= 32 and re.search(r'[a-z]', s):
        return s
    return 'brand-' + hashlib.sha1(brand.encode('utf-8')).hexdigest()[:10]


def doc_url(d):
    q = urllib.parse.urlencode({
        'pdf': d.get('pdf') or '', 't': d.get('t') or '',
        'b': d.get('b') or '', 'ty': d.get('ty') or '',
        'd': d.get('d') or '', 'size': d.get('size') or '',
        'l': d.get('l') or '', 'v': d.get('v') or '',
        'src': d.get('src') or '', 'pages': d.get('pages') or '',
    })
    return '/doc?' + q


def main():
    docs = load_docs()
    bad = set()
    try:
        b = json.load(open(os.path.join(DIST, 'data', 'bad_links.json'), encoding='utf-8'))
        bad = set(b.keys()) if isinstance(b, dict) else {x.get('url') or x.get('pdf') for x in b}
    except Exception:
        pass

    groups = {}
    for d in docs:
        b = str(d.get('b') or '').strip()
        pdf = str(d.get('pdf') or '').strip()
        title = str(d.get('t') or '').strip()
        if not b or not pdf or not title:
            continue
        groups.setdefault(b, {})[pdf + '\n' + title] = d

    os.makedirs(os.path.join(DIST, 'brands'), exist_ok=True)
    slug_map = {}
    links = []
    for brand, rows in sorted(groups.items(), key=lambda kv: -len(kv[1])):
        slug = slug_for(brand)
        # 极小概率重名，退化为哈希
        if slug in slug_map.values():
            slug = 'brand-' + hashlib.sha1(brand.encode()).hexdigest()[:10]
        slug_map[brand] = slug
        docs_list = sorted(rows.values(), key=lambda x: (str(x.get('d') or ''), str(x.get('t') or '')), reverse=True)
        total = len(docs_list)
        preview = sum(1 for x in docs_list if str(x.get('pdf') or '').startswith('/pdfs/') or re.search(r'\.pdf(?:[?#]|$)', str(x.get('pdf') or ''), re.I))
        types = {}
        for x in docs_list:
            t = str(x.get('ty') or '其他')
            types[t] = types.get(t, 0) + 1
        top_types = ' / '.join('%s %d' % (k, v) for k, v in sorted(types.items(), key=lambda kv: -kv[1])[:6])
        cards = []
        for x in docs_list[:80]:
            if x.get('pdf') in bad:
                continue
            cards.append(
                '<a class="doc" href="%s"><b>%s</b><span>%s · %s%s</span></a>' % (
                    esc(doc_url(x)), esc(x.get('t') or '说明书'), esc(x.get('ty') or '资料'),
                    esc(x.get('d') or ''), (' · ' + esc(x.get('size'))) if x.get('size') else ''))
        page_url = '%s/brands/%s.html' % (BASE, slug)
        title = '%s 说明书 PDF 下载_工书库' % brand
        desc = '%s 工业设备说明书、选型样本、安装与故障手册，共 %d 份，%d 份可在线预览。' % (brand, total, preview)
        page = '''<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>%s</title><meta name="description" content="%s"><link rel="canonical" href="%s">
<meta property="og:title" content="%s"><meta property="og:description" content="%s"><meta property="og:url" content="%s">
<style>
:root{--bg:#f4f7fb;--card:#fff;--ink:#17212b;--sub:#607080;--line:#dde5ec;--brand:#0b63ce}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:14px/1.65 -apple-system,BlinkMacSystemFont,"Microsoft YaHei",sans-serif}
.wrap{max-width:980px;margin:0 auto;padding:20px 14px 50px}a{color:inherit;text-decoration:none}
.crumb{font-size:12px;color:#8a9aa8;margin-bottom:14px}.crumb a{color:var(--brand)}
.hero{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:20px;margin-bottom:16px}
h1{font-size:23px;margin:0 0 8px}.meta{color:var(--sub);font-size:13px}.types{color:#8a4b0c;font-size:12px;margin-top:6px}
.grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px}.doc{display:block;background:var(--card);border:1px solid var(--line);border-radius:10px;padding:11px 13px;min-width:0}
.doc:hover{border-color:#9dc3ef;background:#f8fbff}.doc b{display:block;font-size:13px;line-height:1.45;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.doc span{display:block;color:#8a9aa8;font-size:11px;margin-top:4px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.more{display:inline-block;margin-top:16px;color:var(--brand);font-size:13px}.foot{text-align:center;color:#8a9aa8;font-size:11px;margin-top:26px}
@media(max-width:560px){.grid{grid-template-columns:1fr}h1{font-size:20px}.hero{padding:16px}}
</style></head><body><div class="wrap">
<div class="crumb"><a href="/">工书库</a> / <a href="/brands/index.html">品牌</a> / <span>%s</span></div>
<div class="hero"><h1>%s 说明书</h1><div class="meta">共 %d 份资料 · %d 份可在线预览</div><div class="types">%s</div></div>
<div class="grid">%s</div>
<a class="more" href="/?q=%s">查看 %s 全部资料并筛选 ›</a>
<div class="foot">资料来自厂商官网或公开渠道，版权归原厂商所有。</div>
</div></body></html>''' % (esc(title), esc(desc), page_url, esc(title), esc(desc), page_url, esc(brand), esc(brand), total, preview, esc(top_types), ''.join(cards), urllib.parse.quote(brand), esc(brand))
        open(os.path.join(DIST, 'brands', slug + '.html'), 'w', encoding='utf-8').write(page)
        links.append((brand, slug, total, preview))

    # 品牌索引页
    items = ''.join('<a class="item" href="%s.html"><b>%s</b><span>%d 份 · %d 份可预览</span></a>' % (esc(slug), esc(brand), total, preview) for brand, slug, total, preview in links)
    index = '''<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>全部品牌_工书库</title><meta name="description" content="工书库全部工业品牌说明书索引，按资料量排序。">
<link rel="canonical" href="%s/brands/index.html"><style>
:root{--bg:#f4f7fb;--card:#fff;--ink:#17212b;--line:#dde5ec;--brand:#0b63ce}*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:14px/1.6 -apple-system,"Microsoft YaHei",sans-serif}
.wrap{max-width:980px;margin:0 auto;padding:20px 14px 50px}h1{font-size:23px}.sub{color:#607080;font-size:13px;margin-bottom:16px}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(210px,1fr));gap:8px}.item{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:10px 12px}.item:hover{border-color:#9dc3ef}
.item b{display:block;font-size:13px}.item span{color:#8a9aa8;font-size:11px}.crumb{font-size:12px;margin-bottom:12px}.crumb a{color:var(--brand);text-decoration:none}
</style></head><body><div class="wrap"><div class="crumb"><a href="/">工书库</a> / 品牌</div><h1>全部品牌</h1><div class="sub">共 %d 个品牌，按资料量排序；点品牌查看聚合页。</div><div class="grid">%s</div></div></body></html>''' % (BASE, len(links), items)
    open(os.path.join(DIST, 'brands', 'index.html'), 'w', encoding='utf-8').write(index)

    # 供 sitemap 和详情页复用
    json.dump(slug_map, open(os.path.join(DIST, 'data', 'brand_slugs.json'), 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))

    # 品牌 sitemap
    today = date.today().isoformat()
    out = ['<?xml version="1.0" encoding="UTF-8"?>', '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    out.append(' <url><loc>%s/brands/index.html</loc><lastmod>%s</lastmod><changefreq>weekly</changefreq><priority>0.8</priority></url>' % (BASE, today))
    for brand, slug, total, preview in links:
        out.append(' <url><loc>%s/brands/%s.html</loc><lastmod>%s</lastmod><changefreq>weekly</changefreq><priority>%s</priority></url>' % (BASE, slug, today, '0.8' if total >= 200 else '0.6'))
    out.append('</urlset>')
    open(os.path.join(DIST, 'sitemap-brands.xml'), 'w', encoding='utf-8').write('\n'.join(out))
    print('品牌页 %d 个，索引 1 个，sitemap %d 条' % (len(links), len(links) + 1))


if __name__ == '__main__':
    main()
