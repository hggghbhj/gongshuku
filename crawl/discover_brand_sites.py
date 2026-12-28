#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""自动发现新的工业品牌官网，写入 auto_brands_pending.json。

思路：按工业品类在夸克/神马移动搜索结果里找“官网/有限公司/集团”站点，过滤媒体、
电商、文库与经销商页面，校验首页可访问后写入待处理队列。crawler_auto_brand.py 会在下一轮优先
处理 pending 队列，形成“发现官网 -> 抓取说明书 -> 自动入库”的滚雪球。

用法：python3 discover_brand_sites.py --queries 6 --limit 12
"""
import argparse
import concurrent.futures
import html
import ipaddress
import json
import os
import re
import socket
import ssl
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone, timedelta

BASE = os.path.dirname(os.path.abspath(__file__))
os.chdir(BASE)
PENDING_FILE = "auto_brands_pending.json"
STATE_FILE = "brand_site_state.json"
SEED_FILE = "auto_brands_seed.json"
BJ = timezone(timedelta(hours=8))
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
MOBILE_UA = "Mozilla/5.0 (Linux; Android 14; Pixel 7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Mobile Safari/537.36"

QUERIES = [
    "制冷机组 厂家 官网",
    "冷水机组 品牌 官网",
    "冷库设备 厂家 官网",
    "制冷压缩机 品牌 官网",
    "工业除湿机 厂家 官网",
    "冷风机 厂家 官网",
    "蒸发器 冷凝器 厂家 官网",
    "热泵机组 品牌 官网",
    "变频器 品牌 官网",
    "伺服驱动器 厂家 官网",
    "PLC 品牌 官网",
    "工业触摸屏 品牌 官网",
    "传感器 厂家 官网",
    "压力变送器 品牌 官网",
    "温控器 品牌 官网",
    "流量计 品牌 官网",
    "电能表 品牌 官网",
    "减速机 品牌 官网",
    "工业泵 品牌 官网",
    "工业阀门 品牌 官网",
    "空压机 品牌 官网",
    "工业风机 品牌 官网",
    "软启动器 厂家 官网",
    "工业电源 品牌 官网",
    "接触器 品牌 官网",
    "断路器 品牌 官网",
    "工业机器人 品牌 官网",
    "数控系统 品牌 官网",
]

BAD_HOST_PARTS = (
    "baidu.com", "zhihu.com", "sohu.com", "sina.com", "bing.com", "so.com",
    "360.cn", "360.com", "taobao.com", "tmall.com", "jd.com", "1688.com",
    "made-in-china.com", "china.cn", "b2b168.com", "51sole.com", "jdzj.com",
    "hc360.com", "gongkong.com", "chem17.com", "afzhan.com", "ybzhan.cn",
    "qcc.com", "tianyancha.com", "aiqicha.baidu.com", "docin.com", "book118.com",
    "doc88.com", "renrendoc.com", "baike.com", "wikipedia.org", "zhihu.com",
    "bilibili.com", "douyin.com", "xiaohongshu.com", "weibo.com", "csdn.net",
    "github.com", "gitee.com", "facebook.com", "youtube.com", "linkedin.com",
    "gov.cn", "edu.cn", "news.com", "chinanews.com", "people.com.cn", "xinhua",
    "chinagongkong.com", "gongkong.com", "zidonghua.com.cn", "gkzhan.com",
    "cnki.net", "wanfangdata.com.cn", "cqvip.com", "zhaopin.com", "58.com",
    "qianlima.com", "dianhua.cn", "shang.com", "expoon.com", "zhanhui.com",
    "b2b.cn", "b2b168.com", "china.com", "sohu.com", "toutiao.com", "hvacr.cn", "51jdz.com", "zyzhan.com", "hbzhan.com", "86pla.com", "100lbj.com",
)
BAD_TITLE = re.compile(
    r"招聘|招标|采购公告|中标|经销商|代理商|维修|二手|租赁|培训|论坛|贴吧|新闻|资讯|"
    r"百科|知道|文库|排名|十大|排行榜|品牌大全|品牌库|品牌网|行业门户|行业网|价格表|报价|图片|视频|下载站|软件站|官网入口|"
    r"登录入口|app|招聘信息", re.I)
COMPANY_WORDS = re.compile(r"官网|官方网站|有限公司|集团|股份公司|制造|科技|电气|自动化|制冷|仪表")
GENERIC_BRAND = re.compile(
    r"^(首页|官网|官方网站|官方网站首页|工业|工业自动化|产品|产品中心|专业生产|"
    r"解决方案|联系我们|公司简介|上海|北京|深圳|广州|苏州|杭州|南京|东莞|佛山)$")
BAD_BRAND = re.compile(r"厂家|生产厂家|制造厂家|供应商|公司官网|企业官网|个人官网|网站首页|手机版|关于我们|公司简介|对动物|人工授精|制造企业|设备制造|年进口|余年|首页$|^企业$|^公司$|^集团$")


def now_str():
    return datetime.now(BJ).strftime("%Y-%m-%d %H:%M:%S")


def load_json(path, default):
    try:
        return json.load(open(path, encoding="utf-8"))
    except Exception:
        return default


def save_json(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def root_domain(host):
    host = (host or "").lower().strip().rstrip(".")
    if host.startswith("www."):
        host = host[4:]
    parts = host.split(".")
    if len(parts) >= 3 and ".".join(parts[-2:]) in {
        "com.cn", "net.cn", "org.cn", "com.hk", "com.tw", "co.jp", "co.kr",
        "co.uk", "com.au", "com.sg", "com.my", "com.tr",
    }:
        return ".".join(parts[-3:])
    return ".".join(parts[-2:]) if len(parts) >= 2 else host


def slug(text):
    return re.sub(r"[^a-z0-9]+", "_", (text or "").lower()).strip("_")[:42]


def url_host(url):
    try:
        p = urllib.parse.urlparse(url)
        return (p.hostname or "").lower()
    except Exception:
        return ""


def is_public_host(host):
    if not host or "." not in host:
        return False
    if re.fullmatch(r"[\d.]+", host):
        try:
            return ipaddress.ip_address(host).is_global
        except Exception:
            return False
    try:
        infos = socket.getaddrinfo(host, 443, proto=socket.IPPROTO_TCP)
        return any(ipaddress.ip_address(i[4][0]).is_global for i in infos)
    except Exception:
        return False


def bad_host(host):
    h = host.lower()
    if h.startswith(("pinpai.", "brand.", "shop.", "mall.", "b2b.")):
        return True
    return any(h == x or h.endswith("." + x) or x in h for x in BAD_HOST_PARTS)


def clean_text(text):
    text = html.unescape(re.sub(r"<[^>]+>", "", text or ""))
    return re.sub(r"\s+", " ", text).strip()


def _json_str(raw):
    try:
        return json.loads('"' + raw + '"')
    except Exception:
        return html.unescape(raw)


def mobile_search_raw(query, host):
    url = "https://%s/s?q=%s" % (host, urllib.parse.quote(query))
    req = urllib.request.Request(url, headers={
        "User-Agent": MOBILE_UA,
        "Accept-Language": "zh-CN,zh;q=0.9",
    })
    page = urllib.request.urlopen(req, timeout=20).read().decode("utf-8", "ignore")
    out = []
    # 夸克/神马结果内嵌在 hydration JSON 中，titleProps 同时带标题和目标站点。
    for tm, um in re.findall(
            r'"titleProps":\{"content":"(.*?)","tag":\[.*?\],"dest_url":"(https?://[^"]+)"',
            page, re.S):
        u = html.unescape(_json_str(um)).strip()
        title = clean_text(_json_str(tm))
        if u and title:
            out.append((u, title))
    # 去重，保留搜索顺序
    seen, uniq = set(), []
    for u, title in out:
        if u in seen:
            continue
        seen.add(u)
        uniq.append((u, title))
    return uniq


def quark_search(query):
    last_err = None
    for host in ("quark.sm.cn", "m.sm.cn"):
        try:
            rows = mobile_search_raw(query, host)
            if rows:
                return rows
        except Exception as e:
            last_err = e
    if last_err:
        raise last_err
    return []


def home_meta(url):
    req = urllib.request.Request(url, headers={
        "User-Agent": UA,
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.5",
    })
    ctx = ssl.create_default_context()
    with urllib.request.urlopen(req, timeout=14, context=ctx) as r:
        ctype = (r.headers.get("Content-Type") or "").lower()
        final_url = r.geturl()
        status = getattr(r, "status", 200)
        if status >= 400 or ("html" not in ctype and "text" not in ctype):
            return False, final_url, "", ""
        raw = r.read(220000).decode("utf-8", "ignore")
    og = ""
    for pat in (
        r'<meta[^>]+property=["\']og:site_name["\'][^>]+content=["\']([^"\']+)',
        r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+property=["\']og:site_name["\']',
    ):
        m = re.search(pat, raw, re.I | re.S)
        if m:
            og = clean_text(m.group(1))
            break
    tm = re.search(r"<title[^>]*>(.*?)</title>", raw, re.I | re.S)
    title = clean_text(tm.group(1)) if tm else ""
    return True, final_url, title, og


def brand_from(*titles):
    for title in titles:
        if not title:
            continue
        title = re.sub(r"^[【\[]|[】\]]$", "", title)
        segs = [re.sub(r"^[【\[（(]+|[】\]）)】]+$", "", x).strip()
                for x in re.split(r"[_|｜/\-–—]+", title)]
        segs = [x for x in segs if x]
        candidates = []
        for s in segs:
            if re.search(r"官网|官方网站|有限公司|集团|股份公司", s):
                candidates.append(s)
        candidates += list(reversed(segs))
        for chosen in candidates:
            b = re.sub(r"(官方网站|官网).*$", "", chosen).strip(" -_|｜")
            for _ in range(2):
                b = re.sub(r"(股份有限公司|有限责任公司|有限公司|手机版|集团)$", "", b).strip()
            b = re.sub(r"^(专业生产|生产|制造)", "", b).strip()
            if not (2 <= len(b) <= 18) or not re.search(r"[\u4e00-\u9fffA-Za-z]", b):
                continue
            if re.search(r"\d{2,}|\s", b):
                continue
            if GENERIC_BRAND.match(b) or BAD_BRAND.search(b) or BAD_TITLE.search(b):
                continue
            return b
    return ""


def known_domains():
    roots, keys = set(), set()
    for fn in ("auto_brands.json", "auto_brands_seed.json", "auto_brands_pending.json",
               "auto_brands_extra.json", "auto_brands_meta.json"):
        data = load_json(fn, {})
        items = data.values() if isinstance(data, dict) else data
        for x in items:
            if not isinstance(x, dict):
                continue
            page = x.get("page") or x.get("home") or ""
            h = url_host(page)
            if h:
                roots.add(root_domain(h))
            if x.get("key"):
                keys.add(x["key"])
            if x.get("b"):
                keys.add(x["b"])
    try:
        src = open("build_docs.py", encoding="utf-8").read()
        for _, _, page in re.findall(r'"([a-z0-9_]+)"\s*:\s*\{"b":"([^"]+)","page":"([^"]+)"', src):
            h = url_host(page)
            if h:
                roots.add(root_domain(h))
    except Exception:
        pass
    return roots, keys


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--queries", type=int, default=4, help="本轮搜索关键词数量")
    ap.add_argument("--limit", type=int, default=12, help="本轮最多新增候选官网数")
    ap.add_argument("--timeout", type=int, default=15, help="单个官网校验超时秒")
    a = ap.parse_args()

    state = load_json(STATE_FILE, {})
    pending = load_json(PENDING_FILE, [])
    known_roots, known_keys = known_domains()
    q_index = int(state.get("q_index", 0)) % len(QUERIES)
    nq = max(1, min(a.queries, len(QUERIES)))
    qs = [QUERIES[(q_index + i) % len(QUERIES)] for i in range(nq)]
    print("品牌官网发现：关键词 %d 个，起点 %d，已有待处理 %d 个" % (
        len(qs), q_index, len(pending)), flush=True)

    raw_hits = []
    seen_roots = set(known_roots)
    search_ok = 0
    for q in qs:
        try:
            rows = quark_search(q)
            search_ok += 1
            print("  搜索：%s -> %d 条" % (q, len(rows)), flush=True)
        except Exception as e:
            print("  搜索失败：%s -> %s" % (q, str(e)[:120]), flush=True)
            continue
        for u, title in rows:
            h = url_host(u)
            root = root_domain(h)
            if not h or not root or bad_host(h):
                continue
            if BAD_TITLE.search(title):
                continue
            if not COMPANY_WORDS.search(title) and "官网" not in title:
                continue
            if root in seen_roots:
                continue
            seen_roots.add(root)
            raw_hits.append((u, title, root))
        time.sleep(2.0)

    # 校验候选官网，按搜索顺序保留前 limit 个有效站点。
    checked = []
    def check(item):
        u, title, root = item
        try:
            if not is_public_host(url_host(u)):
                return None
            ok, final_url, site_title, og = home_meta(u)
            if not ok:
                return None
            fh = url_host(final_url)
            if not fh or bad_host(fh):
                return None
            broot = root_domain(fh)
            brand = brand_from(og, site_title, title)
            if not brand:
                return None
            p = urllib.parse.urlparse(final_url)
            root_url = "%s://%s/" % (p.scheme or "https", p.netloc)
            return {"url": u, "final_url": root_url, "root": broot, "brand": brand,
                    "search_title": title, "site_title": site_title}
        except Exception:
            return None

    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as ex:
        futs = [ex.submit(check, x) for x in raw_hits[:80]]
        for fut in futs:
            try:
                r = fut.result()
                if r:
                    checked.append(r)
            except Exception:
                pass
            if len(checked) >= a.limit:
                # 不取消正在进行的请求，但不再需要更多结果
                pass

    added = 0
    picked_roots = set()
    for r in checked:
        if added >= a.limit:
            break
        root = r["root"]
        if root in known_roots or root in picked_roots:
            continue
        key = "site_" + slug(root)
        if key in known_keys:
            continue
        brand = r["brand"]
        if not brand:
            continue
        pending.append({
            "key": key,
            "brand": brand,
            "home": r["final_url"],
            "type": "产品手册",
            "_from": "site_discovery",
            "_added": now_str(),
            "_search_title": r["search_title"][:120],
        })
        known_keys.add(key)
        picked_roots.add(root)
        added += 1
        print("  + %s | %s | %s" % (brand, r["final_url"], r["search_title"][:60]), flush=True)

    save_json(PENDING_FILE, pending)
    state.update({
        "q_index": (q_index + nq) % len(QUERIES),
        "last_run": now_str(),
        "last_added": added,
        "last_queries": qs,
        "last_search_ok": search_ok,
    })
    save_json(STATE_FILE, state)
    print("品牌官网发现完成：搜索成功 %d/%d，校验通过 %d，新增入队 %d，待处理共 %d" % (
        search_ok, len(qs), len(checked), added, len(pending)), flush=True)
    print("SITE_NEW=%d" % added)


if __name__ == "__main__":
    main()