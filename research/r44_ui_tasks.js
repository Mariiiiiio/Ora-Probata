(async () => {
  const nav = v => `.nav-btn[data-view="${v}"]`;
  const narrow = innerWidth <= 1180, fundTab = [nav("ticker"), '.tk-tabs button[data-v="fund"]'];
  const TASKS = [  // the same tasks before and after the 2026-11-10 change; a path follows the page it finds
    ["總覽：今天的計畫", [], "#v-market", "止損"],
    ["股票清單看到表格", [nav("stocks")], "#v-stocks table", ""],
    ["個股分析看到線圖", [nav("ticker")], "#v-ticker canvas, #v-ticker svg", ""],
    ["個股最新消息", fundTab, document.querySelector('.nav-btn[data-view="events"]') ? "#tk-news" : "#fund-main", "最新消息"],
    ["個股聊天輸入框可用", narrow && document.querySelector('.nav-btn[data-view="events"]') ? [...fundTab, "#chat-fab"] : fundTab, "#chat-in", ""],
    ["今天有沒有嚴重事件（總覽）", [], "#mk-events", "公司事件"],
    ["全部事件", [nav("events")], "#v-events", "公司事件"],
    ["股票清單的最近事件欄", [nav("stocks")], "#v-stocks table", "最近事件"],
  ];
  const sleep = ms => new Promise(r => setTimeout(r, ms));
  const out = [];
  for (const [name, steps, sel, text] of TASKS) {
    document.querySelector(nav("market")).click();
    await sleep(400);
    const t0 = performance.now();
    let ok = true;
    for (const s of steps) {
      let el, w = 0;
      while (!(el = document.querySelector(s)) && w++ < 300) await sleep(50);
      if (!el) { ok = false; break; }
      el.click();
    }
    let el = null, w = 0;
    while (ok && w++ < 600) {
      el = [...document.querySelectorAll(sel)].find(e => e.offsetParent !== null && e.innerText.includes(text) || (!text && e.getBoundingClientRect().height > 0));
      if (el) break;
      await sleep(50);
    }
    const ms = Math.round(performance.now() - t0);
    let screens = null;
    if (el) {
      const target = text ? [...el.querySelectorAll("h2,h3,h4,th,p")].find(e => e.innerText.includes(text)) || el : el;
      const sc = document.querySelector("main") || document.scrollingElement;
      const fixed = !!target.closest("#chat-wrap.open");  // the phone's chat overlay covers the screen: no scrolling to reach it
      screens = +((target.getBoundingClientRect().top + (fixed ? 0 : sc.scrollTop || window.scrollY)) / window.innerHeight).toFixed(1);
      document.querySelector("#chat-wrap.open")?.classList.remove("open");
    }
    out.push({ task: name, clicks: steps.length, ms, ok: !!el, screens_down: screens });
  }
  return JSON.stringify({ w: innerWidth, h: innerHeight, out });
})()
