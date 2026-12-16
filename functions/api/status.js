// 静态站状态接口：首页 ping() 每 15 秒探测一次，返回真实统计，避免长期 404。
export async function onRequestGet({ request }){
  const origin = new URL(request.url).origin;
  let st = {};
  try{
    const r = await fetch(origin + '/data/stats.json?cb=' + Math.floor(Date.now()/30000), { cf: { cacheTtl: 0, cacheEverything: false } });
    if(r.ok) st = await r.json();
  }catch(e){}
  let site = {};
  try{
    const sr = await fetch(origin + '/data/site_stats.json?cb=' + Math.floor(Date.now()/30000), { cf: { cacheTtl: 0, cacheEverything: false } });
    if(sr.ok) site = await sr.json();
  }catch(e){}
  const body = {
    service: 'gongshuku',
    ok: true,
    total: Number(site.total || st.total_all || st.total || 0),
    total_preview: Number(site.total_preview || st.total || 0),
    auto_crawl: Number(st.total || 0),
    last_run: st.last_run || '',
    last_new: Number(st.last_new || 0),
    last_added: Number(st.last_new || 0),
    link_broken: Number(site.broken_urls || 0),
    link_need_login: Number(site.need_login || 0),
    link_restricted: Number(site.restricted || 0),
    updating: false
  };
  return new Response(JSON.stringify(body), {
    headers: { 'Content-Type':'application/json;charset=utf-8', 'Cache-Control':'no-store', 'Access-Control-Allow-Origin':'*' }
  });
}
