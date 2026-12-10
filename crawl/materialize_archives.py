#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把 .rar/.zip 说明书里的 PDF 抽取到站内 /data/pdf/，避免阅读器打不开压缩包。"""
import json, re, os, sys, hashlib, urllib.request, io, libarchive

BASE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(BASE, '..', 'dist', 'data')
OUT  = os.path.join(BASE, '..', 'dist', 'pdfs')
UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120 Safari/537.36'

def read_shard(p):
    s = open(p, encoding='utf-8').read()
    m = re.search(r'DOCS=DOCS\.concat\((\[.*\])\)', s, re.S)
    return s, m.group(1), None

def fetch(url):
    host = url.split('/')[2]
    refs = ['https://www.cocis.com.cn/', 'https://' + host + '/', 'https://www.' + host + '/', 'https://www.google.com/']
    last = None
    for ref in refs:
        try:
            req = urllib.request.Request(url, headers={'User-Agent': UA, 'Referer': ref, 'Accept': '*/*'})
            with urllib.request.urlopen(req, timeout=40) as r:
                return r.read()
        except Exception as ex:
            last = ex
    raise last

def extract_pdfs(blob):
    tmp = '/tmp/_archive.bin'
    open(tmp, 'wb').write(blob)
    out = []
    with libarchive.file_reader(tmp) as a:
        for e in a:
            n = (e.pathname or '').lower()
            if n.endswith('.pdf'):
                data = b''.join(e.get_blocks())
                if len(data) > 4000:
                    out.append((e.pathname, data))
                if len(out) >= 10: break
    return out

def _norm(s):
    return re.sub(r'[^0-9a-zA-Z\u4e00-\u9fff]+', '', s or '').lower()

def match_score(title, fname):
    t = _norm(title); f = _norm(fname)
    if not t or not f: return 0
    sc = 0
    grams = [t[i:i+2] for i in range(len(t)-1) if re.match(r'[\u4e00-\u9fff]{2}', t[i:i+2])]
    for g in grams:
        if g in f: sc += 1
    for tok in re.findall(r'[a-z0-9]{3,}', t):
        if tok in f: sc += 3
    if t in f: sc += 6
    return sc

def main():
    stats = {'shards': 0, 'archives': 0, 'ok': 0, 'fail': 0, 'left': 0}
    manifest = []
    seen = set()
    for name in ['docs-1.js','docs-2.js','docs-3a.js','docs-3b.js','docs-3c.js','docs-3d.js']:
        p = os.path.join(DATA, name)
        head, arr_text, _ = read_shard(p)
        docs = json.loads(arr_text)
        changed = False
        newdocs = []
        for d in docs:
            u = d.get('pdf') or ''
            if not re.search(r'\.(rar|zip)(\?|$)', u, re.I):
                newdocs.append(d); continue
            stats['archives'] += 1
            try:
                blob = fetch(u)
                pdfs = extract_pdfs(blob)
            except Exception as ex:
                stats['fail'] += 1; stats['left'] += 1
                print('FAIL', u, type(ex).__name__, str(ex)[:50]); newdocs.append(d); continue
            if not pdfs:
                stats['fail'] += 1; stats['left'] += 1; print('NO-PDF', u); newdocs.append(d); continue
            made = 0
            for pname, data in pdfs:
                if len(data) < 60000:
                    continue
                h = hashlib.sha1(data).hexdigest()[:12]
                rel = '/pdfs/' + h + '.pdf'
                dst = os.path.join(OUT, h + '.pdf')
                if h in seen:
                    continue
                if not os.path.exists(dst):
                    open(dst, 'wb').write(data)
                seen.add(h)
                stem = os.path.splitext(os.path.basename(pname))[0]
                stem = re.sub(r'^[0-9.]+\s*', '', stem).strip()
                nd = dict(d)
                nd['t'] = stem[:80]
                nd['pdf'] = rel
                nd['v'] = ''
                nd['size'] = ('%.1fMB' % (len(data)/1048576.0)) if len(data) > 1048576 else ('%dKB' % max(1, len(data)//1024))
                nd['src'] = (d.get('src') or '').split('（')[0] + '（站内解包）'
                nd['kw'] = (d.get('kw') or '') + ' ' + stem
                newdocs.append(nd); made += 1
                manifest.append({'url': u, 'out': rel, 'file': pname, 'title': nd['t'], 'brand': nd.get('b')})
            if made == 0 and pdfs:
                pname, data = max(pdfs, key=lambda x: len(x[1]))
                h = hashlib.sha1(data).hexdigest()[:12]
                dst = os.path.join(OUT, h + '.pdf')
                if not os.path.exists(dst):
                    open(dst, 'wb').write(data)
                stem = re.sub(r'^[0-9.]+\s*', '', os.path.splitext(os.path.basename(pname))[0]).strip()
                nd = dict(d); nd['t'] = stem[:80]; nd['pdf'] = '/pdfs/' + h + '.pdf'
                nd['size'] = ('%.1fMB' % (len(data)/1048576.0)) if len(data) > 1048576 else ('%dKB' % max(1, len(data)//1024))
                nd['src'] = (d.get('src') or '').split('（')[0] + '（站内解包）'
                nd['kw'] = (d.get('kw') or '') + ' ' + stem
                newdocs.append(nd); made = 1; stats['ok'] += 1
                print('DUP->LOCAL', (d.get('b') or '')[:8], u.split('/')[-1])
            elif made == 0:
                newdocs.append(d)
            else:
                stats['ok'] += 1
                print('OK', (d.get('b') or '')[:8], made, '份 <-', u.split('/')[-1])
            docs = newdocs
            changed = True
        if changed:
            text = json.dumps(docs, ensure_ascii=False, separators=(',', ':'))
            prefix = head[:head.index('DOCS=DOCS.concat(')].rstrip()
            new = prefix + '\n' + 'DOCS=DOCS.concat(' + text + ');'
            open(p, 'w', encoding='utf-8').write(new)
            stats['shards'] += 1
    json.dump(manifest, open(os.path.join(BASE, 'materialized.json'), 'w'), ensure_ascii=False, indent=1)
    print(stats)

if __name__ == '__main__':
    main()
