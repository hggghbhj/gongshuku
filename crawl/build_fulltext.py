#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""为站内 PDF 生成轻量正文索引（全文检索）。

只索引 dist/pdfs 下实际存在、且被文档引用的 PDF：
- 优先用 pdftotext 读取文字层；
- 对无文字层的扫描版，用 pdftoppm + tesseract 做 OCR，并缓存结果；
- 不臆造内容；OCR 文档在索引中标记 ocr=1，前端明确提示可能有个别识别误差。
输出 dist/data/fulltext.js，前端按需加载。
"""
import glob
import hashlib
import json
import os
import re
import subprocess
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DIST = os.path.join(ROOT, 'dist')
OUT = os.path.join(DIST, 'data', 'fulltext.js')
CACHE = os.path.join(ROOT, 'crawl', 'ocr_cache')
MAX_CHARS = 60000
MAX_OCR_PAGES = 80
MAX_OCR_BYTES = 20 * 1024 * 1024
OCR_DPI = 250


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


def clean(txt):
    txt = txt.replace('\x00', ' ')
    txt = re.sub(r'[ \t\r\v]+', ' ', txt)
    txt = re.sub(r'\n{3,}', '\n\n', txt)
    return txt.strip()


def page_starts(pages):
    """把逐页文本拼成全文，并记录每页在全文中的起始位置。"""
    text = ''
    starts = []
    for i, page in enumerate(pages, 1):
        if text:
            text += '\n\n'
        starts.append((len(text), i))
        text += page
    return text, starts


def extract_text_layer(path):
    try:
        out = subprocess.check_output(['pdftotext', '-layout', path, '-'],
                                      stderr=subprocess.DEVNULL, timeout=45)
        raw = out.decode('utf-8', 'ignore')
        pages = [clean(x) for x in raw.split('\f')]
        while pages and not pages[-1]:
            pages.pop()
        text, starts = page_starts(pages)
        return text[:MAX_CHARS], starts
    except Exception:
        return '', []


def pdf_pages(path):
    try:
        out = subprocess.check_output(['pdfinfo', path], stderr=subprocess.DEVNULL,
                                      timeout=20).decode('utf-8', 'ignore')
        m = re.search(r'^Pages:\s+(\d+)', out, re.M)
        return int(m.group(1)) if m else 0
    except Exception:
        return 0


def ocr_pdf(path):
    """扫描版 OCR；结果按文件内容哈希缓存，避免每轮重复识别。"""
    try:
        if os.path.getsize(path) > MAX_OCR_BYTES:
            return '', []
        pages = pdf_pages(path)
        if not pages or pages > MAX_OCR_PAGES:
            return '', []
        h = hashlib.sha256(open(path, 'rb').read()).hexdigest()[:20]
        os.makedirs(CACHE, exist_ok=True)
        cache_fp = os.path.join(CACHE, h + '.txt')
        if os.path.isfile(cache_fp):
            txt = clean(open(cache_fp, encoding='utf-8').read())[:MAX_CHARS]
            return txt, page_markers(txt)

        with tempfile.TemporaryDirectory(prefix='gsk-ocr-') as td:
            prefix = os.path.join(td, 'p')
            subprocess.run(['pdftoppm', '-r', str(OCR_DPI), '-png', '-f', '1',
                            '-l', str(pages), path, prefix],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                           timeout=max(120, pages * 20))
            images = sorted(glob.glob(prefix + '-*.png'))
            parts = []
            for idx, img in enumerate(images, 1):
                try:
                    out = subprocess.check_output(
                        ['tesseract', img, '-', '-l', 'chi_sim+eng', '--psm', '3'],
                        stderr=subprocess.DEVNULL, timeout=90)
                    t = clean(out.decode('utf-8', 'ignore'))
                    if t:
                        parts.append('[第%d页] %s' % (idx, t))
                except Exception:
                    continue
            txt = '\n\n'.join(parts)[:MAX_CHARS]
            if len(txt) >= 20:
                tmp = cache_fp + '.tmp'
                with open(tmp, 'w', encoding='utf-8') as f:
                    f.write(txt)
                os.replace(tmp, cache_fp)
            return txt, page_markers(txt)
    except Exception:
        return '', []


def page_markers(txt):
    """OCR 文本按 [第N页] 标记建立页码映射。"""
    starts = []
    for m in re.finditer(r'\[第(\d+)页\]', txt):
        starts.append((m.start(), int(m.group(1))))
    if not starts:
        return [(0, 1)]
    return starts


def extract(path):
    text, starts = extract_text_layer(path)
    if len(text) >= 20:
        return text, 0, starts
    ocr_text, ocr_starts = ocr_pdf(path)
    return ocr_text, 1, ocr_starts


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
        text, is_ocr, starts = extract(path)
        if len(text) < 20:
            continue
        seen[u] = {
            'pdf': u,
            't': d.get('t') or '',
            'b': d.get('b') or '',
            'text': text,
            'ocr': is_ocr,
            'pg': starts,
        }
    rows = sorted(seen.values(), key=lambda x: x['pdf'])
    body = json.dumps(rows, ensure_ascii=False, separators=(',', ':'))
    tmp = OUT + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        f.write('window.FT_DOCS=')
        f.write(body)
        f.write(';\n')
    os.replace(tmp, OUT)
    ocr_n = sum(1 for r in rows if r.get('ocr'))
    meta = {
        'docs': len(rows),
        'ocr': ocr_n,
        'chars': sum(len(r.get('text') or '') for r in rows),
        'bytes': os.path.getsize(OUT),
        'source': 'dist/pdfs referenced by docs',
    }
    meta_fp = os.path.join(DIST, 'data', 'fulltext_meta.json')
    with open(meta_fp + '.tmp', 'w', encoding='utf-8') as f:
        json.dump(meta, f, ensure_ascii=False, separators=(',', ':'))
    os.replace(meta_fp + '.tmp', meta_fp)
    print('正文索引:', len(rows), '份，其中 OCR', ocr_n, '份，', len(body), '字符')


if __name__ == '__main__':
    main()
