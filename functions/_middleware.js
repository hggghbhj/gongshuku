// 手机浏览器（vivo/夸克/微信等）不内嵌 PDF，统一在边缘把阅读器切到 Canvas 版，
// 避免旧缓存里的 reader.html 仍走 iframe 触发下载。
export async function onRequest(context) {
  const url = new URL(context.request.url);
  if (url.pathname === '/reader' || url.pathname === '/reader.html') {
    const ua = context.request.headers.get('user-agent') || '';
    const mobile = /Android|iPhone|iPad|iPod|Mobile|Quark|VivoBrowser|MicroMessenger|UCBrowser|MiuiBrowser|HuaweiBrowser/i.test(ua);
    const force = url.searchParams.get('mobile') === '1';
    const desktop = url.searchParams.get('desktop') === '1';
    if ((mobile || force) && !desktop) {
      const dest = new URL('/mreader', url);
      dest.search = url.search;
      return new Response(null, {
        status: 302,
        headers: { Location: dest.toString(), 'Cache-Control': 'no-store', Vary: 'User-Agent' }
      });
    }
  }
  return context.next();
}
