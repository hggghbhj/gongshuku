// 站内实时搜索占位：静态站没有外部实时库，返回空 live 列表，避免首页每次搜索都 404。
// 若配置了外部 API_BASE（自建服务），前端不会请求这里。
export async function onRequestGet() {
  return new Response(JSON.stringify({ ok: true, live: [], note: 'static-site' }), {
    headers: {
      'Content-Type': 'application/json; charset=utf-8',
      'Cache-Control': 'public, max-age=60',
      'Access-Control-Allow-Origin': '*'
    }
  });
}