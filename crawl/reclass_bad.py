# -*- coding: utf-8 -*-
"""把“返回登录页”的坏链从 notpdf 重新归类为 need-login，同步 bad_links 与巡检状态。"""
import json, re, time, ssl, urllib.request
from concurrent.futures import ThreadPoolExecutor

BAD = "dist/data/bad_links.json"
STATE = "crawl/link_health.json"
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124.0 Safari/537.36"}
CTX = ssl.create_default_context()
CTX.check_hostname = False
CTX.verify_mode = ssl.CERT_NONE
LOGIN = re.compile(r"登录|登陆|login|sign\s*in|会员|注册后", re.I)


def probe(u):
    try:
        r = urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=20, context=CTX)
        body = r.read(4096)
        return r.status, r.headers.get("Content-Type", ""), body
    except Exception as e:
        return getattr(e, "code", 0), "", b""


def main():
    bad = json.load(open(BAD, encoding="utf-8"))
    targets = [u for u, v in bad.items() if v.get("r") == "notpdf"]
    print("待复核 notpdf", len(targets))

    verdict = {}

    def work(u):
        st, ct, body = probe(u)
        h = body.decode("utf-8", "ignore")
        if st == 200 and "pdf" not in ct.lower() and LOGIN.search(h):
            return u, "need-login"
        return u, None

    with ThreadPoolExecutor(max_workers=8) as ex:
        for u, r in ex.map(work, targets):
            if r:
                verdict[u] = r
    print("判为需登录", len(verdict))

    for u, r in verdict.items():
        bad[u]["r"] = r
    json.dump(bad, open(BAD, "w", encoding="utf-8"), ensure_ascii=False)

    try:
        st = json.load(open(STATE, encoding="utf-8"))
        checked = st.get("checked", {})
        n = 0
        for u, r in verdict.items():
            v = checked.get(u)
            if isinstance(v, list) and len(v) >= 4:
                v[3] = r
                n += 1
        json.dump(st, open(STATE, "w", encoding="utf-8"), ensure_ascii=False)
        print("状态更新", n)
    except Exception as e:
        print("state skip", e)


if __name__ == "__main__":
    main()