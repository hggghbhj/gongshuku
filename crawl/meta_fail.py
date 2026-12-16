# -*- coding: utf-8 -*-
"""元数据补全（页数/大小）的失败缓存。

工控网等源站大量返回 503/超时，若不记缓存，每轮采集都会反复打同一批链接。
这里按 URL 记录失败原因与时间，默认 7 天内跳过；超时类 2 天后重试。
成功拿到结果时会从缓存移除。
"""
import json
import os
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAIL = os.path.join(ROOT, "crawl", "meta_failures.json")
NO_CACHE = ("no_dep", "no_requests")  # 环境缺依赖，不属于链接本身的问题


def load():
    try:
        d = json.load(open(FAIL, encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def _ttl(reason):
    return 2 * 86400 if "Timeout" in str(reason) else 7 * 86400


def is_failed(fail, url, now=None):
    v = fail.get(url)
    if not v:
        return False
    if isinstance(v, dict):
        ts = float(v.get("t") or 0)
        reason = str(v.get("r") or "")
    else:
        return False
    now = time.time() if now is None else now
    return (now - ts) < _ttl(reason)


def record(fail, url, reason, now=None):
    if str(reason) in NO_CACHE:
        return
    fail[url] = {"t": int(time.time() if now is None else now), "r": str(reason)}


def save(fail, now=None):
    now = time.time() if now is None else now
    keep = {u: v for u, v in fail.items()
            if isinstance(v, dict) and (now - float(v.get("t") or 0)) < _ttl(v.get("r"))}
    tmp = FAIL + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(keep, f, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
    os.replace(tmp, FAIL)
    return keep
