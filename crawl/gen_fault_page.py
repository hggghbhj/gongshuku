#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""由 dist/data/faults.json 生成静态速查页 dist/faults.html（单页，无依赖）。"""
import json, os, re, html

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "dist", "data", "faults.json")
OUT = os.path.join(ROOT, "dist", "faults.html")

def variants(code):
    c = str(code).strip().upper().replace(" ", "")
    bare = re.sub(r"[.\-_/]", "", c)
    out = {c, bare}
    m = re.match(r"^([A-Z]{0,4})0*(\d{1,4})$", bare)
    if m:
        pre, num = m.group(1), m.group(2)
        out.add(pre + num); out.add(pre + num.zfill(4)); out.add(pre + num.zfill(3))
        if not pre: out.add(num)
        if pre:
            out.add(pre + "." + num); out.add(pre + "-" + num)
        else:
            out.add(num)
    return sorted(x for x in out if x)

STYLE = """
:root{--ink:#111827;--sub:#6b7280;--line:#e5e7eb;--bg:#f7f8fa}
*{box-sizing:border-box}
body{margin:0;font:15px/1.6 -apple-system,BlinkMacSystemFont,"PingFang SC","Microsoft YaHei",sans-serif;color:var(--ink);background:var(--bg)}
header{padding:18px 16px 12px;background:#fff;border-bottom:1px solid var(--line);position:sticky;top:0;z-index:5}
h1{margin:0 0 4px;font-size:19px}
.meta{color:var(--sub);font-size:13px}
input{width:100%;margin-top:10px;padding:10px 12px;border:1px solid var(--line);border-radius:10px;font-size:15px;outline:none}
input:focus{border-color:#2563eb}
main{padding:12px 16px 40px;max-width:980px;margin:0 auto}
.card{background:#fff;border:1px solid var(--line);border-radius:12px;padding:14px;margin-bottom:12px}
.card h2{margin:0;font-size:16px;display:flex;align-items:center;gap:8px}
.card h2 em{font-style:normal;font-size:12px;color:var(--sub);font-weight:400}
.src{margin:2px 0 10px;color:var(--sub);font-size:12px}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(150px,1fr));gap:8px}
.fc{display:flex;flex-direction:column;gap:2px;padding:8px 10px;border:1px solid var(--line);border-radius:9px;text-decoration:none;color:inherit;background:#fcfcfd}
.fc:hover{border-color:#2563eb;background:#f5f8ff}
.fc b{font-size:14px;color:#1d4ed8}
.fc span{font-size:12px;color:var(--sub);overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.hide{display:none}
a.back{float:right;font-size:13px;color:#2563eb;text-decoration:none}
"""

def main():
    d = json.load(open(DATA, encoding="utf-8"))
    docs = d.get("docs", [])
    total = sum(len(x.get("faults", [])) for x in docs)
    parts = ["<!doctype html><html lang=\"zh-CN\"><head><meta charset=\"utf-8\">",
             "<meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">",
             "<title>故障码速查 · 工书库</title><style>%s</style></head><body>" % STYLE,
             "<header><a class=\"back\" href=\"/\">← 返回搜索</a><h1>故障码速查</h1>",
             "<div class=\"meta\">共 %d 个故障/报警码，覆盖 %d 份手册 · 点任意码直达对应页面 · <a href=\"/fault/\" style=\"color:#2563eb\">按型号看故障码详情 ›</a></div>" % (total, len(docs)),
             "<input id=\"q\" placeholder=\"输入故障码，如 F0007 / A793 / 7580 / Err07 / ocA\"></header><main id=\"list\">"]
    for doc in docs:
        fs = doc.get("faults", [])
        label = (doc.get("b", "") + " " + doc.get("m", "")).strip()
        parts.append("<section class=\"card\" data-model=\"%s\"><h2>%s<em>%d 个码</em></h2>" % (
            html.escape(doc.get("m", "")), html.escape(label), len(fs)))
        parts.append("<p class=\"src\">%s</p><div class=\"grid\">" % html.escape(doc.get("t", "")))
        for f in fs:
            href = "mreader?pdf=%s&title=%s&brand=%s&page=%s" % (
                html.escape(doc.get("pdf", ""), quote=True), html.escape(doc.get("t", ""), quote=True),
                html.escape(doc.get("b", ""), quote=True), f.get("pg", 1))
            parts.append("<a class=\"fc\" href=\"%s\"><b>%s</b><span>%s</span></a>" % (
                href, html.escape(str(f.get("c", ""))), html.escape(str(f.get("n", "")))))
        parts.append("</div></section>")
    parts.append("</main><script>"
                 "var q=document.getElementById('q'),cs=[].slice.call(document.querySelectorAll('.fc'));"
                 "q.addEventListener('input',function(){var v=q.value.trim().toUpperCase();"
                 "document.querySelectorAll('.card').forEach(function(c){c.classList.remove('hide')});"
                 "cs.forEach(function(a){var t=a.textContent.toUpperCase();a.style.display=(!v||t.indexOf(v)>=0)?'':'none'});"
                 "document.querySelectorAll('.card').forEach(function(c){var any=[].some.call(c.querySelectorAll('.fc'),function(a){return a.style.display!=='none'});c.classList.toggle('hide',!any)});});var q0=new URLSearchParams(location.search).get('q');if(q0){q.value=q0;q.dispatchEvent(new Event('input'));}"
                 "</script></body></html>")
    open(OUT, "w", encoding="utf-8").write("".join(parts))
    print("faults.html:", total, "codes /", len(docs), "docs")

if __name__ == "__main__":
    main()
