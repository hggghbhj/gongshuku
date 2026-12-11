# -*- coding: utf-8 -*-
"""从数据分片提取源站域名，重新生成 PDF 代理白名单。新增品牌后自动放行。"""
import json, glob, os, urllib.parse

ROOT = os.path.dirname(os.path.abspath(__file__))
DIST = os.path.join(ROOT, "..", "dist")
OUT = os.path.join(ROOT, "..", "functions", "api", "proxy", "hosts.js")

hosts = set()
for fp in sorted(glob.glob(os.path.join(DIST, "data", "docs-*.js"))):
    txt = open(fp, encoding="utf-8").read()
    i, j = txt.find("["), txt.rfind("]")
    if i < 0 or j <= i:
        continue
    try:
        docs = json.loads(txt[i:j+1])
    except Exception:
        continue
    for d in docs:
        u = str(d.get("pdf") or "")
        if not u.startswith("http"):
            continue
        h = urllib.parse.urlparse(u).hostname or ""
        h = h.lower().strip(".")
        if h and "." in h:
            hosts.add(h)

# 常见厂商二级域名兜底：数据里出现 www.x.com 时也允许 x.com 及其子域
base = set()
for h in list(hosts):
    for p in ("www.", "cdn.", "dl.", "download.", "files."):
        if h.startswith(p) and len(h) > len(p) + 3:
            base.add(h[len(p):])
hosts |= base
hosts = sorted(hosts)
js = "// 自动生成：允许代理的源站白名单（来自说明书库实际域名）\nexport const ALLOWED_HOSTS = [%s];\n" % ",".join(json.dumps(h) for h in hosts)
open(OUT, "w", encoding="utf-8").write(js)
print("hosts.js: %d 个域名" % len(hosts))
