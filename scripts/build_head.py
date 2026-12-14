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

# 更新 index.html 中的索引版本号（内容变化后强制刷新）
import hashlib, re
def _h(fn):
    return hashlib.md5(open(fn, 'rb').read()).hexdigest()[:8]

try:
    idx = 'dist/index.html'
    t = open(idx, encoding='utf-8').read()
    t = re.sub(r'data/docs-head\.js\?v=[^"]*', 'data/docs-head.js?v=' + _h('dist/data/docs-head.js'), t)
    t = re.sub(r'data/docs-lite\.js\?v=[^"]*', 'data/docs-lite.js?v=' + _h('dist/data/docs-lite.js'), t)
    open(idx, 'w', encoding='utf-8').write(t)
    print('version bumped')
except Exception as e:
    print('bump skipped', e)
