p = 'dist/index.html'
s = open(p, encoding='utf-8').read()

# 搜索时若全量未到，先触发加载并提示
old = "    S.q=el.value.trim();\n"
assert old in s
new = """    S.q=el.value.trim();
    if(S.q && !window.__fullLoaded){
      window.__pendingSearch=S.q;
      if(window.__loadFull)window.__loadFull();
      try{
        var btns=document.querySelectorAll('.search-btn');
        window.__pendBtns=btns;
        btns.forEach(function(b){if(!b.dataset.t)b.dataset.t=b.textContent;b.textContent='加载中…';b.disabled=true;});
      }catch(e){}
    }
"""
s = s.replace(old, new, 1)

# 全量就绪后恢复按钮文案
old2 = """    window.__fullLoaded=true;
    if(window.__pendingSearch){"""
assert old2 in s
new2 = """    window.__fullLoaded=true;
    try{
      if(window.__pendBtns){window.__pendBtns.forEach(function(b){if(b.dataset.t)b.textContent=b.dataset.t;b.disabled=false;});window.__pendBtns=null;}
    }catch(e){}
    if(window.__pendingSearch){"""
s = s.replace(old2, new2, 1)

# 搜索框聚焦时提前加载
old3 = "function quickSearch(term){"
assert old3 in s
new3 = """function __warmIndex(){
  if(window.__fullLoaded||window.__fullLoading)return;
  if(window.__loadFull)window.__loadFull();
}
function quickSearch(term){"""
s = s.replace(old3, new3, 1)

s = s.replace('id="qhome"', 'id="qhome" onfocus="__warmIndex()"', 1)
s = s.replace('id="qtop"', 'id="qtop" onfocus="__warmIndex()"', 1)

open(p, 'w', encoding='utf-8').write(s)
print('ok', s.count('__warmIndex()'))