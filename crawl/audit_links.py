# -*- coding: utf-8 -*-
"""说明书外链健康巡检（轮转抽样，不阻塞采集）。

用法：
  python3 audit_links.py --limit 400          # 巡检 400 条，写 link_health.json + dist/data/bad_links.json
  python3 audit_links.py --limit 400 --deploy # 同时同步 dist/data/bad_links.json（默认已同步）
只把“确定坏”的链接写入 bad_links：404/403/410/5xx（重试后仍失败）或返回 HTML/非 PDF。
超时、连接重置等不确定情况保持原状态，不误伤正常链接。
"""
import argparse, glob, json, os, random, re, shutil, sys, threading, time, urllib.parse, urllib.request
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DIST = os.path.join(ROOT, "dist")
STATE = os.path.join(ROOT, "crawl", "link_health.json")
ORIGIN = "https://gongshuku.pages.dev"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124.0 Safari/537.36"

# 以下 8 条欧姆龙 PDF 已用真实 Chromium 逐条打开验证可正常返回 application/pdf，
# Python/数据中心直接请求会被官网 WAF 返回 HTML，属于巡检误报，不再记为坏链。
BROWSER_WAF_OK = {
    "https://www.fa.omron.com.cn/data_pdf/mnu/sgfm-cn5-723c.pdf?id=3719",
    "https://www.fa.omron.com.cn/data_pdf/mnu/na_sbsa-cn5-546z.pdf",
    "https://www.fa.omron.com.cn/data_pdf/mnu/sbce-cn5-349c.pdf",
    "https://www.fa.omron.com.cn/data_pdf/mnu/w451-cn5-03.pdf?id=1778",
    "https://www.fa.omron.com.cn/data_pdf/mnu/w577-cn5-01_cp1h.pdf",
    "https://www.fa.omron.com.cn/data_pdf/mnu/sbca-cn5-359p.pdf",
    "https://www.fa.omron.com.cn/data_pdf/mnu/h180-cn5-10_e5_c.pdf?id=3102",
    "https://www.fa.omron.com.cn/data_pdf/mnu/sbsa-cn5-547m.pdf",
}

# 人工复核过的特殊链接：浏览器可直接打开，但站内代理无法稳定预览/需登录。
# 这些 URL 跳过自动探测，结果由 crawl/link_overrides.json 统一维护，避免再次误报。
OVERRIDES_FILE = os.path.join(ROOT, "crawl", "link_overrides.json")
BROWSER_SKIP_HOSTS = ("device.panasonic.cn", "www.gsk.com.cn", "gsk.com.cn", "fa.omron.com.cn")


def load_overrides():
    try:
        data = json.load(open(OVERRIDES_FILE, encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def skip_browser_host(url):
    host = urllib.parse.urlsplit(str(url or "")).netloc.lower()
    return any(host == h or host.endswith("." + h) for h in BROWSER_SKIP_HOSTS)


def note_for(url, reason, brand=""):
    """给后台异常队列补充人话说明，避免把“跳到官网首页/下载中心”误当成文档可打开。"""
    host = urllib.parse.urlsplit(str(url or "")).netloc.lower()
    if reason == "notpdf":
        if "szalpha.cn" in host:
            return "原 PDF 已下线，链接会跳转官网下载中心（不是原文件）"
        if "fatek.com" in host:
            return "原下载入口返回官网下载页，未直接提供 PDF"
        if "hrgs.com.cn" in host:
            return "链接已失效并跳转官网首页"
    if reason == "http-404" and "anthone.com.cn" in host:
        return "返回 404，用浏览器打开会跳回官网首页（不是原 PDF）"
    if reason == "need-login" and "downloadcenter.delta-china.com.cn" in host:
        return "下载中心链接会跳转台达注册/登录页，需登录后下载"
    if reason in ("http-404", "http-410"):
        return "服务器返回 404，原 PDF 已失效"
    if reason == "notpdf":
        return "链接打开后会跳转官网页面，不是原 PDF 文件"
    return ""


def load_docs():
    docs = []
    for fp in sorted(glob.glob(os.path.join(DIST, "data", "docs-*.js"))):
        s = open(fp, encoding="utf-8").read()
        i, j = s.find("["), s.rfind("]")
        if i < 0:
            continue
        try:
            docs += json.loads(s[i:j + 1])
        except Exception as e:
            print("解析失败", fp, e)
    return docs


def previewable(url):
    return url.startswith("/pdfs/") or re.search(r"\.pdf(\?|#|$)", url, re.I) is not None


def write_json(path, obj):
    """原子写入，避免巡检被中断时留下半个 JSON 导致前台读取失败。"""
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, separators=(",", ":"))
    os.replace(tmp, path)


_TLS = threading.local()

def _session():
    if not hasattr(_TLS, "session"):
        import requests
        _TLS.session = requests.Session()
    return _TLS.session


def check_one(url, timeout=(6, 14), direct=False):
    """返回 (ok, status, ct, reason)。ok=None 表示不确定。

    只用流式读取前 4KB 判断内容类型，绝不把几十 MB 的 PDF 整包拉进内存；
    之前的整包读取会让全量巡检被大文件拖死。"""
    # 站内步科跳转接口：验证会 302 到官方 download.kinco.cn 的临时签名地址。
    # 浏览器打开时会自动执行官网 WAF 的 JS challenge 后显示 PDF（已用真实 Chromium 验证）。
    if url.startswith(ORIGIN + "/api/kinco?") or url.startswith("/api/kinco?"):
        target = (ORIGIN + url) if url.startswith("/") else url
        try:
            r = _session().get(target, headers={"User-Agent": UA, "Accept": "*/*"},
                               timeout=timeout, allow_redirects=False, stream=True)
            try:
                loc = r.headers.get("location") or ""
                if r.status_code in (301, 302, 303, 307, 308) and loc.startswith("https://download.kinco.cn/"):
                    return True, r.status_code, "application/pdf", "signed-redirect"
                return None, r.status_code, "", "kinco-proxy-%d" % r.status_code
            finally:
                r.close()
        except Exception as e:
            return None, 0, "", "kinco-" + type(e).__name__
    if direct:
        # 直连模式用于快速全量排查死链（404/410），不经过站内代理，
        # 也不把厂商 WAF 返回的 403/HTML 当作坏链。
        target = (ORIGIN + url) if url.startswith("/") else url
        host = urllib.parse.urlsplit(target).netloc
        headers = {"User-Agent": UA, "Range": "bytes=0-2047",
                   "Accept": "application/pdf,*/*",
                   "Referer": "https://" + host + "/"}
    else:
        target = url if url.startswith("/") else "/api/proxy/pdf?url=" + urllib.parse.quote(url, safe="")
        if target.startswith("/"):
            target = ORIGIN + target
        headers = {"User-Agent": UA, "Range": "bytes=0-2047",
                   "Accept": "application/pdf,*/*"}

    def probe(hdr):
        r = _session().get(target, headers=hdr, timeout=timeout, allow_redirects=True, stream=True)
        try:
            status = r.status_code
            ct = (r.headers.get("content-type") or "").split(";")[0].strip().lower()
            clen = int(r.headers.get("content-length") or 0)
            body = b""
            if status in (200, 206):
                try:
                    body = next(r.iter_content(4096), b"")[:4096]
                except Exception:
                    body = b""
            return status, ct, clen, body
        finally:
            r.close()

    try:
        status, ct, clen, body = probe(headers)
        is_pdf = body.startswith(b"%PDF")
        if status in (200, 206):
            if is_pdf:
                return True, status, ct, "pdf"
            if "application/pdf" in ct and clen > 200:
                return True, status, ct, "pdf-ct"
            # 不是 .pdf 的地址可能本来就是官网下载页，HTML 不代表坏链
            if previewable(url):
                html = body.decode("utf-8", "ignore")
                if re.search(r"登录|登陆|login|sign\s*in|会员|注册后", html, re.I):
                    return False, status, ct, "need-login"
                return False, status, ct, "notpdf"
            return None, status, ct, "landing"
        if status == 400 and previewable(url) and not direct:
            # 少数源站不接受 Range，回退整包 GET 再判一次，避免把正常 PDF 误判为坏链
            try:
                status2, ct2, clen2, body2 = probe({"User-Agent": UA,
                                                     "Accept": "application/pdf,*/*"})
                if status2 in (200, 206) and body2.startswith(b"%PDF"):
                    return True, status2, ct2, "pdf"
                if status2 in (403, 404, 410, 451):
                    return False, status2, ct2, "http-%d" % status2
            except Exception:
                pass
        if status in (400, 404, 410, 451):
            return False, status, ct, "http-%d" % status
        if status >= 500:
            return None, status, ct, "http-%d" % status
        if status in (301, 302, 303, 307, 308):
            return None, status, ct, "redirect"
        return None, status, ct, "http-%d" % status
    except UnicodeDecodeError:
        # 少数厂商（如 gsk.com.cn）重定向 Location 使用非 UTF-8 字节，requests 解码会报错；
        # 改用 urllib 再取一次，避免把正常 PDF 误判成异常。
        try:
            safe_target = urllib.parse.quote(target, safe=":/?&=%#[]@!$&'()*+,;~-")
            req = urllib.request.Request(safe_target, headers=headers)
            with urllib.request.urlopen(req, timeout=max(timeout)) as r:
                status = getattr(r, "status", r.getcode())
                ct = (r.headers.get("content-type") or "").split(";")[0].strip().lower()
                try:
                    clen = int(r.headers.get("content-length") or 0)
                except Exception:
                    clen = 0
                body = r.read(4096) if status in (200, 206) else b""
            if status in (200, 206) and (body.startswith(b"%PDF") or ("application/pdf" in ct and clen > 200)):
                return True, status, ct, "pdf"
            if status in (400, 404, 410, 451):
                return False, status, ct, "http-%d" % status
            if status >= 500:
                return None, status, ct, "http-%d" % status
            return None, status, ct, "http-%d" % status
        except Exception as e2:
            return None, 0, "", type(e2).__name__
    except Exception as e:
        return None, 0, "", type(e).__name__


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=400, help="本轮最多检查多少条；0 表示全部")
    ap.add_argument("--workers", type=int, default=24, help="并发数")
    ap.add_argument("--cooldown", type=int, default=24, help="同一条链接多少小时内不重复检查")
    ap.add_argument("--timeout", type=int, default=14)
    ap.add_argument("--previewable", action="store_true", help="只巡检 .pdf / 站内 /pdfs 链接")
    ap.add_argument("--direct", action="store_true", help="直连源站巡检；仅用于快速全量找 404/410")
    ap.add_argument("--dead-only", action="store_true", help="只把 404/410/451 记为坏链，WAF/HTML 一律记为不确定")
    ap.add_argument("--recheck-bad", action="store_true", help="强制复核当前仍在库的硬坏链，并清理已恢复/已替换的旧记录")
    args = ap.parse_args()

    docs = load_docs()
    doc_meta = {}
    for d in docs:
        u = str(d.get("pdf") or "").strip()
        if u and u not in doc_meta:
            doc_meta[u] = (str(d.get("b") or ""), str(d.get("t") or ""))
    urls = list(dict.fromkeys([d.get("pdf") for d in docs if d.get("pdf")]))
    all_urls_set = set(urls)
    overrides = load_overrides()
    # 台达下载中心链接（downloadCenterCounter.aspx）实测一律 302 到 register.delta-china.com.cn 注册页，
    # 无法匿名下载 PDF；直接按 need-login 归类，既让前台提示“需登录”，也不再浪费巡检请求。
    delta_login = set(u for u in urls if "downloadcenter.delta-china.com.cn" in u and "downloadCenterCounter.aspx" in u)
    browser_waf_ok = set(u for u in urls if u in BROWSER_WAF_OK)
    browser_skip = set(u for u in urls if skip_browser_host(u))
    manual = set(u for u in urls if u in overrides)
    urls = [u for u in urls if u not in delta_login and u not in browser_waf_ok
            and u not in browser_skip and u not in manual]
    urls_set = set(urls)
    print("文档 %d 条，唯一链接 %d 条，台达需注册 %d 条，人工复核 %d 条，浏览器专用站点 %d 条（均跳过误报）" % (
        len(docs), len(all_urls_set), len(delta_login), len(manual), len(browser_skip)))
    if args.previewable:
        urls=[u for u in urls if u.startswith("/pdfs/") or re.search(r"\.pdf(\?|#|$)",u,re.I)]
        print("只巡检可预览类型：%d 条" % len(urls))

    state = {"checked": {}, "last_run": ""}
    if os.path.exists(STATE):
        try:
            state = json.load(open(STATE, encoding="utf-8"))
        except Exception:
            pass
    checked = state.get("checked", {})
    now = int(time.time())
    cutoff = now - args.cooldown * 3600

    # 站内相对路径优先（文件在站内，必须全绿），其次 7 天没查过的，最后最久未查的
    def last_ts(u):
        v = checked.get(u)
        return v[0] if isinstance(v, list) and v else 0

    prev_bad = {}
    if args.recheck_bad:
        # 定向复核现有的硬坏链（不抽 need-login / waf-blocked 大名单），
        # 已恢复正常或已被新地址替换的旧 URL 会从 bad_links 中移除。
        try:
            prev_bad = json.load(open(os.path.join(DIST, "data", "bad_links.json"), encoding="utf-8"))
        except Exception:
            prev_bad = {}
        rel, pick, seen = [], [], set()
        for u, v in prev_bad.items():
            r = str(v.get("r") or "") if isinstance(v, dict) else str(v)
            if u not in urls_set or u in seen or r in ("need-login", "waf-blocked"):
                continue
            seen.add(u)
            pick.append(u)
            if u.startswith("/"):
                rel.append(u)
        print("定向复核硬坏链 %d 条（相对路径 %d 条，并发 %d）" % (len(pick), len(rel), max(1, args.workers)))
    else:
        rel = [u for u in urls if u.startswith("/")]
        stale = [u for u in urls if not u.startswith("/") and last_ts(u) < cutoff]
        rel = [u for u in rel if last_ts(u) < cutoff]
        random.seed(now // 3600)
        random.shuffle(stale)
        stale.sort(key=last_ts)
        todo = rel + stale
        # 去重并截断；limit=0 表示全部检查
        seen, pick = set(), []
        for u in todo:
            if u in seen:
                continue
            seen.add(u)
            pick.append(u)
            if args.limit > 0 and len(pick) >= args.limit:
                break
        print("本轮巡检 %d 条（相对路径 %d 条优先，并发 %d）" % (len(pick), len(rel), max(1, args.workers)))

    results = {}
    def work(u):
        ok, status, ct, reason = check_one(u, timeout=(6, args.timeout), direct=args.direct)
        if ok is None and reason.startswith("http-5"):
            # 5xx 可能是上游临时故障，重试一次再定性
            time.sleep(0.8)
            ok, status, ct, reason = check_one(u, timeout=(6, args.timeout), direct=args.direct)
        return u, ok, status, ct, reason

    with ThreadPoolExecutor(max_workers=max(1, args.workers)) as ex:
        for i, (u, ok, status, ct, reason) in enumerate(ex.map(work, pick), 1):
            results[u] = (ok, status, ct, reason)
            checked[u] = [now, 1 if ok else (0 if ok is False else -1), status, reason, ct]
            if i % 200 == 0:
                print("  进度 %d/%d" % (i, len(pick)), flush=True)

    bad = {}
    dead_reasons = ("http-404", "http-410", "http-451")
    for u, (ok, status, ct, reason) in results.items():
        if args.dead_only and reason not in dead_reasons:
            continue
        if ok is False and reason != "landing" and not (reason == "notpdf" and not previewable(u)):
            bad[u] = reason
    for u in delta_login:
        bad.setdefault(u, "need-login")
    if args.recheck_bad:
        # 超时/连接错误等不确定结果保持原判定，不因为一次网络波动误清死链标记。
        for u, (ok, status, ct, reason) in results.items():
            if ok is None and u in prev_bad:
                v = prev_bad[u]
                rr = str(v.get("r") or "") if isinstance(v, dict) else str(v)
                if rr not in ("need-login", "waf-blocked", "landing", ""):
                    bad.setdefault(u, rr)
    # 保留之前已确认坏、但本轮没抽到的链接（超过 7 天没复核的丢弃，给恢复机会）。
    # dead_only 只限制“本轮新判定”，不清空之前已经确认的坏链名单。
    for u, v in checked.items():
        if u in results or u not in urls_set:
            continue
        if isinstance(v, list) and len(v) >= 3 and v[1] == 0 and now - v[0] < 7 * 86400:
            rr = v[3] if len(v) > 3 else "bad"
            if rr != "landing" and not (rr == "notpdf" and not previewable(u)):
                bad[u] = rr

    # 人工复核过的链接（Panasonic 下载落地页/登录页、GSK 中文文件名 PDF 等）永远以复核结果为准。
    for u, ov in overrides.items():
        if u in all_urls_set and isinstance(ov, dict):
            bad[u] = str(ov.get("r") or "waf-blocked")

    if args.recheck_bad:
        checked = {u: v for u, v in checked.items() if u in urls_set}
    state["checked"] = checked
    state["last_run"] = time.strftime("%Y-%m-%d %H:%M:%S")
    write_json(STATE, state)
    soft = {"need-login", "waf-blocked"}
    hard_bad = sum(1 for r in bad.values() if r not in soft)
    audit_meta = {"last_run": state["last_run"], "checked": len(results),
                  "total_checked": len(checked), "bad": len(bad), "hard_bad": hard_bad,
                  "workers": max(1, args.workers), "mode": "direct" if args.direct else "proxy"}
    write_json(os.path.join(DIST, "data", "link_audit.json"), audit_meta)
    # 前端只读这个轻量文件；b/n 附带品牌和标题，后台异常队列无需再拉全量索引
    out = {}
    for u, r in bad.items():
        b, n = doc_meta.get(u, ("", ""))
        ov = overrides.get(u) if isinstance(overrides.get(u), dict) else {}
        note = str(ov.get("note") or "") or note_for(u, r, b)
        item = {"r": r, "t": state["last_run"], "b": b, "n": n}
        if note:
            item["note"] = note
        out[u] = item
    write_json(os.path.join(DIST, "data", "bad_links.json"), out)
    print("异常链接 %d 条（硬坏链 %d、需登录/官网限制 %d）/ 本轮 %d 条，累计已检查 %d 条" % (
        len(bad), hard_bad, len(bad) - hard_bad, len(results), len(checked)))
    for u, r in list(bad.items())[:12]:
        print("  BAD", r, u[:110])


if __name__ == "__main__":
    main()
