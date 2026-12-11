#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""对 dist/data/docs-*.js 做安全去重合并。

规则：
- 只把「同一个 PDF 文件 URL」视为同一篇文档；/download 这类下载页不合并，
  因为同一个页面可能对应多个不同型号。
- 保留元数据最完整、标题最像正式文档的一条，并合并其余条目的缺失字段。
- 默认 dry-run；加 --apply 才写回，并自动备份原分片到 /tmp。
"""
import argparse, glob, json, os, re, shutil, tarfile, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "dist", "data")
LEGACY = ["docs-1.js", "docs-2.js"]
NEW = ["docs-3a.js", "docs-3b.js", "docs-3c.js", "docs-3d.js"]
FILES = LEGACY + NEW

def load_file(name):
    path = os.path.join(DATA, name)
    if not os.path.exists(path):
        return [], ""
    s = open(path, encoding="utf-8").read()
    i, j = s.find("["), s.rfind("]")
    if i < 0 or j <= i:
        return [], s
    return json.loads(s[i:j+1]), s

def is_pdf_file(url):
    u = str(url or "").strip()
    if not u:
        return False
    if u.startswith("/pdfs/"):
        return True
    return bool(re.search(r"\.pdf(?:$|[?#])", u, re.I))

def title_score(t):
    t = str(t or "").strip()
    if not t:
        return -20
    score = 0
    if re.search(r"[\u4e00-\u9fff]", t):
        score += 4
    if re.search(r"(说明书|手册|指南|样本|教程|安装|选型|用户|操作|维护|通讯|通信|故障|参数|接线)", t):
        score += 3
    if len(t) >= 10:
        score += 2
    if len(t) >= 20:
        score += 1
    if t.startswith("【"):
        score -= 2
    # 文件名/哈希/纯编号这类标题明显不是正式标题
    if re.match(r"^(?:[0-9a-f]{8,}|[0-9_\-]+|\S+\.pdf)$", t, re.I):
        score -= 6
    if re.match(r"^\d{8}_\d{6}", t):
        score -= 5
    if "%" in t and len(t) > 30:
        score -= 2
    return score

def record_score(r):
    score = title_score(r.get("t"))
    b = str(r.get("b") or "").strip()
    t = str(r.get("t") or "").strip()
    if b and t.startswith(b[:2]):
        score += 3
    elif b and b in t:
        score += 2
    for k, w in (("b", 2), ("ty", 1), ("d", 1), ("size", 1), ("v", 1), ("sum", 1)):
        if r.get(k):
            score += w
    if r.get("pages"):
        score += 1
    if r.get("src") == "官网直链":
        score += 1
    return score

MERGE_FIELDS = ("t", "b", "ty", "d", "size", "l", "v", "src", "sum", "kw", "pages", "ct", "at")

def merge_group(group):
    best = dict(max(group, key=record_score))
    for r in group:
        for k in MERGE_FIELDS:
            if not best.get(k) and r.get(k):
                best[k] = r[k]
        # 下载/浏览热度取最大
        for k in ("hit", "h", "_dl"):
            if r.get(k) is not None:
                best[k] = max(int(best.get(k) or 0), int(r.get(k) or 0))
    return best

def main():
    global DATA
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true", help="写回 dist/data（默认只报告）")
    ap.add_argument("--data", default=DATA, help="数据目录（测试时可指定副本）")
    args = ap.parse_args()
    DATA = os.path.abspath(args.data)

    all_recs, origin = [], {}
    for name in FILES:
        recs, _ = load_file(name)
        origin[name] = len(recs)
        all_recs.extend(recs)

    groups = {}
    for idx, r in enumerate(all_recs):
        u = r.get("pdf")
        if is_pdf_file(u):
            groups.setdefault(u, []).append((idx, r))

    best_for = {}
    dup_groups = 0
    removed = 0
    for u, pairs in groups.items():
        if len(pairs) > 1:
            dup_groups += 1
            removed += len(pairs) - 1
            best_for[u] = merge_group([r for _, r in pairs])

    # 按原文件顺序重写：第一次出现的 URL 用合并后的最佳记录，后续同 URL 跳过
    seen, out_by_file = set(), {name: [] for name in FILES}
    for name in FILES:
        for r in load_file(name)[0]:
            u = r.get("pdf")
            if is_pdf_file(u):
                if u in seen:
                    continue
                seen.add(u)
                out_by_file[name].append(best_for.get(u, r))
            else:
                # 下载页/详情页保持原样，避免把不同型号合并掉
                out_by_file[name].append(r)

    total_before = len(all_recs)
    total_after = sum(len(v) for v in out_by_file.values())
    auto_after = sum(len(out_by_file[n]) for n in NEW)
    brands_after = len({str(r.get("b") or "").strip() for r in sum(out_by_file.values(), []) if str(r.get("b") or "").strip()})
    print("分片原始条数:", origin)
    print("重复PDF组: %d，可移除记录: %d" % (dup_groups, removed))
    print("总数: %d -> %d（其中自动采集库 -> %d）" % (total_before, total_after, auto_after))

    if not args.apply:
        print("dry-run：未写回。加 --apply 执行。")
        return

    stamp = time.strftime("%Y%m%d-%H%M%S")
    backup = os.path.join("/tmp", "gsk-dedupe-backup-" + stamp)
    os.makedirs(backup, exist_ok=True)
    for name in FILES:
        src = os.path.join(DATA, name)
        if os.path.exists(src):
            shutil.copyfile(src, os.path.join(backup, name))
    with tarfile.open(os.path.join("/tmp", "gsk-dedupe-backup-" + stamp + ".tar.gz"), "w:gz") as tf:
        for name in FILES:
            src = os.path.join(DATA, name)
            if os.path.exists(src):
                tf.add(src, arcname=name)
    print("已备份原分片:", backup)

    for name in FILES:
        path = os.path.join(DATA, name)
        if not os.path.exists(path) and not out_by_file[name]:
            continue
        header = "/* 工书库数据分片（自动采集/去重合并） */\n"
        body = json.dumps(out_by_file[name], ensure_ascii=False, separators=(",", ":"))
        with open(path, "w", encoding="utf-8") as f:
            f.write(header + "DOCS=DOCS.concat(" + body + ");\n")

    # 同步更新统计数字（不碰 last_run）
    st_path = os.path.join(DATA, "stats.json")
    if os.path.exists(st_path):
        st = json.load(open(st_path, encoding="utf-8"))
        # stats.total 是“自动采集库”条数（docs-3a..d），不是全站总数；
        # stats.total_all 才是全站总数。不要把两者写成同一个值。
        st["total"] = auto_after
        st["total_all"] = total_after
        st["brand_count"] = brands_after
        st["dedupe_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
        json.dump(st, open(st_path, "w", encoding="utf-8"), ensure_ascii=False)
        print("stats.total（自动采集库）->", auto_after)

if __name__ == "__main__":
    main()
