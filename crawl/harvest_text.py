#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""全站正文抽取（A 阶段：只取文字层，不做 OCR）。

- 遍历 docs 里的外链 PDF，带 Referer/UA 下载到临时文件；
- 用 pdftotext -layout 抽文字层，按页记录起始位置；
- 每份结果缓存为 crawl/ft_cache/<sha>.json，失败也记状态，避免每轮重试；
- 输出汇总 crawl/ft_state.json，供后续建索引/OCR 排队使用。

用法：
  python3 crawl/harvest_text.py --limit 200 --workers 8
  python3 crawl/harvest_text.py --all --workers 8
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
CACHE = os.path.join(ROOT, 'crawl', 'ft_cache')
STATE = os.path.join(ROOT, 'crawl', 'ft_state.json')
LOCK = threading.Lock()
UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36'
MAX_CHARS = 60000


def load_docs():
    docs = []
    for fp in sorted(glob.glob(os.path.join(DIST, 'data', 'docs-*.js'))):
        try:
            s = open(fp, encoding='utf-8').read()
            i, j = s.find('['), s.rfind(']')
            if i >= 0 and j > i:
                docs += json.loads(s[i:j + 1])
        except Exception as e:
            print('读取失败', fp, e)
    return docs


def load_state():
    try:
        return json.load(open(STATE, encoding='utf-8'))
    except Exception:
        return {'items': {}}


def save_state(st):
    tmp = STATE + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(st, f, ensure_ascii=False)
    os.replace(tmp, STATE)


def referer_for(u):
    try:
        from urllib.parse import urlparse
        return urlparse(u).scheme + '://' + urlparse(u).netloc + '/'
    except Exception:
        return ''


def fetch_pdf(u, dest, max_bytes):
    req = urllib.request.Request(u, headers={
        'User-Agent': UA,
        'Referer': referer_for(u),
        'Accept': 'application/pdf,application/octet-stream,*/*',
        'Accept-Language': 'zh-CN,zh;q=0.9,en;q=0.8',
    })
    with urllib.request.urlopen(req, timeout=40) as r:
        ctype = (r.headers.get('Content-Type') or '').lower()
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
        head = open(dest, 'rb').read(4)
        if head != b'%PDF':
            return 'not_pdf:' + ctype, total
    return 'ok', total


def clean(txt):
    txt = txt.replace('\x00', ' ')
    txt = re.sub(r'[ \t\r\v]+', ' ', txt)
    txt = re.sub(r'\n{3,}', '\n\n', txt)
    return txt.strip()


def extract_pages(path):
    out = subprocess.check_output(['pdftotext', '-layout', path, '-'],
                                  stderr=subprocess.DEVNULL, timeout=90)
    raw = out.decode('utf-8', 'ignore')
    pages = [clean(x) for x in raw.split('\f')]
    while pages and not pages[-1]:
        pages.pop()
    text = ''
    starts = []
    for i, page in enumerate(pages, 1):
        if text:
            text += '\n\n'
        starts.append([len(text), i])
        text += page
    return text[:MAX_CHARS], starts


def work(doc):
    u = str(doc.get('pdf') or '')
    if not u.startswith('http'):
        return None
    sha = hashlib.sha256(u.encode()).hexdigest()[:20]
    cache_fp = os.path.join(CACHE, sha + '.json')
    if os.path.isfile(cache_fp):
        return {'pdf': u, 'sha': sha, 'status': 'cached'}
    tmp = None
    try:
        fd, tmp = tempfile.mkstemp(prefix='gsk-ft-', suffix='.pdf')
        os.close(fd)
        status, size = fetch_pdf(u, tmp, 30 * 1024 * 1024)
        if status != 'ok':
            return {'pdf': u, 'sha': sha, 'status': status, 'size': size}
        text, starts = extract_pages(tmp)
        if len(text) < 200:
            return {'pdf': u, 'sha': sha, 'status': 'no_text', 'size': size, 'chars': len(text)}
        rec = {
            'pdf': u,
            't': doc.get('t') or '',
            'b': doc.get('b') or '',
            'text': text,
            'ocr': 0,
            'pg': starts,
        }
        tmp_fp = cache_fp + '.tmp'
        with open(tmp_fp, 'w', encoding='utf-8') as f:
            json.dump(rec, f, ensure_ascii=False)
        os.replace(tmp_fp, cache_fp)
        return {'pdf': u, 'sha': sha, 'status': 'ok', 'size': size, 'chars': len(text)}
    except urllib.error.HTTPError as e:
        return {'pdf': u, 'sha': sha, 'status': 'http_%d' % e.code}
    except Exception as e:
        return {'pdf': u, 'sha': sha, 'status': 'err:' + type(e).__name__}
    finally:
        if tmp and os.path.isfile(tmp):
            try: os.unlink(tmp)
            except Exception: pass


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--limit', type=int, default=200)
    ap.add_argument('--offset', type=int, default=0)
    ap.add_argument('--workers', type=int, default=8)
    ap.add_argument('--all', action='store_true')
    args = ap.parse_args()

    os.makedirs(CACHE, exist_ok=True)
    st = load_state()
    items = st.setdefault('items', {})
    docs = [d for d in load_docs() if str(d.get('pdf') or '').startswith('http')]
    # 已成功/明确 no_text 的排到后面，失败的重试优先
    pending = []
    for d in docs:
        u = str(d.get('pdf') or '')
        sha = hashlib.sha256(u.encode()).hexdigest()[:20]
        if os.path.isfile(os.path.join(CACHE, sha + '.json')):
            continue
        it = items.get(sha)
        if it and it.get('status') in ('no_text', 'too_big', 'not_pdf') and time.time() - it.get('ts', 0) < 86400 * 7:
            continue
        pending.append(d)
    if not args.all:
        pending = pending[args.offset:args.offset + args.limit]
    print('待处理', len(pending), '总外链', len(docs))
    done = ok = no_text = fail = 0
    with cf.ThreadPoolExecutor(max_workers=args.workers) as ex:
        futs = {ex.submit(work, d): d for d in pending}
        for fut in cf.as_completed(futs):
            r = fut.result()
            done += 1
            if not r:
                continue
            with LOCK:
                items[r['sha']] = {'status': r['status'], 'ts': int(time.time()), 'chars': r.get('chars', 0), 'size': r.get('size', 0), 'pdf': r['pdf']}
                if r['status'] in ('ok', 'cached'):
                    ok += 1
                elif r['status'] == 'no_text':
                    no_text += 1
                elif not r['status'].startswith('cached'):
                    fail += 1
                if done % 20 == 0:
                    save_state(st)
                    print('进度 %d/%d ok=%d no_text=%d fail=%d' % (done, len(pending), ok, no_text, fail))
    save_state(st)
    print('完成 ok=%d no_text=%d fail=%d 缓存文件=%d' % (ok, no_text, fail, len(glob.glob(os.path.join(CACHE, '*.json')))))


if __name__ == '__main__':
    main()
