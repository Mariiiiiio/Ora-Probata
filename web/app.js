"use strict";
/* Ora Probata front end. Vanilla JS + ECharts: one state object, one render function per view. */

/* ================================================================ utils */
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const css = n => getComputedStyle(document.documentElement).getPropertyValue(n).trim();
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const isNum = x => typeof x === "number" && Number.isFinite(x);
const fx = (x, d = 2) => isNum(x) ? x.toLocaleString("en-US", { minimumFractionDigits: d, maximumFractionDigits: d }) : "-";
const pct = (x, d = 1, signed = false) => { if (!isNum(x)) return "-"; const v = +(x * 100).toFixed(d) || 0; return (signed && v > 0 ? "+" : "") + v.toFixed(d) + "%"; };  // no "-0.0%"
const cls = x => !isNum(x) ? "" : x > 0 ? "up" : x < 0 ? "down" : "";
const cur = c => (c === "TWD" ? "NT$" : "$");
const money = (x, c = "USD", d = 0) => isNum(x) ? (x < 0 ? "-" : "") + cur(c) + fx(Math.abs(x), d) : "-";
const smoney = (x, c = "USD", d = 0) => isNum(x) ? (x > 0 ? "+" : x < 0 ? "-" : "") + cur(c) + fx(Math.abs(x), d) : "-";
const compact = new Intl.NumberFormat("en-US", { notation: "compact", maximumFractionDigits: 1 });
const today = () => new Date().toLocaleDateString("en-CA");
const debounce = (f, ms) => { let h; return (...a) => { clearTimeout(h); h = setTimeout(() => f(...a), ms); }; };
const TICKER_RE = /^[A-Z0-9^][A-Z0-9.\-=^]{0,15}$/;
const store = {
  get(k, d) { try { const v = localStorage.getItem(k); return v == null ? d : JSON.parse(v); } catch { return d; } },
  set(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch { /* private mode: preference just isn't kept */ } },
};

async function api(path, body, method) {
  const opt = { method: method || (body === undefined ? "GET" : "POST") };
  if (body !== undefined) { opt.headers = { "content-type": "application/json" }; opt.body = JSON.stringify(body); }
  const r = await fetch(path, opt);
  const j = await r.json().catch(() => ({}));
  if (!r.ok) {
    const d = j.detail;
    throw new Error(Array.isArray(d) ? d.map(x => String(x.msg || "").replace(/^Value error, /, "")).join("；") : d || `伺服器錯誤 ${r.status}`);
  }
  return j;
}
const errBox = e => `<div class="err" role="alert"><i class="ph ph-warning-circle"></i><span>${esc(e.message || e)}</span><button class="btn ghost sm" data-retry>重試</button></div>`;
const skel = (...hs) => hs.map(h => `<div class="skel" style="height:${h}px;margin-bottom:16px"></div>`).join("");

function toast(msg, icon = "ph-check-circle", ms = 3600) {
  const el = document.createElement("div");
  el.className = "toast";
  el.innerHTML = `<i class="ph ${icon}"></i><span>${esc(msg)}</span>`;
  $("#toasts").append(el);
  setTimeout(() => el.remove(), ms);
}

function spark(v, color, w = 96, h = 26, lines = []) {
  const xs = (v || []).filter(isNum);
  if (xs.length < 2) return "";
  const all = xs.concat(lines.map(l => l.y).filter(isNum));
  const lo = Math.min(...all), hi = Math.max(...all);
  const sy = y => (h - 2 - (y - lo) / ((hi - lo) || 1) * (h - 4)).toFixed(1);
  const pts = xs.map((y, i) => `${(i / (xs.length - 1) * w).toFixed(1)},${sy(y)}`).join(" ");
  const ls = lines.filter(l => isNum(l.y)).map(l =>
    `<line x1="0" x2="${w}" y1="${sy(l.y)}" y2="${sy(l.y)}" style="stroke:${l.c}" stroke-width="1" stroke-dasharray="3 3" vector-effect="non-scaling-stroke"/>`).join("");
  return `<svg class="spark" viewBox="0 0 ${w} ${h}" width="${w}" height="${h}" preserveAspectRatio="none" aria-hidden="true">${ls}<polyline points="${pts}" fill="none" style="stroke:${color}" stroke-width="1.5" stroke-linejoin="round" vector-effect="non-scaling-stroke"/></svg>`;
}

const NAMES = new Map();
const nameOf = t => NAMES.get(t) || "";
const learn = list => (list || []).forEach(x => x && x.t && x.name && NAMES.set(x.t, x.name));

/* ================================================================ state */
const S = {
  view: "market", settings: null, market: null, stocks: null, stockSort: { k: "rs", dir: -1 }, daily: null, dayRec: null, dayPick: null, tk: null,
  ticker: store.get("ticker", "NVDA"), period: store.get("period", "1y"), loaded: {}, simTab: store.get("simTab", "fund"),
  rrgSet: "sectors", perfKey: "1m", mkOn: null,
  tkTab: store.get("tkTab", "tech"), fin: {}, chatRun: {},
  events: null, evDays: store.get("evDays", 30), evF: "all",
};

/* ================================================================ charts */
const charts = new Map();
function chart(el, build) {
  if (!el) return null;
  for (const [k, c] of charts) if (!k.isConnected) { c.dispose(); charts.delete(k); }
  charts.get(el)?.dispose();
  const c = echarts.init(el, null, { renderer: "canvas" });
  c.setOption({ animationDuration: 400, textStyle: { fontFamily: "Geist, 'PingFang TC', sans-serif" }, ...build(theme()) });
  c._build = build;
  charts.set(el, c);
  return c;
}
function theme() {
  return {
    text: css("--text"), text2: css("--text-2"), muted: css("--muted"), line: css("--line"), line2: css("--line-2"),
    surface: css("--surface"), accent: css("--accent"), up: css("--up"), down: css("--down"), warn: css("--warn"),
    s: [css("--s1"), css("--s2"), css("--s3"), css("--s4")], neg: css("--div-neg"), mid: css("--div-mid"), pos: css("--div-pos"),
  };
}
const rerender = () => { for (const [el, c] of charts) if (el.isConnected) chart(el, c._build); };
const axis = t => ({ axisLine: { lineStyle: { color: t.line2 } }, axisTick: { show: false }, axisLabel: { color: t.muted, fontSize: 11 }, splitLine: { lineStyle: { color: t.line } } });
const tip = (t, extra = {}) => ({ trigger: "axis", backgroundColor: t.surface, borderColor: t.line2, textStyle: { color: t.text, fontSize: 12 }, axisPointer: { type: "cross", lineStyle: { color: t.muted }, crossStyle: { color: t.muted }, label: { backgroundColor: t.text2 } }, ...extra });
const itemTip = t => ({ trigger: "item", backgroundColor: t.surface, borderColor: t.line2, textStyle: { color: t.text, fontSize: 12 } });
const legend = (t, extra = {}) => ({ type: "scroll", top: 0, left: 0, right: 0, icon: "roundRect", itemWidth: 12, itemHeight: 3, textStyle: { color: t.text2, fontSize: 12 }, pageTextStyle: { color: t.muted }, ...extra });
const slider = (t, extra = {}) => ({ type: "slider", height: 22, bottom: 10, borderColor: t.line2, fillerColor: t.accent + "22", moveHandleSize: 0,
  handleStyle: { color: t.surface, borderColor: t.muted }, textStyle: { color: t.muted, fontSize: 10 }, dataBackground: { lineStyle: { color: t.line2 }, areaStyle: { color: t.line } },
  selectedDataBackground: { lineStyle: { color: t.muted }, areaStyle: { color: t.line2 } }, ...extra });
const line = (name, data, color, extra = {}) => ({ name, type: "line", data, showSymbol: false, lineStyle: { width: 2, color }, itemStyle: { color }, ...extra });
window.addEventListener("resize", debounce(() => charts.forEach(c => c.resize()), 120));

function bindSeg(name, current, on, scope = document) {
  const seg = $(`.seg[data-name="${name}"]`, scope);
  if (!seg) return;
  const set = v => seg.querySelectorAll("button").forEach(b => b.setAttribute("aria-pressed", b.dataset.v === v));
  set(current);
  seg.onclick = e => { const b = e.target.closest("button"); if (!b) return; set(b.dataset.v); on(b.dataset.v); };
}
const compRow = (name, desc, v, reading) => `<div class="comp"><span class="name">${esc(name)}<small>${esc(desc)}</small></span>
  <div class="dbar" role="img" aria-label="${esc(name)} ${v}"><span style="${v >= 0 ? `left:50%;width:${v * 50}%;background:var(--up)` : `right:50%;width:${-v * 50}%;background:var(--down)`}"></span></div>
  <span class="rd num">${esc(reading)}</span></div>`;
const kpi = (k, v, sub = "", c = "") => `<div class="kpi"><div class="k">${k}</div><div class="v num ${c}">${v}${sub ? `<small>${sub}</small>` : ""}</div></div>`;

/* ================================================================ shell: theme, router, keys, clock */
const root = document.documentElement;
$("#themeBtn").onclick = () => {
  const dark = root.dataset.theme ? root.dataset.theme === "dark" : matchMedia("(prefers-color-scheme: dark)").matches;
  root.dataset.theme = dark ? "light" : "dark";
  store.set("theme", root.dataset.theme);
  rerender();
};
matchMedia("(prefers-color-scheme: dark)").addEventListener("change", rerender);

const VIEWS = ["market", "radar", "review", "stocks", "ticker", "sim", "events"];  // keys 1-6, in the order of a trading day
const ALIAS = { signals: "stocks", journal: "market", backtest: "market", optimize: "market", portfolio: "market", fund: "sim", paper: "sim", bots: "sim" };  // old addresses still open
const LOAD = { market: s => loadMarket(s), radar: s => loadRadar(s), review: s => loadDaily(s), stocks: s => loadStocks(s), ticker: s => loadTicker(S.ticker, s), sim: s => loadSim(s), events: s => loadEvents(s) };
function go(view, load = true) {
  if (Object.hasOwn(SIM_TABS, view) && view !== S.simTab) { S.simTab = view; store.set("simTab", view); if (S.loaded.sim) showSimTab(); }
  if (Object.hasOwn(ALIAS, view)) view = ALIAS[view];
  if (!VIEWS.includes(view)) view = "market";
  S.view = view;
  used("view", view);
  $$(".view").forEach(v => v.classList.toggle("on", v.id === "v-" + view));
  $$(".nav-btn[data-view]").forEach(b => b.dataset.view === view ? b.setAttribute("aria-current", "page") : b.removeAttribute("aria-current"));
  const hash = view === "ticker" ? `#ticker/${encodeURIComponent(S.ticker)}` : view === "sim" ? `#sim/${simId()}` : `#${view}`;
  if (location.hash !== hash) history.replaceState(null, "", hash);
  if (load && !S.loaded[view]) { S.loaded[view] = true; LOAD[view](); }
  requestAnimationFrame(() => charts.forEach(c => c.resize()));
}
function openTicker(t) {
  t = String(t || "").trim().toUpperCase();
  if (!TICKER_RE.test(t)) return toast("代號格式不正確", "ph-warning-circle");
  S.ticker = t;
  store.set("ticker", t);
  S.loaded.ticker = true;
  go("ticker", false);
  loadTicker(t);
}
$$(".nav-btn[data-view]").forEach(b => b.onclick = () => go(b.dataset.view));
window.addEventListener("hashchange", () => {
  const [v, arg] = location.hash.slice(1).split("/");
  if (v === "ticker" && arg && decodeURIComponent(arg).toUpperCase() !== S.ticker) openTicker(decodeURIComponent(arg));
  else go(v === "sim" && Object.hasOwn(SIM_TABS, arg) ? arg : v);
});

document.addEventListener("keydown", e => {
  if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") { e.preventDefault(); openPalette(); return; }
  const typing = /^(INPUT|TEXTAREA|SELECT)$/.test(document.activeElement?.tagName) || $("dialog[open]");
  if (typing || e.metaKey || e.ctrlKey || e.altKey) return;
  if (e.key === "/") { e.preventDefault(); openPalette(); }
  else if (/^[1-7]$/.test(e.key)) go(VIEWS[+e.key - 1]);
  else if (e.key.toLowerCase() === "r") go("radar");
});

document.addEventListener("click", e => {
  const close = e.target.closest("[data-close]");
  if (close) { close.closest("dialog")?.close(); return; }
  const el = e.target.closest("[data-open],[data-retry],[data-go],[data-chart],[data-file],[data-report]");
  if (!el) return;
  if (el.dataset.file) return openChatFile(el.dataset.file);
  if (el.dataset.report) return openReport(el.dataset.rt || S.tk?.t, el.dataset.report);
  if (el.dataset.chart) return openChart(el.dataset.chart, el.dataset.name || S.tk?.t);
  if (el.dataset.retry !== undefined) LOAD[S.view]();
  else if (el.dataset.go) go(el.dataset.go);
  else if (el.dataset.open) openTicker(el.dataset.open);
});

// US session shown in the viewer's local time. ponytail: exchange holidays not modelled.
function usSession() {
  const now = new Date();
  const et = new Date(now.toLocaleString("en-US", { timeZone: "America/New_York" }));
  const off = now - et;
  const day = et.getDay(), m = et.getHours() * 60 + et.getMinutes(), wk = day >= 1 && day <= 5;
  const at = (d, h, mi) => { const x = new Date(et); x.setDate(x.getDate() + d); x.setHours(h, mi, 0, 0); return new Date(x.getTime() + off); };
  const hm = d => d.toLocaleTimeString("zh-TW", { hour: "2-digit", minute: "2-digit", hour12: false });
  const left = d => { const mins = Math.max(0, (d - now) / 60000); return mins >= 60 ? `${Math.floor(mins / 60)} 小時 ${Math.round(mins % 60)} 分` : `${Math.round(mins)} 分`; };
  if (wk && m >= 570 && m < 960) return { live: true, html: `<b>美股交易中</b><span class="clock-extra">收盤倒數 ${left(at(0, 16, 0))}</span>` };
  if (wk && m >= 240 && m < 570) return { html: `<b>美股盤前</b><span class="clock-extra">本地 ${hm(at(0, 9, 30))} 開盤，還有 ${left(at(0, 9, 30))}</span>` };
  if (wk && m >= 960 && m < 1200) return { html: `<b>美股盤後</b><span class="clock-extra">今日已收盤</span>` };
  let add = wk && m < 570 ? 0 : 1;
  while ([0, 6].includes((day + add) % 7)) add++;
  const open = at(add, 9, 30);
  return { html: `<b>美股休市</b><span class="clock-extra">下次開盤 ${open.toLocaleString("zh-TW", { weekday: "short", hour: "2-digit", minute: "2-digit", hour12: false })}（${left(open)}後）</span>` };
}
function tickClock() {
  const s = usSession();
  $("#clock").innerHTML = (s.live ? '<span class="live" aria-hidden="true"></span>' : "") + s.html;
}
const setFresh = text => { $("#fresh").textContent = text; };

let autoTimer = null;
function setAuto(on) {
  store.set("auto", on);
  $("#autoBtn").setAttribute("aria-pressed", on);
  clearInterval(autoTimer);
  if (on) autoTimer = setInterval(() => { if (!document.hidden && ["market", "review", "stocks", "ticker", "sim"].includes(S.view)) LOAD[S.view](true); }, 5 * 60 * 1000);
}
$("#autoBtn").onclick = () => { const on = $("#autoBtn").getAttribute("aria-pressed") !== "true"; setAuto(on); toast(on ? "已開啟自動更新：每 5 分鐘刷新目前頁面" : "已關閉自動更新", "ph-timer"); };
$("#refreshBtn").onclick = async () => {
  const b = $("#refreshBtn");
  b.classList.add("spin"); b.disabled = true;
  try {
    await api("/api/refresh", {});
    S.loaded = { [S.view]: true };
    toast("已清除快取，正在重新抓取最新行情", "ph-arrows-clockwise");
    await LOAD[S.view]();
  } catch (e) { toast(e.message, "ph-warning-circle"); }
  finally { b.classList.remove("spin"); b.disabled = false; }
};
$("#settingsBtn").onclick = () => openSettings();
$("#openPal").onclick = () => openPalette();

/* ================================================================ market */
async function loadMarket(silent = false) {
  const out = $("#v-market");
  if (!silent || !S.market) out.innerHTML = skel(64, 420, 120, 260, 400);
  try { S.market = await api("/api/market"); }
  catch (e) { out.innerHTML = errBox(e); return; }
  learn(S.market.board.flatMap(g => g.items));
  renderMarket(); mkEvents();
  setFresh(`資料日期 ${S.market.asof}，${S.market.generated.slice(11, 16)} 更新`);
  try { S.daily = await api("/api/review"); } catch { /* the box says it is waiting; the radar part still shows */ }
  renderFocus();
}

async function mkPlans(tries = 6) {  // the radar's open plans, compact, on the landing page
  const box = $("#mk-plans");
  if (!box) return;
  if (!S.radar?.snap?.plans || !S.radar.snap.levels) { try { S.radar = await api("/api/radar"); renderFocus(); } catch { /* retried below */ } }
  const pl = S.radar?.snap?.plans, open = pl?.open || [], ac = pl?.account;
  if ((!pl || !S.radar.snap.levels) && tries > 0) setTimeout(() => S.view === "market" && mkPlans(tries - 1), 8000);  // first scan still running
  if (!pl) return;
  if (!box.isConnected) return;
  const pnl = p => { const x = S.live?.rows.find(r => r.s === p.sym)?.px; return isNum(x) ? p.side * (x / p.entry - 1) : null; };
  box.innerHTML = `<section class="panel mb mk-plans"><div class="mkp-h"><h2><i class="ph ph-target"></i>交易計畫</h2>
    ${ac ? `<span class="hint">照計畫操作的模擬帳戶 ${fx(ac.start + ac.realized, 0)} USDT（已實現 ${pct(ac.realized / ac.start, 2, true)}）</span>` : ""}
    <button class="btn ghost sm" data-go="radar"><i class="ph ph-arrow-right"></i>全部計畫與訊號價位</button></div>
    ${open.length ? `<div class="mkp-list">${open.map(p => { const r = pnl(p); return `<button type="button" class="mkp" data-chart="${esc(p.sym)}" data-name="${esc(p.name)}">
      <span class="pos ${p.side > 0 ? "up" : "down"}">${p.side > 0 ? "多" : "空"}</span><b>${esc(p.name)}</b><small class="hint">${esc(p.stats.name)}・${esc(p.grade)}・${p.ins_stop ? "保險止損" : p.soft ? "災難線" : "止損"} ${px4(p.ins_stop || p.stop)}</small>
      <span class="num pc-pnl ${cls(r)}" data-pnl="${esc(p.sym)}" data-entry="${p.entry}" data-side="${p.side}">${isNum(r) ? pct(r, 2, true) : ""}</span></button>`; }).join("")}</div>`
      : `<p class="hint">目前沒有進行中的計畫。新訊號會即時通知，也可以到即時雷達看「下一個收盤的訊號價位」。</p>`}</section>`;
}

function renderMarket() {
  const m = S.market, R = m.regime;
  const zone = R.score >= 60 ? 4 : R.score >= 25 ? 3 : R.score > -25 ? 2 : R.score > -60 ? 1 : 0;
  $("#v-market").innerHTML = `
  <div class="head"><div><h1>今日總覽</h1><p class="sub">開盤前看這一頁：進行中的交易計畫、最新復盤與策略狀態，再看市場環境決定曝險。所有判讀都由頁面上的數據產生。</p></div></div>
  <div id="mk-live" class="tape" aria-label="交易所 24 小時即時報價"></div>
  <div id="mk-plans"></div>
  <div id="mk-events"></div>
  <section class="panel focus mb" id="focus"></section>
  <div class="grid g-hero">
    <section class="panel" aria-labelledby="h-thermo">
      <h2 id="h-thermo">風險溫度計<span class="hint">9 個跨資產指標加權</span></h2>
      <div class="thermo-top">
        <div class="thermo-score num ${cls(R.score)}">${R.score > 0 ? "+" : ""}${R.score}</div>
        <div><div class="thermo-label">${esc(R.label)}</div><div class="thermo-delta">較 5 個交易日前 ${R.delta5 > 0 ? "+" : ""}${R.delta5}</div></div>
        <div class="thermo-expo"><span class="hint">建議總曝險</span><b class="num">${esc(R.exposure)}</b></div>
      </div>
      <div class="scale" role="img" aria-label="風險溫度 ${R.score}，範圍負 100 到正 100">${[0, 1, 2, 3, 4].map(i => `<span class="${i === zone ? "on" : ""}"></span>`).join("")}<i class="scale-mark" style="left:${(R.score + 100) / 2}%"></i></div>
      <div class="scale-lab"><span>恐慌防守</span><span>風險趨避</span><span>中性震盪</span><span>風險偏好</span><span>強勢多頭</span></div>
      <p class="posture">${esc(R.posture)}</p>
      ${R.comps.map(c => compRow(c.name, c.desc, c.value, c.reading)).join("")}
    </section>
    <section class="panel" aria-labelledby="h-brief">
      <h2 id="h-brief">盤勢解讀</h2>
      <dl class="brief">${m.brief.map(p => `<dt>${esc(p.title)}</dt><dd>${esc(p.text)}</dd>`).join("")}</dl>
    </section>
  </div>
  <div class="board mt">${m.board.map(boardGroup).join("")}</div>
  <div class="grid g-2 mt">
    <section class="panel"><h2>類股輪動<div class="seg sm" data-name="rrg"><button type="button" data-v="sectors">11 大類股</button><button type="button" data-v="mega">大型股</button></div></h2>
      <div id="c-rrg" class="chart" style="height:380px"></div>
      <p class="note">橫軸是相對 S&P 500 的強度（100 以上較強），縱軸是強度的變化速度。尾巴是近 8 週軌跡，通常依「改善、領先、轉弱、落後」順時針輪動。</p></section>
    <section class="panel"><h2>類股表現<div class="seg sm" data-name="perf">${[["1d", "1 日"], ["1w", "1 週"], ["1m", "1 月"], ["3m", "3 月"], ["ytd", "今年"]].map(([v, l]) => `<button type="button" data-v="${v}">${l}</button>`).join("")}</div></h2>
      <div id="c-perf" class="chart" style="height:380px"></div></section>
  </div>
  <div class="grid g-2 mt">
    <section class="panel"><h2>風險溫度歷史</h2><div id="c-regime" class="chart" style="height:340px"></div>
      <p class="note">上方是 S&P 500，下方是風險溫度。溫度用來決定整體曝險，不是預測明天漲跌；虛線是 ±25 的分界。</p></section>
    <section class="panel"><h2>市場內部指標<span class="hint">左：近 6 個月比值，起點 = 100</span></h2><div id="c-int" class="chart" style="height:340px"></div>
      <p class="note">比值向上代表資金偏好風險（非必需消費、高收益債、銅、小型股）。右上 VIX 期限結構：實線是現在、虛線是一個月前；遠月高於近月是常態，近月翻高代表短期恐慌。</p></section>
  </div>`;
  bindSeg("rrg", S.rrgSet, v => { S.rrgSet = v; drawRRG(); });
  bindSeg("perf", S.perfKey, v => { S.perfKey = v; drawPerf(); });
  drawRRG(); drawPerf(); drawRegime(); drawInternals();
  renderFocus();
  mkPlans();
  if (S.live) paintTape(S.live);
}

function boardGroup(g) {
  return `<section class="panel"><h3>${esc(g.group)}</h3>${g.items.map(i => {
    const chg = i.kind === "bp" ? `${i.chg > 0 ? "+" : ""}${fx(i.chg, 1)}bp` : pct(i.chg, 2, true);
    const z = Math.abs(i.z || 0) >= 2 ? `<span class="zb" title="單日變動達 ${fx(Math.abs(i.z), 1)} 個標準差">${fx(Math.abs(i.z), 1)}σ</span>` : "";
    const color = (i.spark.at(-1) ?? 0) >= (i.spark[0] ?? 0) ? "var(--up)" : "var(--down)";
    return `<div class="qrow" data-open="${esc(i.t)}" title="${esc(i.t)}，資料日期 ${esc(i.date)}">
      <span class="qn">${esc(i.name)}</span><span class="qp num">${fx(i.last, i.kind === "bp" ? 3 : 2)}</span>
      <span class="qs">${spark(i.spark, color, 120, 20)}</span><span class="qc num ${cls(i.chg)}">${chg}${z}</span></div>`;
  }).join("")}</section>`;
}

function renderFocus() {  // what to know before the open: the last review, any strategy the rules changed, earnings ahead
  const el = $("#focus");
  if (!el) return;
  const D = S.daily, r = D?.latest, wait = '<div class="skel" style="height:96px"></div>';
  const ks = D ? Object.values(D.kinds).filter(k => k.state !== "full") : [], lv = S.radar?.snap?.levels;  // no levels yet: the radar's first scan
  el.innerHTML = `
    <div><h3>最新復盤${r ? `<span class="hint">${dayFmt(r.date)}</span>` : ""}</h3>${!D ? wait : !r ? `<p class="hint">還沒有復盤，第一次會在本地 ${D.cutoff}:00 之後產生。</p>`
      : `${r.major.slice(0, 3).map(m => `<div class="focus-row" data-go="review"><span class="badge crit"><i class="ph ph-warning-octagon"></i>重大</span><span class="meta">${esc(m)}</span></div>`).join("")}
        <div class="focus-row" data-go="review"><span class="meta">${r.day.n ? `平倉 ${r.day.n} 筆，賺錢 ${r.day.wins} 筆，合計 ${rTxt(r.day.R)}` : "這一天沒有平倉"}${r.opened.length ? `；開倉 ${r.opened.length} 筆` : ""}</span></div>
        ${r.narrative?.status === "ok" ? `<p class="focus-words">${esc(r.narrative.text.split("\n")[0])}</p>` : ""}
        <button class="btn ghost sm" data-go="review" style="margin-top:6px">看完整復盤</button>`}</div>
    <div><h3>策略狀態${D ? `<span class="hint">學習規則 v${D.learn.version}</span>` : ""}</h3>${!D ? wait : ks.length
      ? ks.map(k => `<div class="focus-row" data-go="review">${stateBadge(k.state)}<span class="meta">${esc(k.name)}：${k.n} 筆，平均 ${pct(k.avg, 2, true)}（研究 ${pct(k.exp_avg, 2, true)}）</span></div>`).join("")
      : `<p class="hint">每類訊號都照正常倉位運作。${D.learn.events[0] ? `最近一次規則動作：${esc(D.learn.events[0].why)}` : "學習規則還沒有任何動作。"}</p>`}</div>
    <div><h3>近期財報<span class="hint">可在 Pionex 交易的美股</span></h3>${!S.radar ? wait : !lv ? '<p class="hint">雷達完成第一次掃描後會列出。</p>' : lv.earnings?.length ? lv.earnings.slice(0, 6).map(e => `<div class="focus-row" data-chart="${esc(e.sym)}" data-name="${esc(e.name)}">
        <span class="tk">${esc(e.name)}</span><span class="r num hint">${esc(timeFmt(e.t))}</span></div>`).join("") : '<p class="hint">兩週內沒有可交易美股的財報。</p>'}</div>`;
}

function drawRRG() {
  const data = S.market.rrg[S.rrgSet];
  chart($("#c-rrg"), t => {
    const quad = { 領先: t.up, 轉弱: t.warn, 落後: t.down, 改善: t.accent };
    const xs = data.flatMap(d => d.pts.map(p => p[0])), ys = data.flatMap(d => d.pts.map(p => p[1]));
    const rx = Math.max(...xs.map(v => Math.abs(v - 100))) * 1.15 + 0.5, ry = Math.max(...ys.map(v => Math.abs(v - 100))) * 1.15 + 0.5;
    const [x0, x1, y0, y1] = [100 - rx, 100 + rx, 100 - ry, 100 + ry].map(v => +v.toFixed(1));
    const area = (name, a, b, pos) => [{ name, coord: a, itemStyle: { color: quad[name], opacity: 0.06 }, label: { position: pos, color: t.muted, fontSize: 11 } }, { coord: b }];
    return {
      tooltip: { ...itemTip(t), formatter: p => p.seriesType !== "scatter" ? "" : `${p.data.name}<br>相對強度 ${p.value[0].toFixed(1)}<br>強度動能 ${p.value[1].toFixed(1)}<br>${p.data.quad}` },
      grid: { left: 46, right: 24, top: 12, bottom: 36 },
      xAxis: { min: x0, max: x1, name: "相對強度", nameLocation: "middle", nameGap: 24, nameTextStyle: { color: t.text2, fontSize: 11 }, ...axis(t), axisLabel: { color: t.muted, fontSize: 11, showMinLabel: false, showMaxLabel: false }, splitLine: { show: false } },
      yAxis: { min: y0, max: y1, name: "強度動能", nameLocation: "middle", nameGap: 34, nameTextStyle: { color: t.text2, fontSize: 11 }, ...axis(t), axisLabel: { color: t.muted, fontSize: 11, showMinLabel: false, showMaxLabel: false }, splitLine: { show: false } },
      series: [
        { type: "line", data: [], silent: true,
          markLine: { silent: true, symbol: "none", lineStyle: { color: t.line2 }, label: { show: false }, data: [{ xAxis: 100 }, { yAxis: 100 }] },
          markArea: { silent: true, data: [area("領先", [100, 100], [x1, y1], "insideTopRight"), area("轉弱", [100, y0], [x1, 100], "insideBottomRight"),
            area("落後", [x0, y0], [100, 100], "insideBottomLeft"), area("改善", [x0, 100], [100, y1], "insideTopLeft")] } },
        ...data.map(d => ({ type: "line", data: d.pts, showSymbol: false, smooth: 0.3, silent: true, z: 2, lineStyle: { width: 1.5, color: quad[d.quad], opacity: 0.45 } })),
        { type: "scatter", z: 3, symbolSize: 10, itemStyle: { borderColor: t.surface, borderWidth: 2 }, labelLayout: { moveOverlap: "shiftY" },
          data: data.map(d => ({ name: `${d.name}（${d.t}）`, quad: d.quad, value: d.pts.at(-1), itemStyle: { color: quad[d.quad] },
            label: { show: true, formatter: d.name, position: "right", color: t.text2, fontSize: 11 } })) },
      ],
    };
  });
}

function drawPerf() {
  const k = S.perfKey, rows = S.market.sectors.filter(r => isNum(r[k])).sort((a, b) => a[k] - b[k]);
  chart($("#c-perf"), t => ({
    tooltip: { ...itemTip(t), formatter: p => `${p.name}（${rows[p.dataIndex].t}）<br>${pct(p.value, 2, true)}` },
    grid: { left: 84, right: 52, top: 8, bottom: 24 },
    xAxis: { type: "value", ...axis(t), axisLabel: { color: t.muted, fontSize: 11, formatter: v => (v * 100).toFixed(0) + "%" } },
    yAxis: { type: "category", data: rows.map(r => r.name), ...axis(t), splitLine: { show: false }, axisLabel: { color: t.text2, fontSize: 12 } },
    series: [{ type: "bar", barWidth: "56%", data: rows.map(r => ({ value: r[k],
      itemStyle: { color: r[k] >= 0 ? t.up : t.down, borderRadius: r[k] >= 0 ? [0, 4, 4, 0] : [4, 0, 0, 4] },
      label: { show: true, position: r[k] >= 0 ? "right" : "left", formatter: p => pct(p.value, 1, true), color: t.text2, fontSize: 11 } })) }],
  }));
}

function drawRegime() {
  const h = S.market.regime.history;
  chart($("#c-regime"), t => ({
    tooltip: tip(t, { valueFormatter: v => isNum(v) ? fx(v, 1) : "-" }),
    axisPointer: { link: [{ xAxisIndex: "all" }] },
    grid: [{ left: 52, right: 16, top: 10, height: "52%" }, { left: 52, right: 16, top: "68%", height: "24%" }],
    xAxis: [0, 1].map(i => ({ type: "category", data: h.dates, gridIndex: i, boundaryGap: false, ...axis(t), axisLabel: { show: i === 1, color: t.muted, fontSize: 11 } })),
    yAxis: [{ scale: true, ...axis(t) }, { gridIndex: 1, min: -100, max: 100, interval: 50, ...axis(t) }],
    dataZoom: [{ type: "inside", xAxisIndex: [0, 1] }],
    series: [
      line("S&P 500", h.px, t.text, { lineStyle: { width: 1.5, color: t.text } }),
      { name: "風險溫度", type: "bar", xAxisIndex: 1, yAxisIndex: 1, barWidth: "100%", data: h.score.map(v => ({ value: v, itemStyle: { color: v >= 0 ? t.up : t.down } })),
        markLine: { silent: true, symbol: "none", lineStyle: { color: t.line2, type: "dashed" }, label: { show: false }, data: [{ yAxis: 25 }, { yAxis: -25 }] } },
    ],
  }));
}

function drawInternals() {
  const it = S.market.internals;
  chart($("#c-int"), t => ({
    tooltip: tip(t, { valueFormatter: v => isNum(v) ? fx(v, 2) : "-" }),
    legend: legend(t, { data: it.ratios.map(r => r.name) }),
    grid: [{ left: 44, right: "40%", top: 32, bottom: 28 }, { left: "68%", right: 10, top: 48, height: "26%" }, { left: "68%", right: 10, top: "66%", bottom: 28 }],
    xAxis: [
      { type: "category", data: it.dates, gridIndex: 0, boundaryGap: false, ...axis(t) },
      { type: "category", data: ["9 日", "30 日", "3 個月"], gridIndex: 1, ...axis(t) },
      { type: "category", data: it.curve.dates, gridIndex: 2, boundaryGap: false, ...axis(t), axisLabel: { show: false } },
    ],
    yAxis: [{ gridIndex: 0, scale: true, ...axis(t) }, { gridIndex: 1, scale: true, splitNumber: 2, ...axis(t) },
      { gridIndex: 2, splitNumber: 2, ...axis(t), axisLabel: { color: t.muted, fontSize: 10, formatter: v => v + "%" } }],
    series: [
      ...it.ratios.map((r, i) => line(r.name, r.series, t.s[i], { lineStyle: { width: 1.5, color: t.s[i] } })),
      line("VIX 現在", it.term.now, t.text, { xAxisIndex: 1, yAxisIndex: 1, showSymbol: true, symbolSize: 6, lineStyle: { width: 2, color: t.text } }),
      line("VIX 一個月前", it.term.month, t.muted, { xAxisIndex: 1, yAxisIndex: 1, showSymbol: true, symbolSize: 6, lineStyle: { width: 1.5, type: "dashed", color: t.muted } }),
      line("10 年減 3 個月利差", it.curve.v, t.accent, { xAxisIndex: 2, yAxisIndex: 2, lineStyle: { width: 1.5, color: t.accent },
        markLine: { silent: true, symbol: "none", label: { show: false }, lineStyle: { color: t.line2 }, data: [{ yAxis: 0 }] } }),
    ],
    graphic: [
      { type: "text", left: "68%", top: 30, style: { text: "VIX 期限結構", fill: t.muted, fontSize: 10 } },
      { type: "text", left: "68%", top: "60%", style: { text: "殖利率曲線 10Y 減 3M", fill: t.muted, fontSize: 10 } },
    ],
  }));
}

/* ================================================================ 復盤 */
const KIND_STATE = { full: ["正常", "ok", "ph-check-circle"], half: ["減半中", "warn", "ph-warning"], paused: ["暫停中", "crit", "ph-pause-circle"] };
const CLASS_TONE = { 資料錯誤: "crit", 執行落差: "warn", 規則可能失效: "warn", 正常波動: "" };
const EXIT_ZH = { signal: "訊號出場", stop: "止損", tp: "止盈", time: "時間到" };
const RULE_ZH = { half: ["減半", "warn"], full: ["恢復全倉", "ok"], pause: ["暫停", "crit"], restore: ["恢復半倉", "info"], promote: ["放行", "info"], demote: ["撤回放行", "warn"] };
const rTxt = x => isNum(x) ? `${x > 0 ? "+" : ""}${fx(x, 2)}R` : "-";
const sideZh = s => s > 0 ? "多" : "空";
const stateBadge = s => { const [t, c, i] = KIND_STATE[s] || [s, "", "ph-circle"]; return `<span class="badge ${c}"><i class="ph ${i}"></i>${t}</span>`; };

async function loadDaily(silent = false) {
  const out = $("#v-review");
  if (!silent || !S.daily) out.innerHTML = skel(64, 44, 300, 280, 200);
  try { S.daily = await api("/api/review"); }
  catch (e) { out.innerHTML = errBox(e); return; }
  const D = S.daily;
  if (!S.dayPick || S.dayPick === D.latest?.date || !D.days.some(d => d.date === S.dayPick)) { S.dayPick = null; S.dayRec = D.latest; }
  renderDaily();
  if (S.dayPick && S.dayRec?.date !== S.dayPick) openDaily(S.dayPick, true);  // the picked day failed to load before
  setFresh(D.latest ? `最新復盤 ${D.latest.date.slice(5).replace("-", "/")}，${D.latest.made.slice(11, 16)} 產生` : "還沒有復盤");
}

async function openDaily(d, again = false) {
  if (!S.daily || (d === S.dayRec?.date && !again)) return;
  S.dayPick = d === S.daily.latest?.date ? null : d;
  if (!S.dayPick) { S.dayRec = S.daily.latest; return renderDaily(); }
  $$("#v-review [data-day]").forEach(b => b.setAttribute("aria-pressed", b.dataset.day === d));
  const box = $("#dr-day");
  box.innerHTML = skel(300);
  try { const r = await api(`/api/review?d=${encodeURIComponent(d)}`); if (S.dayPick !== d) return; S.dayRec = r; }
  catch (e) { if (S.dayPick === d) box.innerHTML = errBox(e); return; }
  renderDaily();
}

function renderDaily() {
  const D = S.daily, r = S.dayRec, out = $("#v-review");
  out.innerHTML = `
  <div class="head"><div><h1>復盤</h1><p class="sub">每天本地 ${D.cutoff}:00 自動整理前 24 小時：每筆平倉和計畫、研究規則對帳，各策略的實戰和研究比較，學習規則有沒有動作。${esc(D.label)}。</p></div></div>
  ${D.days.length ? `<div class="chips dr-days" aria-label="復盤日期">${D.days.slice(0, 14).map(d => `<button type="button" class="chip" data-day="${d.date}" aria-pressed="${d.date === (S.dayPick || r?.date)}">
    ${dayFmt(d.date)}${d.major ? '<i class="ph-fill ph-warning-circle dr-flag" aria-label="有重大事件"></i>' : ""}${d.closed ? `<span class="num ${cls(d.R)}">${rTxt(d.R)}</span>` : ""}</button>`).join("")}</div>` : ""}
  <div id="dr-day">${r ? dayPanel(r) : `<div class="empty"><i class="ph ph-notebook"></i><p>還沒有復盤。只要當天有計畫進出、帳戶成交或學習規則動作，本地 ${D.cutoff}:00 之後就會自動產生。</p></div>`}</div>
  <section class="panel mt"><h2><i class="ph ph-scales"></i>各策略實戰 vs 研究<span class="hint">累計到現在；狀態由下面的學習規則決定</span></h2>${kindTable(D.kinds)}${filterTable(D.filters)}</section>
  ${rulesPanel(D.learn)}`;
  out.onclick = e => { const b = e.target.closest("[data-day]"); if (b) openDaily(b.dataset.day); };
}

function dayPanel(r) {
  const dd = r.day, n = r.narrative || {}, al = r.alerts, off = r.data.downtime_min;
  const words = n.status === "ok" ? `<p class="dr-words">${esc(n.text).replace(/\n/g, "<br>")}</p><p class="note">Claude 依這一天的紀錄寫成，裡面每個數字都和紀錄核對過。</p>`
    : `<p class="hint">${esc(n.why || "這一天沒有 Claude 的說明")}</p>`;
  return `<section class="panel">
    <h2><i class="ph ph-calendar-check"></i>${dayFmt(r.date)} 復盤<span class="hint">${esc(r.window[0].slice(5, 16).replace("T", " "))} 到 ${esc(r.window[1].slice(5, 16).replace("T", " "))}・學習規則 v${r.rules}</span></h2>
    ${r.major.length ? `<div class="dr-major">${r.major.map(m => `<span class="badge crit"><i class="ph ph-warning-octagon"></i>${esc(m)}</span>`).join("")}</div>` : ""}
    <div class="kpi-row">${kpi("平倉", `${dd.n} 筆`, dd.n ? `賺錢 ${dd.wins} 筆` : "")}${kpi("平均每筆", pct(dd.avg, 2, true), "", cls(dd.avg))}${kpi("合計", rTxt(dd.R), "R 是報酬除以計畫風險", cls(dd.R))}
      ${kpi("開倉", `${r.opened.length} 筆`, r.cancelled.length ? `沒成交取消 ${r.cancelled.length} 筆` : "")}${kpi("警報", `${al.n} 則`, isNum(al.hit_1h) ? `1 小時後對 ${pct(al.hit_1h, 0)}` : "")}${kpi("雷達離線", `${fx(off, 0)} 分`, "電腦睡眠或重啟")}</div>
    <div class="dr-say"><h3><i class="ph ph-chat-text"></i>Claude 的說明</h3>${words}</div>
  </section>
  ${r.closed.length ? `<section class="panel mt"><h2>平倉明細<span class="hint">計畫價對實際價、最有利和最不利的走勢、歸類與規則重放</span></h2>${closedRows(r.closed)}</section>` : ""}
  ${r.opened.length || r.open_now?.length || r.cancelled.length || r.shadow.n ? `<section class="panel mt"><h2>開倉與進行中</h2>${openRows(r)}</section>` : ""}
  ${r.accounts.length ? `<section class="panel mt"><h2>模擬帳戶<span class="hint">這一天結束時</span></h2>${acctRows(r.accounts)}</section>` : ""}
  ${r.growth.new.length || r.growth.matured.length ? `<section class="panel mt"><h2>成長股報告</h2>${growthRows(r.growth)}</section>` : ""}`;
}

function closedRows(rows) {
  return `<div class="scroll"><table><thead><tr><th>計畫</th><th class="r">計畫價 → 成交</th><th class="r">出場</th><th class="r">報酬</th><th class="r" title="最有利 / 最不利的走勢，以 R 計">最有利 / 最不利</th><th>歸類</th><th>規則重放</th></tr></thead><tbody>
    ${rows.map(x => `<tr><td><span class="pos ${x.side > 0 ? "up" : "down"}">${sideZh(x.side)}</span> <b>${esc(x.name)}</b><div class="hint">${esc(x.kind)}${x.live_cut ? "・半倉" : ""}${x.promoted ? "・濾網放行" : ""}</div></td>
      <td class="r num">${px4(x.plan_px)} → ${px4(x.entry)}${x.late_h >= 1 ? `<div class="hint">晚 ${fx(x.late_h, 0)} 小時</div>` : ""}</td>
      <td class="r num">${px4(x.exit_px)}<div class="hint">${esc(EXIT_ZH[x.why] || x.why || "")}・持有 ${isNum(x.days) ? fx(x.days, 1) : "-"} 天</div></td>
      <td class="r num ${cls(x.ret)}">${pct(x.ret, 2, true)}<div class="hint">${rTxt(x.R)}</div></td>
      <td class="r num"><span class="up">${rTxt(x.mfe_R)}</span> / <span class="down">${rTxt(x.mae_R)}</span></td>
      <td class="wrap-sm"><span class="badge ${CLASS_TONE[x.class] || ""}">${esc(x.class)}</span><div class="hint">${esc(x.class_why)}</div></td>
      <td class="wrap-sm">${esc(x.rule.status)}<div class="hint">${esc(x.rule.detail || "")}</div></td></tr>`).join("")}</tbody></table></div>`;
}

function openRows(r) {
  const li = [];
  for (const o of r.opened) li.push(`<li><span class="pos ${o.side > 0 ? "up" : "down"}">${sideZh(o.side)}</span> <b>${esc(o.name)}</b> <span class="hint">${esc(o.kind)}・進場 ${px4(o.entry)}${o.pending ? "・限價掛單" : ""}${o.late_h >= 1 ? `・晚 ${fx(o.late_h, 0)} 小時` : ""}${o.live_cut ? "・半倉" : ""}${o.promoted ? "・濾網放行" : ""}</span></li>`);
  for (const o of r.open_now || []) li.push(`<li><span class="pos ${o.side > 0 ? "up" : "down"}">${sideZh(o.side)}</span> ${esc(o.name)} <span class="hint">${esc(o.kind)}・進行中</span> <span class="num ${cls(o.move)}">${pct(o.move, 2, true)}</span></li>`);
  if (r.cancelled.length) li.push(`<li class="hint">掛單沒成交而取消：${r.cancelled.map(o => esc(o.name)).join("、")}</li>`);
  if (r.shadow.n) li.push(`<li class="hint">只在背景追蹤的訊號結束 ${r.shadow.n} 筆，平均 ${pct(r.shadow.avg, 2, true)}</li>`);
  return `<ul class="dr-list">${li.join("")}</ul>`;
}

function acctRows(rows) {
  return `<div class="scroll"><table><thead><tr><th>帳戶</th><th class="r">淨值</th><th class="r">這一天</th><th class="r">累計</th><th class="r">距高點</th><th>成交</th></tr></thead><tbody>
    ${rows.map(x => `<tr><td>${esc(x.name)}</td><td class="r num">${fx(x.equity, 0)}</td><td class="r num ${cls(x.day)}">${pct(x.day, 2, true)}</td><td class="r num ${cls(x.total)}">${pct(x.total, 2, true)}</td>
      <td class="r num ${x.dd <= -0.05 ? "down" : ""}">${pct(x.dd, 1)}</td><td class="wrap-sm">${x.fills ? `${x.fills} 筆<div class="hint">${esc(x.legs.join("、"))}</div>` : '<span class="hint">沒有</span>'}</td></tr>`).join("")}</tbody></table></div>`;
}

function growthRows(g) {
  const v = x => (x.rules ? `規則第 ${x.rules} 版・` : "") + (x.news_role && x.with_news !== x.without_news ? `含第 11 項 ${x.with_news}／不含 ${x.without_news}・` : "");  // rule versions are not comparable; the shadow pair is
  const li = g.new.map(x => `<li><b>${esc(x.t)}</b> 新版本 <span class="hint">${v(x)}標準化 ${esc(x.normalized ?? "-")}・${esc(x.grade || "")}・研究方向 ${esc(x.direction || "-")}</span></li>`)
    .concat(g.matured.map(x => `<li><b>${esc(x.t)}</b> 報告滿 ${x.months} 個月 <span class="hint">${v(x)}報酬 ${pct(x.ret, 1, true)}・SPY ${pct(x.spy, 1, true)}</span> 超額 <span class="num ${cls(x.excess)}">${pct(x.excess, 1, true)}</span></li>`));
  const f = g.forward, m3 = f?.horizons?.[3];
  if (m3) li.push(`<li class="hint">第 11 項（${f.role === "reference" ? "參考，不計分" : "計分"}）前進檢驗：3 個月已成熟 ${m3.n} 份、${m3.months} 個月（需要 ${f.need.n} 份、${f.need.months} 個月）・${esc(f.action)}${isNum(m3.diff) ? `・相關係數差 ${fx(m3.diff, 3)}（90% 區間 ${fx(m3.lo, 3)} ~ ${fx(m3.hi, 3)}）` : ""}</li>`);
  return `<ul class="dr-list">${li.join("")}</ul><p class="note">成長股分數只記錄、不會因為結果自動改分數或方向；不同規則版本的分數分開比較。第 4 版起第 11 項新聞與議題是參考欄位：每份報告同時記錄含與不含它的分數，累積足夠的 3 個月成績後依事先寫好的規則判斷。</p>`;
}

function kindTable(K) {
  const rows = Object.values(K || {});
  if (!rows.length) return '<p class="hint">還沒有策略紀錄。</p>';
  return `<div class="scroll"><table class="cmp"><thead><tr><th>策略</th><th>狀態</th><th class="r">規則看的紀錄</th><th class="r">研究預期</th><th class="r" title="訊號仍照研究運作時，這麼多筆的平均有 95% 會落在的區間">正常區間</th><th class="r">實際下單</th></tr></thead><tbody>
    ${rows.map(k => `<tr><td>${esc(k.name)}</td><td>${stateBadge(k.state)}</td>
      <td class="r num">${k.n ? `<span class="${cls(k.avg)}">${k.n} 筆・${pct(k.avg, 2, true)}</span><br><small class="hint">勝率 ${pct(k.win, 0)}</small>` : '<span class="muted">尚無</span>'}</td>
      <td class="r num muted">${pct(k.exp_avg, 2, true)}${isNum(k.exp_win) ? `<br><small class="hint">勝率 ${pct(k.exp_win, 0)}</small>` : ""}</td>
      <td class="r num hint">${k.band ? `${pct(k.band[0], 1, true)} ~ ${pct(k.band[1], 1, true)}` : "-"}</td>
      <td class="r num">${k.live.n ? `${k.live.n} 筆・<span class="${cls(k.live.avg)}">${pct(k.live.avg, 2, true)}</span>` : '<span class="muted">尚無</span>'}</td></tr>`).join("")}</tbody></table></div>
    <p class="note">「規則看的紀錄」包含實際下單的計畫，以及因為額度已滿、同一市場已有計畫或太晚發現而只在背景追蹤的同類訊號：它們都照同一套規則進出，樣本越多越快看出訊號是否變弱。平均落在正常區間內就是運氣的正常波動。</p>`;
}

function filterTable(F) {
  const rows = Object.values(F || {});
  if (!rows.length) return "";
  return `<h3 class="mt">被濾網擋下的訊號<span class="hint">背景追蹤，證據夠強才會半倉放行</span></h3><div class="scroll"><table class="cmp"><thead><tr><th>濾網</th><th class="r">背景追蹤</th><th class="r">對照的策略預期</th><th>狀態</th></tr></thead><tbody>
    ${rows.map(f => `<tr><td class="wrap">${esc(f.name)}<div class="hint">對照 ${esc(f.versus)}</div></td><td class="r num"><span class="${cls(f.avg)}">${f.n} 筆・${pct(f.avg, 2, true)}</span><br><small class="hint">勝率 ${pct(f.win, 0)}</small></td>
      <td class="r num muted">${pct(f.exp_avg, 2, true)}</td><td>${f.promoted ? '<span class="badge info"><i class="ph ph-door-open"></i>半倉放行</span>' : '<span class="hint">擋下</span>'}</td></tr>`).join("")}</tbody></table></div>`;
}

function rulesPanel(L) {
  return `<section class="panel mt"><h2><i class="ph ph-gear-six"></i>學習規則<span class="hint">規則事先寫好；自動只會降低風險，不改你的帳戶設定，也不會真實下單</span></h2>
    <dl class="brief">${L.versions.map(v => `<dt>v${v.v}${v.v === L.version ? "（使用中）" : ""}</dt><dd>${esc(v.note)}</dd>`).join("")}</dl>
    <h3 class="mt">最近的規則動作</h3>
    ${L.events.length ? `<ul class="dr-list">${L.events.map(e => { const [t, c] = RULE_ZH[e.rule] || [e.rule, ""]; return `<li><span class="hint num">${esc(timeFmt(e.t))}</span> <span class="badge ${c}">${t}</span> ${esc(e.why)}</li>`; }).join("")}</ul>`
      : `<p class="hint">還沒有任何規則動作。每類訊號累積到 10 筆以上才開始判斷，暫停要 20 筆以上、跨 3 個月。</p>`}
    <p class="note">每次改規則都會留下新版本和變更紀錄，可以回到舊版本。研究方向（成長股報告）和交易訊號分開，這裡的規則只管交易訊號。</p></section>`;
}

/* ================================================================ 模擬帳戶: the fund, the momentum account and the bots on one page */
const SIM_TABS = { fund: ["多策略組合", s => loadFund(s)], paper: ["趨勢動能前五", s => loadPaper(s)], bots: ["策略機器人", s => loadBots(s)] };
const simId = () => Object.hasOwn(SIM_TABS, S.simTab) ? S.simTab : "fund";  // a stored tab from an older page version may be anything
async function loadSim(silent = false) {  // the open tab loads through its own loader; the other two only feed the summary cards
  S.simLoaded = {};
  renderSimHead();
  const others = Object.keys(SIM_TABS).filter(id => id !== simId()).map(id => api(`/api/${id}`).then(v => { S[id] = v; }));
  await Promise.allSettled([showSimTab(silent), ...others]);
  renderSimHead();
}

function simSum(id) {  // undefined while loading, null when the account has not started
  if (!S[id]) return undefined;
  if (id === "bots") {
    const live = S.bots.bots.filter(x => x.started);
    if (!live.length) return null;
    const eq = live.reduce((a, x) => a + x.equity, 0), cap = live.reduce((a, x) => a + x.capital, 0);
    return { eq, total: eq / cap - 1, mdd: Math.min(...live.map(x => x.mdd)), dd: "最差一個的回撤", note: `${live.length} 個機器人` };
  }
  const x = S[id];
  return x.started ? { eq: x.equity, total: x.total, mdd: x.mdd, note: id === "fund" ? `SPY ${pct(x.spy, 1, true)}・BTC ${pct(x.btc, 1, true)}` : `對照 ${pct(x.bench, 1, true)}` } : null;
}

function renderSimHead() {
  $("#sim-head").innerHTML = `<div class="head"><div><h1>模擬帳戶</h1><p class="sub">三種研究過的做法各自用 Pionex 即時盤口模擬成交，含手續費與資金費，沒有真實下單。目的是看勝率和報酬在實戰中是否接近研究。</p></div></div>
  <div class="sim-sum" role="tablist" aria-label="模擬帳戶">${Object.entries(SIM_TABS).map(([id, [name]]) => { const s = simSum(id); return `<button type="button" class="sim-card" role="tab" data-sim="${id}" aria-selected="${id === simId()}">
    <span class="k">${name}</span>${s === undefined ? '<b class="muted">讀取中</b>' : s ? `<b class="num sc-eq">${fx(s.eq, 0)} <small>USDT</small></b><span class="num sc-tot ${cls(s.total)}">${pct(s.total, 2, true)}</span><small class="hint">${s.dd || "最大回撤"} ${pct(s.mdd, 1)}・${esc(s.note)}</small>`
      : '<b class="muted">尚未開始</b><small class="hint">點一下看說明和開始</small>'}</button>`; }).join("")}</div>`;
  $("#sim-head .sim-sum").onclick = e => { const b = e.target.closest("[data-sim]"); if (b) go(b.dataset.sim); };
}

function simCardEq(id, eq) {  // the active card follows the pane's live equity
  const b = $(`#sim-head [data-sim="${id}"]`), cap = id === "bots" ? (S.bots?.bots || []).filter(x => x.started).reduce((a, x) => a + x.capital, 0) : S[id]?.capital;
  if (!b?.querySelector(".sc-eq") || !cap) return;
  b.querySelector(".sc-eq").firstChild.textContent = `${fx(eq, 0)} `;
  const t = b.querySelector(".sc-tot");
  t.textContent = pct(eq / cap - 1, 2, true); t.className = `num sc-tot ${cls(eq / cap - 1)}`;
}

function showSimTab(silent = false) {
  const id = simId();
  $$("#sim-head [data-sim]").forEach(b => b.setAttribute("aria-selected", b.dataset.sim === id));
  $$(".sim-pane").forEach(p => { p.hidden = p.id !== "v-" + id; });
  let p;
  if (!S.simLoaded?.[id] || silent) { S.simLoaded = { ...S.simLoaded, [id]: true }; p = SIM_TABS[id][1](silent); }
  requestAnimationFrame(() => charts.forEach(c => c.resize()));
  return p;
}

/* ================================================================ 股票清單: every watchlist stock in one sortable table */
/* ================================================================ company events (8-Ks and headlines that name the company) */
const used = (kind, what) => { try { navigator.sendBeacon("/api/usage", new Blob([JSON.stringify({ kind, what })], { type: "application/json" })); } catch { /* counting never breaks the page */ } };
document.addEventListener("click", e => { if (e.target.closest("a[data-ev]")) used("event", "open"); });  // which event links get read (usage.jsonl)
const evTop = xs => [...xs].sort((a, b) => (b.level === "critical") - (a.level === "critical"));  // severe first, then as given (newest first): partner press releases crowded a Bloomberg probe report out of the top three
const evBadge = e => `<span class="badge ${e.level === "critical" ? "crit" : ""}">${e.level === "critical" ? '<i class="ph ph-siren"></i>嚴重' : e.kind === "news" ? "報導" : esc(e.kind)}</span>`;
const evLink = e => { const txt = e.kind === "news" ? e.title : "SEC 原始文件"; return e.url ? `<a href="${esc(e.url)}" target="_blank" rel="noopener" data-ev>${esc(txt)}</a>` : esc(txt); };  // an 8-K's title only repeats its type
const evRows = (xs, withT = true) => xs.map(e => `<li class="${e.level === "critical" ? "crit" : ""}"><time class="num hint" datetime="${esc(e.at)}" title="${esc(timeFmt(e.at))}">${ago(e.at)}</time>
  ${withT ? `<b class="tk" data-open="${esc(e.t)}" title="看 ${esc(e.t)} 的個股分析">${esc(e.t)}</b>` : ""}${evBadge(e)}<span class="ev-t"><span class="ev-type">${esc(e.type)}</span>${evLink(e)}</span><span class="hint">${esc(e.source || "")}</span></li>`).join("");

async function loadEvents(silent = false) {
  const out = $("#v-events");
  if (!silent || !S.events) out.innerHTML = skel(64, 560);
  try { S.events = await api(`/api/events?days=${S.evDays}`); }
  catch (e) { out.innerHTML = errBox(e); return; }
  renderEvents();
}

function scanNote(sc) {  // when each source was last read and how long the pass took: a slow or failing pass is visible here
  const one = (k, l) => { const x = sc?.[k]; if (!x) return `${l}：伺服器啟動後還沒掃完第一輪`;
    return `${l}：上次 ${esc(timeFmt(x.at))} 開始，花了 ${fx(x.secs, 0)} 秒${x.secs > x.every ? `（超過 ${x.every / 60} 分鐘的間隔）` : ""}${x.error ? "，這一輪失敗" : `，新增 ${x.new ?? 0} 則`}`; };
  return `${one("sec", "8-K 申報")}。${one("news", "報導與新聞稿")}。`;
}

function renderEvents() {
  const d = S.events, f = S.evF, n = k => d.events.filter(EV_F[k][1]).length;
  const xs = d.events.filter(EV_F[f][1]);
  $("#v-events").innerHTML = `
  <div class="head"><div><h1>公司事件</h1><p class="sub">追蹤中的 ${d.followed} 檔（觀察清單加上雷達可交易的美股）：SEC 的 8-K 申報每 10 分鐘讀一次，點名公司的報導與新聞稿每 30 分鐘讀一次。嚴重事件會推播到手機。這一頁幫你知道發生了什麼，不是交易訊號：研究上消息方向預測不了之後的報酬。</p></div>
    <div class="seg sm" data-name="evDays">${[[7, "7 天"], [30, "30 天"], [90, "90 天"]].map(([v, l]) => `<button type="button" data-v="${v}">${l}</button>`).join("")}</div></div>
  <section class="panel"><div class="chips" role="group" aria-label="篩選事件">${Object.entries(EV_F).map(([k, [l]]) => `<button class="chip" data-evf="${k}" aria-pressed="${f === k}">${l} <span class="num">${n(k)}</span></button>`).join("")}</div>
  ${xs.length ? `<div class="scroll"><table id="evTbl"><thead><tr><th>時間</th><th>代號</th><th>等級</th><th>類型</th><th>內容</th><th>來源</th><th class="r" title="事件後第一個收盤日的漲跌：市場當時怎麼看這件事">當日漲跌</th></tr></thead><tbody>
    ${xs.slice(0, 300).map(e => `<tr class="${e.level === "critical" ? "crit-row" : ""}"><td class="num"><time datetime="${esc(e.at)}" title="${esc(ago(e.at))}">${esc(timeFmt(e.at))}</time></td>
      <td><b class="tk" data-open="${esc(e.t)}">${esc(e.t)}</b> <span class="hint">${esc(e.name || "")}</span></td><td>${evBadge(e)}</td><td>${esc(e.type)}</td><td class="ev-cell">${evLink(e)}</td><td class="hint">${esc(e.source || "")}</td>
      <td class="r num ${cls(e.move)}">${pct(e.move, 1, true)}</td></tr>`).join("")}</tbody></table></div>`
    : `<div class="empty-sm mt"><p class="hint">${d.events.length ? "這個篩選下沒有事件。" : "事件檔還是空的。伺服器啟動後第一次掃描要讀 90 天的申報，約需半小時。"}</p></div>`}
  <p class="note">${scanNote(d.scan)}</p>
  <p class="note">嚴重：8-K 的代碼是重編、更換會計師、違約、破產、重大資安、非併購的下市通知，或申報內文出現監管處分、內控重大缺失、撤回財測、暫停股利的用語；報導則是一級媒體的標題出現調查、起訴、召回等字眼。用語比對會有誤判，點內容看原文。8-K 連結開 SEC 原始文件。</p></section>`;
  bindSeg("evDays", String(S.evDays), v => { S.evDays = +v; store.set("evDays", S.evDays); loadEvents(); });
  $("#v-events .chips").onclick = e => { const b = e.target.closest("[data-evf]"); if (!b) return; S.evF = b.dataset.evf; renderEvents(); };
}
const EV_F = { all: ["全部", () => true], critical: ["嚴重", e => e.level === "critical"], k8: ["8-K 申報", e => e.kind === "8-K"], per: ["季報與年報", e => e.kind === "10-Q" || e.kind === "10-K"], earn: ["財報", e => (e.items || []).includes("2.02")], news: ["報導與新聞稿", e => e.kind === "news"] };

function mkEvents() {  // the overview's strip: severe events of the last week, one click from anywhere
  const el = $("#mk-events");
  if (!el) return;
  const xs = S.market?.events || [];
  el.innerHTML = `<section class="panel mb ev-strip"><h2><i class="ph ph-megaphone"></i>公司事件<span class="hint">近 7 天的嚴重事件</span><button type="button" class="btn ghost sm" data-go="events" style="margin-left:auto">全部事件</button></h2>
    ${xs.length ? `<ul class="ev-list">${evRows(xs)}</ul>` : '<p class="hint" style="margin:0">近 7 天追蹤中的股票沒有嚴重事件。</p>'}</section>`;
}

const STOCK_COLS = [["t", "代號"], ["ev_at", "最近事件"], ["last", "價格", "r"], [null, "交易所 24 小時", "r"], ["chg", "日漲跌", "r"], ["r1m", "1 月", "r"], ["r3m", "3 月", "r"], ["r1y", "1 年", "r"],
  ["rs", "RS", "r"], ["vol", "波動", "r"], ["rsi", "RSI", "r"], ["dd", "距高點", "r"], ["trend", "趨勢"], [null, "近 3 月"], ["score", "技術分數", "r"], ["earnings_days", "下次財報", "r"]];
const ASC_FIRST = new Set(["t", "trend", "earnings_days"]);  // names and dates read best soonest or A first; numbers biggest first
const xpxTxt = (mid, last) => isNum(mid) && last ? `${px4(mid)} <span class="${cls(mid / last - 1)}">${pct(mid / last - 1, 2, true)}</span>` : "";
const earnTxt = r => { const n = r.earnings_days; if (n == null) return '<span class="muted">-</span>';
  const when = n < 0 ? "昨天" : n === 0 ? "今天" : `${n} 天後`, md = esc(r.earnings.slice(5).replace("-", "/"));
  return n <= 7 ? `<span class="badge warn">${md}・${when}</span>` : `${md}<div class="hint">${when}</div>`; };

async function loadStocks(silent = false) {
  const out = $("#v-stocks");
  if (!silent || !S.stocks) out.innerHTML = skel(64, 560);
  try { S.stocks = await api("/api/stocks"); }
  catch (e) { out.innerHTML = errBox(e); return; }
  learn(S.stocks.rows);
  renderStocks();
  setFresh(`資料日期 ${S.stocks.rows[0]?.date || "-"}，${S.stocks.generated.slice(11, 16)} 更新`);
}

function renderStocks() {
  const d = S.stocks, { k, dir } = S.stockSort, px = d.pionex || {}, ev = d.events || {};
  const evTxt = e => e ? `<span class="badge ${e.level === "critical" ? "crit" : ""}" title="${esc(e.title)}（${esc(e.source || "")}，${esc(timeFmt(e.at))}）">${esc(e.type.split("、")[0].replace(/^報導：.*/, "報導"))}</span><div class="hint">${ago(e.at)}</div>` : '<span class="muted">-</span>';
  const rows = d.rows.map(r => ({ ...r, ev_at: ev[r.t] ? (ev[r.t].level === "critical" ? "9" : "0") + ev[r.t].at : null })).sort((a, b) => { const x = a[k], y = b[k];
    if (x == null || y == null) return (x == null) - (y == null);  // missing values last in either direction
    return (typeof x === "string" ? x.localeCompare(y) : x - y) * dir; });
  $("#v-stocks").innerHTML = `
  <div class="head"><div><h1>股票清單</h1><p class="sub">觀察清單 ${d.rows.length} 檔的價格、報酬、相對強度、技術狀態和下次財報。點一列看個股分析，點欄位名稱排序。${d.missing.length ? `取不到行情：${esc(d.missing.join("、"))}。` : ""}</p></div>
    <button class="btn ghost" id="editWatch"><i class="ph ph-list-plus"></i>編輯觀察清單</button></div>
  <section class="panel"><div class="scroll"><table class="clickable" id="stockTbl"><thead><tr>${STOCK_COLS.map(([key, l, c]) => `<th class="${c || ""}" ${key ? `data-k="${key}"` : ""}>${l}${key === k ? (dir > 0 ? " ↑" : " ↓") : ""}</th>`).join("")}</tr></thead><tbody>
    ${rows.map(r => { const x = px[r.t]; return `<tr data-open="${esc(r.t)}"><td><b>${esc(r.t)}</b> <span class="hint">${esc(r.name)}</span></td><td>${evTxt(ev[r.t])}</td><td class="r num">${fx(r.last)}</td>
      <td class="r num">${x ? `<span class="xpx" data-x="${esc(x.sym)}" data-last="${r.last}" title="Pionex 24 小時報價，對比最近收盤">${xpxTxt(x.mid, r.last)}</span>` : '<span class="muted">-</span>'}</td>
      <td class="r num ${cls(r.chg)}">${pct(r.chg, 2, true)}</td><td class="r num ${cls(r.r1m)}">${pct(r.r1m, 1, true)}</td><td class="r num ${cls(r.r3m)}">${pct(r.r3m, 1, true)}</td><td class="r num ${cls(r.r1y)}">${pct(r.r1y, 1, true)}</td>
      <td class="r num">${r.rs ?? "-"}</td><td class="r num">${pct(r.vol, 0)}</td><td class="r num">${fx(r.rsi, 0)}</td><td class="r num">${pct(r.dd, 1)}</td><td>${esc(r.trend)}</td>
      <td>${spark(r.spark, r.r3m >= 0 ? "var(--up)" : "var(--down)")}</td><td class="r"><span class="pill num ${cls(r.score)}">${r.score > 0 ? "+" : ""}${r.score} ${esc(r.label)}</span></td>
      <td class="r num">${earnTxt(r)}</td></tr>`; }).join("")}
  </tbody></table></div>
  <p class="note">RS 是相對強度評級（1 到 99），依 3、6、9、12 個月報酬在清單內排名，強勢股通常在 80 以上。技術分數描述圖形狀態，不是報酬預測。交易所 24 小時是 Pionex 的即時報價，和最近一次收盤比較。財報在 7 天內會標黃。最近事件是近 7 天的 8-K 申報或點名公司的報導，嚴重的標紅並排在最前面（點欄位名稱排序）。</p></section>`;
  $("#editWatch").onclick = () => openSettings();
  $("#stockTbl thead").onclick = e => { const key = e.target.closest("th")?.dataset.k; if (!key) return;
    S.stockSort = { k: key, dir: S.stockSort.k === key ? -S.stockSort.dir : ASC_FIRST.has(key) ? 1 : -1 }; renderStocks(); };
}

/* ================================================================ ticker */
async function loadTicker(t, silent = false) {
  const out = $("#v-ticker");
  if (!silent || !S.tk) out.innerHTML = skel(64, 170, 700, 320);
  try { S.tk = await api(`/api/ticker?t=${encodeURIComponent(t)}&period=${S.period}`); }
  catch (e) {
    out.innerHTML = `<div class="head"><div><h1>個股分析</h1></div></div>${errBox(e)}<div class="empty"><i class="ph ph-magnifying-glass"></i><p>按 <kbd>⌘K</kbd> 或 <kbd>/</kbd> 輸入代號，例如 NVDA、AAPL、SPY。</p></div>`;
    return;
  }
  NAMES.set(S.tk.t, S.tk.name);
  if (!S.settings) S.settings = await api("/api/settings").catch(() => null);  // the boot fetch failed: the star needs the watchlist
  S.mkOn = new Set(S.tk.setups.filter(s => s.active).map(s => s.name));
  renderTicker();
  setFresh(`資料日期 ${S.tk.asof}`);
}

const pionexPill = p => `<i class="ph ph-lightning"></i>交易所 24 小時 <b class="num">${px4(p.mid)}</b> <span class="num ${cls(p.chg)}">${pct(p.chg, 2, true)}</span><small class="muted">vs ${esc(p.base_day || "")} 收盤</small>`;
function renderTicker() {
  const d = S.tk, st = d.story, inWatch = (S.settings?.watchlist || []).includes(d.t);
  const active = d.setups.filter(s => s.active);
  const counts = d.setups.map(s => ({ name: s.name, side: s.side, n: d.markers.filter(m => m.name === s.name).length })).filter(x => x.n);
  const ss = d.stats;
  $("#v-ticker").innerHTML = `
  <div class="tk-head">
    <div class="quote"><span class="sym">${esc(d.t)}</span><span class="nm">${esc(d.name)}</span><span class="px num">${fx(d.last)}</span>
      <span class="chg num ${cls(d.chg)}">${d.chg_abs > 0 ? "+" : ""}${fx(d.chg_abs)}（${pct(d.chg, 2, true)}）</span><span class="hint">資料日期 ${esc(d.asof)}</span>
      ${d.pionex ? `<button type="button" class="pill px-pill" id="tk-px" data-chart="${esc(d.pionex.sym)}" title="Pionex 24 小時交易的報價；點一下看 24 小時 K 線">${pionexPill(d.pionex)}</button>` : ""}</div>
    <div class="tk-actions">
      <div class="seg sm" data-name="period">${[["3mo", "3 月"], ["6mo", "6 月"], ["1y", "1 年"], ["2y", "2 年"], ["5y", "5 年"]].map(([v, l]) => `<button type="button" data-v="${v}">${l}</button>`).join("")}</div>
      ${S.settings ? `<button class="btn ghost sm" id="tkWatch"><i class="ph ${inWatch ? "ph-star-fill" : "ph-star"}"></i>${inWatch ? "已在觀察清單" : "加入觀察清單"}</button>` : ""}
    </div>
  </div>
  <div class="tk-tabs"><div class="seg" data-name="tkTab"><button type="button" data-v="tech"><i class="ph ph-chart-line-up"></i>技術面</button><button type="button" data-v="fund"><i class="ph ph-chats-circle"></i>財報與討論</button></div></div>
  <div id="tk-tech">
  ${d.news?.length ? `<section class="panel mb"><h2><i class="ph ph-megaphone"></i>公司事件<span class="hint">近 30 天的 8-K 申報與點名 ${esc(d.t)} 的報導</span><button type="button" class="btn ghost sm" data-go="events" style="margin-left:auto">全部事件</button></h2>
    <ul class="ev-list">${evRows(evTop(d.news).slice(0, 3), false)}</ul></section>` : ""}
  <section class="panel story">
    <div><span class="tag"><i class="ph ph-compass"></i>${esc(st.headline)}</span><p class="plan-txt">${esc(st.plan)}</p>
      ${active.length ? `<div class="badges" style="margin-top:12px">${active.map(a => `<span class="badge ${a.side === "risk" ? "warn" : "info"}"><i class="ph ${a.side === "risk" ? "ph-warning" : "ph-lightning"}"></i>${esc(a.name)}</span>`).join("")}</div>` : ""}</div>
    <dl>${st.paragraphs.map(p => `<dt>${esc(p.title)}</dt><dd>${esc(p.text)}</dd>`).join("")}</dl>
  </section>
  <div class="grid g-main">
    <section class="panel">
      <div class="legend-row" id="mkChips">${counts.length ? '<span class="hint" style="align-self:center">歷史訊號標記：</span>' + counts.map(c => `<button type="button" class="chip" data-v="${esc(c.name)}" aria-pressed="${S.mkOn.has(c.name)}">${esc(c.name)} ${c.n}</button>`).join("") : '<span class="hint">此期間沒有交易設定觸發</span>'}
        <button type="button" class="chip" id="tk-reset" style="margin-left:auto" title="回到最近 130 個交易日"><i class="ph ph-arrow-counter-clockwise"></i>重設</button></div>
      <div id="c-tk" class="chart" style="height:680px"></div>
    </section>
    <div class="stack">
      <section class="panel ladder"><h2>關鍵價位<span class="hint">前高、前低、均線、52 週</span></h2>${ladder(d)}</section>
      <section class="panel"><h2>預期波動<span class="hint">1 個標準差，約 68% 機率</span></h2>${ranges(d)}</section>
      <section class="panel"><h2>技術面分數<span class="pill num ${cls(d.tech.score)}">${d.tech.score > 0 ? "+" : ""}${d.tech.score} ${esc(d.tech.label)}</span></h2>${d.tech.components.map(c => compRow(c.name, c.desc, c.value, c.reading)).join("")}</section>
    </div>
  </div>
  <div class="grid g-2 mt">
    <section class="panel"><h2>交易設定歷史績效<span class="hint">${esc(d.t)} 近 10 年自己的數據</span></h2>${setupTable(d)}</section>
    <section class="panel"><h2>季節性<span class="hint">每月報酬，近 10 年</span></h2><div id="c-season" class="chart" style="height:${(d.season.years.length + 1) * 26 + 70}px"></div></section>
  </div>
  <section class="panel mt"><h2>風險與報酬<span class="hint">所選期間</span></h2><div class="kpi-row" style="margin:0">
    ${kpi("期間報酬", pct(ss.total, 1, true), "", cls(ss.total))}${kpi("年化報酬", pct(ss.cagr, 1, true), "", cls(ss.cagr))}${kpi("年化波動", pct(ss.vol))}${kpi("夏普值", fx(ss.sharpe))}
    ${kpi("索提諾", fx(ss.sortino))}${kpi("最大回撤", pct(ss.mdd), "", "down")}${kpi("日 VaR 95%", pct(ss.var95, 2))}${kpi("Beta / SPY", fx(ss.beta))}${kpi("相關係數", fx(ss.corr))}
    ${kpi("趨勢品質", fx(d.trend_q.r2), `R²，年化斜率 ${pct(d.trend_q.ann, 0, true)}`)}</div></section>
  </div>
  <div id="tk-fund" hidden></div>`;
  bindSeg("period", S.period, v => { S.period = v; store.set("period", v); loadTicker(d.t); });
  $("#mkChips").onclick = e => {
    const b = e.target.closest(".chip"); if (!b) return;
    const n = d.chart.dates.length;
    if (b.id === "tk-reset") return charts.get($("#c-tk"))?.dispatchAction({ type: "dataZoom", startValue: Math.max(0, n - 130), endValue: n - 1 });
    S.mkOn.has(b.dataset.v) ? S.mkOn.delete(b.dataset.v) : S.mkOn.add(b.dataset.v);
    b.setAttribute("aria-pressed", S.mkOn.has(b.dataset.v));
    drawTicker();
  };
  if ($("#tkWatch")) $("#tkWatch").onclick = () => toggleWatch(d.t);
  drawTicker(); drawSeason();
  bindSeg("tkTab", S.tkTab, showTkTab);
  if (S.tkTab === "fund") showTkTab("fund");
}

function ladder(d) {
  const row = l => `<div class="lv"><span class="lab">${esc(l.label)}${l.touch > 1 ? ` <span class="hint">×${l.touch}</span>` : ""}</span><span class="num">${fx(l.price)}</span><span class="num ${cls(l.dist)}" style="text-align:right">${pct(l.dist, 1, true)}</span></div>`;
  const res = d.levels.filter(l => l.kind === "res"), sup = d.levels.filter(l => l.kind === "sup");
  return (res.length ? res.map(row).join("") : '<p class="hint">上方沒有歷史壓力（位於近一年高點）</p>')
    + `<div class="now"><span>現價</span><span class="num">${fx(d.last)}</span></div>` + sup.map(row).join("");
}

function ranges(d) {
  const ex = d.expected, wide = ex.ranges.at(-1), span = (wide.hi - wide.lo) || 1;
  const x = v => ((v - wide.lo) / span * 100).toFixed(1);
  const pctl = isNum(ex.pct) ? `，過去一年第 ${Math.round(ex.pct * 100)} 百分位（${ex.pct < 0.2 ? "低波動" : ex.pct > 0.8 ? "高波動" : "正常"}）` : "";
  return `<p class="hint" style="margin:0 0 8px">20 日年化波動 ${pct(ex.vol, 0)}${pctl}</p>` + ex.ranges.map(r => `<div class="range"><span>${r.label}</span><div>
    <div class="rb"><span class="bar-in" style="left:${x(r.lo)}%;width:${(x(r.hi) - x(r.lo)).toFixed(1)}%"></span><span class="tick" style="left:${x(d.last)}%"></span></div>
    <div class="num hint">${fx(r.lo)} 至 ${fx(r.hi)}（±${pct(r.pct)}）</div></div></div>`).join("");
}

function setupTable(d) {
  const side = { long: "多方", watch: "觀察", risk: "風險" };
  return `<div class="scroll"><table><thead><tr><th>設定</th><th class="r">次數</th><th class="r">勝率</th><th class="r">平均</th><th class="r">平常</th><th class="r">t 值</th></tr></thead><tbody>
    ${d.setups.map(s => { const e = s.edge, risk = s.side === "risk", w = s.side === "watch";
      const win = e.n ? (risk ? 1 - e.win : e.win) : null, base = risk ? 1 - e.base_win : e.base_win;
      return `<tr><td>${s.active ? '<span class="live" style="display:inline-block;margin-right:7px" title="目前觸發中"></span>' : ""}${esc(s.name)}<div class="hint">${side[s.side]}，看 ${e.h} 日後${risk ? "（勝率 = 下跌機率）" : w ? "（平均 = 波動幅度）" : ""}</div></td>
        <td class="r num">${e.n}</td><td class="r num">${pct(win, 0)}<div class="hint">平常 ${pct(base, 0)}</div></td><td class="r num ${w ? "" : cls(e.avg)}">${e.n ? (w ? "±" + pct(e.avg) : pct(e.avg, 1, true)) : "-"}</td>
        <td class="r num">${w ? "±" + pct(e.base_avg) : pct(e.base_avg, 1, true)}</td><td class="r num">${e.n >= 8 ? fx(e.t, 1) : "-"}</td></tr>`; }).join("")}
  </tbody></table></div><p class="note">「平常」是任意時點買進持有同樣天數的結果。t 值大於 2 代表優勢較可能不是運氣；樣本少於 8 次不計算。</p>`;
}

/* ---------------------------------------------------------------- 財報與討論: the stock's numbers, and a chat with Claude Code */
const big = x => !isNum(x) ? "-" : Math.abs(x) >= 1e12 ? fx(x / 1e12, 2) + "T" : Math.abs(x) >= 1e9 ? fx(x / 1e9, 2) + "B" : Math.abs(x) >= 1e6 ? fx(x / 1e6, 0) + "M" : fx(x, 0);
const pts = x => isNum(x) ? `${x > 0 ? "+" : ""}${(x * 100).toFixed(1)} 點` : "";
const throttle = (f, ms) => { let last = 0, h; return () => { const now = Date.now(); clearTimeout(h); if (now - last >= ms) { last = now; f(); } else h = setTimeout(() => { last = Date.now(); f(); }, ms - (now - last)); }; };

function showTkTab(v) {
  S.tkTab = v; store.set("tkTab", v);
  const tech = $("#tk-tech"), fund = $("#tk-fund");
  if (!tech || !fund) return;
  tech.hidden = v !== "tech"; fund.hidden = v !== "fund";
  if (v === "tech") { charts.get($("#c-tk"))?.resize(); charts.get($("#c-season"))?.resize(); }
  else loadFin(S.tk.t);
}

async function loadFin(t) {
  const box = $("#tk-fund");
  if (!box || (box.dataset.t === t && box.dataset.ok)) return;
  box.dataset.t = t; delete box.dataset.ok;
  box.innerHTML = `<div class="fund-grid"><div><div id="tk-news"></div><div id="gr-wrap"></div><div id="fund-main">${skel(96, 120, 420, 240)}</div></div><div id="chat-wrap"></div></div>
    <button type="button" class="btn chat-fab" id="chat-fab"><i class="ph ph-chats-circle"></i>和 Claude 討論</button>`;
  $("#chat-fab").onclick = () => { $("#chat-wrap").classList.add("open"); used("chat", "open"); $("#chat-in")?.focus(); };
  tkNews(t);
  renderChat(t); renderReport(t);  // neither waits for the numbers
  try {
    const d = S.fin[t] || (S.fin[t] = await api(`/api/fundamentals?t=${encodeURIComponent(t)}`));
    if (box.dataset.t !== t || !$("#fund-main")) return;
    $("#fund-main").innerHTML = finView(d); drawFin(d); box.dataset.ok = "1"; tkNews(t, d);
  } catch (e) {
    if (box.dataset.t === t && $("#fund-main")) $("#fund-main").innerHTML = `${errBox(e)}<p class="hint">ETF、指數和加密貨幣沒有財報，但仍可以在旁邊和 Claude 討論。</p>`;
  }
}

function tkNews(t, fin) {  // the stock's events (already loaded with the page) and Yahoo's headlines once they arrive
  const el = $("#tk-news");
  if (!el || S.tk?.t !== t) return;
  const ev = evTop(S.tk.news || []), seen = new Set(ev.map(e => e.title));
  const hl = (fin?.news || []).filter(n => !seen.has(n.title)), other = fin?.news_other || [];
  const li = n => `<li><span class="num hint">${isNum(n.time) ? new Date(n.time * 1000).toISOString().slice(5, 10).replace("-", "/") : ""}</span><a href="${esc(n.url || "#")}" target="_blank" rel="noopener">${esc(n.title)}</a><span class="hint">${esc(n.source || "")}${n.full ? "・全文" : ""}</span></li>`;
  el.innerHTML = `<section class="panel mb tk-news"><h2><i class="ph ph-megaphone"></i>事件與最新消息<span class="hint">8-K 申報與點名 ${esc(t)} 的報導</span><button type="button" class="btn ghost sm" data-go="events" style="margin-left:auto">全部事件</button></h2>
    ${ev.length ? `<ul class="ev-list">${evRows(ev.slice(0, 5), false)}</ul>` : '<p class="hint" style="margin:0 0 6px">近 30 天沒有 8-K 申報或一級媒體點名的報導。</p>'}
    ${hl.length ? `<h3 class="sub-h">最新消息<span class="hint">Yahoo Finance，標題有提到公司的</span></h3><ul class="rate-list">${hl.slice(0, 5).map(li).join("")}</ul>` : fin ? "" : '<div class="skel" style="height:72px"></div>'}
    ${ev.length > 5 || hl.length > 5 || other.length ? `<details class="more"><summary>更多${other.length ? "，以及產業與市場的相關文章" : ""}</summary>
      ${ev.length > 5 ? `<ul class="ev-list">${evRows(ev.slice(5), false)}</ul>` : ""}${hl.length > 5 ? `<ul class="rate-list">${hl.slice(5).map(li).join("")}</ul>` : ""}
      ${other.length ? `<h3 class="sub-h">產業與市場<span class="hint">Yahoo 標了 ${esc(t)}，但標題沒提到公司</span></h3><ul class="rate-list">${other.map(li).join("")}</ul>` : ""}</details>` : ""}</section>`;
}

function finView(d) {
  const v = d.valuation, a = d.analyst, q = d.quarters.slice(0, 8), fc = d.fin_currency, sec = d.sec?.used;
  const nxt = d.next_earnings, days = nxt ? Math.round((new Date(nxt) - new Date(today())) / 864e5) : null;
  const ico = { good: "ph-trend-up", warn: "ph-warning", info: "ph-info" };
  const chg = (a_, b_) => `<small>${isNum(a_) ? `<span class="${cls(a_)}">季 ${pct(a_, 0, true)}</span>` : ""}${isNum(b_) ? ` <span class="${cls(b_)}">年 ${pct(b_, 0, true)}</span>` : ""}</small>`;
  const row = (label, f, tip_ = "") => `<tr><th${tip_ ? ` title="${esc(tip_)}"` : ""}>${label}</th>${q.map(r => `<td class="r">${f(r)}</td>`).join("")}</tr>`;
  const sur = d.surprises.slice(0, 9), now = today();
  const est = d.estimates?.rows || [], tr = d.estimates?.trend || {};
  const revs = p => { const x = tr[p]; return x && isNum(x.current) ? [isNum(x["30d"]) ? x.current / x["30d"] - 1 : null, isNum(x["90d"]) ? x.current / x["90d"] - 1 : null] : [null, null]; };
  return `
  <div class="kpi-row">
    ${kpi("市值", big(v.mcap), d.currency)}${kpi("本益比", fx(v.pe, 1), `預估 ${fx(v.fpe, 1)}`)}${kpi("股價營收比", fx(v.ps, 1))}${kpi("EV / EBITDA", fx(v.ev_ebitda, 1))}
    ${kpi("自由現金流殖利率", pct(v.fcf_yield, 1), "", cls(v.fcf_yield))}
    ${kpi("分析師平均目標", fx(a.mean, 2), isNum(a.upside) ? `${pct(a.upside, 0, true)}${a.n ? `・${Math.round(a.n)} 位` : ""}` : "", cls(a.upside))}
    ${kpi("下次財報", nxt ? nxt.slice(5).replace("-", "/") : "-", isNum(days) ? `${days} 天後` : "")}
  </div>
  ${d.flags.length ? `<section class="panel"><h2>重點變化<span class="hint">依最近幾季自動整理，數字來自${sec ? " SEC 申報與" : ""} Yahoo 原始報表</span></h2>
    <ul class="flags">${d.flags.map(f => `<li class="${f.kind}"><i class="ph ${ico[f.kind] || "ph-info"}"></i><span>${esc(f.text)}</span></li>`).join("")}</ul></section>` : ""}
  <div class="grid g-2 mt">
    <section class="panel"><h2>每季營收<span class="hint">${esc(fc)}</span></h2><div id="c-rev" class="chart" style="height:220px"></div></section>
    <section class="panel"><h2>獲利率<span class="hint">毛利率、營業利益率、淨利率</span></h2><div id="c-mar" class="chart" style="height:220px"></div></section>
  </div>
  <section class="panel mt"><h2>每季財報<span class="hint">單位 ${esc(fc)}，最新在左；小字為比上季、比去年同期</span></h2><div class="scroll"><table class="qtab">
    <thead><tr><th>季末</th>${q.map(r => `<th class="r num">${esc(r.end.slice(0, 7).replace("-", "/"))}<small class="src" title="${esc(r.src === "SEC"
      ? `SEC EDGAR ${r.form || ""} ${r.filed || ""} 申報${Object.keys(r.derived || {}).length ? `；推導：${Object.entries(r.derived).map(([k, x]) => `${k} ${x}`).join("、")}` : ""}` : "Yahoo Finance 報表")}">${r.src === "SEC" ? "SEC" : "Yahoo"}${Object.keys(r.derived || {}).length ? "・推導" : ""}</small></th>`).join("")}</tr></thead><tbody>
    ${row("營收", r => `<span class="num">${big(r.revenue)}</span>${chg(r.revenue_qoq, r.revenue_yoy)}`)}
    ${row("營收加速", r => `<span class="num ${cls(r.revenue_acc)}">${isNum(r.revenue_acc) ? pts(r.revenue_acc) : "-"}</span>`, "本季營收 YoY − 前季營收 YoY，單位為百分點；需要前一季的 YoY，所以要六季以上的資料")}
    ${row("毛利率", r => `<span class="num">${pct(r.gm)}</span><small class="${cls(r.gm_dq)}">${pts(r.gm_dq)}</small>`)}
    ${row("營業利益率", r => `<span class="num">${pct(r.om)}</span><small class="${cls(r.om_dq)}">${pts(r.om_dq)}</small>`)}
    ${row("營業利益", r => `<span class="num">${big(r.op)}</span>${chg(r.op_qoq, r.op_yoy)}`)}
    ${row("淨利", r => `<span class="num">${big(r.ni)}</span>${chg(r.ni_qoq, r.ni_yoy)}`, "含業外收益與一次性項目；看本業請看營業利益")}
    ${row("每股盈餘", r => `<span class="num">${fx(r.eps, 2)}</span>${chg(null, r.eps_yoy)}`)}
    ${row("一次性項目", r => `<span class="num">${big(r.unusual)}</span>`, "Yahoo 的 Total Unusual Items：處分、減損、投資評價等")}
    ${row("營業現金流", r => `<span class="num">${big(r.ocf)}</span>`)}
    ${row("資本支出", r => `<span class="num">${isNum(r.capex) ? big(-r.capex) : "-"}</span>`)}
    ${row("自由現金流", r => `<span class="num ${cls(r.fcf)}">${big(r.fcf)}</span><small>${isNum(r.fcf_m) ? `佔營收 ${pct(r.fcf_m, 0)}` : ""}</small>`)}
    ${row("現金", r => `<span class="num">${big(r.cash)}</span>`)}
    ${row("負債", r => `<span class="num">${big(r.debt)}</span>`)}
    ${row("存貨", r => `<span class="num">${big(r.inventory)}</span>${chg(r.inv_qoq, null)}`)}
  </tbody></table></div></section>
  ${sur.length ? `<section class="panel mt"><h2>財報 EPS 與股價反應<span class="hint">跳空＝財報後第一個開盤；5 天＝五個交易日後，都從財報前的收盤算</span></h2><div class="scroll"><table>
    <thead><tr><th>財報日</th><th class="r">EPS 預估</th><th class="r">實際</th><th class="r">差距</th><th class="r">開盤跳空</th><th class="r">當天</th><th class="r">5 天</th></tr></thead><tbody>
    ${sur.map(s => { const future = s.act == null && s.date >= now;
      return `<tr${future ? ' class="next-row"' : ""}><td class="num">${esc(s.date)}${future ? ' <span class="badge info">下一次</span>' : ""}</td><td class="r num">${fx(s.est, 2)}</td>
        <td class="r num">${s.act != null ? fx(s.act, 2) : future ? "尚未公布" : '<span class="hint">缺資料</span>'}</td><td class="r num ${cls(s.surprise)}">${s.act != null ? pct(s.surprise, 1, true) : "-"}</td>
        <td class="r num ${cls(s.gap)}">${pct(s.gap, 1, true)}</td><td class="r num ${cls(s.day)}">${pct(s.day, 1, true)}</td><td class="r num ${cls(s.d5)}">${pct(s.d5, 1, true)}</td></tr>`; }).join("")}
  </tbody></table></div></section>` : ""}
  ${est.length ? `<section class="panel mt"><h2>分析師預估與修正<span class="hint">EPS 預估和 30、90 天前比，看市場預期往哪邊走</span></h2><div class="scroll"><table class="qtab">
    <thead><tr><th>期間</th><th class="r">EPS 預估<small>低–高</small></th><th class="r">年增</th><th class="r">營收預估</th><th class="r">年增</th><th class="r">30 天上／下修</th><th class="r">vs 30 天前</th><th class="r">vs 90 天前</th></tr></thead><tbody>
    ${est.map(r => { const [m30, m90] = revs(r.period);
      return `<tr><td>${esc(r.label)}${r.n ? ` <span class="hint">${Math.round(r.n)} 位</span>` : ""}</td><td class="r num">${fx(r.eps, 2)}${isNum(r.eps_low) ? `<small>${fx(r.eps_low, 2)}–${fx(r.eps_high, 2)}</small>` : ""}</td>
        <td class="r num ${cls(r.eps_growth)}">${pct(r.eps_growth, 0, true)}</td><td class="r num">${big(r.rev)}</td><td class="r num ${cls(r.rev_growth)}">${pct(r.rev_growth, 0, true)}</td>
        <td class="r num">${isNum(r.up30) ? `<span class="up">${r.up30}</span>／<span class="down">${r.down30 ?? 0}</span>` : "-"}</td>
        <td class="r num ${cls(m30)}">${pct(m30, 1, true)}</td><td class="r num ${cls(m90)}">${pct(m90, 1, true)}</td></tr>`; }).join("")}
  </tbody></table></div></section>` : ""}
  ${d.ratings.length ? `<section class="panel mt"><h2>最近的分析師評等</h2><ul class="rate-list">${d.ratings.slice(0, 8).map(r => `<li><span class="num hint">${esc(r.date.slice(5).replace("-", "/"))}</span>
    <b>${esc(r.firm || "")}</b><span>${esc(r.action || "")} ${esc(r.to || "")}${r.from && r.from !== r.to ? `（原 ${esc(r.from)}）` : ""}</span>
    <span class="num r">${isNum(r.target) ? `目標 ${fx(r.target, 0)}${isNum(r.prior) && r.prior !== r.target ? ` <span class="hint">原 ${fx(r.prior, 0)}</span>` : ""}` : ""}</span></li>`).join("")}</ul></section>` : ""}
  <p class="note">資料來源：${sec ? "SEC EDGAR 申報（季度財報數字）與 Yahoo Finance（報價、預估、一次性項目）" : "Yahoo Finance 財報"}（原始報表數字，可能含一次性項目或會計調整）。更新時間 ${esc(d.asof.replace("T", " ").slice(0, 16))}。不構成投資建議。</p>`;
}

function drawFin(d) {
  const q = [...d.quarters].reverse(), x = q.map(r => r.end.slice(2, 7).replace("-", "/"));
  const base = t => ({ grid: { left: 6, right: 10, top: 28, bottom: 4, containLabel: true }, xAxis: { type: "category", data: x, ...axis(t) } });
  chart($("#c-rev"), t => ({ ...base(t), grid: { left: 6, right: 10, top: 14, bottom: 4, containLabel: true }, tooltip: tip(t, { axisPointer: { type: "shadow" }, valueFormatter: v => big(v) }),
    yAxis: { type: "value", ...axis(t), axisLabel: { color: t.muted, fontSize: 11, formatter: v => big(v) } },
    series: [{ name: "營收", type: "bar", data: q.map(r => r.revenue), barMaxWidth: 26, itemStyle: { color: t.s[0], borderRadius: [4, 4, 0, 0] } }] }));
  chart($("#c-mar"), t => ({ ...base(t), tooltip: tip(t, { valueFormatter: v => pct(v) }), legend: legend(t, { type: "plain", itemGap: 12 }),
    yAxis: { type: "value", ...axis(t), axisLabel: { color: t.muted, fontSize: 11, formatter: v => pct(v, 0) } },
    series: [["毛利率", "gm"], ["營業利益率", "om"], ["淨利率", "nm"]].map(([n, k], i) => line(n, q.map(r => r[k]), t.s[i], { showSymbol: true, symbolSize: 8 })) }));
}

/* chat: every turn runs Claude Code on this computer (see chat.py); the conversation per stock lives on the server */
const CHAT_QUICK = ["這檔最近有什麼事？", "這季財報的重點是什麼？", "毛利率和營業利益率為什麼變化？", "有沒有一次性項目或業外收益影響數字？", "跟同業比較成長和估值",
  "分析師預估最近怎麼修正？", "下次財報要注意什麼？", "照 Ora Probata 的規則，現在能進場嗎？", "用十一項指標看這檔：哪些有證據、哪些缺資料？"];

function md(src) {  // a small, safe Markdown subset: escape first, then paragraphs, lists, tables, headings, bold, code, links
  const inl = s => s.replace(/\[([^\]]+)\]\((https?:\/\/[^)\s]+)\)/g, '<a href="$2" target="_blank" rel="noopener">$1</a>')
    .replace(/(^|[\s（(：:])(https?:\/\/[^\s<)）]+)/g, '$1<a href="$2" target="_blank" rel="noopener">$2</a>')
    .replace(/\*\*([^*]+)\*\*/g, "<b>$1</b>").replace(/`([^`]+)`/g, "<code>$1</code>");
  const lines = esc(src).split("\n"), out = [];
  let para = [], i = 0;
  const flush = () => { if (para.length) out.push(`<p>${para.map(inl).join("<br>")}</p>`); para = []; };
  while (i < lines.length) {
    const ln = lines[i];
    if (/^\s*\|.*\|\s*$/.test(ln)) {  // a table: header, separator, rows
      flush();
      const rows = [];
      while (i < lines.length && /^\s*\|.*\|\s*$/.test(lines[i])) rows.push(lines[i++]);
      const cells = r => r.trim().replace(/^\||\|$/g, "").split("|").map(c => c.trim());
      const body = rows.filter(r => !/^\s*\|?\s*:?-{2,}/.test(r));
      out.push(`<table><thead><tr>${cells(body[0] || "").map(c => `<th>${inl(c)}</th>`).join("")}</tr></thead><tbody>${body.slice(1).map(r => `<tr>${cells(r).map(c => `<td>${inl(c)}</td>`).join("")}</tr>`).join("")}</tbody></table>`);
      continue;
    }
    const li = ln.match(/^(\s*)([-*•]|\d+\.)\s+(.*)$/);
    if (li) {
      flush();
      const ordered = /\d/.test(li[2]), items = [];
      while (i < lines.length) {
        const m = lines[i].match(/^(\s*)([-*•]|\d+\.)\s+(.*)$/);
        if (m && m[1].length >= 2 && items.length) { items.at(-1).sub.push(m[3]); i++; continue; }
        if (!m || m[1].length >= 2) break;
        items.push({ text: m[3], sub: [] }); i++;
      }
      const tag = ordered ? "ol" : "ul";
      out.push(`<${tag}>${items.map(it => `<li>${inl(it.text)}${it.sub.length ? `<ul>${it.sub.map(s => `<li>${inl(s)}</li>`).join("")}</ul>` : ""}</li>`).join("")}</${tag}>`);
      continue;
    }
    if (/^\s*(-{3,}|\*{3,}|_{3,})\s*$/.test(ln)) { flush(); out.push("<hr>"); i++; continue; }
    const h = ln.match(/^#{1,4}\s+(.*)$/);
    if (h) { flush(); out.push(`<h4>${inl(h[1])}</h4>`); i++; continue; }
    if (!ln.trim()) { flush(); i++; continue; }
    para.push(ln); i++;
  }
  flush();
  return out.join("");
}

const toolLine = s => `<div class="tool"><i class="ph ${s.startsWith("搜尋") ? "ph-magnifying-glass" : "ph-globe"}"></i><span>${esc(s)}</span></div>`;
function scrollChat(force) {
  const log = $("#chat-log");
  if (log && (force || log.scrollHeight - log.scrollTop - log.clientHeight < 120)) log.scrollTop = log.scrollHeight;
}
function msgHtml(role, text, tools = [], error = null, live = false) {
  return role === "user" ? `<div class="bubble">${esc(text)}</div>`
    : `<div class="tools">${(tools || []).map(toolLine).join("")}</div><div class="bubble md">${text ? md(text) : ""}</div>`
      + (live ? '<div class="status"><span class="dots" aria-hidden="true"></span><span class="st-txt">連線中</span></div>' : "")
      + (error ? `<div class="err-line"><i class="ph ph-warning-circle"></i><span>${esc(error)}</span></div>` : "");
}
function appendMsg(role, text, tools = [], error = null, live = false) {
  const log = $("#chat-log");
  if (!log) return null;
  const el = document.createElement("div");
  el.className = `msg ${role === "user" ? "me" : "ai"}`;
  el.innerHTML = msgHtml(role, text, tools, error, live);
  log.appendChild(el);
  scrollChat(true);
  return el;
}
const stamp = s => esc(String(s || "").slice(0, 16).replace("T", " "));
const fileChip = f => `<button type="button" class="chip file-chip" data-file="${esc(f)}" title="打開這段對話紀錄"><i class="ph ph-file-text"></i>${esc(f)}</button>`;
function noteCard(n) {  // the research note a conversation began from; each source file opens read-only
  const src = n.sources || [];
  return `<div class="msg note"><div class="note-head"><i class="ph ph-notebook"></i><b>研究筆記</b><span class="hint">自動統整・${stamp(n.at)}・不構成投資建議</span></div>
    <div class="bubble md">${md(n.text || "")}</div>
    <div class="note-src"><span class="hint">統整自 ${src.length} 段對話：</span>${src.map(fileChip).join("")}</div></div>`;
}
function chatHint(text) {
  $("#chat-log")?.insertAdjacentHTML("beforeend", `<div class="chat-hint"><i class="ph ph-notebook"></i><span>${esc(text)}</span></div>`);
  scrollChat(true);
}
const DUE_HINT = "對話已累積到統整門檻：下一則訊息會先把這些對話統整成研究筆記（約半分鐘到一分鐘），舊對話移到 old/，再帶最新資料開新對話。";

async function renderChat(t) {
  const wrap = $("#chat-wrap");
  if (!wrap) return;
  wrap.innerHTML = `<section class="panel chat"><div class="chat-head"><div class="chat-title"><h2><i class="ph ph-chats-circle"></i>和 Claude 討論 ${esc(t)}</h2>
      <span class="badge" id="chat-state">連線中</span></div>
      <div class="chat-actions"><button type="button" class="btn ghost sm" id="chat-files" hidden title="之前的對話：尚未統整的，和已統整進研究筆記、移到 old/ 的"><i class="ph ph-clock-counter-clockwise"></i>舊對話</button>
      <button type="button" class="btn ghost sm chat-close" id="chat-close" title="關閉對話，回到個股頁"><i class="ph ph-x"></i></button><button type="button" class="btn ghost sm" id="chat-new" title="開始新的對話：重新讀取最新財報；目前這段先放一邊，累積到門檻時會和其他舊對話一起自動統整成研究筆記"><i class="ph ph-plus"></i>新對話</button></div></div>
    <div class="chat-log" id="chat-log" aria-live="polite"></div>
    <div class="chat-quick" id="chat-quick">${CHAT_QUICK.map(x => `<button type="button" class="chip">${esc(x)}</button>`).join("")}</div>
    <form class="chat-form" id="chat-form"><textarea id="chat-in" rows="2" maxlength="4000" placeholder="問財報、數字變化、同業比較…"></textarea>
      <button type="submit" class="btn" id="chat-send"><i class="ph ph-paper-plane-right"></i><span>送出</span></button></form>
    <p class="note">Enter 送出，Shift+Enter 換行。由這台電腦上的 Claude Code 回答（用你的 Claude 訂閱），只能讀網路和系統整理的財報資料，不會動你的檔案或帳戶。不構成投資建議。</p></section>`;
  const input = $("#chat-in");
  $("#chat-close").onclick = () => wrap.classList.remove("open");
  $("#chat-form").onsubmit = e => { e.preventDefault(); if (S.chatRun[t]) return chatStop(t); const v = input.value; input.value = ""; chatSend(t, v); };
  input.onkeydown = e => { if (e.key === "Enter" && !e.shiftKey && !e.isComposing && e.keyCode !== 229) { e.preventDefault(); $("#chat-form").requestSubmit(); } };
  input.oninput = () => { input.style.height = "auto"; input.style.height = Math.min(160, input.scrollHeight) + "px"; };
  $("#chat-quick").onclick = e => { const b = e.target.closest(".chip"); if (b && !S.chatRun[t]) chatSend(t, b.textContent); };
  $("#chat-new").onclick = async () => {
    if (S.chatRun[t]) await chatStop(t);
    try { await api("/api/chat/reset", { t }); } catch (e) { toast(e.message, "ph-warning-circle"); return; }
    renderChat(t);
  };
  let h;
  try { h = await api(`/api/chat/history?t=${encodeURIComponent(t)}`); }
  catch (e) { h = { messages: [], available: false, error: e.message }; }
  if (!$("#chat-log") || $("#tk-fund")?.dataset.t !== t) return;
  const st = $("#chat-state");
  st.className = `badge ${h.available ? "ok" : "warn"}`;
  st.textContent = h.available ? (h.turns ? `續談中・第 ${h.turns} 輪` : "Claude Code 已就緒") : "找不到 Claude Code";
  if (h.limit) st.title = `尚未統整的對話：${h.volume} / ${h.limit} 輪。到了門檻，下一則訊息會先把它們統整成研究筆記，再帶最新資料開新對話。${usageLine(h.usage) ? `\n${usageLine(h.usage)}` : ""}`;
  if (h.note) $("#chat-log").insertAdjacentHTML("beforeend", noteCard(h.note));
  if (h.messages.length) h.messages.forEach(m => appendMsg(m.role, m.text, m.tools, m.error));
  else if (!h.note) chatIntro(t);
  if (h.limit && h.volume >= h.limit) chatHint(DUE_HINT);
  if (h.busy) appendMsg("assistant", "", [], "上一則回覆還在進行中，完成後會自動顯示。");
  const others = (h.files || []).filter(f => f.state !== "active"), fb = $("#chat-files");
  fb.hidden = !others.length;
  fb.onclick = () => openChatFiles(t, others, h.limit);
  setChatBusy(!!S.chatRun[t]);
}

function chatIntro(t) {
  appendMsg("assistant", `我會先讀 **${t}** 最近幾季的財報、分析師預估，以及 Ora Probata 的技術面和訊號狀態再回答。可以點下面的問題開始，或直接輸入；需要最新消息時我會上網查並附來源。`);
}

function setChatBusy(on) {
  const b = $("#chat-send");
  if (!b) return;
  b.classList.toggle("ghost", on);
  b.innerHTML = on ? '<i class="ph ph-stop"></i><span>停止</span>' : '<i class="ph ph-paper-plane-right"></i><span>送出</span>';
  $$("#chat-quick .chip").forEach(c => { c.disabled = on; });
}

async function chatStop(t) {
  S.chatRun[t]?.abort();
  try { await api("/api/chat/stop", { t }); } catch { /* already finished */ }
}

async function chatSend(t, text) {
  text = (text || "").trim();
  if (!text || S.chatRun[t]) return;
  const me = appendMsg("user", text);
  const el = appendMsg("assistant", "", [], null, true);
  const ctl = new AbortController();
  S.chatRun[t] = ctl; setChatBusy(true);  // per stock: a reply keeps streaming while another stock is open
  let acc = "", failed = null, finished = false, noted = false, due = false;
  const bubble = () => el && $(".bubble", el), status = s => { const x = el && $(".st-txt", el); if (x) x.textContent = s; };
  const paint = throttle(() => { const b = bubble(); if (b && b.isConnected) { b.innerHTML = md(acc); scrollChat(); } }, 60);
  try {
    const r = await fetch("/api/chat", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ t, message: text }), signal: ctl.signal });
    if (!r.ok) { const j = await r.json().catch(() => ({})); throw new Error(Array.isArray(j.detail) ? j.detail.map(x => x.msg).join("；") : j.detail || `伺服器錯誤 ${r.status}`); }
    const rd = r.body.getReader(), dec = new TextDecoder();
    let buf = "";
    for (;;) {
      const { value, done } = await rd.read();
      if (done) break;
      buf += dec.decode(value, { stream: true });
      let k;
      while ((k = buf.indexOf("\n\n")) >= 0) {
        const chunk = buf.slice(0, k); buf = buf.slice(k + 2);
        for (const ln of chunk.split("\n")) {
          if (!ln.startsWith("data: ")) continue;
          let ev; try { ev = JSON.parse(ln.slice(6)); } catch { continue; }
          if (ev.type === "delta") { acc += ev.text; status("回覆中"); paint(); }
          else if (ev.type === "tool") { el && $(".tools", el)?.insertAdjacentHTML("beforeend", toolLine(ev.text)); status("查資料中"); scrollChat(); }
          else if (ev.type === "status") status(ev.text);
          else if (ev.type === "start") status("思考中");
          else if (ev.type === "error") failed = ev.message;
          else if (ev.type === "done") { finished = ev.turns || true; due = !!ev.due; }
          else if (ev.type === "note") {  // this message first consolidated the old conversations: the log becomes the new conversation
            noted = true;
            const log = $("#chat-log");
            if (log && el?.isConnected) { log.innerHTML = noteCard(ev.note); log.append(...[me, el].filter(Boolean)); scrollChat(true); }
          }
        }
      }
    }
    if (!failed && !finished) failed = "連線中斷，回覆可能不完整";  // the server restarted or the stream was cut
  } catch (e) { failed = e.name === "AbortError" ? "已停止" : e.message; }
  delete S.chatRun[t];
  if (el && el.isConnected) {
    $(".status", el)?.remove();
    const b = bubble(); if (b) b.innerHTML = md(acc);
    if (failed) el.insertAdjacentHTML("beforeend", `<div class="err-line"><i class="ph ph-warning-circle"></i><span>${esc(failed)}</span></div>`);
    const st = $("#chat-state");
    if (st && !failed) { st.className = "badge ok"; st.textContent = typeof finished === "number" ? `續談中・第 ${finished} 輪` : "續談中"; }
    if (due && !failed) chatHint(DUE_HINT);
    scrollChat();
    setChatBusy(false);
    $("#chat-in")?.focus();
    if (noted) $("#chat-files").hidden = false;  // the consolidated conversations are in 舊對話 now
  } else if ($("#tk-fund")?.dataset.t === t) renderChat(t);  // came back to this stock mid-reply: show the finished reply
}

function chatDlg(title, body, back = "") {
  const dlg = $("#chatDlg");
  dlg.innerHTML = `<div class="dlg chat-dlg" tabindex="-1"><header>${back}<h2>${title}</h2>
    <button type="button" class="icon-btn" data-close aria-label="關閉"><i class="ph ph-x"></i></button></header><div class="dlg-body">${body}</div></div>`;
  if (!dlg.open) dlg.showModal();
  dlg.firstElementChild.focus();
  return dlg;
}

function openChatFiles(t, files, limit) {  // a stock's earlier conversations, newest first
  S.chatFiles = [t, files, limit];
  const label = { closed: ["尚未統整", "warn"], old: ["已統整", "ok"] };
  chatDlg(`${esc(t)} 的舊對話 <span class="hint">data/ai_chat/</span>`, `<ul class="file-list">${files.map(f => `<li><button type="button" class="file-row" data-file="${esc(f.name)}">
      <span class="badge ${label[f.state]?.[1] || ""}">${label[f.state]?.[0] || f.state}</span><span class="fname">${esc(f.name)}</span>
      <span class="hint">${stamp(f.started)}・${f.turns} 輪${f.seeded ? "・從研究筆記開始" : ""}</span></button></li>`).join("")}</ul>
    <p class="note">「已統整」的對話已寫進研究筆記並移到 old/ 資料夾；「尚未統整」的會在累積到 ${limit || "門檻"} 輪時，和目前的對話一起自動統整。</p>`);
}

async function openChatFile(name) {  // one conversation, read-only; a note inside it links to its own sources (lineage)
  const L = S.chatFiles, base = name.replace(/^old\//, "");
  const back = L && (base.startsWith(`${L[0]}-`) || base === `${L[0]}.jsonl`) ? '<button type="button" class="icon-btn" id="cf-back" aria-label="回到列表"><i class="ph ph-arrow-left"></i></button>' : "";
  const dlg = chatDlg(esc(name), `<div class="file-log">${skel(160)}</div>`, back);
  if (back) $("#cf-back").onclick = () => openChatFiles(...L);
  try {
    const d = await api(`/api/chat/file?name=${encodeURIComponent(name)}`);
    $(".file-log", dlg).innerHTML = d.messages.map(r => r.role === "note" ? noteCard(r)
      : `<div class="msg ${r.role === "user" ? "me" : "ai"}"><span class="msg-at">${stamp(r.at)}</span>${msgHtml(r.role, r.text, r.tools, r.error)}</div>`).join("")
      || '<p class="hint">這段對話是空的。</p>';
  } catch (e) { $(".file-log", dlg).innerHTML = errBox(e); }
}

/* 成長股報告: the ten-indicator report from the user's growth-stock-analyzer method, made on the server (see chat.py);
   the page polls while it runs. A research direction is research priority, never a trading signal. */
const GR_GATE = { graded: "可分級", provisional: "暫定", insufficient: "資料不足", blocked: "不給整體分級" };
const usageLine = u => {
  const w = (k, n) => isNum(u?.[k]?.utilization) ? `${n} ${Math.round(u[k].utilization * 100)}%` : null;
  const parts = [w("five_hour", "5 小時"), w("seven_day", "7 天")].filter(Boolean);
  return parts.length ? `Claude 用量：${parts.join("・")}${u.at ? `（${stamp(u.at)} 的讀數）` : ""}` : "";  // a snapshot from the last run, not live
};

async function renderReport(t, view) {
  clearTimeout(S.grPoll);
  if (!$("#gr-wrap") || $("#tk-fund")?.dataset.t !== t) return;
  let r = view;
  if (!r) {
    try { r = await api(`/api/report?t=${encodeURIComponent(t)}`); }
    catch (e) { if ($("#gr-wrap")) $("#gr-wrap").innerHTML = `<section class="panel gr">${errBox(e)}</section>`; return; }
  }
  const wrap = $("#gr-wrap");
  if (!wrap || $("#tk-fund")?.dataset.t !== t) return;  // another stock is open now
  const L = r.latest, j = r.job, run = j?.state === "running", sc = L?.score, dr = L?.direction;
  const act = run ? '<button type="button" class="btn ghost sm" id="gr-stop"><i class="ph ph-stop"></i>停止</button>'
    : `<button type="button" class="btn sm" id="gr-run" ${r.available ? "" : 'disabled title="這台電腦找不到 Claude Code"'}><i class="ph ph-play"></i>${L ? "重新產生" : "產生成長股報告"}</button>`;
  wrap.innerHTML = `<section class="panel gr">
    <div class="gr-head"><h2><i class="ph ph-plant"></i>成長股報告<span class="hint">十大指標＋新聞與議題・${esc(r.label)}</span></h2>
      <div class="chat-actions">${r.versions.length > 1 ? `<button type="button" class="btn ghost sm" id="gr-vers"><i class="ph ph-clock-counter-clockwise"></i>版本 ${r.versions.length}</button>` : ""}
        ${L ? `<button type="button" class="btn ghost sm" data-report="${esc(L.stamp)}" data-rt="${esc(t)}"><i class="ph ph-file-text"></i>完整報告</button>` : ""}${act}</div></div>
    ${usageLine(r.usage) ? `<p class="hint gr-usage">${esc(usageLine(r.usage))}</p>` : ""}
    ${L ? `<div class="gr-sum"><span class="badge gr-dir" title="研究方向，不是交易訊號；進出場只看 Ora Probata 的規則">研究方向：${esc(dr.final)}</span>
        <span class="hint">研究方向，不是交易訊號・${stamp(L.at)}・股價 ${fx(L.p0.price, 2)}</span></div>
      <ul class="gr-lights">${L.lights.map(x => { const ref = x.n === 11 && L.split.news?.role === "reference"; return `<li${ref ? ' class="ref"' : ""} title="${esc(`${x.n} ${x.name}：${x.status}（信心 ${x.conf}）${ref ? "・參考，不計入總分" : ""}`)}"><span>${x.light}</span><small>${x.n}</small></li>`; }).join("")}</ul>
      <p class="gr-score">覆蓋率 ${fx(sc.coverage, 0)}%${sc.show_total ? `・標準化 ${fx(sc.normalized, 1)}（${esc(sc.raw)}）` : ""}・研究分級 ${esc(sc.grade || GR_GATE[sc.gate] || sc.gate)}<small>（本方法新增規則・未經回測）</small></p>
      <p class="gr-split" title="scoring.md：基本面品質、價格吸引力、失效風險、新聞與議題分開說明。研究分級看全部指標合計，估值只占一項，所以公司品質好可以和「等待估值改善」並存。">分開看・基本面品質（1–8）${esc(L.split.quality_raw)}${L.split.quality == null ? "" : `（${fx(L.split.quality, 1)}）`}・價格吸引力（9）${L.split.price.light} ${esc(L.split.price.status)}・失效風險（10）${L.split.risk.light} ${esc(L.split.risk.status)}${L.split.news ? `・新聞與議題（11${L.split.news.role === "reference" ? "，參考不計分" : ""}）${L.split.news.light} ${esc(L.split.news.status)}` : ""}</p>
      ${dr.forced ? `<p class="hint">程式依覆蓋率門檻把研究方向改為資料不足（模型提議 ${esc(dr.proposed)}）。</p>` : ""}`
      : run ? "" : '<p class="hint">按一次，Claude 會依十大指標加上近期新聞與議題，查證 SEC 申報與網路來源並評分，約 3–8 分鐘，用你的 Claude 訂閱。成長率、利潤率與估值算式由程式計算，每次結果都存成一個版本。</p>'}
    ${run ? `<div class="gr-job"><div class="status"><span class="dots" aria-hidden="true"></span><span>${esc(j.phase)}・${j.elapsed} 秒</span></div>
        <div class="tools">${j.steps.map(toolLine).join("")}</div></div>`
      : j && j.state !== "done" && j.error ? `<div class="err-line"><i class="ph ph-warning-circle"></i><span>${esc(j.error)}</span></div>` : ""}
  </section>`;
  $("#gr-run", wrap)?.addEventListener("click", async () => {
    if (L && L.stamp.startsWith(today().replaceAll("-", "")) && !confirm("今天已經有一份成長股報告。再產生一次會用掉 Claude 訂閱的用量（約 3–8 分鐘），確定？")) return;
    let v;
    try { v = await api("/api/report", { t }); } catch (e) { toast(e.message, "ph-warning-circle"); }
    renderReport(t, v);
  });
  $("#gr-stop", wrap)?.addEventListener("click", async () => { await api("/api/report/stop", { t }).catch(() => {}); renderReport(t); });
  $("#gr-vers", wrap)?.addEventListener("click", () => openReports(t, r.versions));
  if (run) S.grPoll = setTimeout(() => renderReport(t), 2000);  // ends by itself when the job ends or another stock opens
}

function openReports(t, versions) {  // every saved version, newest first; each opens read-only with 上一版→本次
  chatDlg(`${esc(t)} 的成長股報告 <span class="hint">data/ai_chat/report/</span>`, `<ul class="file-list">${versions.map(v => `<li><button type="button" class="file-row" data-report="${esc(v.stamp)}" data-rt="${esc(t)}">
      <span class="badge">${esc(v.direction)}</span><span class="fname">${stamp(v.at)}</span>
      <span class="hint">覆蓋率 ${fx(v.coverage, 0)}%・${esc(v.grade || GR_GATE[v.gate] || v.gate)}</span></button></li>`).join("")}</ul>
    <p class="note">每次產生都存成一個不再修改的版本；打開一版會列出和上一版的差異。研究方向不是交易訊號。</p>`);
}

async function openReport(t, v) {  // one version, rendered on the server as Markdown in the report template's order
  const dlg = chatDlg(`${esc(t)} 成長股報告 <span class="hint">${esc(v)}</span>`, `<div class="file-log">${skel(320)}</div>`);
  try {
    const r = await api(`/api/report?t=${encodeURIComponent(t)}&v=${encodeURIComponent(v)}`);
    $(".file-log", dlg).innerHTML = `<div class="gr-report md">${md(r.report.markdown)}</div>`;
  } catch (e) { $(".file-log", dlg).innerHTML = errBox(e); }
}

function drawTicker() {
  const d = S.tk, c = d.chart;
  chart($("#c-tk"), t => {
    const grids = [{ top: 30, height: "46%" }, { top: "58%", height: "8%" }, { top: "69%", height: "8%" }, { top: "80%", height: "8%" }].map(g => ({ left: 28, right: 60, ...g }));
    const xa = grids.map((_, i) => ({ type: "category", data: c.dates, gridIndex: i, ...axis(t), axisLabel: { show: i === 3, color: t.muted, fontSize: 11 } }));
    const ya = grids.map((_, i) => ({ gridIndex: i, scale: true, position: "right", splitNumber: i ? 2 : 5, ...axis(t) }));
    ya[1] = { ...ya[1], axisLabel: { color: t.muted, fontSize: 11, formatter: v => compact.format(v) } };
    ya[2] = { ...ya[2], scale: false, min: 0, max: 100, interval: 50 };
    const near = [...d.levels.filter(l => l.kind === "res").slice(-2), ...d.levels.filter(l => l.kind === "sup").slice(0, 2)];
    const idx = new Map(c.dates.map((x, i) => [x, i]));
    const marks = d.setups.filter(s => S.mkOn.has(s.name)).map(s => {
      const pts = d.markers.filter(m => m.name === s.name && idx.has(m.date)).map(m => { const i = idx.get(m.date); return [m.date, s.side === "risk" ? c.h[i] * 1.02 : c.l[i] * 0.98]; });
      return { name: s.name, type: "scatter", data: pts, z: 6, symbol: s.side === "watch" ? "diamond" : "triangle", symbolRotate: s.side === "risk" ? 180 : 0, symbolSize: 10,
        itemStyle: { color: s.side === "long" ? t.up : s.side === "risk" ? t.down : t.accent, borderColor: t.surface, borderWidth: 1 } };
    });
    const win = { startValue: Math.max(0, c.dates.length - 130), endValue: c.dates.length - 1 };
    const hist = c.macd.map((v, i) => isNum(v) && isNum(c.macd_sig[i]) ? +(v - c.macd_sig[i]).toFixed(3) : null);
    return {
      tooltip: tip(t), axisPointer: { link: [{ xAxisIndex: "all" }] },
      legend: legend(t, { data: ["K 線", "20 日均線", "50 日均線", "200 日均線", "布林通道"], selected: { "布林通道": false } }),
      grid: grids, xAxis: xa, yAxis: ya,
      // more than ~150 candles turn into smeared one-pixel strokes: open on the last 130 sessions, drag/pinch/slider for the rest
      dataZoom: [{ type: "inside", xAxisIndex: [0, 1, 2, 3], ...win }, slider(t, { xAxisIndex: [0, 1, 2, 3], ...win, left: 28, right: 60 })],
      series: [
        { name: "K 線", type: "candlestick", barMaxWidth: 14, data: c.dates.map((_, i) => [c.o[i], c.c[i], c.l[i], c.h[i]]),
          itemStyle: { color: t.up, color0: t.down, borderColor: t.up, borderColor0: t.down },
          markLine: { silent: true, symbol: "none", data: near.map(l => ({ yAxis: l.price, lineStyle: { color: t.muted, type: "dashed", width: 1 },
            label: { formatter: `${l.kind === "res" ? "壓力" : "支撐"} ${fx(l.price)}`, position: l.kind === "res" ? "insideStartTop" : "insideStartBottom", color: t.text2, fontSize: 10 } })) } },
        line("20 日均線", c.sma20, t.s[0], { lineStyle: { width: 1.2, color: t.s[0] } }),
        line("50 日均線", c.sma50, t.s[1], { lineStyle: { width: 1.2, color: t.s[1] } }),
        line("200 日均線", c.sma200, t.s[2], { lineStyle: { width: 1.2, color: t.s[2] } }),
        { name: "布林通道", type: "line", data: c.bb_lo, stack: "bb", lineStyle: { opacity: 0 }, showSymbol: false, tooltip: { show: false }, itemStyle: { color: t.accent } },
        { name: "布林通道", type: "line", stack: "bb", lineStyle: { opacity: 0 }, showSymbol: false, tooltip: { show: false }, itemStyle: { color: t.accent }, areaStyle: { color: t.accent, opacity: 0.08 },
          data: c.bb_hi.map((h, i) => isNum(h) && isNum(c.bb_lo[i]) ? +(h - c.bb_lo[i]).toFixed(2) : null) },
        ...marks,
        { name: "成交量", type: "bar", xAxisIndex: 1, yAxisIndex: 1, data: c.v.map((v, i) => ({ value: v, itemStyle: { color: c.c[i] >= c.o[i] ? t.up : t.down, opacity: 0.55 } })) },
        line("RSI(14)", c.rsi, t.s[0], { xAxisIndex: 2, yAxisIndex: 2, lineStyle: { width: 1.2, color: t.s[0] },
          markLine: { silent: true, symbol: "none", label: { show: false }, lineStyle: { color: t.line2, type: "dashed" }, data: [{ yAxis: 30 }, { yAxis: 70 }] } }),
        { name: "MACD 柱", type: "bar", xAxisIndex: 3, yAxisIndex: 3, data: hist.map(v => ({ value: v, itemStyle: { color: v >= 0 ? t.up : t.down } })) },
        line("MACD", c.macd, t.s[0], { xAxisIndex: 3, yAxisIndex: 3, lineStyle: { width: 1.2, color: t.s[0] } }),
        line("訊號線", c.macd_sig, t.s[1], { xAxisIndex: 3, yAxisIndex: 3, lineStyle: { width: 1.2, color: t.s[1] } }),
      ],
      graphic: [["成交量", "58%"], ["RSI 14", "69%"], ["MACD 12/26/9", "80%"]].map(([text, top]) => ({ type: "text", left: 12, top, style: { text, fill: t.muted, fontSize: 11 } })),
    };
  });
}

function drawSeason() {
  const s = S.tk.season, months = Array.from({ length: 12 }, (_, i) => `${i + 1} 月`);
  const rows = [...s.years.map(String), "平均"];
  const data = [];
  s.matrix.forEach((row, yi) => row.forEach((v, mi) => isNum(v) && data.push([mi, yi, v])));
  s.avg.forEach((v, mi) => isNum(v) && data.push([mi, rows.length - 1, v, s.win[mi]]));
  const m = Math.min(0.15, Math.max(0.02, ...data.map(x => Math.abs(x[2]))));
  chart($("#c-season"), t => ({
    tooltip: { ...itemTip(t), formatter: p => p.value[1] === rows.length - 1 ? `${months[p.value[0]]} 平均 ${pct(p.value[2], 1, true)}<br>上漲機率 ${pct(p.value[3], 0)}` : `${rows[p.value[1]]} 年 ${months[p.value[0]]}<br>${pct(p.value[2], 1, true)}` },
    grid: { left: 52, right: 8, top: 8, bottom: 52 },
    xAxis: { type: "category", data: months, ...axis(t), splitLine: { show: false },
      axisLabel: { color: t.muted, fontSize: 10, interval: 0, formatter: (v, i) => i === s.month - 1 ? `{b|${v}}` : v, rich: { b: { color: t.accent, fontWeight: 700, fontSize: 10 } } } },
    yAxis: { type: "category", data: rows, inverse: true, ...axis(t), splitLine: { show: false } },
    visualMap: { min: -m, max: m, orient: "horizontal", left: "center", bottom: 0, itemHeight: 140, itemWidth: 10, calculable: false,
      text: [`+${(m * 100).toFixed(0)}%`, `-${(m * 100).toFixed(0)}%`], textStyle: { color: t.muted, fontSize: 10 }, inRange: { color: [t.down, t.mid, t.up] } },
    series: [{ type: "heatmap", data, itemStyle: { borderColor: t.surface, borderWidth: 2, borderRadius: 3 },
      label: { show: true, fontSize: 9, color: t.text, formatter: p => (p.value[2] * 100).toFixed(0) } }],
  }));
}

async function toggleWatch(t) {
  try {
    const s = S.settings || await api("/api/settings");
    const has = s.watchlist.includes(t);
    if (!has && s.watchlist.length >= 80) return toast("觀察清單最多 80 檔", "ph-warning-circle");
    S.settings = await api("/api/settings", { ...s, watchlist: has ? s.watchlist.filter(x => x !== t) : [...s.watchlist, t] }, "PUT");
    S.loaded.stocks = false;
    toast(has ? `已從觀察清單移除 ${t}` : `已把 ${t} 加入觀察清單，股票清單會一起列出`, has ? "ph-star" : "ph-star-fill");
    if (S.view === "ticker" && S.tk?.t === t) renderTicker();
  } catch (e) { toast(e.message, "ph-warning-circle"); }
}

/* ================================================================ paper trading */
const tokName = s => String(s || "").replace(/_USDT$/, "");
const bp = (x, d = 1) => isNum(x) ? `${x > 0 ? "+" : ""}${fx(x, d)} bp` : "-";
const dayFmt = s => new Date(s + "T12:00:00").toLocaleDateString("zh-TW", { month: "numeric", day: "numeric", weekday: "short" });
const timeFmt = s => new Date(s).toLocaleString("zh-TW", { month: "numeric", day: "numeric", hour: "2-digit", minute: "2-digit", hour12: false });

async function loadPaper(silent = false) {
  const out = $("#v-paper");
  if (!silent || !S.paper) out.innerHTML = skel(64, 90, 380, 260);
  try { S.paper = await api("/api/paper"); }
  catch (e) { out.innerHTML = errBox(e); return; }
  renderPaper();
  setFresh(`Pionex 報價 ${new Date().toLocaleTimeString("zh-TW", { hour: "2-digit", minute: "2-digit", hour12: false })} 更新`);
  if (!S.paperR) api("/api/paper/research").then(r => { S.paperR = r; renderResearch(); }).catch(e => { const el = $("#p-research"); if (el) el.innerHTML = errBox(e); });
}

function renderPaper() {
  const p = S.paper, out = $("#v-paper");
  out.innerHTML = `
  <div class="head"><div><h1>趨勢動能前五</h1><p class="sub">策略「趨勢動能前五」：每月最後一個交易日收盤後，計算每檔代幣 1、3、6、12 個月報酬的平均，買進分數為正的前 5 名，各配 20%，其餘留在 USDT。成交依 Pionex 即時盤口逐檔模擬，含 0.05% 手續費。</p></div>
    <div class="head-actions"><span class="pill"><span class="live" aria-hidden="true"></span>Pionex 即時盤口 · ${p.latency_ms} ms</span>
      ${p.started ? '<button class="btn ghost" data-act="restart"><i class="ph ph-arrow-counter-clockwise"></i>重新開始</button>' : ""}</div></div>
  ${p.started ? paperLive(p) : paperIntro(p)}
  <div id="p-research">${S.paperR ? "" : skel(90, 440)}</div>
  ${pionexPanel(p)}`;
  out.onclick = paperAction;
  $("#paperStart")?.addEventListener("submit", startPaper);
  if (p.started) drawPaperCurve();
  if (S.paperR) renderResearch();
  if (S.loaded.sim) renderSimHead();
}

function sigTable(sig) {
  return `<div class="scroll"><table class="sigt"><thead><tr><th>代幣</th><th class="r">動能分數</th><th class="r">1・3・6・12 月報酬</th><th class="r">配置</th></tr></thead><tbody>
    ${sig.rows.map(r => `<tr class="${r.w ? "" : "dim"}"><td><span class="tk" data-open="${esc(r.t)}">${esc(r.token)}</span><div class="hint">${esc(r.name)}</div></td>
      <td class="r num ${cls(r.score)}">${pct(r.score, 1, true)}</td><td class="r num rets">${r.rets.map(x => `<span class="${cls(x)}">${pct(x, 0, true)}</span>`).join("")}</td>
      <td class="r">${r.w ? `<span class="badge info">${pct(r.w, 0)}</span>` : '<span class="hint">-</span>'}</td></tr>`).join("")}</tbody></table></div>`;
}

function paperIntro(p) {
  const pv = p.preview;
  return `<section class="panel"><div class="start-grid">
    <div><h2>開始模擬</h2>
      <p class="lead">按下開始後，系統會用最新收盤訊號在 Pionex 盤口模擬建倉。之後每分鐘檢查一次：月底自動調倉，盤口太薄就等造市商回來，每 30 分鐘記錄一次淨值。</p>
      <p class="hint">伺服器要保持執行（./start.sh）。關掉期間不會交易，重新開啟後會接續處理。</p>
      <form id="paperStart" class="inline-form"><div class="field"><label for="pp-c">起始資金（USDT）</label><input id="pp-c" type="number" min="1000" step="1000" value="100000" required></div>
        <button class="btn"><i class="ph ph-play"></i>開始模擬</button></form></div>
    <div><h2>如果現在建倉${pv ? `<span class="hint">${esc(pv.date)} 收盤訊號</span>` : ""}</h2>${pv ? sigTable(pv) : '<p class="hint">行情暫時取不到，請稍後再試。</p>'}</div>
  </div></section>`;
}

function paperLive(p) {
  const ex = isNum(p.bench) ? p.total - p.bench : null;
  return `<div class="kpi-row">
    ${kpi("帳戶淨值", `<span id="pp-eq">${money(p.equity)}</span>`, `起始 ${money(p.capital)}・<span class="live-dot" title="每秒用交易所報價更新"></span>即時`)}${kpi("總報酬", `<span id="pp-tot" class="${cls(p.total)}">${pct(p.total, 2, true)}</span>`, `同期 SPY ${pct(p.bench, 2, true)}`)}
    ${kpi("超額報酬", pct(ex, 2, true), "相對 SPYX", cls(ex))}${kpi("最大回撤", pct(p.mdd, 2), "", p.mdd < -0.1 ? "down" : "")}
    ${kpi("現金 USDT", money(p.cash), pct(p.cash / p.equity, 1))}${kpi("手續費", money(p.fees, "USD", 2), `${p.fills.length} 筆成交`)}
    ${kpi("下次調倉", dayFmt(p.next_rebalance), "收盤後自動執行")}</div>
  <div class="grid g-2">
    <section class="panel fill"><h2>淨值走勢<span class="hint">自 ${esc(timeFmt(p.inception))} 起，每 30 分鐘記錄</span></h2><div id="c-paper" class="chart"></div></section>
    <section class="panel"><h2>持股訊號${p.signal ? `<span class="hint">${esc(p.signal.date)} 收盤</span>` : ""}</h2>${p.signal ? sigTable(p.signal) : '<p class="hint">等待第一次訊號。</p>'}</section>
  </div>
  <section class="panel mt"><h2>持倉</h2>${posTablePaper(p)}</section>
  <section class="panel mt"><h2>委託與成交</h2>${orderPanel(p)}</section>`;
}

function posTablePaper(p) {
  if (!p.positions.length) return `<p class="hint">目前沒有持倉${p.pending.length ? "，委託正在等待成交" : ""}。</p>`;
  return `<div class="scroll"><table><thead><tr><th>代幣</th><th class="r">數量</th><th class="r">成本</th><th class="r">現價（中價）</th><th class="r">市值</th><th class="r">權重</th><th class="r">損益</th><th class="r">買賣價差</th></tr></thead><tbody>
    ${p.positions.map(r => `<tr data-pos="${esc(r.token)}"><td><span class="tk" data-open="${esc(r.t)}">${esc(tokName(r.token))}</span> <span class="hint">${esc(r.name)}</span></td>
      <td class="r num">${fx(r.qty, 4)}</td><td class="r num">${fx(r.cost)}</td><td class="r num lmid">${fx(r.mid)}</td><td class="r num lval">${money(r.value)}</td>
      <td class="r num lw">${pct(r.w, 1)}</td><td class="r num lpnl ${cls(r.pnl)}">${smoney(r.pnl, "USD", 2)}<div class="hint">${pct(r.pnl_pct, 2, true)}</div></td>
      <td class="r num">${isNum(r.spread) ? bp(r.spread * 1e4).replace("+", "") : "-"}</td></tr>`).join("")}</tbody></table></div>`;
}

function orderPanel(p) {
  const pend = p.pending.map(o => `<div class="pend-row"><span class="badge warn"><i class="ph ph-hourglass"></i>${o.side === "BUY" ? "買進" : "賣出"} ${esc(tokName(o.token))}</span>
    <span class="num">${o.side === "BUY" ? money(o.usd) : fx(o.qty, 4) + " 單位"}</span><span class="hint">${esc(o.wait || "等待下一次檢查")}</span></div>`).join("");
  const fills = p.fills.length ? `<div class="scroll" style="max-height:380px"><table><thead><tr><th>時間</th><th>代幣</th><th>方向</th><th class="r">數量</th><th class="r">成交價</th><th class="r">滑價</th><th class="r">手續費</th><th>原因</th></tr></thead><tbody>
    ${p.fills.map(f => `<tr><td class="num">${esc(timeFmt(f.t))}</td><td><b>${esc(tokName(f.token))}</b></td><td class="${f.side === "BUY" ? "up" : "down"}">${f.side === "BUY" ? "買進" : "賣出"}</td>
      <td class="r num">${fx(f.qty, 4)}</td><td class="r num">${fx(f.px)}</td><td class="r num">${bp(f.slip_bp)}</td><td class="r num">${money(f.fee, "USD", 2)}</td><td class="hint">${esc(f.why)}</td></tr>`).join("")}</tbody></table></div>` : '<p class="hint">還沒有成交紀錄。</p>';
  return (pend ? `<div class="pend">${pend}</div>` : "") + fills;
}

function drawPaperCurve() {
  const c = S.paper.curve, pts = arr => c.t.map((x, i) => [x, arr[i]]), few = c.t.length < 4;
  chart($("#c-paper"), t => ({
    tooltip: tip(t, { valueFormatter: v => isNum(v) ? pct(v - 1, 2, true) : "-" }), legend: legend(t, { data: ["模擬帳戶", "SPY 代幣"] }),
    grid: { left: 58, right: 16, top: 30, bottom: 28 },
    xAxis: { type: "time", ...axis(t), splitLine: { show: false } },
    yAxis: { scale: true, ...axis(t), axisLabel: { color: t.muted, fontSize: 11, formatter: v => pct(v - 1, 2, true) } },
    series: [line("模擬帳戶", pts(c.eq), t.s[0], { showSymbol: few, symbolSize: 7 }),
      line("SPY 代幣", pts(c.spy), t.muted, { lineStyle: { width: 1.5, color: t.muted }, showSymbol: few, symbolSize: 6 })],
  }));
}

async function startPaper(e) {
  e.preventDefault();
  const btn = e.submitter || $("#paperStart .btn"); btn.disabled = true;
  try {
    S.paper = await api("/api/paper/start", { capital: +$("#pp-c").value });
    renderPaper();
    toast(`已開始模擬：成交 ${S.paper.fills.length} 筆，${S.paper.pending.length} 筆等待流動性`, "ph-robot", 6000);
  } catch (err) { toast(err.message, "ph-warning-circle"); btn.disabled = false; }
}

async function paperAction(e) {
  const b = e.target.closest("[data-act]");
  if (!b || b.dataset.act !== "restart") return;
  if (b.dataset.armed !== "1") {
    b.dataset.armed = "1"; b.innerHTML = '<i class="ph ph-warning"></i>確定清除紀錄並重新開始？'; b.classList.add("danger");
    setTimeout(() => { if (!b.isConnected) return; b.dataset.armed = ""; b.innerHTML = '<i class="ph ph-arrow-counter-clockwise"></i>重新開始'; b.classList.remove("danger"); }, 4000);
    return;
  }
  b.disabled = true;
  try { S.paper = await api("/api/paper/start", { capital: S.paper.capital }); renderPaper(); toast("模擬帳戶已重新開始", "ph-arrow-counter-clockwise"); }
  catch (err) { toast(err.message, "ph-warning-circle"); b.disabled = false; }
}

function renderResearch() {
  const el = $("#p-research"), r = S.paperR;
  if (!el || !r) return;
  const s = r.stats, R = r.research, X = R.replay;
  el.innerHTML = `
  <div class="sec-head"><h2 class="sec"><i class="ph ph-flask"></i>策略研究</h2><p class="sub">${esc(r.start)} 到 ${esc(r.end)} 回測，月底收盤成交，每次換手扣 0.1%（手續費加滑價）。下面也列出換股票池、換執行方式之後的結果，以及沒被採用的方法。</p></div>
  <div class="kpi-row">
    ${kpi("回測年化", pct(s.strat.cagr, 1, true), `SPY ${pct(s.spy.cagr, 1, true)}・QQQ ${pct(s.qqq.cagr, 1, true)}`, "up")}${kpi("夏普值", fx(s.strat.sharpe), `SPY ${fx(s.spy.sharpe)}・QQQ ${fx(s.qqq.sharpe)}`)}
    ${kpi("最大回撤", pct(s.strat.mdd, 1), `SPY ${pct(s.spy.mdd, 1)}・QQQ ${pct(s.qqq.mdd, 1)}`)}${kpi("年化波動", pct(s.strat.vol, 1), `SPY ${pct(s.spy.vol, 1)}`)}
    ${kpi("年換手", `${fx(r.turnover, 1)} 倍`, `成本約每年 ${pct(r.turnover * 0.001, 1)}`)}</div>
  <div class="grid g-32">
    <section class="panel"><h2>權益曲線<span class="hint">起始 = 1，對數座標</span></h2><div id="c-mom" class="chart" style="height:440px"></div></section>
    <section class="panel"><h2>各年度報酬</h2><div id="c-years" class="chart" style="height:440px"></div></section></div>
  <div class="grid g-2 mt">
    <section class="panel"><h2>換一組股票池還有效嗎？</h2>${robustTable(R)}
      <p class="note">「有偏差」代表名單是現在才挑的：Pionex 上架的都是近年最紅的股票，回測自然好看。「無偏差」是當年就能取得的名單，最接近未來真實的表現。</p></section>
    <section class="panel"><h2>老實說：可以期待多少</h2>
      <div class="callout">${honest(R)}</div>
      <h3 class="mt">用 Pionex 代幣真實價格重播最近一年</h3>
      <p class="lead-sm">${esc(X.start)} 到 ${esc(X.end)}，以每天 16:00（美東）的代幣成交價執行：代幣 <b class="up">${pct(X.token, 1, true)}</b>，正股模型 ${pct(X.model, 1, true)}，SPY ${pct(X.spy, 1, true)}。兩者每日差距只有 ${fx(X.track_bp, 1)} bp，代表在 Pionex 執行和回測幾乎一致。這段期間包含在研究資料內，只能證明執行可行，不能證明未來會賺。</p>
      <h3 class="mt">試過但沒採用</h3>
      <dl class="rej">${R.rejected.map(([k, v]) => `<dt>${esc(k)}</dt><dd>${esc(v)}</dd>`).join("")}</dl></section></div>
  <section class="panel mt"><h2>最近 24 個月的持股<span class="hint">每欄是當月月底選出、下個月持有的代幣</span></h2>${picksStrip(r.picks)}</section>`;
  drawMom(); drawYears();
}

function honest(R) {
  const u = R.universes.filter(x => !x.bias), sg = (x, d) => (x > 0 ? "+" : "") + fx(x, d);
  const rng = (f, d) => { const v = u.map(f); return `${sg(Math.min(...v), d)} 到 ${sg(Math.max(...v), d)}`; };
  const allMdd = u.every(x => x.mdd > x.spy_mdd);
  return `代幣池 ${pct(R.universes[0].cagr, 1)} 的年化含有事後選股偏差。${u.length} 組無偏差名單裡，同一套規則的夏普值和 SPY 相差 ${rng(x => x.sharpe - x.spy_sharpe, 2)}，`
    + `年化相差 ${rng(x => (x.cagr - x.spy_cagr) * 100, 1)} 個百分點${allMdd ? "，最大回撤全部比較小" : ""}。合理預期是「報酬和大盤差不多、下跌時跌得比較少」，而不是每年 30%。它在多策略組合裡的角色是穩定、和加密貨幣不相關的那一半。`;
}

function robustTable(R) {
  return `<div class="scroll"><table class="cmp"><thead><tr><th>股票池</th><th class="r">起始</th><th class="r">年化</th><th class="r">SPY</th><th class="r">夏普</th><th class="r">SPY</th><th class="r">回撤</th><th class="r">SPY</th></tr></thead><tbody>
    ${R.universes.map(u => `<tr><td class="wrap-sm">${esc(u.name)}<div>${u.bias ? '<span class="badge warn">有偏差</span>' : '<span class="badge ok">無偏差</span>'}</div></td><td class="r num">${u.since}</td>
      <td class="r num ${u.cagr > u.spy_cagr ? "win" : ""}">${pct(u.cagr, 1)}</td><td class="r num">${pct(u.spy_cagr, 1)}</td>
      <td class="r num ${u.sharpe > u.spy_sharpe ? "win" : ""}">${fx(u.sharpe)}</td><td class="r num">${fx(u.spy_sharpe)}</td>
      <td class="r num ${u.mdd > u.spy_mdd ? "win" : ""}">${pct(u.mdd, 0)}</td><td class="r num">${pct(u.spy_mdd, 0)}</td></tr>`).join("")}</tbody></table></div>`;
}

function picksStrip(picks) {
  const toks = (S.paper?.tokens || []).map(x => [x.t, x.token]);
  return `<div class="scroll"><table class="strip"><thead><tr><th></th>${picks.map(p => `<th>${esc(p.d.slice(2).replace("-", "/"))}</th>`).join("")}</tr></thead><tbody>
    ${toks.map(([t, tok]) => `<tr><th>${esc(tokName(tok))}</th>${picks.map(p => { const on = p.t.includes(t); return `<td><span class="${on ? "on" : ""}" title="${esc(p.d)} ${on ? "持有" : "未持有"} ${esc(tokName(tok))}"></span></td>`; }).join("")}</tr>`).join("")}</tbody></table></div>`;
}

function drawMom() {
  const r = S.paperR, lo = Math.min(...[...r.strat, ...r.spy, ...r.qqq].filter(isNum));
  chart($("#c-mom"), t => ({
    tooltip: tip(t, { formatter: ps => `${ps[0].axisValue}${ps.map(p => `<br>${p.marker}${p.seriesName} <b>${p.seriesName === "策略回撤" ? pct(p.value, 1) : fx(p.value, 2) + " 倍"}</b>`).join("")}` }),
    legend: legend(t, { data: ["趨勢動能前五", "QQQ", "SPY"] }), axisPointer: { link: [{ xAxisIndex: "all" }] },
    grid: [{ left: 52, right: 16, top: 30, height: "62%" }, { left: 52, right: 16, top: "78%", height: "17%" }],
    xAxis: [0, 1].map(i => ({ type: "category", data: r.dates, gridIndex: i, boundaryGap: false, ...axis(t), axisLabel: { show: i === 1, color: t.muted, fontSize: 11 } })),
    yAxis: [{ type: "log", min: +(lo * 0.9).toPrecision(2), ...axis(t), axisLabel: { color: t.muted, fontSize: 11, formatter: v => v + "x" } },
      { gridIndex: 1, splitNumber: 2, ...axis(t), axisLabel: { color: t.muted, fontSize: 11, formatter: v => (v * 100).toFixed(0) + "%" } }],
    dataZoom: [{ type: "inside", xAxisIndex: [0, 1] }],
    series: [line("趨勢動能前五", r.strat, t.s[0]), line("QQQ", r.qqq, t.s[1], { lineStyle: { width: 1.5, color: t.s[1] } }),
      line("SPY", r.spy, t.muted, { lineStyle: { width: 1.5, color: t.muted } }),
      line("策略回撤", r.dd, t.down, { xAxisIndex: 1, yAxisIndex: 1, lineStyle: { width: 1, color: t.down }, areaStyle: { color: t.down, opacity: 0.15 } })],
  }));
}

function drawYears() {
  const ys = S.paperR.years;
  chart($("#c-years"), t => ({
    tooltip: tip(t, { axisPointer: { type: "shadow" }, valueFormatter: v => pct(v, 1, true) }), legend: legend(t, { data: ["趨勢動能前五", "SPY"] }),
    grid: { left: 44, right: 12, top: 30, bottom: 24 },
    yAxis: { type: "category", data: ys.map(y => String(y.y)), inverse: true, ...axis(t), splitLine: { show: false } },
    xAxis: { ...axis(t), axisLabel: { color: t.muted, fontSize: 11, formatter: v => (v * 100).toFixed(0) + "%" } },
    series: [{ name: "趨勢動能前五", type: "bar", data: ys.map(y => y.strat), barGap: "15%", barCategoryGap: "30%", itemStyle: { color: t.s[0], borderRadius: 2 } },
      { name: "SPY", type: "bar", data: ys.map(y => y.spy), itemStyle: { color: t.muted, borderRadius: 2 } }],
  }));
}

function pionexPanel(p) {
  return `<div class="sec-head"><h2 class="sec"><i class="ph ph-plugs-connected"></i>Pionex 連線</h2></div>
  <div class="grid g-32">
    <section class="panel"><h2>美股代幣即時盤口<span class="hint">對照正股最近收盤</span></h2><div class="scroll"><table><thead><tr><th>代幣</th><th class="r">買價</th><th class="r">賣價</th><th class="r">價差</th><th class="r">24 小時成交額</th><th class="r">正股收盤</th><th class="r">溢價</th></tr></thead><tbody>
      ${p.tokens.map(x => `<tr><td><span class="tk" data-open="${esc(x.t)}">${esc(tokName(x.token))}</span> <span class="hint">${esc(x.name)}</span></td>
        <td class="r num">${fx(x.bid)}</td><td class="r num">${fx(x.ask)}</td><td class="r num ${x.spread > 0.003 ? "down" : ""}">${bp(x.spread * 1e4).replace("+", "")}</td>
        <td class="r num">${isNum(x.vol24) ? "$" + compact.format(x.vol24) : "-"}</td><td class="r num">${fx(x.under)}</td><td class="r num ${cls(x.prem_bp)}">${bp(x.prem_bp)}</td></tr>`).join("")}</tbody></table></div>
      <p class="note">溢價 = 代幣中價 ÷ 正股最近收盤 − 1。週末與盤後的溢價是代幣自己的漲跌，美股開盤後會收斂。價差超過 30 bp 時模擬交易會先等待，不在薄盤口成交。PAXG 是 1 盎司實體黃金，走勢對應 GLD 但價格不同，不計溢價。</p></section>
    <section class="panel"><h2>實盤串接</h2><ol class="steps">
      <li><b>可以串。</b>Pionex 官方 API 支援現貨下單，這 11 檔美股代幣都是現貨，可以用 API 自動交易。138 檔美股永續合約目前不開放 API 下單。</li>
      <li><b>需要你的 API Key。</b>在 Pionex 建立金鑰時只開「交易」權限，不要開提現，並綁定這台電腦的 IP。金鑰只存在你的電腦。</li>
      <li><b>先模擬再上線。</b>專業流程是先跑 2 到 4 週模擬，確認月底調倉的成交價和滑價符合預期，再用小資金實盤。</li>
      <li><b>目前狀態：</b>只讀取公開行情，沒有連到你的帳戶，也不會送出任何真實訂單。</li></ol></section></div>`;
}

/* ================================================================ strategy bots */
const expoTxt = x => !isNum(x) || Math.abs(x) < 0.01 ? "空手" : x > 0 ? `做多 ${fx(x, 2)} 倍` : `做空 ${fx(-x, 2)} 倍`;
const expoCls = x => !isNum(x) || Math.abs(x) < 0.01 ? "" : x > 0 ? "up" : "down";

async function loadBots(silent = false) {
  const out = $("#v-bots");
  if (!silent || !S.bots) out.innerHTML = skel(64, 90, 420, 420, 420);
  try { S.bots = await api("/api/bots"); }
  catch (e) { out.innerHTML = errBox(e); return; }
  renderBots();
  setFresh(`Pionex 合約報價 ${new Date().toLocaleTimeString("zh-TW", { hour: "2-digit", minute: "2-digit", hour12: false })} 更新`);
  if (!S.botsR) api("/api/bots/research").then(r => { S.botsR = r; renderBots(); }).catch(e => toast(e.message, "ph-warning-circle"));
}

function renderBots() {
  const d = S.bots, live = d.bots.filter(b => b.started), out = $("#v-bots");
  const tot = live.reduce((a, b) => ({ eq: a.eq + b.equity, cap: a.cap + b.capital, fund: a.fund + b.funding, fee: a.fee + b.fees }), { eq: 0, cap: 0, fund: 0, fee: 0 });
  out.innerHTML = `
  <div class="head"><div><h1>策略機器人</h1><p class="sub">BTC、LITE（Lumentum）、MU（美光）各自研究出一套策略，在 Pionex 永續合約上模擬交易。成交照即時盤口逐檔計算，手續費 0.05%，資金費率照 Pionex 每一期實際收取。</p></div>
    <div class="head-actions">${live.length < d.bots.length ? `<button class="btn" data-act="start-all"><i class="ph ph-play"></i>全部啟動（每個 10,000 USDT）</button>` : ""}</div></div>
  ${live.length ? `<div class="kpi-row">${kpi("機器人淨值合計", money(tot.eq), `起始 ${money(tot.cap)}`)}${kpi("合計報酬", pct(tot.eq / tot.cap - 1, 2, true), "", cls(tot.eq - tot.cap))}
    ${kpi("資金費", smoney(-tot.fund, "USD", 2), tot.fund > 0 ? "做多付出" : tot.fund < 0 ? "做空收到" : "")}${kpi("手續費", money(tot.fee, "USD", 2))}${kpi("運作中", `${live.length} / ${d.bots.length}`)}</div>` : ""}
  ${d.bots.map(botCard).join("")}
  <section class="panel mt"><h2>怎麼選出這三套策略</h2><ol class="steps">
    <li><b>候選很多。</b>每檔測了均線、均線交叉、通道突破、動能、RSI(2) 低接、布林通道、順勢加低接、波動率控制部位、只在空頭時放空，加上 1 倍與 2 倍槓桿，BTC 184 組、LITE 與 MU 各 136 組。</li>
    <li><b>成本照實際算。</b>每次換倉扣手續費加滑價，持有合約期間照 Pionex 實際資金費率付費（BTC 約年化 7%、LITE 約 12%、MU 約 15%），合約上市前用平均費率。</li>
    <li><b>兩關都要過。</b>長期（扣掉最近一年）的夏普值要勝過持有，近一年要保住大部分漲幅（BTC 則是要勝過持有），長期最大回撤不能比 −75% 更糟。通過的組合裡選全期間夏普值最高的。</li>
    <li><b>為什麼不用 2 倍槓桿。</b>近一年報酬最高的都是 2 倍槓桿版本（LITE +1,351%、MU +1,271%），但同一組設定在長期回測裡的最大回撤是 −84% 到 −99.9%，等於爆倉，不採用。</li></ol></section>`;
  out.onclick = botAction;
  for (const b of d.bots) { if (S.botsR?.[b.id]) drawBot(b.id); }
  if (S.loaded.sim) renderSimHead();
}

function botCard(b) {
  const r = S.botsR?.[b.id], R = b.research, q = b.quote;
  const ly = r?.ly, lr = r?.lr;
  const row = (k, a, z, f, better = 1) => `<tr><td>${k}</td><td class="r num ${isNum(a) && isNum(z) && a * better > z * better ? "win" : ""}">${f(a)}</td><td class="r num">${f(z)}</td></tr>`;
  const research = r ? `<table class="cmp"><thead><tr><th></th><th class="r">策略</th><th class="r">持有</th></tr></thead><tbody>
      ${row("近一年報酬", ly.strat.total, ly.bh.total, v => pct(v, 1, true))}${row("近一年最大回撤", ly.strat.mdd, ly.bh.mdd, v => pct(v, 1))}
      ${row(`長期年化（${lr.since.slice(0, 4)}–${lr.until.slice(0, 4)}）`, lr.strat.cagr, lr.bh.cagr, v => pct(v, 1, true))}${row("長期夏普值", lr.strat.sharpe, lr.bh.sharpe, v => fx(v))}
      ${row("長期最大回撤", lr.strat.mdd, lr.bh.mdd, v => pct(v, 0))}</tbody></table>
      <p class="note">近一年進出場 ${r.trades} 次${isNum(r.funding_yr) ? `，合約資金費率平均年化 ${pct(r.funding_yr, 1)}` : ""}。「持有」${b.id === "btc" ? "是買現貨不動" : "是一直持有合約（含資金費）"}。</p>` : skel(180);
  const read = b.reading || r?.reading;
  const acct = b.started ? `<div class="bot-acct" data-bot="${b.id}">
      <div class="kpis kpis-3">${kpi("模擬淨值", `<span class="b-eq">${money(b.equity, "USD", 0)}</span>`, `起始 ${money(b.capital)}・<span class="live-dot" title="每秒用交易所報價更新"></span>即時`)}${kpi("報酬", `<span class="b-tot ${cls(b.total)}">${pct(b.total, 2, true)}</span>`, `同期持有 ${pct(b.hold, 2, true)}`)}
        ${kpi("目前部位", `<span class="${expoCls(b.expo)}">${expoTxt(b.expo)}</span>`, b.qty ? `${fx(Math.abs(b.qty), 4)} 單位 @ ${fx(b.avg)}` : "等待訊號")}
        ${kpi("未實現損益", `<span class="b-un ${cls(b.unreal)}">${smoney(b.unreal, "USD", 2)}</span>`)}${kpi("資金費", smoney(-b.funding, "USD", 2), b.funding > 0 ? "已付出" : b.funding < 0 ? "已收到" : "")}${kpi("手續費", money(b.fees, "USD", 2))}</div>
      ${b.pending.map(o => `<div class="pend-row"><span class="badge warn"><i class="ph ph-hourglass"></i>${o.side === "BUY" ? "買進" : "賣出"} ${fx(o.qty, 4)}</span><span class="hint">${esc(o.wait || "等待下一次檢查")}</span></div>`).join("")}
      ${b.fills.length ? `<div class="scroll"><table><thead><tr><th>時間</th><th>成交</th><th class="r">滑價</th></tr></thead><tbody>
        ${b.fills.slice(0, 5).map(f => `<tr title="${esc(f.why)}"><td class="num">${esc(timeFmt(f.t))}</td><td><span class="${f.side === "BUY" ? "up" : "down"}">${f.side === "BUY" ? "買進" : "賣出"}</span> <span class="num">${fx(f.qty, 4)} @ ${fx(f.px)}</span></td><td class="r num">${bp(f.slip_bp)}</td></tr>`).join("")}</tbody></table></div>`
        : `<p class="hint">${b.target ? "委託處理中。" : "目前訊號是空手，條件成立時會自動進場。"}</p>`}</div>`
    : `<div class="bot-acct empty-sm"><p class="hint">還沒開始模擬。啟動後會用最新收盤訊號在 Pionex 合約盤口建倉，之後每天收盤自動判斷。</p>
      <button class="btn" data-act="start" data-id="${b.id}"><i class="ph ph-play"></i>啟動（10,000 USDT）</button></div>`;
  return `<section class="panel bot mt">
    <div class="bot-head"><div><h2>${esc(b.name)} <span class="pill">${esc(b.symbol)}</span>${q ? `<span class="hint">${fx(q.mid)}</span>` : ""}</h2><p class="lead-sm">${esc(b.desc)}</p></div>
      ${r ? `<span class="bot-now ${expoCls(r.now_expo)}">最新訊號：${expoTxt(r.now_expo)}</span>` : ""}</div>
    <div class="grid g-32">
      <div><h3>近一年回測：策略 vs 持有</h3><div id="c-bot-${b.id}" class="chart" style="height:320px">${r ? "" : skel(300)}</div>
        ${read ? `<p class="note"><b>${esc(read.state)}</b>　${read.levels.map(([k, v]) => `${esc(k)} ${fx(v)}`).join("、")}。${esc(read.extra)}</p>` : ""}</div>
      <div class="stack">${research}<div><h3>模擬實測</h3>${acct}</div></div>
    </div>
    <p class="note">測了 ${R.tested} 組，${R.kept} 組通過兩項檢驗。近一年報酬最高的是「${esc(R.hindsight[0])}」${pct(R.hindsight[1], 0, true)}，但長期最大回撤 ${pct(R.hindsight[2], 0)}，不採用。另一個選擇「${esc(R.alt[0])}」：${esc(R.alt[1])}。</p>
  </section>`;
}

function drawBot(id) {
  const r = S.botsR[id], el = $(`#c-bot-${id}`);
  if (!el) return;
  chart(el, t => ({
    tooltip: tip(t, { formatter: ps => `${ps[0].axisValue}${ps.map(p => `<br>${p.marker}${p.seriesName} <b>${p.seriesName === "部位" ? expoTxt(p.value) : pct(p.value - 1, 1, true)}</b>`).join("")}` }),
    legend: legend(t, { data: ["策略", "持有"] }), axisPointer: { link: [{ xAxisIndex: "all" }] },
    grid: [{ left: 52, right: 12, top: 30, height: "64%" }, { left: 52, right: 12, top: "82%", height: "12%" }],
    xAxis: [0, 1].map(i => ({ type: "category", data: r.dates, gridIndex: i, boundaryGap: false, ...axis(t), axisLabel: { show: i === 1, color: t.muted, fontSize: 11 } })),
    yAxis: [{ scale: true, ...axis(t), axisLabel: { color: t.muted, fontSize: 11, formatter: v => pct(v - 1, 0, true) } },
      { gridIndex: 1, min: -1, max: 1, interval: 1, ...axis(t), axisLabel: { color: t.muted, fontSize: 10, formatter: v => v > 0 ? "多" : v < 0 ? "空" : "0" } }],
    series: [line("策略", r.strat, t.s[0]), line("持有", r.bh, t.muted, { lineStyle: { width: 1.5, color: t.muted } }),
      { name: "部位", type: "line", step: "end", xAxisIndex: 1, yAxisIndex: 1, data: r.expo, showSymbol: false, lineStyle: { width: 1, color: t.s[0] }, areaStyle: { color: t.s[0], opacity: 0.18 } }],
  }));
}

async function botAction(e) {
  const b = e.target.closest("[data-act]");
  if (!b) return;
  const ids = b.dataset.act === "start-all" ? S.bots.bots.filter(x => !x.started).map(x => x.id) : b.dataset.act === "start" ? [b.dataset.id] : [];
  if (!ids.length) return;
  b.disabled = true;
  try {
    for (const id of ids) S.bots = await api(`/api/bots/${id}/start`, { capital: 10000 });
    renderBots();
    toast(`已啟動 ${ids.length} 個機器人，會依收盤訊號自動交易`, "ph-robot", 6000);
  } catch (err) { toast(err.message, "ph-warning-circle"); b.disabled = false; }
}

/* ================================================================ multi-strategy fund */
async function loadFund(silent = false) {
  const out = $("#v-fund");
  if (!silent || !S.fund) out.innerHTML = skel(64, 90, 380, 300);
  try { S.fund = await api("/api/fund"); }
  catch (e) { out.innerHTML = errBox(e); return; }
  renderFund();
  setFresh(`Pionex 報價 ${new Date().toLocaleTimeString("zh-TW", { hour: "2-digit", minute: "2-digit", hour12: false })} 更新`);
  if (!S.fundR) api("/api/fund/research").then(r => { S.fundR = r; renderFundResearch(); }).catch(e => { const el = $("#f-research"); if (el) el.innerHTML = errBox(e); });
}

function renderFund() {
  const f = S.fund, c = f.config, out = $("#v-fund");
  out.innerHTML = `
  <div class="head"><div><h1>多策略組合</h1><p class="sub">研究後長期報酬最高、風險仍可承受的做法：${pct(c.w_us, 0)} 美股動能（Pionex 現貨代幣，每月換股）加 ${pct(c.w_crypto, 0)} 加密貨幣多空趨勢（15 檔永續合約，每天調整），整體 ${fx(c.lev, 1)} 倍。兩邊幾乎不相關，合在一起比單押任何一邊都穩。</p></div>
    <div class="head-actions">${f.started ? '<button class="btn ghost" data-act="restart"><i class="ph ph-arrow-counter-clockwise"></i>重新開始</button>' : ""}</div></div>
  ${f.started ? fundLive(f) : fundIntro(f)}
  <div id="f-research">${S.fundR ? "" : skel(90, 420)}</div>`;
  out.onclick = fundAction;
  $("#fundStart")?.addEventListener("submit", startFund);
  if (f.started) drawFundCurve();
  if (S.fundR) renderFundResearch();
  if (S.loaded.sim) renderSimHead();
}

function cryptoTable(rows) {
  return `<div class="scroll"><table class="sigt"><thead><tr><th>幣種</th><th>20/50/100 日線投票</th><th class="r">30 日波動</th><th class="r">目標部位</th></tr></thead><tbody>
    ${rows.map(r => `<tr class="${Math.abs(r.target) > 1e-4 ? "" : "dim"}"><td><b>${esc(r.c)}</b> <span class="hint">合約</span></td>
      <td><div class="vote" role="img" aria-label="投票 ${r.vote}"><span style="${r.vote >= 0 ? `left:50%;width:${r.vote * 50}%;background:var(--up)` : `right:50%;width:${-r.vote * 50}%;background:var(--down)`}"></span></div></td>
      <td class="r num">${pct(r.vol, 0)}</td><td class="r num ${cls(r.target)}">${Math.abs(r.target) > 1e-4 ? (r.target > 0 ? "多 " : "空 ") + pct(Math.abs(r.target), 1) : "-"}</td></tr>`).join("")}</tbody></table></div>`;
}

function fundIntro(f) {
  return `<section class="panel"><div class="start-grid">
    <div><h2>開始模擬</h2>
      <p class="lead">按下開始後，系統會用最新收盤訊號同時建立兩個部位：美股動能買進 Pionex 現貨代幣，加密貨幣趨勢在永續合約上做多或做空。之後每分鐘檢查：美股月底換股、加密貨幣每天 UTC 0 點判斷、資金費照 Pionex 每一期實際結算。</p>
      <form id="fundStart" class="inline-form"><div class="field"><label for="fd-c">起始資金（USDT）</label><input id="fd-c" type="number" min="1000" step="1000" value="100000" required></div>
        <button class="btn"><i class="ph ph-play"></i>開始模擬</button></form></div>
    <div><h2>加密貨幣部位（現在建倉的話）</h2>${f.crypto.length ? cryptoTable(f.crypto) : '<p class="hint">行情暫時取不到。</p>'}</div>
  </div></section>`;
}

function fundLive(f) {
  const borrowed = f.cash < 0 ? -f.cash : 0;
  return `<div class="kpi-row">
    ${kpi("帳戶淨值", `<span id="fd-eq">${money(f.equity)}</span>`, `起始 ${money(f.capital)}・<span class="live-dot" title="每秒用交易所報價更新"></span>即時`)}${kpi("總報酬", `<span id="fd-tot" class="${cls(f.total)}">${pct(f.total, 2, true)}</span>`, `SPY ${pct(f.spy, 2, true)}・BTC ${pct(f.btc, 2, true)}`)}
    ${kpi("最大回撤", pct(f.mdd, 2), "", f.mdd < -0.15 ? "down" : "")}${kpi("總曝險", `${fx(f.gross, 2)} 倍`, `淨多 ${fx(f.net, 2)} 倍`)}
    ${kpi(borrowed ? "借款" : "現金", money(borrowed || f.cash), borrowed ? `利息 ${money(f.interest, "USD", 2)}` : "USDT")}
    ${kpi("資金費", smoney(-f.funding, "USD", 2), f.funding > 0 ? "合約付出" : f.funding < 0 ? "合約收到" : "")}${kpi("手續費", money(f.fees, "USD", 2), `${f.fills.length} 筆成交`)}</div>
  <div class="grid g-2">
    <section class="panel fill"><h2>淨值走勢<span class="hint">自 ${esc(timeFmt(f.inception))} 起</span></h2><div id="c-fund" class="chart"></div></section>
    <section class="panel"><h2>持倉<span class="hint">美股訊號 ${esc(f.us_sig)}・加密 ${esc(f.cr_bar)}</span></h2>${fundLegs(f)}</section></div>
  <div class="grid g-2 mt">
    <section class="panel"><h2>美股動能排名<span class="hint">下次換股 ${esc(dayFmt(f.next_us))} 收盤後</span></h2>${f.us ? sigTable(f.us) : '<p class="hint">行情暫時取不到。</p>'}</section>
    <section class="panel"><h2>加密貨幣多空投票<span class="hint">每天 UTC 0 點更新</span></h2>${cryptoTable(f.crypto)}</section></div>
  ${trackPanel(f.track)}
  <section class="panel mt"><h2>委託與成交</h2>${fundOrders(f)}</section>`;
}

function trackPanel(t) {
  if (!t) return "";
  const cheap = isNum(t.cost_bp) && t.cost_bp <= t.model_cost_bp;
  return `<section class="panel mt"><h2>實盤驗證<span class="hint">模擬盤跟回測模型的假設一致嗎</span></h2><div class="kpi-row">
    ${kpi("實際交易成本", isNum(t.cost_bp) ? `${fx(t.cost_bp, 1)} bp` : "-", `回測假設 ${fx(t.model_cost_bp, 0)} bp（每單位成交額，含手續費與滑價）`, isNum(t.cost_bp) ? (cheap ? "up" : "down") : "")}
    ${t.sessions >= 5 ? kpi("同期報酬", pct(t.paper, 2, true), `模型 ${pct(t.model, 2, true)}・${t.sessions} 個交易日`, cls(t.paper - t.model))
      + kpi("追蹤誤差", isNum(t.te) ? pct(t.te, 1) : "-", "年化；越小代表執行越貼近回測")
      : kpi("同期報酬", "累積中", `累積 5 個美股交易日後開始比較（目前 ${t.sessions} 個）`)}</div>
    <p class="note">${cheap ? "目前實際成本低於回測假設，回測在成本上是保守的。" : isNum(t.cost_bp) ? "實際成本高於回測假設，需要留意：回測報酬可能高估。" : ""}每天的報酬差距會受到時間錯位影響（加密貨幣以 UTC 0 點收盤、美股以紐約 16:00 收盤），看累積差距比較準。</p></section>`;
}

function liveBots(d) {  // each bot: cash + perp quantity at the streamed mid; returns their total equity
  let sum = 0;
  for (const b of S.bots?.bots || []) {
    if (!b.started) continue;
    const box = document.querySelector(`.bot-acct[data-bot="${b.id}"]`), r = d.rows.find(x => x.s === b.symbol);
    sum += isNum(b.cash) && r ? b.cash + b.qty * r.px : b.equity;
    if (!isNum(b.cash) || !box || !r) continue;
    const eq = b.cash + b.qty * r.px, tot = eq / b.capital - 1, un = b.qty ? (r.px - b.avg) * b.qty : 0;
    box.querySelector(".b-eq").textContent = money(eq, "USD", 0);
    const t = box.querySelector(".b-tot"), u = box.querySelector(".b-un");
    t.textContent = pct(tot, 2, true); t.className = `b-tot ${cls(tot)}`;
    u.textContent = smoney(un, "USD", 2); u.className = `b-un ${cls(un)}`;
  }
  return sum || undefined;
}

function livePaper(d) {  // momentum account: cash + spot tokens at streamed mids
  const p = S.paper;
  if (!p?.started || !$("#pp-eq")) return;
  const mid = Object.fromEntries(d.rows.map(r => [r.s, r.px])), m = r => mid[r.token] ?? r.mid;
  const eq = p.positions.reduce((e, r) => e + r.qty * m(r), p.cash);
  for (const r of p.positions) {
    const tr = document.querySelector(`tr[data-pos="${CSS.escape(r.token)}"]`);
    if (!tr) continue;
    const pnl = (m(r) - r.cost) * r.qty, pc = tr.querySelector(".lpnl");
    tr.querySelector(".lmid").textContent = fx(m(r));
    tr.querySelector(".lval").textContent = money(r.qty * m(r));
    tr.querySelector(".lw").textContent = pct(r.qty * m(r) / eq, 1);
    pc.firstChild.textContent = smoney(pnl, "USD", 2);
    pc.lastElementChild.textContent = pct(r.cost ? m(r) / r.cost - 1 : null, 2, true);
    pc.className = `r num lpnl ${cls(pnl)}`;
  }
  const tot = eq / p.capital - 1;
  $("#pp-eq").textContent = money(eq);
  $("#pp-tot").textContent = pct(tot, 2, true);
  $("#pp-tot").className = cls(tot);
  return eq;
}

function liveFund(d) {  // the same equity the server computes: cash + spot value + perp unrealized, at streamed mids
  const f = S.fund;
  if (!f?.started || !$("#fd-eq")) return;
  const mid = Object.fromEntries(d.rows.map(r => [r.s, r.px])), m = L => mid[L.sym] ?? L.mid;
  const eq = f.legs.reduce((e, L) => e + (L.sym.endsWith("_PERP") ? L.qty * (m(L) - L.avg) : L.qty * m(L)), f.cash);
  for (const L of f.legs) {
    const tr = document.querySelector(`tr[data-leg="${CSS.escape(L.sym)}"]`);
    if (!tr) continue;
    const pnl = L.qty * (m(L) - L.avg), pc = tr.querySelector(".lpnl");
    tr.querySelector(".lmid").textContent = px4(m(L));
    tr.querySelector(".lw").firstChild.textContent = pct(L.qty * m(L) / eq, 1);
    pc.textContent = smoney(pnl, "USD", 2);
    pc.className = `r num lpnl ${cls(pnl)}`;
  }
  const tot = eq / f.capital - 1;
  $("#fd-eq").textContent = money(eq);
  $("#fd-tot").textContent = pct(tot, 2, true);
  $("#fd-tot").className = cls(tot);
  return eq;
}

function fundLegs(f) {
  if (!f.legs.length) return `<p class="hint">目前沒有持倉${f.pending.length ? "，委託正在等待成交" : ""}。</p>`;
  return `<div class="scroll" style="max-height:420px"><table><thead><tr><th>部位</th><th class="r">數量</th><th class="r">均價</th><th class="r">現價</th><th class="r">權重</th><th class="r">損益</th></tr></thead><tbody>
    ${f.legs.map(r => `<tr data-leg="${esc(r.sym)}"><td><b>${esc(r.name)}</b> <span class="hint">${esc(r.sleeve)}・${esc(r.kind)}</span></td>
      <td class="r num ${r.qty < 0 ? "down" : ""}">${fx(r.qty, 4)}</td><td class="r num">${px4(r.avg)}</td><td class="r num lmid">${px4(r.mid)}</td>
      <td class="r num lw">${pct(r.w, 1)}<div class="hint">目標 ${pct(r.target, 1)}</div></td><td class="r num lpnl ${cls(r.pnl)}">${smoney(r.pnl, "USD", 2)}</td></tr>`).join("")}</tbody></table></div>`;
}

function fundOrders(f) {
  const pend = f.pending.map(o => `<div class="pend-row"><span class="badge warn"><i class="ph ph-hourglass"></i>${o.side === "BUY" ? "買進" : "賣出"} ${esc(tokName(o.sym).replace("_PERP", ""))}</span>
    <span class="num">${fx(o.qty, 4)}</span><span class="hint">${esc(o.wait || "等待下一次檢查")}</span></div>`).join("");
  const fills = f.fills.length ? `<div class="scroll" style="max-height:380px"><table><thead><tr><th>時間</th><th>商品</th><th>方向</th><th class="r">數量</th><th class="r">成交價</th><th class="r">滑價</th><th class="r">手續費</th><th>原因</th></tr></thead><tbody>
    ${f.fills.map(x => `<tr><td class="num">${esc(timeFmt(x.t))}</td><td><b>${esc(x.sym.replace("_USDT_PERP", "").replace("_USDT", ""))}</b> <span class="hint">${x.sym.endsWith("_PERP") ? "合約" : "現貨"}</span></td>
      <td class="${x.side === "BUY" ? "up" : "down"}">${x.side === "BUY" ? "買進" : "賣出"}</td><td class="r num">${fx(x.qty, 4)}</td><td class="r num">${fx(x.px)}</td>
      <td class="r num">${bp(x.slip_bp)}</td><td class="r num">${money(x.fee, "USD", 2)}</td><td class="hint">${esc(x.why)}</td></tr>`).join("")}</tbody></table></div>` : '<p class="hint">還沒有成交紀錄。</p>';
  return (pend ? `<div class="pend">${pend}</div>` : "") + fills;
}

function drawFundCurve() {
  const c = S.fund.curve, pts = arr => c.t.map((x, i) => [x, arr[i]]), few = c.t.length < 4;
  chart($("#c-fund"), t => ({
    tooltip: tip(t, { valueFormatter: v => isNum(v) ? pct(v - 1, 2, true) : "-" }), legend: legend(t, { data: ["多策略組合", "SPY", "BTC"] }),
    grid: { left: 58, right: 16, top: 30, bottom: 28 }, xAxis: { type: "time", ...axis(t), splitLine: { show: false } },
    yAxis: { scale: true, ...axis(t), axisLabel: { color: t.muted, fontSize: 11, formatter: v => pct(v - 1, 2, true) } },
    series: [line("多策略組合", pts(c.eq), t.s[0], { showSymbol: few, symbolSize: 7 }), line("SPY", pts(c.spy), t.muted, { lineStyle: { width: 1.5, color: t.muted }, showSymbol: few }),
      line("BTC", pts(c.btc), t.s[3], { lineStyle: { width: 1.5, color: t.s[3] }, showSymbol: few })],
  }));
}

async function startFund(e) {
  e.preventDefault();
  const btn = e.submitter || $("#fundStart .btn"); btn.disabled = true;
  try { S.fund = await api("/api/fund/start", { capital: +$("#fd-c").value }); renderFund(); toast(`多策略組合已開始：成交 ${S.fund.fills.length} 筆，${S.fund.pending.length} 筆等待流動性`, "ph-rocket-launch", 6000); }
  catch (err) { toast(err.message, "ph-warning-circle"); btn.disabled = false; }
}

async function fundAction(e) {
  const b = e.target.closest("[data-act]");
  if (!b || b.dataset.act !== "restart") return;
  if (b.dataset.armed !== "1") {
    b.dataset.armed = "1"; b.innerHTML = '<i class="ph ph-warning"></i>確定清除紀錄並重新開始？'; b.classList.add("danger");
    setTimeout(() => { if (!b.isConnected) return; b.dataset.armed = ""; b.innerHTML = '<i class="ph ph-arrow-counter-clockwise"></i>重新開始'; b.classList.remove("danger"); }, 4000);
    return;
  }
  b.disabled = true;
  try { S.fund = await api("/api/fund/start", { capital: S.fund.capital }); renderFund(); toast("多策略組合已重新開始", "ph-arrow-counter-clockwise"); }
  catch (err) { toast(err.message, "ph-warning-circle"); b.disabled = false; }
}

function renderFundResearch() {
  const el = $("#f-research"), r = S.fundR;
  if (!el || !r) return;
  const s = r.stats, R = r.research, lev = R.leverage, V = R.validation, H = R.honest;
  el.innerHTML = `
  <div class="sec-head"><h2 class="sec"><i class="ph ph-flask"></i>研究：為什麼是這個組合</h2><p class="sub">${esc(r.start)} 到 ${esc(r.end)} 回測，用的是現在 Pionex 可交易的商品與這一頁的規則；成本含手續費、滑價、合約資金費。兩個部位的相關係數 ${fx(r.corr, 2)}。</p></div>
  <div class="kpi-row">
    ${kpi("組合年化", pct(s.fund.cagr, 1, true), `SPY ${pct(s.spy.cagr, 1, true)}・BTC ${pct(s.btc.cagr, 1, true)}`, "up")}${kpi("夏普值", fx(s.fund.sharpe), `SPY ${fx(s.spy.sharpe)}・BTC ${fx(s.btc.sharpe)}`)}
    ${kpi("最大回撤", pct(s.fund.mdd, 1), `SPY ${pct(s.spy.mdd, 1)}・BTC ${pct(s.btc.mdd, 1)}`)}${kpi("美股動能單獨", pct(s.us.cagr, 1, true), `回撤 ${pct(s.us.mdd, 0)}`)}${kpi("加密趨勢單獨", pct(s.crypto.cagr, 1, true), `回撤 ${pct(s.crypto.mdd, 0)}`)}</div>
  <div class="grid g-32">
    <section class="panel"><h2>權益曲線<span class="hint">起始 = 1，對數座標</span></h2><div id="c-fundbt" class="chart" style="height:420px"></div></section>
    <section class="panel"><h2>逐年報酬</h2><div class="scroll"><table class="cmp"><thead><tr><th>年</th><th class="r">組合</th><th class="r">美股動能</th><th class="r">加密趨勢</th><th class="r">SPY</th><th class="r">BTC</th></tr></thead><tbody>
      ${r.years.map(y => `<tr><td class="num">${y.y}</td>${["fund", "us", "crypto", "spy", "btc"].map(k => `<td class="r num ${k === "fund" ? "win " : ""}${cls(y[k])}">${pct(y[k], 0, true)}</td>`).join("")}</tr>`).join("")}</tbody></table></div></section></div>
  <div class="grid g-2 mt">
    <section class="panel"><h2>槓桿要開多少</h2><div class="scroll"><table class="cmp"><thead><tr><th>槓桿</th><th class="r">年化</th><th class="r">夏普</th><th class="r">最大回撤</th><th class="r">5 年內回撤超過 50% 的機率</th></tr></thead><tbody>
      ${lev.map(x => `<tr class="${x.lev === r.research.leverage[1].lev ? "pick" : ""}"><td class="num">${fx(x.lev, 1)} 倍${x.lev === 1.5 ? ' <span class="badge info">採用</span>' : ""}</td><td class="r num">${pct(x.cagr, 1)}</td><td class="r num">${fx(x.sharpe)}</td><td class="r num">${pct(x.mdd, 0)}</td><td class="r num ${x.p_dd50 > 0.05 ? "down" : ""}">${pct(x.p_dd50, 1)}</td></tr>`).join("")}</tbody></table></div>
      <p class="note">這張表用的是含已下市幣的加密股票池，數字比上方保守。機率來自 2,000 次 5 年期區塊重抽樣（bootstrap）。報酬隨槓桿線性增加，爆倉風險卻是加速上升：1.5 倍以後多出來的報酬，換到的是不成比例的風險。</p></section>
    <section class="panel"><h2>老實說：可以期待多少</h2>
      <div class="callout">上面的回測用的是現在 Pionex 上架的商品，含有事後偏差：上架的都是近年最紅的股票，還活著的幣也都是贏家。把整個組合改用<b>當年就能取得的名單</b>重建（美股用當年市值前 25 大、加密貨幣含已下市的幣），年化是 <b>${pct(Math.min(...H.map(x => x.cagr)), 0)} 到 ${pct(Math.max(...H.map(x => x.cagr)), 0)}</b>、夏普 ${fx(Math.min(...H.map(x => x.sharpe)))} 到 ${fx(Math.max(...H.map(x => x.sharpe)))}、最大回撤約 ${pct(Math.min(...H.map(x => x.mdd)), 0)}。這才是比較實際的期待。</div>
      <h3 class="mt">未來一年的可能結果<span class="hint">無偏差版本，5 年期區塊重抽樣</span></h3>
      <div class="kpi-row y1">${["最差 5%", "偏差 25%", "中位數", "偏好 25%", "最好 5%"].map((k, i) => kpi(k, pct(V.boot.y1[i], 0, true), "", cls(V.boot.y1[i]))).join("")}</div>
      <p class="lead-sm">大約每 20 年會有 1 年虧 10% 以上；5 年內碰到 30% 回撤的機率約 ${pct(V.boot.p_dd30, 0)}，50% 回撤約 ${pct(V.boot.p_dd50, 1)}。</p>
      <h3 class="mt">試過但沒採用</h3>
      <dl class="rej">${R.rejected.map(([k, v]) => `<dt>${esc(k)}</dt><dd>${esc(v)}</dd>`).join("")}</dl></section></div>
  <section class="panel mt"><h2>跟頂尖量化基金比<span class="hint">基金數字來自媒體報導，未經稽核</span></h2>
    <div class="grid g-2">
      <div class="scroll"><table class="cmp"><thead><tr><th>基金</th><th>期間</th><th class="r">年報酬</th><th>說明</th></tr></thead><tbody>
        ${R.peers.map(x => `<tr><td>${esc(x.name)}</td><td class="num">${esc(x.period)}</td><td class="r num">${pct(x.ret, 1)}</td><td class="wrap-sm hint">${esc(x.note)}</td></tr>`).join("")}
        <tr class="pick"><td><b>多策略組合（無偏差重建）</b></td><td class="num">2018–2026</td><td class="r num"><b>${pct(H[0].cagr, 1)}</b></td><td class="wrap-sm hint">回測、扣費後年化；夏普 ${fx(H[0].sharpe)}、最大回撤 ${pct(H[0].mdd, 0)}</td></tr>
        <tr><td>多策略組合（現有商品回測）</td><td class="num">2018–2026</td><td class="r num">${pct(s.fund.cagr, 1)}</td><td class="wrap-sm hint">含事後偏差，當作上限</td></tr></tbody></table></div>
      <div><p class="lead-sm">報酬率已經是頂尖基金的水準，差距在<b>風險</b>：Medallion 用約 20% 的波動做到 39%，夏普約 1.9；這個組合是 25% 波動、夏普約 1.3，回撤也比較深。大型基金的優勢是幾百個互不相關的策略和極低的交易成本，這些是散戶帳戶做不到的。</p>
        <h3 class="mt">這次驗證做了什麼</h3>
        <dl class="rej">
          <dt>換參數還有效嗎</dt><dd>附近 ${V.family.n} 組參數的夏普值介於 ${fx(V.family.min)} 到 ${fx(V.family.max)}，採用的設定剛好在中位數 ${fx(V.family.median)}，不是挑出來最好看的那組。</dd>
          <dt>過度擬合機率（PBO）</dt><dd>${pct(V.pbo, 0)}：在這個參數家族裡挑「過去最好」不會比較好，所以刻意不做參數最佳化。</dd>
          <dt>扣掉試很多次的運氣</dt><dd>折減夏普（DSR）顯示優勢是真的機率約 ${pct(V.dsr.n500, 0)} 到 ${pct(V.dsr.n100, 0)}（假設試過 500 到 100 種做法）。</dd>
          <dt>設計前沒看過的資料</dt><dd>加密趨勢規則在 ${esc(V.oos_crypto.window)} 年化 ${pct(V.oos_crypto.cagr, 0)}、夏普 ${fx(V.oos_crypto.sharpe)}，最大回撤 ${pct(V.oos_crypto.mdd, 0)}。</dd>
          <dt>換成傳統資產</dt><dd>同一套規則用在 16 檔股債商品匯率 ETF，夏普只有 ${fx(V.cta_sharpe)}：優勢來自加密貨幣特有的強趨勢。</dd>
          <dt>實盤要多久才能證明</dt><dd>要有 95% 把握確認夏普大於 0，大約需要 ${fx(V.min_trl.zero, 1)} 年的實盤紀錄；要證明贏過 SPY 需要約 ${fx(V.min_trl.spy, 0)} 年。所以模擬盤主要驗證的是成交、滑價和資金費是否跟回測假設一致。</dd>
        </dl></div></div></section>`;
  chart($("#c-fundbt"), t => ({
    tooltip: tip(t, { valueFormatter: v => isNum(v) ? fx(v, 2) + " 倍" : "-" }), legend: legend(t, { data: ["多策略組合", "美股動能", "加密趨勢", "SPY", "BTC"] }),
    grid: { left: 52, right: 16, top: 30, bottom: 28 }, xAxis: { type: "category", data: r.dates, boundaryGap: false, ...axis(t) },
    yAxis: { type: "log", ...axis(t), axisLabel: { color: t.muted, fontSize: 11, formatter: v => v + "x" } }, dataZoom: [{ type: "inside" }],
    series: [line("多策略組合", r.fund, t.s[0], { lineStyle: { width: 2.5, color: t.s[0] } }), line("美股動能", r.us, t.s[2], { lineStyle: { width: 1.5, color: t.s[2] } }),
      line("加密趨勢", r.crypto, t.s[1], { lineStyle: { width: 1.5, color: t.s[1] } }), line("SPY", r.spy, t.muted, { lineStyle: { width: 1.2, color: t.muted } }),
      line("BTC", r.btc, t.s[3], { lineStyle: { width: 1.2, color: t.s[3], type: "dashed" } })],
  }));
}

/* ================================================================ 即時雷達 */
const LV = { critical: ["緊急", "ph-siren", "crit"], action: ["需要動作", "ph-bell-ringing", "info"], watch: ["留意", "ph-eye", "warn"], info: ["資訊", "ph-info", ""] };
const ago = iso => { const s = Math.max(0, (Date.now() - new Date(iso)) / 1000); return s < 60 ? "剛剛" : s < 3600 ? `${Math.floor(s / 60)} 分鐘前` : s < 86400 ? `${Math.floor(s / 3600)} 小時前` : timeFmt(iso); };
const px4 = x => isNum(x) ? x.toLocaleString("en-US", { maximumSignificantDigits: x >= 1000 ? 7 : 5 }) : "-";
const closesIn = iso => { const m = Math.max(0, (new Date(iso) - Date.now()) / 60000); return m < 60 ? `${Math.round(m)} 分鐘後` : m < 48 * 60 ? `${Math.floor(m / 60)} 小時 ${Math.round(m % 60)} 分後` : timeFmt(iso); };
const ALERT = { last: 0, seen: store.get("alertSeen", 0), items: [] };

async function loadRadar(silent = false) {
  const out = $("#v-radar");
  if (!silent || !S.radar) out.innerHTML = skel(64, 90, 420, 360);
  try { S.radar = await api("/api/radar"); }
  catch (e) { if (!silent || !$("#r-body")) out.innerHTML = errBox(e); return; }
  renderRadar();
  markSeen();
}

const RTABS = [["plans", "交易計畫", "ph-target"], ["board", "即時報價", "ph-lightning"], ["trig", "策略觸發", "ph-shuffle"], ["alerts", "警報與成績", "ph-bell"], ["market", "市場異動", "ph-chart-bar"]];
function renderRadar() {
  const d = S.radar, s = d.snap || {}, out = $("#v-radar");
  if (!$("#r-body")) {  // the shell stays put so the settings form and the tab survive the 20-second refresh
    const tab = RTABS.some(([k]) => k === store.get("radarTab")) ? store.get("radarTab") : "plans";
    out.innerHTML = `<div class="head"><div><h1>即時雷達</h1><p class="sub">主流幣與美股由 Pionex WebSocket 每秒推送，急漲急跌、觸發價被穿越都在幾秒內通知；全市場每 ${d.scan_s} 秒掃描一次。美股用 24 小時交易的合約報價。</p></div>
      <div class="head-actions"><span id="r-status"></span><button class="btn ghost" data-act="cfg" aria-expanded="false" aria-controls="r-cfg"><i class="ph ph-bell-simple"></i>通知設定</button></div></div>
      <div id="r-cfg" hidden></div><div id="r-body"></div><div id="r-focus"></div>
      <div class="r-tabs" role="tablist">${RTABS.map(([k, l, ic]) => `<button type="button" role="tab" data-rtab="${k}" aria-selected="${k === tab}"><i class="ph ${ic}"></i>${l}<span class="r-n" id="rn-${k}"></span></button>`).join("")}</div>
      <div class="r-tab" data-tab="plans" ${tab === "plans" ? "" : "hidden"}><div id="r-plans"></div></div>
      <div class="r-tab" data-tab="board" ${tab === "board" ? "" : "hidden"}><div class="kpi-row" id="r-pulse"></div><div id="r-board"></div></div>
      <div class="r-tab" data-tab="trig" ${tab === "trig" ? "" : "hidden"}><div id="r-trig"></div></div>
      <div class="r-tab" data-tab="alerts" ${tab === "alerts" ? "" : "hidden"}><div id="r-alerts"></div></div>
      <div class="r-tab" data-tab="market" ${tab === "market" ? "" : "hidden"}><div id="r-market"></div></div>`;
    out.onclick = radarAction;
  }
  if (S.live) paintLive(S.live);
  $("#r-status").innerHTML = radarStatus(s);
  if (!s.t) {
    $("#r-body").innerHTML = '<div class="empty"><i class="ph ph-broadcast"></i><p>雷達剛啟動，第一輪掃描大約半分鐘內完成。</p></div>';
    setTimeout(() => S.view === "radar" && loadRadar(true), 4000);
    return;
  }
  const m = s.market || {};
  $("#r-body").innerHTML = s.errors?.length ? `<div class="err mb" role="alert"><i class="ph ph-warning-circle"></i><span>部分監控暫時失敗：${esc(s.errors.join("；"))}</span></div>` : "";
  $("#r-focus").innerHTML = focusBox(s.focus);
  $("#r-plans").innerHTML = plansBox(s.plans) + coreBox(s.rebal) + levelsBox(s.levels);
  paintPlans();
  $("#r-pulse").innerHTML = radarPulse(s);
  $("#r-trig").innerHTML = `<section class="panel"><h2>訊號觸發地圖<span class="hint">現價如果就是收盤價，每個策略會怎麼做</span></h2>${trigTable(s.triggers || [])}
    <p class="note">觸發價是用策略本身的規則反推出來的：收盤價越過這個價位，訊號就會改變，系統會在收盤後自動調整部位。加密貨幣每天本地 ${cryptoClose()} 收盤（UTC 00:00）；LITE、MU 以美股收盤為準。刻度條的中心點是現價，左右兩端是 ±10%。</p></section>
    <section class="panel mt"><h2>帳戶監控</h2>${acctTable(s.accounts || [])}${healthBox(s.health)}<h3 class="mt">月底換股預告</h3>${rebalBox(s.rebal)}</section>`;
  $("#r-alerts").innerHTML = `<div class="grid g-2"><section class="panel"><h2>警報紀錄</h2>${alertFeed(d.alerts)}</section>
    <section class="panel"><h2>訊號成績單<span class="hint">每則有方向的警報都會自動對答案</span></h2>${scoreBox(d.score)}</section></div>`;
  $("#r-market").innerHTML = `<div class="grid g-2">
    <section class="panel"><h2>異動偵測<span class="hint">${m.warm ? "依 15 分鐘的異常程度排序" : "暖機中（需要 15 分鐘歷史），先依 24 小時漲跌排序"}</span></h2>${moverTable(m.movers || [])}</section>
    <section class="panel"><h2>資金費率極端<span class="hint">年化；正值是多方付給空方</span></h2>${fundingBox(m.funding)}</section></div>`;
  const nPlans = s.plans?.open?.length || 0, nTrig = (s.triggers || []).filter(r => Math.abs(r.live - r.held) > 1e-9).length;
  $("#rn-plans").textContent = nPlans || "";
  $("#rn-trig").textContent = nTrig || "";
  $("#rn-alerts").textContent = (d.alerts || []).filter(a => a.id > ALERT.seen).length || "";
}

const maxLev = p => {  // the same rule as plans.max_leverage: liquidation stays beyond the stop order for the same quantity
  const d = Math.abs((p.ins_stop || p.stop) / p.entry - 1);
  return d > 0 ? Math.max(1, Math.min(10, Math.floor(1 / (1.2 * d + 0.01)))) : 1;
};
document.addEventListener("click", async e => {  // the order card's copy button (capture: the card itself opens the chart)
  const b = e.target.closest(".pc-copy");
  if (!b) return;
  e.stopPropagation();
  try {
    await navigator.clipboard.writeText(b.dataset.copy);
    b.innerHTML = '<i class="ph ph-check"></i>已複製';
  } catch { b.textContent = "瀏覽器不允許複製"; }
  setTimeout(() => { b.innerHTML = '<i class="ph ph-copy"></i>複製下單資訊'; }, 1800);
}, true);
function planCard(p) {  // a trade plan as a compact card; open plans get a live P&L cell filled by paintPlans
  const s = p.stats, up = p.side > 0;
  const ex = p.kind === "trend" ? `收盤${up ? "跌破" : "站上"} ${px4(p.exit)}` : p.kind === "rsi2" || p.kind === "cdip" ? `收盤站上 ${px4(p.exit)}`
    : p.kind === "pead" ? "持有 15 個交易日" : `停利 ${px4(p.target)}`;
  return `<div class="plan-card${p.watch_only ? " watch-only" : ""}">
    <div class="pc-h"><span class="pos ${up ? "up" : "down"}">${up ? "做多" : "做空"}</span><b>${esc(p.name)}</b><span class="hint">${esc(s.name)}・${esc(p.grade)} 級${p.watch_only ? "・只追蹤，不建議下單" : ""}</span>
      ${p.pending ? '<span class="hint">掛單中</span>' : p.t && !p.closed ? `<span class="num pc-pnl" data-pnl="${esc(p.sym)}" data-entry="${p.entry}" data-side="${p.side}"></span>` : ""}</div>
    <dl class="pc-g">
      <div><dt>開倉價格</dt><dd class="num">${p.pending ? "限價 " : "市價 "}${px4(p.entry)}${p.pending ? `<small>${esc(timeFmt(p.limit_until))} 前有效</small>` : ""}</dd></div>
      <div><dt>${p.ins_stop ? "止損價格（保險）" : p.soft ? "災難線" : "止損價格"}</dt><dd class="num">${px4(p.ins_stop || p.stop)}<small>${pct((p.ins_stop || p.stop) / p.entry - 1, 1, true)}</small></dd></div>
      <div><dt>止盈／出場</dt><dd>${ex}${p.until ? `<small>${esc(timeFmt(p.until))} 前平倉</small>` : ""}</dd></div>
      <div><dt>數量</dt><dd class="num">本金 ${pct(p.pct, 0)}<small>${fx(p.notional, 0)} USDT${p.qty ? `・${+p.qty.toPrecision(6)} ${p.sym.endsWith("X_USDT_PERP") ? "股" : esc(p.name)}` : ""}</small><small>${p.soft ? `跌到災難線 ${px4(p.stop)} 約虧` : "停損虧"} ${fx(p.risk_usd, 0)}</small></dd></div>
    </dl>
    <p class="pc-x">幣對 ${esc(p.sym.split("_")[0])} / USDT・方向/槓桿：${up ? "做多" : "做空"}（1X${maxLev(p) > 1 ? `，最高可用 ${maxLev(p)}X` : ""}）・${p.pending ? "限價" : "市價"}${up ? "開多" : "開空"}${p.soft && !p.ins_stop ? "・不掛止損單" : `・${p.ins_stop ? "保險止損單" : "止損單"} ${px4(p.ins_stop || p.stop)}`}${p.target ? `・止盈限價 ${px4(p.target)}` : ""}・${p.target ? "" : "不掛止盈，"}等出場通知</p>
    ${p.late ? `<p class="pc-x">晚到：收盤後 ${fx(p.late, 0)} 小時才偵測到，進場用當時現價、停損與出場不變</p>` : ""}
    ${isNum(p.fund_ann) && Math.abs(p.fund_ann) >= 0.15 ? `<p class="pc-x">資金費率年化 ${pct(p.fund_ann, 0, true)}（${p.fund_ann > 0 ? "多" : "空"}單付費），持有期間${p.fund_ann * p.side > 0 ? "要付" : "可收"}的費用已在倉位說明</p>` : ""}
    ${p.tp?.length ? `<p class="pc-x">停利參考：${p.tp.map(t => `+${t.r}R ${px4(t.px)}（${pct(t.p, 0)} 到過）`).join("、")}，研究建議用出場規則移動停利</p>` : ""}
    <p class="pc-x hint">歷史 ${fx(s.n, 0)} 筆・勝率 ${pct(s.win, 0)}・平均每筆 ${pct(s.avg, 2, true)}${s.pf ? `・獲利因子 ${fx(s.pf, 1)}` : ""}・${esc(s.since)}</p>
    ${p.card ? `<button class="btn ghost sm pc-copy" data-copy="${esc(p.card)}"><i class="ph ph-copy"></i>複製下單資訊</button>` : ""}
  </div>`;
}
const RESEARCH_LOG = [  // [date, item, result, decision]: what the optimization tried, newest first
  ["10/28", "加密訊號擴大到更多幣", "Pionex 其他 34 檔有 400 天以上歷史的合約，同一套規則 2024 年起：趨勢 A 每筆 +2.9%（現有 40 檔 +9.7%）；超跌單平均看似很高，但來自一兩檔冷門幣的暴漲，中位數只有 +0.6%", "不擴大，維持 40 檔"],
  ["10/28", "早上才看到的訊號還要不要做", "加密訊號在 UTC 00:00（這台電腦的倫敦時間午夜）出現，常常要到早上才看到。趨勢 A、超跌單晚 8 小時影響很小；趨勢 B 晚 4–8 小時就轉負（兩組幣都一樣）", "早安摘要的「還能不能進場」改照研究判斷：趨勢 B 超過 8 小時、美股超賣超過 9 小時會直接說這次跳過；B 級下單卡也寫明"],
  ["10/28", "週末回歸：盤口價差太寬的訊號", "價差超過 0.3% 時原本直接略過，看不到這個濾網的代價", "改成在背景追蹤，累積後就知道該不該放寬"],
  ["10/28", "財報跳空晚到（開盤時系統沒在跑）", "改在跳空當天收盤才買：每筆 +1.7%～+4.1%（開盤買 +3.3%～+5.9%），約保留三分之二，所有資料組都是正的", "11:00 後才發現的跳空，15:30 前仍發計畫並標示晚到"],
  ["10/28", "美股超賣訊號晚到還能不能做", "美股收盤時電腦若在睡或重開機，訊號會晚到；用 Pionex 合約小時 K 線重跑 112 筆：收盤後 9 小時內在合約進場和收盤價一樣（+3.0% vs +2.9%，前後兩半都一樣），隔天開盤才進只剩 +2.1%", "窗口由 3 小時放寬到 9 小時（過紐約午夜也算），晚到的用合約現價重算數量"],
  ["10/28", "所有訊號用「按月分群」重驗（更嚴格）", "美股超賣：按月分群 t 5–10，仍是強證據；加密訊號的獲利集中在少數強勢月份（趨勢 A 2022 年後 950 筆集中在 37 個月，按月 t 約 1），要看整體帳戶（2018–26 夏普約 2，含已下市幣）", "標籤不變；加密訊號以帳戶層級驗證為準"],
  ["10/28", "非財報的跳空（併購、新藥、升評等）", "向上跳空照財報規則買：每筆 +2.8%～+7.2%，但按月份分群後不顯著，加進美股帳戶夏普 0.96 → 0.92；向下跳空後反彈，買進每筆 +4～8% 但同樣不顯著、單筆最大虧 50–60%", "都不採用"],
  ["10/28", "財報跳空用更嚴格的方式重驗", "比 SPY 每筆多 +3.5%（按月分群 t 2.3，125 個月）成立；但扣掉個股原本的強勢只多 +1.4%（不顯著）：獲利大多來自強勢股延續", "保留，證據維持「中」"],
  ["10/28", "資料源故障的處理（系統）", "Yahoo 一次失敗會被快取 6 小時：10/27 晚上機器人研究頁因此壞了 4 小時，同樣情況可能讓美股訊號整晚抓不到資料；SPY 缺資料時所有超賣訊號會被誤判成「SPY 在 200 日線下」", "已修正：失敗 2 分鐘後重試；SPY 沒到就等，不誤判"],
  ["10/27", "每週市場回放（持續學習）", "同一套規則每週回放 40 檔計畫幣、99 檔美股（含近一年財報日）、系統存下的週末 K 線最近 12 個月：趨勢 A 69 筆 +4.3%、B 69 筆 +3.1%、超跌 A 13 筆 +2.8%、美股超賣 195 筆 +2.5%、財報跳空 67 筆 +7.2%、週末回歸 31 筆 +1.8%，都在研究範圍內或更好", "採用：交易計畫表格多一欄「近一年市場」，每週檢討附上；變弱會標示，但不自動改規則"],
  ["10/27", "晚到的加密訊號還能不能做", "雷達睡著時，訊號會晚幾小時才發現。用小時 K 線、兩組各 20 檔幣重跑：趨勢單每晚 1 小時約少 0.05%（23 小時約少 1.2%），超跌單看不出損失；趨勢 B 級本來就接近 0，晚 4 小時以上轉負", "趨勢 A 級與超跌單 23 小時內都照做（原本 12 小時），趨勢 B 級縮為 8 小時"],
  ["10/27", "週末回歸：系統自存的週末 K 線（樣本外）", "規則定案後的第一個週末（10/24–25，139 檔合約）：10 次觸發、9 次止盈，平均 +1.0%；累計 5 個週末 42 筆平均 +1.8%", "維持半倉試驗，每週自動多一個週末，累積約 12 個再評估"],
  ["10/27", "系統離線時的掛單（系統測試）", "伺服器停機、筆電睡眠或斷網期間，Pionex 上的止損、止盈、限價買單照樣會成交，但系統原本看不到；斷網時舊報價還會被當成即時價", "恢復後自動補抓那段 K 線，照實際成交時間與價格記錄並通知；過期報價不再使用"],
  ["10/27", "美股月初效應（月底買、月初第 3 天賣）", "SPY、QQQ、IWM、DIA：1994–2003 年每筆 +0.3%，2004 年後扣手續費與資金費約 0", "不採用"],
  ["10/27", "收盤貼近當日低點就買（IBS）", "四檔指數 ETF 隔天平均扣成本後 0 或負，三段時間都一樣", "不採用"],
  ["10/27", "美股超賣：收盤已在當日區間上半部", "這類訊號每筆約 +0.1%（一般 +0.8%），四組資料都較差；但從美股帳戶拿掉後夏普 0.96 → 0.92", "不改規則"],
  ["10/27", "週末回歸：正式觸發方式 vs 研究", "最近 5 個週末 60 檔合約、5 分鐘 K 線：正式規則 41 筆平均 +1.9%、研究規則 37 筆 +1.4%，全部止盈；正式規則平均早 25 分鐘進場", "維持正式規則，仍半倉試驗"],
  ["10/27", "財報跳空整套重跑", "500 個交易日 90 筆進場全部對上；發現持有 15 天的計算沒跳過美股假日（會提早一天出場，23 筆報酬不同），補上紐約證交所休市日後零差異", "已修正"],
  ["10/27", "止損成交價的紀錄方式", "系統正在盯盤時記第一個穿過止損的價格（跳空就記跳空價），沒在看時（睡著、重啟）記止損價", "已修正，實戰紀錄更貼近實際"],
  ["10/27", "正式系統整套重跑（系統測試）", "加密 250 天 180 筆、美股 250 天 88 筆，和研究規則逐筆對帳；修正止損成交價紀錄、背景限價單混入、回推的三個簡化，最後零差異", "每次改訊號程式都要重跑"],
  ["10/27", "趨勢 B 級拆成兩種", "貼高型 2022 年後 −0.3%、放量型 +3.1%；但拿掉任一種，兩個幣池的帳戶夏普都下降", "兩種都保留"],
  ["10/27", "依 BTC 波動調整倉位", "20 檔夏普 +0.06、58 檔 −0.03；每筆已按 ATR 定倉位", "不採用"],
  ["10/27", "資金費率：空單擁擠就做多", "單筆 10 天 +3%（前後兩段、Pionex 費率都成立），但放進帳戶夏普 2.31 → 1.96，給獨立額度也一樣", "不採用，市場頁附說明"],
  ["10/27", "趨勢單：比 BTC 弱的幣優先", "2022 年後單筆 +6.4% vs +0.1%，2017–21 年沒差；兩個幣池結果相反", "不採用"],
  ["10/27", "黃金、白銀、原油合約", "短線趨勢、超跌、慢速趨勢都沒有擇時優勢", "不做商品訊號"],
  ["10/27", "財報向下跳空做空", "大型股、中小型股都不顯著", "只背景追蹤"],
  ["10/26", "超跌單的止損方式", "3 倍 ATR 止損單每筆少 14–15%；5 倍 ATR 只少約 0.05%", "只掛 5 倍 ATR 保險止損"],
  ["10/26", "加密超跌 B 級用限價買", "收盤價下 0.5 ATR、72 小時：前後兩段都比市價好；A 級不一致", "B 級改限價，A 級維持市價"],
  ["10/26", "美股超賣的出場", "收盤高於前一天最高價：四組資料都略好，美股帳戶年化 7.0% → 7.7%", "採用"],
  ["10/26", "美股超賣的分級", "大盤也超賣、離 200 日線 6% 以上、5 日跌幅 2.5 ATR：2 項以上 +0.75%（1995–2004 與 Pionex 獨有股票都成立），0–1 項無優勢", "只通知 2 項以上"],
  ["10/26", "財報跳空的成交量分級", "用了開盤時還不知道的全天成交量（偷看未來），收盤價重驗不成立", "移除，改單一等級"],
  ["10/26", "財報當晚就進場", "近一年 16 次：晚上進場 +6.3% vs 開盤 +2.2%，樣本太小", "背景追蹤累積證據"],
  ["10/26", "實戰追蹤", "實戰低於研究時新計畫自動半倉；被擋訊號明顯較好時每週提醒", "採用"],
  ["10/26", "其他測過的出場與進場", "預掛限價出場、財報晚 1 小時進場、週末門檻依波動、趨勢勉強突破濾網、3 分超跌加倉", "都沒有穩定改善，不採用"],
];
const PLAN_GUIDE = [
  ["趨勢做多 A／B 級", "加密 40 檔", "20／50／100 日線全部站上的第一天收盤，且 BTC 在 200 日線上。A 級：當天成交量高於 20 日平均、離 90 日高點不到 20%；B 級只符合一項，倉位減半，而且 BTC 本身不能偏空；兩項都不符不做。",
    "看到就市價進場；收盤跌破任一條均線出場（不要用盤中停損單代替）；保護停損 1.5 倍日 ATR；不設固定停利。"],
  ["加密超跌反彈 A／B 級", "加密 40 檔", "幣價在 200 日線上、BTC 也在 200 日線上，RSI(2) 收盤跌破 5 的第一天。加分條件：縮量下跌、比 200 日線高 30% 以上、BTC 也同時超跌；2–3 項 A 級（全倉，歷史 +3.9%），1 項 B 級（半倉），0 項不做。",
    "A 級收盤市價買；B 級掛收盤價減 0.5 ATR 的限價（72 小時有效，約六成成交，研究上 B 級這樣買較好）；只掛 5 倍 ATR 的保險止損單；收盤站上 5 日線或滿 10 天出場。"],
  ["短線超賣反彈", "美股", "全部 Pionex 美股合約：股價在 200 日線上、SPY 也在 200 日線上，RSI(2) 收盤跌破 5 的第一天，而且三項中至少符合兩項：大盤也超賣（SPY RSI(2) < 30）、高於 200 日線 6% 以上、5 日跌幅達 2.5 倍 ATR。只符合 0–1 項的近 20 年扣成本後沒有優勢；單日暴跌超過 2.5 倍 ATR（財報或新聞）也不做，兩者都只在背景追蹤。",
    "收盤後在合約市價進場（9 小時內都可以，晚到的計畫會用當下合約價重算）；只掛 5 倍 ATR 的保險止損單；第一個收盤高於前一天最高價出場（通常 3 天，比站上 5 日線出場略好）；用美股獨立的風險額度。"],
  ["財報跳空延續", "美股", "財報後第一個交易日開盤跳空 ≥10%，或股價在 60 日線上時 ≥7%。全倉 1%。2013 年起 328 次，每筆平均 +3.2%、勝率 53%（前後兩半都賺）。前一晚盤後大漲會先發預告。",
    "開盤附近買進（系統晚發現的話當天 15:30 前仍可，平均少約 1.5–3%）；持有 15 個交易日；2.5 倍日 ATR 停損；不設固定停利。"],
  ["週末回歸（試驗中）", "美股 99 檔", "美東週六中午到週日 17:00，合約偏離週五收盤 ≥2.5% 且維持 5 分鐘。設計用的 21 檔之外，套到 88 檔新合約也成立（254 筆、勝率 78%）。",
    "反向進場；回到偏離一半停利；偏離擴大到三倍停損；美東週一 09:00 前平倉；倉位減半。"],
  ["不推薦（只追蹤）", "－", "趨勢做空、逆大盤訊號、量價都不符的趨勢訊號、美股 RSI(2) 5 到 10 或分數不夠、風險額度已滿的訊號。網格機器人、資金費率濾網、空頭反彈做空、預掛限價出場研究後否決。",
    "這些訊號在背景照規則追蹤（對照組）；被擋掉的訊號累積 20 筆以上、而且明顯比正式訊號好時，系統每週提醒「濾網檢討」。正式訊號的實戰表現低於研究預期時，新計畫的倉位自動減半。趨勢做空會在警報紀錄顯示「做空觀察」（附價位、不推播），只供參考。"],
];
function mkCell(m) {  // the live rules on the market's last year (radar.market_record)
  if (!m) return '<span class="muted">-</span>';
  return `<span class="${cls(m.avg)}">${m.n} 筆・${pct(m.avg, 2, true)}</span><br><small class="hint">勝率 ${pct(m.win, 0)}</small>`
    + (m.weak ? ' <span class="badge warn" title="低於研究的 95% 範圍：這個訊號最近一年在市場上明顯變弱"><i class="ph ph-warning"></i>偏弱</span>' : "");
}
function plansBox(pl) {  // open plans with live P&L, and the live record next to the research
  if (!pl) return "";
  const rec = Object.values(pl.record || {}), closed = (pl.closed || []).slice(0, 8), WHY = { stop: "停損", tp: "停利", time: "時間到", signal: "出場訊號" };
  const h = pl.heat, sh = Object.values(pl.shadow || {}).filter(x => x.n || x.open);
  const bar = (lab, used, max) => `<span>${lab} <b class="num">${fx(used, 1)}%</b> / ${fx(max, 0)}%</span>
    <div class="pbar ${used >= max * 0.8 ? "hot" : ""}"><span style="width:${Math.min(100, used / max * 100)}%"></span></div>`;
  const heat = h ? `<div class="heat" title="所有進行中的計畫同時打到停損（或災難線）時，帳戶會虧的比例；美股訊號用獨立的額度">${bar("加密風險", h.used, h.max)}${bar("美股風險", h.us_used, h.us_max)}</div>
    ${h.risk_pct > 1 ? `<p class="note">研究建議每筆風險 1%（目前設定 ${fx(h.risk_pct, 1)}%）：總風險上限 ${fx(h.max, 0)}% 時，每筆 2% 會因額度滿而跳過太多訊號，帳戶模擬的夏普從 1.63 掉到 1.45。可在設定裡調整。</p>` : ""}
    ${h.us_max <= 2 ? `<p class="note">美股額度 ${fx(h.us_max, 0)}% 一次放得下 ${Math.max(1, Math.floor(h.us_max / h.risk_pct))} 筆。想讓財報季同時多做幾筆，可以把美股額度提高到 3–4%：2013 年起的模擬年化從約 8% 升到 9–13%、夏普相近（約 1.0），但美股部分的最大回撤從約 −13% 加深到 −17% 至 −22%。</p>` : ""}` : "";
  const ac = pl.account, live = (pl.open || []).reduce((sum, p) => { const x = S.live?.rows.find(r => r.s === p.sym)?.px; return sum + (isNum(x) ? p.notional * p.side * (x / p.entry - 1) : 0); }, 0);
  const acct = ac ? `<div class="pc-acct" title="照每個計畫建議的倉位操作（含成本）的模擬帳戶，從你設定的本金起算"><span>照計畫操作的模擬帳戶</span>
    <b class="num" id="pl-eq">${fx(ac.start + ac.realized + live, 0)} USDT</b><span class="num ${cls(ac.realized + live)}" id="pl-pnl">${pct((ac.realized + live) / ac.start, 2, true)}</span>
    <small class="hint">已實現 ${fx(ac.realized, 1)}・未實現 <span id="pl-unr">${fx(live, 1)}</span>・${ac.n} 筆已結束${ac.since ? `・${esc(timeFmt(ac.since))} 起` : ""}</small></div>` : "";
  return `<section class="panel mb"><h2><i class="ph ph-target"></i>交易計畫<span class="hint">訊號附進場、停損、出場、倉位；系統會跟到計畫結束並記分</span></h2>${acct}${heat}
    ${pl.open?.length ? `<div class="plan-list">${pl.open.map(p => `<div class="has-sym" data-chart="${esc(p.sym)}" data-name="${esc(p.name)}" title="看 ${esc(p.name)} 的 K 線與計畫">${planCard(p)}</div>`).join("")}</div>`
      : `<p class="hint">目前沒有進行中的計畫。加密貨幣訊號在每天本地 ${cryptoClose()} 收盤後產生，美股超賣反彈在美股收盤後，週末回歸在美東週六中午到週日傍晚。</p>`}
    <div class="grid g-2 mt"><div><h3>實戰成績 vs 研究</h3><div class="scroll"><table class="cmp"><thead><tr><th>訊號</th><th class="r">實戰</th><th class="r">研究（2022 年後）</th><th class="r" title="同一套規則回放所有計畫幣與美股最近 12 個月的實際行情（每週更新）">近一年市場</th></tr></thead><tbody>
      ${rec.map(r => `<tr><td>${esc(r.name)}${r.state === "paused" ? ' <span class="badge crit" title="實戰的累積證據顯示優勢可能消失：新訊號只在背景追蹤，回穩後恢復半倉"><i class="ph ph-pause-circle"></i>暫停中</span>' : r.alarm ? ' <span class="badge warn" title="實戰平均低於研究的 95% 區間：新計畫半倉"><i class="ph ph-warning"></i>減半中</span>' : ""}</td>
        <td class="r num">${r.n ? `<span class="${cls(r.avg)}">${r.n} 筆・${pct(r.avg, 2, true)}</span><br><small class="hint">勝率 ${pct(r.win, 0)}・正常 ${pct(r.band[0], 1, true)} ~ ${pct(r.band[1], 1, true)}</small>` : '<span class="muted">尚無</span>'}</td>
        <td class="r num muted">${pct(r.exp_avg, 2, true)}<br><small class="hint">勝率 ${pct(r.exp_win, 0)}</small></td>
        <td class="r num">${mkCell(pl.market?.rows?.[r.key])}</td></tr>`).join("")}</tbody></table></div>
      ${pl.market?.rows ? `<p class="note">「近一年市場」：用同一套進出場規則，回放 ${pl.market.coins} 檔計畫幣${pl.market.stocks ? `與 ${pl.market.stocks} 檔美股` : ""}最近 12 個月的實際行情${pl.market.weekends ? `（週末回歸用系統自己存下的 ${pl.market.weekends} 個週末 5 分鐘 K 線，每週多一個）` : ""}，研究式成交、含成本，${esc(timeFmt(new Date(pl.market.t * 1000).toISOString()))} 更新。樣本比實戰多很多，訊號變弱會先在這裡看到；低於研究範圍會標示，但不會自動改規則。</p>` : ""}
      <p class="note">每筆含手續費、滑價與資金費。實戰欄的「正常」是訊號仍照研究運作時，這麼多筆的平均有 95% 會落在的區間：樣本少時範圍很寬，實戰平均落在範圍內就是運氣的正常波動；低於範圍的下緣代表這個訊號在現在的市場可能變弱了（新計畫會自動減半；持續偏弱會暫停、只在背景追蹤）。規則和每次動作都在<a href="#review" class="lnk">復盤頁</a>。</p>
      <p class="note">整體帳戶回測（2018–2026，每筆 1%、加密總風險 6%）：只照趨勢做多 A/B 與加密超跌反彈操作，年化 61–74%、夏普約 2.1、最大回撤約 −33%。做空會拉低表現，所以只追蹤不推薦。回測有倖存者偏差，實際會比較差，不構成投資建議。</p>
      <details class="guide"><summary>怎麼照下單卡在 Pionex 下單</summary><dl>
        <dt>1. 選合約</dt><dd>Pionex → 合約 → USDT 永續，搜尋卡片「幣對」那一欄（美股是 NVDAX 這種名稱，追蹤 NVDA）。</dd>
        <dt>2. 設槓桿</dt><dd>建議 1X（逐倉）。卡片寫「最高可用 NX」代表在數量不變時，開到 N 倍強平價仍在止損之外；槓桿只改變保證金，不要因為開了槓桿就把數量加大。</dd>
        <dt>3. 開倉</dt><dd>「市價」就用市價單；「限價」就掛限價單，價格照卡片，到期沒成交系統會通知你取消。數量照「數量」那一欄（已按 Pionex 最小單位取整）。</dd>
        <dt>4. 止損</dt><dd>在倉位的「止盈止損」設定觸發價。超跌單的是「保險止損」，只防極端崩盤，離得比較遠是正常的；限價單成交後再設。</dd>
        <dt>5. 止盈</dt><dd>卡片寫「不掛單」的，就不要掛固定止盈：等系統的出場通知（收盤條件成立時會推播平倉卡），照卡片市價平倉並取消剩下的止損單。只有週末回歸會給止盈價，要掛限價單。</dd>
        <dt>6. 收到平倉卡</dt><dd>市價平掉全部數量，取消還掛著的止損／止盈單。卡片會寫這筆的報酬和 USDT 損益，方便你對帳。</dd>
      </dl></details>
      <details class="guide"><summary>研究紀錄（最佳化歷程）</summary><div class="scroll"><table class="cmp"><thead><tr><th>日期</th><th>項目</th><th>結果</th><th>決定</th></tr></thead><tbody>
        ${RESEARCH_LOG.map(([d, it, res, dec]) => `<tr><td class="num muted">${d}</td><td>${esc(it)}</td><td class="hint">${esc(res)}</td><td>${esc(dec)}</td></tr>`).join("")}</tbody></table></div>
        <p class="note">所有測試都要在前後兩段時期、不同的幣池或股票池都成立才採用；只在一段或一個池子有效的，再漂亮也不採用。細節在 plans.py 開頭與 research/ 資料夾。</p></details>
      <details class="guide"><summary>訊號規則說明</summary><dl>${PLAN_GUIDE.map(([n, mk, when, how]) => `<dt>${esc(n)} <span class="pill">${esc(mk)}</span></dt><dd><b>條件</b>${esc(when)}</dd><dd><b>操作</b>${esc(how)}</dd>`).join("")}</dl></details>
      ${sh.length ? `<h3 class="mt">對照組：被濾網擋掉的訊號</h3><div class="scroll"><table class="cmp"><thead><tr><th>原因</th><th class="r">進行中</th><th class="r">已結束</th><th class="r">勝率</th><th class="r">平均每筆</th></tr></thead><tbody>
        ${sh.map(x => `<tr><td>${esc(x.name)}</td><td class="r num">${x.open}</td><td class="r num">${x.n}</td><td class="r num">${x.n ? pct(x.win, 0) : "-"}</td><td class="r num ${cls(x.avg)}">${x.n ? pct(x.avg, 2, true) : "-"}</td></tr>`).join("")}</tbody></table></div>
        <p class="note">這些訊號不會通知，但系統照同樣規則在背景追蹤。如果對照組長期比正式訊號好，代表濾網該調整了。</p>` : ""}</div>
      <div><h3>最近結束</h3>${closed.length ? `<ul class="plan-done">${closed.map(r => `<li class="has-sym" data-chart="${esc(r.sym)}" data-name="${esc(r.name)}"><span>${r.side > 0 ? "多" : "空"} <b>${esc(r.name)}</b> <small class="hint">${esc(r.stats.name)}・${WHY[r.why] || r.why}・${fx(r.days, 1)} 天</small></span><span class="num ${cls(r.ret)}">${pct(r.ret, 2, true)}</span></li>`).join("")}</ul>`
        : '<p class="hint">還沒有結束的計畫。</p>'}</div></div></section>`;
}
function coreBox(rb) {  // the long-term core: the US momentum top five, rebalanced at each month end
  if (!rb?.rows?.length) return "";
  const top = rb.rows.filter(r => r.w > 0);
  return `<section class="panel mb"><h2><i class="ph ph-stack"></i>核心持倉建議<span class="hint">多策略組合的美股部位：動能前五・每月底換股</span></h2>
    <div class="core-list">${top.map(r => `<button type="button" class="mkp" data-chart="${esc(r.token)}_USDT" data-name="${esc(r.token)}">
      <b>${esc(r.t)}</b><small class="hint">${esc(r.name)}</small><span class="num">${pct(r.w, 0)}</span></button>`).join("")}</div>
    <p class="note">若 ${esc(rb.end)} 月底以現價結算，持有上面 ${top.length} 檔（${rb.days ? `還有 ${rb.days} 個交易日` : "本月已結束，下一輪執行換股"}），各占美股核心資金的 ${pct(1 / Math.max(top.length, 1), 0)}。
      ${rb.held?.length ? `模擬帳戶目前持有 ${esc(rb.held.join("、"))}${rb.add.length || rb.drop.length ? `；照現價月底會賣出 ${esc(rb.drop.join("、") || "無")}、買進 ${esc(rb.add.join("、") || "無")}` : "，月底不用換"}。` : ""}
      作法：用 Pionex 美股現貨代幣持有，不設停損，只在月底依排名換股。誠實地說：單獨持有時它和 SPY 差不多（用 2010 年當時的大型股名單重測，年化 14.7% 對 SPY 14.1%）；
      它的價值在和加密趨勢搭配，兩邊幾乎不相關，合起來的多策略組合在無後見之明的名單上夏普約 1.26–1.29。只想要美股的話，直接持有 SPY／QQQ 效果接近。</p></section>`;
}
function levelsBox(lv) {  // where the next close starts (or ends) a plan, with the distance from the live price
  if (!lv) return "";
  const px = s => S.live?.rows.find(r => r.s === s)?.px;
  const near = (s, x) => { const ps = [x.long, x.short, x.dip, x.exit?.px].filter(isNum), p = px(s) ?? x.now; return isNum(p) && ps.length ? Math.min(...ps.map(v => Math.abs(v / p - 1))) : 9; };
  const cr = Object.entries(lv.crypto || {}).filter(([, x]) => x.long || x.short || x.dip || x.exit).map(([s, x]) => ({ s, ...x, d: near(s, x) }))
    .sort((a, b) => a.d - b.d);
  const nowOf = s => px(s) ?? lv.crypto?.[s]?.now, dist = (s, v) => isNum(nowOf(s)) ? ` <small class="muted">${pct(v / nowOf(s) - 1, 1, true)}</small>` : "";
  const usAll = Object.entries(lv.us || {}).map(([s, x]) => ({ s, ...x, d: isNum(px(s)) ? x.buy / px(s) - 1 : x.buy / x.last - 1 }));
  const us = usAll.filter(x => x.ok).sort((a, b) => Math.abs(a.d) - Math.abs(b.d)), usOff = usAll.length - us.length;
  const word = x => [x.long && `收盤站上 <b class="num">${px4(x.long)}</b> 做多${dist(x.s, x.long)}`, x.short && `收盤跌破 <b class="num">${px4(x.short)}</b> 做空${dist(x.s, x.short)}`,
    x.dip && `收盤 ≤ <b class="num">${px4(x.dip)}</b> 超跌買進${dist(x.s, x.dip)}`,
    x.exit && `持有中：收盤${x.exit.above ? "站上" : "跌破"} <b class="num">${px4(x.exit.px)}</b> 出場${dist(x.s, x.exit.px)}`].filter(Boolean).join("<br>");
  const row = (s, name, txt, d, muted) => `<tr class="has-sym" data-chart="${esc(s)}" data-name="${esc(name)}"><td><b>${esc(name)}</b></td><td class="${muted ? "muted" : ""}">${txt}</td>
    <td class="r num ${muted ? "muted" : ""}">${isNum(d) ? pct(d, 1, true) : "-"}</td></tr>`;
  return `<section class="panel mb"><h2><i class="ph ph-crosshair-simple"></i>下一個收盤的訊號價位<span class="hint">收盤價落在這裡就會出現交易計畫；距離是相對現價</span></h2>
    <div class="grid g-2"><div><h3>加密貨幣<span class="hint">本地 ${cryptoClose()} 收盤・${lv.btc_up === false ? "BTC 在 200 日線下：不做多也不建議做空，保持空手" : "BTC 在 200 日線上：做多與超跌買進"}</span></h3>
      ${cr.length ? `<div class="scroll lv-scroll"><table class="cmp"><tbody>${cr.map(x => row(x.s, x.name, word(x), null, false)).join("")}</tbody></table></div>` : '<p class="hint">趨勢資料載入中。</p>'}</div>
      <div><h3>美股合約<span class="hint">全部 ${usAll.length} 檔 Pionex 美股・美東 16:00 收盤的超賣反彈買點</span></h3>
      ${us.length ? `<div class="scroll lv-scroll"><table class="cmp"><tbody>${us.map(x => row(x.s, x.name, `收盤 ≤ <b class="num">${px4(x.buy)}</b> 買進${x.pts === 1 ? ' <small class="muted">需大盤也超賣</small>' : ""}`, x.d, false)).join("")}</tbody></table></div>`
        : `<p class="hint">${usAll.length ? "目前沒有適用的超賣買點。" : "美股資料載入中。"}</p>`}
      ${usOff ? `<p class="hint">另外 ${usOff} 檔 Pionex 美股合約目前不適用（股價在 200 日線下、已在超賣區、分數不夠，或 SPY 在 200 日線下）。</p>` : ""}
      ${lv.earnings?.length ? `<p class="note">兩週內財報（${lv.earnings.length} 檔）：${lv.earnings.slice(0, 14).map(e => `<span class="has-sym lnk" data-chart="${esc(e.sym)}" data-name="${esc(e.name)}">${esc(e.name)}</span> ${esc(timeFmt(e.t))}`).join("、")}${lv.earnings.length > 14 ? "…" : ""}。
        財報後開盤跳空 ≥10%（或股價在 60 日線上時 ≥7%）會出現「財報跳空延續」計畫：持有 15 個交易日。另外，財報前 5–10 天股價平均比大盤多漲約 0.3%，優勢小所以不另發訊號。</p>` : ""}</div></div>
    <p class="note">加密貨幣的價位是三條均線（20/50/100 日）的收盤翻轉點；美股是 RSI(2) 跌破 5、而且仍在 200 日線上的最高收盤價；還要在三項加分條件（大盤也超賣、高於 200 日線 6% 以上、5 日跌幅達 2.5 倍 ATR）中符合兩項才會發出計畫。等級與倉位在訊號出現時依當天成交量等條件決定。</p></section>`;
}
function paintPlans() {  // live P&L of open plans and the plan account, from the streamed board
  const pl = S.radar?.snap?.plans, ac = pl?.account;
  if (ac && $("#pl-eq")) {
    const live = (pl.open || []).reduce((sum, p) => { const x = S.live?.rows.find(r => r.s === p.sym)?.px; return sum + (isNum(x) ? p.notional * p.side * (x / p.entry - 1) : 0); }, 0);
    $("#pl-eq").textContent = `${fx(ac.start + ac.realized + live, 0)} USDT`;
    $("#pl-pnl").textContent = pct((ac.realized + live) / ac.start, 2, true);
    $("#pl-pnl").className = `num ${cls(ac.realized + live)}`;
    $("#pl-unr").textContent = fx(live, 1);
  }
  document.querySelectorAll("[data-pnl]").forEach(el => {
    const px = S.live?.rows.find(r => r.s === el.dataset.pnl)?.px;
    if (!isNum(px)) return;
    const r = +el.dataset.side * (px / +el.dataset.entry - 1);
    el.textContent = pct(r, 2, true);
    el.className = `num pc-pnl ${cls(r)}`;
  });
}

function focusBox(items) {  // what to read first, in plain words
  if (!items) return "";
  return `<section class="panel mb focus-box"><h2><i class="ph ph-crosshair"></i>現在要注意的事</h2>${items.length
    ? `<ul class="focus-list">${items.map(x => `<li class="al ${LV[x.lv]?.[2] || ""}${x.sym ? " has-sym" : ""}" ${x.sym ? `data-chart="${esc(x.sym)}" data-name="${esc(x.sym.replace(/_USDT(_PERP)?$/, ""))}"` : ""}>
        <i class="ph ${x.icon}" aria-hidden="true"></i><span>${esc(x.text)}</span></li>`).join("")}</ul>`
    : '<p class="lead-sm">目前一切平穩：沒有部位接近觸發價，帳戶回撤都在 5% 以內，主要市場沒有異常波動。</p>'}</section>`;
}

function radarStatus(s) {
  if (!s.t) return '<span class="pill"><i class="ph ph-hourglass"></i>啟動中</span>';
  const stale = s.stale || (Date.now() - new Date(s.t)) / 1000 > 90;
  const h = S.live?.health || s.stream || {}, on = h.connected && h.live > 0;
  return `<span class="pill ${stale ? "warn" : ""}" title="最後全市場掃描 ${esc(timeFmt(s.t))}">${stale ? '<i class="ph ph-warning"></i>掃描延遲' : '<span class="live" aria-hidden="true"></span>掃描中'}・${s.n} 個市場</span>
    <span class="pill ${on ? "" : "warn"}" id="r-stream" title="WebSocket 即時串流">${on ? `<i class="ph ph-lightning"></i>即時 ${h.live}/${h.symbols}` : '<i class="ph ph-warning"></i>串流重連中'}</span>`;
}

function radarPulse(s) {
  const p = s.market?.pulse || {}, g = (s.gaps || []).find(x => x.name === "QQQX");
  const coin = (k, n) => { const x = p[k]; return x ? kpi(n, px4(x.px), `1 小時 ${pct(x.h1, 2, true)}<br>24 小時 ${pct(x.d1, 1, true)}`) : ""; };
  return coin("btc", "BTC") + coin("eth", "ETH")
    + kpi("市場廣度", isNum(p.breadth) ? pct(p.breadth, 0) : "-", `主要合約 24 小時上漲的比例・中位數 ${pct(p.median_d1, 1, true)}`)
    + kpi("資金費率中位數", isNum(p.median_funding) ? pct(p.median_funding, 1, true) : "統計中", "年化；越高代表多單越擁擠")
    + (g ? kpi("QQQX vs 收盤", pct(g.gap, 2, true), s.us_open ? "美股交易中" : "休市中的代幣報價", cls(g.gap)) : "")
    + kpi("異常波動", String(p.hot ?? 0), "15 分鐘波動超過平常 3 倍的市場");
}

function ruler(r) {
  const x = d => 50 + Math.max(-1, Math.min(1, d / 0.1)) * 50, dn = r.down ? x(r.down.dist) : 0, up = r.up ? x(r.up.dist) : 100;
  const lab = `往下${r.down ? " " + pct(r.down.dist, 1) : "超過 30%"}、往上${r.up ? " " + pct(r.up.dist, 1, true) : "超過 30%"}訊號會改變`;
  return `<div class="ruler" role="img" aria-label="${lab}"><span class="zone" style="left:${dn}%;width:${up - dn}%"></span>
    ${r.down ? `<span class="mk dn" style="left:${dn}%"></span>` : ""}${r.up ? `<span class="mk upm" style="left:${up}%"></span>` : ""}<span class="now"></span></div>`;
}

function trigTable(rows) {
  if (!rows.length) return '<div class="empty-sm"><p class="hint">還沒有在跑的策略。到「多策略組合」或「策略機器人」開始模擬後，這裡會列出每個部位的觸發價。</p></div>';
  const side = (x, dir) => x ? `<span class="num">${px4(x.px)}</span><small><span class="num ${dir}">${pct(x.dist, 1, true)}</span> → ${esc(x.to_txt)}</small>` : '<small class="muted">±30% 內不變</small>';
  const pos = p => p === "多" ? '<span class="pos up">多單</span>' : p === "空" ? '<span class="pos down">空單</span>' : '<span class="pos muted">空手</span>';
  return `<div class="scroll"><table class="cmp trig"><thead><tr><th>標的</th><th>部位</th><th class="r">現價</th><th>收盤訊號</th><th class="r">收盤翻轉機率</th><th>觸發距離</th><th class="r">往下觸發</th><th class="r">往上觸發</th><th class="r">下次收盤</th></tr></thead><tbody>
    ${rows.map(r => {
      const flip = Math.abs(r.live - r.held) > 1e-9, near = !flip && r.near < 0.01;
      return `<tr class="${flip ? "flip" : ""}" data-s="${esc(r.sym)}"><td><b>${esc(r.name)}</b><small class="muted">${esc(r.acct)}</small></td><td>${pos(r.pos)}</td>
        <td class="r num">${px4(r.px)}</td>
        <td>${esc(r.held_txt)}${flip ? `<div><span class="badge warn"><i class="ph ph-shuffle"></i>現價收盤會變成${esc(r.live_txt)}</span></div>` : near ? '<div><span class="badge info">離觸發不到 1%</span></div>' : ""}</td>
        <td class="r" title="依近 30 根 K 線的波動、到收盤剩下的時間估計"><span class="num ${r.p >= 0.6 ? "warn-t" : ""}">${pct(r.p, 0)}</span><div class="pbar ${r.p >= 0.6 ? "hot" : ""}"><span style="width:${Math.round(r.p * 100)}%"></span></div></td>
        <td>${ruler(r)}</td><td class="r stack">${side(r.down, "down")}</td><td class="r stack">${side(r.up, "up")}</td><td class="r hint">${closesIn(r.closes)}</td></tr>`;
    }).join("")}</tbody></table></div>`;
}

function alertFeed(list) {
  list = list || [];
  const f = S.radarLv || "all", xs = list.filter(a => f === "all" || a.level === f);
  const n = k => list.filter(a => a.level === k).length;
  return `<div class="chips" role="group" aria-label="篩選警報等級">${[["all", "全部"], ...Object.entries(LV).map(([k, v]) => [k, v[0]])].map(([k, l]) =>
      `<button class="chip" data-lv="${k}" aria-pressed="${f === k}">${l}${k === "all" ? "" : ` <span class="num">${n(k)}</span>`}</button>`).join("")}</div>
    ${xs.length ? `<ul class="feed">${xs.slice(0, 80).map(a => `<li class="al ${LV[a.level]?.[2] || ""}${a.sym ? " has-sym" : ""}" ${a.sym ? `data-chart="${esc(a.sym)}" data-name="${esc(a.sym.replace(/_USDT(_PERP)?$/, ""))}" title="點一下看 ${esc(a.sym.replace(/_USDT(_PERP)?$/, ""))} 的 K 線"` : ""}><i class="ph ${LV[a.level]?.[1] || "ph-info"}" aria-hidden="true"></i>
      <div><div class="al-h"><b>${esc(a.title)}</b><time class="hint" datetime="${esc(a.t)}" title="${esc(timeFmt(a.t))}">${ago(a.t)}</time></div>${a.plan ? planCard(a.plan) : `<p class="pre">${esc(a.body)}</p>`}<small class="hint">${LV[a.level]?.[0] || ""}</small></div></li>`).join("")}</ul>`
      : `<div class="empty-sm mt"><p class="hint">${f === "all" ? "還沒有警報。訊號即將翻轉、成交、回撤、急漲急跌、美股盤外跳空時，會記錄在這裡並通知你。" : "這個等級目前沒有警報。"}</p></div>`}`;
}

const KIND_NAME = { flip: "訊號翻轉預告", shock: "急漲急跌", gap: "美股盤外跳空", market: "全市場急變" };
function scoreBox(sc) {
  if (!sc) return "";
  const H = [[900, "15 分"], [3600, "1 小時"], [14400, "4 小時"], [86400, "24 小時"]];
  const kinds = [...new Set(sc.table.map(x => x.kind))];
  const cell = (k, h) => { const x = sc.table.find(r => r.kind === k && r.h === h); return x ? `<td class="r num"><b class="${x.hit >= 0.5 ? "up" : "down"}">${pct(x.hit, 0)}</b><small class="muted"> ${x.n} 筆・${pct(x.avg, 2, true)}</small></td>` : '<td class="r muted">-</td>'; };
  return `<div class="grid g-2">
    <div>${kinds.length ? `<div class="scroll"><table class="cmp"><thead><tr><th>警報類型</th>${H.map(([, l]) => `<th class="r">${l}後</th>`).join("")}</tr></thead><tbody>
      ${kinds.map(k => `<tr><td>${esc(KIND_NAME[k] || k)}</td>${H.map(([h]) => cell(k, h)).join("")}</tr>`).join("")}</tbody></table></div>`
      : '<div class="empty-sm"><p class="hint">還沒有可以對答案的警報。每則急漲急跌、翻轉預告、跳空警報發出後 15 分鐘起會開始計分。</p></div>'}
      <p class="note">命中率是之後真的往警報方向走的比例；小字是筆數和平均漲跌（以警報方向為正）。急漲急跌如果命中率低於五成，代表這類急動之後比較常反轉。</p></div>
    <div><h3>翻轉機率準不準</h3>${sc.calib.length ? `<table class="cmp"><thead><tr><th>預測機率</th><th class="r">平均預測</th><th class="r">實際翻轉</th><th class="r">樣本</th></tr></thead><tbody>
      ${sc.calib.map(b => `<tr><td class="num">${pct(b.lo, 0)}–${pct(b.lo + 0.2, 0)}</td><td class="r num">${pct(b.pred, 0)}</td><td class="r num">${pct(b.real, 0)}</td><td class="r num">${b.n}</td></tr>`).join("")}</tbody></table>
      <p class="lead-sm mt">Brier 分數 ${fx(sc.brier, 3)}（越低越準，亂猜是 0.25），共 ${sc.bars} 根 K 線、${sc.samples} 個預測。</p>`
      : '<div class="empty-sm"><p class="hint">每個交易日收盤後，會拿白天預測的翻轉機率和實際結果比對。第一根 K 線收完就會開始累積。</p></div>'}
      <p class="lead-sm mt">歷史驗證：重播近 104 天、15 檔幣每 15 分鐘的預測（${fx(sc.hist.n, 0)} 次），${sc.hist.bins.slice(0, 3).map(b => `預測 ${pct(b[0], 0)}–${pct(b[1], 0)} 時實際翻轉 ${pct(b[3], 0)}`).join("、")}；Brier ${fx(sc.hist.brier, 3)}，只用平均翻轉率去猜是 ${fx(sc.hist.base, 3)}。用前半段校準、後半段檢驗，推播出去的翻轉預告有 <b>${pct(sc.hist.oos_push, 0)}</b> 真的發生。</p>
      <p class="lead-sm mt">畫面上的機率已經依實際結果校準${sc.live_map ? "（目前用即時累積的紀錄）" : "（目前用歷史重播；即時紀錄滿 300 筆後改用即時資料）"}。校準後機率 ≥ <b>${pct(sc.flip_push, 0)}</b> 才推播到手機。</p></div></div>`;
}

function healthBox(h) {  // is the fund's thesis holding up?
  if (!h) return "";
  const sl = [["us", "美股動能"], ["crypto", "加密趨勢"], ["fund", "整個組合"]];
  const liq = isNum(h.liq_move) ? (Math.abs(h.liq_move) >= 1 ? `單邊行情不會爆倉（要${h.liq_move < 0 ? "跌" : "漲"}超過 100%）` : `所有資產同時${h.liq_move < 0 ? "下跌" : "上漲"} ${pct(Math.abs(h.liq_move), 0)} 會碰到維持保證金`) : "-";
  return `<h3 class="mt">策略健康<span class="hint">模型用最新收盤計算，每 10 分鐘更新</span></h3>
    <div class="scroll"><table class="cmp"><thead><tr><th>部位</th><th class="r">近 60 天</th><th class="r">距高點</th><th class="r">研究期最深</th></tr></thead><tbody>
    ${sl.map(([k, l]) => `<tr><td>${l}</td><td class="r num ${cls(h.r60[k])}">${pct(h.r60[k], 1, true)}</td><td class="r num ${h.dd[k] <= 0.8 * h.worst[k] ? "warn-t" : ""}">${pct(h.dd[k], 1)}</td><td class="r num muted">${pct(h.worst[k], 0)}</td></tr>`).join("")}</tbody></table></div>
    <p class="lead-sm mt">美股與加密趨勢近 60 天相關係數 <b class="num ${h.corr60 >= 0.5 ? "warn-t" : ""}">${fx(h.corr60, 2)}</b>（研究期間 ${fx(h.corr_hist, 2)}；越低分散效果越好）。爆倉距離：${liq}。</p>`;
}

function acctTable(rows) {
  if (!rows.length) return '<div class="empty-sm"><p class="hint">還沒有模擬帳戶。</p></div>';
  return `<div class="scroll"><table class="cmp"><thead><tr><th>帳戶</th><th class="r">淨值</th><th class="r">報酬</th><th class="r">距高點</th><th class="r">成交</th><th class="r">等待</th></tr></thead><tbody>
    ${rows.map(a => `<tr><td>${esc(a.name)}</td><td class="r num">${money(a.equity)}</td><td class="r num ${cls(a.total)}">${pct(a.total, 2, true)}</td>
      <td class="r num ${a.dd < -0.05 ? "down" : ""}">${pct(a.dd, 1)}</td><td class="r num">${a.fills}</td><td class="r num">${a.pending || "-"}</td></tr>`).join("")}</tbody></table></div>`;
}

function rebalBox(r) {
  if (!r) return '<div class="empty-sm"><p class="hint">行情資料不完整，稍後再試。</p></div>';
  const chg = r.add.length || r.drop.length;
  return `<p class="lead-sm">下次換股：<b>${dayFmt(r.end)}</b>（${r.days ? `還有 ${r.days} 個交易日` : "本月已結束"}）。${chg
      ? `若以現價結算，會<b class="down">賣出 ${esc(r.drop.join("、") || "無")}</b>、<b class="up">買進 ${esc(r.add.join("、") || "無")}</b>。` : "以現價結算的話，持股不會改變。"}</p>
    <div class="scroll mt"><table class="cmp"><thead><tr><th class="r">排名</th><th>代幣</th><th class="r">動能分數</th><th>現在</th><th>若現在結算</th></tr></thead><tbody>
    ${r.rows.map(x => `<tr class="${x.w ? "pick" : ""}"><td class="r num">${x.rank ?? "-"}</td><td>${esc(x.token)}<small class="muted"> ${esc(x.name)}</small></td>
      <td class="r num ${cls(x.score)}">${pct(x.score, 1, true)}</td><td>${r.held.includes(x.token) ? "持有" : '<span class="muted">-</span>'}</td><td>${x.w ? "入選" : '<span class="muted">-</span>'}</td></tr>`).join("")}</tbody></table></div>`;
}

function moverTable(rows) {
  if (!rows.length) return '<div class="empty-sm"><p class="hint">等待第一輪 24 小時統計。</p></div>';
  return `<div class="scroll"><table class="cmp"><thead><tr><th>標的</th><th class="r">現價</th><th class="r">15 分</th><th class="r">1 小時</th><th class="r">24 小時</th><th class="r">異常度</th><th class="r">成交額</th></tr></thead><tbody>
    ${rows.map(x => `<tr data-s="${esc(x.sym)}"><td><b>${esc(x.name)}</b><small class="muted"> ${x.perp ? "合約" : "現貨"}${x.held.length ? "・持有中" : ""}</small></td><td class="r num">${px4(x.px)}</td>
      <td class="r num ${cls(x.m15)}">${pct(x.m15, 2, true)}</td><td class="r num ${cls(x.h1)}">${pct(x.h1, 1, true)}</td><td class="r num ${cls(x.d1)}">${pct(x.d1, 1, true)}</td>
      <td class="r num ${isNum(x.z15) && Math.abs(x.z15) >= 4 ? "warn-t" : ""}">${isNum(x.z15) ? fx(Math.abs(x.z15), 1) + " 倍" : "-"}</td><td class="r num">${compact.format(x.amount)}</td></tr>`).join("")}</tbody></table></div>`;
}

function fundingBox(f) {
  if (!f || !f.known) return '<div class="empty-sm"><p class="hint">正在逐一查詢各合約的資金費結算週期，幾分鐘後就會出現。</p></div>';
  const list = (xs, title) => `<div><h3>${title}</h3>${xs.length ? `<table class="cmp"><tbody>${xs.map(x => `<tr><td>${esc(x.name)}${x.held.length ? '<small class="muted"> 持有中</small>' : ""}</td>
    <td class="r num">${pct(x.ann, 0, true)}</td><td class="r hint">每 ${fx(x.ivl, 0)} 小時</td></tr>`).join("")}</tbody></table>` : '<p class="hint">目前沒有。</p>'}</div>`;
  return `<div class="grid g-2 tight">${list(f.hi, "多方最擁擠")}${list(f.lo, "空方最擁擠")}</div>
    <p class="note">已知結算週期的合約 ${f.known} 檔，其餘會在背景逐步補齊。資金費代表單邊擁擠和持倉成本。研究（2020–2026，58 檔幣）：空方擁擠（年化 −20% 到 −100%）之後 10 天平均反彈約 +3%，前後兩段都成立，用 Pionex 自己的資金費也一樣；但這類單常和其他部位一起在恐慌時虧損，放進帳戶反而拉低整體表現，所以系統不發計畫，只供參考。多方擁擠時做空會賠錢：擁擠的多單常繼續漲。</p>`;
}

function cfgPanel(c) {
  const on = new Set(c.push);
  return `<section class="panel mb"><h2>通知設定</h2><form id="r-cfg-form" class="cfg">
    <label class="check"><input type="checkbox" id="rc-mac" ${c.mac ? "checked" : ""}><span><b>macOS 通知中心</b><small>伺服器就在這台 Mac 上，瀏覽器關掉也會跳通知。第一次可能要到「系統設定 → 通知 → 指令編寫程式」允許通知。</small></span></label>
    <div class="field"><label for="rc-ntfy">手機推播（ntfy 頻道名稱）</label>
      <div class="row-btns"><input id="rc-ntfy" value="${esc(c.ntfy)}" placeholder="留空 = 不推播到手機" spellcheck="false" autocomplete="off" maxlength="64">
        <button type="button" class="btn ghost" data-act="gen"><i class="ph ph-shuffle"></i>產生隨機名稱</button></div>
      <small>在手機安裝免費的 ntfy App（iOS、Android），按「+」訂閱同一個名稱就會收到推播。頻道是公開的，知道名稱的人都能訂閱，所以請用隨機名稱。</small></div>
    <fieldset class="field"><legend>推播哪些等級</legend><div class="chips">${Object.entries(LV).map(([k, v]) => `<button type="button" class="chip" data-push="${k}" aria-pressed="${on.has(k)}"><i class="ph ${v[1]}"></i> ${v[0]}</button>`).join("")}</div>
      <small>建議只推播「緊急」和「需要動作」；其他等級一樣會留在警報紀錄裡。</small></fieldset>
    <div class="field"><label for="rc-q1">勿擾時段</label>
      <div class="row-btns"><select id="rc-q1" aria-label="勿擾開始">${hourOpts(c.quiet?.[0], "不設定")}</select><span class="hint">到</span><select id="rc-q2" aria-label="勿擾結束">${hourOpts(c.quiet?.[1] ?? 7)}</select></div>
      <small>這段時間只推播「緊急」，其他警報照樣記錄在警報紀錄裡。用這台電腦的時間。</small></div>
    <div class="row-btns"><button class="btn"><i class="ph ph-floppy-disk"></i>儲存</button><button type="button" class="btn ghost" data-act="test"><i class="ph ph-paper-plane-tilt"></i>傳送測試通知</button></div>
  </form></section>`;
}

const hourOpts = (v, none) => (none ? `<option value="">${none}</option>` : "") + Array.from({ length: 24 }, (_, h) => `<option value="${h}" ${v === h ? "selected" : ""}>${String(h).padStart(2, "0")}:00</option>`).join("");
async function saveRadarCfg() {
  const q1 = $("#rc-q1").value, quiet = q1 === "" ? null : [+q1, +$("#rc-q2").value];
  const body = { mac: $("#rc-mac").checked, ntfy: $("#rc-ntfy").value.trim(), push: $$("[data-push]").filter(x => x.getAttribute("aria-pressed") === "true").map(x => x.dataset.push), quiet };
  S.radar.cfg = await api("/api/radar/config", body, "PUT");
}

async function radarAction(e) {
  const tb = e.target.closest("[data-rtab]");
  if (tb) {
    store.set("radarTab", tb.dataset.rtab);
    $$("[data-rtab]").forEach(x => x.setAttribute("aria-selected", x === tb));
    $$(".r-tab").forEach(x => x.hidden = x.dataset.tab !== tb.dataset.rtab);
    requestAnimationFrame(() => charts.forEach(c => c.resize()));
    return;
  }
  const row = e.target.closest("tr[data-s]");
  if (row && !e.target.closest("button,a,input")) return openChart(row.dataset.s, row.querySelector("b")?.textContent);
  const b = e.target.closest("[data-act],[data-lv],[data-push]");
  if (!b) return;
  if (b.dataset.lv) { S.radarLv = b.dataset.lv; renderRadar(); return; }
  if (b.dataset.push) { b.setAttribute("aria-pressed", b.getAttribute("aria-pressed") !== "true"); return; }
  const act = b.dataset.act;
  if (act === "cfg") {
    const box = $("#r-cfg"), open = box.hidden;
    if (open) {
      box.innerHTML = cfgPanel(S.radar.cfg);
      $("#r-cfg-form").onsubmit = ev => { ev.preventDefault(); saveRadarCfg().then(() => toast("通知設定已儲存", "ph-bell-simple")).catch(err => toast(err.message, "ph-warning-circle")); };
    }
    box.hidden = !open;
    b.setAttribute("aria-expanded", open);
  } else if (act === "gen") {
    const a = crypto.getRandomValues(new Uint8Array(10));
    $("#rc-ntfy").value = "quantdesk-" + [...a].map(x => "abcdefghijkmnpqrstuvwxyz23456789"[x % 32]).join("");
  } else if (act === "test") {
    b.disabled = true;
    try {
      await saveRadarCfg();
      const r = await api("/api/radar/test", {}), bad = Object.entries(r).filter(([, v]) => v), name = k => (k === "mac" ? "macOS" : "手機");
      toast(bad.length ? `${bad.map(([k, v]) => `${name(k)}失敗：${v}`).join("；")}` : `已送出測試通知到${Object.keys(r).map(name).join("和")}`, bad.length ? "ph-warning-circle" : "ph-paper-plane-tilt", 6000);
    } catch (err) { toast(err.message, "ph-warning-circle"); }
    finally { b.disabled = false; }
  }
}

// alerts reach every page: toast + bell badge; the radar page itself refreshes every 20 seconds while open
function onAlerts(xs, quiet = false) {
  quiet = quiet || ALERT.last === 0;  // the first batch is history: badge it, don't toast it
  xs = xs.filter(a => a.id > ALERT.last);
  if (!xs.length) return;
  ALERT.last = xs[xs.length - 1].id;
  ALERT.items = ALERT.items.concat(xs).slice(-300);
  if (!quiet) {
    xs.filter(a => a.level === "critical" || a.level === "action").slice(-3).forEach(a => toast(`${a.title}：${a.body}`, LV[a.level][1], 10000));
    if (S.view === "radar") loadRadar(true);
  }
  setBell();
}
let ES = null, esAt = 0;
async function pollAlerts() {
  if (Date.now() - esAt < 20000) return;  // the live stream is delivering them already
  try { onAlerts((await api(`/api/alerts?after=${ALERT.last}`)).alerts || []); }
  catch { /* server restarting: the next round catches up */ }
}
function liveConnect() {  // server-sent events: the board every second, alerts the moment they fire; the browser reconnects by itself
  if (ES || !window.EventSource) return;
  ES = new EventSource(`/api/live?after=${ALERT.last}`);
  ES.addEventListener("live", e => { esAt = Date.now(); paintLive(JSON.parse(e.data)); });
  ES.addEventListener("alert", e => { esAt = Date.now(); onAlerts(JSON.parse(e.data)); });
}

const TAPE = ["SPYX_USDT_PERP", "QQQX_USDT_PERP", "NVDAX_USDT_PERP", "AAPLX_USDT_PERP", "MSFTX_USDT_PERP", "TSLAX_USDT_PERP",
  "METAX_USDT_PERP", "AMZNX_USDT_PERP", "GOOGLX_USDT_PERP", "BTC_USDT_PERP", "ETH_USDT_PERP", "SOL_USDT_PERP", "PAXG_USDT"];
function paintTape(d) {  // the exchange's 24/7 prices on the overview: stocks against their last official close
  const box = $("#mk-live");
  if (!box) return;
  const rows = TAPE.map(s => d.rows.find(r => r.s === s)).filter(Boolean), name = r => (r.n === "PAXG" ? "黃金" : r.n);
  box.innerHTML = '<span class="tape-lab"><i class="ph ph-lightning"></i>交易所即時</span>' + rows.map(r => `<button type="button" class="tk" data-chart="${esc(r.s)}" data-name="${esc(name(r))}"
    title="${r.k === "s" ? "Pionex 永續合約，對比 " + esc(r.base) : "對比 24 小時前"}；點一下看 24 小時 K 線"><span>${esc(name(r))}</span><b class="num">${px4(r.px)}</b><span class="num ${cls(r.chg)}">${pct(r.chg, 2, true)}</span></button>`).join("");
}
const BOARD = { c: ["主流加密貨幣", "永續合約・漲跌對比 24 小時前"], s: ["美股・交易所 24 小時報價", "Pionex 永續合約・漲跌對比最近一次正式收盤"] };
const VOTE_TXT = v => v > 0.5 ? "強多" : v > 0 ? "偏多" : v < -0.5 ? "強空" : "偏空";
function boardHtml(d) {
  const panel = k => `<section class="panel"><h2>${BOARD[k][0]}<span class="hint">${BOARD[k][1]}</span></h2><div class="scroll"><table class="cmp board-t">
    <thead><tr><th>標的</th><th class="r">現價</th><th class="r">漲跌</th><th class="r">5 分</th><th class="r">1 小時</th>${k === "c" ? '<th title="20/50/100 日線投票：多策略組合用的趨勢訊號">趨勢</th>' : ""}<th class="hide-sm">近 2 小時</th></tr></thead>
    <tbody>${d.rows.filter(r => r.k === k).map(r => `<tr data-s="${esc(r.s)}"><td><b>${esc(r.n)}</b>${r.held ? ' <span class="dot-held" title="模擬帳戶持有中"></span>' : ""}</td>
      <td class="r num px"></td><td class="r num chg"></td><td class="r num m5"></td><td class="r num h1"></td>
      ${k === "c" ? '<td class="tr-cell"><div class="vote tv" role="img"><span></span></div><span class="tl"></span></td>' : ""}
      <td class="sp hide-sm"></td></tr>`).join("")}</tbody></table></div></section>`;
  return `<div class="grid g-2 mb">${panel("c")}${panel("s")}</div>
    <p class="note board-note">報價來自 Pionex WebSocket 盤口，每秒更新，<span id="b-hint"></span>。5 分鐘漲跌標成橘色，代表 15 分鐘內的波動超過平常 3 倍。趨勢是多策略組合用的 20/50/100 日線投票（用 Pionex 合約自己的日 K），小字是離最近翻轉價的距離，橘色代表現價收盤會翻轉。藍點是模擬帳戶持有中；點任何一列可以看 24 小時 K 線、買賣力道和觸發價。</p>`;
}
const bar = (el, v) => { const w = isNum(v) ? Math.min(Math.abs(v), 1) * 50 : 0; el.style.cssText = v >= 0 ? `left:50%;width:${w}%;background:var(--up)` : `right:50%;width:${w}%;background:var(--down)`; };
function paintLive(d) {
  S.live = d;
  if (d.spark) S.liveSpark = d.spark;
  if (S.chart) liveChart(d.rows);
  const tp = S.view === "ticker" && S.tk?.pionex, tk = tp && d.rows.find(r => r.s === tp.sym);
  if (tk && $("#tk-px")) { tp.mid = tk.px; tp.chg = tp.base ? tk.px / tp.base - 1 : null; $("#tk-px").innerHTML = pionexPill(tp); }
  if (S.view === "market" && !document.hidden) { paintTape(d); paintPlans(); }
  if (S.view === "stocks" && !document.hidden) $$("#v-stocks [data-x]").forEach(el => { const r = d.rows.find(x => x.s === el.dataset.x); if (r) el.innerHTML = xpxTxt(r.px, +el.dataset.last); });
  if (S.view === "sim" && !document.hidden) { const id = simId(), eq = ({ fund: liveFund, paper: livePaper, bots: liveBots })[id](d); if (isNum(eq)) simCardEq(id, eq); }
  const box = $("#r-board");
  if (!box || S.view !== "radar" || document.hidden) return;
  paintPlans();
  if (box.dataset.n !== String(d.rows.length)) { box.innerHTML = boardHtml(d); box.dataset.n = d.rows.length; }
  const up = d.spark ? css("--up") : "", dn = d.spark ? css("--down") : "";
  const put = (td, html, c = "") => { if (!td) return; if (td.innerHTML !== html) td.innerHTML = html; if (td.dataset.c !== c) { td.classList.remove("up", "down", "warn-t"); if (c) td.classList.add(c); td.dataset.c = c; } };
  for (const r of d.rows) {
    const tr = box.querySelector(`tr[data-s="${CSS.escape(r.s)}"]`);
    if (!tr) continue;
    const q = sel => tr.querySelector(sel), prev = +tr.dataset.px, hot = isNum(r.z) && Math.abs(r.z) >= 3;
    if (prev && r.px !== prev) { tr.classList.remove("tick-up", "tick-dn"); void tr.offsetWidth; tr.classList.add(r.px > prev ? "tick-up" : "tick-dn"); }
    tr.dataset.px = r.px;
    put(q(".px"), px4(r.px)); put(q(".chg"), pct(r.chg, 2, true), cls(r.chg)); put(q(".m5"), pct(r.m5, 2, true), hot ? "warn-t" : cls(r.m5)); put(q(".h1"), pct(r.h1, 2, true), cls(r.h1));
    q(".m5").title = isNum(r.z) ? `15 分鐘波動約平常的 ${fx(Math.abs(r.z), 1)} 倍` : "";
    if (q(".tr-cell") && isNum(r.v)) {
      const flip = Math.abs(r.v - r.vh) > 1e-9;
      bar(q(".tv span"), r.v);
      q(".tv").setAttribute("aria-label", `趨勢投票 ${fx(r.v, 2)}`);
      put(q(".tl"), `${VOTE_TXT(r.v)} <small class="num">${pct(r.nd, 1, true)}</small>`, flip ? "warn-t" : "");
      q(".tr-cell").title = `${flip ? `昨日收盤是${VOTE_TXT(r.vh)}，現價收盤會變成${VOTE_TXT(r.v)}。` : ""}最近的翻轉價在 ${pct(r.nd, 1, true)}；今天收盤翻轉的機率約 ${pct(r.pf, 0)}。`;
    }
    if (d.spark && S.liveSpark[r.s]?.length > 1) { const v = S.liveSpark[r.s]; q(".sp").innerHTML = spark(v, v[v.length - 1] >= v[0] ? up : dn, 72, 22); }
  }
  const h = d.health, hint = $("#b-hint"), pill = $("#r-stream");
  if (hint) hint.textContent = h.connected ? `目前 ${h.live}/${h.symbols} 個市場即時、每秒 ${fx(h.rate, 0)} 則更新` : "串流重新連線中，暫用 20 秒一次的報價";
  if (pill) pill.innerHTML = h.connected && h.live ? `<i class="ph ph-lightning"></i>即時 ${h.live}/${h.symbols}${isNum(h.lat_ms) ? `・延遲 ${fx(h.lat_ms, 0)} ms` : ""}` : '<i class="ph ph-warning"></i>串流重連中';
  if (pill) pill.title = "WebSocket 即時串流；延遲是交易所時間戳到這台電腦收到的中位數";
}
function setBell() {
  const n = ALERT.items.filter(a => a.id > ALERT.seen && (a.level === "critical" || a.level === "action")).length;
  $("#bellN").hidden = !n;
  $("#bellN").textContent = n > 99 ? "99+" : n;
  $("#bellBtn").title = n ? `${n} 則新警報` : "即時雷達警報";
}
function markSeen() {
  ALERT.seen = Math.max(ALERT.seen, ALERT.last, ...(S.radar?.alerts || []).map(a => a.id));
  store.set("alertSeen", ALERT.seen);
  setBell();
}
$("#bellBtn").onclick = () => go("radar");
setInterval(pollAlerts, 15000);
setInterval(() => { if (S.view === "radar" && !document.hidden) loadRadar(true); }, 20000);

/* ================================================================ chart drawer: any Pionex market, live candles */
// Candles narrower than a couple of screen pixels smear after anti-aliasing, so the drawer opens on the last
// CHART_SHOW bars; the rest of the 500-bar history is a drag, a pinch or the slider away.
const CHART_IV = { "1M": ["1 分", 1], "5M": ["5 分", 5], "15M": ["15 分", 15], "60M": ["1 時", 60], "4H": ["4 時", 240], "1D": ["日線", 1440] };
const CHART_SHOW = 120;
const chartShow = () => Math.max(40, Math.min(CHART_SHOW, Math.round(($("#c-dlg")?.clientWidth || 900) / 8)));  // >= 8 px per candle
const pad2 = n => String(n).padStart(2, "0");
const cryptoClose = () => { const d = new Date(); return new Date(Date.UTC(d.getUTCFullYear(), d.getUTCMonth(), d.getUTCDate() + 1)).toLocaleTimeString("zh-TW", { hour: "2-digit", minute: "2-digit", hour12: false }); };  // 00:00 UTC in local time
const barLabel = (ms, iv, full) => {
  const d = new Date(+ms), md = `${d.getMonth() + 1}/${d.getDate()}`, hm = `${pad2(d.getHours())}:${pad2(d.getMinutes())}`;
  return iv === "1D" ? (full ? `${d.getFullYear()}/${md}` : md) : full ? `${md} ${hm}` : d.getHours() || d.getMinutes() ? hm : md;
};
const sma = (b, n) => b.map((_, i) => i < n - 1 ? null : +(b.slice(i - n + 1, i + 1).reduce((s, x) => s + x[4], 0) / n).toPrecision(7));
function rsiW(b, n) {  // Wilder RSI of the closes, same formula as the research
  const a = 1 / n, out = [];
  let up = 0, dn = 0;
  for (let i = 0; i < b.length; i++) {
    if (i) { const d = b[i][4] - b[i - 1][4]; up = (1 - a) * up + a * Math.max(d, 0); dn = (1 - a) * dn + a * Math.max(-d, 0); }
    out.push(i < n ? null : +(dn === 0 ? 100 : 100 - 100 / (1 + up / dn)).toFixed(1));
  }
  return out;
}
function atr(b, n = 14) {  // average true range of the last n bars
  const k = Math.min(n, b.length - 1);
  let s = 0;
  for (let i = b.length - k; i < b.length; i++) s += Math.max(b[i][2], b[i - 1][4]) - Math.min(b[i][3], b[i - 1][4]);
  return k > 0 ? s / k : null;
}

function openChart(sym, name, iv = store.get("chartIv", "15M")) {
  const dlg = $("#chartDlg");
  S.chart = { sym, name: name || sym.replace(/_USDT(_PERP)?$/, ""), iv: CHART_IV[iv] ? iv : "15M", bars: null };
  dlg.innerHTML = `<div class="dlg chart-dlg" tabindex="-1"><header><h2>${esc(S.chart.name)} <span class="hint">${sym.endsWith("_PERP") ? "Pionex 永續合約" : "Pionex 現貨"}</span></h2>
    <div class="seg sm" data-name="chartiv">${Object.entries(CHART_IV).map(([k, [l]], i) => `<button type="button" data-v="${k}" title="${l} K（按 ${i + 1}）">${l}</button>`).join("")}</div>
    <button type="button" class="chip" id="cd-rsi" title="顯示 RSI(14) 與 RSI(2)：超跌訊號就是 RSI(2) 跌破 5" aria-pressed="${!!store.get("chartRsi", false)}">RSI</button>
    <button type="button" class="icon-btn" id="cd-alert" title="設價格提醒：按下後點圖上的價位（電腦也可以按住 Shift 直接點）" aria-label="設價格提醒" aria-pressed="false"><i class="ph ph-bell-ringing"></i></button>
    <button type="button" class="icon-btn" id="cd-reset" title="回到最新的 K 線（按 R）" aria-label="重設縮放"><i class="ph ph-arrow-counter-clockwise"></i></button>
    <button type="button" class="icon-btn" data-close aria-label="關閉"><i class="ph ph-x"></i></button></header>
    <div class="dlg-body"><div id="cd-kpi" class="kpi-row cd"></div><div id="c-dlg" class="chart chart-k">${skel(420)}</div>
    <div id="cd-alerts" class="cd-alerts"></div><p class="note" id="cd-note"></p><p class="note" id="cd-hist"></p><p class="note hide-sm">拖曳、滾輪或下方滑桿平移縮放；鍵盤 1–6 切換週期，← → 平移，+ − 縮放，R 回到最新；按鈴鐺再點圖（或 Shift＋點擊）設價格提醒。</p></div></div>`;
  if (!dlg.open) dlg.showModal();
  dlg.firstElementChild.focus();  // not the first button: its focus ring reads as "selected"
  bindSeg("chartiv", S.chart.iv, v => { store.set("chartIv", v); loadChart(v); }, dlg);
  $("#cd-reset").onclick = () => zoomChart("reset");
  $("#cd-rsi").onclick = e => { const on = !store.get("chartRsi", false); store.set("chartRsi", on); e.currentTarget.setAttribute("aria-pressed", on); if (S.chart?.bars) drawChart(); };
  $("#cd-alert").onclick = e => { const b = e.currentTarget, on = b.getAttribute("aria-pressed") !== "true"; b.setAttribute("aria-pressed", on);
    if (on) toast("點圖上的價位設提醒", "ph-bell-ringing"); };
  $("#cd-alerts").onclick = async e => {
    const b = e.target.closest("[data-del]");
    if (!b) return;
    try { await api(`/api/price-alerts/${b.dataset.del}`, null, "DELETE"); await loadPriceAlerts(); toast("已刪除提醒", "ph-bell-slash"); }
    catch (err) { toast(err.message, "ph-warning-circle"); }
  };
  loadPriceAlerts();
  loadChart(S.chart.iv);
}
async function loadChart(iv) {
  const c = S.chart;
  if (!c) return;
  const same = c.iv === iv && c.bars;  // a refresh of the same interval keeps the reader's zoom
  c.iv = iv;
  c.fetched = Date.now();
  try {
    const bars = (await api(`/api/kline?sym=${encodeURIComponent(c.sym)}&interval=${iv}`)).bars;
    if (S.chart !== c || c.iv !== iv || !bars.length) return;
    c.bars = bars;
    same && charts.get($("#c-dlg")) ? charts.get($("#c-dlg")).setOption(chartData(theme())) : drawChart();
    chartKpis();
    if (!c.histAsked) {  // the system's rules replayed on this market: fetched once per opened chart
      c.histAsked = true;
      api(`/api/signal-history?sym=${encodeURIComponent(c.sym)}`).then(h => {
        if (S.chart !== c) return;
        c.hist = h;
        charts.get($("#c-dlg"))?.setOption(chartData(theme()));
        histNote();
      }).catch(() => {});
    }
  } catch (err) { if (!same) $("#c-dlg").innerHTML = errBox(err); }
}
$("#chartDlg").addEventListener("close", () => { S.chart = null; });
$("#chartDlg").addEventListener("click", e => { if (e.target === e.currentTarget) e.currentTarget.close(); });  // a click on the dimmed backdrop closes it
$("#chatDlg").addEventListener("click", e => { if (e.target === e.currentTarget) e.currentTarget.close(); });
$("#chartDlg").addEventListener("keydown", e => {
  if (!S.chart || e.metaKey || e.ctrlKey || e.altKey) return;
  const k = e.key.toLowerCase(), act = { arrowleft: "left", arrowright: "right", "+": "in", "=": "in", "-": "out", r: "reset", 0: "reset" }[k];
  if (/^[1-6]$/.test(k)) $(`.seg[data-name="chartiv"] button:nth-child(${k})`, e.currentTarget).click();
  else if (act) zoomChart(act);
  else return;
  e.preventDefault();
});

function zoomWindow() {  // [first, last] bar index on screen
  const n = S.chart.bars.length, z = charts.get($("#c-dlg"))?.getOption().dataZoom?.[0];
  return z ? [Math.round(z.start / 100 * (n - 1)), Math.round(z.end / 100 * (n - 1))] : [Math.max(0, n - chartShow()), n - 1];
}
function zoomChart(kind) {
  const inst = charts.get($("#c-dlg")), n = S.chart?.bars?.length;
  if (!inst || !n) return;
  let [s, e] = zoomWindow();
  const w = e - s;
  if (kind === "reset") [s, e] = [n - chartShow(), n - 1];
  else if (kind === "in" || kind === "out") s = e - Math.round(kind === "in" ? w * 0.7 : w / 0.7);
  else { const d = Math.max(1, Math.round(w / 4)) * (kind === "left" ? -1 : 1); s += d; e += d; }
  if (e > n - 1) { s -= e - n + 1; e = n - 1; }
  s = Math.max(0, Math.min(s, e - 20));
  inst.dispatchAction({ type: "dataZoom", startValue: s, endValue: Math.max(e, s + 20) });
}

function trigLevels(sym) {  // strategy trigger prices for this market, one line per price (the fund and a bot often share one)
  const levels = [];
  for (const r of (S.radar?.snap?.triggers || []).filter(x => x.sym === sym)) {
    for (const [k, dir] of [["up", "往上"], ["down", "往下"]]) {
      const x = r[k];
      if (!x) continue;
      const same = levels.find(l => Math.abs(l.y / x.px - 1) < 5e-4);
      if (same) same.legs.push(`${r.acct} → ${x.to_txt}`);
      else levels.push({ y: x.px, dist: x.dist, dir, legs: [`${r.acct} → ${x.to_txt}`] });
    }
  }
  return levels.sort((a, z) => z.y - a.y);
}
function fitY(v) {  // the visible candles, stretched over strategy levels within one range of them
  const r = v.max - v.min || v.max * 0.01;
  let lo = v.min, hi = v.max;
  for (const y of S.chart?.levels || []) if (y > v.min - r && y < v.max + r) { lo = Math.min(lo, y); hi = Math.max(hi, y); }
  const pad = (hi - lo) * 0.05;
  return [+(lo - pad).toPrecision(6), +(hi + pad).toPrecision(6)];
}
function planMarks(t, c) {  // the open trade plan on this market: lines for entry, stop, exit and targets, shaded risk / reward
  const p = (S.radar?.snap?.plans?.open || []).find(x => x.sym === c.sym);
  if (!p) {  // no plan: where the next close would start one
    const lc = S.radar?.snap?.levels?.crypto?.[c.sym] || {}, lu = S.radar?.snap?.levels?.us?.[c.sym];
    const labs = [lc.long && [lc.long, t.up, `做多訊號：收盤站上 ${px4(lc.long)}`], lc.short && [lc.short, t.down, `做空訊號：收盤跌破 ${px4(lc.short)}`],
      lc.dip && [lc.dip, t.up, `超跌買點：收盤 ≤ ${px4(lc.dip)}`], lu?.ok && [lu.buy, t.up, `超賣買點：收盤 ≤ ${px4(lu.buy)}`]].filter(Boolean);
    return { lines: labs.map(([y, color, text]) => ({ yAxis: y, lineStyle: { color, type: [6, 4], width: 1.3 },
      label: { position: "insideEndTop", color, fontSize: 11, fontWeight: 600, formatter: text, backgroundColor: t.surface + "d9", padding: [1, 4], borderRadius: 3 } })),
      areas: [], ys: labs.map(x => x[0]) };
  }
  const L = (y, color, type, text) => ({ yAxis: y, lineStyle: { color, type, width: 1.4 },
    label: { position: "insideEndTop", color, fontSize: 11, fontWeight: 600, formatter: text, backgroundColor: t.surface + "d9", padding: [1, 4], borderRadius: 3 } });
  const lines = [L(p.entry, t.accent, "solid", `${p.pending ? "限價買" : p.side > 0 ? "做多進場" : "做空進場"} ${px4(p.entry)}`),
    L(p.stop, t.down, p.ins_stop ? "dotted" : "dashed", `${p.soft ? "災難線（倉位計算）" : "止損"} ${px4(p.stop)}`)];
  if (p.ins_stop) lines.push(L(p.ins_stop, t.down, "dashed", `保險止損 ${px4(p.ins_stop)}`));
  if (p.exit) lines.push(L(p.exit, t.text2, "dashed", `出場線 ${px4(p.exit)}`));
  if (p.target) lines.push(L(p.target, t.up, "dashed", `停利 ${px4(p.target)}`));
  (p.tp || []).forEach(x => lines.push(L(x.px, t.up, "dotted", `+${x.r}R ${px4(x.px)}`)));
  const ms = CHART_IV[c.iv][1] * 60000, t0 = +new Date(p.t), b = c.bars, x0 = String((b.find(k => k[0] + ms > t0) || b[0])[0]), x1 = String(b[b.length - 1][0]);
  const goal = p.target ?? p.tp?.[0]?.px;
  const areas = [[{ xAxis: x0, yAxis: p.entry, itemStyle: { color: t.down, opacity: 0.07 } }, { xAxis: x1, yAxis: p.stop }]];
  if (goal) areas.push([{ xAxis: x0, yAxis: p.entry, itemStyle: { color: t.up, opacity: 0.07 } }, { xAxis: x1, yAxis: goal }]);
  return { lines, areas, ys: [p.entry, p.stop, p.ins_stop, p.exit, goal].filter(isNum) };
}
const HIST_TAG = { trend: "趨", cdip: "超", rsi2: "超" };
function histMarks(t, c) {  // the system's past signals on this market (daily bars): entries, exits and their outcomes
  if (c.iv !== "1D" || !c.hist?.trades?.length) return [];
  const have = new Set(c.bars.map(k => k[0])), out = [];
  for (const x of c.hist.trades) {
    const tag = HIST_TAG[x.kind] + x.grade;
    if (have.has(x.t0)) out.push({ coord: [String(x.t0), x.p0], symbol: "triangle", symbolSize: 9, symbolOffset: [0, 10],
      itemStyle: { color: x.filled ? t.accent : t.muted }, label: { show: true, position: "bottom", distance: 2, fontSize: 9, color: t.text2, formatter: x.filled ? tag : `${tag} 未成交` } });
    if (x.t1 && have.has(x.t1)) out.push({ coord: [String(x.t1), x.p1], symbol: "circle", symbolSize: 7, itemStyle: { color: x.ret > 0 ? t.up : t.down },
      label: { show: true, position: "top", distance: 3, fontSize: 9, color: x.ret > 0 ? t.up : t.down, formatter: pct(x.ret, 1, true) } });
  }
  return out;
}
function histNote() {  // one line under the chart: how the replayed signals did here
  const h = S.chart?.hist, el = $("#cd-hist");
  if (!el) return;
  const names = { trend: "趨勢做多", cdip: "加密超跌反彈", rsi2: "美股超賣反彈" }, sm = Object.entries(h?.summary || {});
  el.textContent = !h || h.scope === "none" ? "" : sm.length
    ? `系統規則在這檔過去的表現（日線圖上的三角形＝進場、圓點＝出場；依研究方式回推，未含實際滑價）：${sm.map(([k, x]) => `${names[k] || k} ${x.n} 筆、勝率 ${pct(x.win, 0)}、平均 ${pct(x.avg, 1, true)}${x.n < 10 ? "（筆數少，參考價值低，以整體研究數字為準）" : ""}`).join("；")}。`
    : "這段期間系統規則在這檔沒有出現過訊號。";
}
function chartData(t) {  // everything a live tick changes
  const c = S.chart, b = c.bars, x = b.map(k => k[0]), last = b[b.length - 1], up = last[4] >= last[1];
  const levels = trigLevels(c.sym), plan = planMarks(t, c), mine = (S.palerts || []).filter(a => a.sym === c.sym);
  c.levels = [...levels.map(l => l.y), ...plan.ys, ...mine.map(a => a.px)];
  return {
    xAxis: (store.get("chartRsi", false) ? [0, 1, 2] : [0, 1]).map(() => ({ data: x })),
    series: [
      { data: b.map(k => [k[1], k[4], k[3], k[2]]), markLine: { symbol: "none", silent: true, animation: false, data: [
        ...levels.map(l => ({ yAxis: l.y, lineStyle: { type: "dashed", color: t.warn, width: 1.2 },
          label: { position: "insideStartTop", color: t.text2, fontSize: 11, formatter: `${l.dir}觸發 ${pct(l.dist, 1, true)}：${l.legs.join("、")}` } })),
        ...plan.lines,
        ...mine.map(a => ({ yAxis: a.px, lineStyle: { type: [2, 3], color: t.accent, width: 1.3 },
          label: { position: "insideStartBottom", color: t.accent, fontSize: 11, formatter: `提醒 ${px4(a.px)}${a.note ? "・" + a.note : ""}`, backgroundColor: t.surface + "d9", padding: [1, 4], borderRadius: 3 } })),
        { yAxis: last[4], lineStyle: { type: "dotted", color: up ? t.up : t.down, width: 1 },
          label: { position: "end", formatter: px4(last[4]), color: "#fff", backgroundColor: up ? t.up : t.down, padding: [2, 4], borderRadius: 3, fontSize: 11 } }] },
        markArea: { silent: true, data: plan.areas }, markPoint: { animation: false, data: histMarks(t, c) } },
      { data: sma(b, 20) }, { data: sma(b, 60) },
      { data: b.map(k => ({ value: k[5], itemStyle: { color: k[4] >= k[1] ? t.up : t.down, opacity: 0.45 } })) },
      ...(store.get("chartRsi", false) ? [{ data: rsiW(b, 14) }, { data: rsiW(b, 2) }] : []),
    ],
  };
}
function drawChart() {
  const c = S.chart, b = c.bars, n = b.length, iv = c.iv, levels = trigLevels(c.sym);
  const plan = (S.radar?.snap?.plans?.open || []).find(x => x.sym === c.sym);
  const lc = S.radar?.snap?.levels?.crypto?.[c.sym] || {}, lu = S.radar?.snap?.levels?.us?.[c.sym];
  const bits = [lc.long && `收盤站上 ${px4(lc.long)} 會出現趨勢做多計畫`, lc.short && `收盤跌破 ${px4(lc.short)} 會出現趨勢做空計畫`,
    lc.dip && `收盤 ≤ ${px4(lc.dip)} 會出現超跌反彈買點`, lu?.ok && `美股收盤 ≤ ${px4(lu.buy)} 會出現超賣反彈買點`].filter(Boolean);
  const next = plan ? "" : bits.length ? `虛線是下一個收盤的訊號價位：${bits.join("；")}。` : lu ? `超賣反彈：${lu.why}。` : "";
  histNote();
  $("#cd-note").textContent = (plan ? `進行中的交易計畫：${plan.side > 0 ? "做多" : "做空"}（${plan.stats.name}），藍線進場、紅線停損、灰線出場、綠線停利。` : next)
    + (levels.length ? `橘色虛線是策略的觸發價：收盤價越過它，訊號就會改變。${levels.map(l => `${l.dir} ${pct(l.dist, 1, true)}（${px4(l.y)}）${l.legs.join("、")}`).join("；")}。`
    : plan || next ? "" : "這個市場目前沒有策略部位或交易計畫。");
  const ro = !!store.get("chartRsi", false), ax = ro ? [0, 1, 2] : [0, 1];
  const inst = chart($("#c-dlg"), t => {
    const d = chartData(t), win = { startValue: Math.max(0, n - chartShow()), endValue: n - 1, minValueSpan: 20 };
    return {
      animation: false,
      tooltip: tip(t, {
        axisPointer: { type: "cross", lineStyle: { color: t.muted }, crossStyle: { color: t.muted },
          label: { backgroundColor: t.text2, formatter: p => p.axisDimension === "x" ? barLabel(p.value, iv, true) : px4(p.value) } },
        formatter: ps => {
          const p = ps.find(x => x.seriesType === "candlestick"), k = p && S.chart?.bars[p.dataIndex];
          if (!k) return "";
          const ch = k[4] / k[1] - 1, ma = ps.filter(x => x.seriesType === "line" && isNum(x.value)).map(x => `${x.marker}${x.seriesName} ${px4(x.value)}`);
          return `${barLabel(k[0], iv, true)}<br>開 ${px4(k[1])}　高 ${px4(k[2])}<br>低 ${px4(k[3])}　收 ${px4(k[4])}　<b style="color:${ch >= 0 ? t.up : t.down}">${pct(ch, 2, true)}</b>`
            + `<br>成交量 ${compact.format(k[5])}${ma.length ? "<br>" + ma.join("　") : ""}`;
        } }),
      axisPointer: { link: [{ xAxisIndex: "all" }] },
      legend: legend(t, { data: ["MA20", "MA60", ...(ro ? ["RSI14", "RSI2"] : [])], right: "auto" }),
      grid: ro ? [{ left: 20, right: 74, top: 28, bottom: 200 }, { left: 20, right: 74, height: 50, bottom: 140 }, { left: 20, right: 74, height: 64, bottom: 56 }]
        : [{ left: 20, right: 74, top: 28, bottom: 128 }, { left: 20, right: 74, height: 58, bottom: 56 }],
      xAxis: ax.map(i => ({ type: "category", gridIndex: i, ...axis(t), splitLine: { show: false }, ...d.xAxis[i],
        axisLabel: { show: i === ax.length - 1, color: t.muted, fontSize: 11, formatter: v => barLabel(v, iv) }, axisPointer: { label: { show: i === ax.length - 1 } } })),
      yAxis: [{ position: "right", ...axis(t), min: v => fitY(v)[0], max: v => fitY(v)[1], axisLabel: { color: t.muted, fontSize: 11, formatter: v => px4(v), showMinLabel: false, showMaxLabel: false } },
        { gridIndex: 1, position: "right", splitNumber: 2, ...axis(t), splitLine: { show: false }, axisLabel: { color: t.muted, fontSize: 10, formatter: v => v ? compact.format(v) : "" },
          axisPointer: { label: { formatter: p => compact.format(p.value) } } },
        ...(ro ? [{ gridIndex: 2, position: "right", min: 0, max: 100, interval: 50, ...axis(t), axisLabel: { color: t.muted, fontSize: 10 },
          axisPointer: { label: { formatter: p => p.value.toFixed(0) } } }] : [])],
      dataZoom: [{ type: "inside", xAxisIndex: ax, ...win },
        slider(t, { xAxisIndex: ax, ...win, left: 20, right: 74, labelFormatter: i => barLabel(S.chart?.bars[i]?.[0], iv) })],
      series: [
        { name: "K 線", type: "candlestick", barMaxWidth: 14, itemStyle: { color: t.up, color0: t.down, borderColor: t.up, borderColor0: t.down }, ...d.series[0] },
        line("MA20", null, t.s[0], { lineStyle: { width: 1.2, color: t.s[0] }, ...d.series[1] }),
        line("MA60", null, t.s[1], { lineStyle: { width: 1.2, color: t.s[1] }, ...d.series[2] }),
        { name: "成交量", type: "bar", xAxisIndex: 1, yAxisIndex: 1, barMaxWidth: 14, ...d.series[3] },
        ...(ro ? [line("RSI14", null, t.s[2], { xAxisIndex: 2, yAxisIndex: 2, lineStyle: { width: 1.2, color: t.s[2] }, ...d.series[4],
            markLine: { silent: true, symbol: "none", label: { show: false }, lineStyle: { color: t.line2, type: "dashed" }, data: [{ yAxis: 30 }, { yAxis: 70 }] } }),
          line("RSI2", null, t.muted, { xAxisIndex: 2, yAxisIndex: 2, lineStyle: { width: 1, color: t.muted, opacity: 0.8 }, ...d.series[5],
            markLine: { silent: true, symbol: "none", label: { formatter: "超跌 5", color: t.up, fontSize: 10, position: "insideStartBottom" }, lineStyle: { color: t.up, type: "dotted" }, data: [{ yAxis: 5 }] } })] : []),
      ],
    };
  });
  inst.on("datazoom", debounce(chartKpis, 80));
  inst.getZr().on("click", e => chartClick(inst, e));
}
async function loadPriceAlerts() {
  try { S.palerts = (await api("/api/price-alerts")).alerts; } catch { S.palerts = S.palerts || []; }
  const c = S.chart, box = $("#cd-alerts");
  if (!c || !box) return;
  const mine = S.palerts.filter(a => a.sym === c.sym);
  box.innerHTML = mine.length ? `<i class="ph ph-bell-ringing"></i>價格提醒：${mine.map(a => `<span class="pa">${a.side > 0 ? "漲到" : "跌到"} <b class="num">${px4(a.px)}</b>${a.note ? ` ${esc(a.note)}` : ""}
    <button type="button" class="icon-btn sm" data-del="${a.id}" aria-label="刪除提醒 ${px4(a.px)}"><i class="ph ph-x"></i></button></span>`).join("")}` : "";
  const inst = charts.get($("#c-dlg"));
  if (inst && c.bars) inst.setOption(chartData(theme()));
}
async function chartClick(inst, e) {  // alert mode (or Shift): a click on the price panel sets a price alert there
  const btn = $("#cd-alert"), armed = btn?.getAttribute("aria-pressed") === "true";
  if (!armed && !e.event?.shiftKey) return;
  const pt = [e.offsetX, e.offsetY];
  if (!inst.containPixel({ gridIndex: 0 }, pt)) return;
  const px = +inst.convertFromPixel({ gridIndex: 0 }, pt)[1].toPrecision(5);
  if (btn) btn.setAttribute("aria-pressed", "false");
  try {
    const a = await api("/api/price-alerts", { sym: S.chart.sym, px });
    toast(`已設提醒：${S.chart.name} ${a.side > 0 ? "漲到" : "跌到"} ${px4(px)} 時通知你`, "ph-bell-ringing");
    await loadPriceAlerts();
  } catch (err) { toast(err.message, "ph-warning-circle"); }
}
function chartKpis() {
  const c = S.chart, b = c?.bars;
  if (!b?.length || !$("#cd-kpi")) return;
  const r = S.live?.rows.find(x => x.s === c.sym), last = b[b.length - 1][4], [s, e] = zoomWindow(), win = b.slice(s, e + 1), a = atr(b);
  $("#cd-kpi").innerHTML = kpi("現價", px4(last))
    + (r && isNum(r.chg) ? kpi(r.base === "24 小時" ? "24 小時漲跌" : `較 ${r.base}`, pct(r.chg, 2, true), "", cls(r.chg)) : "")
    + kpi("畫面內最高", px4(Math.max(...win.map(x => x[2])))) + kpi("畫面內最低", px4(Math.min(...win.map(x => x[3]))))
    + (isNum(a) ? kpi(`每根平均波幅`, pct(a / last, 2), `ATR 14・${CHART_IV[c.iv][0]} K`) : "")
    + (r && isNum(r.imb) ? kpi("買賣力道", `${r.imb > 0 ? "買方" : "賣方"} ${pct(Math.abs(r.imb), 0)}`, "前 5 檔掛單量的差", cls(r.imb)) : "")
    + (r && isNum(r.sp) ? kpi("買賣價差", `${fx(r.sp * 1e4, r.sp * 1e4 < 1 ? 2 : 1)} bp`) : "");
}
function liveChart(rows) {  // fold the streamed mid into the forming candle; refetch each minute for volume and exact highs/lows
  const c = S.chart, r = c?.bars && rows.find(x => x.s === c.sym);
  if (!r) return;
  const ms = CHART_IV[c.iv][1] * 60000, bucket = Math.floor(Date.now() / ms) * ms, b = c.bars, last = b[b.length - 1];
  if (bucket > last[0]) { b.push([bucket, last[4], Math.max(last[4], r.px), Math.min(last[4], r.px), r.px, 0]); b.shift(); }
  else { last[4] = r.px; last[2] = Math.max(last[2], r.px); last[3] = Math.min(last[3], r.px); }
  if (Date.now() - c.fetched > 60000) return loadChart(c.iv);
  const inst = charts.get($("#c-dlg"));
  if (!inst || document.hidden) return;
  inst.setOption(chartData(theme()));
  chartKpis();
}

/* ================================================================ settings dialog */
const setDlg = $("#setDlg"), setForm = $("#setForm");
async function openSettings() {
  try { S.settings = S.settings || await api("/api/settings"); } catch (e) { return toast(e.message, "ph-warning-circle"); }
  const s = S.settings;
  setForm.innerHTML = `<header><h2>設定</h2><button type="button" class="icon-btn" data-close aria-label="關閉"><i class="ph ph-x"></i></button></header>
  <div class="dlg-body" style="width:660px;max-width:100%"><div class="form-grid">
    <div class="field"><label for="st-a">帳戶規模</label><input id="st-a" type="number" min="1" step="any" value="${s.account}" required></div>
    <div class="field"><label for="st-b">計價幣別</label><select id="st-b"><option value="USD">美元 USD</option><option value="TWD">新台幣 TWD</option></select></div>
    <div class="field"><label for="st-r">單筆風險 %</label><input id="st-r" type="number" min="0.05" max="10" step="0.05" value="${s.risk_pct}" required><small>每筆交易打到停損時最多虧損帳戶的幾 %，專業交易員多用 0.5% 到 2%</small></div>
    <div class="field"><label for="st-m">單一部位上限 %</label><input id="st-m" type="number" min="1" max="100" step="1" value="${s.max_pos_pct}" required><small>避免停損很近時算出過大的部位</small></div>
    <div class="field"><label for="st-h">組合熱度上限 %</label><input id="st-h" type="number" min="0.5" max="100" step="0.5" value="${s.heat_max}" required><small>所有持倉同時打到停損的總虧損上限</small></div>
    <div class="field"><span class="lab">漲跌顏色</span><div class="seg" data-name="updown"><button type="button" data-v="us">綠漲紅跌</button><button type="button" data-v="tw">紅漲綠跌</button></div><small>立即套用，只存在這台電腦</small></div>
    <div class="field full"><label for="st-w">觀察清單（${s.watchlist.length} 檔，最多 80 檔）</label><textarea id="st-w" rows="5" spellcheck="false">${esc(s.watchlist.join(", "))}</textarea><small>股票清單頁和搜尋框的快速清單用這份清單；其中能在 Pionex 交易的，會顯示 24 小時報價。用逗號或空白分隔，美股直接輸入代號，台股加 .TW。</small></div>
  </div><div class="err" id="dlg-err" hidden></div></div>
  <footer><button type="button" class="btn ghost" data-close>取消</button><button class="btn" id="dlg-save"><i class="ph ph-floppy-disk"></i>儲存設定</button></footer>`;
  $("#st-b").value = s.base;
  bindSeg("updown", root.dataset.updown || "us", v => { root.dataset.updown = v; store.set("updown", v); rerender(); }, setForm);
  setForm.onsubmit = async e => {
    e.preventDefault();
    const body = { account: +$("#st-a").value, base: $("#st-b").value, risk_pct: +$("#st-r").value, max_pos_pct: +$("#st-m").value,
      heat_max: +$("#st-h").value, watchlist: $("#st-w").value.split(/[\s,，、]+/).map(x => x.trim().toUpperCase()).filter(Boolean) };
    const err = $("#dlg-err", setForm);
    try {
      S.settings = await api("/api/settings", body, "PUT");
      setDlg.close();
      toast("設定已儲存：新的交易計畫會用新的帳戶與風險參數計算倉位");
      S.loaded = { [S.view]: true };
      LOAD[S.view](true);
    } catch (x) { err.hidden = false; err.innerHTML = `<i class="ph ph-warning-circle"></i><span>${esc(x.message)}</span>`; }
  };
  setDlg.showModal();
  $("#st-a").focus();
}

/* ================================================================ command palette */
const pal = $("#palette"), palQ = $("#pal-q"), palList = $("#pal-list");
const NAV = [["market", "今日總覽", "ph-sun-horizon"], ["radar", "即時雷達", "ph-broadcast"], ["review", "復盤", "ph-notebook"], ["stocks", "股票清單", "ph-list-bullets"], ["ticker", "個股分析", "ph-chart-line"], ["events", "公司事件", "ph-megaphone"],
  ["fund", "模擬帳戶：多策略組合", "ph-briefcase"], ["paper", "模擬帳戶：趨勢動能前五", "ph-briefcase"], ["bots", "模擬帳戶：策略機器人", "ph-robot"]];
let palItems = [], palSel = 0;
function openPalette() {
  if (pal.open) return;
  palQ.value = "";
  renderPal();
  pal.showModal();
  palQ.focus();
}
function renderPal() {
  const raw = palQ.value.trim(), Q = raw.toUpperCase(), items = [];
  if (Q && TICKER_RE.test(Q)) {
    const nm = nameOf(Q);
    items.push({ icon: "ph-chart-line", label: `分析 ${Q}`, hint: nm, run: () => openTicker(Q) },
      { icon: "ph-star", label: `加入或移出觀察清單：${Q}`, run: () => toggleWatch(Q) });
  }
  const wl = S.settings?.watchlist || [];
  wl.filter(t => !raw || t.includes(Q) || nameOf(t).includes(raw)).filter(t => t !== Q).slice(0, 8)
    .forEach(t => items.push({ icon: "ph-chart-line", label: t, hint: nameOf(t), run: () => openTicker(t) }));
  NAV.filter(([, l]) => !raw || l.includes(raw)).forEach(([k, l, i]) => items.push({ icon: i, label: `前往${l}`, run: () => go(k) }));
  if (!raw || "設定帳戶觀察清單".includes(raw)) items.push({ icon: "ph-gear-six", label: "設定：帳戶、風險與觀察清單", run: openSettings });
  palItems = items;
  palSel = 0;
  palList.innerHTML = items.map((x, i) => `<li role="option" data-i="${i}" aria-selected="${i === 0}"><i class="ph ${x.icon}"></i><span>${esc(x.label)}</span><small>${esc(x.hint || "")}</small></li>`).join("")
    || '<li aria-disabled="true"><span class="hint">找不到符合的項目</span></li>';
}
function palMove(d) {
  if (!palItems.length) return;
  palSel = (palSel + d + palItems.length) % palItems.length;
  $$("#pal-list li").forEach((li, i) => li.setAttribute("aria-selected", i === palSel));
  $$("#pal-list li")[palSel]?.scrollIntoView({ block: "nearest" });
}
function palRun(i = palSel) { const it = palItems[i]; if (!it) return; pal.close(); it.run(); }
palQ.addEventListener("input", renderPal);
palQ.addEventListener("keydown", e => {
  if (e.key === "ArrowDown") { e.preventDefault(); palMove(1); }
  else if (e.key === "ArrowUp") { e.preventDefault(); palMove(-1); }
  else if (e.key === "Enter") { e.preventDefault(); palRun(); }
});
palList.addEventListener("click", e => { const li = e.target.closest("li[data-i]"); if (li) palRun(+li.dataset.i); });
pal.addEventListener("click", e => { if (e.target === pal) pal.close(); });

/* ================================================================ boot */
(async function boot() {
  setAuto(store.get("auto", false));
  tickClock();
  setInterval(tickClock, 30000);
  api("/api/settings").then(s => { S.settings = s; Object.entries(s.names || {}).forEach(([t, n]) => NAMES.set(t, n)); }).catch(() => {});
  const [v, arg] = location.hash.slice(1).split("/");
  if (v === "ticker" && arg) { S.ticker = decodeURIComponent(arg).toUpperCase(); store.set("ticker", S.ticker); }
  go(v === "sim" && Object.hasOwn(SIM_TABS, arg) ? arg : v);
  pollAlerts().then(liveConnect);
})();
