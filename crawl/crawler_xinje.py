# -*- coding: utf-8 -*-
"""信捷xinje采集器（纯接口分页+CDN直链带Referer，无需浏览器）。可重复运行，幂等。
接口 /web/downloadCenter/file?seriesId=0&oneId=16&twoId=0&page=N （16=产品手册）。"""
import urllib.request,urllib.parse,re,os,subprocess,json,hashlib,html,sys
UA="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120 Safari/537.36"
SITE="https://www.xinje.com";CDN="https://cdn.xinje.com";BRAND="xinje";DST="pdfs/"+BRAND
os.makedirs(DST,exist_ok=True)
def enc(u):
    # 对URL路径部分的非ASCII做百分号编码，保留 :/?&=#%
    import urllib.parse as up
    p=up.urlsplit(u)
    return up.urlunsplit((p.scheme,p.netloc,up.quote(p.path),p.query,p.fragment))
def get(u):
    req=urllib.request.Request(enc(u),headers={"User-Agent":UA,"Referer":SITE+"/web/downloadCenter/index"})
    return urllib.request.urlopen(req,timeout=90).read()
def pages_of(fp):
    r=subprocess.run(["pdfinfo",fp],capture_output=True,text=True)
    for l in r.stdout.splitlines():
        if l.startswith("Pages:"):return int(l.split()[1])
    return 0
def norm_title(s):
    s=html.unescape(s or "").replace("—","-").replace("–","-")
    return re.sub(r"\s+","",s).lower()
def parse_page(html_text):
    """解析 2026-12 新版下载列表（/web/file-download/preview/{id}）。"""
    out=[]
    for b in re.findall(r'<div class="con">(.*?)</div>\s*</li>', html_text, re.S):
        mid=re.search(r'data-id="(\d+)"', b)
        mt=re.search(r'<h3[^>]*>(.*?)</h3>', b, re.S)
        if not mid or not mt: continue
        title=html.unescape(re.sub(r'<[^>]+>','',mt.group(1))).strip()
        txt=html.unescape(re.sub(r'<[^>]+>',' ',b))
        txt=re.sub(r'\s+',' ',txt)
        ver=re.search(r'版本[:：]\s*([0-9A-Za-z._-]+)', txt)
        dt=re.search(r'更新日期[:：]\s*(\d{4})[.\-/]?(\d{1,2})?[.\-/]?(\d{1,2})?', txt)
        size=re.search(r'大小[:：]\s*([0-9.]+[KMG]?B)', txt)
        out.append({"id":mid.group(1),
                    "u":"%s/web/file-download/preview/%s"%(SITE,mid.group(1)),
                    "t":title,
                    "v":ver.group(1) if ver else "",
                    "d":("%s-%s-%s"%(dt.group(1),dt.group(2) or '01',dt.group(3) or '01')) if dt else "",
                    "size_h":size.group(1) if size else ""})
    return out
def run():
    # 云端增量：加载上一版 manifest（按标题，兼容旧版 cdn.xinje.com 直链），已记录的直接复用，不重复下载
    old_list=[]
    if os.path.exists("xinje_manifest.json"):
        try:
            old_list=json.load(open("xinje_manifest.json",encoding="utf-8"))
            if not isinstance(old_list,list): old_list=[]
        except Exception:old_list=[]
    by_title={norm_title(x.get("t","")):x for x in old_list if x.get("u") and x.get("t")}
    recs=[];seen_ids=set();seen_titles=set();page=1
    while True:
        api="%s/web/downloadCenter/file?seriesId=0&oneId=16&twoId=0&page=%d&fileName="%(SITE,page)
        try: html_text=get(api).decode("utf-8","ignore")
        except Exception as e:
            print("  第%d页接口失败 %s"%(page,str(e)[:50]));break
        items=parse_page(html_text)
        fresh=[it for it in items if it["id"] not in seen_ids and norm_title(it["t"]) not in seen_titles]
        if not fresh: break
        for it in fresh:
            seen_ids.add(it["id"]);seen_titles.add(norm_title(it["t"]))
            ox=by_title.get(norm_title(it["t"]))
            if ox and (ox.get("pages") or 0)>0:
                recs.append(ox);continue
            url=it["u"]
            key=hashlib.md5(url.encode()).hexdigest()[:8]
            fn="xj_%s.pdf"%key;fp=os.path.join(DST,fn)
            if not(os.path.exists(fp) and os.path.getsize(fp)>10000):
                try:
                    raw=get(url)
                    if raw[:4]!=b"%PDF":print("  非PDF",it["t"][:24]);continue
                    open(fp,"wb").write(raw)
                except Exception as e:print("  下载失败",it["t"][:24],str(e)[:40]);continue
            recs.append({**it,"fn":fn,"pages":pages_of(fp),"size":os.path.getsize(fp)})
        print("  第%d页 %d 项（累计%d）"%(page,len(fresh),len(recs)))
        page+=1
        if page>80:break
    # 防呆：接口改版/异常时绝不把原有非空清单覆盖成空或大幅缩水
    if old_list and (not recs or (len(old_list)>=20 and len(recs)<len(old_list)*0.5)):
        print("信捷列表异常（原 %d，本次 %d），保留原 manifest 不覆盖"%(len(old_list),len(recs)))
        sys.exit(1)
    tmp="xinje_manifest.json.tmp"
    json.dump(recs,open(tmp,"w",encoding="utf-8"),ensure_ascii=False,indent=1)
    os.replace(tmp,"xinje_manifest.json")
    print("信捷产品手册落盘 %d 个"%len(recs))
if __name__=="__main__":run()
