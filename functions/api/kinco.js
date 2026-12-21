// 步科（Kinco）官网下载 WAF 需要浏览器来源，且直链会 403。
// 这里服务端向步科官网公开接口换取短时签名地址，再 302 跳转给浏览器打开官方 PDF。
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
export async function onRequestGet({ request }){
  const u = new URL(request.url);
  const p = u.searchParams.get('p') || '';
  // 仅允许步科官网下载目录内的 PDF，防止成为任意地址代理。
  if(!p.startsWith('/Download/') || /\.\./.test(p) || /[\0\r\n]/.test(p) || !/\.pdf$/i.test(p.split('?')[0])){
    return new Response('bad path', { status: 400, headers: CORS });
  }
  try{
    const r = await fetch(API + encodeURIComponent(p), {
      headers: { 'User-Agent': UA, 'Accept': 'application/json,text/plain,*/*', 'Referer': 'https://www.kinco.cn/' },
      cf: { cacheTtl: 0, cacheEverything: false }
    });
    if(!r.ok) return new Response('kinco api ' + r.status, { status: 502, headers: CORS });
    const j = await r.json();
    const d = j && (j.data || j.result || j);
    const signed = d && (d.signedUrl || d.signed_url || d.url || '');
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
