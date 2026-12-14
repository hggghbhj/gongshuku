#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""B 阶段：对没有文字层的扫描版 PDF 做 OCR，写入 D1 全文索引。

输入是 ft_queue 里 status='no_text' 的 PDF 列表（wrangler --json 输出）；
输出与 ft_batch.py 相同的 ft_docs / ft_fts SQL，失败写回 ft_queue 状态。
只 OCR 前 N 页，控制云端 CPU；剩余页可由后续版本按需补。
"""
import argparse, json, os, re, subprocess, sys, tempfile, time, hashlib

from ft_batch import fetch_pdf, sqlq, seg_cjk, MAX_CHARS, load_docs

OCR_LANG = 'chi_sim+eng'
DOC_MAP = {}
PAGE_MARKS = '\f'


def collect_pdfs(obj):
    out = []
    def walk(x):
        if isinstance(x, dict):
            if isinstance(x.get('pdf'), str) and x['pdf'].startswith('http'):
                out.append(x['pdf'])
            else:
                for v in x.values(): walk(v)
        elif isinstance(x, list):
            for v in x: walk(v)
    walk(obj)
    seen, uniq = set(), []
    for u in out:
        if u not in seen:
            seen.add(u); uniq.append(u)
    return uniq


def ocr_pdf(path, max_pages=12, dpi=150):
    tmp = tempfile.mkdtemp(prefix='gsk-ocr-')
    try:
        subprocess.run(['pdftoppm', '-f', '1', '-l', str(max_pages), '-r', str(dpi),
                        '-png', path, os.path.join(tmp, 'p')],
                       check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=120)
        imgs = sorted(os.path.join(tmp, f) for f in os.listdir(tmp) if f.endswith('.png'))
        pages = []
        for img in imgs:
            try:
                txt = subprocess.check_output(['tesseract', img, 'stdout', '-l', OCR_LANG, '--psm', '6'],
                                              stderr=subprocess.DEVNULL, timeout=90).decode('utf-8', 'ignore')
            except Exception:
                txt = ''
            pages.append(re.sub(r'[ \t\r\v]+', ' ', txt).strip())
        text, starts = '', []
        for i, page in enumerate(pages, 1):
            if text:
                text += '\n\n'
            starts.append([len(text), i])
            text += page
        return text[:MAX_CHARS], starts, len(imgs)
    finally:
        try:
            for f in os.listdir(tmp):
                os.unlink(os.path.join(tmp, f))
            os.rmdir(tmp)
        except Exception:
            pass


def work(url, max_pages):
    sha = hashlib.sha256(url.encode()).hexdigest()
    rid = int(sha[:12], 16)
    tmp = None
    try:
        fd, tmp = tempfile.mkstemp(prefix='gsk-ocr-src-', suffix='.pdf')
        os.close(fd)
        st, size = fetch_pdf(url, tmp)
        if st != 'ok':
            return {'pdf': url, 'status': st, 'size': size}
        text, starts, pages = ocr_pdf(tmp, max_pages=max_pages)
        if len(text) < 120:
            return {'pdf': url, 'status': 'ocr_empty', 'chars': len(text), 'pages': pages}
        meta = DOC_MAP.get(url) or {}
        return {'pdf': url, 'rid': rid, 'status': 'ocr_ok', 'text': text,
                'pages': starts, 'chars': len(text),
                'title': meta.get('t') or '', 'brand': meta.get('b') or ''}
    except Exception as e:
        return {'pdf': url, 'status': 'ocr_err_' + type(e).__name__}
    finally:
        if tmp and os.path.isfile(tmp):
            try: os.unlink(tmp)
            except Exception: pass


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--queue', required=True, help='wrangler d1 --json 输出，或 {"pdf":[...]}')
    ap.add_argument('--limit', type=int, default=50)
    ap.add_argument('--pages', type=int, default=12)
    ap.add_argument('--out', default='/tmp/ocr_batch.sql')
    a = ap.parse_args()

    global DOC_MAP
    try:
        DOC_MAP.update({str(d.get('pdf') or ''): d for d in load_docs() if d.get('pdf')})
    except Exception as e:
        print('读取文档标题失败:', e, flush=True)
    raw = json.load(open(a.queue, encoding='utf-8'))
    urls = collect_pdfs(raw)[:a.limit]
    print('OCR 队列 %d 份，本次处理 %d 份，每份前 %d 页' % (len(collect_pdfs(raw)), len(urls), a.pages), flush=True)

    results = []
    for i, u in enumerate(urls, 1):
        r = work(u, a.pages)
        results.append(r)
        print('进度 %d/%d %s %s' % (i, len(urls), r.get('status'), u[:90]), flush=True)

    now = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())
    lines = []
    for r in results:
        if r.get('status') == 'ocr_ok':
            lines.append('DELETE FROM ft_fts WHERE rowid=%d;' % r['rid'])
            pages_json = json.dumps(r['pages'], ensure_ascii=False, separators=(',', ':'))
            lines.append('INSERT OR REPLACE INTO ft_docs(id,pdf,title,brand,ocr,body,pages,chars,updated_at) '
                         'VALUES(%d,%s,%s,%s,1,%s,%s,%d,%s);'
                         % (r['rid'], sqlq(r['pdf']), sqlq(r.get('title') or ''),
                            sqlq(r.get('brand') or ''), sqlq(r['text']),
                            sqlq(pages_json), r['chars'], sqlq(now)))
            lines.append('INSERT INTO ft_fts(rowid,seg) VALUES(%d,%s);' % (r['rid'], sqlq(seg_cjk(r['text']))))
        else:
            note = str(r.get('size') or r.get('chars') or '')[:200]
            lines.append('INSERT OR REPLACE INTO ft_queue(pdf,status,ts,note) VALUES(%s,%s,%d,%s);'
                         % (sqlq(r['pdf']), sqlq(r['status']), int(time.time()), sqlq(note)))
    with open(a.out, 'w', encoding='utf-8') as f:
        f.write('\n'.join(lines) + '\n')
    ok = sum(1 for r in results if r.get('status') == 'ocr_ok')
    print('完成 OCR成功=%d 失败=%d SQL=%.1fMB' % (ok, len(results) - ok, os.path.getsize(a.out) / 1048576), flush=True)


if __name__ == '__main__':
    main()
