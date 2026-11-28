// Vendor copy of William's own earlier work (the pixel mark that scatters and re-forms), after
// eduardbodak.com. Numbers: that folder's MEASURE.md. Re-dressed for the STEM2Connect story header:
//   - wiring turned into a factory, createMark(el, opts) -> { setPaused, destroy, loop }, so React can mount and tear it
//     down; nothing runs at import time (the file is imported by a client component that is also server-rendered).
//   - the hero title intro (buildIntro / splitWords) is omitted: its words start at scale 0 and pop in two steps, it
//     locks scroll and calls scrollTo(0, 0). All three break the owner's rules, and the header holds no hero title.
//   - scatter slots are kept inside a box (`bound`) so blocks stay in the header bar instead of landing on the wordmark.
//   - the clock watches a page-top sentinel (the header is sticky, so the mark itself never leaves the screen) and,
//     when told to stop, runs on to the next whole glyph and rests there instead of freezing mid-scatter.
// Everything is still a pure function of time: frozenAt (the template's ?mt=) seeks one frame and stops.

export const OPTIONS = {
  mark: {
    slots: 10,              // scatter blocks per glyph; cell n goes to slot n % slots, so 37 cells make ~10 blocks
    ellipse: 2,             // slot area: half-size cols/2 × 2 by rows/2 × 2 cells, growing ×1 → ×2 with the try count
    bound: { x: 5, y: 4.5 },// [ours] block edges stay within this many cells of the centre (box half-size is 3.5)
    scale: [0.85, 1.7],     // slot scale range ([B] 0.85–2; trimmed so the bounded blocks don't fuse)
    stretchX: [1, 2],       // slot stretch ranges
    stretchY: [1, 1.6],
    clear: 0.8,             // stop trying once a slot is this many cells clear of every other block
    tries: 60,
    move: 400,              // ms per axis leg (x then y out, y then x back)
    moveEase: [0, 0.96, 0, 1], // an instant snap with a long settle
    scaleDelay: 150,        // scale starts 150 ms into the leg
    scaleDur: 150,          // ... and jumps in two steps (steps(2))
    rowStagger: 39,         // ms per row: bottom row leaves first, top row comes back first
    hold: 1500,             // ms each glyph rests
    extraGap: 90,           // stagger cap for cells a bigger glyph adds
    empty: 250,             // ms with nothing visible between scatter and gather
    colourStep: 100,        // ms from black (transit) to transparent and back
    seed: 7,                // the scatter is the same every visit
  },
};

// ---------- easing ----------
function bezier(x1, y1, x2, y2) {
  const cx = 3 * x1, bx = 3 * (x2 - x1) - cx, ax = 1 - cx - bx;
  const cy = 3 * y1, by = 3 * (y2 - y1) - cy, ay = 1 - cy - by;
  const sx = t => ((ax * t + bx) * t + cx) * t, sy = t => ((ay * t + by) * t + cy) * t;
  const dx = t => (3 * ax * t + 2 * bx) * t + cx;
  return p => {
    if (p <= 0) return 0; if (p >= 1) return 1;
    let t = p;
    for (let i = 0; i < 8; i++) { const e = sx(t) - p, d = dx(t); if (Math.abs(e) < 1e-6) break; if (Math.abs(d) < 1e-6) break; t -= e / d; }
    if (t < 0 || t > 1 || Math.abs(sx(t) - p) > 1e-4) { let lo = 0, hi = 1; t = p; for (let i = 0; i < 30; i++) { if (sx(t) < p) lo = t; else hi = t; t = (lo + hi) / 2; } }
    return sy(t);
  };
}
const steps2 = p => (p >= 1 ? 1 : p <= 0 ? 0 : Math.floor(p * 2) / 2);
const lerp = (a, b, k) => a + (b - a) * k;

function mulberry32(a) {
  return () => { a |= 0; a = (a + 0x6d2b79f5) | 0; let t = Math.imul(a ^ (a >>> 15), 1 | a); t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t; return ((t ^ (t >>> 14)) >>> 0) / 4294967296; };
}

// ---------- the mark ----------
function parseGlyphs(str) {
  const grids = str.split('|').map(g => g.split('/').filter(Boolean)).filter(g => g.length);
  const cols = Math.max(...grids.flatMap(g => g.map(r => r.length)));
  const rows = Math.max(...grids.map(g => g.length));
  const cells = grids.map(g => {
    const ox = Math.round((cols - Math.max(...g.map(r => r.length))) / 2), oy = Math.round((rows - g.length) / 2), out = [];
    g.forEach((r, y) => [...r].forEach((c, x) => { if (c === '#') out.push({ x: x + ox, y: y + oy, row: y + oy }); }));
    return out;
  });
  return { cells, cols, rows };
}

function makeSlots(n, { cols, rows, cx, cy, rand, o }) {
  const hx = (cols / 2) * o.ellipse, hy = (rows / 2) * o.ellipse, out = [];
  const r = (a, b) => a + rand() * (b - a);
  // [ours] keep a block's edges within o.bound cells of the centre
  const fit = (v, c, half, b) => (half >= b ? c : Math.min(c + b - half, Math.max(c - b + half, v)));
  for (let k = 0; k < n; k++) {
    const sc = r(...o.scale), sx = r(...o.stretchX), sy = r(...o.stretchY), w = sc * sx, h = sc * sy;
    let best = null, bestGap = -Infinity;
    for (let p = 0; p < o.tries; p++) {
      const ang = rand() * Math.PI * 2, rad = Math.sqrt(rand()), grow = 1 + p / o.tries;
      const x = fit(cx + Math.cos(ang) * rad * hx * grow, cx, w / 2, o.bound.x), y = fit(cy + Math.sin(ang) * rad * hy * grow, cy, h / 2, o.bound.y);
      const gap = out.reduce((m, s) => Math.min(m, Math.max(Math.abs(x - s.x) - (w + s.w) / 2, Math.abs(y - s.y) - (h + s.h) / 2)), Infinity);
      if (gap > bestGap) { best = { x, y, scale: sc, sx, sy, w, h }; bestGap = gap; }
      if (gap >= o.clear) break;
    }
    out.push(best);
  }
  return out;
}

// Builds per-cell tracks (segments of {t0, dur, from, to, ease}) and colour events for one loop.
function buildMark(el, o) {
  const { cells: glyphs, cols, rows } = parseGlyphs(el.dataset.pixelPattern);
  const cx = (cols - 1) / 2, cy = (rows - 1) / 2;
  const count = Math.max(...glyphs.map(g => g.length));
  const nSlots = Math.min(o.slots, count);
  const rand = mulberry32(o.seed);
  const slots = glyphs.map(() => makeSlots(nSlots, { cols, rows, cx, cy, rand, o }));
  const moveE = bezier(...o.moveEase);
  const tracks = Array.from({ length: count }, () => ({ x: [], y: [], s: [], sx: [], sy: [], ev: [] }));
  const seg = (arr, t0, dur, from, to, ease) => arr.push({ t0, dur, from, to, ease });
  const dist = c => Math.hypot(c.x - cx, c.y - cy);
  // initial state
  const init = tracks.map((_, i) => { const c = glyphs[0][i]; return c ? { x: c.x, y: c.y, s: 1, sx: 1, sy: 1 } : { x: cx, y: cy, s: 0, sx: 1, sy: 1 }; });
  const G = o.rowStagger, M = o.move;
  const rests = [0];                 // [ours] loop times at which a whole glyph starts its hold
  let t = 0;
  glyphs.forEach((A, gi) => {
    const S = slots[gi], B = glyphs[(gi + 1) % glyphs.length];
    const dA = Math.max(...A.map(c => c.row)), dB = Math.max(...B.map(c => c.row));
    const spanA = dA * G + M * 2, spanB = dB * G + M * 2;
    const maxA = Math.max(1, ...A.map(dist)), maxB = Math.max(1, ...B.map(dist));
    const y0 = t + o.hold, shared = Math.min(A.length, B.length);
    // scatter: bottom row first, x leg then y leg, scale in two steps; colour black → gone, centre outwards
    A.forEach((c, i) => {
      const tr = tracks[i], sl = S[i % nSlots], st = y0 + (dA - c.row) * G, sTo = i < B.length ? sl.scale : 0;
      seg(tr.x, st, M, c.x, sl.x, moveE); seg(tr.y, st + M, M, c.y, sl.y, moveE);
      seg(tr.s, st + o.scaleDelay, o.scaleDur, 1, sTo, steps2); seg(tr.sx, st + o.scaleDelay, o.scaleDur, 1, sl.sx, steps2); seg(tr.sy, st + o.scaleDelay, o.scaleDur, 1, sl.sy, steps2);
      const tc = y0 + (dist(c) / maxA) * (spanA - o.colourStep);
      tr.ev.push({ t: tc, plain: true }, { t: tc + o.colourStep, hidden: true });
    });
    // a bigger next glyph: extra cells appear (already invisible) at the centre and fly to their slot
    const extra = B.length - shared, gap = extra > 1 ? Math.min(o.extraGap, (dA * G) / (extra - 1)) : 0;
    for (let i = shared; i < B.length; i++) {
      const tr = tracks[i], sl = S[i % nSlots], st = y0 + (i - shared) * gap;
      seg(tr.x, st, 0, cx, cx, null); seg(tr.y, st, 0, cy, cy, null); seg(tr.s, st, 0, 0, 0, null);
      seg(tr.s, st + o.scaleDelay, o.scaleDur, 0, sl.scale, steps2); seg(tr.sx, st + o.scaleDelay, o.scaleDur, 1, sl.sx, steps2); seg(tr.sy, st + o.scaleDelay, o.scaleDur, 1, sl.sy, steps2);
      seg(tr.x, st, M, cx, sl.x, moveE); seg(tr.y, st + M, M, cy, sl.y, moveE);
      tr.ev.push({ t: st, plain: true, hidden: true });
    }
    // gather: top row first, y leg then x leg; colour comes back rim → centre
    const C = y0 + dA * G + M * 2 + o.empty;
    B.forEach((c, i) => {
      const tr = tracks[i], sl = S[i % nSlots], st = C + c.row * G;
      seg(tr.y, st, M, sl.y, c.y, moveE); seg(tr.x, st + M, M, sl.x, c.x, moveE);
      seg(tr.s, st + o.scaleDelay, o.scaleDur, sl.scale, 1, steps2); seg(tr.sx, st + o.scaleDelay, o.scaleDur, sl.sx, 1, steps2); seg(tr.sy, st + o.scaleDelay, o.scaleDur, sl.sy, 1, steps2);
      const tc = C + (1 - dist(c) / maxB) * (spanB - o.colourStep);
      tr.ev.push({ t: tc, hidden: false }, { t: tc + o.colourStep, plain: false });
    });
    t = C + spanB;
    if (gi < glyphs.length - 1) rests.push(t);
  });
  tracks.forEach(tr => { for (const k of ['x', 'y', 's', 'sx', 'sy']) tr[k].sort((a, b) => a.t0 - b.t0); tr.ev.sort((a, b) => a.t - b.t); });

  // DOM
  el.textContent = '';
  const spans = tracks.map(() => { const s = document.createElement('span'); s.className = 'pixel-icon__pixel'; el.append(s); return s; });
  el.classList.add('is-live');
  const last = spans.map(() => ({ tf: '', cls: '' }));
  const val = (arr, t, v0) => {
    let v = v0;
    for (const g of arr) {
      if (g.t0 > t) break;
      v = g.dur <= 0 || t >= g.t0 + g.dur ? g.to : lerp(g.from, g.to, g.ease((t - g.t0) / g.dur));
    }
    return v;
  };
  const pct = v => `${Math.round(v * 1000) / 10}%`;
  function render(tm) {
    const lt = ((tm % t) + t) % t;
    tracks.forEach((tr, i) => {
      const i0 = init[i];
      const x = val(tr.x, lt, i0.x), y = val(tr.y, lt, i0.y), s = val(tr.s, lt, i0.s), sx = val(tr.sx, lt, 1), sy = val(tr.sy, lt, 1);
      const tf = `translate(${pct(x)}, ${pct(y)}) scale(${(s * sx).toFixed(3)}, ${(s * sy).toFixed(3)})`;
      let plain = false, hidden = false;
      for (const e of tr.ev) { if (e.t > lt) break; if ('plain' in e) plain = e.plain; if ('hidden' in e) hidden = e.hidden; }
      const cls = (plain ? ' is--plain' : '') + (hidden ? ' is--hidden' : '');
      if (tf !== last[i].tf) { spans[i].style.transform = tf; last[i].tf = tf; }
      if (cls !== last[i].cls) { spans[i].className = 'pixel-icon__pixel' + cls; last[i].cls = cls; }
    });
  }
  // [ours] the clock time at which the mark next stands whole (now, if it is already resting)
  function restAfter(tm) {
    const lt = ((tm % t) + t) % t, base = tm - lt;
    for (const s of rests) { if (lt >= s && lt <= s + o.hold) return tm; if (s > lt) return base + s; }
    return base + t;
  }
  function remove() { spans.forEach(s => s.remove()); el.classList.remove('is-live'); }
  return { render, restAfter, remove, loop: t, count, glyphs: glyphs.length };
}

// ---------- wiring (was module-level in the template; now a factory) ----------
// opts.sentinel: element whose visibility means "above the fold" (default: the mark itself, as in the template)
// opts.frozenAt: ms on the mark's own clock to show and hold (the template's ?mt=)
export function createMark(el, opts = {}) {
  const o = { ...OPTIONS.mark, ...(opts.mark || {}) };
  const mark = buildMark(el, o);
  let paused = false, above = true, visible = !document.hidden, dead = false;
  let markTime = 0, target = null, raf = 0, prev = 0;
  let io = null;
  const onVis = () => { visible = !document.hidden; if (visible) wake(); };

  mark.render(0);
  const api = {
    loop: mark.loop, cells: mark.count, glyphs: mark.glyphs,
    seek(ms) { markTime = ms; mark.render(ms); },
    setPaused(p) { paused = !!p; wake(); },
    destroy() {
      if (dead) return;
      dead = true;
      if (raf) cancelAnimationFrame(raf);
      raf = 0;
      if (io) io.disconnect();
      document.removeEventListener('visibilitychange', onVis);
      mark.remove();
    },
  };
  if (opts.frozenAt != null && Number.isFinite(opts.frozenAt)) { api.seek(opts.frozenAt); return api; }

  // The clock runs while the sentinel is on screen, the tab is visible and Pause is off. Told to stop, it runs on to
  // the next whole glyph and rests there (motion-language §11: hand back from where it is, never freeze mid-act).
  function tick(now) {
    raf = 0;
    if (dead || !visible) return;
    const dt = Math.min(100, now - prev); prev = now;
    if (above && !paused) { target = null; markTime += dt; }
    else {
      if (target === null) target = mark.restAfter(markTime);
      markTime = Math.min(target, markTime + dt);
      if (markTime >= target) { mark.render(markTime); return; }
    }
    mark.render(markTime);
    raf = requestAnimationFrame(tick);
  }
  function wake() {
    if (dead || raf || !visible) return;
    prev = performance.now();
    raf = requestAnimationFrame(tick);
  }
  document.addEventListener('visibilitychange', onVis);
  io = new IntersectionObserver(([e]) => { above = e.isIntersecting; wake(); }, { threshold: 0, rootMargin: '0px' });
  io.observe(opts.sentinel || el);
  wake();
  return api;
}
