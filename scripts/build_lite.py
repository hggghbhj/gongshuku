import json, glob, os

FIELDS = ["t", "b", "d", "ty", "v", "l", "pdf", "size", "kw", "sum",
          "src", "pages", "ct", "_title", "hit", "live", "at"]

files = ["dist/data/docs-1.js", "dist/data/docs-2.js",
         "dist/data/docs-3a.js", "dist/data/docs-3b.js",
         "dist/data/docs-3c.js", "dist/data/docs-3d.js"]

rows, seen = [], set()
for f in files:
    if not os.path.exists(f):
        continue
    s = open(f, encoding="utf-8", errors="ignore").read()
    i, j = s.index("["), s.rindex("]")
    for d in json.loads(s[i:j + 1]):
        pdf = d.get("pdf") or ""
        if pdf and pdf in seen:
            continue
        if pdf:
            seen.add(pdf)
        rows.append([d.get(k) for k in FIELDS])

out = "dist/data/docs-lite.js"
with open(out, "w", encoding="utf-8") as fh:
    fh.write("/* 工书库轻量索引（字段数组，运行时展开） */window.DOCS_FIELDS=%s;window.DOCS_RAW=%s;"
             % (json.dumps(FIELDS, ensure_ascii=False), json.dumps(rows, ensure_ascii=False, separators=(",", ":"))))

print("rows", len(rows), "bytes", os.path.getsize(out))