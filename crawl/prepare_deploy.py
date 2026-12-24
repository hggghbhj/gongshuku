#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""生成轻量部署目录：只带页面实际引用的 PDF，避免每次部署扫描 30GB 孤儿文件。

用法：
  python3 crawl/prepare_deploy.py --out .deploy-dist
之后：
  npx wrangler pages deploy .deploy-dist --project-name=gongshuku --branch=main
"""
import argparse
import glob
import hashlib
import html
import json
import os
import posixpath
import re
import shutil
import sys
import urllib.parse

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DIST = os.path.join(ROOT, "dist")
DEFAULT_OUT = os.path.join(ROOT, ".deploy-dist")


def load_docs():
    docs = []
    for fp in sorted(glob.glob(os.path.join(DIST, "data", "docs-*.js"))):
        try:
            txt = open(fp, encoding="utf-8").read()
            i, j = txt.find("["), txt.rfind("]")
            if i >= 0 and j > i:
                docs.extend(json.loads(txt[i:j + 1]))
        except Exception as e:
            print("读取失败", fp, e, file=sys.stderr)
    return docs


def clean_ref(raw):
    raw = html.unescape(str(raw or "")).strip()
    raw = raw.split("?", 1)[0].split("#", 1)[0]
    if raw.startswith("/pdfs/"):
        raw = raw[len("/pdfs/"):]
    elif raw.startswith("pdfs/"):
        raw = raw[len("pdfs/"):]
    raw = urllib.parse.unquote(raw).lstrip("/")
    norm = posixpath.normpath(raw) if raw else ""
    if not norm or norm in (".", "..") or norm.startswith("../") or norm.startswith("/"):
        return None
    return norm


def collect_pdf_refs(docs):
    refs = set()
    for d in docs:
        u = str(d.get("pdf") or "").strip()
        if u.startswith("/pdfs/"):
            ref = clean_ref(u)
            if ref:
                refs.add(ref)
    # 页面里也可能硬编码站内 PDF（如演示/快捷入口）；支持中文/空格路径和 %xx 编码
    for fp in glob.glob(os.path.join(DIST, "*.html")):
        try:
            txt = open(fp, encoding="utf-8").read()
        except Exception:
            continue
        candidates = re.findall(r"""["'](/pdfs/[^"']+)["']""", txt)
        candidates += re.findall(r"/pdfs/[A-Za-z0-9._%\-/]+", txt)
        for m in candidates:
            ref = clean_ref(m)
            if ref and ref.lower().endswith(".pdf"):
                refs.add(ref)
    return refs


def link_or_copy(src, dst):
    try:
        os.link(src, dst)
    except OSError:
        shutil.copy2(src, dst)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=DEFAULT_OUT)
    args = ap.parse_args()
    out = os.path.abspath(args.out)
    if out == DIST or out.startswith(DIST + os.sep):
        sys.exit("部署目录不能放在 dist 内")

    if os.path.exists(out):
        shutil.rmtree(out)
    os.makedirs(out)

    # 先建页面、数据、sitemap、vendor 等小文件；跳过 dist/pdfs 整目录
    pdf_dir = os.path.join(DIST, "pdfs")
    for root, dirs, files in os.walk(DIST):
        if os.path.abspath(root) == os.path.abspath(pdf_dir):
            dirs[:] = []
            continue
        rel = os.path.relpath(root, DIST)
        dst_dir = out if rel == "." else os.path.join(out, rel)
        os.makedirs(dst_dir, exist_ok=True)
        for f in files:
            if f.endswith(".bak") or ".bak." in f:
                continue
            src = os.path.join(root, f)
            if not os.path.isfile(src):
                continue
            link_or_copy(src, os.path.join(dst_dir, f))

    docs = load_docs()
    refs = collect_pdf_refs(docs)
    # 故障码库引用的手册也要进部署包
    try:
        fd = json.load(open(os.path.join(DIST, "data", "faults.json"), encoding="utf-8"))
        for d in fd.get("docs", []):
            u = str(d.get("pdf") or "").strip()
            if u.startswith("/pdfs/"):
                ref = clean_ref(u)
                if ref:
                    refs.add(ref)
    except Exception:
        pass
    os.makedirs(os.path.join(out, "pdfs"), exist_ok=True)
    linked, missing = 0, []
    for ref in sorted(refs):
        src = os.path.join(pdf_dir, ref)
        if not os.path.isfile(src):
            missing.append(ref)
            continue
        dst = os.path.join(out, "pdfs", ref)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        link_or_copy(src, dst)
        linked += 1

    # Pages Functions 必须和部署目录一起上传，否则 /api/* 会 404。
    functions_src = os.path.join(ROOT, "functions")
    if os.path.isdir(functions_src):
        shutil.copytree(functions_src, os.path.join(out, "functions"), dirs_exist_ok=True)

    # 数据分片使用内容哈希作为版本号，避免部署后浏览器/边缘缓存继续用旧文档。
    h = hashlib.sha256()
    data_files = sorted(glob.glob(os.path.join(out, "data", "docs-*.js")))
    ft_file = os.path.join(out, "data", "fulltext.js")
    if os.path.isfile(ft_file):
        data_files.append(ft_file)
    for fp in data_files:
        h.update(os.path.basename(fp).encode())
        with open(fp, "rb") as f:
            h.update(f.read())
    data_version = "h" + h.hexdigest()[:12]
    for fp in glob.glob(os.path.join(out, "*.html")):
        txt = open(fp, encoding="utf-8").read()
        new = re.sub(r'(data/docs-[0-9a-z]+\.js\?v=)[0-9A-Za-z._-]+', r'\g<1>' + data_version, txt)
        new = re.sub(r'(data/fulltext\.js\?v=)[0-9A-Za-z._-]+', r'\g<1>' + data_version, new)
        if new != txt:
            open(fp, "w", encoding="utf-8").write(new)
    print("数据版本:", data_version)

    total_files = sum(len(fs) for _, _, fs in os.walk(out))
    print("部署目录:", out)
    print("文档:", len(docs), "引用PDF:", len(refs), "已链接:", linked,
          "缺失:", len(missing), "总文件:", total_files)
    if missing:
        print("缺失PDF（不影响部署）:", missing[:10], file=sys.stderr)
    if linked == 0 or (len(refs) >= 20 and linked < max(10, len(refs) // 2)):
        sys.exit(f"站内PDF缺失过多：已链接 {linked}/{len(refs)}，停止部署以免误删线上文件")


if __name__ == "__main__":
    main()
