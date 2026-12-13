export default {
  async scheduled(event, env) {
    const repo = env.REPO || "hggghbhj/gongshuku";
    const headers = {
      Authorization: `Bearer ${env.GH_TOKEN}`,
      Accept: "application/vnd.github+json",
      "User-Agent": "gsk-cron",
      "Content-Type": "application/json",
    };

    let stats;
    try {
      const r = await fetch(
        `https://gongshuku.pages.dev/data/stats.json?ts=${Date.now()}`,
        { headers: { "User-Agent": "gsk-cron" } }
      );
      if (!r.ok) throw new Error(`stats HTTP ${r.status}`);
      stats = await r.json();
    } catch (e) {
      console.log("stats failed", String(e));
      return;
    }

    const last = Date.parse(
      String(stats.last_run || "").replace(" ", "T") + "+08:00"
    );
    const thresholdHours = Number(env.THRESHOLD_HOURS || 2.5);
    if (
      Number.isFinite(last) &&
      Date.now() - last < thresholdHours * 3600 * 1000
    ) {
      console.log("fresh, skip");
      return;
    }

    const runsRes = await fetch(
      `https://api.github.com/repos/${repo}/actions/workflows/auto-crawl.yml/runs?per_page=20`,
      { headers }
    );
    if (!runsRes.ok) {
      console.log("runs HTTP", runsRes.status);
      return;
    }

    const { workflow_runs = [] } = await runsRes.json();
    const active = workflow_runs.some((r) =>
      ["in_progress", "queued", "requested", "waiting", "pending"].includes(r.status)
    );
    if (active) {
      console.log("active, skip");
      return;
    }

    const res = await fetch(
      `https://api.github.com/repos/${repo}/actions/workflows/auto-crawl.yml/dispatches`,
      {
        method: "POST",
        headers,
        body: JSON.stringify({ ref: "main" }),
      }
    );

    console.log("dispatch", res.status);
  },
};
