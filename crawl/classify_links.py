#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""坏链分级：把「官网必须登录」「官网拦截自动访问」与真正的死链分开。

audit_links.py 巡检后会写 dist/data/bad_links.json（{url: {r, t, b, n}}）。
其中相当一部分并不是文档没了：
  * device.panasonic.cn 的下载必须先登录 → 统一记为 need-login（含被误记为 notpdf 的 351 条）
  * cdownload.kinco.cn 返回阿里云 WAF 的 denied by custom_acl HTML → waf-blocked
只有其余 404/410/notpdf 才算硬坏链（mark_dead 才会打 dead:1，前端才显示“来源失效”）。

用法：
  python3 crawl/classify_links.py            # 就地重写 dist/data/bad_links.json
"""
import json
import os
import sys
import urllib.parse

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BAD = os.path.join(ROOT, "dist", "data", "bad_links.json")

# 这些原因不是“文档没了”，前端用对应标签（需登录 / 官网限制）区分展示
SOFT_REASONS = ("need-login", "waf-blocked")


def reason_str(v):
    """bad_links 的值可能是 'need-login' 也可能是 {'r': 'need-login', ...}。"""
    if isinstance(v, dict):
        return str(v.get("r") or "")
    return str(v or "")


def classify_reason(url, reason, brand=""):
    host = urllib.parse.urlsplit(str(url or "")).netloc.lower()
    reason = str(reason or "")
    if ("panasonic.cn" in host or brand == "松下电器") and reason in ("need-login", "notpdf", "waf-blocked"):
        return "need-login"
    if host.endswith("kinco.cn") and reason in ("notpdf", "waf-blocked"):
        return "waf-blocked"
    # 欧姆龙中文站会对自动请求返回腾讯验证码 HTML / 403 / 超时，属于官网访问限制，不是文档失效。
    if (host.endswith("fa.omron.com.cn") or brand == "欧姆龙") and reason in (
        "notpdf", "waf-blocked", "http-403", "http-503",
        "ReadTimeout", "ConnectTimeout", "Timeout", "ReadTimeoutError", "ConnectionError"
    ):
        return "waf-blocked"
    return reason


def is_hard_bad(reason):
    """true 表示确定失效（404/410/非 PDF 等），false 表示需登录/站点限制。"""
    r = str(reason or "")
    return bool(r) and r not in SOFT_REASONS


def main():
    if not os.path.exists(BAD):
        print("bad_links.json 不存在，跳过")
        return
    try:
        data = json.load(open(BAD, encoding="utf-8"))
    except Exception as e:
        print("读取失败:", e)
        sys.exit(1)
    if not isinstance(data, dict):
        print("格式异常，跳过")
        return
    changed = 0
    stats = {}
    for url, v in data.items():
        brand = str(v.get("b") or "") if isinstance(v, dict) else ""
        old = reason_str(v)
        new = classify_reason(url, old, brand)
        if new != old:
            changed += 1
            if isinstance(v, dict):
                v["r"] = new
            else:
                data[url] = new
        stats[new] = stats.get(new, 0) + 1
    tmp = BAD + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
    os.replace(tmp, BAD)
    hard = sum(n for r, n in stats.items() if is_hard_bad(r))
    print("坏链分级：总计 %d，改判 %d；硬坏链 %d，明细 %s" % (len(data), changed, hard, stats))


if __name__ == "__main__":
    main()