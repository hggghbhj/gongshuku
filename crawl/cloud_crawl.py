# -*- coding: utf-8 -*-
"""工书库·云端采集编排（GitHub Actions 专用）。
顺序跑各品牌采集器（manifest 驱动增量，只下载新发现的说明书）-> build_docs 生成 docs-3.js。
运行前后对比 manifest 记录数统计本次新增，写入 dist/data/stats.json 供网站前端展示。
"""
import subprocess,os,time,sys,json,glob,signal,threading
from concurrent.futures import ThreadPoolExecutor, wait, FIRST_COMPLETED
from datetime import datetime,timezone,timedelta
HERE=os.path.dirname(os.path.abspath(__file__));os.chdir(HERE)
# 北京时间（UTC+8）
BJ_TZ=timezone(timedelta(hours=8))
def bj_now():
    return datetime.now(BJ_TZ).strftime("%Y-%m-%d %H:%M:%S")
STEPS=[
 ("顾美",["python3","crawler_coolmay.py"]),
 ("精创",["python3","crawler_elitech.py"]),
 ("信捷",["python3","crawler_xinje.py"]),
 ("雷赛",["python3","crawler_leisai.py"]),
 ("正弦",["python3","crawler_sinee.py"]),
 ("欧瑞",["python3","crawler_oura.py"]),
 ("禾川",["python3","crawler_hcfa.py"]),
 ("英威腾",["python3","crawler_invt.py"]),
 ("伟创",["python3","crawler_veichi.py"]),
 ("昆仑通态",["python3","crawler_mcgs.py"]),
 ("艾莫迅",["python3","crawler_amsamotion.py"]),
 ("森兰",["python3","crawler_senlan.py"]),
 ("易驱",["python3","crawler_easydrive.py"]),
 ("易能",["python3","crawler_enc.py"]),
 ("合信",["python3","crawler_cotion.py"]),
 ("工贝",["python3","crawler_gongbei.py"]),
 ("明纬",["python3","crawler_meanwell.py"]),
 ("山特",["python3","crawler_santak.py"]),
 ("四方电气",["python3","crawler_simphoenix.py"]),
 ("吉泰科",["python3","crawler_gtake.py"]),
 ("天正",["python3","crawler_tengen.py"]),
 ("合康新能",["python3","crawler_hiconics.py"]),
 ("伊玛电子",["python3","crawler_ema.py"]),
 ("邦纳",["python3","crawler_banner.py"]),
 ("三友",["python3","crawler_sanyou.py"]),
 ("宇电",["python3","crawler_yudian.py"]),
 ("Cincon",["python3","crawler_cincon.py"]),
 ("和利时",["python3","crawler_hollysys.py"]),
 ("宏发",["python3","crawler_hongfa.py"]),
 ("海为",["python3","crawler_haiwell.py"]),
 ("虹润",["python3","crawler_hongrun.py"]),
 ("上润",["python3","crawler_wideplus.py"]),
 ("安东",["python3","crawler_anthone.py"]),
 ("良信",["python3","crawler_lazzen.py"]),
 ("研控",["python3","crawler_yankong.py"]),
 ("汇辰",["python3","crawler_huceen.py"]),
 ("米格",["python3","crawler_mege.py"]),
 ("兰宝",["python3","crawler_lanbao.py"]),
 ("阿尔法",["python3","crawler_alpha.py"]),
 ("西驰",["python3","crawler_xichi.py"]),
 ("安邦信",["python3","crawler_anbangxin.py"]),
 ("华中数控",["python3","crawler_huazhong.py"]),
 ("广州数控",["python3","crawler_gskcnc.py"]),
 ("西安西普",["python3","crawler_westpow.py"]),
 ("麦克传感器",["python3","crawler_microsensor.py"]),
 ("古瑞瓦特",["python3","crawler_growatt.py"]),
 ("德力西变频器",["python3","crawler_delixi.py"]),
 ("富凌电气",["python3","crawler_fuling.py"]),
 ("申乐电气",["python3","crawler_shenler.py"]),
 ("汇邦科技",["python3","crawler_huibang.py"]),
 ("台达电子",["python3","crawler_delta.py"]),
 ("欧姆龙",["python3","crawler_omron.py"]),
 ("富士电机",["python3","crawler_fuji.py"]),
 ("开民电器",["python3","crawler_kaimin.py"]),
 ("协鑫集成",["python3","crawler_gclsi.py"]),
 ("金升阳",["python3","crawler_generic.py","--site","mornsun"]),
 ("亚泰仪表",["python3","crawler_yatai.py"]),
 ("正泰电器",["python3","crawler_chint_mobile.py"]),
 ("亚德客",["python3","crawler_airtac.py"]),
 ("汇川",["python3","crawler_inovance.py"]),
 ("金田链接",["python3","crawl_jintian_pw.py","--links-only"]),
 ("佳尔灵",["python3","crawler_jelpc.py"]),
 ("鼎阳科技",["python3","crawler_siglent.py"]),
 ("汉泰克",["python3","crawler_hantek.py"]),
 ("鸣志",["python3","crawler_moons.py"]),
 ("施耐德",["python3","crawler_schneider.py"]),
 ("固纬电子",["python3","crawler_gwinstek.py"]),
 ("西门子",["python3","crawler_siemens.py"]),
 ("三菱电机",["python3","crawler_mitsubishi.py"]),
 ("无锡科思",["python3","crawler_cocis.py"]),
 ("ABB电机",["python3","crawler_abb_motor.py"]),
 # 先用行业关键词发现新的品牌官网写入 pending，再统一扫描官网说明书。
 ("品牌官网发现",["python3","discover_brand_sites.py","--queries","4","--limit","10"]),
 # 自动发现：轮转尝试人工名单/种子/新发现官网，成功即入库
 # 并发 3 路、每轮最多 18 个、单品牌 65 秒；新品牌候选优先于低覆盖老品牌。
 ("自动发现品牌",["python3","crawler_auto_brand.py","--limit","18","--workers","3","--budget","660","--per-brand","65"]),
 # 开放式发现：Bing filetype:pdf 按品类滚雪球，自动识别新品牌/新文档
 ("搜索发现",["python3","crawler_web_pdf.py","--queries","10","--limit","30"]),
 # 通用采集：自动扫描 BRAND_SITES 中所有品牌官网，发现新说明书
 # Playwright采集：处理JS动态渲染的困难品牌（台达/欧姆龙/SMC等）
 ("Playwright采集",["python3","generic_pw_crawl.py"]),
]
def snapshot_manifests():
    """保存本轮开始前的清单快照，防止单个采集器接口改版把非空清单写空。"""
    snap={}
    for fp in glob.glob("*_manifest.json"):
        try:
            snap[fp]=open(fp,"rb").read()
        except Exception:
            pass
    return snap

def guard_manifests(snap):
    """清单异常缩水（非空->空，或 >=20 条缩到不足 50%）时自动回滚并提示。"""
    restored=[]
    for fp,oldb in snap.items():
        try:
            old=json.loads(oldb.decode("utf-8"))
            if not isinstance(old,list) or len(old)<20: continue
            try:
                new=json.load(open(fp,encoding="utf-8"))
                n=len(new) if isinstance(new,list) else -1
            except Exception:
                n=-1
            if n==0 or (n>=0 and n < len(old)*0.5):
                with open(fp,"wb") as f: f.write(oldb)
                restored.append((fp,len(old),n))
                print("【清单保护】%s 从 %d 异常缩水到 %d，已回滚"%(fp,len(old),n),flush=True)
        except Exception:
            continue
    return restored

def count_manifests():
    """统计所有 manifest 的记录数（按品牌key）"""
    counts={}
    for fp in glob.glob("*_manifest.json"):
        key=fp.replace("_manifest.json","")
        try:
            d=json.load(open(fp,encoding="utf-8"))
            counts[key]=len(d) if isinstance(d,list) else 0
        except Exception:counts[key]=0
    # 普传 kv_powtran.json
    try:
        d=json.load(open("kv_powtran.json",encoding="utf-8"))
        counts["powtran"]=len(d) if isinstance(d,list) else 0
    except Exception:pass
    return counts

# 发现类步骤放在品牌采集之后单独跑；品牌采集则并行，避免 70 多个源站串行拖到 70 分钟。
DISCOVERY_NAMES={"品牌官网发现","自动发现品牌","搜索发现","Playwright采集"}
DEFAULT_TIMEOUT=180
STEP_TIMEOUTS={
    "西门子":300,"汇川":300,"施耐德":300,"台达电子":300,
    "固纬电子":240,"德力西变频器":240,"金升阳":240,"鸣志":240,
    "海为":240,"汇辰":240,
    "品牌官网发现":210,"自动发现品牌":720,"搜索发现":300,"Playwright采集":360,
    "金田链接":180,
}
def _run_cmd(cmd, timeout):
    """跑子进程，超时连整个进程组一起杀掉。

    只 kill 直接子进程时，Playwright/Chromium 或爬虫内部的线程池可能残留，
    runner 上会继续占网络和 CPU，下一轮看起来像“卡住”。
    """
    p = subprocess.Popen(
        cmd, cwd=HERE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        text=True, start_new_session=True,
    )
    try:
        out, err = p.communicate(timeout=timeout)
        return p.returncode, out, err
    except subprocess.TimeoutExpired:
        try:
            os.killpg(os.getpgid(p.pid), signal.SIGKILL)
        except Exception:
            try:
                p.kill()
            except Exception:
                pass
        out, err = p.communicate()
        raise subprocess.TimeoutExpired(cmd, timeout, output=out, stderr=err)


def _save_json(path, obj):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def _execute_step(name, cmd, timeout, summary, fail_counts, last_fail, lock):
    """执行一个采集步骤并记录状态；返回 (name, status, seconds)。"""
    t0 = time.time()
    out = err = ""
    try:
        rc, out, err = _run_cmd(cmd, timeout)
        if rc == 0:
            with lock:
                fail_counts[name] = 0
                last_fail.pop(name, None)
                summary[name] = "ok"
            status = "ok"
        else:
            with lock:
                fc = fail_counts.get(name, 0) + 1
                fail_counts[name] = fc
                last_fail[name] = time.time()
                status = "retrying(%d/3)" % fc if fc < 3 else "fail(rc=%d)" % rc
                summary[name] = status
    except subprocess.TimeoutExpired as e:
        out, err = e.output or "", e.stderr or ""
        with lock:
            fc = fail_counts.get(name, 0) + 1
            fail_counts[name] = fc
            last_fail[name] = time.time()
            status = "retrying(%d/3)" % fc if fc < 3 else "timeout"
            summary[name] = status
    except Exception as e:
        with lock:
            fc = fail_counts.get(name, 0) + 1
            fail_counts[name] = fc
            last_fail[name] = time.time()
            status = "retrying(%d/3)" % fc if fc < 3 else "error:%s" % e
            summary[name] = status
        err = str(e)
    elapsed = time.time() - t0
    tail = (out or "").strip().splitlines()[-2:]
    with lock:
        print("【%s】%s %.0fs" % (name, "成功" if status == "ok" else "失败", elapsed), flush=True)
        for line in tail:
            print("   ", line, flush=True)
        if status != "ok" and err:
            print("   stderr:", (err or "")[-300:], flush=True)
    return name, status, elapsed


def _run_brand_steps(steps, workers, deadline, summary, fail_counts, last_fail, lock):
    """并行跑品牌采集；最多 workers 个同时跑，到预算后不再提交新任务。"""
    pending = list(steps)
    running = {}
    with ThreadPoolExecutor(max_workers=max(1, workers)) as ex:
        def submit_more():
            while pending and len(running) < workers and time.time() < deadline:
                name, cmd = pending.pop(0)
                timeout = STEP_TIMEOUTS.get(name, DEFAULT_TIMEOUT)
                fut = ex.submit(_execute_step, name, cmd, timeout,
                                summary, fail_counts, last_fail, lock)
                running[fut] = name

        submit_more()
        while running:
            done, _ = wait(list(running), return_when=FIRST_COMPLETED)
            for fut in done:
                running.pop(fut, None)
                try:
                    fut.result()
                except Exception as e:
                    print("步骤线程异常:", e, flush=True)
            submit_more()
    # 预算耗尽后未提交的步骤明确标记，避免误以为跑过
    for name, _ in pending:
        with lock:
            summary[name] = "skip(global budget)"
            print("【%s】跳过：已达本轮时间预算" % name, flush=True)


def _run_discovery_steps(steps, deadline, summary, fail_counts, last_fail, lock):
    for name, cmd in steps:
        if time.time() > deadline:
            with lock:
                summary[name] = "skip(global budget)"
                print("【%s】跳过：已达本轮时间预算" % name, flush=True)
            continue
        timeout = STEP_TIMEOUTS.get(name, DEFAULT_TIMEOUT)
        remaining = max(5, int(deadline - time.time()))
        _execute_step(name, cmd, min(timeout, remaining),
                      summary, fail_counts, last_fail, lock)


def main():
    only = sys.argv[1:]
    before = count_manifests()
    manifest_snap = snapshot_manifests()
    summary = {}
    fail_counts = {}
    last_fail = {}
    try:
        if os.path.exists("cloud_crawl_state.json"):
            old = json.load(open("cloud_crawl_state.json", encoding="utf-8"))
            fail_counts = old.get("fail_counts", {})
            last_fail = old.get("last_fail", {})
    except Exception:
        pass

    # 连续失败 >=3 次的步骤进入 6 小时冷却，避免每次全量都白等超时。
    # 旧状态没有 last_fail 时，视为刚失败过，本轮先跳过，6 小时后再试一次。
    now = time.time()
    for n, c in fail_counts.items():
        if c >= 3 and n not in last_fail:
            last_fail[n] = now

    t_start = time.time()
    smoke = os.environ.get("GSK_SMOKE") == "1"
    if smoke:
        wanted = {"顾美", "精创", "信捷"}
        selected = [x for x in STEPS if x[0] in wanted]
        total_budget = 600
        brand_budget = 600
        discovery_budget = 0
        workers = 3
    else:
        selected = [x for x in STEPS if (not only or x[0] in only)]
        total_budget = int(os.environ.get("GSK_TOTAL_BUDGET", "3900"))
        brand_budget = int(os.environ.get("GSK_BRAND_BUDGET", "2100"))
        discovery_budget = max(0, total_budget - brand_budget)
        try:
            workers = max(1, int(os.environ.get("GSK_CRAWL_WORKERS", "4")))
        except Exception:
            workers = 4

    brand_steps = [x for x in selected if x[0] not in DISCOVERY_NAMES]
    discovery_steps = [x for x in selected if x[0] in DISCOVERY_NAMES]
    lock = threading.Lock()

    # 先剔除冷却中的步骤，避免占用并行槽位
    runnable = []
    for name, cmd in brand_steps:
        if not smoke and fail_counts.get(name, 0) >= 3 and now - last_fail.get(name, 0) < 6 * 3600:
            with lock:
                summary[name] = "skip(cooldown)"
            print("【%s】跳过：连续失败 %d 次，冷却中" % (name, fail_counts[name]), flush=True)
            continue
        runnable.append((name, cmd))

    print("并行采集 %d 个品牌（workers=%d, 预算 %ds），发现类步骤 %d 个" % (
        len(runnable), workers, brand_budget, len(discovery_steps)), flush=True)
    _run_brand_steps(runnable, workers, t_start + brand_budget,
                     summary, fail_counts, last_fail, lock)

    # 发现类步骤串行，保证 Bing/Playwright 不互相抢资源；预算单独保留。
    runnable_disc = []
    for name, cmd in discovery_steps:
        if not smoke and fail_counts.get(name, 0) >= 3 and now - last_fail.get(name, 0) < 6 * 3600:
            with lock:
                summary[name] = "skip(cooldown)"
            print("【%s】跳过：连续失败 %d 次，冷却中" % (name, fail_counts[name]), flush=True)
            continue
        runnable_disc.append((name, cmd))
    if runnable_disc:
        _run_discovery_steps(runnable_disc, t_start + brand_budget + discovery_budget,
                             summary, fail_counts, last_fail, lock)

    guard_manifests(manifest_snap)
    print("=" * 50, flush=True)
    print("生成 docs-3.js ...", flush=True)
    try:
        rc, out, err = _run_cmd(["python3", "build_docs.py"], 240)
        print((out or "").strip(), flush=True)
        if rc != 0:
            print("build_docs警告:", (err or "")[-500:], flush=True)
    except Exception as e:
        print("build_docs异常:", e, flush=True)

    after = count_manifests()
    new_by_brand = {}
    total_new = 0
    for k in after:
        diff = after[k] - before.get(k, 0)
        if diff > 0:
            new_by_brand[k] = diff
            total_new += diff
    total = sum(after.values())
    stats = {
        "last_run": bj_now(),
        "last_new": total_new,
        "new_by_brand": new_by_brand,
        "total": total,
        "brands": after,
        "brand_count": len(after),
        "cron": "每3小时自动采集（北京时间 8:17/11:17/14:17/17:17/20:17/23:17/2:17/5:17）",
        "steps": summary,
        "duration_sec": round(time.time() - t_start),
        "workers": workers,
    }
    # 冒烟部署只验证链路，不能刷新 last_run，否则会把真正的全量采集饿死 2.5 小时。
    if smoke:
        try:
            old = json.load(open("../dist/data/stats.json", encoding="utf-8"))
            stats["last_run"] = old.get("last_run") or stats.get("last_run")
            stats["last_new"] = old.get("last_new", 0)
            stats["new_by_brand"] = old.get("new_by_brand", {})
            stats["smoke_at"] = bj_now()
            stats["smoke_new"] = total_new
        except Exception:
            pass
    os.makedirs("../dist/data", exist_ok=True)
    _save_json("../dist/data/stats.json", stats)
    _save_json("cloud_crawl_state.json", {
        "steps": summary,
        "last_new": total_new,
        "total": total,
        "fail_counts": fail_counts,
        "last_fail": last_fail,
        "last_run": stats["last_run"],
        "duration_sec": stats["duration_sec"],
    })
    print("本次新增 %d 份，累计 %d 份。新增明细: %s" % (total_new, total, new_by_brand), flush=True)
    print("云端采集编排完成:", summary, flush=True)


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print("FATAL:", e)
        import traceback
        traceback.print_exc()
        try:
            after = count_manifests()
            stats = {"last_run": bj_now(), "last_new": 0, "new_by_brand": {},
                     "total": sum(after.values()), "brands": after,
                     "brand_count": len(after), "cron": "每3小时自动采集",
                     "steps": {}, "fatal_error": str(e)}
            os.makedirs("../dist/data", exist_ok=True)
            _save_json("../dist/data/stats.json", stats)
        except Exception:
            pass
