#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把站点里体积较大的 PDF 镜像到 Cloudflare R2。

设计原则：
- 对象键 = 原始 PDF URL 的 SHA-256，Pages Function 用同一个算法读取，不改变现有文档 URL。
- 只迁移 docs 中 size 明确 >= 阈值的记录；size 缺失的记录不猜、不批量拉取。
- 每成功一份就写状态，工作流中断后重跑会跳过已完成项。
- 通过 wrangler 的 R2 API 上传，使用 GitHub Actions 的 Cloudflare 凭据，不占用助手额度。

用法：
  CLOUDFLARE_API_TOKEN=... CLOUDFLARE_ACCOUNT_ID=... \
    python3 crawl/mirror_large_to_r2.py --threshold-mb 45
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
import time
from datetime import datetime, timezone

import requests

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DIST = os.path.join(ROOT, "dist")
STATE_PATH = os.path.join(ROOT, "crawl", "r2_mirror_state.json")
BUCKET = "gongshuku-pdfs"
KEY_PREFIX = "mirror/"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
MAX_BYTES = 600 * 1024 * 1024


def now_iso():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def load_docs():
    docs = []
    for fp in sorted(os.path.join(DIST, "data", f) for f in os.listdir(os.path.join(DIST, "data")) if re.match(r"docs-.*\.js$", f)):
        try:
            txt = open(fp, encoding="utf-8").read()
            i, j = txt.find("["), txt.rfind("]")
            if i >= 0 and j > i:
                docs.extend(json.loads(txt[i:j + 1]))
        except Exception as e:
            print("读取失败", fp, e, file=sys.stderr)
    return docs


def parse_mb(raw):
    m = re.match(r"^\s*([\d.]+)\s*(GB|MB|KB|B)\s*$", str(raw or ""), re.I)
    if not m:
        return None
    value = float(m.group(1))
    unit = m.group(2).upper()
    if unit == "GB":
        return value * 1024
    if unit == "MB":
        return value
    if unit == "KB":
        return value / 1024
    return value / 1024 / 1024


def object_key(url):
    return KEY_PREFIX + hashlib.sha256(url.encode("utf-8")).hexdigest() + ".pdf"


def load_state():
    if not os.path.exists(STATE_PATH):
        return {"bucket": BUCKET, "threshold_mb": 45, "updated_at": now_iso(), "objects": {}, "failed": {}}
    try:
        state = json.load(open(STATE_PATH, encoding="utf-8"))
    except Exception:
        state = {}
    state.setdefault("bucket", BUCKET)
    state.setdefault("objects", {})
    state.setdefault("failed", {})
    return state


def save_state(state):
    state["updated_at"] = now_iso()
    tmp = STATE_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=2)
        f.write("\n")
    os.replace(tmp, STATE_PATH)


def download(url, dest, timeout=180):
    """下载并校验 PDF 魔数，返回字节数。"""
    if url.startswith("/pdfs/"):
        rel = url.split("?", 1)[0].split("#", 1)[0][len("/pdfs/"):]
        src = os.path.join(DIST, "pdfs", rel)
        if not os.path.isfile(src):
            raise RuntimeError("本地 PDF 不存在: " + rel)
        shutil.copyfile(src, dest)
    else:
        last = None
        for attempt in range(3):
            try:
                with requests.get(
                    url,
                    headers={"User-Agent": UA, "Accept": "application/pdf,application/octet-stream,*/*;q=0.8", "Referer": "https://" + url.split("/")[2] + "/"},
                    stream=True,
                    timeout=(15, timeout),
                    allow_redirects=True,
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
                if attempt < 2:
                    time.sleep(2 + attempt * 3)
        else:
            raise RuntimeError(str(last) if last else "下载失败")

    with open(dest, "rb") as f:
        head = f.read(1024)
    if b"%PDF-" not in head:
        raise RuntimeError("返回内容不是 PDF（可能是官网 HTML/防盗链）")
    return os.path.getsize(dest)


def upload(path, key):
    env = dict(os.environ)
    cmd = [
        "npx", "-y", "wrangler@4.136.0", "r2", "object", "put",
        BUCKET + "/" + key,
        "--file", path,
        "--content-type", "application/pdf",
        "--cache-control", "public, max-age=86400",
        "--remote",
    ]
    p = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=900)
    if p.returncode != 0:
        tail = (p.stderr or p.stdout or "").strip().splitlines()[-8:]
        raise RuntimeError("wrangler 上传失败: " + " | ".join(tail))
    return (p.stdout or "").strip().splitlines()[-1:] or [""]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--threshold-mb", type=float, default=45.0)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    docs = load_docs()
    candidates = {}
    for d in docs:
        url = str(d.get("pdf") or "").strip()
        mb = parse_mb(d.get("size"))
        if not url or mb is None or mb < args.threshold_mb:
            continue
        candidates.setdefault(url, {"url": url, "mb": mb, "title": d.get("t") or "", "brand": d.get("b") or ""})
    items = sorted(candidates.values(), key=lambda x: x["mb"], reverse=True)
    if args.limit:
        items = items[: args.limit]

    state = load_state()
    state["threshold_mb"] = args.threshold_mb
    print("候选 %d 份，合计 %.1f MB" % (len(items), sum(x["mb"] for x in items)))
    if args.dry_run:
        for x in items:
            print("%7.1f MB  %s  %s" % (x["mb"], object_key(x["url"]), x["url"]))
        return 0

    ok = 0
    failed = 0
    for idx, item in enumerate(items, 1):
        url = item["url"]
        key = object_key(url)
        done = state["objects"].get(url)
        if done and done.get("key") == key and not args.force:
            print("[%d/%d] 跳过 %s" % (idx, len(items), url))
            continue
        print("[%d/%d] %.1f MB %s" % (idx, len(items), item["mb"], url), flush=True)
        fd, tmp = tempfile.mkstemp(prefix="gsk-r2-", suffix=".pdf")
        os.close(fd)
        try:
            size = download(url, tmp)
            uploaded = upload(tmp, key)
            state["objects"][url] = {
                "key": key,
                "bytes": size,
                "title": item["title"],
                "brand": item["brand"],
                "uploaded_at": now_iso(),
            }
            state["failed"].pop(url, None)
            save_state(state)
            ok += 1
            print("  已上传 %s（%.1f MB）%s" % (key, size / 1024 / 1024, (" " + uploaded[0]) if uploaded else ""), flush=True)
        except Exception as e:
            failed += 1
            state["failed"][url] = {"error": str(e)[:500], "at": now_iso()}
            save_state(state)
            print("  失败：%s" % e, file=sys.stderr, flush=True)
        finally:
            if os.path.exists(tmp):
                os.remove(tmp)

    print("完成：成功 %d，失败 %d，状态文件 %s" % (ok, failed, STATE_PATH))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
