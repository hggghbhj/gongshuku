#!/usr/bin/env bash
# 从每日备份产物（gongshuku-backup-*）恢复站点数据文件。
# 用法：bash crawl/restore_backup.sh /path/to/backup/site-data [--apply]
# 不带 --apply 时只检查文件是否齐全并报告，不会修改工作区。
set -euo pipefail
SRC="${1:-}"
APPLY="${2:-}"
if [ -z "$SRC" ] || [ ! -d "$SRC" ]; then
  echo "用法：bash crawl/restore_backup.sh <backup/site-data 目录> [--apply]" >&2
  exit 2
fi
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
declare -A MAP=(
  [stats.json]="dist/data/stats.json"
  [health_report.json]="dist/data/health_report.json"
  [bad_links.json]="dist/data/bad_links.json"
  [link_audit.json]="dist/data/link_audit.json"
  [faults.json]="dist/data/faults.json"
  [site_stats.json]="dist/data/site_stats.json"
  [brand_slugs.json]="dist/data/brand_slugs.json"
  [pages_map.json]="crawl/pages_map.json"
  [size_map.json]="crawl/size_map.json"
  [sitemap-docs.xml]="dist/sitemap-docs.xml"
  [sitemap-models.xml]="dist/sitemap-models.xml"
  [sitemap-faults.xml]="dist/sitemap-faults.xml"
  [robots.txt]="dist/robots.txt"
)
missing=0; present=0
for name in "${!MAP[@]}"; do
  if [ -f "$SRC/$name" ]; then present=$((present+1)); else echo "缺失（跳过）：$name"; fi
done
for f in "$SRC"/docs-*.js; do [ -e "$f" ] && present=$((present+1)); done
echo "备份目录中可用文件：$present 个"
if [ "$APPLY" != "--apply" ]; then
  echo "演练模式：未修改任何文件。确认无误后追加 --apply 执行恢复。"
  exit 0
fi
for name in "${!MAP[@]}"; do
  if [ -f "$SRC/$name" ]; then mkdir -p "$ROOT/$(dirname "${MAP[$name]}")"; cp "$SRC/$name" "$ROOT/${MAP[$name]}"; fi
done
for f in "$SRC"/docs-*.js; do
  [ -e "$f" ] && cp "$f" "$ROOT/dist/data/$(basename "$f")"
done
echo "已恢复。请运行：python3 crawl/gen_sitemap.py && git diff --stat"
