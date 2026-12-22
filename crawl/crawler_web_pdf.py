#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""开放式 PDF 发现采集器（Bing filetype:pdf）
不依赖预先配置品牌：按工业品类关键词搜索公开 PDF，解析结果标题与链接，
只收厂家官网/正规站点的可访问 PDF，自动推断品牌后写入 manifest。
每轮只跑少量关键词，结果去重并记录，适合定时任务长期滚雪球。
用法：python3 crawler_web_pdf.py --queries 4 --limit 25
"""
import argparse, html, json, os, re, time, urllib.parse, urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone, timedelta

import crawler_generic as cg

BASE = os.path.dirname(os.path.abspath(__file__))
os.chdir(BASE)
STATE_FILE = "web_pdf_state.json"
META_FILE = "auto_brands_meta.json"
BJ = timezone(timedelta(hours=8))
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"

QUERIES = [
    "变频器 说明书 filetype:pdf",
    "温控器 说明书 filetype:pdf",
    "传感器 说明书 filetype:pdf",
    "流量计 说明书 filetype:pdf",
    "减速机 说明书 filetype:pdf",
    "水泵 说明书 filetype:pdf",
    "制冷压缩机 选型手册 pdf",
    "冷库 控制器 说明书 pdf",
    "冷凝器 蒸发器 技术手册 pdf",
    "工业风机 选型样本 pdf",
    "伺服驱动器 用户手册 pdf",
    "PLC 编程手册 pdf",
    "触摸屏 用户手册 pdf",
    "软启动器 说明书 pdf",
    "电能表 说明书 pdf",
    "压力变送器 选型样本 pdf",
    "接近开关 产品手册 pdf",
    "液压泵 样本 pdf",
    "空压机 说明书 pdf",
    "工业机器人 操作手册 pdf",
    "制冷机组 说明书 pdf",
    "冷水机组 选型样本 pdf",
    "工业除湿机 说明书 pdf",
    "冷冻冷藏 控制器 说明书 pdf",
    "PLC 模块 用户手册 filetype:pdf",
    "伺服电机 选型手册 pdf",
    "工业触摸屏 说明书 filetype:pdf",
    "压力传感器 说明书 filetype:pdf",
]

# 第三方搜索源：Bing 结果页里的官网/下载中心页，再向下抓一层 PDF。
# 直接搜 filetype:pdf 常被引擎改写，改成“搜页面 + 页面内取 PDF”更稳。
PAGE_SKIP = ("bing.com","microsoft.com","msn.com","baidu.com","zhihu.com","sohu.com",
             "sina.com","bilibili.com","youtube.com","facebook.com","linkedin.com")

# 已知厂商域名 -> 品牌（用于提升品牌名质量，不在表里的走标题推断）
DOMAIN_BRANDS = {
    "eaton.com.cn": "伊顿", "eaton.com": "伊顿",
    "delixidrive.com": "德力西变频器", "delixi.com": "德力西",
    "xjstore.net": "信捷电气", "xinje.com": "信捷电气",
    "schneider-electric.cn": "施耐德", "se.com": "施耐德",
    "siemens.com": "西门子", "siemens.com.cn": "西门子",
    "omron.com": "欧姆龙", "omron.com.cn": "欧姆龙",
    "festo.com": "费斯托", "festo.com.cn": "费斯托",
    "smc.com": "SMC", "smc.com.cn": "SMC",
    "sick.com": "SICK", "sick.com.cn": "SICK",
    "balluff.com": "巴鲁夫", "balluff.com.cn": "巴鲁夫",
    "ifm.com": "易福门",
    "turck.com": "图尔克", "turck.com.cn": "图尔克",
    "pepperl-fuchs.com": "倍加福",
    "cognex.com": "康耐视", "cognex.cn": "康耐视",
    "keyence.com": "基恩士", "keyence.com.cn": "基恩士",
    "yaskawa.com": "安川", "yaskawa.com.cn": "安川",
    "mitsubishielectric.com": "三菱电机", "mitsubishielectric.com.cn": "三菱电机",
    "fujielectric.com": "富士电机", "fujielectric.com.cn": "富士电机",
    "panasonic.com": "松下", "panasonic.cn": "松下",
    "delta-china.com.cn": "台达电子", "deltaww.com": "台达电子",
    "inovance.com": "汇川技术",
    "veichi.com": "伟创电气", "veichi.cn": "伟创电气",
    "invt.com.cn": "英威腾",
    "sinee.cn": "正弦电气",
    "hcfa.cn": "禾川科技",
    "leisai.com": "雷赛智能",
    "moons.com.cn": "鸣志",
    "meanwell.com": "明纬电源", "meanwell.com.cn": "明纬电源",
    "mornsun.cn": "金升阳",
    "gclsi.com": "协鑫集成",
    "hanbell.com.cn": "汉钟精机",
    "bitzer.de": "比泽尔",
    "danfoss.com": "丹佛斯", "danfoss.cn": "丹佛斯",
    "copeland.com": "谷轮",
    "carrier.com": "开利",
    "trane.com": "特灵",
    "daikin.com.cn": "大金空调",
    "hitachi.com": "日立",
    "abb.com": "ABB",
    "rockwellautomation.com": "罗克韦尔",
    "schmersal.com": "施迈赛",
    "leuze.com": "劳易测",
    "baumer.com": "堡盟",
    "wenglor.com": "威格勒",
    "datalogic.com": "得利捷",
    "zebra.com": "斑马",
    "honeywell.com": "霍尼韦尔",
    "weidmueller.com": "魏德米勒", "weidmueller.com.cn": "魏德米勒",
    "phoenixcontact.com": "菲尼克斯",
    "wago.com": "万可",
    "rittal.com": "威图",
    "pilz.com": "皮尔兹",
    "kacon.com": "凯昆",
    "autonics.com": "奥托尼克斯",
    "hanyoung.com": "韩荣",
    "ls-electric.com": "LS电气",
    "samkoon.com": "显控科技",
    "flexem.com": "繁易电子",
    "mcgs.com.cn": "昆仑通态",
    "weintek.com": "威纶通",
    "fatek.com": "永宏电机",
    "kinco.cn": "步科",
    "yudian.com": "宇电",
    "sommy.com.cn": "索美",
    "willhi.com": "威尔海",
    "estun.com": "埃斯顿",
    "siko-global.cn": "SIKO",
    "siko-global.com": "SIKO",
    "willhi.com": "威尔海",
    "sommy.com.cn": "索美",
    "yudian.com": "宇电",
}

BAD_HOSTS = (
    "offer-product.oss", "book118.com", "docin.com", "doc88.com", "360doc.com",
    "baidu.com", "taobao.com", "tmall.com", "jd.com", "1688.com", "renrendoc.com",
    "wenku.", "zhihu.com", "sohu.com", "sina.com", "bilibili.com", "youtube.com",
    "facebook.com", "linkedin.com", "pinterest.com", "scribd.com", "manualslib.com",
    "manualsbrain.com", "manualzz.com", "usermanual.wiki", "pdfcoffee.com",
    "dokumen.pub", "vdocuments", "studylib.net", "coursehero.com",
    "tup.tsinghua.edu.cn", "tsinghua.edu.cn",
)
CERT = re.compile(r"证书|认证|certif|rohs|reach|\biso\b|\bul\b|\bcb\b|专利|patent|msds|sds", re.I)
JUNK = re.compile(r"case[\s_-]*study|success[\s_-]*story|impact[\s_-]*report|annual[\s_-]*report|sustainability|investor|press[\s_-]*release|news[\s_-]*release|blog|career|privacy|terms[\s_-]*of[\s_-]*use|案例|成功案例|新闻|招聘|隐私|年报|社会责任", re.I)
GENERIC_TITLE = re.compile(r"^(pdf|下载|点击下载|说明书|用户手册|使用手册|产品手册|手册)$", re.I)


def now_str():
    return datetime.now(BJ).strftime("%Y-%m-%d %H:%M:%S")


def load(path, default):
    try:
        return json.load(open(path, encoding="utf-8"))
    except Exception:
        return default


def slug(host):
    return re.sub(r"[^a-z0-9]+", "_", host.lower()).strip("_")[:48]


def bing_search(query, first=1):
    url = "https://www.bing.com/search?q=%s&count=30&first=%d" % (urllib.parse.quote(query), first)
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8"})
    with urllib.request.urlopen(req, timeout=25) as r:
        return r.read().decode("utf-8", "ignore")


def clean_title(t):
    t = html.unescape(re.sub(r"<[^>]+>", "", t or "")).strip()
    t = re.sub(r"\s*[-–|_]\s*(PDF|pdf).*$", "", t).strip()
    t = re.sub(r"\s+", " ", t)
    return t[:110]


def parse_results(page):
    out = []
    for block in re.findall(r'<li class="b_algo".*?</li>', page, re.S):
        tm = re.search(r"<h2[^>]*>.*?<a[^>]*>(.*?)</a>", block, re.S)
        title = clean_title(tm.group(1)) if tm else ""
        urls = re.findall(r'https?://[^"\'\s<>]+?\.pdf(?:\?[^"\'\s<>]*)?', block, re.I)
        # Bing 跳转链接里的 base64 目标
        for enc in re.findall(r"[?&]u=a1([A-Za-z0-9_\-]+)", block):
            try:
                import base64
                raw = base64.urlsafe_b64decode(enc + "=" * (-len(enc) % 4)).decode("utf-8", "ignore")
                if raw.lower().split("?")[0].endswith(".pdf"):
                    urls.append(raw)
            except Exception:
                pass
        for u in urls:
            u = html.unescape(u).rstrip(").,;\"'")
            out.append((u, title))
    return out


def brand_for(host, title, url):
    h = host.lower()
    for d, b in DOMAIN_BRANDS.items():
        if h == d or h.endswith("." + d):
            return b
    # 从标题里取“XX电气/科技/自动化……”这类品牌名
    m = re.match(r"([\u4e00-\u9fa5A-Za-z]{2,10}?(?:电气|电子|科技|自动化|电机|电控|仪表|传感|控制|集团|股份|压缩机|空调|电源))", title or "")
    if m:
        return m.group(1)
    # 文件名里常见的“品牌+型号”
    fn = urllib.parse.unquote(urllib.parse.urlparse(url).path.split("/")[-1])
    m = re.match(r"([\u4e00-\u9fa5]{2,8})(?=[A-Z]{1,4}\d|[A-Za-z]+\d)", fn)
    if m:
        return m.group(1)
    # 未知域名：用域名首段做品牌名，避免大量站点被塞进“其他品牌”
    host = urllib.parse.urlparse(url).hostname or ""
    label = re.sub(r"^www\.", "", host).split(".")[0]
    label = re.sub(r"[-_]+", " ", label).strip()
    if label and len(label) >= 3 and not re.fullmatch(r"(com|cn|net|org|global|china)", label, re.I):
        return label.upper() if label.isascii() and len(label) <= 6 else label
    return "其他品牌"


def existing_urls():
    seen = set()
    for fn in os.listdir("."):
        if not fn.endswith("_manifest.json"):
            continue
        for x in load(fn, []):
            if isinstance(x, dict) and x.get("url"):
                seen.add(x["url"])
    seen.update(load("web_pdf_seen.json", []))
    return seen


def parse_result_pages(page, max_pages=12):
    """从 Bing 结果里取“可能是官网/下载中心”的结果页链接。"""
    out = []
    for m in re.finditer(r'<h2[^>]*>\s*<a[^>]*href="([^"]+)"', page, re.I):
        u = html.unescape(m.group(1))
        if not u.startswith("http"):
            continue
        host = (urllib.parse.urlparse(u).hostname or "").lower()
        if not host or any(b in host for b in PAGE_SKIP):
            continue
        if u not in out:
            out.append(u)
        if len(out) >= max_pages:
            break
    return out


def harvest_pdfs_from_pages(page_urls, deadline, per_page=40):
    """抓结果页正文里的 PDF 直链（下载中心/产品页通常直接挂 PDF）。"""
    found, seen = [], set()
    for pu in page_urls:
        if time.time() > deadline:
            break
        try:
            req = urllib.request.Request(pu, headers={"User-Agent": UA, "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8"})
            with urllib.request.urlopen(req, timeout=18) as r:
                if "html" not in (r.headers.get("Content-Type") or "").lower():
                    continue
                body = r.read(900000).decode("utf-8", "ignore")
        except Exception:
            continue
        hits = 0
        for m in re.finditer(r'["\']([^"\']+?\.pdf(?:\?[^"\']*)?)["\']', body, re.I):
            raw = html.unescape(m.group(1))
            u = urllib.parse.urljoin(pu, raw)
            if not u.startswith("http") or u in seen:
                continue
            seen.add(u)
            found.append((u, ""))
            hits += 1
            if hits >= per_page:
                break
    return found


LANG_WORD = re.compile(r"\b(ZH|CN|EN|DE|ES|IT|FR|PT|RU|JP|KR|中文|英文|德语|法语|西班牙语|意大利语)\b", re.I)


def _title_stem(name):
    return LANG_WORD.sub("", name).strip(" -_·")


def validate(items, limit):
    picked = []
    picked_stems = {}
    ex = ThreadPoolExecutor(max_workers=8)
    futs = {ex.submit(cg.head_pdf, u): (u, t) for u, t in items}
    try:
        for fu in as_completed(futs):
            u, title = futs[fu]
            try:
                ok, size = fu.result()
            except Exception:
                ok, size = False, 0
            if not ok or size < 20000 or size > 80 * 1024 * 1024:
                continue
            host = urllib.parse.urlparse(u).hostname or ""
            brand = brand_for(host, title, u)
            name = clean_title(title)
            if not name or GENERIC_TITLE.match(name) or len(name) < 4:
                fn = urllib.parse.unquote(urllib.parse.urlparse(u).path.split("/")[-1])
                name = re.sub(r"\.pdf$", "", fn, flags=re.I).replace("_", " ").replace("-", " ")
            if len(name) < 4:
                name = brand + " 产品资料"
            stem = (brand, _title_stem(name).lower()[:50])
            if stem in picked_stems and picked_stems[stem] >= 2:
                continue
            picked_stems[stem] = picked_stems.get(stem, 0) + 1
            key = "web_" + slug(host)
            picked.append({"key": key, "brand": brand, "host": host,
                           "name": name[:100], "url": u, "size": size})
            if len(picked) >= limit:
                break
    finally:
        ex.shutdown(wait=False, cancel_futures=True)
    return picked


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--queries", type=int, default=4)
    ap.add_argument("--limit", type=int, default=25)
    a = ap.parse_args()

    state = load(STATE_FILE, {"q_index": 0})
    seen = existing_urls()
    qi = int(state.get("q_index", 0)) % len(QUERIES)
    batch = [QUERIES[(qi + i) % len(QUERIES)] for i in range(a.queries)]
    print("本轮关键词：", "；".join(batch))

    found = []
    deadline = time.time() + 210
    for q in batch:
        if time.time() > deadline:
            break
        try:
            page = bing_search(q)
            items = parse_results(page)
            pages = parse_result_pages(page)
            deep = harvest_pdfs_from_pages(pages, min(deadline, time.time() + 45))
            print("  [%s] 直链PDF %d 个；结果页 %d 个，页面内 PDF %d 个" % (q, len(items), len(pages), len(deep)))
            found.extend(items)
            found.extend(deep)
            time.sleep(1.2)
        except Exception as e:
            print("  搜索失败 %s: %s" % (q, e))

    # 基础过滤 + 去重
    todo, seen_now = [], set()
    for u, t in found:
        host = (urllib.parse.urlparse(u).hostname or "").lower()
        if not host or any(b in host for b in BAD_HOSTS):
            continue
        if CERT.search(u + " " + t):
            continue
        if JUNK.search(urllib.parse.unquote(u) + " " + t):
            continue
        if u in seen or u in seen_now:
            continue
        seen_now.add(u)
        todo.append((u, t))
    print("待校验 %d 个（已剔除重复/文库/证书）" % len(todo))

    picked = validate(todo[:80], a.limit)
    added = 0
    metas = load(META_FILE, {})
    for x in picked:
        fn = x["key"] + "_manifest.json"
        old = load(fn, [])
        old_urls = {i.get("url") for i in old if isinstance(i, dict)}
        if x["url"] in old_urls:
            continue
        old.append({"name": x["name"], "url": x["url"], "pages": 0, "type": "产品手册",
                    "size": x["size"], "brand": x["brand"], "src": x["host"]})
        json.dump(old, open(fn, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        metas[x["key"]] = {"b": x["brand"], "page": "https://" + x["host"], "ty_default": "产品手册"}
        added += 1
    if added:
        json.dump(metas, open(META_FILE, "w", encoding="utf-8"), ensure_ascii=False, indent=1)

    state["q_index"] = (qi + a.queries) % len(QUERIES)
    state["last_run"] = now_str()
    state["last_added"] = added
    json.dump(state, open(STATE_FILE, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    json.dump(sorted(seen | seen_now), open("web_pdf_seen.json", "w", encoding="utf-8"), ensure_ascii=False)

    print("=" * 50)
    print("开放式发现：校验通过 %d，新增入库 %d" % (len(picked), added))
    print("WEB_NEW=%d" % added)


if __name__ == "__main__":
    main()
