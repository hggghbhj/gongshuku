import re

p = 'dist/index.html'
s = open(p, encoding='utf-8').read()

# 1) 替换 6 个数据分片为轻量 head + 延迟全量
old = re.search(r'<script defer src="data/docs-1\.js[^"]*"></script>.*?<script defer src="data/docs-3d\.js[^"]*"></script>', s, re.S)
assert old, 'scripts not found'

new = '''<script defer src="data/docs-head.js?v=20261214a"></script>
<script defer>
/* 展开轻量索引（字段数组 → 对象），首屏只含最近 400 条 */
(function(){
  var F=window.DOCS_FIELDS||[],raw=window.DOCS_RAW||[];
  function expand(F,raw){
    var out=new Array(raw.length);
    for(var i=0;i<raw.length;i++){
      var a=raw[i],o={};
      for(var j=0;j<F.length;j++){ if(a[j]!==null&&a[j]!==undefined) o[F[j]]=a[j]; }
      out[i]=o;
    }
    return out;
  }
  window.__expandDocs=expand;
  window.DOCS=expand(F,raw);
  window.__headCount=window.DOCS.length;
})();
</script>
<script defer src="data/docs-lite.js?v=20261214a" onload="window.__fullReady&&window.__fullReady()"></script>'''
s = s[:old.start()] + new + s[old.end():]

# 2) 注入全量合并与统计修正（放在 bootWithData 前）
anchor = 'var _bootTries=0,_statsTried=false;'
assert anchor in s
inject = r'''/* ===== 全量索引合并：首屏 400 条先渲染，其余后台补齐 ===== */
window.__fullReady=function(){
  try{
    var raw=window.DOCS_RAW||[],F=window.DOCS_FIELDS||[];
    if(!raw.length)return;
    var full=window.__expandDocs(F,raw);
    var seen={},out=[];
    for(var i=0;i<full.length;i++){var d=full[i];if(!d||!d.pdf)continue;if(seen[d.pdf])continue;seen[d.pdf]=1;out.push(d);}
    window.DOCS=out;
    try{prepDocIndex();prepCounts();}catch(e){}
    try{renderHome();}catch(e){console.error('render after full:',e);}
    try{fixStatNumbers();}catch(e){}
    window.__fullLoaded=true;
    if(window.__pendingSearch){var q=window.__pendingSearch;window.__pendingSearch=null;try{doSearch(q);}catch(e){}}
  }catch(e){console.error('full merge error:',e);}
};
function fixStatNumbers(){
  fetch('/data/quick-stats.json',{cache:'force-cache'}).then(function(r){return r.ok?r.json():null;}).then(function(j){
    if(!j)return;
    var a=document.getElementById('h-doc'),b=document.getElementById('h-brand');
    if(a&&j.total)a.textContent=j.total.toLocaleString();
    if(b&&j.brands)b.textContent=j.brands;
    var st=document.getElementById('statDocs');if(st&&j.total)st.textContent=j.total.toLocaleString();
  }).catch(function(){});
}
var _bootTries=0,_statsTried=false;'''
s = s.replace(anchor, inject, 1)

# 3) 首屏不等全量：bootWithData 允许 head 数据直接启动
s = s.replace(
    "if((typeof DOCS==='undefined' || !DOCS.length) && _bootTries++<80){ return setTimeout(bootWithData,200); }",
    "if((typeof DOCS==='undefined' || !DOCS.length) && _bootTries++<80){ return setTimeout(bootWithData,200); }\n  setTimeout(fixStatNumbers,800);",
    1)

open(p, 'w', encoding='utf-8').write(s)
print('patched index', 'docs-head.js' in s, 'docs-lite.js' in s)