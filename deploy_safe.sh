#!/usr/bin/env bash
# 安全部署：先拉取云端最新采集数据，避免用手里的旧快照覆盖线上数据
set -euo pipefail
cd "$(dirname "$0")"
: "${CLOUDFLARE_API_TOKEN:?请先设置 CLOUDFLARE_API_TOKEN 环境变量}"
git pull --rebase origin main
node -e '
const fs=require("fs"),vm=require("vm");const c={};vm.createContext(c);vm.runInContext("var DOCS=[];",c);
for(const f of ["docs-1","docs-2","docs-3a","docs-3b","docs-3c","docs-3d"])vm.runInContext(fs.readFileSync("dist/data/"+f+".js","utf8"),c);
const s=JSON.parse(fs.readFileSync("dist/data/stats.json","utf8"));
console.log("部署数据：说明书",c.DOCS.length,"条，stats.last_run",s.last_run);
'
python3 crawl/prepare_deploy.py --out .deploy-dist
npx -y wrangler@4.136.0 pages deploy .deploy-dist --project-name=gongshuku --branch=main --commit-dirty=true
