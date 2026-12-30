#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""文档标题清洗 + 垃圾条目剔除 + 同品牌同标题去重。

1. 标题清洗：HTML 实体/标签（<br> 多型号 -> " / "）、多余空白、UTF-8 被按 cp1252 误解的乱码还原。
2. 垃圾标题剔除：DOWNLOAD / MSI / 立即下载 / 纯品牌名 / "X 产品资料" 兜底标题 / 无法还原的乱码等。
3. 去重：同品牌 + 归一化标题相同的多条记录只保留信息最完整的一条（非 dead > 站内镜像 > 有页数 > 有日期）。
   kw / sum 里的旧标题同步替换，避免搜索命中旧标题。

用法：python3 crawl/clean_titles.py [--dry-run]
"""
import glob, html, json, os, re, sys, unicodedata
from collections import defaultdict

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# 常见垃圾标题（归一化后精确匹配）
JUNK_EXACT = {
    "download", "msi", "datasheet", "data sheet", "delta", "mitsubishi", "siemens",
    "allen bradley", "lg", "omron", "abb", "schneider", "invt", "台达", "台达电子",
    "立即下载", "点击下载", "下载", "折页", "中文折页", "使用手册", "用户手册", "说明书",
    "中文说明书", "中文使用手册", "使用手册（简中）", "产品资料", "样本", "选型手册",
    "产品样本", "产品目录", "目录", "手册", "资料", "undefined", "null", "untitled",
}
# 看起来正常但其实没有型号信息的通用标题
GENERIC_RE = re.compile(r"^(中文|英文|繁体)?(使用|用户|操作|安装|维护|选型|产品|技术)?(手册|说明书|样本|资料|目录|指南|折页)([（(].*[)）])?$")

_CP1252_REV = {}
for _i in range(128, 256):
    try:
        _CP1252_REV[bytes([_i]).decode("cp1252")] = _i
    except Exception:
        pass
_MOJIBAKE_HINT = re.compile(r"[ÃÂäåæçèé][\u0080-\u02ff\u2030-\u203a\u0152\u0153\u015e\u015f\u0160\u0161\u0178\u017d\u017e\ufffd]")


def fix_mojibake(s):
    """UTF-8 字节被按 cp1252 解码后的还原；无法还原返回 None。"""
    try:
        b = bytearray()
        for ch in s:
            o = ord(ch)
            if o < 256:
                b.append(o)
            elif ch in _CP1252_REV:
                b.append(_CP1252_REV[ch])
            else:
                return None
        out = bytes(b).decode("utf-8")
        if out != s and re.search(r"[\u4e00-\u9fff]", out):
            return out
    except Exception:
        pass
    return None


def sanitize_title(t):
    t = html.unescape(str(t or ""))
    t = re.sub(r"(?i)<br\s*/?>", " / ", t)
    t = re.sub(r"<[^>]+>", "", t)
    t = html.unescape(t)
    # 乱码还原必须在 NFKC 之前：NFKC 会把 ½ 变成 1⁄2，破坏 cp1252 反查
    if _MOJIBAKE_HINT.search(t):
        fixed = fix_mojibake(t)
        if fixed:
            t = fixed
    t = unicodedata.normalize("NFKC", t)
    t = re.sub(r"\s+", " ", t).strip(" -_/|·")
    return t


def is_junk(t):
    if not t:
        return True
    low = t.lower().strip()
    if low in JUNK_EXACT:
        return True
    if re.fullmatch(r"[\W_]+", t):
        return True
    # 无法还原的乱码
    if not re.search(r"[\u4e00-\u9fff]", t) and len(_MOJIBAKE_HINT.findall(t)) >= 1:
        return True
    if _MOJIBAKE_HINT.search(t) and len(re.findall(r"[\u4e00-\u9fff]", t)) < 2:
        return True
    # build_docs 的兜底标题 "品牌 产品资料"
    if re.fullmatch(r"\S{1,12} 产品资料", t):
        return True
    if GENERIC_RE.match(t):
        return True
    return False


def norm_title(t):
    return re.sub(r"[\s\-_·/()（）【】\[\]]+", "", t.lower())


def score(d):
    s = 0
    if not d.get("dead"):
        s += 8
    pdf = str(d.get("pdf") or "")
    if pdf.startswith("/pdfs/"):
        s += 4
    if d.get("pages"):
        s += 2
    if d.get("size"):
        s += 1
    if d.get("d"):
        s += 1
    return s


def main():
    dry = "--dry-run" in sys.argv
    files = sorted(glob.glob(os.path.join(ROOT, "dist", "data", "docs-*.js")))
    shards = []
    for path in files:
        s = open(path, encoding="utf-8").read()
        i, j = s.find("["), s.rfind("]")
        if i < 0 or j < 0:
            continue
        try:
            arr = json.loads(s[i:j + 1])
        except Exception as e:
            print("skip", os.path.basename(path), e)
            continue
        shards.append([path, s, i, j, arr])

    total = 0
    dropped = 0
    fixed_html = 0
    seen = {}          # (b, norm) -> (score, doc, keep_flag)
    order = []
    for path, s, i, j, arr in shards:
        for d in arr:
            total += 1
            old = str(d.get("t") or "")
            t = sanitize_title(old)
            if t != old and not is_junk(t):
                fixed_html += 1
                d["t"] = t
                for fld in ("kw", "sum"):
                    v = d.get(fld)
                    if isinstance(v, str) and old and old in v:
                        d[fld] = v.replace(old, t)
            if is_junk(t):
                d["_drop"] = 1
                dropped += 1
                continue
            key = (d.get("b"), norm_title(t))
            # 台达下载中心有官方分类（安装手册/尺寸图/安规证书等），同名不同类是不同的资料，不能互相去重
            if d.get("b") == "台达电子":
                key = (d.get("b"), norm_title(t), str(d.get("ty") or ""))
            if len(key[1]) < 3:
                continue
            sc = score(d)
            if key in seen:
                if sc > seen[key][0]:
                    seen[key][1]["_drop"] = 1
                    seen[key] = (sc, d)
                else:
                    d["_drop"] = 1
            else:
                seen[key] = (sc, d)

    keep_total = 0
    for path, s, i, j, arr in shards:
        keep = []
        for d in arr:
            if d.pop("_drop", 0):
                continue
            keep.append(d)
        keep_total += len(keep)
        if not dry and len(keep) != len(arr):
            open(path, "w", encoding="utf-8").write(
                s[:i] + json.dumps(keep, ensure_ascii=False, separators=(",", ":")) + s[j + 1:])
        print(os.path.basename(path), len(arr), "->", len(keep))
    print("total", total, "junk_dropped", dropped, "dup_dropped", total - dropped - keep_total,
          "titles_fixed", fixed_html, "kept", keep_total, "(dry-run)" if dry else "")


if __name__ == "__main__":
    main()