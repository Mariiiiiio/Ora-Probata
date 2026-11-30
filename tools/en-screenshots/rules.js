// Sentence patterns from radar.focus() / plans.rule(), whose tickers and account names vary.
(() => {
  const pl = (n, w) => `${n} ${w}${Math.abs(parseFloat(n)) === 1 ? '' : 's'}`;
  const unit = (n, u) => u === '小時' ? pl(n, 'hour') : pl(n, 'minute');
  const list = x => x.split('、').map(v => v === '無' ? 'nothing' : v).join(', ');
  const READ = { '強多': 'strong long', '偏多': 'leaning long', '偏空': 'leaning short', '強空': 'strong short', '做多': 'long', '空手': 'flat', '做空': 'short' };
  const NAME = { '順勢加低接': 'trend + dip-buy', '趨勢多空': 'long/short trend' };
  // account / bot names: "MU 150 日趨勢", "LITE 順勢加低接", or a fund name the dictionary knows
  const acct = (x, tr) => { const m = x.match(/^([A-Z0-9.]+) (\d+) 日趨勢$/); if (m) return `${m[1]} ${m[2]}-day trend`;
    const n = x.match(/^([A-Z0-9.]+) (.+)$/); if (n && NAME[n[2]]) return `${n[1]} ${NAME[n[2]]}`; return tr(x); };
  const rule = h => { let m;
    if ((m = h.match(/^限價 (\S+) 掛單中，本地 (\S+ \S+) 前有效$/))) return `limit ${m[1]} pending, valid until ${m[2]}`;
    if ((m = h.match(/^收盤(跌破|站上) (\S+) 出場、停損 (\S+)$/))) return `exit on a close ${m[1] === '跌破' ? 'below' : 'above'} ${m[2]}, stop ${m[3]}`;
    if ((m = h.match(/^收盤站上 (\S+) 出場(?:、(\S+) 前)?$/))) return `exit on a close above ${m[1]}` + (m[2] ? ` by ${m[2]}` : '');
    if ((m = h.match(/^(\S+) 平倉、停損 (\S+)$/))) return `close ${m[1]}, stop ${m[2]}`;
    if ((m = h.match(/^停利 (\S+)、停損 (\S+)、(\S+ \S+) 前平倉$/))) return `target ${m[1]}, stop ${m[2]}, close by ${m[3]}`;
    return null; };
  window.__R = [
    [/^(做多|做空) (\S+)（(.+) (\w) 級）：進場 (\S+)，(.+)，倉位約本金 (\d+)%$/, (m, tr) => { const r = rule(m[6]); return r && `${m[1] === '做多' ? 'Long' : 'Short'} ${m[2]} (${tr(m[3])}, grade ${m[4]}): entry ${m[5]}, ${r}, size ≈ ${m[7]}% of capital`; }],
    [/^(.+?)（(.+?)）離觸發價很近，(\d+) (小時|分鐘)後收盤(?:收盤)?翻轉的機率 (\d+)%$/, (m, tr) => `${acct(m[1], tr)} (${acct(m[2], tr)}) is near its trigger: ${m[5]}% chance it flips at the close in ${unit(m[3], m[4])}`],
    [/^(.+?)（(.+?)）現價收盤會從(.+?)變成(.+?)，收盤時仍維持的機率 (\d+)%，(\d+) (小時|分鐘)後收盤$/, (m, tr) => `${acct(m[1], tr)} (${acct(m[2], tr)}): a close at today's price would turn ${READ[m[3]] || m[3]} into ${READ[m[4]] || m[4]}; ${m[5]}% chance that holds at the close in ${unit(m[6], m[7])}`],
    [/^(.+) 距高點 (\S+)%（淨值 (\S+)）$/, (m, tr) => `${acct(m[1], tr)} ${m[2]}% from its high (equity ${m[3]})`],
    [/^月底換股預告：(\d+) 個交易日後若以現價結算，賣出 (.*?)、買進 (.*)$/, m => `Month-end rotation preview: if settled at today's prices in ${pl(m[1], 'trading day')}, sell ${list(m[2])}, buy ${list(m[3])}`],
    [/^(\w+) 15 分鐘 (\S+)%，約平常波動的 (\d+) 倍$/, m => `${m[1]} ${m[2]}% in 15 min, ≈ ${m[3]}× normal volatility`],
    [/^美股休市中，(\w+) 的 24 小時報價比 (\S+) 收盤 (高|低) (\S+)%，下次開盤可能跳空$/, m => `US market closed: ${m[1]}'s 24-hour quote is ${m[4]}% ${m[3] === '高' ? 'above' : 'below'} the ${m[2]} close; the next open may gap`],
    [/^美股與加密趨勢近 60 天的相關係數升到 (\S+)，分散效果變弱$/, m => `US momentum and crypto trend 60-day correlation rose to ${m[1]}; diversification is weaker`],
    [/^所有資產同時(下跌|上漲) (\d+)% 就會碰到合約維持保證金$/, m => `A ${m[2]}% ${m[1] === '下跌' ? 'drop' : 'rise'} in every asset at once would hit the perp maintenance margin`],
  ];
})();
