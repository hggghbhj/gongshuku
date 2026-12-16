#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""故障码表坐标级解析（2.0）。

按页面文字坐标重建「代码列 + 说明列」，兼容：
- 单列/双列 代码+名称（如 E001 变频器加速运行过电流 | E016 485通讯错误报警）
- 代码列下方挂短名（如 F0005 / 变频器I2t过温）
- 代码列 + 名称列 + 原因/对策列（如 OC-02 / 加速过流 / ...）

只作为候选提取，最终是否收录要用 --review 人工抽查。
"""
import re
import sys

try:
    import pymupdf
except Exception:  # pragma: no cover
    import fitz as pymupdf

KW = re.compile(
    r"故障代码|故障码|报警代码|报警码|故障显示|故障诊断|故障号|错误代码|错误码|故障排除|故障信息|"
    r"alarm code|fault code|error code|trouble\s*shoot", re.I)
CODE_RE = re.compile(r"^[A-Za-z]{1,4}[.\-]?\d{1,4}[A-Za-z]?$")
DOT_RE = re.compile(r"^[A-Za-z]{2,4}\.\d{1,2}$")
FAULTY = re.compile(
    r"过流|过压|欠压|过热|过载|过温|短路|接地|通信|通讯|断线|缺相|失相|失速|故障|报警|错误|异常|超速|超温|堵转|"
    r"限流|限幅|欠料|超载|OVER|UNDER|FAULT|ERROR|ALARM|TRIP|OCC|OCF|OVF|UVF|OHF|SCF|GFF|LOSS", re.I)


def _is_code(t):
    t = t.strip()
    if not t or len(t) > 12:
        return False
    if t.upper() in ("OFF1", "OFF2", "OFF3"):
        return False
    if re.match(r"^(P|R|U|C|S|T|M|I|Q|V|H|D|W|B|K)\d", t, re.I):
        return False  # 参数号/状态字（P0952、R0026...）不是故障码
    if DOT_RE.match(t):
        return True
    return bool(CODE_RE.match(t))


def _cluster(vals, tol=12):
    out = []
    for v in sorted(vals):
        if out and v - out[-1][-1] <= tol:
            out[-1].append(v)
        else:
            out.append([v])
    return out


def _join(items):
    """items: [(x0,y0,x1,y1,text)] 已按阅读顺序排好。"""
    s = ""
    prev = None
    for it in items:
        t = it[4]
        if prev is not None:
            gap = it[0] - prev
            if gap > 1.5 and re.search(r"[A-Za-z0-9]$", s) and re.match(r"^[A-Za-z0-9]", t):
                s += " "
            elif gap > 6:
                s += " "
        s += t
        prev = it[2]
    return re.sub(r"\s+", " ", s).strip()


def _page_words(page):
    ws = []
    for w in page.get_text("words"):
        t = str(w[4]).strip()
        if t:
            ws.append((float(w[0]), float(w[1]), float(w[2]), float(w[3]), t))
    return ws


def parse_page(page):
    """返回 [(code, {c,n,d,pg})]（本页原始提取，不做质量筛选）。"""
    text = page.get_text("text") or ""
    if not KW.search(text):
        return []
    words = _page_words(page)
    if len(words) < 8:
        return []

    # 候选代码 token
    code_toks = [w for w in words if _is_code(w[4]) or (w[4].isdigit() and len(w[4]) <= 3)]
    if len(code_toks) < 3:
        return []

    # 数字型代码：只保留同列（x 对齐）出现 >=4 次的列，排除参数表里的散落数字
    letter_toks = [w for w in code_toks if re.search(r"[A-Za-z]", w[4])]
    digit_toks = [w for w in code_toks if w[4].isdigit()]
    valid_cols = []
    for col in _cluster([w[0] for w in letter_toks], 14):
        members = [w for w in letter_toks if col[0] - 4 <= w[0] <= col[-1] + 4]
        if len({round(w[1]) for w in members}) >= 3:
            valid_cols.append((min(m[0] for m in members), max(m[2] for m in members), members))
    for col in _cluster([w[0] for w in digit_toks], 10):
        members = [w for w in digit_toks if col[0] - 3 <= w[0] <= col[-1] + 3]
        ys = sorted({round(w[1] / 6) for w in members})
        if len(ys) >= 4 and max(col) - min(col) <= 16:
            valid_cols.append((min(m[0] for m in members), max(m[2] for m in members), members))

    if not valid_cols:
        return []

    # 合并同一列中上下紧邻的代码（如 OC-02 之下还有 Err-02），视为同一格
    cells = []
    for (cx0, cx1, members) in valid_cols:
        ms = sorted(members, key=lambda w: (round(w[1]), w[0]))
        cur = []

        def _num(t):
            m = re.search(r"(\d+)$", t)
            return m.group(1) if m else ""

        for w in ms:
            same_alias = (cur and w[1] - cur[-1][3] <= 5 and abs(w[0] - cur[-1][0]) <= 24
                          and _num(w[4]) and _num(w[4]) == _num(cur[-1][4])
                          and w[4].strip().upper() != cur[-1][4].strip().upper())
            if same_alias:
                cur.append(w)
            else:
                if cur:
                    cells.append((cx0, cx1, cur))
                cur = [w]
        if cur:
            cells.append((cx0, cx1, cur))

    cells.sort(key=lambda c: (round(c[2][0][1]), c[0]))
    out = []
    for idx, (cx0, cx1, cell) in enumerate(cells):
        # 下一个代码格的 y（同页），决定本格纵向范围
        nxt_y = None
        for cx0b, _, cellb in cells[idx + 1:]:
            if cellb[0][1] > cell[0][1] + 4:
                nxt_y = cellb[0][1]
                break
        band_y0 = cell[0][1] - 5
        band_y1 = (nxt_y - 2) if nxt_y else (max(w[3] for w in words) + 2)

        # 本行右侧若有另一代码列，右边界截止到它
        right_limit = None
        for cx0b, cx1b, cellb in cells:
            if cx0b <= cx1 + 2:
                continue
            for w in cellb:
                if band_y0 <= w[1] < band_y1:
                    if right_limit is None or cx0b < right_limit:
                        right_limit = cx0b
                    break
        if right_limit is None:
            right_limit = max(w[2] for w in words) + 2

        # 1) 右侧文字先取出来，用它的最左 x 作为「短名列」的右边界，避免把原因列混进短名
        right = [w for w in words
                 if w[0] >= cx1 + 5 and w[0] < right_limit and band_y0 <= w[1] < band_y1]
        right.sort(key=lambda w: (round(w[1] / 4), w[0]))
        row_right = [w for w in right if w[1] <= cell[0][3] + 0.5]
        right_x = min((w[0] for w in row_right), default=cx1 + 55)

        # 代码格下方同列的文字 = 短名（MM420 风格）
        below = [w for w in words
                 if cx0 - 4 <= w[0] <= min(right_x - 3, cx1 + 55)
                 and w[1] >= band_y0 and w[1] < band_y1 and not _is_code(w[4])]
        below.sort(key=lambda w: (round(w[1] / 4), w[0]))
        name_col = _join(below)

        # 表头带「故障内容」的表格（如德力西 G3000）：按表头 x 边界取「故障内容」列作短名
        content_hdr = next((w for w in words if w[4].strip() == "故障内容"), None)
        if content_hdr is not None and content_hdr[1] < cell[0][1]:
            after = [w for w in words
                     if abs(w[1] - content_hdr[1]) < 14 and w[0] > content_hdr[0] + 4
                     and re.search(r"说明|处理|对策|措施|原因", w[4])]
            hx0 = content_hdr[0] - 4
            hx1 = (min(w[0] for w in after) - 4) if after else right_limit
            n_words = [w for w in right if hx0 <= w[0] < hx1]
            r_words = [w for w in right if not (hx0 <= w[0] < hx1)]
            name_right = _join(n_words)
            desc = _join(r_words)
        else:
            # 右侧按大间距（>26px）切段，第一段视为名称
            segs, cur = [], []
            for w in right:
                if cur and (w[0] - cur[-1][2] > 26):
                    segs.append(cur)
                    cur = [w]
                else:
                    cur.append(w)
            if cur:
                segs.append(cur)
            name_right = _join(segs[0]) if segs else ""
            desc = " ".join(_join(s) for s in segs[1:]) if len(segs) > 1 else ""

        # 代码（同一格多个代码时都保留，第一个作为主码）
        codes = []
        for w in cell:
            c = w[4].strip().upper()
            if c not in codes:
                codes.append(c)

        if name_col and len(name_col) >= 2:
            n, d = name_col, (name_right + " " + desc).strip()
        else:
            n, d = name_right, desc
        n = re.sub(r"^[¾•●\-\s]+", "", n).strip()
        d = re.sub(r"^[¾•●\-\s]+", "", d).strip()
        if n.startswith("保留"):
            n = "保留"
        if not n and not d:
            continue
        for c in codes:
            out.append((c, {"c": c, "n": n[:60], "d": d[:160], "pg": page.number + 1,
                            "alt": [x for x in codes if x != c]}))
    return out


def is_fault_like(entry):
    return bool(FAULTY.search(entry["n"] + " " + entry["d"]))


def parse_pdf(path, max_pages=0):
    """返回 (pages_count, codes dict)。"""
    doc = pymupdf.open(path)
    all_rows = {}
    pages = []
    n = doc.page_count if not max_pages else min(doc.page_count, max_pages)
    for i in range(n):
        try:
            pg = doc[i]
            rows = parse_page(pg)
        except Exception:
            continue
        good = [r for r in rows if is_fault_like(r[1])]
        if len(good) >= 3:
            pages.append(i + 1)
            for c, e in rows:
                if c not in all_rows:
                    all_rows[c] = e
    doc.close()
    return pages, all_rows


if __name__ == "__main__":
    for p in sys.argv[1:]:
        pages, rows = parse_pdf(p)
        print("==", p, "pages", pages, "codes", len(rows))
        for c, e in list(rows.items())[:60]:
            print("  ", c, "|", e["n"][:40], "|", e["d"][:60], "| p", e["pg"])