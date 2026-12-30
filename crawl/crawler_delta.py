# -*- coding: utf-8 -*-
"""台达电子说明书采集器（官方下载中心 API 版）

- 通过台达下载中心公开列表接口分页发现全部资料，只收录 PDF 文件；
- 增量写入 delta_manifest.json（列表格式），保留已有历史记录，不删除旧条目；
- 若环境变量 DELTA_PHONE / DELTA_PASSWORD 存在，则登录台达账号（仅用于确认账号可用，
  账号密码不写入仓库；下载中心详情页/PDF下载需要该登录态）。
"""
import os, sys, json, time, re
import requests
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

BASE = Path(__file__).parent
MANIFEST = BASE / "delta_manifest.json"
API_URL = "https://downloadcenter.delta-china.com.cn/api/downcenterdata_min.ashx"
LOGIN_URL = "https://register-api.delta-china.com.cn/api/v1/user/phone/login"
COUNTER_URL = "https://downloadcenter.delta-china.com.cn/downloadCenterCounter.aspx?DID=%s&DocPath=%s&hl=zh-CN"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36"
HEADERS = {
    "User-Agent": UA,
    "X-Requested-With": "XMLHttpRequest",
    "Referer": "https://downloadcenter.delta-china.com.cn/zh-CN/DownloadCenter",
    "Content-Type": "application/x-www-form-urlencoded",
}
MAX_PAGES = 260
PAGE_WORKERS = 4


def log(msg):
    print("  台达: " + msg, flush=True)


def clean_text(s):
    s = str(s or "").replace("\xa0", " ")
    return re.sub(r"\s+", " ", s).strip()


def load_manifest():
    if not MANIFEST.exists():
        return []
    try:
        d = json.load(open(MANIFEST, encoding="utf-8"))
    except Exception as e:
        raise RuntimeError("台达清单读取失败: %s" % e)
    if isinstance(d, list):
        return [x for x in d if isinstance(x, dict)]
    if isinstance(d, dict):
        # 兼容旧版 dict 结构，不丢数据
        out = []
        for k, v in d.items():
            if isinstance(v, dict):
                x = dict(v)
                x.setdefault("t", k)
                out.append(x)
        return out
    return []


def save_manifest(items):
    tmp = str(MANIFEST) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(items, f, ensure_ascii=False, indent=1)
    os.replace(tmp, MANIFEST)


def login_delta():
    """可选登录：读取环境变量，返回包含 ias_* 的 cookie 字典；不落盘、不打印凭据。"""
    phone = os.environ.get("DELTA_PHONE") or os.environ.get("DELTA_ACCOUNT") or ""
    pwd = os.environ.get("DELTA_PASSWORD") or os.environ.get("DELTA_PASS") or ""
    if not phone or not pwd:
        return {}
    try:
        r = requests.post(
            LOGIN_URL,
            json={"mobileNumber": phone, "password": pwd},
            headers={
                "User-Agent": UA,
                "Content-Type": "application/json",
                "Origin": "https://register.delta-china.com.cn",
                "Referer": "https://register.delta-china.com.cn/",
            },
            timeout=25,
        )
        j = r.json()
        token = ((j.get("data") or {}).get("token") or "").strip()
        if r.status_code != 200 or not token:
            log("账号登录失败（HTTP %s），继续使用公开列表接口" % r.status_code)
            return {}
        log("账号登录成功（仅用于确认下载权限，凭据不写入仓库）")
        return {
            "ias_phone": phone,
            "ias_nickname": (j.get("data") or {}).get("nickname", "") or "",
            "ias_access_token": token,
            "ias_loginType": "phone",
            "eula_accepted": "true",
        }
    except Exception as e:
        log("账号登录异常 %s，继续使用公开列表接口" % str(e)[:80])
        return {}


def fetch_page(page, cookies):
    data = (
        "sort_expr=cdate&sort_dir=DESC&q=&page=%d&lan=zh-CN"
        "&typeid=&dropdown1=&dropdown2=&dropdown3=&version=&search_type=" % page
    )
    last_err = None
    for attempt in range(3):
        try:
            r = requests.post(API_URL, data=data, headers=HEADERS, cookies=cookies or None, timeout=25)
            if r.status_code != 200:
                raise RuntimeError("HTTP %s" % r.status_code)
            j = r.json()
            if not isinstance(j, dict):
                raise RuntimeError("返回格式异常")
            return j
        except Exception as e:
            last_err = e
            time.sleep(1 + attempt)
    raise RuntimeError("第 %d 页失败: %s" % (page, last_err))


def fetch_all(cookies):
    first = fetch_page(1, cookies)
    try:
        pagecount = int(first.get("pagecount") or 1)
    except Exception:
        pagecount = 1
    pagecount = max(1, min(pagecount, MAX_PAGES))
    by_id = {}
    for it in first.get("data") or []:
        if isinstance(it, dict) and it.get("ID") is not None:
            by_id[int(it["ID"])] = it
    log("列表共 %d 页，开始并发抓取" % pagecount)
    if pagecount > 1:
        pages = list(range(2, pagecount + 1))
        failed = []
        with ThreadPoolExecutor(max_workers=PAGE_WORKERS) as ex:
            futs = {ex.submit(fetch_page, p, cookies): p for p in pages}
            for fut in as_completed(futs):
                p = futs[fut]
                try:
                    j = fut.result()
                    for it in j.get("data") or []:
                        if isinstance(it, dict) and it.get("ID") is not None:
                            by_id[int(it["ID"])] = it
                except Exception as e:
                    failed.append((p, str(e)[:80]))
        if failed:
            log("有 %d 页抓取失败（示例 %s），继续使用已获取数据" % (len(failed), failed[:3]))
    return by_id


def file_field(it, prefix, n):
    return it.get(prefix if n == 1 else "%s%d" % (prefix, n))


def main():
    old = load_manifest()
    cookies = login_delta()
    by_id = fetch_all(cookies)
    if len(by_id) < 1000:
        log("只拿到 %d 条（远低于正常约 5800 条），放弃写入避免清单缩水" % len(by_id))
        return 1

    seen = set()
    for x in old:
        u = str(x.get("u") or x.get("url") or x.get("pdf") or "")
        m = re.search(r"DID=(\d+)&(?:amp;)?DocPath=(\d+)", u)
        if m:
            seen.add((int(m.group(1)), int(m.group(2))))

    items = sorted(by_id.values(), key=lambda x: str(x.get("Pub_Date") or ""), reverse=True)
    new = []
    for it in items:
        did = int(it["ID"])
        title = clean_text(it.get("Title"))
        for n in range(1, 11):
            path = file_field(it, "Doc_Path", n)
            if not path or path in ("#", "##"):
                continue
            if not str(path).lower().endswith(".pdf"):
                continue
            key = (did, n)
            if key in seen:
                continue
            size = clean_text(file_field(it, "Doc_Size", n))
            pub = str(it.get("Pub_Date") or "")[:10]
            name = title or os.path.splitext(os.path.basename(str(path)))[0]
            new.append({
                "t": name,
                "u": COUNTER_URL % (did, n),
                "size": size,
                "pages": 0,
                "brand": "台达电子",
                "src": "delta_api",
                "cat": clean_text(it.get("TypeName")) or "操作手册",
                "d": pub,
            })
            seen.add(key)

    if new:
        old.extend(new)
        save_manifest(old)
        log("新增 %d 条 PDF 资料，清单合计 %d 条" % (len(new), len(old)))
    else:
        log("没有新增 PDF 资料，当前清单 %d 条" % len(old))
    return 0


if __name__ == "__main__":
    sys.exit(main())