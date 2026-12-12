#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""生成详情页“同型号 / 同系列”索引。

标题里能识别的型号 token 作为 key，按 token 字符和分 32 片。详情页只按当前
标题的 1-2 个 token 拉取对应分片，避免加载全量索引。每个 token 最多保留 80 条，
并附带一个归一化 base 标题，前端据此把同一型号的不同版本并排展示。
"""
import glob
import json
import os
import re
from collections import defaultdict

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "dist", "data")
SHARDS = 32
MAX_PER_TOKEN = 80

TOKEN_RE = re.compile(r"[A-Za-z]{1,6}-?[A-Za-z0-9]{1,3}[-\dA-Za-z]{0,12}")
BAD_TOKENS = {
    "PDF", "HTML", "HTTP", "HTTPS", "USER", "GUIDE", "MANUAL", "FILE",
    "CN", "EN", "V1", "V2", "V3", "V4", "V5", "REV", "VER",
    "RS232", "RS422", "RS485", "MODBUS", "PROFINET", "PROFIBUS",
    "ETHERNET", "USB", "CANOPEN", "TCPIP",
}


def norm_token(s):
    return re.sub(r"[^A-Z0-9]", "", str(s or "").upper())


def model_tokens(title):
    """提取像型号的 token：至少 4 位、同时含字母和数字、至少 2 个数字。"""
    t = re.sub(r"(?<=[A-Za-z])\s+(?=\d)", "", str(title or ""))
    out = []
    for c in TOKEN_RE.findall(t):
        n = norm_token(c)
        if not (4 <= len(n) <= 24):
            continue
        if not re.search(r"[A-Z]", n) or len(re.findall(r"\d", n)) < 2:
            continue
        if re.fullmatch(r"(19|20)\d{2}", n):
            continue
        if n in BAD_TOKENS or re.fullmatch(r"V\d{1,3}", n):
            continue
        if re.fullmatch(r"(?:CN|EN)\d+[A-Z]?", n):
            continue
        out.append(n)
    # 长 token 通常更具体（S71200 优于 S7），同分保留标题中先出现的
    return sorted(dict.fromkeys(out), key=lambda x: (-len(x), x))[:3]


def version_label(d):
    v = str(d.get("v") or "").strip()
    if v:
        return v
    t = str(d.get("t") or "")
    # 只把明确的版本写法当版本；V90、V20 这类通常是型号，不能误标。
    m = re.search(r"(?i)(?:版本|version|ver\.?)\s*[:：]?\s*([0-9]+(?:\.[0-9]+){0,2})", t)
    if m:
        return "V" + m.group(1)
    m = re.search(r"(?i)(?:^|[\s_\-(（])v\s*([0-9]+\.[0-9]+(?:\.[0-9]+)?)", t)
    if m:
        return "V" + m.group(1)
    return ""


def base_title(title):
    """去掉版本、年份、语言、文档类型，得到用于“同型号不同版本”归组的标题。"""
    s = str(title or "")
    s = re.sub(r"\.pdf$", "", s, flags=re.I)
    s = re.sub(r"(?i)\b(?:version|ver\.?|rev\.?)\s*[0-9][0-9A-Za-z.\-]*", "", s)
    s = re.sub(r"(?i)\bv\s*[0-9]+\.[0-9]+(?:\.[0-9]+)?", "", s)
    s = re.sub(r"第\s*[0-9一二三四五六七八九十]+\s*版", "", s)
    s = re.sub(r"版本\s*[:：]?\s*[0-9A-Za-z.\-]+", "", s)
    s = re.sub(r"(?i)\b(?:19|20)\d{2}(?:[-./年]\d{1,2})?(?:[-./月]\d{1,2})?\b", "", s)
    s = re.sub(r"(?i)\b(中文|英文|中英文|cn|en)\b", "", s)
    s = re.sub(r"(?i)(使用说明书|用户手册|操作手册|安装手册|选型手册|产品手册|说明书|手册|manual|user\s*guide|instruction|datasheet)", "", s)
    s = re.sub(r"[^0-9A-Za-z\u4e00-\u9fff]+", "", s).lower()
    return s[:90]


def load_docs():
    docs = []
    for fp in sorted(glob.glob(os.path.join(DATA, "docs-*.js"))):
        try:
            txt = open(fp, encoding="utf-8").read()
            i, j = txt.find("["), txt.rfind("]")
            if i >= 0 and j > i:
                docs.extend(json.loads(txt[i:j + 1]))
        except Exception as e:
            print("读取失败", fp, e)
    return docs


def shard_of(token):
    return sum(ord(ch) for ch in token) % SHARDS


def main():
    by_token = defaultdict(list)
    seen = set()
    docs = load_docs()
    for d in docs:
        pdf = str(d.get("pdf") or "").strip()
        title = str(d.get("t") or "").strip()
        if not pdf or not title:
            continue
        toks = model_tokens(title)
        if not toks:
            continue
        base = base_title(title)
        row = [
            pdf, title, str(d.get("b") or ""), str(d.get("ty") or ""),
            version_label(d), str(d.get("l") or ""), str(d.get("d") or ""),
            d.get("pages") or 0, base,
        ]
        for tok in toks:
            key = (tok, pdf)
            if key in seen:
                continue
            seen.add(key)
            by_token[tok].append(row)

    shards = [dict() for _ in range(SHARDS)]
    entries = 0
    for tok, rows in by_token.items():
        if len(rows) < 2:
            continue
        # 同一 PDF 同一 token 只留最新的一条；按日期倒序
        uniq = {}
        for r in rows:
            uniq[r[0]] = r
        rows = sorted(uniq.values(), key=lambda x: (str(x[6]), x[0]), reverse=True)[:MAX_PER_TOKEN]
        if len(rows) < 2:
            continue
        shards[shard_of(tok)][tok] = rows
        entries += len(rows)

    total_bytes = 0
    for i, bucket in enumerate(shards):
        path = os.path.join(DATA, "related-%02d.json" % i)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(bucket, f, ensure_ascii=False, separators=(",", ":"))
        os.replace(tmp, path)
        total_bytes += os.path.getsize(path)
    print("同型号索引: %d 个型号, %d 条, %d 片, %.2f MB" % (
        sum(len(v) for v in shards), entries, SHARDS, total_bytes / 1048576))


if __name__ == "__main__":
    main()
