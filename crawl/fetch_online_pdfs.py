#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""部署前补齐 docs 中引用的站内 PDF。
优先使用本机 dist/pdfs；缺失的从当前生产站回填，避免一次全量部署把旧 PDF 删掉。
"""
import glob
import json
import os
import sys
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DIST = os.path.join(ROOT, 'dist')
BASE = os.environ.get('GSK_PUBLIC_BASE', 'https://gongshuku.pages.dev').rstrip('/')


def main():
    refs = set()
    for fp in glob.glob(os.path.join(DIST, 'data', 'docs-*.js')):
        try:
            txt = open(fp, encoding='utf-8').read()
            i, j = txt.find('['), txt.rfind(']')
            if i < 0 or j <= i:
                continue
            for d in json.loads(txt[i:j + 1]):
                u = str(d.get('pdf') or '')
                if u.startswith('/pdfs/'):
                    refs.add(u[6:].split('?')[0].split('#')[0])
        except Exception as e:
            print('读取失败', fp, e, file=sys.stderr)
    os.makedirs(os.path.join(DIST, 'pdfs'), exist_ok=True)
    missing = []
    for ref in sorted(refs):
        dst = os.path.join(DIST, 'pdfs', ref)
        if os.path.isfile(dst) and os.path.getsize(dst) > 0:
            continue
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        url = BASE + '/pdfs/' + urllib.parse.quote(ref, safe='/')
        try:
            req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
            with urllib.request.urlopen(req, timeout=60) as r, open(dst, 'wb') as f:
                f.write(r.read())
            print('回填', ref, os.path.getsize(dst))
        except Exception as e:
            missing.append((ref, str(e)))
    if missing:
        print('缺失PDF', missing[:10], file=sys.stderr)
        raise SystemExit(1)
    print('站内PDF就绪', len(refs))


if __name__ == '__main__':
    main()
