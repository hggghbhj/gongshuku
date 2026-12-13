#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""为站内 PDF 生成首图封面，供搜索结果卡使用。
不修改文档数据：前端按 /pdfs/<name>.pdf 推导 /covers/<name>.jpg。
"""
import glob
import json
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DIST = os.path.join(ROOT, 'dist')
COVERS = os.path.join(DIST, 'covers')


def refs():
    out = set()
    for fp in glob.glob(os.path.join(DIST, 'data', 'docs-*.js')):
        try:
            txt = open(fp, encoding='utf-8').read()
            i, j = txt.find('['), txt.rfind(']')
            if i < 0 or j <= i:
                continue
            for d in json.loads(txt[i:j + 1]):
                u = str(d.get('pdf') or '').strip()
                if u.startswith('/pdfs/') and u.lower().endswith('.pdf'):
                    out.add(u[6:])
        except Exception as e:
            print('读取失败', fp, e, file=sys.stderr)
    return out


def main():
    os.makedirs(COVERS, exist_ok=True)
    total = ok = skipped = failed = 0
    for ref in sorted(refs()):
        total += 1
        src = os.path.join(DIST, 'pdfs', ref)
        base = os.path.splitext(os.path.basename(ref))[0]
        dst = os.path.join(COVERS, base + '.jpg')
        if not os.path.isfile(src) or os.path.getsize(src) == 0:
            skipped += 1
            continue
        if os.path.isfile(dst) and os.path.getsize(dst) > 0 and os.path.getmtime(dst) >= os.path.getmtime(src):
            ok += 1
            continue
        tmp = dst + '.tmp'
        try:
            r = subprocess.run(
                ['pdftoppm', '-jpeg', '-singlefile', '-f', '1', '-l', '1', '-scale-to', '180', '-r', '72', src, tmp],
                capture_output=True, timeout=30
            )
            produced = tmp + '.jpg'
            if r.returncode == 0 and os.path.isfile(produced) and os.path.getsize(produced) > 0:
                os.replace(produced, dst)
                ok += 1
            else:
                failed += 1
                print('生成失败', ref, (r.stderr or b'')[:120].decode('utf-8', 'ignore'))
        except Exception as e:
            failed += 1
            print('异常', ref, e)
        finally:
            for p in (tmp, tmp + '.jpg'):
                try:
                    if os.path.isfile(p):
                        os.remove(p)
                except Exception:
                    pass
    print('封面：总计', total, '成功', ok, '跳过', skipped, '失败', failed)
    if ok == 0 and failed:
        raise SystemExit('没有生成任何封面，且存在生成失败')


if __name__ == '__main__':
    main()
