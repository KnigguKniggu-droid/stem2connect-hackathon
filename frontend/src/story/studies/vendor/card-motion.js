// card-motion.js: formations only (William's own earlier work, after premotio.com), vendored for
// the /studies deck. scroll-stack (U8) is not used here and was left out. © 2026 William Lu. All rights reserved.
//
//   import { formations } from './card-motion.js';
//   formations(el, { scroll: true, signal })   // one deck re-forms into named layouts picked from a list (FLIP)
//
// Changes from the template, all for a React host (README "Markup" otherwise holds):
// - SSR-safe: no matchMedia at module top.
// - rows may arrive pre-split (arrow + .cm-f-ch letters, rendered by React); then their markup is left alone, and the
//   label comes from aria-label. Roles may already be set too.
// - every listener takes an AbortSignal (opts.signal), and destroy() restores the DOM it found: cm-on, data-scroll,
//   data-formation, custom properties, card transforms and z-index, row opacity, letter offsets, aria-checked and
//   tabIndex (back to opts.start), so a second init on the same DOM (React dev effects, a resize across the phone
//   breakpoint) starts clean.
// - opts.onPlace(place, progress) on each scroll frame (unused by default); snap() takes the formation for the current
//   scroll position with no travel (after a restored scroll jump).
// Shared rules: native scroll only (nothing owns the wheel); the loop runs only while something moves; reduced motion =
// the final layout with no travel; no JS = a readable layout (CSS).

const RM = typeof matchMedia === 'function' ? matchMedia('(prefers-reduced-motion: reduce)') : null;
export const reduced = () => !!RM && RM.matches;
const clamp = (v, a = 0, b = 1) => Math.min(b, Math.max(a, v));
const lerp = (a, b, t) => a + (b - a) * t;
const $$ = (el, s) => [...el.querySelectorAll(s)];

// cubic-bezier(x1,y1,x2,y2) as a function of progress (Newton, then bisection)
export function bezier(x1, y1, x2, y2) {
  const cx = 3 * x1, bx = 3 * (x2 - x1) - cx, ax = 1 - cx - bx, cy = 3 * y1, by = 3 * (y2 - y1) - cy, ay = 1 - cy - by;
  const X = (t) => ((ax * t + bx) * t + cx) * t, Y = (t) => ((ay * t + by) * t + cy) * t, dX = (t) => (3 * ax * t + 2 * bx) * t + cx;
  return (x) => {
    if (x <= 0) return 0; if (x >= 1) return 1;
    let t = x; for (let i = 0; i < 6; i++) { const e = X(t) - x, d = dX(t); if (Math.abs(e) < 1e-5) return Y(t); if (Math.abs(d) < 1e-6) break; t -= e / d; }
    let a = 0, b = 1; t = x; for (let i = 0; i < 24; i++) { const v = X(t); if (Math.abs(v - x) < 1e-5) break; if (v < x) a = t; else b = t; t = (a + b) / 2; }
    return Y(t);
  };
}
export const eases = {
  inOut3: (k) => (k < 0.5 ? 4 * k * k * k : 1 - Math.pow(-2 * k + 2, 3) / 2),   // power3.inOut (premotio's morph)
  out2: (k) => 1 - (1 - k) * (1 - k),
  out: bezier(0.16, 1, 0.3, 1),                                                // expo-ish out
};
export const rnd = (i, k = 0, seed = 7) => { const s = Math.sin(i * 127.1 + k * 311.7 + seed * 74.7) * 43758.5453; return s - Math.floor(s); };
const smooth = (x) => (x <= 0 ? 0 : x >= 1 ? 1 : x * x * (3 - 2 * x));

// ============================================================================ formations (V2)
// Each layout returns the pose of card i of n: { x, y (px from the scene centre), r (deg), s (scale of the base card), z }.
// c = { W, H (scene px), cw, ch (base card px), rnd(i, k), phone }. Add your own through options.layouts.
const fitGrid = (n, c, gap = 1.12, cap = 0.62) => {
  let best = { k: 0, cols: 1, rows: n };
  for (let cols = 1; cols <= n; cols++) { const rows = Math.ceil(n / cols), k = Math.min(cap, (c.W * 0.94) / (cols * c.cw * gap), (c.H * 0.9) / (rows * c.ch * gap)); if (k > best.k) best = { k, cols, rows }; }
  return best;
};
export const LAYOUTS = {
  stack: (i, n, c) => ({ x: (c.rnd(i, 1) - 0.5) * c.cw * 0.1, y: (c.rnd(i, 2) - 0.5) * c.ch * 0.05, r: (c.rnd(i, 3) - 0.5) * 8, s: 1, z: n - i }),
  fan(i, n, c) {
    // a hand of cards: every card turns about one pivot just below the deck's foot, so the feet bunch and the heads spread
    const sp = (Math.min(c.o.fanSpread, n * 5) * Math.PI) / 180, a = n < 2 ? 0 : -sp / 2 + (sp * i) / (n - 1), R = c.ch * 0.9;
    const k = Math.min(0.82, (c.W * 0.86) / (2 * (R + c.ch / 2) * Math.sin(sp / 2) + c.cw), (c.H * 0.86) / (R + c.ch * 0.5 + c.ch * 0.5 + R * 0.05));
    return { x: Math.sin(a) * R * k, y: (-Math.cos(a) * R + R * 0.45) * k, r: (a * 180) / Math.PI, s: k, z: i };
  },
  grid(i, n, c) {
    const g = fitGrid(n, c), col = i % g.cols, row = Math.floor(i / g.cols), last = Math.floor((n - 1) / g.cols), inRow = row === last ? n - last * g.cols : g.cols;
    return { x: (col - (inRow - 1) / 2) * c.cw * g.k * 1.12, y: (row - (g.rows - 1) / 2) * c.ch * g.k * 1.12, r: 0, s: g.k, z: i };
  },
  line(i, n, c) {
    const k = Math.min(0.62, (c.H * 0.56) / c.ch), span = c.W * 0.94 - c.cw * k;
    return { x: n < 2 ? 0 : -span / 2 + (span * i) / (n - 1), y: 0, r: 0, s: k, z: i };
  },
  arc(i, n, c) {
    // hung along one sagging line, pinned at both ends (prints drying on a line): upright cards following the slope
    const t = n < 2 ? 0.5 : i / (n - 1), k = c.phone ? 0.3 : 0.38, span = c.W * 0.84 - c.cw * k, sag = Math.min(c.H * 0.42, span * 0.32);
    const slope = Math.atan2(sag * 4 * (1 - 2 * t), span);
    return { x: -span / 2 + span * t, y: sag * 4 * t * (1 - t) - sag / 2, r: (slope * 180) / Math.PI * 0.8, s: k, z: i };
  },
  spiral(i, n, c) {
    const t = n < 2 ? 0 : i / (n - 1), th = 0.4 + t * 1.65 * 2 * Math.PI, k = (c.phone ? 0.27 : 0.3) * (0.5 + 0.6 * t);
    const R = Math.min(c.W, c.H) * 0.44 - c.ch * 0.16, rad = R * (0.08 + 0.92 * t);
    return { x: Math.cos(th) * rad, y: Math.sin(th) * rad, r: (th * 180) / Math.PI + 90, s: k, z: i };
  },
  scatter(i, n, c) {
    const k = (c.phone ? 0.36 : 0.42) * (0.8 + 0.4 * c.rnd(i, 4));
    return { x: (c.rnd(i, 5) - 0.5) * (c.W - c.cw * k) * 0.96, y: (c.rnd(i, 6) - 0.5) * (c.H - c.ch * k) * 0.84, r: (c.rnd(i, 7) - 0.5) * 36, s: k, z: Math.floor(c.rnd(i, 8) * n) };
  },
};

export function formations(root, opts = {}) {
  const o = { duration: 900, stagger: 18, ease: eases.inOut3, scroll: root.hasAttribute('data-scroll'), aspect: 0.72, cardScale: 0.66,
    fanSpread: 110, room: 0.18, rowEase: 600, seed: 7, layouts: {}, describe: null, onChange: null, onPlace: null, signal: undefined, ...opts };
  const L = { ...LAYOUTS, ...o.layouts };
  const ac = new AbortController(), sig = ac.signal;
  o.signal?.addEventListener('abort', () => destroy(), { once: true });
  const scene = root.querySelector('.cm-f-scene'), cards = $$(root, '.cm-f-card'), rows = $$(root, '[data-form]'), status = root.querySelector('.cm-f-status');
  const names = rows.map((b) => b.dataset.form).filter((n) => L[n]), n = cards.length;
  const hadScroll = root.hasAttribute('data-scroll');
  root.classList.add('cm-on'); root.toggleAttribute('data-scroll', o.scroll); root.style.setProperty('--cm-f-n', names.length); root.style.setProperty('--cm-aspect', o.aspect);

  // rows: arrow + letters, roving tabindex radio group
  rows.forEach((b, i) => {
    if (!b.querySelector('.cm-f-ch')) {
      const label = b.textContent.trim(); b.setAttribute('aria-label', label);
      b.innerHTML = `<span class="cm-f-arrow" aria-hidden="true">→</span>` + [...label].map((ch) => `<span class="cm-f-ch" aria-hidden="true">${ch}</span>`).join('');
    }
    b.setAttribute('role', 'radio'); b.type = 'button';
    b.addEventListener('click', () => pick(i, true), { signal: sig });
  });
  const list = rows[0]?.parentElement; list?.setAttribute('role', 'radiogroup');
  if (list && !list.hasAttribute('aria-label') && !list.hasAttribute('aria-labelledby')) { const h = list.querySelector('h2, h3, [data-label]'); if (h?.id) list.setAttribute('aria-labelledby', h.id); else list.setAttribute('aria-label', o.label || 'Arrangement'); }
  list?.addEventListener('keydown', (e) => {
    const i = rows.indexOf(document.activeElement); if (i < 0) return;
    const to = { ArrowDown: i + 1, ArrowRight: i + 1, ArrowUp: i - 1, ArrowLeft: i - 1, Home: 0, End: rows.length - 1 }[e.key];
    if (to === undefined) return; e.preventDefault(); pick((to + rows.length) % rows.length, true); rows[(to + rows.length) % rows.length].focus();
  }, { signal: sig });

  // Changed from the template (max(0.1, 0.7 - 0.1d)): the rows are controls, so the far ones keep 3:1 on the ground
  // (ink #121a2c at .5 over #f4f6fa is 3.3:1, large text); the ramp still recedes .72 → .64 → .56 → .5.
  const fade = (d) => (d <= 1 ? 1 - 0.28 * d : Math.max(0.5, 0.8 - 0.08 * d));
  let inline = false;   // rows set in a wrapping line (phone): no letter slide, it would run into the next word
  function paintRows(place) {
    rows.forEach((b, i) => {
      const d = Math.abs(i - place); b.style.opacity = fade(d).toFixed(3);
      const chs = b.querySelectorAll('.cm-f-ch'), m = Math.max(1, chs.length - 1), c = reduced() || inline ? 0 : Math.max(0, 1 - d);
      chs.forEach((s, j) => { const k = smooth(c * 1.2 - (0.2 * (chs.length - 1 - j)) / m); s.style.transform = k ? `translateX(${(k * o.room).toFixed(3)}em)` : ''; });
    });
  }

  // poses
  let ctx = null; const P = cards.map(() => ({ x: 0, y: 0, r: 0, s: 1, z: 0 })); let from = null, to = null;
  function measure() {
    const W = scene.clientWidth, H = scene.clientHeight, phone = W < 560;
    const ch = Math.min(H * o.cardScale, (W * 0.62) / o.aspect), cw = ch * o.aspect;
    root.style.setProperty('--cm-cw', cw.toFixed(1) + 'px'); root.style.setProperty('--cm-ch', ch.toFixed(1) + 'px');
    ctx = { W, H, cw, ch, phone, o, rnd: (i, k) => rnd(i, k, o.seed) };
    inline = !!list && getComputedStyle(list).flexDirection === 'row' && getComputedStyle(list).display === 'flex';
  }
  const target = (name) => cards.map((_, i) => L[name](i, n, ctx));
  const paint = (el, p) => { el.style.transform = `translate3d(${p.x.toFixed(1)}px,${p.y.toFixed(1)}px,0) rotate(${p.r.toFixed(2)}deg) scale(${p.s.toFixed(4)})`; el.style.zIndex = p.z; };

  let active = -1, t0 = 0, raf = 0, place = 0, placeFrom = 0, pt0 = 0, fromUser = false, dead = false;
  function go(i) {
    active = i; root.dataset.formation = names[i];
    rows.forEach((b, j) => { b.setAttribute('aria-checked', String(j === i)); b.tabIndex = j === i ? 0 : -1; });
    to = target(names[i]);
    if (reduced() || !from) { to.forEach((p, k) => { Object.assign(P[k], p); paint(cards[k], P[k]); }); from = to; }
    else {
      from = P.map((p, k) => { const q = { ...p }; let d = to[k].r - q.r; d = ((d + 180) % 360 + 360) % 360 - 180; to[k] = { ...to[k], r: q.r + d }; return q; });
      t0 = performance.now(); kick();
    }
    if (!o.scroll) { placeFrom = place; pt0 = performance.now(); kick(); }
    if (status && fromUser) status.textContent = o.describe ? o.describe(names[i], n) : rows[i].getAttribute('aria-label');
    o.onChange?.(names[i], i);
  }
  function frame(now) {
    raf = 0; if (dead) return; let moving = false;
    if (from && to && from !== to) {
      cards.forEach((el, i) => {
        const k = o.ease(clamp((now - t0 - i * o.stagger) / o.duration)), a = from[i], b = to[i];
        Object.assign(P[i], { x: lerp(a.x, b.x, k), y: lerp(a.y, b.y, k), r: lerp(a.r, b.r, k), s: lerp(a.s, b.s, k), z: k < 0.5 ? a.z : b.z }); paint(el, P[i]);
      });
      moving = now - t0 < o.duration + n * o.stagger; if (!moving) from = to;
    }
    if (!o.scroll) {
      const k = reduced() ? 1 : eases.inOut3(clamp((now - pt0) / o.rowEase)); place = lerp(placeFrom, active, k); paintRows(place);
      if (k < 1) moving = true;
    }
    if (moving) kick();
  }
  const kick = () => { if (!raf && !dead) raf = requestAnimationFrame(frame); };

  // scroll: the sticky stage; progress through the section picks the formation (the list follows the scroll)
  const span = () => root.offsetHeight - innerHeight;
  const docTop = () => root.getBoundingClientRect().top + scrollY;
  function onScroll() {
    const prog = clamp((scrollY - docTop()) / Math.max(1, span())), N = names.length;
    place = clamp(prog * N - 0.5, 0, N - 1); paintRows(place); o.onPlace?.(place, prog);
    const i = clamp(Math.floor(prog * N * 0.9999), 0, N - 1); if (i !== active) { fromUser = false; go(i); }
  }
  function pick(i, user) {
    fromUser = user;
    if (o.scroll) {
      const y = docTop() + ((i + 0.5) / names.length) * span();
      scrollTo({ top: y, behavior: reduced() ? 'auto' : 'smooth' });
      if (i !== active) go(i); else if (status && user) status.textContent = o.describe ? o.describe(names[i], n) : rows[i].getAttribute('aria-label');
    } else if (i !== active) go(i);
  }
  let sq = 0; const scrolled = () => { if (!sq && !dead) sq = requestAnimationFrame(() => { sq = 0; onScroll(); }); };
  if (o.scroll) { addEventListener('scroll', scrolled, { passive: true, signal: sig }); addEventListener('resize', scrolled, { passive: true, signal: sig }); }

  measure();
  const ro = new ResizeObserver(() => { if (dead) return; measure(); if (active >= 0) { to = target(names[active]); if (!raf) { to.forEach((p, k) => { Object.assign(P[k], p); paint(cards[k], P[k]); }); from = to; } } });
  ro.observe(scene);
  const first = Math.max(0, names.indexOf(o.start || names[0]));
  if (o.scroll) onScroll(); else { go(first); place = first; paintRows(place); }

  function destroy() {
    if (dead) return; dead = true;
    ac.abort(); ro.disconnect(); cancelAnimationFrame(raf); cancelAnimationFrame(sq); raf = sq = 0;
    root.classList.remove('cm-on'); root.toggleAttribute('data-scroll', hadScroll); delete root.dataset.formation;
    ['--cm-f-n', '--cm-aspect', '--cm-cw', '--cm-ch'].forEach((p) => root.style.removeProperty(p));
    cards.forEach((el) => { el.style.transform = ''; el.style.zIndex = ''; });
    rows.forEach((b, j) => {
      b.style.opacity = ''; b.querySelectorAll('.cm-f-ch').forEach((s) => { s.style.transform = ''; });
      b.setAttribute('aria-checked', String(j === first)); b.tabIndex = j === first ? 0 : -1;
    });
    if (status) status.textContent = '';
  }
  return {
    get formation() { return names[active]; }, get index() { return active; }, names,
    set(name) { const i = names.indexOf(name); if (i >= 0) pick(i, true); },
    // the page jumped (restored scroll): take the formation for where it is now, with no travel
    snap() { if (dead) return; if (o.scroll) onScroll(); if (to) { to.forEach((p, k) => { Object.assign(P[k], p); paint(cards[k], P[k]); }); from = to; } },
    destroy,
  };
}
