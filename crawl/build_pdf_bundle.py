#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把页面实际引用的站内 PDF 打包成分卷压缩包，作为 GitHub Release 资产分发。

CI 里没有那 30GB 的 dist/pdfs，部署时靠这个包把 PDF 补齐，仓库不用存二进制。
用法：
  python3 crawl/build_pdf_bundle.py            # 打包到 release/
  gh release upload pdfs-latest release/*.tar.gz --clobber
"""
import argparse
import glob
import json
import os
import shutil
import sys
import tarfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DIST = os.path.join(ROOT, "dist")
OUT = os.path.join(ROOT, "release")


def refs_from_docs():
    refs = set()
    for fp in sorted(glob.glob(os.path.join(DIST, "data", "docs-*.js"))):
        try:
            txt = open(fp, encoding="utf-8").read()
            i, j = txt.find("["), txt.rfind("]")
            if i < 0 or j <= i:
                continue
            for d in json.loads(txt[i:j + 1]):
                u = str(d.get("pdf") or "")
                if u.startswith("/pdfs/"):
                    refs.add(u[6:].split("?")[0].split("#")[0])
        except Exception as e:
            print("读取失败", fp, e, file=sys.stderr)
    return refs


def refs_from_faults():
    refs = set()
    try:
        fd = json.load(open(os.path.join(DIST, "data", "faults.json"), encoding="utf-8"))
    except Exception:
        return refs
    for d in fd.get("docs", []):
        u = str(d.get("pdf") or "")
        if u.startswith("/pdfs/"):
            refs.add(u[6:].split("?")[0].split("#")[0])
    return refs


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--max-part-mb", type=int, default=400)
    args = ap.parse_args()

    refs = refs_from_docs() | refs_from_faults()
    files, missing, total = [], [], 0
    for r in sorted(refs):
        p = os.path.join(DIST, "pdfs", r)
        if os.path.isfile(p) and os.path.getsize(p) > 0:
            files.append((r, p, os.path.getsize(p)))
            total += os.path.getsize(p)
        else:
            missing.append(r)
    print(f"引用 {len(refs)} 份，可用 {len(files)} 份，缺失 {len(missing)} 份，共 {total/1048576:.0f} MB")
    if missing:
        print("缺失示例", missing[:5], file=sys.stderr)

    if os.path.isdir(OUT):
        shutil.rmtree(OUT)
    os.makedirs(OUT)

    limit = args.max_part_mb * 1024 * 1024
    part, size, parts = 1, 0, []
    tf = None
    for r, p, sz in files:
        if tf is None or (size + sz > limit and size > 0):
            if tf is not None:
                tf.close()
                parts.append(part)
                part += 1
            name = os.path.join(OUT, f"pdfs-part{part:02d}.tar.gz")
            tf = tarfile.open(name, "w:gz", compresslevel=1)
            size = 0
        tf.add(p, arcname="dist/pdfs/" + r)
        size += sz
    if tf is not None:
        tf.close()
        parts.append(part)

    manifest = {
        "files": len(files),
        "bytes": total,
        "missing": missing,
        "parts": [f"pdfs-part{i:02d}.tar.gz" for i in parts],
    }
    json.dump(manifest, open(os.path.join(OUT, "manifest.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    for i in parts:
        fp = os.path.join(OUT, f"pdfs-part{i:02d}.tar.gz")
        print(f"  {os.path.basename(fp)} {os.path.getsize(fp)/1048576:.0f} MB")
    print("完成，产物在 release/")


if __name__ == "__main__":
    main()