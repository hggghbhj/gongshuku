// 访问心跳：前端打开页面时静默调用，用于保活并触发服务端按需节流。
export async function onRequestGet() {
  return new Response(JSON.stringify({ ok: true, t: Date.now() }), {
    headers: {
      'Content-Type': 'application/json;charset=utf-8',
      'Cache-Control': 'no-store',
      'Access-Control-Allow-Origin': '*'
    }
  });
}
