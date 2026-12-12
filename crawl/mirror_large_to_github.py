#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把站点里体积较大的 PDF 镜像到同仓库的 GitHub Release（R2 未开通时的免费回退）。

- Release tag: pdf-mirror；资产名: <URL SHA-256>.pdf
- 不改 docs 里的原始 URL；Pages Function 命中 release_keys.json 后同源中转。
- 每成功一份写状态和 dist/data/release_keys.json，工作流中断可重跑。
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone

import requests
import urllib3

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DIST = os.path.join(ROOT, "dist")
STATE_PATH = os.path.join(ROOT, "crawl", "release_mirror_state.json")
MANIFEST_PATH = os.path.join(DIST, "data", "release_keys.json")
RELEASE_TAG = "pdf-mirror"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
MAX_BYTES = 600 * 1024 * 1024


def now_iso():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def load_docs():
    docs = []
    data_dir = os.path.join(DIST, "data")
    for fn in sorted(os.listdir(data_dir)):
        if not re.match(r"docs-.*\.js$", fn):
            continue
        fp = os.path.join(data_dir, fn)
        try:
            txt = open(fp, encoding="utf-8").read()
            i, j = txt.find("["), txt.rfind("]")
            if i >= 0 and j > i:
                docs.extend(json.loads(txt[i:j + 1]))
        except Exception as e:
            print("读取失败", fp, e, file=sys.stderr)
    return docs


def parse_mb(raw):
    text = str(raw or "").strip()
    m = re.match(r"^\s*([\d.]+)\s*(GB|MB|KB|B)\s*$", text, re.I)
    if m:
        value = float(m.group(1))
        unit = m.group(2).upper()
        if unit == "GB":
            return value * 1024
        if unit == "MB":
            return value
        if unit == "KB":
            return value / 1024
        return value / 1024 / 1024
    # 老采集器把纯数字写成字节数；不要把它误当成 MB。
    if re.match(r"^\d+(\.\d+)?$", text):
        return float(text) / 1024 / 1024
    return None


def asset_stem(url):
    return hashlib.sha256(url.encode("utf-8")).hexdigest()


def load_state():
    if not os.path.exists(STATE_PATH):
        return {"release": RELEASE_TAG, "threshold_mb": 45, "updated_at": now_iso(), "objects": {}, "failed": {}}
    try:
        state = json.load(open(STATE_PATH, encoding="utf-8"))
    except Exception:
        state = {}
    state.setdefault("release", RELEASE_TAG)
    state.setdefault("objects", {})
    state.setdefault("failed", {})
    return state


def save_state(state):
    state["updated_at"] = now_iso()
    keys = sorted({v["key"] for v in state["objects"].values() if v.get("key")})
    tmp = STATE_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=2)
        f.write("\n")
    os.replace(tmp, STATE_PATH)
    os.makedirs(os.path.dirname(MANIFEST_PATH), exist_ok=True)
    tmp2 = MANIFEST_PATH + ".tmp"
    with open(tmp2, "w", encoding="utf-8") as f:
        json.dump(keys, f, ensure_ascii=False, separators=(",", ":"))
        f.write("\n")
    os.replace(tmp2, MANIFEST_PATH)


def download(url, dest, timeout=180):
    if url.startswith("/pdfs/"):
        rel = url.split("?", 1)[0].split("#", 1)[0][len("/pdfs/"):]
        src = os.path.join(DIST, "pdfs", rel)
        if not os.path.isfile(src):
            raise RuntimeError("本地 PDF 不存在: " + rel)
        shutil.copyfile(src, dest)
    else:
        last = None
        host = url.split("/")[2].lower()
        referer = {
            "siglent.oss-cn-shenzhen.aliyuncs.com": "https://www.siglent.com/",
            "files.invt.com.cn": "https://www.invt.com/",
        }.get(host, "https://" + host + "/")
        # 少数厂商的 HTTPS 入口证书链损坏或只允许 HTTP（如 files.invt.com.cn），
        # HTTPS 重试失败后自动改走 HTTP；只用于公开 PDF 下载。
        # 西门子下载入口是 HTTPS 302 到 OSS，HTTP 80 不可用，不要做无效回退。
        candidates = [url]
        if url.startswith("https://") and host != "www.ad.siemens.com.cn":
            candidates.append("http://" + url[len("https://"):])
        for candidate in candidates:
            if last and os.path.exists(dest):
                os.remove(dest)
            for attempt in range(4):
                try:
                    with requests.get(
                        candidate,
                        headers={"User-Agent": UA, "Accept": "application/pdf,application/octet-stream,*/*;q=0.8", "Referer": referer},
                        stream=True,
                        timeout=(15, timeout),
                        allow_redirects=True,
                        verify=attempt < 2,
                    ) as r:
                        if r.status_code not in (200, 206):
                            raise RuntimeError("HTTP %s" % r.status_code)
                        cl = r.headers.get("content-length")
                        if cl and int(cl) > MAX_BYTES:
                            raise RuntimeError("文件超过 %dMB，暂不镜像" % (MAX_BYTES // 1024 // 1024))
                        total = 0
                        with open(dest, "wb") as f:
                            for chunk in r.iter_content(1024 * 256):
                                if not chunk:
                                    continue
                                total += len(chunk)
                                if total > MAX_BYTES:
                                    raise RuntimeError("文件超过 %dMB，暂不镜像" % (MAX_BYTES // 1024 // 1024))
                                f.write(chunk)
                        if total == 0:
                            raise RuntimeError("空文件")
                        break
                except Exception as e:
                    last = e
                    if os.path.exists(dest):
                        os.remove(dest)
                    if attempt < 3:
                        time.sleep(2 + attempt * 3)
            else:
                continue
            break
        else:
            raise RuntimeError(str(last) if last else "下载失败")

    with open(dest, "rb") as f:
        head = f.read(1024)
    if b"%PDF-" not in head:
        raise RuntimeError("返回内容不是 PDF（可能是官网 HTML/防盗链）")
    return os.path.getsize(dest)


def upload(path, asset_name):
    cmd = ["gh", "release", "upload", RELEASE_TAG, path, "--clobber", "--repo", "hggghbhj/gongshuku"]
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=900)
    if p.returncode != 0:
        tail = (p.stderr or p.stdout or "").strip().splitlines()[-8:]
        raise RuntimeError("gh release upload 失败: " + " | ".join(tail))
    return (p.stdout or "").strip().splitlines()[-1:] or [""]


def reconcile_release(state, candidates):
    """把 Release 里已有资产补进状态，避免工作流中断后重复下载上传。"""
    try:
        p = subprocess.run(
            ["gh", "release", "view", RELEASE_TAG, "--repo", "hggghbhj/gongshuku", "--json", "assets"],
            capture_output=True, text=True, timeout=120,
        )
        if p.returncode != 0:
            return 0
        assets = json.loads(p.stdout).get("assets", [])
    except Exception:
        return 0
    stem_to_item = {asset_stem(v["url"]): v for v in candidates.values()}
    added = 0
    for asset in assets:
        name = str(asset.get("name") or "")
        if not name.endswith(".pdf"):
            continue
        stem = name[:-4]
        item = stem_to_item.get(stem)
        if not item or item["url"] in state["objects"]:
            continue
        state["objects"][item["url"]] = {
            "key": stem,
            "bytes": int(asset.get("size") or 0),
            "title": item["title"],
            "brand": item["brand"],
            "uploaded_at": now_iso(),
        }
        state["failed"].pop(item["url"], None)
        added += 1
    return added



def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--threshold-mb", type=float, default=45.0)
    ap.add_argument("--min-mb", type=float, default=0.0, help="只处理不小于该体积的文件")
    ap.add_argument("--max-mb", type=float, default=0.0, help="只处理不大于该体积的文件")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--host", default="", help="只处理指定源站主机")
    ap.add_argument("--retry-failed", action="store_true", help="重试上次失败的 URL")
    ap.add_argument("--workers", type=int, default=4, help="并发下载/上传数")
    args = ap.parse_args()

    docs = load_docs()
    candidates = {}
    for d in docs:
        url = str(d.get("pdf") or "").strip()
        mb = parse_mb(d.get("size"))
        if not url or mb is None or mb < args.threshold_mb:
            continue
        if args.min_mb and mb < args.min_mb:
            continue
        if args.max_mb and mb > args.max_mb:
            continue
        if args.host and url.split("/")[2].lower() != args.host.lower():
            continue
        candidates.setdefault(url, {"url": url, "mb": mb, "title": d.get("t") or "", "brand": d.get("b") or ""})
    # 小文件优先，先让更多型号可用；超大文件单独一轮处理，避免拖住整批。
    items = sorted(candidates.values(), key=lambda x: x["mb"])
    if args.limit:
        items = items[: args.limit]

    state = load_state()
    state["threshold_mb"] = args.threshold_mb
    reconciled = reconcile_release(state, candidates)
    if reconciled:
        save_state(state)
        print("从 Release 对齐已有资产 %d 份" % reconciled)
    print("候选 %d 份，合计 %.1f MB" % (len(items), sum(x["mb"] for x in items)))
    if args.dry_run:
        for x in items:
            print("%7.1f MB  %s.pdf  %s" % (x["mb"], asset_stem(x["url"]), x["url"]))
        return 0

    todo = []
    for item in items:
        url = item["url"]
        stem = asset_stem(url)
        done = state["objects"].get(url)
        if done and done.get("key") == stem and not args.force:
            continue
        if state["failed"].get(url) and not args.retry_failed and not args.force:
            continue
        todo.append(item)
    print("本次待处理 %d 份，并发 %d" % (len(todo), max(1, args.workers)))

    lock = threading.Lock()
    ok = 0
    failed = 0
    tmpdir = tempfile.mkdtemp(prefix="gsk-release-")

    def task(idx, item):
        nonlocal ok, failed
        url = item["url"]
        stem = asset_stem(url)
        tmp = os.path.join(tmpdir, stem + ".pdf")
        print("[%d/%d] %.1f MB %s" % (idx, len(todo), item["mb"], url), flush=True)
        try:
            size = download(url, tmp)
            uploaded = upload(tmp, stem + ".pdf")
            with lock:
                state["objects"][url] = {
                    "key": stem,
                    "bytes": size,
                    "title": item["title"],
                    "brand": item["brand"],
                    "uploaded_at": now_iso(),
                }
                state["failed"].pop(url, None)
                save_state(state)
                ok += 1
            print("  已上传 %s.pdf（%.1f MB）%s" % (stem, size / 1024 / 1024, (" " + uploaded[0]) if uploaded else ""), flush=True)
        except Exception as e:
            with lock:
                state["failed"][url] = {"error": str(e)[:500], "at": now_iso()}
                save_state(state)
                failed += 1
            print("  失败：%s" % e, file=sys.stderr, flush=True)
        finally:
            if os.path.exists(tmp):
                os.remove(tmp)

    try:
        with ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
            futures = [pool.submit(task, i, item) for i, item in enumerate(todo, 1)]
            for f in as_completed(futures):
                f.result()
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)

    print("完成：成功 %d，失败 %d，状态文件 %s" % (ok, failed, STATE_PATH))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
