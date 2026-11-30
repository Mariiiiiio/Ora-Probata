// What each page shows: headings, tables, charts, buttons and visible text size, plus the time until its content is in
// (skeletons gone). Run through the Playwright MCP tool (browser_run_code_unsafe with this file) against the running server.
async (page) => {
  const base = "http://127.0.0.1:8811/?inv=" + Date.now();
  const views = ["market", "signals", "ticker/MU", "journal", "fund", "paper", "bots", "radar", "backtest", "optimize", "portfolio"];
  const out = [];
  await page.setViewportSize({ width: 1360, height: 900 });
  await page.goto(base + "#market");
  await page.waitForTimeout(1500);
  for (const v of views) {
    const id = "v-" + v.split("/")[0];
    const t0 = Date.now();
    await page.evaluate(h => { location.hash = h; }, "#" + v);
    let ready = false;
    for (let i = 0; i < 120 && !ready; i++) {
      await page.waitForTimeout(250);
      ready = await page.evaluate(id => {
        const el = document.getElementById(id);
        return !!el && el.classList.contains("on") && el.innerText.trim().length > 40 && !el.querySelector(".skel");
      }, id);
    }
    const info = await page.evaluate(id => {
      const el = document.getElementById(id);
      const txt = s => s.textContent.replace(/\s+/g, " ").trim().slice(0, 60);
      return {
        heads: [...el.querySelectorAll("h1, h2, h3")].map(txt).filter(Boolean),
        tables: el.querySelectorAll("table").length,
        charts: el.querySelectorAll("canvas, .chart").length,
        buttons: el.querySelectorAll("button").length,
        chars: el.innerText.length,
      };
    }, id);
    out.push({ view: v, ms: Date.now() - t0, ready, ...info });
  }
  return out;
}
