#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""从 build_docs.py 的品牌表自动扩充“自动发现”候选池。
已有品牌里资料偏少的（<80 份）也进入轮转，去官网补充新文档；
新品牌仍由 auto_brands.json 提供。每轮采集前刷新一次。
"""
import json, os, re

BASE = os.path.dirname(os.path.abspath(__file__))
os.chdir(BASE)

src = open("build_docs.py", encoding="utf-8").read()
pairs = re.findall(r'"([a-z0-9_]+)"\s*:\s*\{"b":"([^"]+)","page":"([^"]+)"[^}]*?"ty_default":"([^"]+)"', src)

base = []
try:
    base = json.load(open("auto_brands.json", encoding="utf-8"))
except Exception:
    pass
known = {x["key"] for x in base}
extra = []
for key, brand, page, typ in pairs:
    if key in known or not page.startswith("http"):
        continue
    try:
        n = len(json.load(open(key + "_manifest.json", encoding="utf-8")))
    except Exception:
        n = 0
    if n >= 80:
        continue
    extra.append({"key": key, "brand": brand, "home": page,
                  "type": typ or "产品手册", "_have": n})
extra.sort(key=lambda x: x["_have"])
for x in extra:
    x.pop("_have", None)
json.dump(extra, open("auto_brands_extra.json", "w", encoding="utf-8"),
          ensure_ascii=False, indent=1)
print("自动候选池扩充：新增 %d 个低覆盖品牌，总池 %d" % (len(extra), len(base) + len(extra)))
