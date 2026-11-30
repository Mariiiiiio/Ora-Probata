// Translates the visible UI text to English at screenshot time (English README images). Load dict.js (window.__T = dict.json), rules.js, then this file as Playwright init scripts.
(() => {
  const T = window.__T || {};
  const miss = window.__miss = new Set();
  const CJK = /[　-〿㐀-鿿＀-￯]/;
  const NUM = /[-+−]?\$?\d[\d,]*(?:\.\d+)?/g;
  const tr = s => {
    if (!s || !CJK.test(s)) return s;
    const t = s.trim(); if (!t) return s;
    let out = T[t];
    if (out == null) {
      const nums = t.match(NUM) || []; let i = 0;
      const key = t.replace(NUM, () => '{' + (i++) + '}');
      const v = T[key];
      if (v != null) { const num = k => Math.abs(parseFloat((nums[+k] || '').replace(/[^\d.]/g, '')));
        // {sN}: plural 's' unless number N is exactly 1; {oN}: ordinal suffix for number N
        out = v.replace(/\{s(\d+)\}/g, (_, k) => num(k) === 1 ? '' : 's')
               .replace(/\{o(\d+)\}/g, (_, k) => { const n = num(k), t = n % 100; return t >= 11 && t <= 13 ? 'th' : ['th','st','nd','rd'][n % 10] || 'th'; })
               .replace(/\{(\d+)\}/g, (_, k) => nums[+k] ?? ''); }
    }
    if (out == null) for (const [re, f] of (window.__R || [])) { const m = t.match(re); if (m) { out = f(m, tr); break; } }
    if (out == null) { miss.add(t); return s; }
    return s.replace(t, out);
  };
  window.__tr = tr;
  const fix = root => {
    const w = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
    for (let n; (n = w.nextNode());) { const v = tr(n.nodeValue); if (v !== n.nodeValue) n.nodeValue = v; }
    (root.querySelectorAll ? root : document).querySelectorAll?.('[placeholder],[title],[aria-label]').forEach(e => {
      for (const a of ['placeholder', 'title', 'aria-label']) { const v = e.getAttribute(a); if (v && CJK.test(v)) { const r = tr(v); if (r !== v) e.setAttribute(a, r); } }
    });
  };
  const P = CanvasRenderingContext2D.prototype;
  for (const f of ['fillText', 'strokeText', 'measureText']) { const o = P[f]; P[f] = function (s, ...a) { const r = typeof s === 'string' ? tr(s) : s; if (r === s && typeof s === 'string' && CJK.test(s)) (window.__cmiss ||= new Set()).add(s.trim()); return o.call(this, r, ...a); }; }
  const start = () => {
    fix(document.body);
    new MutationObserver(ms => { for (const m of ms) {
      if (m.type === 'characterData') { const v = tr(m.target.nodeValue); if (v !== m.target.nodeValue) m.target.nodeValue = v; }
      else for (const n of m.addedNodes) n.nodeType === 3 ? (n.nodeValue = tr(n.nodeValue)) : n.nodeType === 1 && fix(n);
    } }).observe(document.body, { childList: true, subtree: true, characterData: true });
    const ti = tr(document.title); if (ti) document.title = ti;
  };
  document.readyState === 'loading' ? document.addEventListener('DOMContentLoaded', start) : start();
})();
