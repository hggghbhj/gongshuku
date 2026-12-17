#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""部署前补齐 docs 中引用的站内 PDF。
优先使用本机 dist/pdfs 与发行包；缺失的依次尝试从当前生产站、文档记录里的原始官网链接回填，
避免新采集的站内镜像在尚未上线时阻塞部署，也避免旧 PDF 被一次全量部署误删。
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


def quote_url(url):
    parts = urllib.parse.urlsplit(url)
    return urllib.parse.urlunsplit((
        parts.scheme,
        parts.netloc,
        urllib.parse.quote(urllib.parse.unquote(parts.path), safe='/'),
        parts.query,
        parts.fragment,
    ))


def download_pdf(url):
    req = urllib.request.Request(quote_url(url), headers={
        'User-Agent': 'Mozilla/5.0',
        'Referer': 'https://gongshuku.pages.dev/',
    })
    with urllib.request.urlopen(req, timeout=60) as r:
        data = r.read()
    if len(data) < 500 or not data.lstrip()[:4] == b'%PDF':
        raise ValueError('返回内容不是有效 PDF (%d bytes)' % len(data))
    return data


def main():
    refs = {}
    for fp in glob.glob(os.path.join(DIST, 'data', 'docs-*.js')):
        try:
            txt = open(fp, encoding='utf-8').read()
            i, j = txt.find('['), txt.rfind(']')
            if i < 0 or j <= i:
                continue
            for d in json.loads(txt[i:j + 1]):
                u = str(d.get('pdf') or '')
                if u.startswith('/pdfs/'):
                    ref = u[6:].split('?')[0].split('#')[0]
                    refs.setdefault(ref, '')
                    orig = str(d.get('o') or '').strip()
                    if orig.startswith(('http://', 'https://')):
                        refs[ref] = orig
        except Exception as e:
            print('读取失败', fp, e, file=sys.stderr)
    os.makedirs(os.path.join(DIST, 'pdfs'), exist_ok=True)
    missing = []
    for ref in sorted(refs):
        dst = os.path.join(DIST, 'pdfs', ref)
        if os.path.isfile(dst) and os.path.getsize(dst) > 0:
            continue
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        candidates = [('生产站', BASE + '/pdfs/' + urllib.parse.quote(ref, safe='/'))]
        if refs[ref]:
            candidates.append(('原始链接', refs[ref]))
        ok = False
        errors = []
        for label, url in candidates:
            tmp = dst + '.tmp'
            try:
                data = download_pdf(url)
                with open(tmp, 'wb') as f:
                    f.write(data)
                os.replace(tmp, dst)
                print('回填[%s] %s %d' % (label, ref, len(data)))
                ok = True
                break
            except Exception as e:
                errors.append('%s:%s' % (label, e))
                try:
                    if os.path.exists(tmp):
                        os.remove(tmp)
                except Exception:
                    pass
        if not ok:
            missing.append((ref, '; '.join(errors)))
    if missing:
        print('缺失PDF', missing[:10], file=sys.stderr)
        raise SystemExit(1)
    print('站内PDF就绪', len(refs))


if __name__ == '__main__':
    main()
