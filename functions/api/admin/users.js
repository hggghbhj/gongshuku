// 运营后台：用户量概览（D1 users / sessions）。仅管理员 Basic Auth 可读。
const JSON_HEADERS = {
  'Content-Type': 'application/json;charset=utf-8',
  'Cache-Control': 'no-store',
  'X-Robots-Tag': 'noindex'
};
function out(obj, status = 200) {
  return new Response(JSON.stringify(obj), { status, headers: JSON_HEADERS });
}
function same(a, b) {
  a = String(a || ''); b = String(b || '');
  if (a.length !== b.length) return false;
  let r = 0;
  for (let i = 0; i < a.length; i++) r |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return r === 0;
}
function isAdmin(request, env) {
  const pass = env.ADMIN_PASS || '';
  if (!pass) return false;
  const h = request.headers.get('Authorization') || '';
  if (!/^Basic\s+/i.test(h)) return false;
  try {
    const raw = atob(h.replace(/^Basic\s+/i, '').trim());
    const i = raw.indexOf(':');
    if (i < 0) return false;
    return same(raw.slice(0, i), env.ADMIN_USER || 'admin') && same(raw.slice(i + 1), pass);
  } catch (e) { return false; }
}
function cstDayStr(offsetDays = 0) {
  return new Date(Date.now() + 8 * 3600e3 - offsetDays * 86400e3).toISOString().slice(0, 10);
}
function cstDayStart(offsetDays = 0) {
  const now = Date.now() + 8 * 3600e3;
  const d = new Date(now);
  const startUtc = Date.UTC(d.getUTCFullYear(), d.getUTCMonth(), d.getUTCDate()) - 8 * 3600e3;
  return new Date(startUtc - offsetDays * 86400e3).toISOString();
}
export async function onRequestGet({ request, env }) {
  if (!isAdmin(request, env)) {
    return new Response('Unauthorized', { status: 401, headers: { 'WWW-Authenticate': 'Basic realm="gongshuku-admin", charset="UTF-8"', 'Cache-Control': 'no-store' } });
  }
  const db = env.DB;
  if (!db) return out({ ok: false, error: 'no_db' }, 500);
  try {
    const nowIso = new Date().toISOString();
    const dayStart = cstDayStart(0);
    const weekStart = cstDayStart(7);
    const [total, today, week, active7, sessions] = await Promise.all([
      db.prepare('SELECT COUNT(*) AS c FROM users').first(),
      db.prepare('SELECT COUNT(*) AS c FROM users WHERE created_at >= ?1').bind(dayStart).first(),
      db.prepare('SELECT COUNT(*) AS c FROM users WHERE created_at >= ?1').bind(weekStart).first(),
      db.prepare('SELECT COUNT(*) AS c FROM users WHERE last_login >= ?1').bind(weekStart).first(),
      db.prepare('SELECT COUNT(*) AS c FROM sessions WHERE expires_at > ?1').bind(nowIso).first()
    ]);
    let visit = { today_uv: 0, today_pv: 0, week_uv: 0, total_uv: 0, series: [] };
    try {
      const day = cstDayStr(0);
      const weekDay = cstDayStr(7);
      const [tuv, tpv, wuv, auv] = await Promise.all([
        db.prepare('SELECT COUNT(*) AS c FROM visits WHERE day = ?1').bind(day).first(),
        db.prepare('SELECT COALESCE(SUM(pv),0) AS c FROM visits WHERE day = ?1').bind(day).first(),
        db.prepare('SELECT COUNT(DISTINCT vid) AS c FROM visits WHERE day >= ?1').bind(weekDay).first(),
        db.prepare('SELECT COUNT(DISTINCT vid) AS c FROM visits').first()
      ]);
      const vr = await db.prepare('SELECT day, COUNT(*) AS uv, COALESCE(SUM(pv),0) AS pv FROM visits WHERE day >= ?1 GROUP BY day ORDER BY day').bind(cstDayStr(13)).all();
      visit = { today_uv: tuv ? tuv.c : 0, today_pv: tpv ? tpv.c : 0, week_uv: wuv ? wuv.c : 0, total_uv: auv ? auv.c : 0, series: vr.results || [] };
    } catch (e) { /* 首次尚无 visits 表 */ }
    const recent = await db.prepare('SELECT username, created_at, last_login FROM users ORDER BY id DESC LIMIT 8').all();
    const rows = await db.prepare('SELECT created_at FROM users WHERE created_at >= ?1').bind(cstDayStart(13)).all();
    const buckets = {};
    for (let i = 13; i >= 0; i--) buckets[cstDayStr(i)] = 0;
    (rows.results || []).forEach(r => {
      const cst = new Date(new Date(r.created_at).getTime() + 8 * 3600e3).toISOString().slice(0, 10);
      if (buckets[cst] !== undefined) buckets[cst]++;
    });
    return out({
      ok: true,
      total: total ? total.c : 0,
      today: today ? today.c : 0,
      week: week ? week.c : 0,
      active7: active7 ? active7.c : 0,
      sessions: sessions ? sessions.c : 0,
      series: Object.keys(buckets).sort().map(d => ({ d, c: buckets[d] })),
      visit,
      recent_users: (recent.results || []).map(u => ({ username: u.username, created_at: u.created_at, last_login: u.last_login })),
      updated: nowIso
    });
  } catch (e) {
    return out({ ok: false, error: String(e && e.message || e) }, 500);
  }
}