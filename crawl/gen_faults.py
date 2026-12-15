#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""从变频器/驱动器手册里抽「故障码 → 页码」表，合并进 dist/data/faults.json。

思路：只认带故障表特征的页（页内出现「故障代码/故障列表/报警代码/故障诊断/错误代码」
且有 >=3 行「代码 + 名称/说明」），避免把目录、参数表误当故障表。

用法：
  python3 crawl/gen_faults.py --globs 'dist/pdfs/invt/*.pdf' --brand 汇川技术
  python3 crawl/gen_faults.py --globs 'dist/pdfs/abb/*.pdf' --brand ABB --max-seconds 600
"""
import argparse
import glob
import json
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "dist", "data", "faults.json")

KEYS = ("故障代码", "故障列表", "报警代码", "报警列表", "故障诊断", "错误代码", "故障原因", "故障显示")
ROW_NUM = re.compile(r"^\s*(\d{1,3})\s{2,}([A-Z][A-Z0-9][A-Z0-9 ._/+\-]{1,32})\s{2,}(.{2,})$")
ROW_CODE = re.compile(r"^\s*([A-Za-z]{1,4}[.\-]?\d{1,3})\s{2,}(.{3,})$")
ROW_TWO = re.compile(r"^\s*([A-Za-z]{2})\s{2,}([\u4e00-\u9fff].{2,})$")


def variants(code):
    """同一故障码的几种写法，供前端模糊匹配。"""
    c = str(code).strip().upper().replace(" ", "")
    bare = re.sub(r"[.\-_/]", "", c)
    out = {c, bare}
    m = re.match(r"^([A-Z]{0,4})0*(\d{1,3})$", bare)
    if m:
        pre, num = m.group(1), m.group(2)
        out.add(pre + num)
        out.add(pre + num.zfill(4))
        out.add(pre + num.zfill(3))
        if pre:
            out.add(pre + "." + num)
            out.add(pre + "-" + num)
        else:
            out.add(num)
    return sorted(x for x in out if x)


def page_texts(path):
    try:
        p = subprocess.run(["pdftotext", "-layout", path, "-"], capture_output=True,
                           timeout=90)
    except Exception:
        return []
    if p.returncode != 0:
        return []
    return p.stdout.decode("utf-8", "ignore").split("\f")


def has_text_layer(path):
    """先看前两页有没有文字层，扫描件直接跳过，省掉整本解析。"""
    try:
        p = subprocess.run(["pdftotext", "-f", "1", "-l", "2", "-layout", path, "-"],
                           capture_output=True, timeout=20)
    except Exception:
        return False
    return p.returncode == 0 and len(p.stdout.decode("utf-8", "ignore").strip()) >= 30


def guess_title(path):
    pages = page_texts(path)[:3]
    for txt in pages:
        lines = [x.strip() for x in txt.split("\n") if x.strip()]
        for ln in lines:
            if 6 <= len(ln) <= 44 and not re.search(r"^(目录|前言|安全|注意|警告|\d+$)", ln) \
                    and re.search(r"[\u4e00-\u9fffA-Za-z]", ln) and not re.search(r"\.{3,}", ln):
                return ln[:44]
    return ""


def parse(path):
    pages = page_texts(path)
    rows = {}
    for i, txt in enumerate(pages, 1):
        if not any(k in txt for k in KEYS):
            continue
        found = 0
        for line in txt.split("\n"):
            m = ROW_NUM.match(line)
            if m:
                code, name, desc = m.group(1), m.group(2).strip(), m.group(3).strip()
                if 0 < int(code) < 999 and not re.search(r"^\d+\.\d", name):
                    found += 1
                    rows.setdefault(code, {"c": code, "n": name, "d": desc[:90], "pg": i})
                    continue
            m = ROW_CODE.match(line)
            if m:
                code, desc = m.group(1).upper(), m.group(2).strip()
                if not re.search(r"\.{3,}", desc) and len(desc) > 3:
                    found += 1
                    rows.setdefault(code, {"c": code, "n": "", "d": desc[:90], "pg": i})
                    continue
            m = ROW_TWO.match(line)
            if m:
                code, desc = m.group(1).upper(), m.group(2).strip()
                if code.lower() in ("oc", "ov", "ol", "lv", "oh", "ph", "sp", "ce", "gf", "bb", "ef", "cf", "ue", "hp", "pf"):
                    found += 1
                    rows.setdefault(code, {"c": code, "n": "", "d": desc[:90], "pg": i})
        # 该页至少 3 行才当作故障表，否则丢弃
        if found < 3:
            for k, v in list(rows.items()):
                if v["pg"] == i:
                    rows.pop(k, None)
    for v in rows.values():
        v["k"] = variants(v["c"])
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--globs", required=True, nargs="+")
    ap.add_argument("--brand", default="")
    ap.add_argument("--max-seconds", type=int, default=0)
    ap.add_argument("--max-mb", type=float, default=0)
    args = ap.parse_args()

    import time
    t0 = time.time()
    data = {"updated": "", "docs": []}
    if os.path.isfile(OUT):
        try:
            data = json.load(open(OUT, encoding="utf-8"))
        except Exception:
            pass
    have = {d["pdf"] for d in data.get("docs", [])}

    files = []
    for g in args.globs:
        files.extend(sorted(glob.glob(g)))
    if args.max_mb:
        files = [f for f in files if os.path.getsize(f) / 1048576 <= args.max_mb]
    print(f"候选 {len(files)} 份")
    added = 0
    for fp in files:
        if args.max_seconds and time.time() - t0 > args.max_seconds:
            print("到达时间上限，先收尾")
            break
        rel = "/" + os.path.relpath(fp, os.path.join(ROOT, "dist")).replace(os.sep, "/")
        if not rel.startswith("/pdfs/"):
            continue
        if rel in have:
            continue
        if not has_text_layer(fp):
            continue
        rows = parse(fp)
        if len(rows) < 3:
            continue
        name = guess_title(fp) or os.path.splitext(os.path.basename(fp))[0][:60]
        data["docs"].append({
            "pdf": rel,
            "t": name,
            "b": args.brand or name.split("_")[0][:10],
            "m": "",
            "faults": sorted(rows.values(), key=lambda x: (len(str(x["c"])), str(x["c"]))),
        })
        have.add(rel)
        added += 1
        print(f"  + {name[:40]} {len(rows)} 个码")
        json.dump(data, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
    data["updated"] = time.strftime("%Y-%m-%d")
    json.dump(data, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
    print(f"新增 {added} 份，累计 {len(data['docs'])} 份")


if __name__ == "__main__":
    main()