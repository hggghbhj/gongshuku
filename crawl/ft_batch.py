#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""抓取外链 PDF 正文并生成 D1 导入 SQL（A 阶段，不做 OCR）。

用法：
  python3 crawl/ft_batch.py --limit 800 --existing /tmp/ft_existing.json --out /tmp/ft_batch.sql

输出：
  - 成功：INSERT OR IGNORE ft_docs + INSERT ft_fts
  - 失败/扫描版：INSERT OR REPLACE ft_queue 记录状态，后续 B 阶段 OCR 排队
"""
import argparse
import concurrent.futures as cf
import glob
import hashlib
import json
import os
import re
import subprocess
import tempfile
import threading
import time
import urllib.request
import urllib.error

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DIST = os.path.join(ROOT, 'dist')
UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36'
MAX_CHARS = 15000
LOCK = threading.Lock()


def load_docs():
    docs = []
    for fp in sorted(glob.glob(os.path.join(DIST, 'data', 'docs-*.js'))):
        try:
            s = open(fp, encoding='utf-8').read()
            i, j = s.find('['), s.rfind(']')
            if i >= 0 and j > i:
                docs += json.loads(s[i:j + 1])
        except Exception:
            continue
    return docs


def load_existing(path):
    if not path or not os.path.isfile(path):
        return set()
    try:
        j = json.load(open(path, encoding='utf-8'))
        rows = []
        if isinstance(j, list):
            for item in j:
                if isinstance(item, dict) and 'results' in item:
                    rows += item.get('results') or []
                elif isinstance(item, dict):
                    rows.append(item)
        for r in rows:
            if r.get('pdf'):
                return_set.add(str(r['pdf']))
        return return_set
    except Exception:
        return set()
return_set = set()


def referer_for(u):
    try:
        from urllib.parse import urlparse
        p = urlparse(u)
        return p.scheme + '://' + p.netloc + '/'
    except Exception:
        return ''


def fetch_pdf(u, dest, max_bytes=30 * 1024 * 1024):
    req = urllib.request.Request(u, headers={
        'User-Agent': UA,
        'Referer': referer_for(u),
        'Accept': 'application/pdf,application/octet-stream,*/*',
        'Accept-Language': 'zh-CN,zh;q=0.9,en;q=0.8',
    })
    with urllib.request.urlopen(req, timeout=40) as r:
        cl = r.headers.get('Content-Length')
        if cl and int(cl) > max_bytes:
            return 'too_big', int(cl)
        total = 0
        with open(dest, 'wb') as f:
            while True:
                chunk = r.read(65536)
                if not chunk:
                    break
                total += len(chunk)
                if total > max_bytes:
                    return 'too_big', total
                f.write(chunk)
    if open(dest, 'rb').read(4) != b'%PDF':
        return 'not_pdf', total
    return 'ok', total


def clean(txt):
    txt = txt.replace('\x00', ' ')
    txt = re.sub(r'[ \t\r\v]+', ' ', txt)
    txt = re.sub(r'\n{3,}', '\n\n', txt)
    return txt.strip()


def extract_pages(path):
    out = subprocess.check_output(['pdftotext', '-layout', path, '-'],
                                  stderr=subprocess.DEVNULL, timeout=90)
    pages = [clean(x) for x in out.decode('utf-8', 'ignore').split('\f')]
    while pages and not pages[-1]:
        pages.pop()
    text, starts = '', []
    for i, page in enumerate(pages, 1):
        if text:
            text += '\n\n'
        starts.append([len(text), i])
        text += page
    return text[:MAX_CHARS], starts


def seg_cjk(s):
    return re.sub(r'\s+', ' ', re.sub(r'([\u3400-\u9fff])', r' \1 ', s)).strip()


def sqlq(s):
    # 单条 INSERT 必须保持一行：正文里的换行会让 split_sql 按行切断语句，
    # 触发 near "xxx": syntax error。搜索展示不需要保留原始换行。
    s = str(s).replace('\x00', ' ').replace('\r', ' ').replace('\n', ' ')
    return "'" + s.replace("'", "''") + "'"


def work(doc):
    u = str(doc.get('pdf') or '')
    sha = hashlib.sha256(u.encode()).hexdigest()
    rid = int(sha[:12], 16)
    tmp = None
    try:
        fd, tmp = tempfile.mkstemp(prefix='gsk-ft-', suffix='.pdf')
        os.close(fd)
        status, size = fetch_pdf(u, tmp)
        if status != 'ok':
            return {'pdf': u, 'status': status, 'size': size}
        text, starts = extract_pages(tmp)
        if len(text) < 200:
            return {'pdf': u, 'status': 'no_text', 'size': size, 'chars': len(text)}
        return {'pdf': u, 'rid': rid, 'status': 'ok', 'text': text, 'pages': starts,
                'title': doc.get('t') or '', 'brand': doc.get('b') or '', 'chars': len(text)}
    except urllib.error.HTTPError as e:
        return {'pdf': u, 'status': 'http_%d' % e.code}
    except Exception as e:
        return {'pdf': u, 'status': 'err:' + type(e).__name__}
    finally:
        if tmp and os.path.isfile(tmp):
            try: os.unlink(tmp)
            except Exception: pass


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--limit', type=int, default=800)
    ap.add_argument('--workers', type=int, default=8)
    ap.add_argument('--existing', default='')
    ap.add_argument('--out', default='/tmp/ft_batch.sql')
    ap.add_argument('--max-mb', type=int, default=30)
    args = ap.parse_args()

    existing = load_existing(args.existing)
    docs = []
    seen = set()
    for d in load_docs():
        u = str(d.get('pdf') or '')
        if not u.startswith('http') or u in existing or u in seen:
            continue
        seen.add(u)
        docs.append(d)
    # 优先制冷/热门品牌，其次任意；这里简单按品牌文档量不做排序
    docs = docs[:args.limit]
    print('本批文档', len(docs), '已有索引', len(existing), flush=True)

    results = []
    with cf.ThreadPoolExecutor(max_workers=args.workers) as ex:
        futs = [ex.submit(work, d) for d in docs]
        done = 0
        for fut in cf.as_completed(futs):
            r = fut.result()
            results.append(r)
            done += 1
            if done % 50 == 0:
                ok = sum(1 for x in results if x.get('status') == 'ok')
                print('进度 %d/%d ok=%d' % (done, len(docs), ok), flush=True)

    ok = [r for r in results if r.get('status') == 'ok']
    bad = [r for r in results if r.get('status') != 'ok']
    lines = []
    now = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())
    for r in ok:
        body = r['text']
        pages = json.dumps(r['pages'], ensure_ascii=False, separators=(',', ':'))
        lines.append('INSERT OR IGNORE INTO ft_docs(id,pdf,title,brand,ocr,body,pages,chars,updated_at) VALUES(%d,%s,%s,%s,0,%s,%s,%d,%s);'
                     % (r['rid'], sqlq(r['pdf']), sqlq(r['title']), sqlq(r['brand']), sqlq(body), sqlq(pages), r['chars'], sqlq(now)))
        lines.append('INSERT INTO ft_fts(rowid,seg) VALUES(%d,%s);' % (r['rid'], sqlq(seg_cjk(body))))
    for r in bad:
        note = str(r.get('size') or r.get('chars') or '')
        lines.append('INSERT OR REPLACE INTO ft_queue(pdf,status,ts,note) VALUES(%s,%s,%d,%s);'
                     % (sqlq(r['pdf']), sqlq(r['status']), int(time.time()), sqlq(note)))
    with open(args.out, 'w', encoding='utf-8') as f:
        f.write('\n'.join(lines) + '\n')
    print('完成 ok=%d bad=%d SQL=%.1fMB' % (len(ok), len(bad), os.path.getsize(args.out) / 1048576), flush=True)


if __name__ == '__main__':
    main()
