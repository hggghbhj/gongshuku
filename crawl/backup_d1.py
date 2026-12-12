#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""备份工书库 D1 求书工单到 JSON。

只导出工单业务字段，不导出联系方式和 IP 哈希，避免备份文件扩大隐私暴露面。
由 .github/workflows/backup.yml 每天北京时间 02:00 调用，GitHub Actions 产物保留 90 天。
"""
import datetime
import json
import os
import re
import sys
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_DIR = os.path.join(ROOT, "backup")
D1_DB_ID = os.environ.get("D1_DATABASE_ID", "")


def load_database_id():
    if D1_DB_ID:
        return D1_DB_ID
    try:
        txt = open(os.path.join(ROOT, "wrangler.toml"), encoding="utf-8").read()
        m = re.search(r'database_id\s*=\s*"([^"]+)"', txt)
        if m:
            return m.group(1)
    except OSError:
        pass
    raise SystemExit("缺少 D1_DATABASE_ID")


def d1_query(sql, params=None):
    token = os.environ.get("CLOUDFLARE_API_TOKEN", "")
    account = os.environ.get("CLOUDFLARE_ACCOUNT_ID", "")
    if not token or not account:
        raise SystemExit("缺少 CLOUDFLARE_API_TOKEN 或 CLOUDFLARE_ACCOUNT_ID")
    url = (
        f"https://api.cloudflare.com/client/v4/accounts/{account}"
        f"/d1/database/{load_database_id()}/query"
    )
    body = {"sql": sql}
    if params:
        body["params"] = params
    req = urllib.request.Request(
        url,
        data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
        method="POST",
        headers={"Authorization": "Bearer " + token, "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raise SystemExit(
            f"D1 HTTP {exc.code}: {exc.read().decode('utf-8', 'replace')[:300]}"
        )
    if not data.get("success"):
        raise SystemExit("D1 查询失败: " + json.dumps(data.get("errors"), ensure_ascii=False)[:300])
    result = data.get("result") or []
    if result and isinstance(result, list):
        return result[0].get("results") or []
    return []


def main():
    rows = d1_query(
        "SELECT id, created_at, updated_at, brand, model, title, note, status, "
        "source_url, admin_note FROM requests ORDER BY created_at ASC"
    )
    os.makedirs(OUT_DIR, exist_ok=True)
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%d")
    fp = os.path.join(OUT_DIR, f"d1-requests-{stamp}.json")
    payload = {
        "backup_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "source": "cloudflare-d1/gongshuku-requests",
        "count": len(rows),
        # 不导出 contact / ip_hash，减少个人信息进入 CI 产物
        "requests": rows,
    }
    with open(fp, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=1)
    print(f"已备份 {len(rows)} 条工单 -> {fp}")
    if len(rows) == 0:
        print("提示：当前没有工单，备份文件为空集，不代表接口异常。")


if __name__ == "__main__":
    main()
