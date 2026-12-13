#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""生成热门品类落地页（SEO）：变频器/温控器/压缩机/冷库等高频搜索词。
每页聚合该品类的品牌、代表型号、最新说明书，并提供站内搜索入口。
"""
import glob
import html
import json
import os
import re
import time
import urllib.parse

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DIST = os.path.join(ROOT, "dist")
DATA = os.path.join(DIST, "data")
OUT = os.path.join(DIST, "hot")
BASE = "https://gongshuku.pages.dev"
MAX_CARDS = 36

HOT = [
    ("变频器", ["变频器", "inverter", "frequency converter", "VFD"], "变频器是把工频电源变换为可变频率、可变电压的驱动装置，广泛用于风机、水泵、压缩机与输送线的调速节能。选型先看负载类型（恒转矩/平方转矩）、额定电流与过载能力，再看是否需要矢量控制、内置制动单元、通信口（Modbus RTU/Profibus/PROFINET）。"),
    ("温控器", ["温控器", "温度控制器", "temperature controller", "thermostat"], "温控器用于把温度信号与设定值比较后输出继电器、SSR 或 4-20mA 控制。落地时重点核对传感器分度号（PT100、K 型热电偶、NTC）、控制方式（ON/OFF、PID）与输出触点容量，冷库场景还要看化霜控制与告警输出。"),
    ("PLC", ["PLC", "可编程控制器", "programmable logic controller"], "PLC 是工业现场的控制核心，选型关注 I/O 点数、扫描速度、通信协议与扩展能力。替换老机型时，先确认编程口（RS232/RS485/以太网）、指令集兼容性与安装尺寸，再评估是否需要迁移程序。"),
    ("触摸屏", ["触摸屏", "HMI", "人机界面", "touch panel"], "触摸屏（HMI）负责人机交互与配方、报警、趋势显示。选型看尺寸、分辨率、串口/网口数量与所支持的 PLC 驱动，户外或潮湿环境需确认防护等级与工作温度。"),
    ("伺服", ["伺服", "servo", "伺服驱动器", "伺服电机"], "伺服系统由驱动器与电机组成，选型先算负载转矩、惯量与最高转速，再匹配编码器类型（增量/绝对值）与总线（脉冲、EtherCAT、CANopen）。调试时重点做刚性表与惯量辨识。"),
    ("传感器", ["传感器", "sensor", "接近开关", "光电开关"], "工业传感器包括接近、光电、压力、温度、流量等类型。选型关注检测距离、输出形式（NPN/PNP/模拟量）、防护等级与供电电压，强电磁环境优先选带屏蔽与滤波的型号。"),
    ("压缩机", ["压缩机", "compressor", "制冷压缩机", "scroll"], "制冷压缩机是冷库与空调系统的核心，选型依据蒸发/冷凝温度、制冷量、COP 与电源制式。半封闭活塞机适合中低温冷库，涡旋机多用于中高温与热泵，螺杆机用于大冷量场合。"),
    ("冷库", ["冷库", "cold storage", "冷库控制器", "化霜"], "冷库系统由压缩机组、蒸发器、膨胀阀与控制器组成。工程上要核对库温等级、化霜方式（电化霜/热气化霜）、融霜滴水时间与压缩机保护逻辑，避免频繁启停。"),
    ("冷凝器", ["冷凝器", "condenser", "冷凝机组"], "冷凝器把制冷剂热量排到环境，常见风冷、水冷与蒸发式。选型看换热量、迎风面积、风机功率与冬季防冻措施；脏堵与风量不足会直接抬高冷凝压力。"),
    ("蒸发器", ["蒸发器", "evaporator", "冷风机", "air cooler"], "蒸发器/冷风机负责库内降温，选型看换热量、翅片间距（低温库需大间距抗结霜）、除霜加热功率与风机射程，安装时注意回油与气流组织。"),
    ("风机", ["风机", "fan", "离心风机", "轴流风机"], "工业风机分离心、轴流、混流等，选型依据风量、全压、转速与噪声。变频调速时避开共振区，高温或腐蚀环境需匹配电机绝缘等级与叶轮材质。"),
    ("水泵", ["水泵", "water pump", "离心泵", "排污泵"], "水泵选型看流量-扬程曲线、效率区与 NPSH。变频恒压供水需配压力变送器与休眠逻辑，污水场景选无堵塞叶轮并留检修空间。"),
    ("减速机", ["减速机", "gearbox", "减速器", "reducer"], "减速机选型按输出转矩、速比、服务系数与安装方式。伺服配套常用行星减速机，重载输送多用硬齿面齿轮减速机，需核算径向力与热功率。"),
    ("流量计", ["流量计", "flow meter", "电磁流量计", "涡街"], "流量计分电磁、涡街、涡轮、质量流量等。电磁流量计要求介质导电，涡街适合蒸汽与气体，选型核对口径、量程比、衬里材质与直管段长度。"),
    ("压力变送器", ["压力变送器", "pressure transmitter", "压力传感器"], "压力变送器把压力转为 4-20mA/HART 信号。选型确认量程、过压能力、膜片材质（316L/哈氏合金）与过程连接，蒸汽场合需加冷凝圈。"),
    ("软启动器", ["软启动器", "soft starter", "软起动"], "软启动器通过晶闸管调压限制电机启动电流，适合水泵、风机、皮带机。选型按电机额定电流与启动次数，重载场合需评估启动时间与旁路接触器。"),
    ("电能表", ["电能表", "电表", "power meter", "多功能电力仪表"], "电能表/电力仪表用于计量与电能质量监测。选型看接线方式（单相/三相四线）、精度等级、通信协议（Modbus/DL/T645）与是否需要谐波测量。"),
    ("空压机", ["空压机", "air compressor", "螺杆空压机"], "空压机为气动系统提供气源，选型按排气量、排气压力与用气波动。螺杆机配储气罐与冷干机，变频机型适合用气量波动大的场景。"),
    ("工业机器人", ["工业机器人", "robot", "机械臂", "SCARA"], "工业机器人选型看负载、臂展、重复定位精度与节拍。落地需评估夹具、安全围栏、示教方式与周边设备通信（PLC/视觉）。"),
    ("液压", ["液压", "hydraulic", "液压泵", "液压阀"], "液压系统由泵、阀、缸与油箱组成。选型关注工作压力、流量、介质清洁度与散热；比例阀/伺服阀场合需配过滤与蓄能器。"),
]

SLUGS = {'变频器': 'inverter', '温控器': 'thermostat', 'PLC': 'plc', '触摸屏': 'hmi', '伺服': 'servo', '传感器': 'sensor', '压缩机': 'compressor', '冷库': 'cold-storage', '冷凝器': 'condenser', '蒸发器': 'evaporator', '风机': 'fan', '水泵': 'pump', '减速机': 'gearbox', '流量计': 'flowmeter', '压力变送器': 'pressure-transmitter', '软启动器': 'soft-starter', '电能表': 'power-meter', '空压机': 'air-compressor', '工业机器人': 'robot', '液压': 'hydraulic'}

BAD_HOSTS = ("gongkong.com",)


def esc(s):
    return html.escape(str(s or ""), quote=True)


def doc_url(d):
    q = urllib.parse.urlencode({"pdf": d.get("pdf", ""), "t": d.get("t", ""), "b": d.get("b", ""),
                                "ty": d.get("ty", ""), "d": d.get("d", ""), "pages": ""
                                , "v": d.get("v", ""), "l": d.get("l", "")})
    return "/doc?" + q


def load_docs():
    out = []
    for p in sorted(glob.glob(os.path.join(DATA, "docs-*.js"))):
        t = open(p, encoding="utf-8").read()
        out.extend(json.loads(t[t.find("["):t.rfind("]") + 1]))
    return out


def slug(s):
    if s in SLUGS:
        return SLUGS[s]
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


def match(d, words):
    blob = " ".join(str(d.get(k) or "") for k in ("t", "kw", "ty", "sum", "b")).lower()
    return any(w.lower() in blob for w in words)


def card(d):
    badges = [d.get("b") or "未知品牌", d.get("ty") or "资料"]
    if d.get("v"):
        badges.append(str(d["v"]))
    if d.get("l"):
        badges.append(str(d["l"]))
    return ('<a class="doc" href="%s"><b>%s</b><span>%s</span></a>' %
            (esc(doc_url(d)), esc(d.get("t") or "未命名资料"), esc(" · ".join(badges))))


def render(term, words, intro, docs, brands, brand_slugs):
    top = docs[:MAX_CARDS]
    brand_links = []
    for b, c in sorted(brands.items(), key=lambda kv: -kv[1])[:10]:
        s = brand_slugs.get(b)
        if s:
            brand_links.append('<a class="chip" href="/brands/%s">%s <i>%d</i></a>' % (esc(s), esc(b), c))
        else:
            brand_links.append('<span class="chip">%s <i>%d</i></span>' % (esc(b), c))
    latest = sorted(docs, key=lambda d: str(d.get("d") or ""), reverse=True)[:8]
    lat = "".join('<li><a href="%s">%s</a><em>%s</em></li>' % (
        esc(doc_url(d)), esc(d.get("t") or ""), esc(d.get("d") or "")) for d in latest)
    q = urllib.parse.quote(term)
    faq = [
        ("%s说明书在哪里下载？" % term, "工书库收录了 %d 份%s相关资料，可直接在线预览或跳转原厂 PDF；也可在站内搜索型号进一步筛选。" % (len(docs), term)),
        ("%s选型要看哪些参数？" % term, intro.split("。")[1] if "。" in intro else intro),
        ("没有找到型号怎么办？", "可以在站内「求书」提交品牌与型号，系统会记录需求并在采集到后于站内提示。"),
    ]
    faq_html = "".join("<details><summary>%s</summary><p>%s</p></details>" % (esc(a), esc(b)) for a, b in faq)
    ld = json.dumps({"@context": "https://schema.org", "@type": "FAQPage", "mainEntity": [
        {"@type": "Question", "name": a, "acceptedAnswer": {"@type": "Answer", "text": b}} for a, b in faq]}, ensure_ascii=False)
    title = "%s说明书下载_%s资料大全_工书库" % (term, term)
    desc = "工书库%s专题：收录 %d 份%s说明书、选型样本与安装手册，覆盖 %s 等品牌，支持在线预览。" % (
        term, len(docs), term, "、".join(list(sorted(brands, key=brands.get, reverse=True))[:4]) or "多个品牌")
    url = "%s/hot/%s" % (BASE, slug(term))
    return '''<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>%s</title><meta name="description" content="%s"><link rel="canonical" href="%s"><link rel="icon" href="/favicon.svg">
<style>
:root{--bg:#f4f7fb;--card:#fff;--ink:#17212b;--sub:#607080;--line:#dde5ec;--brand:#0b63ce}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:14px/1.7 -apple-system,"Microsoft YaHei",sans-serif}
.wrap{max-width:980px;margin:0 auto;padding:20px 14px 50px}a{color:inherit;text-decoration:none}
.crumb{font-size:12px;color:#8a9aa8;margin-bottom:12px}.crumb a{color:var(--brand)}
.hero{background:linear-gradient(135deg,#0b63ce,#0a8f8f);color:#fff;border-radius:14px;padding:24px 20px;margin-bottom:14px}
h1{font-size:24px;margin:0 0 10px}.hero p{margin:0;color:#e8f3ff;font-size:13px;line-height:1.8}
.sect{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:14px;margin-bottom:12px}
.sect h2{font-size:15px;margin:0 0 10px}.chips{display:flex;flex-wrap:wrap;gap:6px}
.chip{background:#f2f7fd;border:1px solid #dbe9f8;border-radius:20px;padding:4px 10px;font-size:12px;color:#0b63ce}
.chip i{font-style:normal;color:#8a9aa8}
.grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px}
.doc{border:1px solid var(--line);border-radius:9px;padding:9px 11px;background:#fff;min-width:0}
.doc:hover{border-color:#9dc3ef;background:#f8fbff}.doc b{display:block;font-size:13px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.doc span{display:block;color:#8a9aa8;font-size:11px;margin-top:3px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.latest li{display:flex;justify-content:space-between;gap:10px;padding:6px 0;border-bottom:1px dashed #eef2f6;font-size:13px}
.latest li a{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.latest em{color:#8a9aa8;font-style:normal;font-size:11px;flex:none}
details{border-top:1px solid #eef2f6;padding:8px 0;font-size:13px}summary{cursor:pointer;font-weight:600}details p{color:var(--sub);margin:6px 0 0}
.cta{display:flex;gap:10px;flex-wrap:wrap;margin-top:4px}.cta a{background:var(--brand);color:#fff;border-radius:9px;padding:9px 16px;font-size:13px}
.cta a.ghost{background:#fff;color:var(--brand);border:1px solid #bcd7f4}
.foot{text-align:center;color:#8a9aa8;font-size:11px;margin-top:24px}
@media(max-width:560px){.grid{grid-template-columns:1fr}h1{font-size:20px}.hero{padding:18px 16px}}
</style><script type="application/ld+json">%s</script></head><body><div class="wrap">
<div class="crumb"><a href="/">工书库</a> / <a href="/hot/">品类专题</a> / <span>%s</span></div>
<div class="hero"><h1>%s说明书与资料专题</h1><p>%s</p></div>
<div class="sect"><h2>覆盖品牌</h2><div class="chips">%s</div></div>
<div class="sect"><h2>最新资料</h2><ul class="latest" style="list-style:none;margin:0;padding:0">%s</ul></div>
<div class="sect"><h2>%s 说明书（%d 份）</h2><div class="grid">%s</div></div>
<div class="sect"><h2>常见问题</h2>%s</div>
<div class="sect"><h2>继续查找</h2><div class="cta"><a href="/?q=%s">搜索「%s」</a><a class="ghost" href="/hot/">全部品类专题</a><a class="ghost" href="/request">求书</a></div></div>
<div class="foot">资料来自厂商官网或公开渠道，版权归原厂商所有。</div>
</div></body></html>''' % (
        esc(title), esc(desc), url, ld, esc(term), esc(term), esc(intro), "".join(brand_links), lat,
        esc(term), len(docs), "".join(card(d) for d in top), faq_html, q, esc(term))


def render_index(items):
    rows = "".join('<a class="item" href="/hot/%s" data-k="%s"><b>%s</b><span>%d 份 · %s</span></a>' % (
        esc(slug(t)), esc(t.lower()), esc(t), n, esc(b)) for t, n, b in items)
    return '''<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>工业品类专题_说明书大全_工书库</title><meta name="description" content="按品类浏览工业说明书：变频器、温控器、PLC、压缩机、冷库、传感器等。"><link rel="canonical" href="%s/hot/"><link rel="icon" href="/favicon.svg">
<style>:root{--bg:#f4f7fb;--card:#fff;--line:#dde5ec;--brand:#0b63ce}*{box-sizing:border-box}body{margin:0;background:var(--bg);font:14px/1.6 -apple-system,"Microsoft YaHei",sans-serif;color:#17212b}
.wrap{max-width:980px;margin:0 auto;padding:22px 14px 50px}a{color:inherit;text-decoration:none}h1{font-size:23px;margin:0 0 6px}.sub{color:#607080;font-size:13px;margin-bottom:16px}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(200px,1fr));gap:8px}.item{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:12px 14px}.item:hover{border-color:#9dc3ef}
.item b{display:block;font-size:15px}.item span{color:#8a9aa8;font-size:11px}.crumb{font-size:12px;margin-bottom:12px}.crumb a{color:var(--brand)}</style></head><body><div class="wrap">
<div class="crumb"><a href="/">工书库</a> / 品类专题</div><h1>工业品类专题</h1><div class="sub">按品类浏览说明书、选型样本与安装手册，共 %d 个专题。</div>
<div class="grid">%s</div></div></body></html>''' % (BASE, len(items), rows)


def main():
    docs = load_docs()
    try:
        brand_slugs = json.load(open(os.path.join(DATA, "brand_slugs.json"), encoding="utf-8"))
    except Exception:
        brand_slugs = {}
    os.makedirs(OUT, exist_ok=True)
    items = []
    total = 0
    for term, words, intro in HOT:
        hits = [d for d in docs if match(d, words)]
        if len(hits) < 20:
            continue
        brands = {}
        for d in hits:
            b = d.get("b") or ""
            if b:
                brands[b] = brands.get(b, 0) + 1
        open(os.path.join(OUT, slug(term) + ".html"), "w", encoding="utf-8").write(
            render(term, words, intro, hits, brands, brand_slugs))
        top_b = " / ".join(x[0] for x in sorted(brands.items(), key=lambda kv: -kv[1])[:2])
        items.append((term, len(hits), top_b))
        total += len(hits)
        print("  %s: %d 份" % (term, len(hits)))
    valid = {slug(t) + ".html" for t, _, _ in items}
    for fp in glob.glob(os.path.join(OUT, "*.html")):
        if os.path.basename(fp) != "index.html" and os.path.basename(fp) not in valid:
            os.remove(fp)
    open(os.path.join(OUT, "index.html"), "w", encoding="utf-8").write(render_index(items))
    today = time.strftime("%Y-%m-%d")
    sm = ['<?xml version="1.0" encoding="UTF-8"?>', '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">',
          ' <url><loc>%s/hot/</loc><lastmod>%s</lastmod><changefreq>weekly</changefreq><priority>0.9</priority></url>' % (BASE, today)]
    for t, n, _ in items:
        sm.append(' <url><loc>%s/hot/%s</loc><lastmod>%s</lastmod><changefreq>weekly</changefreq><priority>0.8</priority></url>' % (BASE, slug(t), today))
    sm.append("</urlset>")
    open(os.path.join(DIST, "sitemap-hot.xml"), "w", encoding="utf-8").write("\n".join(sm))
    print("品类专题: %d 页，文档命中合计 %d，sitemap %d 条" % (len(items), total, len(items) + 1))


if __name__ == "__main__":
    main()
