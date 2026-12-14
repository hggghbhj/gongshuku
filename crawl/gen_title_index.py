#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""生成轻量标题索引，供速查页在全文索引未覆盖时兜底。

输出 dist/data/title-index.json：[[pdf,title,brand,type,pages,date], ...]
只保留标题/品牌/类型，体积约为 docs 分片的 1/4。
"""
import glob, json, os

DIST = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'dist')
OUT = os.path.join(DIST, 'data', 'title-index.json')

docs = []
for fp in sorted(glob.glob(os.path.join(DIST, 'data', 'docs-*.js'))):
    txt = open(fp, encoding='utf-8').read()
    i, j = txt.find('['), txt.rfind(']')
    if i < 0 or j <= i:
        continue
    try:
        docs.extend(json.loads(txt[i:j + 1]))
    except Exception as e:
        print('解析失败', fp, e)

seen, rows = set(), []
for d in docs:
    u = str(d.get('pdf') or '')
    t = str(d.get('t') or '').strip()
    if not u or not t or u in seen:
        continue
    seen.add(u)
    rows.append([u, t[:160], str(d.get('b') or ''), str(d.get('ty') or ''),
                 int(d.get('pages') or 0), str(d.get('d') or '')])

with open(OUT, 'w', encoding='utf-8') as f:
    json.dump(rows, f, ensure_ascii=False, separators=(',', ':'))
print('title-index:', len(rows), '条', round(os.path.getsize(OUT) / 1048576, 2), 'MB')
