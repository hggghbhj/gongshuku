#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""生成专题标签页（P1 标签体系）：把跨品牌的同类资料聚合成可收录的静态入口。

标签只做“主题聚合”，不改变文档本身字段；每篇文档可命中多个标签。
输出 /tags/ 索引、/tags/<slug> 页面、sitemap-tags.xml 和标签审计 JSON。
"""
import glob
import html
import json
import os
import re
import urllib.parse
from datetime import date

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DIST = os.path.join(ROOT, "dist")
OUT = os.path.join(DIST, "tags")
BASE = "https://gongshuku.pages.dev"
MAX_DOCS = 120
MIN_DOCS = 30

TAGS = [
    ("plc", "PLC 可编程控制器", r"PLC|可编程控制|S7-?\s?(?:1200|1500|300|200|400)|FX[0-9]|CP[12]|CJ[12]|CS1|NJ[0-9]|KV[0-9]|XD[0-9]|H3U|H5U|AM400|AM600|MICROLOGIX|CONTROLLOGIX|COMPACTLOGIX|MODICON|M221|M241|M251|M340|M580"),
    ("inverter", "变频器", r"变频器|变频|INVERTER|VFD|ACS\d|ATV\d|FR-?[A-Z]|VLT|FC\d{2,4}|GD\d{2,4}|MD\d{2,4}|SINE|GOODRIVE|AC\d{2,3}"),
    ("servo", "伺服与运动控制", r"伺服|SERVO|ASDA|SV\d|IS620|DA200|DA180|SDG|SGD|MAD|MINAS|Σ|SGM|PRONET|EDC|EL\d|DS5|运动控制|MOTION"),
    ("hmi", "HMI 触摸屏", r"触摸屏|人机界面|人机|HMI|DOP-?\d|MT\d{4}|TK\d{4}|CMT|MCGS|WEINVIEW|EASYBUILDER|PRO-?FACE|GP\d{3}|NS\d"),
    ("sensor", "传感器与编码器", r"传感器|SENSOR|光电开关|接近开关|光纤|编码器|ENCODER|温湿度|压力变送|液位|雷达|超声波|RFID|读码|条码"),
    ("relay", "继电器与低压电气", r"继电器|RELAY|接触器|断路器|空气开关|熔断器|浪涌|电涌|固态继电器|SSR|安全继电器"),
    ("power", "电源与 UPS", r"电源|POWER SUPPLY|UPS|开关电源|模块电源|DC-?DC|AC-?DC|稳压|变压器|电池"),
    ("comm", "工业通信与网络", r"通信|通讯|MODBUS|PROFINET|PROFIBUS|ETHERNET|ETHERNET/IP|CANOPEN|CAN总线|RS485|RS232|网关|协议转换|交换机|无线|LORA|4G|5G|WIFI"),
    ("cooling", "制冷与冷库", r"制冷|冷库|压缩机|冷凝|蒸发|化霜|空调|热泵|制冷剂|冷冻|冷藏|比泽尔|谷轮|丹佛斯|卡乐|精创|艾默生|DIXELL|COPELAND|BITZER|CAREL"),
    ("motor", "电机与减速机", r"电机|MOTOR|马达|主轴|步进|直线电机|伺服电机|减速机|减速电机"),
    ("pumpvalve", "泵阀与气动", r"泵|阀|气缸|气动|液压|电磁阀|蝶阀|球阀|闸阀|调节阀|执行器|过滤器"),
    ("instrument", "仪表与过程控制", r"仪表|温控器|温控表|记录仪|显示表|流量计|压力表|称重|天平|万用表|钳形表|示波器|信号隔离|隔离器|安全栅"),
    ("robot", "机器人与机械手", r"机器人|ROBOT|机械手|码垛|AGV|AMR|协作机器人|SCARA|六轴|四轴"),
    ("safety", "安全与防爆", r"安全|急停|光栅|安全门锁|防爆|安全继电器|安全PLC|SIL|CE认证|功能安全"),
    ("software", "软件与编程调试", r"软件|编程|组态|驱动|配置|调试|工具|GX WORKS|TIA|博途|TWINCAT|CODESYS|WINCC|组态王|LABVIEW|AUTOCAD|EPLAN"),
    ("drawing", "图纸与安装尺寸", r"图纸|尺寸图|接线图|电气图|CAD|DWG|DXF|外形图|安装尺寸"),
    ("ipc", "工控机与嵌入式", r"工控机|工业计算机|嵌入式|主板|单板|机箱|COM-HPC|PXI|背板|无风扇|工业电脑|BOX PC|PANEL PC|INDUSTRIAL PC"),
    ("io", "IO 模块与连接器", r"IO模块|I/O|远程IO|端子|连接器|接插件|电缆|线缆|航空插头|集线器|IO-LINK"),
    ("vision", "机器视觉", r"视觉|相机|镜头|光源|图像|读码|OCR|条码|CCD|CMOS|MACHINE VISION"),
    ("test", "测试与测量", r"测试|测量|示波器|万用表|钳形表|信号发生器|频谱|电源分析|LCR|耐压|绝缘电阻"),
]
TAG_MAP = {slug: (name, re.compile(pat, re.I)) for slug, name, pat in TAGS}


def esc(s):
    return html.escape(str(s or ""), quote=True)


def load_docs():
    docs = []
    for fp in sorted(glob.glob(os.path.join(DIST, "data", "docs-*.js"))):
        try:
            txt = open(fp, encoding="utf-8").read()
            i, j = txt.find("["), txt.rfind("]")
            if i >= 0 and j > i:
                docs.extend(json.loads(txt[i:j + 1]))
        except Exception as e:
            print("读取失败", fp, e)
    return docs


def tags_of(d):
    text = " ".join(str(d.get(k) or "") for k in ("t", "kw", "b", "ty"))
    return [slug for slug, (_, rx) in TAG_MAP.items() if rx.search(text)]


def doc_url(d):
    q = urllib.parse.urlencode({
        "pdf": d.get("pdf") or "", "t": d.get("t") or "",
        "b": d.get("b") or "", "ty": d.get("ty") or "",
        "d": d.get("d") or "", "size": d.get("size") or "",
        "l": d.get("l") or "", "v": d.get("v") or "",
        "pages": d.get("pages") or "",
    })
    return "/doc?" + q


def host_label(pdf):
    try:
        h = urllib.parse.urlparse(str(pdf or "")).hostname or ""
        h = h.replace("www.", "")
        return h or ("站内 PDF" if str(pdf or "").startswith("/pdfs/") else "PDF")
    except Exception:
        return "PDF"


def render_tag(slug, name, docs, all_counts):
    docs = sorted(docs, key=lambda d: (str(d.get("d") or ""), str(d.get("t") or "")), reverse=True)
    total = len(docs)
    docs = docs[:MAX_DOCS]
    brands = {}
    types = {}
    for d in docs:
        if d.get("b"):
            brands[d["b"]] = brands.get(d["b"], 0) + 1
        if d.get("ty"):
            types[d["ty"]] = types.get(d["ty"], 0) + 1
    brand_txt = " / ".join("%s %d" % (k, v) for k, v in sorted(brands.items(), key=lambda kv: -kv[1])[:5])
    type_txt = " / ".join("%s %d" % (k, v) for k, v in sorted(types.items(), key=lambda kv: -kv[1])[:5])
    cards = []
    for d in docs:
        badges = []
        if d.get("b"):
            badges.append('<i class="b">%s</i>' % esc(d["b"]))
        if d.get("pages"):
            badges.append('<i>%s 页</i>' % esc(d["pages"]))
        badges.append('<i class="src">%s</i>' % esc(host_label(d.get("pdf"))))
        cards.append(
            '<a class="doc" href="%s"><b>%s</b><span>%s%s</span><em>%s</em></a>' % (
                esc(doc_url(d)), esc(d.get("t") or "说明书"),
                esc(d.get("ty") or "资料"),
                (" · " + esc(d.get("d"))) if d.get("d") else "",
                "".join(badges),
            )
        )
    title = "%s说明书 PDF 下载_工书库" % name
    desc = "工书库%s专题，收录 %d 份相关资料，覆盖 %s。支持在线阅读与下载。" % (
        name, total, brand_txt or "多个品牌")
    page_url = "%s/tags/%s" % (BASE, slug)
    others = "".join(
        '<a href="/tags/%s">%s <span>%d</span></a>' % (esc(k), esc(v[0]), all_counts.get(k, 0))
        for k, v in TAG_MAP.items() if k != slug and all_counts.get(k, 0) >= MIN_DOCS
    )
    return '''<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>%s</title><meta name="description" content="%s"><link rel="canonical" href="%s"><link rel="icon" href="/favicon.svg">
<meta property="og:title" content="%s"><meta property="og:description" content="%s"><meta property="og:url" content="%s">
<style>
:root{--bg:#f4f7fb;--card:#fff;--ink:#17212b;--sub:#607080;--line:#dde5ec;--brand:#0b63ce}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:14px/1.65 -apple-system,BlinkMacSystemFont,"Microsoft YaHei",sans-serif}
.wrap{max-width:980px;margin:0 auto;padding:20px 14px 50px}a{color:inherit;text-decoration:none}
.crumb{font-size:12px;color:#8a9aa8;margin-bottom:14px}.crumb a{color:var(--brand)}
.hero{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:20px;margin-bottom:16px}
h1{font-size:23px;margin:0 0 8px}.meta{color:var(--sub);font-size:13px}.types{color:#8a4b0c;font-size:12px;margin-top:6px}
.grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px}.doc{display:block;background:var(--card);border:1px solid var(--line);border-radius:10px;padding:11px 13px;min-width:0}
.doc:hover{border-color:#9dc3ef;background:#f8fbff}.doc b{display:block;font-size:13px;line-height:1.45;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.doc span{display:block;color:#8a9aa8;font-size:11px;margin-top:4px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.doc em{display:flex;gap:4px;flex-wrap:wrap;margin-top:6px;font-style:normal}.doc i{font-style:normal;font-size:10px;color:#607080;background:#f0f4f8;border-radius:4px;padding:1px 5px}
.doc i.b{color:#8a4b0c;background:#fff3e5}.doc i.src{color:#607080;background:#f7f9fb}
.others{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:12px 14px;margin-top:16px;display:flex;flex-wrap:wrap;gap:8px 16px;font-size:12px}
.others b{width:100%%;font-size:12px;color:#8a9aa8;font-weight:400}.others a span{color:#8a9aa8;font-size:11px}
.more{display:inline-block;margin-top:16px;color:var(--brand);font-size:13px}.foot{text-align:center;color:#8a9aa8;font-size:11px;margin-top:26px}
@media(max-width:560px){.grid{grid-template-columns:1fr}h1{font-size:20px}.hero{padding:16px}}
</style></head><body><div class="wrap">
<div class="crumb"><a href="/">工书库</a> / <a href="/tags/">专题标签</a> / <span>%s</span></div>
<div class="hero"><h1>%s</h1><div class="meta">共 %d 份资料 · 覆盖 %d 个品牌%s</div><div class="types">%s%s</div></div>
<div class="grid">%s</div>
<a class="more" href="/?q=%s">在搜索中继续筛选 %s ›</a>
<div class="others"><b>其他专题</b>%s</div>
<div class="foot">资料来自厂商官网或公开渠道，版权归原厂商所有。专题由标题与关键词自动归类，可能有个别误归。</div>
</div></body></html>''' % (
        esc(title), esc(desc), page_url, esc(title), esc(desc), page_url,
        esc(name), esc(name), total, len(brands), (" · 本页展示 %d 份" % len(docs)) if total > len(docs) else "",
        esc(type_txt), (" · " + esc(brand_txt)) if brand_txt else "",
        "".join(cards), urllib.parse.quote(name), esc(name), others,
    )


def render_index(counts):
    items = []
    for slug, name, _ in TAGS:
        if counts.get(slug, 0) < MIN_DOCS:
            continue
        items.append('<a class="item" href="/tags/%s" data-k="%s"><b>%s</b><span>%d 份资料</span></a>' % (
            esc(slug), esc((slug + " " + name).lower()), esc(name), counts[slug]))
    return '''<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>专题标签_工书库</title><meta name="description" content="工书库专题标签，按 PLC、变频器、伺服、触摸屏、制冷、通信等主题查找工业说明书。">
<link rel="canonical" href="%s/tags/"><link rel="icon" href="/favicon.svg"><style>
:root{--bg:#f4f7fb;--card:#fff;--ink:#17212b;--line:#dde5ec;--brand:#0b63ce}*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:14px/1.6 -apple-system,"Microsoft YaHei",sans-serif}
.wrap{max-width:980px;margin:0 auto;padding:20px 14px 50px}a{color:inherit;text-decoration:none}h1{font-size:23px;margin-bottom:6px}.sub{color:#607080;font-size:13px;margin-bottom:14px}
input{width:100%%;padding:12px 15px;border:1px solid var(--line);border-radius:10px;font-size:14px;margin-bottom:16px;outline:none}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(230px,1fr));gap:8px}.item{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:11px 13px}.item:hover{border-color:#9dc3ef}
.item b{display:block;font-size:13px}.item span{color:#8a9aa8;font-size:11px}.crumb{font-size:12px;margin-bottom:12px}.crumb a{color:var(--brand)}
.empty{color:#8a9aa8;font-size:13px;display:none}
</style></head><body><div class="wrap"><div class="crumb"><a href="/">工书库</a> / 专题标签</div><h1>专题标签</h1>
<div class="sub">共 %d 个专题；按主题跨品牌查找资料。</div>
<input id="q" placeholder="筛选专题，如 PLC、变频器、制冷…" oninput="filter()"><div class="grid" id="grid">%s</div><div class="empty" id="empty">没有匹配的专题</div></div>
<script>function filter(){var q=(document.getElementById('q').value||'').trim().toLowerCase(),n=0;document.querySelectorAll('.item').forEach(function(el){var ok=!q||(el.getAttribute('data-k')||'').indexOf(q)>=0;el.style.display=ok?'':'none';if(ok)n++;});document.getElementById('empty').style.display=n?'none':'block';}</script>
</body></html>''' % (BASE, len(items), "".join(items))


def main():
    docs = load_docs()
    grouped = {slug: [] for slug, _, _ in TAGS}
    counts = {}
    no_tag = 0
    multi = []
    for d in docs:
        hits = tags_of(d)
        if not hits:
            no_tag += 1
        if len(hits) >= 4:
            multi.append({"pdf": d.get("pdf"), "title": d.get("t"), "tags": hits})
        for slug in hits:
            grouped[slug].append(d)
    for slug, rows in grouped.items():
        # 同一 PDF 只保留一份，避免重复记录把专题页撑大
        uniq = {}
        for d in rows:
            uniq[d.get("pdf") or d.get("t")] = d
        grouped[slug] = list(uniq.values())
        counts[slug] = len(grouped[slug])

    os.makedirs(OUT, exist_ok=True)
    for slug, name, _ in TAGS:
        if counts[slug] < MIN_DOCS:
            continue
        with open(os.path.join(OUT, slug + ".html"), "w", encoding="utf-8") as f:
            f.write(render_tag(slug, name, grouped[slug], counts))
    # 清理旧页
    valid = {slug + ".html" for slug, _, _ in TAGS if counts.get(slug, 0) >= MIN_DOCS}
    for fp in glob.glob(os.path.join(OUT, "*.html")):
        if os.path.basename(fp) != "index.html" and os.path.basename(fp) not in valid:
            os.remove(fp)
    open(os.path.join(OUT, "index.html"), "w", encoding="utf-8").write(render_index(counts))

    # 详情页标签 chips 用的轻量索引：仅收录达到专题页门槛的标签，避免死链
    doc_tags = {}
    for slug, name, _ in TAGS:
        if counts.get(slug, 0) < MIN_DOCS:
            continue
        for d in grouped[slug]:
            key = d.get("pdf")
            if not key:
                continue
            doc_tags.setdefault(key, []).append([slug, name])
    json.dump(doc_tags, open(os.path.join(DIST, "data", "doc_tags.json"), "w", encoding="utf-8"),
              ensure_ascii=False, separators=(",", ":"))

    audit = {
        "generated_at": date.today().isoformat(),
        "total": len(docs),
        "no_tag": no_tag,
        "multi_tag": len(multi),
        "tags": {slug: counts.get(slug, 0) for slug, _, _ in TAGS},
        "multi_tag_samples": multi[:20],
    }
    json.dump(audit, open(os.path.join(DIST, "data", "tag_audit.json"), "w", encoding="utf-8"),
              ensure_ascii=False, separators=(",", ":"))

    today = date.today().isoformat()
    out = ['<?xml version="1.0" encoding="UTF-8"?>',
           '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">',
           ' <url><loc>%s/tags/</loc><lastmod>%s</lastmod><changefreq>weekly</changefreq><priority>0.8</priority></url>' % (BASE, today)]
    for slug, name, _ in TAGS:
        if counts.get(slug, 0) >= MIN_DOCS:
            out.append(' <url><loc>%s/tags/%s</loc><lastmod>%s</lastmod><changefreq>weekly</changefreq><priority>%s</priority></url>' % (
                BASE, slug, today, "0.8" if counts[slug] >= 200 else "0.6"))
    out.append("</urlset>")
    open(os.path.join(DIST, "sitemap-tags.xml"), "w", encoding="utf-8").write("\n".join(out))
    print("专题页: %d 个，索引 1 个；无标签 %d，多标签 %d" % (
        sum(1 for s, _, _ in TAGS if counts.get(s, 0) >= MIN_DOCS), no_tag, len(multi)))


if __name__ == "__main__":
    main()
