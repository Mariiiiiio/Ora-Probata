// Five everyday tasks timed from a fresh home page: clicks needed and milliseconds until the answer is on screen.
// The same file runs before and after the page reorganization; it picks each task's path by the navigation it finds.
// Run with the Playwright MCP tool (browser_run_code_unsafe, filename research/page_tasks.js) against the running server.
async (page) => {
  const base = "http://127.0.0.1:8811/?tasks=" + Date.now();
  const nav = v => `.nav-btn[data-view="${v}"]`;
  const TASKS = [
    { name: "今天開倉的計畫和停損", paths: {
      after: [{ steps: [], target: { sel: "#mk-plans", text: "止損" } }],
      before: [{ steps: [nav("radar"), '[data-rtab="plans"]'], target: { sel: "#v-radar", text: "止損" } }] } },
    { name: "昨天的復盤", paths: {
      after: [{ steps: [nav("review")], target: { sel: "#dr-day", text: "復盤" } }],
      before: [{ steps: [nav("radar"), '[data-rtab="alerts"]'], target: { sel: "#v-radar", text: "每日摘要" } }] } },
    { name: "各策略勝率（實戰對研究）", paths: {
      after: [{ steps: [nav("review")], target: { sel: "#v-review table.cmp", text: "勝率" } }],
      before: [{ steps: [nav("radar"), '[data-rtab="plans"]'], target: { sel: "#v-radar", text: "實戰成績 vs 研究" } }] } },
    { name: "三個模擬帳戶的淨值", paths: {
      after: [{ steps: [nav("sim")], target: { sel: "#sim-head", text: "3 個機器人" } },  // each card's numbers, not just its label
              { steps: [], target: { sel: "#sim-head", text: "對照" } }, { steps: [], target: { sel: "#sim-head", text: "BTC" } }],
      before: [{ steps: [nav("fund")], target: { sel: "#v-fund", text: "淨值走勢" } },
               { steps: [nav("paper")], target: { sel: "#v-paper", text: "淨值走勢" } },
               { steps: [nav("bots")], target: { sel: "#v-bots", text: "模擬實測" } }] } },
    { name: "MU 的成長股報告", paths: {
      after: [{ steps: [nav("ticker"), '.tk-tabs button[data-v="fund"]', "#gr-wrap button[data-report]"], target: { sel: ".gr-report", text: "成長股" } }],
      before: [{ steps: [nav("ticker"), '.tk-tabs button[data-v="fund"]', "#gr-wrap button[data-report]"], target: { sel: ".gr-report", text: "成長股" } }] } },
  ];
  const seen = async (sel, text) => page.evaluate(([s, t]) => {
    const el = document.querySelector(s);
    return !!el && el.offsetParent !== null && el.innerText.includes(t);
  }, [sel, text]);
  const waitFor = async (sel, text, ms = 40000) => {
    const t0 = Date.now();
    while (Date.now() - t0 < ms) {
      if (await seen(sel, text)) return true;
      await page.waitForTimeout(100);
    }
    return false;
  };
  const out = [];
  await page.setViewportSize({ width: 1360, height: 900 });
  await page.goto(base + "#market");
  await page.waitForTimeout(3000);
  const variant = await page.$(nav("review")) ? "after" : "before";
  for (const run of [1, 2]) {
    for (const task of TASKS) {
      await page.goto(base + run + "#market");
      await page.waitForTimeout(1500);
      let clicks = 0, ok = true;
      const t0 = Date.now();
      for (const part of task.paths[variant]) {
        for (const s of part.steps) {
          const el = await page.waitForSelector(s, { state: "visible", timeout: 30000 }).catch(() => null);
          if (!el) { ok = false; break; }
          await el.click();
          clicks += 1;
        }
        ok = ok && await waitFor(part.target.sel, part.target.text);
        if (!ok) break;
      }
      out.push({ variant, run, task: task.name, clicks, ms: Date.now() - t0, ok });
    }
  }
  return out;
}
