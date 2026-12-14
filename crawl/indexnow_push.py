import re, json, urllib.request, os, datetime

KEY = "e6db5b6b19e5687d5f05ae7dcc1e93d7"
SITEMAP = "dist/sitemap-docs.xml"


def recent_urls(days=2, limit=200):
    if not os.path.exists(SITEMAP):
        return []
    s = open(SITEMAP, encoding="utf-8").read()
    cutoff = (datetime.date.today() - datetime.timedelta(days=days)).isoformat()
    out = []
    for m in re.finditer(r"<url><loc>([^<]+)</loc><lastmod>([^<]+)</lastmod>", s):
        if m.group(2) >= cutoff:
            out.append(m.group(1).replace("&amp;", "&"))
    return out[:limit]


def push(urls):
    if not urls:
        print("no new urls")
        return
    ok = 0
    for i in range(0, len(urls), 100):
        part = urls[i:i + 100]
        body = {
            "host": "gongshuku.pages.dev",
            "key": KEY,
            "keyLocation": f"https://gongshuku.pages.dev/{KEY}.txt",
            "urlList": part,
        }
        req = urllib.request.Request(
            "https://api.indexnow.org/indexnow",
            data=json.dumps(body).encode(),
            headers={"Content-Type": "application/json; charset=utf-8"},
        )
        try:
            r = urllib.request.urlopen(req, timeout=40)
            ok += len(part)
            print("push", i, r.status)
        except Exception as e:
            print("push err", i, e)
            break
    print("accepted", ok, "of", len(urls))


if __name__ == "__main__":
    urls = recent_urls()
    print("recent", len(urls))
    push(urls)