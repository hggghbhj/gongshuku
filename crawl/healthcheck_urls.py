# -*- coding: utf-8 -*-
"""云端说明书URL健康检查 + 自动修复。
- 读取 docs-3.js 中所有PDF直链
- 发送HEAD/GET请求检测HTTP状态、Content-Type、Content-Length
- 异常链接写入 bad_links.json
- 对异常品牌自动重跑对应采集器修复
"""
import os,json,subprocess,time,sys,urllib.request,urllib.error,urllib.parse,re,glob,datetime,shutil
HERE=os.path.dirname(os.path.abspath(__file__));os.chdir(HERE)
OVERRIDES_FILE="link_overrides.json"
# 这些官网用普通 HTTP 客户端会拿到登录落地页/编码跳转/反爬页，但用浏览器可正常下载；
# 统一由 link_overrides.json 人工归类，健康自检不再把它们当“疑似坏链”反复告警。
BROWSER_SKIP_HOSTS=("device.panasonic.cn","www.gsk.com.cn","gsk.com.cn","fa.omron.com.cn","cdownload.kinco.cn")

def bj_now():
    """GitHub runner 是 UTC；报告统一写北京时间（UTC+8）。"""
    return datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8))).strftime("%Y-%m-%d %H:%M:%S")

def load_docs():
    """从 docs-3a..d 分片解析所有文档（兼容旧的 docs-3.js）"""
    import itertools
    files=["docs-3a.js","docs-3b.js","docs-3c.js","docs-3d.js"]
    out=[]
    for fn in files:
        fp=fn if os.path.exists(fn) else os.path.join("..","dist","data",fn)
        if not os.path.exists(fp):continue
        txt=open(fp,"r",encoding="utf-8").read()
        m=re.search(r'\[.*\]',txt,re.DOTALL)
        if not m:continue
        try:out.extend(json.loads(m.group()))
        except Exception as e:print("解析失败",fn,e)
    if not out:
        fp="docs-3.js" if os.path.exists("docs-3.js") else "../dist/data/docs-3.js"
        if os.path.exists(fp):
            m=re.search(r'\[.*\]',open(fp,encoding="utf-8").read(),re.DOTALL)
            if m:
                try:out=json.loads(m.group())
                except Exception:pass
    return out

def check_url(url,timeout=15):
    """检测URL可访问性，返回(status, content_type, content_length)"""
    if not url or not url.startswith("http"):
        return "invalid",None,0
    headers={
        "User-Agent":"Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
        "Referer":"/".join(url.split("/")[:3])+"/",
    }
    # 先试HEAD
    try:
        req=urllib.request.Request(url,headers=headers,method="HEAD")
        r=urllib.request.urlopen(req,timeout=timeout)
        ct=r.headers.get("Content-Type","")
        cl=r.headers.get("Content-Length","0")
        return r.status,ct,int(cl) if cl.isdigit() else 0
    except urllib.error.HTTPError as e:
        # HEAD被拒，试GET Range
        try:
            headers["Range"]="bytes=0-1023"
            req=urllib.request.Request(url,headers=headers,method="GET")
            r=urllib.request.urlopen(req,timeout=timeout)
            ct=r.headers.get("Content-Type","")
            cl=r.headers.get("Content-Length","0") or r.headers.get("Content-Range","")
            return r.status,ct,int(cl) if str(cl).isdigit() else 1024
        except Exception as e2:
            return e.code if hasattr(e,'code') else "error",None,0
    except Exception as e:
        # HEAD失败，试GET
        try:
            req=urllib.request.Request(url,headers=headers,method="GET")
            r=urllib.request.urlopen(req,timeout=timeout)
            data=r.read(2048)  # 只读前2KB验证
            ct=r.headers.get("Content-Type","")
            cl=r.headers.get("Content-Length","0")
            return r.status,ct,int(cl) if cl.isdigit() else len(data)
        except urllib.error.HTTPError as e2:
            return e2.code,None,0
        except Exception as e3:
            return "error",None,0

def is_pdf_ok(status,ct,cl):
    """判断PDF是否正常"""
    if status!=200 and status!=206:return False
    if ct and "pdf" not in ct.lower() and "octet-stream" not in ct.lower() and "application" not in ct.lower():
        return False
    if cl and cl<2000:return False  # 太小可能是错误页
    return True

def find_crawler(brand):
    """根据品牌名找到对应采集器"""
    # 品牌名到采集器文件的映射
    mapping={
        "顾美":"crawler_coolmay.py","精创":"crawler_elitech.py","信捷":"crawler_xinje.py",
        "雷赛":"crawler_leisai.py","正弦":"crawler_sinee.py","欧瑞":"crawler_oura.py",
        "禾川":"crawler_hcfa.py","英威腾":"crawler_invt.py","伟创":"crawler_veichi.py",
        "昆仑通态":"crawler_mcgs.py","艾莫迅":"crawler_amsamotion.py","森兰":"crawler_senlan.py",
        "易驱":"crawler_easydrive.py","易能":"crawler_enc.py","合信":"crawler_cotion.py",
        "工贝":"crawler_gongbei.py","明纬":"crawler_meanwell.py","山特":"crawler_santak.py",
        "四方电气":"crawler_simphoenix.py","吉泰科":"crawler_gtake.py","天正":"crawler_tengen.py",
        "合康新能":"crawler_hiconics.py","伊玛电子":"crawler_ema.py","邦纳":"crawler_banner.py",
        "三友":"crawler_sanyou.py","宇电":"crawler_yudian.py","Cincon":"crawler_cincon.py",
        "和利时":"crawler_hollysys.py","宏发":"crawler_hongfa.py","海为":"crawler_haiwell.py",
        "虹润":"crawler_hongrun.py","上润":"crawler_wideplus.py","安东":"crawler_anthone.py",
        "良信":"crawler_lazzen.py","研控":"crawler_yankong.py","汇辰":"crawler_huceen.py",
        "米格":"crawler_mege.py","兰宝":"crawler_lanbao.py","阿尔法":"crawler_alpha.py",
        "西驰":"crawler_xichi.py","安邦信":"crawler_anbangxin.py","华中数控":"crawler_huazhong.py",
        "广州数控":"crawler_gskcnc.py","西安西普":"crawler_westpow.py","麦克传感器":"crawler_microsensor.py",
        "古瑞瓦特":"crawler_growatt.py","德力西变频器":"crawler_delixi.py","富凌电气":"crawler_fuling.py",
        "申乐电气":"crawler_shenler.py","汇邦科技":"crawler_huibang.py","开民电器":"crawler_kaimin.py",
        "协鑫集成":"crawler_gclsi.py","汇川":"crawler_inovance.py",
    }
    return mapping.get(brand)


def sync_stats_total():
    """健康巡检可能新增文档，回写 total_all，避免状态接口与首页数量不一致。"""
    docs=[]
    for fp in sorted(glob.glob("../dist/data/docs-*.js")):
        try:
            txt=open(fp,encoding="utf-8").read(); i=txt.find("["); j=txt.rfind("]")
            if i>=0 and j>i: docs.extend(json.loads(txt[i:j+1]))
        except Exception as e:
            print("统计读取失败",fp,e)
    if not docs:return
    sp="../dist/data/stats.json"
    try:
        st=json.load(open(sp,encoding="utf-8"))
    except Exception:
        st={}
    st["total_all"]=len(docs)
    st["last_health"]=bj_now()
    with open(sp,"w",encoding="utf-8") as f:
        json.dump(st,f,ensure_ascii=False,indent=1)
    print(f"统计已同步：total_all={len(docs)}")

def main():
    print("="*60)
    print("云端说明书URL健康检查")
    print("="*60)
    docs=load_docs()
    print(f"共加载 {len(docs)} 份文档")
    # 只检查有PDF直链的
    pdf_docs=[d for d in docs if d.get("pdf") and (".pdf" in str(d.get("pdf","")).lower())]
    print(f"其中PDF直链 {len(pdf_docs)} 份")
    try:
        overrides=json.load(open(OVERRIDES_FILE,encoding="utf-8"))
        if not isinstance(overrides,dict): overrides={}
    except Exception:
        overrides={}
    def skip_browser_only(url):
        host=(urllib.parse.urlsplit(str(url or "")).netloc or "").lower()
        return any(host==h or host.endswith("."+h) for h in BROWSER_SKIP_HOSTS)
    before=len(pdf_docs)
    pdf_docs=[d for d in pdf_docs if str(d.get("pdf","")) not in overrides and not skip_browser_only(d.get("pdf",""))]
    print(f"跳过人工复核/浏览器专用站点 {before-len(pdf_docs)} 份")
    # 全量2.8万条在60分钟内查不完：每轮抽检1200条，按偏移滚动覆盖全站
    LIMIT=int(os.environ.get("HEALTH_LIMIT","1200"))
    state_fp="health_state.json"
    off=0
    try:
        if os.path.exists(state_fp):off=int(json.load(open(state_fp)).get("offset",0))
    except Exception:pass
    n=len(pdf_docs)
    if n>LIMIT:
        pdf_docs=[pdf_docs[(off+i)%n] for i in range(LIMIT)]
        off=(off+LIMIT)%n
        json.dump({"offset":off},open(state_fp,"w"))
        print(f"本轮抽检 {LIMIT} 条（下轮偏移 {off}），约 {(n+LIMIT-1)//LIMIT} 轮覆盖全站")
    bad=[]
    bad_by_brand={}
    warn=[]
    warn_by_brand={}
    unverified=[]
    unverified_by_brand={}
    checked=0
    for i,d in enumerate(pdf_docs):
        url=d.get("pdf","")
        brand=d.get("b","未知")
        title=d.get("t","")[:40]
        status,ct,cl=check_url(url)
        checked+=1
        if not is_pdf_ok(status,ct,cl):
            reason=f"status={status},ct={ct},size={cl}"
            # 只有 404/410 才是确认死链，才允许前端隐藏/降权；
            # 403、超时、厂商反爬返回的 HTML 拦截页只记警告，避免误伤可正常打开的资料。
            if status in (404,410):
                bad.append({"brand":brand,"title":title,"url":url,"reason":reason})
                bad_by_brand.setdefault(brand,[]).append(url)
                print(f"  [死链] {brand} | {title} | {reason}")
            elif status in (200,206) and ct and ("html" in str(ct).lower() or "text/" in str(ct).lower()):
                # 仅真正的 200 非 PDF 页面列为“疑似/待复核”；
                # 5xx、超时、连接错误、403 等多为临时波动或官网限制，不制造假坏链。
                warn.append({"brand":brand,"title":title,"url":url,"reason":reason})
                warn_by_brand.setdefault(brand,[]).append(url)
                print(f"  [警告] {brand} | {title} | {reason}")
            else:
                unverified.append({"brand":brand,"title":title,"url":url,"reason":reason})
                unverified_by_brand.setdefault(brand,[]).append(url)
        if (i+1)%50==0:
            print(f"  已检查 {i+1}/{len(pdf_docs)}，异常 {len(bad)}")
        time.sleep(0.1)  # 避免请求过快
    print(f"\n检查完成：共 {checked} 份，确认死链 {len(bad)} 份，警告 {len(warn)} 份，未验证（5xx/超时等）{len(unverified)} 份")
    # 写入异常报告：bad_* 只放确认死链；warn_* 放反爬/超时，不参与前端隐藏
    report={
        "check_time":bj_now(),
        "total":checked,
        "bad_count":len(bad),
        "bad_by_brand":{k:len(v) for k,v in bad_by_brand.items()},
        "bad_links":bad,
        "warn_count":len(warn),
        "warn_by_brand":{k:len(v) for k,v in warn_by_brand.items()},
        "warn_links":warn,
        "unverified_count":len(unverified),
        "unverified_by_brand":{k:len(v) for k,v in unverified_by_brand.items()},
    }
    with open("../dist/data/health_report.json","w",encoding="utf-8") as f:
        json.dump(report,f,ensure_ascii=False,indent=1)
    print(f"异常报告已写入 dist/data/health_report.json")
    # 自动修复：对异常品牌重跑采集器
    if bad_by_brand and "--no-fix" not in sys.argv:
        print("\n开始自动修复...")
        for brand,urls in bad_by_brand.items():
            crawler=find_crawler(brand)
            if not crawler:
                print(f"  [跳过] {brand}：无对应采集器")
                continue
            if not os.path.exists(crawler):
                print(f"  [跳过] {brand}：采集器 {crawler} 不存在")
                continue
            print(f"  [修复] {brand}：重跑 {crawler}（{len(urls)}个异常链接）")
            try:
                r=subprocess.run(["python3",crawler],capture_output=True,text=True,timeout=600)
                if r.returncode==0:
                    print(f"    成功")
                else:
                    print(f"    失败 rc={r.returncode}: {r.stderr[-200:]}")
            except subprocess.TimeoutExpired:
                print(f"    超时（10分钟）")
            except Exception as e:
                print(f"    错误: {e}")
        # 修复后重新生成数据分片（build_docs 会同步 docs-3a..d 到 dist/data）
        print("\n重新生成 docs-3 分片 ...")
        r=subprocess.run(["python3","build_docs.py"],capture_output=True,text=True)
        if r.returncode==0:
            # 兼容旧部署逻辑：只保留 docs-3a..d，清理单文件 docs-3.js，避免旧数据覆盖新分片
            for sfx in ("a","b","c","d"):
                src=f"docs-3{sfx}.js"
                if os.path.exists(src):
                    shutil.copyfile(src, os.path.join("..","dist","data",src))
            for old in ("docs-3.js", os.path.join("..","dist","data","docs-3.js")):
                if os.path.exists(old):
                    os.remove(old)
            print("  完成")
        else:
            print(f"  失败: {r.stderr[-200:]}")
    sync_stats_total()
    print("\n健康检查+自动修复完成")

if __name__=="__main__":
    main()
