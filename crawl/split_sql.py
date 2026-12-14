#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""按完整 SQL 语句切分文件，避免 split -b 或按行切断 INSERT。

SQLite 字符串里允许分号和换行；这里按单引号状态识别语句结束，
再把整条语句装进不超过 max_bytes 的分片，绝不从语句中间切开。
"""
import os, sys

src, outdir = sys.argv[1], sys.argv[2]
max_bytes = int(sys.argv[3]) if len(sys.argv) > 3 else 20 * 1024 * 1024
os.makedirs(outdir, exist_ok=True)

def statements(text):
    buf, inq, i, n = [], False, 0, len(text)
    while i < n:
        c = text[i]
        if c == "'":
            # SQL 转义：连续两个单引号表示一个字面单引号
            if inq and i + 1 < n and text[i + 1] == "'":
                buf.append("''"); i += 2; continue
            inq = not inq
            buf.append(c); i += 1; continue
        if c == ';' and not inq:
            buf.append(c)
            yield ''.join(buf).strip()
            buf = []
            i += 1
            continue
        buf.append(c); i += 1
    tail = ''.join(buf).strip()
    if tail:
        yield tail if tail.endswith(';') else tail + ';'

part, size, idx = [], 0, 0
def flush():
    global part, size, idx
    if not part:
        return
    idx += 1
    fp = os.path.join(outdir, 'ftpart-%03d.sql' % idx)
    with open(fp, 'w', encoding='utf-8') as f:
        f.write('\n'.join(part) + '\n')
    print('part', fp, round(size / 1048576, 2), 'MB', flush=True)
    part, size = [], 0

with open(src, encoding='utf-8') as f:
    for st in statements(f.read()):
        b = len(st.encode('utf-8')) + 1
        if part and size + b > max_bytes:
            flush()
        part.append(st)
        size += b
flush()
