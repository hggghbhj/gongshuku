#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""为站内 PDF 生成轻量正文索引（全文检索试点）。

只索引 dist/pdfs 下实际存在、且被文档引用的 PDF；用 pdftotext 提取文字，
扫描版/无文字层的文件跳过，不臆造内容。输出 dist/data/fulltext.js，前端按需加载。
"""
import glob
import json
import os
import subprocess
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DIST = os.path.join(ROOT, 'dist')
OUT = os.path.join(DIST, 'data', 'fulltext.js')
MAX_CHARS = 60000


def load_docs():
    docs = []
    for fp in sorted(glob.glob(os.path.join(DIST, 'data', 'docs-*.js'))):
        try:
            s = open(fp, encoding='utf-8').read()
            i, j = s.find('['), s.rfind(']')
            if i < 0 or j <= i:
                continue
            docs += json.loads(s[i:j + 1])
        except Exception:
            continue
    return docs


def extract(path):
    try:
        out = subprocess.check_output(['pdftotext', '-layout', path, '-'],
                                      stderr=subprocess.DEVNULL, timeout=45)
        txt = out.decode('utf-8', 'ignore')
        txt = ' '.join(txt.replace('\x00', ' ').split())
        return txt[:MAX_CHARS]
    except Exception:
        return ''


def main():
    docs = load_docs()
    seen = {}
    for d in docs:
        u = str(d.get('pdf') or '')
        if not u.startswith('/pdfs/'):
            continue
        if u in seen:
            continue
        path = os.path.join(DIST, u.lstrip('/'))
        if not os.path.isfile(path):
            continue
        text = extract(path)
        if len(text) < 20:
            continue
        seen[u] = {
            'pdf': u,
            't': d.get('t') or '',
            'b': d.get('b') or '',
            'text': text,
        }
    rows = sorted(seen.values(), key=lambda x: x['pdf'])
    body = json.dumps(rows, ensure_ascii=False, separators=(',', ':'))
    tmp = OUT + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        f.write('window.FT_DOCS=')
        f.write(body)
        f.write(';\n')
    os.replace(tmp, OUT)
    print('正文索引:', len(rows), '份，', len(body), '字符')


if __name__ == '__main__':
    main()
