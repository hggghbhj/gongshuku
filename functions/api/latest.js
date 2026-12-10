// 云端增量接口：返回采集元信息。
// 当前所有说明书已静态打包进 data/docs-*.js，实时增量留空，避免前端多拉一份数据。
export async function onRequestGet({ request }) {
  const origin = new URL(request.url).origin;
  let meta = { lastRun: '', totalExtra: 0, total: 0, lastNew: 0 };
  try {
    const resp = await fetch(origin + '/data/stats.json', { cf: { cacheTtl: 60 } });
    if (resp.ok) {
      const st = await resp.json();
      meta = {
        lastRun: st.last_run || '',
        lastNew: st.last_new || 0,
        total: st.total || 0,
        totalExtra: 0
      };
    }
  } catch (e) {
    // 统计文件不可用时返回空 meta，前端会静默跳过
  }
  return new Response(JSON.stringify({ ok: true, docs: [], meta }), {
    headers: {
      'Content-Type': 'application/json;charset=utf-8',
      'Cache-Control': 'no-store',
      'Access-Control-Allow-Origin': '*'
    }
  });
}
