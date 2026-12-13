#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把 pages_map.json 应用到现成 docs-*.js，并重建详情索引。

用于不想跑全量 build_docs 的增量部署；下一次 build_docs 也会读取 pages_map。
"""
import glob
import json
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DIST = os.path.join(ROOT, 'dist')
MAP = os.path.join(ROOT, 'crawl', 'pages_map.json')


def dump_docs(path, docs, header):
    body = json.dumps(docs, ensure_ascii=False, separators=(',', ':'))
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        f.write(header)
        f.write('DOCS=DOCS.concat(')
        f.write(body)
        f.write(');\n')
    os.replace(tmp, path)


def main():
    try:
        pages = json.load(open(MAP, encoding='utf-8'))
    except Exception as e:
        print('读取 pages_map 失败:', e)
        return 1
    if not isinstance(pages, dict) or not pages:
        print('pages_map 为空')
        return 1
    filled = 0
    for path in sorted(glob.glob(os.path.join(DIST, 'data', 'docs-*.js'))):
        raw = open(path, encoding='utf-8').read()
        i, j = raw.find('['), raw.rfind(']')
        if i < 0 or j <= i:
            continue
        try:
            docs = json.loads(raw[i:j + 1])
        except Exception:
            continue
        changed = False
        for d in docs:
            if d.get('pages'):
                continue
            n = pages.get(str(d.get('pdf') or '').strip())
            try:
                n = int(n)
            except Exception:
                n = 0
            if n > 0:
                d['pages'] = n
                filled += 1
                changed = True
        if changed:
            header = raw[:raw.find('DOCS=DOCS.concat(')]
            dump_docs(path, docs, header)
    print('应用页数:', filled, '条')
    if filled:
        subprocess.run([sys.executable, os.path.join(ROOT, 'crawl', 'gen_doc_lookup.py')], check=True, cwd=ROOT)
    return 0


if __name__ == '__main__':
    sys.exit(main())
