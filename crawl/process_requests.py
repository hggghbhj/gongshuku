#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""自动处理工书库求书工单：匹配站内已收录的说明书，匹配到就标记 online。

由 GitHub Actions 定时触发（每 30 分钟），也可手动指定一个工单号处理。
只读取工单的 brand/model/title/status，不读取联系人字段。
"""
import datetime
import glob
import json
import os
import re
import sys
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DIST = os.path.join(ROOT, "dist")
SITE = "https://gongshuku.pages.dev"
D1_DB_ID = os.environ.get("D1_DATABASE_ID", "")

# 常见英文品牌名与站内中文品牌名的对应，避免把第三方文档误判为原厂资料。
BRAND_ALIASES = {
    "siemens": {"siemens", "西门子"},
    "schneider": {"schneider", "施耐德"},
    "mitsubishi": {"mitsubishi", "三菱", "三菱电机"},
    "omron": {"omron", "欧姆龙"},
    "delta": {"delta", "台达", "台达电子"},
    "invt": {"invt", "英威腾"},
    "veichi": {"veichi", "伟创", "伟创电气"},
    "xinje": {"xinje", "信捷", "信捷电气"},
    "yaskawa": {"yaskawa", "安川", "安川电机"},
    "panasonic": {"panasonic", "松下", "松下电器"},
    "keyence": {"keyence", "基恩士"},
    "danfoss": {"danfoss", "丹佛斯"},
    "abb": {"abb", "abb电机"},
}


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


def norm(v):
    s = str(v or "").lower()
    s = s.replace("（", "(").replace("）", ")")
    s = re.sub(r"[\s\-_/\\.,，。:：;；]+", "", s)
    return s


def load_docs():
    docs = []
    seen = set()
    for fp in sorted(glob.glob(os.path.join(DIST, "data", "docs-*.js"))):
        try:
            txt = open(fp, encoding="utf-8").read()
            i, j = txt.find("["), txt.rfind("]")
            if i < 0 or j <= i:
                continue
            for d in json.loads(txt[i:j + 1]):
                key = str(d.get("pdf") or "") + "|" + str(d.get("t") or "")
                if key not in seen:
                    seen.add(key)
                    docs.append(d)
        except Exception as exc:
            print("读取失败", fp, exc, file=sys.stderr)
    return docs


def match_doc(ticket, docs):
    brand = norm(ticket.get("brand"))
    model = norm(ticket.get("model"))
    if not brand and not model:
        return None
    best = None
    for d in docs:
        title = str(d.get("t") or "")
        dbrand = norm(d.get("b"))
        dkw = norm(d.get("kw"))
        body = norm(title + " " + str(d.get("b") or "") + " " + str(d.get("kw") or "") + " " + str(d.get("v") or ""))
        if model and model not in body:
            continue
        if brand:
            aliases = BRAND_ALIASES.get(brand, {brand})
            if not any(a in dbrand or dbrand in a for a in aliases):
                continue
        score = 0
        if model:
            score += 100
        if brand:
            score += 30
        if brand and dbrand == brand:
            score += 15
        if model and norm(title).startswith(model):
            score += 8
        if "官网" in str(d.get("src") or ""):
            score += 5
        if str(d.get("ty") or "") in ("硬件手册", "固件手册", "产品样本"):
            score += 2
        if best is None or score > best[0]:
            best = (score, d)
    return best[1] if best else None


def doc_url(doc):
    u = str(doc.get("pdf") or "").strip()
    if u.startswith("/"):
        return SITE + u
    return u


def d1_query(sql, params=None):
    token = os.environ.get("CLOUDFLARE_API_TOKEN", "")
    account = os.environ.get("CLOUDFLARE_ACCOUNT_ID", "")
    if not token or not account:
        raise SystemExit("缺少 CLOUDFLARE_API_TOKEN 或 CLOUDFLARE_ACCOUNT_ID")
    url = f"https://api.cloudflare.com/client/v4/accounts/{account}/d1/database/{load_database_id()}/query"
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
        with urllib.request.urlopen(req, timeout=25) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raise SystemExit(f"D1 HTTP {exc.code}: {exc.read().decode('utf-8', 'replace')[:300]}")
    if not data.get("success"):
        raise SystemExit("D1 查询失败: " + json.dumps(data.get("errors"), ensure_ascii=False)[:300])
    result = data.get("result") or []
    if result and isinstance(result, list):
        return result[0].get("results") or []
    return []


def main():
    docs = load_docs()
    ticket_id = os.environ.get("TICKET_ID", "").strip()
    dry_run = os.environ.get("DRY_RUN", "").lower() in ("1", "true", "yes")

    if ticket_id:
        rows = d1_query(
            "SELECT id, brand, model, title, status FROM requests WHERE id = ? LIMIT 1",
            [ticket_id],
        )
    else:
        rows = d1_query(
            "SELECT id, brand, model, title, status FROM requests "
            "WHERE status IN ('pending','searching') ORDER BY created_at ASC LIMIT 50"
        )

    print(f"待处理工单: {len(rows)}，资料库: {len(docs)}")
    updated = skipped = 0
    for row in rows:
        ticket = dict(row)
        doc = match_doc(ticket, docs)
        if doc:
            status = "online"
            note = "自动匹配到站内资料：" + str(doc.get("t") or "")[:180]
            source = doc_url(doc)
        elif ticket.get("status") == "pending":
            status = "searching"
            note = "自动检索暂未匹配到站内资料，已转人工跟进。"
            source = ""
        else:
            print(f"- {ticket.get('id')} 保持 searching（暂未匹配）")
            skipped += 1
            continue

        if dry_run:
            print(f"[dry-run] {ticket.get('id')} -> {status} | {note} | {source}")
            continue

        now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        d1_query(
            "UPDATE requests SET status = ?, source_url = ?, admin_note = ?, updated_at = ? "
            "WHERE id = ? AND status IN ('pending','searching','online')",
            [status, source, note, now, ticket.get("id")],
        )
        print(f"- {ticket.get('id')} -> {status} | {note}")
        updated += 1

    print(f"完成: 更新 {updated}，跳过 {skipped}")


if __name__ == "__main__":
    main()
