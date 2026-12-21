# -*- coding: utf-8 -*-
"""把各品牌 manifest 转成前端 DOCS 记录，输出 docs-3.js（官网免费直链数据）。"""
import json,os,re,sys,time,glob,urllib.parse
sys.path.insert(0,os.path.dirname(os.path.abspath(__file__)))
from urlnorm import normalize_pdf

BRANDS={
 "coolmay":{"b":"顾美科技","page":"http://www.coolmay.com","ty_default":"使用手册"},
 "elitech":{"b":"精创电气","page":"https://www.e-elitech.com/index.php?v=new_manual","ty_default":"说明书"},
 "hanbell":{"b":"汉钟精机","page":"https://www.hanbell.com.cn/","ty_default":"产品样本"},
 "xinje":{"b":"信捷电气","page":"https://www.xinje.com/web/downloadCenter/index","ty_default":"产品手册"},
 "leisai":{"b":"雷赛智能","page":"https://www.leisai.com/downloads.html","ty_default":"产品手册"},
 "sinee":{"b":"正弦电气","page":"https://www.sinee.cn/47/","ty_default":"用户手册"},
 "oura":{"b":"欧瑞传动","page":"https://www.euradrives.com/service/down.html","ty_default":"用户手册"},
 "hcfa":{"b":"禾川科技","page":"https://www.hcfa.cn/service/index.html","ty_default":"说明书"},
 "jintian":{"b":"金田科技","page":"http://jtdrive.com/downs/sms","ty_default":"说明书"},
 "invt":{"b":"英威腾","page":"https://www.invt.com.cn/dowload-15","ty_default":"说明书"},
 "veichi":{"b":"伟创电气","page":"https://www.veichi.cn/service/datadownload","ty_default":"用户手册"},
 "mcgs":{"b":"昆仑通态","page":"https://www.mcgspro.com/downloads.html","ty_default":"用户手册"},
 "amsamotion":{"b":"艾莫迅","page":"https://www.amsamotion.com/download.html","ty_default":"产品手册"},
 "senlan":{"b":"森兰","page":"http://www.chinavvvf.com/list-57-1.html","ty_default":"用户手册"},
 "easydrive":{"b":"易驱电气","page":"https://www.szeasydrive.com/download/","ty_default":"用户手册"},
 "inovance":{"b":"汇川技术","page":"https://www.inovance.com/portal-front/home/search","ty_default":"用户手册"},
 "enc":{"b":"易能电气","page":"http://www.enc.net.cn/service/filedownlaod/productType/index.html","ty_default":"使用手册"},
 "cotion":{"b":"合信技术","page":"https://www.co-trust.com/Download/index.html","ty_default":"用户手册"},
 "gongbei":{"b":"工贝电子","page":"https://jngbdz.com/","ty_default":"产品说明书"},
 "meanwell":{"b":"明纬电源","page":"https://www.meanwell.com.cn/productManual.aspx","ty_default":"产品手册"},
 "santak":{"b":"山特UPS","page":"https://www.santak.com.cn/page/santak-downloads.html","ty_default":"使用手册"},
 "simphoenix":{"b":"四方电气","page":"https://www.simphoenix.com/download/manual/","ty_default":"用户手册"},
 "gtake":{"b":"吉泰科","page":"https://www.gtake.com/downloads/","ty_default":"用户手册"},
 "tengen":{"b":"天正电气","page":"https://www.tengen.com/Download.html","ty_default":"产品手册"},
 "hiconics":{"b":"合康新能","page":"https://www.hiconics.com/category/download1.html","ty_default":"产品手册"},
 "ema":{"b":"伊玛电子","page":"https://www.ema-electronic.com/downloadsms.html","ty_default":"产品手册"},
 "banner":{"b":"邦纳","page":"https://www.bannerengineering.com.cn/cn/zh/products/wireless-sensor-networks/reference-library/manuals.html","ty_default":"产品手册"},
 "sanyou":{"b":"三友","page":"https://www.sanyourelay.com/pc/download","ty_default":"产品手册"},
 "yudian":{"b":"宇电","page":"https://www.yudian.com/down/10039.html","ty_default":"产品手册"},
 "cincon":{"b":"Cincon","page":"https://www.cincon.com/user-manual_en.php","ty_default":"用户手册"},
 "hollysys":{"b":"和利时","page":"https://www.hollysys.com/download/products","ty_default":"产品手册"},
 "hongfa":{"b":"宏发","page":"https://www.hongfa.com/en/service/down","ty_default":"产品手册"},
 "haiwell":{"b":"海为","page":"https://haiwell.com/download/download.php?class2=392","ty_default":"产品手册"},
 "hongrun":{"b":"虹润仪表","page":"https://www.hrgs.com.cn/download/?tag=8","ty_default":"说明书"},
 "wideplus":{"b":"上润仪表","page":"https://www.wideplus.com/companyfile/2/","ty_default":"使用手册"},
 "anthone":{"b":"安东仪表","page":"https://anthone.com.cn/index.php/Server/data_download.html","ty_default":"说明书"},
 "lazzen":{"b":"良信电器","page":"https://www.lazzen.com/support/downloads/product-manual","ty_default":"产品说明书"},
 "yankong":{"b":"研控自动化","page":"https://www.yankong.com/download.html","ty_default":"产品手册"},
 "huceen":{"b":"汇辰自动化","page":"https://www.huceen.cn/download/list-274-cn.html","ty_default":"产品手册"},
 "mege":{"b":"米格电机","page":"https://www.mege.cn/index.php?ac=Article&at=List&tid=42","ty_default":"产品样册"},
 "lanbao":{"b":"兰宝传感","page":"http://www.shlanbao.cn/download.html","ty_default":"产品手册"},
 "alpha":{"b":"阿尔法电气","page":"http://www.szalpha.cn/zw/download/index.aspx","ty_default":"用户手册"},
 "xichi":{"b":"西驰电气","page":"http://www.xichi.com/service/smsxz/","ty_default":"使用说明书"},
 "anbangxin":{"b":"安邦信","page":"http://www.anbangxin.com/page_7/","ty_default":"说明书"},
 "huazhong":{"b":"华中数控","page":"https://huazhongcnc.com/portal/list/index/cid/73.html","ty_default":"用户手册"},
 "gskcnc":{"b":"广州数控","page":"https://www.gsk.com.cn/zlxz/index_15.aspx?lcid=18","ty_default":"使用手册"},
 "westpow":{"b":"西安西普","page":"https://www.westpow.com/download-center","ty_default":"说明书"},
 "microsensor":{"b":"麦克传感器","page":"https://www.microsensor.cn/download","ty_default":"产品说明书"},
 "growatt":{"b":"古瑞瓦特","page":"https://www.growatt.com/support/download","ty_default":"产品手册"},
 "delixi":{"b":"德力西变频器","page":"https://www.delixidrive.com/list-26-1.html","ty_default":"使用说明书"},
 "fuling":{"b":"富凌电气","page":"https://www.chinafuling.com/download-3.html","ty_default":"使用手册"},
 "shenler":{"b":"申乐电气","page":"https://www.shenler.cn/","ty_default":"产品手册"},
 "huibang":{"b":"汇邦科技","page":"https://www.hbkj.com.cn/download-39-0-1.html","ty_default":"说明书"},
 "kaimin":{"b":"开民电器","page":"http://www.cnkaimin.net/downlist/T1","ty_default":"使用说明书"},
 "gclsi":{"b":"协鑫集成","page":"https://www.gclsi.com/download.html","ty_default":"安装手册"},
 "mornsun":{"b":"金升阳","page":"https://www.mornsun.cn/","ty_default":"产品规格书"},
 "people":{"b":"人民电器","page":"https://www.chinapeople.com","ty_default":"说明书"},
 "fotek":{"b":"阳明电机","page":"https://www.fotek.com.tw/zh-cn/download","ty_default":"说明书"},
 "airtac":{"b":"亚德客","page":"https://www.airtac.com/download","ty_default":"产品手册"},
 "chint":{"b":"正泰电器","page":"http://m.chint.com/kunlun/","ty_default":"产品样本"},
 "jelpc":{"b":"佳尔灵气动","page":"https://www.jelpc.com/download/","ty_default":"产品目录"},
 "yatai":{"b":"亚泰仪表","page":"http://www.yatai.sh.cn","ty_default":"使用说明书"},
 "siglent":{"b":"鼎阳科技","page":"https://www.siglent.com/support/resource/","ty_default":"用户手册"},
 "hantek":{"b":"汉泰克","page":"https://www.hantek.com.cn/download","ty_default":"用户手册"},
 "moons":{"b":"鸣志","page":"https://www.moons.com.cn/support-training/downloads","ty_default":"产品手册"},
 "schneider":{"b":"施耐德","page":"https://www.se.com/cn/zh/download/","ty_default":"用户手册"},
 "gwinstek":{"b":"固纬电子","page":"https://www.gwinstek.com.cn/down/208","ty_default":"用户手册"},
 "siemens":{"b":"西门子","page":"https://www.ad.siemens.com.cn/download/","ty_default":"手册"},
 "mitsubishi":{"b":"三菱电机","page":"https://www.mitsubishielectric.com/fa/download/","ty_default":"手册"},
 "cocis":{"b":"无锡科思","page":"https://www.chinacocis.com/download","ty_default":"说明书"},
 "abb":{"b":"ABB","page":"https://motorswechat.abb.com.cn/motor/center/manual/","ty_default":"手册"},
 "chint":{"b":"正泰电器","page":"https://www.chint.com/","ty_default":"说明书"},
 "wago":{"b":"万可电子","page":"https://www.wago.com/cn/","ty_default":"说明书"},
 "weinview":{"b":"威纶通","page":"https://www.weintek.com/","ty_default":"说明书"},
 "fatek":{"b":"永宏电机","page":"https://www.fatek.com/","ty_default":"说明书"},
 "zctech":{"b":"众辰电子","page":"https://www.zctech.com/","ty_default":"说明书"},
 "lanht":{"b":"蓝海华腾","page":"https://www.lanht.com/","ty_default":"说明书"},
 "sick":{"b":"西克SICK","page":"https://www.sick.com/cn/","ty_default":"说明书"},
 "fluke":{"b":"福禄克FLUKE","page":"https://www.fluke.com.cn/","ty_default":"说明书"},
 "kinco":{"b":"步科股份","page":"https://www.kinco.cn/","ty_default":"说明书"},
 "samkoon":{"b":"显控科技","page":"https://www.samkoon.com/","ty_default":"说明书"},
 "flexem":{"b":"繁易电子","page":"https://www.flexem.com/","ty_default":"说明书"},
 "esitron":{"b":"埃斯顿自动化","page":"https://www.estun.com/","ty_default":"说明书"},
 "googol":{"b":"固高自动化","page":"https://www.googoltech.com.cn/","ty_default":"说明书"},
 "knd":{"b":"凯恩帝数控","page":"https://www.knd.com.cn/","ty_default":"说明书"},
 "smc":{"b":"SMC气动","page":"https://www.smc.com.cn/","ty_default":"说明书"},
 "festo":{"b":"费斯托FESTO","page":"https://www.festo.com.cn/","ty_default":"说明书"},
 "keyence":{"b":"基恩士","page":"https://www.keyence.com.cn/downloads/","ty_default":"用户手册"},
 "omron":{"b":"欧姆龙","page":"https://www.fa.omron.com.cn/","ty_default":"用户手册"},
 "delta":{"b":"台达电子","page":"https://downloadcenter.delta-china.com.cn/","ty_default":"操作手册"},
 "yaskawa":{"b":"安川电机","page":"https://www.yaskawa.com.cn/database/","ty_default":"产品说明书"},
 "panasonic":{"b":"松下电器","page":"https://device.panasonic.cn/ac/c/dl_center/manual/","ty_default":"用户手册"},
}

# 自动发现品牌的元数据由采集器写入，动态并入，避免每加一个品牌都改代码
try:
    _auto_meta=json.load(open("auto_brands_meta.json",encoding="utf-8"))
    _n=0
    for _k,_v in _auto_meta.items():
        if _k not in BRANDS and _v.get("b"):
            BRANDS[_k]={"b":_v["b"],"page":_v.get("page",""),"ty_default":_v.get("ty_default","产品手册")}
            _n+=1
    if _n:print("并入自动发现品牌:",_n)
except Exception:
    pass
def clean_title(t,b):
    raw=(t or '').strip()
    t=re.sub(r'\.pdf$','',raw,flags=re.I).strip()
    t=re.sub(r'\s+',' ',t)
    # 标题被站点吞掉（只剩 - _ . 或纯文件编号）时，用可读的兜底标题，避免出现“-”这类垃圾条目
    if not t or re.fullmatch(r'[-_.\s]+',t) or re.fullmatch(r'[0-9A-Fa-f\-]{6,}',t):
        return (b+' 产品资料')
    return t
def models(t):
    # 提取常见型号 token
    cands=re.findall(r'[A-Za-z]{1,6}[-]?[A-Za-z0-9]{1,3}[\-\dA-Za-z]{0,12}',t)
    out=[]
    for c in cands:
        if len(c)>=3 and re.search(r'\d',c):out.append(c)
    return ",".join(dict.fromkeys(out[:6]))
def norm(s):
    return re.sub(r'\s+','',(s or '').lower())

def pdf_key(u):
    """把同一 PDF 的不同 URL 写法归一：host 大小写/www、百分号编码、常见缓存参数。
    路径本身保持大小写和层级，避免把不同文件误合并。"""
    u=(u or '').strip()
    try:
        p=urllib.parse.urlsplit(u)
    except Exception:
        return u
    host=(p.netloc or '').lower()
    if host.startswith('www.'):
        host=host[4:]
    path=urllib.parse.unquote(p.path or '')
    q=[(k,v) for k,v in urllib.parse.parse_qsl(p.query,keep_blank_values=True)
       if k.lower() not in ('v','t','ts','timestamp','_','cache','cb')]
    return urllib.parse.urlunsplit((p.scheme.lower(),host,path,urllib.parse.urlencode(sorted(q)),p.fragment))

def extract_version(t):
    """从标题里提取明确写出的版本号；没有就不填，避免把型号当版本。"""
    t=(t or '').strip()
    m=re.search(r'(?i)(?:^|[\s_\-(（])(?:v|ver\.?|version)\s*([0-9]+(?:\.[0-9]+){0,3})',t)
    if m:return 'V'+m.group(1)
    m=re.search(r'(?i)(?:^|[\s_\-(（])rev(?:ision)?\.?\s*([A-Z0-9]+(?:\.[0-9]+){0,2})',t)
    if m:return 'Rev.'+m.group(1)
    m=re.search(r'版本\s*[:：]?\s*([0-9]+(?:\.[0-9]+){0,3})',t)
    if m:return 'V'+m.group(1)
    m=re.search(r'第\s*([0-9一二三四五六七八九十]+)\s*版',t)
    if m:return '第'+m.group(1)+'版'
    m=re.search(r'(?i)(?:^|[\s_\-(（])([12][0-9]{3})\s*年?版',t)
    if m:return m.group(1)+'版'
    return ''

def detect_lang(t,u=''):
    """按标题和 URL 判断资料语言，避免把英文原厂手册统一写成中文。
    只在有明确线索时判英文/日文/韩文，其余保留中文，减少误判。"""
    title=(t or '').strip()
    raw=title+' '+(u or '')
    # 只认假名/谚文字母，排除「・」「－」等同样落在 Unicode 区段里的标点，
    # 否则松下中文标题里的「・」会被误判成日文。
    if re.search(r'[\u3041-\u3096\u30a1-\u30fa\u30fd-\u30ff]',raw): return '日文'
    if re.search(r'[\uac00-\ud7af]',raw): return '韩文'
    if re.search(r'中英(?:文|对照)|双语',title): return '中英'
    # 明确标注的语言优先
    if re.search(r'\[(?:英文|English)\]|\bEnglish\b',title,re.I): return '英文'
    if re.search(r'\[(?:中文|简体|繁体)\]|中文版|中文说明书',title): return '中文'
    # 中文手册常用词，出现即按中文处理
    if re.search(r'说明书|手册|用户指南|使用指南|安装指南|选型|样本|操作|维护|资料',title): return '中文'
    cjk=len(re.findall(r'[\u4e00-\u9fff]',title))
    latin=len(re.findall(r'[A-Za-z]',title))
    # 明确的英文资料类型词，且中文只剩品牌名/少量说明时判英文；
    # 不单凭“标题里英文字母多”就判英文，避免把「台达 ISPSoft V3.25」这类
    # 中文软件手册误标成英文。
    if re.search(r'User\s+Guide|Instruction|Manual|Datasheet|Data\s+Sheet|Technical|Operating|Installation|Quick\s+Start|Brochure|Catalog',title,re.I):
        if cjk == 0 or latin >= cjk*2: return '英文'
    # URL 语言目录/文件名标记（不匹配域名中的 en）
    path=u or ''
    try:
        path=urllib.parse.urlsplit(path).path
    except Exception:
        pass
    if re.search(r'(?:^|[/_.-])(?:en|eng|english)(?:[/_.-]|$)',path,re.I): return '英文'
    if re.search(r'(?:^|[/_.-])(?:jp|ja|japanese)(?:[/_.-]|$)',path,re.I): return '日文'
    return '中文'

def fmt_size(v):
    """统一为前端使用的可读大小；只接受字节数或已带单位的字符串。"""
    if v in (None,'',0,'0'): return ''
    if isinstance(v,(int,float)):
        n=float(v)
        if n <= 0: return ''
        for unit in ('B','KB','MB','GB'):
            if n < 1024 or unit == 'GB':
                return ('%d %s' % (n,unit)) if unit=='B' else ('%.1f %s' % (n,unit))
            n/=1024
    s=str(v).strip()
    if re.fullmatch(r'\d+(?:\.\d+)?',s):
        return fmt_size(float(s))
    if re.search(r'\d',s) and re.search(r'(?i)b|kb|mb|gb',s):
        return s.replace('  ',' ')
    return ''

def normalize_date(s):
    """把各种日期格式统一成 YYYY-MM-DD，便于排序"""
    if not s: return ""
    s=str(s).strip()
    # 去掉时间部分
    s=re.split(r'[ T]',s)[0]
    # YYYY.M.D 或 YYYY/M/D
    m=re.match(r'^(\d{4})[./](\d{1,2})[./](\d{1,2})$',s)
    if m:
        y,mo,d=m.groups()
        return f"{y}-{int(mo):02d}-{int(d):02d}"
    # YYYY-M-D
    m=re.match(r'^(\d{4})-(\d{1,2})-(\d{1,2})$',s)
    if m:
        y,mo,d=m.groups()
        return f"{y}-{int(mo):02d}-{int(d):02d}"
    # YYYY年M月D日
    m=re.match(r'^(\d{4})年(\d{1,2})月(\d{1,2})日$',s)
    if m:
        y,mo,d=m.groups()
        return f"{y}-{int(mo):02d}-{int(d):02d}"
    return s
# 品牌默认接入日期（用于d字段为空时填充，让"最新入库"正常排序）
BRAND_DATE={
 "siemens":"2026-09-29 09:30:00","mitsubishi":"2026-09-29 09:15:00","cocis":"2026-09-29 09:00:00","abb":"2026-09-29 08:45:00","powtran":"2026-09-29 08:30:00",
 "schneider":"2026-09-25 10:00:00","gwinstek":"2026-09-25 09:00:00",
 "moons":"2026-09-24 14:00:00","siglent":"2026-09-24 13:00:00","hantek":"2026-09-24 12:00:00",
 "airtac":"2026-09-23 16:00:00","chint":"2026-09-23 15:00:00","jelpc":"2026-09-23 14:00:00",
 "growatt":"2026-09-23 13:00:00","delixi":"2026-09-23 12:00:00","fuling":"2026-09-23 11:00:00",
 "shenler":"2026-09-23 10:00:00","huibang":"2026-09-23 09:00:00","kaimin":"2026-09-23 08:00:00",
 "gclsi":"2026-09-23 07:00:00","people":"2026-09-23 06:00:00","fotek":"2026-09-23 05:00:00",
 "yatai":"2026-09-23 04:00:00",
}
def rec(b,page,ty,t,d,v,u,size,pages,cat="",ct=""):
    t=clean_title(t,b)
    kw=(b+" "+t+" "+cat+" "+models(t)).strip()
    # d字段为空时用品牌接入日期填充
    if not d:
        # 从page反查品牌key
        bkey=""
        for k,v2 in BRANDS.items():
            if v2.get("b")==b:
                bkey=k;break
        d=BRAND_DATE.get(bkey,"2026-01-01")
    d=normalize_date(d)
    # ct采集时间：优先用传入值，否则用品牌接入日期（新接入品牌排在前面）
    if not ct:
        bkey=""
        for k,v2 in BRANDS.items():
            if v2.get("b")==b:
                bkey=k;break
        ct=BRAND_DATE.get(bkey,d or "2026-01-01")
    # 精简字段：url 与 pdf 重复、_sx 由前端启动时统一计算，可省约 25% 传输体积
    return {"t":t,"b":b,"d":d or "","ty":ty or "说明书","v":v or "","l":detect_lang(t,u),
      "pdf":_fix_local(u),"size":size or "","kw":kw,
      "sum":(("%s %s（共%d页），来源品牌官网，支持在线预览与下载。"%(b,cat or ty,pages))
             if pages and str(u).lower().split("?")[0].endswith(".pdf")
             else (("%s %s（共%d页），来源品牌官网，可前往官网下载页面获取。"%(b,cat or ty,pages))
                   if pages else "%s %s，来源品牌官网，可前往官网下载页面获取。"%(b,cat or ty))),
      "src":"官网直链","pages":pages or 0,"ct":ct}

out=[]

def _fix_local(u):
    if not isinstance(u,str): return u
    u=normalize_pdf(u)
    return u.replace("/data/pdf/","/pdfs/")

def load(brand):
    fn=brand+"_manifest.json"
    if os.path.exists(fn):
        return json.load(open(fn,encoding="utf-8"))
    return []

# 各品牌
for x in load("elitech"):
    info=BRANDS["elitech"]
    out.append(rec(info["b"],info["page"],"说明书",x.get("t"),x.get("d"),"",x.get("u"),"",x.get("pages"),x.get("cat","")))
for x in load("xinje"):
    info=BRANDS["xinje"]
    # 用官网外链（reader.html 自动代理，绕过 cdn.xinje.com 防盗链）
    _u=x.get("u")
    r=rec(info["b"],info["page"],"产品手册",x.get("t"),x.get("d"),x.get("v"),_u,x.get("size_h",""),x.get("pages"))
    out.append(r)
for x in load("leisai"):
    info=BRANDS["leisai"]
    out.append(rec(info["b"],info["page"],"选型手册" if "选型" in (x.get("cat") or "") else "产品手册",x.get("t"),x.get("d"),x.get("v"),x.get("u"),"",x.get("pages"),x.get("cat","")))
for x in load("sinee"):
    info=BRANDS["sinee"]
    ty="宣传样本" if "宣传" in (x.get("cat") or "") else "用户手册"
    out.append(rec(info["b"],info["page"],ty,x.get("t"),x.get("d",""),"",x.get("u"),"",x.get("pages"),x.get("cat","")))
for x in load("oura"):
    info=BRANDS["oura"]
    ty="宣传资料" if "宣传" in (x.get("cat") or "") else "用户手册"
    out.append(rec(info["b"],info["page"],ty,x.get("t"),x.get("d",""),"",x.get("u"),"",x.get("pages"),x.get("cat","")))
for x in load("hcfa"):
    info=BRANDS["hcfa"]
    out.append(rec(info["b"],info["page"],"说明书",x.get("t"),"","",x.get("u"),"",x.get("pages")))
for x in load("invt"):
    info=BRANDS["invt"]
    cat=x.get("cat","") or ""
    out.append(rec(info["b"],info["page"],cat or "说明书",x.get("t"),x.get("d"),x.get("v"),x.get("u"),"",x.get("pages"),cat))
# 金田链接清单是 jintian_pw_links.json
jt=json.load(open("jintian_pw_links.json",encoding="utf-8")) if os.path.exists("jintian_pw_links.json") else []
# 若有 manifest 补充页数
jt_pages={}
if os.path.exists("jintian_manifest.json"):
    for x in json.load(open("jintian_manifest.json",encoding="utf-8")):jt_pages[x.get("u","")]=x.get("pages",0)
for x in jt:
    info=BRANDS["jintian"]
    out.append(rec(info["b"],info["page"],"说明书",x.get("t"),x.get("d",""),"",x.get("u"),"",jt_pages.get(x.get("u",""),0)))
for x in load("coolmay"):
    info=BRANDS["coolmay"]
    cat=x.get("cat","")
    ty="宣传画册" if "画册" in cat or "宣传" in cat else "用户手册"
    out.append(rec(info["b"],info["page"],ty,x.get("t"),"","",x.get("u"),"",x.get("pages"),cat))
for x in load("veichi"):
    info=BRANDS["veichi"]
    out.append(rec(info["b"],info["page"],"用户手册",x.get("t"),x.get("d"),"",x.get("u"),"",x.get("pages")))
for x in load("mcgs"):
    info=BRANDS["mcgs"]
    out.append(rec(info["b"],info["page"],"用户手册",x.get("t"),x.get("d"),"",x.get("u"),"",x.get("pages"),x.get("cat","")))
for x in load("amsamotion"):
    info=BRANDS["amsamotion"]
    out.append(rec(info["b"],info["page"],"产品手册",x.get("t"),"","",x.get("u"),"",x.get("pages")))
for x in load("senlan"):
    info=BRANDS["senlan"]
    out.append(rec(info["b"],info["page"],"用户手册",x.get("t"),"","",x.get("u"),"",x.get("pages")))
for x in load("easydrive"):
    info=BRANDS["easydrive"]
    out.append(rec(info["b"],info["page"],"用户手册",x.get("t"),"","",x.get("u"),"",x.get("pages")))
for x in load("inovance"):
    info=BRANDS["inovance"]
    out.append(rec(info["b"],info["page"],x.get("type","用户手册"),x.get("name"),x.get("date",""),"",x.get("url"),"",x.get("pages"),x.get("type","")))
for x in load("enc"):
    info=BRANDS["enc"]
    out.append(rec(info["b"],info["page"],x.get("type","使用手册"),x.get("name"),"","",x.get("url"),"",x.get("pages")))
for x in load("cotion"):
    info=BRANDS["cotion"]
    out.append(rec(info["b"],info["page"],x.get("type","用户手册"),x.get("name"),"","",x.get("url"),"",x.get("pages"),x.get("type","")))
for x in load("gongbei"):
    info=BRANDS["gongbei"]
    out.append(rec(info["b"],info["page"],x.get("type","产品说明书"),x.get("name"),"","",x.get("url"),"",x.get("pages")))
for x in load("meanwell"):
    info=BRANDS["meanwell"]
    out.append(rec(info["b"],info["page"],x.get("type","产品手册"),x.get("name"),"","",x.get("url"),"",x.get("pages")))
for x in load("santak"):
    info=BRANDS["santak"]
    out.append(rec(info["b"],info["page"],x.get("type","使用手册"),x.get("name"),"","",x.get("url"),"",x.get("pages")))
for x in load("simphoenix"):
    info=BRANDS["simphoenix"]
    out.append(rec(info["b"],info["page"],x.get("type","用户手册"),x.get("name"),"","",x.get("url"),"",x.get("pages")))
for x in load("gtake"):
    info=BRANDS["gtake"]
    out.append(rec(info["b"],info["page"],x.get("type","用户手册"),x.get("name"),"","",x.get("url"),"",x.get("pages")))
for x in load("tengen"):
    info=BRANDS["tengen"]
    out.append(rec(info["b"],info["page"],x.get("type","产品手册"),x.get("name"),"","",x.get("url"),"",x.get("pages")))
for x in load("hiconics"):
    info=BRANDS["hiconics"]
    out.append(rec(info["b"],info["page"],x.get("type","产品手册"),x.get("name"),"","",x.get("url"),"",x.get("pages")))
for x in load("ema"):
    info=BRANDS["ema"]
    out.append(rec(info["b"],info["page"],x.get("type","产品手册"),x.get("name"),"","",x.get("url"),"",x.get("pages")))
for x in load("banner"):
    info=BRANDS["banner"]
    out.append(rec(info["b"],info["page"],x.get("type","产品手册"),x.get("name"),"","",x.get("url"),"",x.get("pages")))
for x in load("sanyou"):
    info=BRANDS["sanyou"]
    out.append(rec(info["b"],info["page"],x.get("type","产品手册"),x.get("name"),"","",x.get("url"),"",x.get("pages")))
for x in load("yudian"):
    info=BRANDS["yudian"]
    out.append(rec(info["b"],info["page"],x.get("type","产品手册"),x.get("name"),"","",x.get("url"),"",x.get("pages")))
for x in load("cincon"):
    info=BRANDS["cincon"]
    out.append(rec(info["b"],info["page"],x.get("type","用户手册"),x.get("name"),"","",x.get("url"),"",x.get("pages")))
for x in load("hollysys"):
    info=BRANDS["hollysys"]
    out.append(rec(info["b"],info["page"],x.get("type","产品手册"),x.get("name"),"","",x.get("url"),"",x.get("pages")))
for x in load("hongfa"):
    info=BRANDS["hongfa"]
    out.append(rec(info["b"],info["page"],x.get("type","产品手册"),x.get("name"),"","",x.get("url"),"",x.get("pages")))
for x in load("haiwell"):
    info=BRANDS["haiwell"]
    out.append(rec(info["b"],info["page"],x.get("type","产品手册"),x.get("name"),"","",x.get("url"),"",x.get("pages")))
for x in load("hongrun"):
    info=BRANDS["hongrun"]
    out.append(rec(info["b"],info["page"],x.get("type","说明书"),x.get("name"),"","",x.get("url"),"",x.get("pages")))
for x in load("wideplus"):
    info=BRANDS["wideplus"]
    out.append(rec(info["b"],info["page"],x.get("type","使用手册"),x.get("name"),"","",x.get("url"),"",x.get("pages")))
for x in load("anthone"):
    info=BRANDS["anthone"]
    out.append(rec(info["b"],info["page"],x.get("type","说明书"),x.get("name"),"","",x.get("url"),"",x.get("pages")))
for x in load("lazzen"):
    info=BRANDS["lazzen"]
    out.append(rec(info["b"],info["page"],x.get("type","产品说明书"),x.get("name"),"","",x.get("url"),"",x.get("pages")))
for x in load("yankong"):
    info=BRANDS["yankong"]
    out.append(rec(info["b"],info["page"],x.get("type","产品手册"),x.get("name"),"","",x.get("url"),"",x.get("pages")))
for x in load("huceen"):
    info=BRANDS["huceen"]
    out.append(rec(info["b"],info["page"],x.get("type","产品手册"),x.get("name"),"","",x.get("url"),"",x.get("pages")))
for x in load("mege"):
    info=BRANDS["mege"]
    out.append(rec(info["b"],info["page"],x.get("type","产品样册"),x.get("name"),"","",x.get("url"),"",x.get("pages")))
for x in load("lanbao"):
    info=BRANDS["lanbao"]
    out.append(rec(info["b"],info["page"],x.get("type","产品手册"),x.get("name"),"","",x.get("url"),"",x.get("pages")))
for x in load("alpha"):
    info=BRANDS["alpha"]
    out.append(rec(info["b"],info["page"],x.get("type","用户手册"),x.get("name"),"","",x.get("url"),"",x.get("pages")))
for x in load("xichi"):
    info=BRANDS["xichi"]
    out.append(rec(info["b"],info["page"],x.get("type","使用说明书"),x.get("name"),"","",x.get("url"),"",x.get("pages")))
for x in load("anbangxin"):
    info=BRANDS["anbangxin"]
    out.append(rec(info["b"],info["page"],x.get("type","说明书"),x.get("name"),"","",x.get("url"),"",x.get("pages")))
for x in load("huazhong"):
    info=BRANDS["huazhong"]
    out.append(rec(info["b"],info["page"],x.get("type","用户手册"),x.get("name"),"","",x.get("url"),"",x.get("pages")))
for x in load("gskcnc"):
    info=BRANDS["gskcnc"]
    out.append(rec(info["b"],info["page"],x.get("type","使用手册"),x.get("name"),"","",x.get("url"),"",x.get("pages")))
for x in load("westpow"):
    info=BRANDS["westpow"]
    out.append(rec(info["b"],info["page"],x.get("type","说明书"),x.get("name"),"","",x.get("url"),"",x.get("pages")))
for x in load("microsensor"):
    info=BRANDS["microsensor"]
    out.append(rec(info["b"],info["page"],x.get("type","产品说明书"),x.get("name"),"","",x.get("url"),"",x.get("pages")))
for x in load("growatt"):
    info=BRANDS["growatt"]
    out.append(rec(info["b"],info["page"],x.get("type","产品手册"),x.get("name"),"","",x.get("url"),"",x.get("pages")))
for x in load("delixi"):
    info=BRANDS["delixi"]
    out.append(rec(info["b"],info["page"],x.get("type","使用说明书"),x.get("name"),"","",x.get("url"),"",x.get("pages")))
for x in load("fuling"):
    info=BRANDS["fuling"]
    out.append(rec(info["b"],info["page"],x.get("type","使用手册"),x.get("name"),"","",x.get("url"),"",x.get("pages")))
for x in load("shenler"):
    info=BRANDS["shenler"]
    out.append(rec(info["b"],info["page"],x.get("type","产品手册"),x.get("name"),"","",x.get("url"),"",x.get("pages")))
for x in load("huibang"):
    info=BRANDS["huibang"]
    out.append(rec(info["b"],info["page"],x.get("type","说明书"),x.get("name"),"","",x.get("url"),"",x.get("pages")))
for x in load("kaimin"):
    info=BRANDS["kaimin"]
    out.append(rec(info["b"],info["page"],x.get("type","使用说明书"),x.get("name"),"","",x.get("url"),"",x.get("pages")))
for x in load("gclsi"):
    info=BRANDS["gclsi"]
    out.append(rec(info["b"],info["page"],x.get("type","安装手册"),x.get("name"),"","",x.get("url"),"",x.get("pages")))
for x in load("people"):
    info=BRANDS["people"]
    out.append(rec(info["b"],info["page"],x.get("type","说明书"),x.get("name"),"","",x.get("url"),"",x.get("pages")))
for x in load("fotek"):
    info=BRANDS["fotek"]
    out.append(rec(info["b"],info["page"],x.get("type","说明书"),x.get("name"),"","",x.get("url"),"",x.get("pages")))
for x in load("airtac"):
    info=BRANDS["airtac"]
    out.append(rec(info["b"],info["page"],x.get("type","产品手册"),x.get("name"),"","",x.get("url"),"",x.get("pages")))
for x in load("chint"):
    info=BRANDS["chint"]
    out.append(rec(info["b"],info["page"],x.get("type","产品样本"),x.get("name"),"","",x.get("url"),"",x.get("pages")))
for x in load("jelpc"):
    info=BRANDS["jelpc"]
    out.append(rec(info["b"],info["page"],x.get("type","产品目录"),x.get("name"),"","",x.get("url"),"",x.get("pages")))
for x in load("yatai"):
    info=BRANDS["yatai"]
    out.append(rec(info["b"],info["page"],x.get("type","使用说明书"),x.get("name"),"","",x.get("url"),"",x.get("pages")))
for x in load("siglent"):
    info=BRANDS["siglent"]
    out.append(rec(info["b"],info["page"],x.get("type","用户手册"),x.get("name"),"","",x.get("url"),"",x.get("pages")))
for x in load("hantek"):
    info=BRANDS["hantek"]
    out.append(rec(info["b"],info["page"],x.get("type","用户手册"),x.get("name"),"","",x.get("url"),"",x.get("pages")))
for x in load("moons"):
    info=BRANDS["moons"]
    out.append(rec(info["b"],info["page"],x.get("type","产品手册"),x.get("name"),"","",x.get("url"),"",x.get("pages")))
for x in load("schneider"):
    info=BRANDS["schneider"]
    _u=x.get("url")
    out.append(rec(info["b"],info["page"],x.get("type","用户手册"),x.get("name"),"","",_u,x.get("size",""),x.get("pages")))
for x in load("gwinstek"):
    info=BRANDS["gwinstek"]
    out.append(rec(info["b"],info["page"],x.get("type","用户手册"),x.get("name"),"","",x.get("url"),x.get("size",""),x.get("pages")))
for x in load("siemens"):
    info=BRANDS["siemens"]
    out.append(rec(info["b"],info["page"],x.get("type","手册"),x.get("name"),"","",x.get("url"),x.get("size",""),x.get("pages")))
for x in load("mitsubishi"):
    info=BRANDS["mitsubishi"]
    # 用官网外链（reader.html 自动代理）
    _u=x.get("url")
    out.append(rec(info["b"],info["page"],x.get("category","手册"),x.get("name"),"","",_u,x.get("size",""),x.get("pages")))
for x in load("cocis"):
    info=BRANDS["cocis"]
    # 用官网外链（reader.html 自动代理；压缩包会提示到官网查看）
    pdf_url=x.get("url")
    out.append(rec(info["b"],info["page"],x.get("category","说明书"),x.get("name"),"","",pdf_url,x.get("size",""),x.get("pages")))
for x in load("abb_motor"):
    info=BRANDS["abb"]
    out.append(rec(info["b"],info["page"],x.get("cat","手册"),x.get("name"),"","",x.get("url"),x.get("size",""),x.get("pages")))
# 普传：kv_powtran.json 已是标准格式，补充 src/ct
if os.path.exists("kv_powtran.json"):
    powtran_ct=BRAND_DATE.get("powtran","2026-09-20")
    for x in json.load(open("kv_powtran.json",encoding="utf-8")):
        r=dict(x);r["src"]="官网直链";r["pages"]=0
        r.pop("_sx",None);r.pop("url",None)
        r["ct"]=powtran_ct
        out.append(r)

# === 全量扫描：把所有有manifest的BRANDS品牌纳入（兼容多种字段格式）===
for _bk,_info in BRANDS.items():
    _mf=_bk+"_manifest.json"
    if not os.path.exists(_mf):continue
    try:_items=json.load(open(_mf,encoding="utf-8"))
    except:continue
    if not isinstance(_items,list):continue
    for x in _items:
        if not isinstance(x,dict):continue
        # 兼容多种字段名
        _t=x.get("t") or x.get("name") or x.get("title") or ""
        _u=x.get("u") or x.get("url") or x.get("pdf") or ""
        if not _u:continue
        if _u.startswith("pdfs/"):_u="/"+_u
        _d=x.get("d") or x.get("date") or ""
        _ty=x.get("cat") or x.get("category") or x.get("type") or _info.get("ty_default","说明书")
        _pg=x.get("pages") or 0
        _rec=rec(_info["b"],_info["page"],_ty,_t,_d,"",_u,x.get("size",""),_pg,_ty,x.get("ct",""))
        if x.get("at"): _rec["at"]=x.get("at")
        if x.get("o"): _rec["o"]=x.get("o")
        out.append(_rec)

# 去重（按 pdf URL）+ 采集时间继承
# 读取旧docs-3.js，已有文档保持原ct，新增文档ct设为当前时间
old_ct={}
old_recs=[]
try:
    import glob, re as _re
    _old_files=sorted(glob.glob("../dist/data/docs-3*.js"))
    if not _old_files and os.path.exists("../dist/data/docs-3.js"):
        _old_files=["../dist/data/docs-3.js"]
    for _fn in _old_files:
        with open(_fn,"r",encoding="utf-8") as f:
            old_content=f.read()
        m=_re.search(r'DOCS=DOCS\.concat\((\[.*\])\);',old_content,re.DOTALL)
        if m:
            for r in json.loads(m.group(1)):
                old_recs.append(r)
                if r.get("pdf") and r.get("ct"):
                    old_ct[r["pdf"]]=r["ct"]
    print("继承旧采集时间记录数:",len(old_ct))
except Exception as e:
    print("读取旧数据分片失败:",e)

# 旧分片 docs-1/docs-2 中的 PDF 文件也纳入去重范围，避免重建 docs-3 时又把重复项加回来。
# 只对「.pdf 文件 URL」生效；/download 这类下载页可能对应多个型号，不能合并。
legacy_seen=set()
try:
    import re as _lre
    for _lf in ("../dist/data/docs-1.js","../dist/data/docs-2.js"):
        if not os.path.exists(_lf):
            continue
        _lt=open(_lf,encoding="utf-8").read()
        _li=_lt.find("["); _lj=_lt.rfind("]")
        if _li<0 or _lj<=_li:
            continue
        for _lr in json.loads(_lt[_li:_lj+1]):
            _lu=_lr.get("pdf") or ""
            if _lu.startswith("http") and _lre.search(r"\.pdf(?:$|[?#])",_lu,re.I):
                legacy_seen.add(pdf_key(_lu))
    print("旧分片PDF去重集合:",len(legacy_seen))
except Exception as _e:
    print("读取旧分片PDF集合失败:",_e)

now_str=time.strftime("%Y-%m-%d %H:%M:%S",time.localtime())
seen=set();uniq=[]
for r in out:
    raw=r.get("pdf") or ""
    # 先补全已知的相对路径，再做http过滤
    if raw.startswith("/filevault-ext/"):
        raw = "https://www.inovance.com" + raw
        r["pdf"] = raw
    # 过滤无有效外链的记录（空URL会导致无法预览）
    if not raw.startswith("http"):
        continue
    k=pdf_key(raw)
    if k in seen or k in legacy_seen:continue
    seen.add(k)
    # 采集时间策略：已有文档继承原ct，新增文档用rec函数设置的品牌接入日期
    if k in old_ct:
        r["ct"]=old_ct[k]
    elif not r.get("ct"):
        # 新增文档且未设置ct：用当前采集时间
        r["ct"]=now_str
    uniq.append(r)

# 保留历史“孤儿品牌”记录：某些品牌由一次性脚本写入分片、没有 manifest，
# 重建时若直接丢弃会导致总数骤减。仅保留新数据中完全不存在的品牌。
try:
    _new_brands={r.get("b") for r in uniq}
    _keep=0
    for r in old_recs:
        k=pdf_key(r.get("pdf") or "")
        if not k.startswith("http") or k in seen:continue
        if (r.get("b") or "") in _new_brands:continue
        r.pop("url",None);r.pop("_sx",None)
        seen.add(k);uniq.append(r);_keep+=1
    if _keep:print("保留历史孤儿品牌记录:",_keep)
except Exception as e:
    print("保留历史记录失败:",e)

# === 本地PDF匹配已禁用 ===
# 30GB PDF 无法通过 git 部署到 Cloudflare Pages，本地路径线上会 404。
# 统一保留品牌官网外链 URL，由 reader.html 通过 /api/proxy/pdf 代理中转，
# 自动绕过 CORS 与防盗链。仅保留 URL 修复/补全逻辑。
import urllib.parse
_matched = 0
for _r in uniq:
    _pdf = _r.get("pdf") or ""
    # 全局规范化：修复双 pdfs 等错误路径
    if "/pdfs/pdfs/" in _pdf:
        _pdf = _pdf.replace("/pdfs/pdfs/", "/pdfs/")
        _r["pdf"] = _pdf
    # 补全汇川等品牌的残缺相对路径
    if _pdf.startswith("/filevault-ext/"):
        _pdf = "https://www.inovance.com" + _pdf
        _r["pdf"] = _pdf
print(f"本地PDF匹配已禁用（统一外链+代理），记录数: {len(uniq)}")

# 站内镜像：已有本地副本的外链改用站内文件，靠 Release 分发包送上线。
# 厂商改版、登录墙、防盗链都不会再让资料打不开，也能纳入全文索引。
_mirror = {}
if os.path.exists("local_mirror.json"):
    try:
        _mirror = json.load(open("local_mirror.json", encoding="utf-8"))
    except Exception as _e:
        print("镜像映射读取失败", _e)
if _mirror:
    _hit = 0
    for _r in uniq:
        _u = _r.get("pdf") or ""
        _m = _mirror.get(_u)
        if _m:
            _r["o"] = _u
            _r["pdf"] = "/" + _m
            _r["src"] = "站内镜像"
            _hit += 1
    print(f"站内镜像替换 {_hit} 条 / 映射 {len(_mirror)} 条")
    # 不同外链可能指向同一份本地文件，替换后按 pdf 去重
    _seen2 = set()
    _uniq2 = []
    for _r in uniq:
        _k = (_r.get("pdf"), (_r.get("t") or "").strip())
        if _k in _seen2:
            continue
        _seen2.add(_k)
        _uniq2.append(_r)
    print(f"镜像去重 {len(uniq)} -> {len(_uniq2)}")
    uniq = _uniq2

# 压缩包（.rar/.zip）说明书已在站内解包为 /pdfs/*.pdf：构建时按映射替换，保证重建后仍可预览
import json as _json, re as _re
_mf = "materialized.json"
if os.path.exists(_mf):
    try:
        _map = {}
        for _m in _json.load(open(_mf, encoding="utf-8")):
            if _m.get("url") and _m.get("out"):
                _map.setdefault(_m["url"], []).append(_m)
        _final, _seen = [], set()
        for _r in uniq:
            _u = _r.get("pdf") or ""
            if _re.search(r"\.(rar|zip)$", _u, _re.I) and _u in _map:
                for _m in _map[_u]:
                    _nr = dict(_r)
                    _nr["pdf"] = str(_m["out"]).replace("/data/pdf/","/pdfs/")
                    _nr["t"] = (_m.get("title") or _r.get("t") or "")[:80]
                    _nr["src"] = (_r.get("src") or "").split("（")[0] + "（站内解包）"
                    if _nr["pdf"] in _seen:
                        continue
                    _seen.add(_nr["pdf"])
                    _final.append(_nr)
            else:
                _final.append(_r)
        uniq = _final
        print("压缩包映射完成，记录数: %d" % len(uniq))
    except Exception as _e:
        print("压缩包映射失败:", _e)


# 用各品牌 manifest 中已有的元数据回填 size/pages（不下载 PDF，不编造未知值）
try:
    _size_map={};_page_map={}
    for _mf in glob.glob("*_manifest.json"):
        try:_items=json.load(open(_mf,encoding="utf-8"))
        except Exception:continue
        if not isinstance(_items,list):continue
        for _x in _items:
            if not isinstance(_x,dict):continue
            _u=_x.get("u") or _x.get("url") or _x.get("pdf") or ""
            if not isinstance(_u,str) or not _u:continue
            for _k in {_u,pdf_key(_u)}:
                if _x.get("size"):_size_map[_k]=_x.get("size")
                if _x.get("pages"):_page_map[_k]=_x.get("pages")
    _fs=_fp=_fv=0
    for _r in uniq:
        _u=_r.get("pdf") or ""
        _ks=(_u,pdf_key(_u))
        if not _r.get("size"):
            _v=next((_size_map[_k] for _k in _ks if _size_map.get(_k)),None)
            if _v:
                _sv=fmt_size(_v)
                if _sv:_r["size"]=_sv;_fs+=1
        if not _r.get("pages"):
            _v=next((_page_map[_k] for _k in _ks if _page_map.get(_k)),None)
            try:_pv=int(float(_v))
            except Exception:_pv=0
            if _pv>0:
                _r["pages"]=_pv;_fp+=1
                _b=_r.get("b") or "";_ty=_r.get("ty") or "说明书"
                if _u.lower().split("?")[0].endswith(".pdf"):
                    _r["sum"]="%s %s（共%d页），来源品牌官网，支持在线预览与下载。"%(_b,_ty,_pv)
                else:
                    _r["sum"]="%s %s（共%d页），来源品牌官网，可前往官网下载页面获取。"%(_b,_ty,_pv)
        if not _r.get("v"):
            _vv=extract_version(_r.get("t") or _r.get("title") or "")
            if _vv:_r["v"]=_vv;_fv+=1
    print("元数据回填: size %d 条, pages %d 条, version %d 条" % (_fs,_fp,_fv))
except Exception as _e:
    print("元数据回填失败:",_e)

json.dump(uniq,open("docs_new_records.json","w",encoding="utf-8"),ensure_ascii=False,indent=1)
# 最终全局清理：修复任何残留的双 pdfs 路径
for _r in uniq:
    if "/pdfs/pdfs/" in (_r.get("pdf") or ""):
        _r["pdf"] = _r["pdf"].replace("/pdfs/pdfs/","/pdfs/")
# 写 JS 分片：按品牌聚合后切成 4 块，单块控制在 3MB 以内
# （Cloudflare 对超大文件的 brotli 实时压缩会超时，必须拆分）
from collections import Counter
import math

def _pack(records, parts=4):
    """按品牌聚合、均衡切分为 parts 块，避免同一品牌被切得太散"""
    if not records:
        return [[] for _ in range(parts)]
    by_brand = {}
    for r in records:
        by_brand.setdefault(r.get("b",""), []).append(r)
    target = math.ceil(len(records)/parts)
    chunks, cur = [], []
    for _b, rs in sorted(by_brand.items(), key=lambda kv: -len(kv[1])):
        if cur and len(cur)+len(rs) > target and len(chunks) < parts-1:
            chunks.append(cur); cur=[]
        cur.extend(rs)
    chunks.append(cur)
    while len(chunks) < parts:
        chunks.append([])
    return chunks

# 补充记录：采集器失败但已确认入库的记录，保证重建不回退
try:
    _ex=json.load(open("extra_records.json",encoding="utf-8"))
    _have=set(_r.get("pdf") for _r in uniq)
    _add=0
    for _r in _ex:
        if _r.get("pdf") and _r["pdf"] not in _have:
            uniq.append(_r);_have.add(_r["pdf"]);_add+=1
    print("补充记录: %d 条" % _add)
except Exception as _e:
    pass

# 入库时间：与上一版分片比对，新出现的 URL 标记 at（首页“最新入库”按它排序）
try:
    import glob as _glob, datetime as _dt
    _prev={}
    for _fp in _glob.glob(os.path.join("..","dist","data","docs-3*.js"))+_glob.glob("docs-3*.js"):
        try:
            _t=open(_fp,encoding="utf-8").read();_i=_t.find("[");_j=_t.rfind("]")
            if _i<0: continue
            for _d in _json.loads(_t[_i:_j+1]):
                if _d.get("pdf"): _prev[_d["pdf"]]=_d.get("at")
                if _d.get("o"): _prev[_d["o"]]=_d.get("at")
        except Exception: pass
    _today=_dt.datetime.now().strftime("%Y-%m-%d")
    _newcnt=0
    for _r in uniq:
        _u=_r.get("o") or _r.get("pdf") or ""
        if not _u: continue
        if _u not in _prev:
            _r["at"]=_today; _newcnt+=1
        elif not _r.get("at") and _prev.get(_u):
            # 老文档继承上一版真实入库时间，避免每次重建把 at 丢掉
            _r["at"]=_prev[_u]
    print("标记入库时间: %d 条为 %s" % (_newcnt,_today))
except Exception as _e:
    print("标记入库时间失败:",_e)

# 补齐缺失文件大小：由 enrich_sizes.py 用 HEAD/Range 探测后缓存在 size_map.json。
# 只补空值，不覆盖 manifest 里已有的精确大小。
try:
    _size_map=json.load(open("size_map.json",encoding="utf-8"))
    _filled=0
    for _r in uniq:
        if _r.get("size"):
            continue
        _n=_size_map.get(_r.get("pdf") or "")
        if _n:
            _r["size"]=fmt_size(_n)
            _filled+=1
    if _filled:
        print("补齐文件大小:",_filled,"条")
except Exception as _e:
    print("读取 size_map 失败:",_e)

# 补齐缺失页数：由 enrich_pages.py 实际读取 PDF 后缓存在 pages_map.json。
try:
    _pages_map=json.load(open("pages_map.json",encoding="utf-8"))
    _filled=0
    for _r in uniq:
        if _r.get("pages"):
            continue
        _pv=_pages_map.get(_r.get("pdf") or "")
        try:_pv=int(_pv)
        except Exception:_pv=0
        if _pv>0:
            _r["pages"]=_pv
            _filled+=1
            _b=_r.get("b") or "";_ty=_r.get("ty") or "说明书";_u=_r.get("pdf") or ""
            if _u.lower().split("?")[0].endswith(".pdf"):
                _r["sum"]="%s %s（共%d页），来源品牌官网，支持在线预览与下载。"%(_b,_ty,_pv)
            else:
                _r["sum"]="%s %s（共%d页），来源品牌官网，可前往官网下载页面获取。"%(_b,_ty,_pv)
    if _filled:
        print("补齐页数:",_filled,"条")
except Exception as _e:
    print("读取 pages_map 失败:",_e)

SUFFIXES = ["a","b","c","d"]
chunks = _pack(uniq, len(SUFFIXES))
total_size = 0
for sfx, part in zip(SUFFIXES, chunks):
    fn = "docs-3%s.js" % sfx
    body = json.dumps(part, ensure_ascii=False, separators=(",",":"))
    with open(fn, "w", encoding="utf-8") as f:
        f.write("/* 工书库数据分片3%s：品牌官网免费直链（自动采集，每3小时增量更新） */\n" % sfx)
        f.write("DOCS=DOCS.concat(")
        f.write(body)
        f.write(");\n")
    total_size += os.path.getsize(fn)
    print("  %s: %d 条 / %.2f MB" % (fn, len(part), os.path.getsize(fn)/1048576))

# 同步到 dist（本地构建可直接部署；workflow 也会再复制一次）
_dist = "../dist/data"
if os.path.isdir(_dist):
    import glob as _g
    for fn in _g.glob(os.path.join(_dist, "docs-3*.js")):
        os.remove(fn)
    for sfx in SUFFIXES:
        src = "docs-3%s.js" % sfx
        if os.path.exists(src):
            import shutil
            shutil.copyfile(src, os.path.join(_dist, src))
    print("已同步到 dist/data，并清理旧的大分片")

# 用实际入库条数回写 stats.total，避免「统计数」与「站内可搜到数」不一致
try:
    _sp = "../dist/data/stats.json"
    if os.path.exists(_sp):
        _st = json.load(open(_sp, encoding="utf-8"))
        _legacy = 0
        for _lf in ("docs-1.js","docs-2.js"):
            try:
                _lt=open(os.path.join("..","dist","data",_lf),encoding="utf-8").read()
                _li=_lt.find("[");_lj=_lt.rfind("]")
                if _li>=0: _legacy += len(_json.loads(_lt[_li:_lj+1]))
            except Exception: pass
        _st["total"] = len(uniq)
        _st["total_all"] = len(uniq) + _legacy
        json.dump(_st, open(_sp, "w", encoding="utf-8"), ensure_ascii=False)
        print("stats.total 已回写为实际入库数:", len(uniq))
except Exception as _e:
    print("回写 stats.total 失败:", _e)

print("生成官网直链记录:", len(uniq))
print(dict(Counter(r["b"] for r in uniq)))
print("docs-3 分片合计: %.2f MB（原单文件约 %.1f MB）" % (total_size/1048576, total_size/1048576/0.74))
