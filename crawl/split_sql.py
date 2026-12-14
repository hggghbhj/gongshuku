#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""按完整语句切分 SQL 文件，避免 split -b 把 INSERT 从中间截断。"""
import os, sys
src, outdir = sys.argv[1], sys.argv[2]
max_bytes = int(sys.argv[3]) if len(sys.argv) > 3 else 20 * 1024 * 1024
os.makedirs(outdir, exist_ok=True)
part, size, idx = [], 0, 0
def flush():
    global part, size, idx
    if not part:
        return
    idx += 1
    fp = os.path.join(outdir, 'ftpart-%03d.sql' % idx)
    with open(fp, 'w', encoding='utf-8') as f:
        f.write(''.join(part))
    print('part', fp, round(size / 1048576, 2), 'MB')
    part, size = [], 0
with open(src, encoding='utf-8') as f:
    for line in f:
        if not line.strip():
            continue
        if not line.endswith('\n'):
            line += '\n'
        if size + len(line.encode()) > max_bytes:
            flush()
        part.append(line)
        size += len(line.encode())
flush()
