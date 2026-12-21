// 步科（Kinco）官网下载链接被 WAF 拦截自动请求（403 / challenge），直链不可长期保存。
// 服务端调用官网公开的 getSignedUrl 接口换取短时签名地址，再 302 交给浏览器打开；
// 真实浏览器会自动完成官网的 JS challenge 并显示官方 PDF。
const API = 'https://www.kinco.cn/api/getSignedUrl?objectPath=';
const UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36';
const CORS = {
  'Access-Control-Allow-Origin': '*',
  'Access-Control-Allow-Methods': 'GET,HEAD,OPTIONS',
  'Cache-Control': 'no-store'
};
export async function onRequestOptions(){
  return new Response(null, { status: 204, headers: CORS });
}
function validPath(p){
  return p && p.startsWith('/Download/') && !/\.\./.test(p) && !/[\0\r\n]/.test(p) && /\.pdf$/i.test(p.split('?')[0]);
}
export async function onRequestGet({ request }){
  const u = new URL(request.url);
  let p = u.searchParams.get('p') || '';
  if(/^https:\/\/cdownload\.kinco\.cn\//i.test(p)){
    try{ const pu = new URL(p); p = pu.pathname + pu.search; }catch(e){}
  }
  if(!validPath(p)) return new Response('bad path', { status: 400, headers: CORS });
  try{
    let r = null;
    for(let i = 0; i < 3; i++){
      try{
        r = await fetch(API + encodeURIComponent(p), {
          headers: { 'User-Agent': UA, 'Accept': 'application/json,text/plain,*/*', 'Referer': 'https://www.kinco.cn/' },
          cf: { cacheTtl: 0, cacheEverything: false }
        });
        if(r.ok) break;
        try{ await r.arrayBuffer(); }catch(e){}
      }catch(e){ r = null; }
      await new Promise(res => setTimeout(res, 500));
    }
    if(!r || !r.ok) return new Response('kinco api ' + (r ? r.status : 'error'), { status: 502, headers: CORS });
    const j = await r.json();
    const d = j && (j.data || j.result || j);
    const signed = (d && (d.signedUrl || d.signed_url || d.url || '')) || '';
    let target = '';
    try{ target = new URL(signed, 'https://download.kinco.cn/').href; }catch(e){}
    if(!target.startsWith('https://download.kinco.cn/')){
      return new Response('no signed url', { status: 502, headers: CORS });
    }
    return new Response(null, { status: 302, headers: { ...CORS, 'Location': target } });
  }catch(e){
    return new Response('kinco upstream error', { status: 502, headers: CORS });
  }
}
export async function onRequestHead(ctx){
  const r = await onRequestGet(ctx);
  return new Response(null, { status: r.status, headers: r.headers });
}
