#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""生成详情页直链所需的轻量元数据索引。
按 URL 字符和分成 32 个分片，详情页只加载命中的一片，避免 8MB 全量索引。
"""
import glob
import json
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DIST = os.path.join(ROOT, 'dist')
SHARDS = 32


def shard_of(u):
    return sum(ord(ch) for ch in u) % SHARDS


def main():
    shards = [{} for _ in range(SHARDS)]
    for fp in sorted(glob.glob(os.path.join(DIST, 'data', 'docs-*.js'))):
        try:
            s = open(fp, encoding='utf-8').read()
            i, j = s.find('['), s.rfind(']')
            if i < 0 or j <= i:
                continue
            docs = json.loads(s[i:j + 1])
        except Exception:
            continue
        for d in docs:
            u = str(d.get('pdf') or '').strip()
            if not u:
                continue
            bucket = shards[shard_of(u)]
            if u in bucket:
                continue
            bucket[u] = [
                d.get('t') or '', d.get('b') or '', d.get('ty') or '',
                d.get('d') or '', d.get('size') or '', d.get('l') or '',
                d.get('v') or '', d.get('src') or '', d.get('sum') or '',
                str(d.get('pages') or '')
            ]
    total = 0
    for i, bucket in enumerate(shards):
        path = os.path.join(DIST, 'data', 'doc-lookup-%02d.json' % i)
        tmp = path + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(bucket, f, ensure_ascii=False, separators=(',', ':'))
        os.replace(tmp, path)
        total += len(bucket)
    print('详情索引:', total, '条，', SHARDS, '片')


if __name__ == '__main__':
    main()
