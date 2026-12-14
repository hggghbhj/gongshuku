import json, os

FIELDS = json.load(open('/tmp/fields.json')) if os.path.exists('/tmp/fields.json') else None

src = open('dist/data/docs-lite.js', encoding='utf-8').read()
i = src.index('window.DOCS_RAW=') + len('window.DOCS_RAW=')
j = src.rindex(';')
rows = json.loads(src[i:j])

fields = ["t", "b", "d", "ty", "v", "l", "pdf", "size", "kw", "sum",
          "src", "pages", "ct", "_title", "hit", "live", "at"]


def key(r):
    d = dict(zip(fields, r))
    return (d.get('at') or d.get('ct') or d.get('d') or '')


rows_sorted = sorted(rows, key=key, reverse=True)
head = rows_sorted[:400]

with open('dist/data/docs-head.js', 'w', encoding='utf-8') as fh:
    fh.write("window.DOCS_FIELDS=%s;window.DOCS_RAW=%s;"
             % (json.dumps(fields, ensure_ascii=False),
                json.dumps(head, ensure_ascii=False, separators=(",", ":"))))

# 统计
total = len(rows)
pdfn = sum(1 for r in rows if r[6])
brands = len({r[1] for r in rows if r[1]})

json.dump({"total": total, "pdf": pdfn, "brands": brands},
          open('dist/data/quick-stats.json', 'w', encoding='utf-8'), ensure_ascii=False)

print("head", len(head), os.path.getsize('dist/data/docs-head.js'),
      "| total", total, "pdf", pdfn, "brands", brands)

# 版本号由部署流程统一注入（refresh_data_version），此处不再改写，避免误伤 HTML
