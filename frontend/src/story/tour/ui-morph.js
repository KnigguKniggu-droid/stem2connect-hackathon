// ui-morph.js — one shape morphs, never cuts, through UI states; its content swaps under a short blur; one seek(t)
// drives everything (William's own earlier work, after @twoclipping's prompt on prompt-motion.com; our own code).
// Vendored for the STEM2Connect story page ("How it works", scroll mode). Port changes, marked `port:` below:
// phases(c, maxW) and `auto` heights (states reflow on a phone, text never shrinks), a narrow-stage fill, no scale on
// the content swap (fade + blur only: text never scales up), a step counter on the copy lines, a readable reduced-motion
// strip (cells sized to their state, never scaled down), and a destroy() that removes every listener, frame and node.
// Round 3 port (scroll mode): a step rail beside the copy (numbers and short names, the current step marked by a bar,
// a heavier label and aria-current; each a button that jumps straight to that step's rest frame), copy lines of two
// tones (what you do, what you get) held for the whole state and swapped in 0.14 s at its edge, and each state's
// `rest` τ used by the jumps, the reduced-motion strip and api.states().
//
//   import { uiMorph } from './ui-morph.js';
//   uiMorph(el, { mode: 'loop' | 'scroll' | 'live', states: ['button', 'loader', { type: 'chart', label: 'Builds' }, …] })
//
// Modes: `loop` hero autoplay with Pause (pauses off screen and in hidden tabs); `scroll` a pinned section where scroll
// progress is t, with one line of copy per state; `live` the visitor really clicks, drags and types, every state a
// real control with keys. Reduced motion: loop and scroll become a static strip, live becomes a stepper (cuts, no
// morph). No JS: the `.um-still` image inside the element. Springs are closed-form step responses summed per change,
// so every frame is a pure function of t; the loop carries the previous loop's spring tails, so t = T meets t = 0.
import { LIB, pulse, dragEase } from './states.js';
export { LIB };

const RM = matchMedia('(prefers-reduced-motion: reduce)');
const clamp = (v, a = 0, b = 1) => Math.min(b, Math.max(a, v));
const lerp = (a, b, k) => a + (b - a) * k;
const smooth = (x) => { x = clamp(x); return x * x * (3 - 2 * x); };
// closed-form unit step response of a damped spring, 0 → 1 (z < 1 overshoots a little, z = 1 never does)
const spring = (x, w = 18, z = 0.86) => {
  if (x <= 0) return 0;
  if (z >= 1) return 1 - Math.exp(-w * x) * (1 + w * x);
  const wd = w * Math.sqrt(1 - z * z), e = Math.exp(-z * w * x);
  return 1 - e * (Math.cos(wd * x) + ((z * w) / wd) * Math.sin(wd * x));
};
const step = (x) => (x > 0 ? 1 : 0);   // reduced motion: every spring is a cut

// a value that changes target many times = the sum of one spring per change; cyclic adds the previous loop's tails
function track(keys, S, cyclic, T, w = 18, z = 0.86) {
  keys = keys.slice().sort((a, b) => a[0] - b[0]);
  const n = keys.length, ch = [];
  if (!n) return () => 0;
  if (!cyclic) {
    for (let i = 1; i < n; i++) { const d = keys[i][1] - keys[i - 1][1]; if (d) ch.push([keys[i][0], d, keys[i][2] || w, keys[i][3] || z]); }
    const v0 = keys[0][1];
    return (t) => ch.reduce((v, [ti, d, ww, zz]) => v + d * S(t - ti, ww, zz), v0);
  }
  for (let i = 0; i < n; i++) { const d = keys[i][1] - keys[(i - 1 + n) % n][1]; if (d) ch.push([keys[i][0], d, keys[i][2] || w, keys[i][3] || z]); }
  const base = keys[n - 1][1];
  return (t) => { t = ((t % T) + T) % T; let v = base; for (const [ti, d, ww, zz] of ch) v += d * (S(t - ti, ww, zz) + S(t - ti + T, ww, zz) - 1); return v; };
}

// CSS colour (any syntax) → [r, g, b]
const cv = document.createElement('canvas'); cv.width = cv.height = 1;
const cx2 = cv.getContext('2d', { willReadFrequently: true });
function rgbOf(css) { cx2.clearRect(0, 0, 1, 1); cx2.fillStyle = '#000'; cx2.fillStyle = css; cx2.fillRect(0, 0, 1, 1); const d = cx2.getImageData(0, 0, 1, 1).data; return [d[0], d[1], d[2]]; }

const REST = { loader: 0.95, toast: 0.45, chart: 1.55 };   // which moment the static strip shows (a state's own `rest` wins)
const pad2 = (n) => String(n).padStart(2, '0');
const esc = (s) => String(s ?? '').replace(/[&<>"]/g, (ch) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[ch]));
const CURSOR = '<svg class="um-cursor" viewBox="0 0 24 24" aria-hidden="true"><path d="M5 3l13.4 9.3-5.8 1.2 3.3 6.4-2.6 1.4-3.3-6.5L5 19.3z"/></svg>';

export function uiMorph(root, opts = {}) {
  const ds = root.dataset;
  const o = {
    mode: ds.mode || 'loop',
    states: ds.states ? ds.states.split(',').map((s) => s.trim()) : ['button', 'loader', 'check', 'island', 'player', 'scrub', 'volume', 'toggle', 'tabs', 'chart', 'palette', 'toast'],
    fill: 0.78,        // the share of the stage a state fills (the camera zooms to it)
    zoomMax: 2.5,      // camera cap: small states never blow up past 2.5×
    zoomMin: 0.55,
    readable: 0.92,    // on narrow stages, states narrow (content reflows) so the camera never shrinks text below this
    narrowAt: 560,     // port: below this stage width, states fill more of it (a phone has no room to spare)
    fillNarrow: 0.94,
    speed: 1,          // loop and live clock rate
    start: 0.6,        // loop and live start here (state 0 settled)
    per: 0.6,          // scroll: viewport heights of scroll per state
    chase: 0.1,        // scroll: displayed t chases the scroll position with this time constant (s); 0 = direct
    ...opts,
  };
  const mode = o.mode, live = mode === 'live', cyclic = mode !== 'scroll';
  const conf = o.states.map((s) => (typeof s === 'string' ? { type: s } : s)).filter((s) => LIB[s.type]);
  const N = conf.length;
  root.classList.add('um-on'); root.dataset.mode = mode;

  // ---------- DOM ----------
  root.querySelector('.um-pin')?.remove(); root.querySelector('.um-strip')?.remove();
  let dead = false;   // port: set by destroy(); no frame, resize or kick runs after it
  const pin = document.createElement('div'); pin.className = 'um-pin';
  pin.innerHTML = `<div class="um-stage"><div class="um-cam"><div class="um-shape"></div></div>${live ? '' : CURSOR}</div>`;
  root.append(pin);
  const stage = pin.querySelector('.um-stage'), cam = pin.querySelector('.um-cam'), shape = pin.querySelector('.um-shape'), cur = pin.querySelector('.um-cursor');
  let copyEl = null, pauseBtn = null, hintEl = null, statusEl = null;
  // port: the rail and the copy lines, built once (a resize rebuilds the faces, never these, so focus stays put)
  let railNav = null, railBtns = [], railBar = null, railFill = null, lineEls = [], railCur = -1, railPos = [], railVert = true, railLen = 1, railSize = 0, snapNext = false;
  const lineHidden = [];
  if (mode === 'scroll') {
    copyEl = document.createElement('div'); copyEl.className = 'um-copy'; pin.prepend(copyEl);
    const named = conf.map((c0) => ({ ...LIB[c0.type].defaults, ...c0 }));
    // steps that share a pane (c.pane) are grouped under its heading, so the rail is also a map of the workbench
    const groups = []; named.forEach((c, i) => { const g = groups[groups.length - 1]; if (g && g.pane === (c.pane || '')) g.items.push(i); else groups.push({ pane: c.pane || '', items: [i] }); });
    const btn = (i) => `<li><button type="button" class="um-rb" data-i="${i}"><span class="um-rn">${pad2(i + 1)}</span><span class="um-rl">${esc(named[i].name || named[i].type)}</span></button></li>`;
    copyEl.innerHTML = `<nav class="um-rail" data-element="I7-B18" aria-label="Steps of the tour"><i class="um-rail-fill" aria-hidden="true"></i><i class="um-rail-bar" aria-hidden="true"></i><ol class="um-rgs">${groups.map((g) =>
      `<li class="um-rg" style="--g:${g.items.length}">${g.pane ? `<p class="um-rgh">${esc(g.pane)}</p>` : ''}<ol>${g.items.map(btn).join('')}</ol></li>`).join('')}</ol></nav>`
      + `<div class="um-lines">${named.map((c, i) => `<p>${copyHTML(c, i)}</p>`).join('')}</div>`;
    railNav = copyEl.querySelector('.um-rail'); railBtns = [...railNav.querySelectorAll('.um-rb')];
    railBar = railNav.querySelector('.um-rail-bar'); railFill = railNav.querySelector('.um-rail-fill');
    lineEls = [...copyEl.querySelectorAll('.um-lines > p')];
    railNav.addEventListener('click', (e) => { const b = e.target.closest?.('.um-rb'); if (b) jump(+b.dataset.i); });
  }
  if (mode === 'loop') {
    pauseBtn = document.createElement('button'); pauseBtn.type = 'button'; pauseBtn.className = 'um-pause'; pauseBtn.setAttribute('aria-pressed', 'false');
    pauseBtn.innerHTML = '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M4 3h3v10H4zM9 3h3v10H9z"/></svg><span>Pause</span>'; stage.append(pauseBtn);
  }
  if (live) {
    const bar = document.createElement('div'); bar.className = 'um-livebar';
    bar.innerHTML = '<p class="um-hint"><span class="um-step"></span> <span class="um-hint-t"></span></p><button type="button" class="um-restart">Start again</button><p class="um-vh" role="status" aria-live="polite"></p>';
    pin.append(bar); hintEl = bar.querySelector('.um-hint'); statusEl = bar.querySelector('[role=status]');
    bar.querySelector('.um-restart').addEventListener('click', () => restart(true));
    stage.tabIndex = -1;
  } else {
    stage.setAttribute('role', 'img');
    stage.setAttribute('aria-label', root.getAttribute('aria-label') || `One shape that becomes ${conf.map((c) => (LIB[c.type].say || (() => c.type))({ ...LIB[c.type].defaults, ...c })).join(', then ')}.`);
  }

  // ---------- build: geometry, layers, measurements, tracks ----------
  let S = RM.matches && live ? step : spring;
  let T = 1, st = [], tr = {}, SW = 0, SH = 0, holds = [], layers = [];
  const colours = {};
  function build() {
    SW = stage.clientWidth; SH = stage.clientHeight;
    const fill = SW < o.narrowAt ? o.fillNarrow : o.fill;   // port
    const maxW = (SW * fill) / o.readable;
    for (const k of ['ink', 'card', 'accent']) colours[k] = rgbOf(getComputedStyle(root).getPropertyValue(`--um-${k}`).trim() || '#888');
    shape.innerHTML = ''; layers = []; st = []; holds = [];
    let t0 = 0;
    conf.forEach((c0, i) => {
      const def = LIB[c0.type], c = { ...def.defaults, ...c0 }, dur = c.dur ?? def.dur;
      const phases = def.phases(c, maxW).map((p) => { const w = Math.min(p.w, maxW); return { ...p, w, h: p.h, r0: p.r, r: Math.min(p.r, p.h / 2, w / 2), layer: p.layer || 'main' }; });
      const gOf = (name) => phases.find((p) => p.layer === name) || phases[0];
      const html = def.html(c, gOf('main'), live);
      const s = { i, def, c, dur, start: t0, end: t0 + dur, phases, lay: {}, m: {}, lv: {} };
      // one layer per distinct phase layer, sized to its first phase, visible until the next layer or the state's end
      const names = [...new Set(phases.map((p) => p.layer))];
      names.forEach((name, j) => {
        const g = gOf(name), from = t0 + g.at, nextP = phases.find((p) => p.at > g.at && p.layer !== name), to = nextP ? t0 + nextP.at : t0 + dur;
        const el = document.createElement('div'); el.className = `um-layer um-on-${g.tone} um-${c0.type}-l`; el.dataset.state = i; el.dataset.layer = name;
        el.style.width = g.w + 'px'; el.style.height = g.h + 'px'; el.innerHTML = html[name] || '';
        if (!live) { el.inert = true; el.setAttribute('aria-hidden', 'true'); } else el.inert = true;   // live: enabled only while its hold is active
        shape.append(el);
        const L = { el, s, name, W: g.w, H: g.h, top: g.anchor === 'top', from, to };
        s.lay[name] = L; layers.push(L);
      });
      st.push(s); t0 += dur;
    });
    T = t0;
    // measure aims at scale 1 (layout coordinates, unaffected by the camera)
    shape.style.cssText = 'width:0;height:0'; cam.style.transform = 'none';
    // port: an `auto` phase takes its height from its content at the fitted width (text reflows, never shrinks)
    for (const L of layers) {
      const own = L.s.phases.filter((p) => p.layer === L.name);
      if (!own.some((p) => p.auto)) continue;
      L.el.style.display = 'block'; L.el.style.visibility = 'hidden'; L.el.style.height = 'auto';
      const h = Math.ceil(L.el.offsetHeight);
      L.el.style.height = h + 'px'; L.H = h; L.el.style.display = 'none'; L.el.style.visibility = '';
      for (const p of own) { p.h = h; p.r = Math.min(p.r0, h / 2, p.w / 2); }
    }
    for (const L of layers) {
      L.el.style.display = 'block'; L.el.style.visibility = 'hidden'; L.el.style.left = -L.W / 2 + 'px'; L.el.style.top = -L.H / 2 + 'px';
      L.el.querySelectorAll('[data-um-aim]').forEach((a) => {
        let x = 0, y = 0, e = a; while (e && e !== L.el) { x += e.offsetLeft; y += e.offsetTop; e = e.offsetParent; }
        if (a instanceof SVGElement && !a.offsetParent) { const r = a.getBoundingClientRect(), lr = L.el.getBoundingClientRect(); x = r.left - lr.left; y = r.top - lr.top; }
        const w = a.offsetWidth ?? a.getBoundingClientRect().width, h = a.offsetHeight ?? a.getBoundingClientRect().height;
        const ox = x - L.W / 2, oy = y - (L.top ? L.H / 2 : L.H / 2);
        L.s.m[a.dataset.umAim] = { x: ox, y: oy, w, h, cx: ox + w / 2, cy: oy + h / 2 };
      });
    }
    for (const L of layers) { L.el.style.visibility = ''; L.el.style.display = 'none'; }
    // tracks
    const K = { w: [], h: [], r: [], R: [], G: [], B: [], z: [], cx: [], cy: [] };
    const zoomOf = (w, h) => clamp(Math.min((SW * fill) / w, (SH * fill) / h), o.zoomMin, o.zoomMax);
    st.forEach((s) => {
      for (const p of s.phases) { const t = s.start + p.at, col = colours[p.tone];
        K.w.push([t, p.w]); K.h.push([t, p.h]); K.r.push([t, p.r]); K.R.push([t, col[0]]); K.G.push([t, col[1]]); K.B.push([t, col[2]]); K.z.push([t, Math.log(zoomOf(p.w, p.h))]); }
      const cs = s.def.cursor ? s.def.cursor(s.c, s.m) : { keys: [] };
      const at = (a, dx = 0, dy = 0, frac = null) => {
        if (typeof a === 'function') return a(s.m, s.c);
        if (typeof a === 'object') return a;
        const m = s.m[a]; if (!m) return { x: 0, y: 0 };
        return { x: (frac != null ? m.x + frac * m.w : m.cx) + dx, y: m.cy + dy };
      };
      for (const [tau, a, dx, dy, frac] of cs.keys || []) { const p = at(a, dx, dy, frac); K.cx.push([s.start + tau, p.x]); K.cy.push([s.start + tau, p.y]); }
      s.drags = (cs.drags || []).map((d) => { const m = s.m[d.aim]; const X = (v) => m.x + v * m.w;
        K.cx.push([s.start + d.b, X(d.to)]); K.cy.push([s.start + d.b, m.cy]);
        return { a: s.start + d.a, b: s.start + d.b, x: (t) => X(lerp(d.from, d.to, dragEase((t - s.start - d.a) / (d.b - d.a)))), y: m.cy }; });
      s.press = (cs.press || []).map((x) => s.start + x);
      s.shapePress = (s.def.shapePress || []).map((x) => s.start + x);
      // live holds: interactive from shortly after the layer settles, resuming at the act
      s.def.acts.forEach((a, j) => {
        if (s.def.trigger === 'complete') return;
        const L = Object.values(s.lay).filter((l) => l.from - s.start <= a + 1e-6).pop();
        holds.push({ s, j, L, at: Math.min(s.start + a, L.from + (s.def.liveAt ?? 0.45)), resume: s.start + a });
      });
    });
    const mk = (k, w, z) => track(K[k], S, cyclic, T, w, z);
    tr = { w: mk('w'), h: mk('h'), r: mk('r'), R: mk('R', 20, 1), G: mk('G', 20, 1), B: mk('B', 20, 1), z: mk('z', 13, 1), cx: mk('cx', 15, 1), cy: mk('cy', 15, 1) };
    if (railBtns.length) {   // port: where each rail button sits, read once per build (no layout reads per frame)
      railVert = railBtns.length < 2 || railBtns[1].offsetTop > railBtns[0].offsetTop + 2;
      railPos = railBtns.map((b) => [b.offsetLeft, b.offsetTop]);
      const b0 = railBtns[0], bl = railBtns[railBtns.length - 1];
      railLen = Math.max(1, railVert ? bl.offsetTop + bl.offsetHeight : bl.offsetLeft + bl.offsetWidth);
      railSize = railVert ? b0.offsetHeight : b0.offsetWidth;
      railBar.style.cssText = railVert ? `height:${b0.offsetHeight}px` : `width:${b0.offsetWidth}px`;
      railFill.style.cssText = railVert ? `height:${railLen}px` : `width:${railLen}px`;
      railCur = -1;
    }
    if (mode === 'scroll') root.style.setProperty('--um-n', N);
    root.style.setProperty('--um-per', o.per);
  }

  // port: "02 / 07 · Search", then what you do (ink) and what you get (grey) as one two-tone paragraph (I7-B18 heads)
  function copyHTML(c, i) {
    return `<span class="um-n">${pad2(i + 1)} / ${pad2(N)}${c.name ? ` · ${esc(c.name)}` : ''}</span><span class="um-ct"><span class="um-do">${esc(c.copy)}</span>${c.get ? ` <span class="um-get">${esc(c.get)}</span>` : ''}</span>`;
  }
  // port: a rail button lands on that step's rest frame at once (an instant scroll, and t snaps instead of chasing, so
  // the faces between are never flashed past under blur)
  function jump(i) {
    const s = st[i]; if (!s || root.dataset.rm) return;
    const r = root.getBoundingClientRect(), span = Math.max(1, r.height - innerHeight);
    const tt = s.start + (s.def.rest ?? s.dur - 0.1);
    target = tt; snapNext = true;
    scrollTo({ top: scrollY + r.top + (tt / T) * span, behavior: 'instant' });
    kick();
  }

  // ---------- one frame, a pure function of t ----------
  const per = (t) => (cyclic ? ((t % T) + T) % T : clamp(t, 0, T));
  const wraps = (f) => (cyclic ? f(0) + f(T) + f(-T) : f(0));
  function vis(t, L) {
    let b = 0;
    for (const off of cyclic ? [0, T] : [0]) {
      const x = t + off, enter = !cyclic && L.from <= 0 ? 1 : S(x - L.from - 0.05, 24), exit = !cyclic && L.to >= T ? 0 : S(x - L.to, 40);
      b = Math.max(b, enter * (1 - exit));
    }
    return b;
  }
  const ownerAt = (t) => st.find((s) => t >= s.start && t < s.end) || st[st.length - 1];
  let clockNow = 0;
  function seek(t) {
    t = per(t);
    const z = Math.exp(tr.z(t)), own = ownerAt(t);
    let w = tr.w(t), h = tr.h(t), r = tr.r(t), adj = null;
    const amb = live ? clockNow : t;
    for (const L of layers) {
      const p = vis(t, L);
      if (p < 0.002) { if (L.el.style.display !== 'none') L.el.style.display = 'none'; continue; }
      const s = L.s, k = { tau: cyclic && t < s.start - 0.5 ? t + T - s.start : t - s.start, c: s.c, m: s.m, g: { w: L.W, h: L.H }, S, live, lv: s.lv, clock: live ? clockNow : t, amb, layer: L.name, rm: S === step };
      const a = s.def.update?.(L.el, k);
      if (s === own && a) adj = a;
      L.p = p;
    }
    const dw = adj?.dw || 0, dh = adj?.dh || 0, dx = adj?.dx || 0;
    w += dw; h += dh; r = Math.min(r, w / 2, h / 2);
    const press = live ? 0 : 0.045 * wraps((off) => st.reduce((v, s) => v + s.shapePress.reduce((u, tp) => u + pulse(S, t - tp + off), 0), 0));
    cam.style.transform = `scale(${z.toFixed(5)})`;
    const col = [tr.R(t), tr.G(t), tr.B(t)].map((v) => Math.round(clamp(v, 0, 255)));
    const ss = shape.style;
    // port (CLS): position by transform, never by left/top, so the morph is not a layout shift
    ss.left = '0px'; ss.top = '0px'; ss.width = w.toFixed(2) + 'px'; ss.height = h.toFixed(2) + 'px';
    ss.borderRadius = r.toFixed(2) + 'px'; ss.background = `rgb(${col})`;
    ss.transform = `translate(${(dx - w / 2).toFixed(2)}px, ${(-h / 2).toFixed(2)}px)` + (press ? ` scale(${(1 - press).toFixed(4)})` : '');
    for (const L of layers) {
      if (!L.p) continue;
      const p = L.p, ls = L.el.style, own2 = L.s === own;
      ls.display = 'block'; ls.opacity = p.toFixed(4);
      ls.filter = p > 0.995 || S === step ? 'none' : `blur(${(((1 - p) * 12) / z).toFixed(3)}px)`;
      // port: no .94 → 1 scale on the swap; text fades and unblurs in place, it never scales up
      const lw = L.W + (own2 ? dw : 0); ls.width = lw + 'px';
      ls.left = '0px'; ls.top = '0px'; ls.transform = `translate(${((w - lw) / 2).toFixed(2)}px, ${(L.top ? 0 : (h - L.H) / 2).toFixed(2)}px)`;
      L.p = 0;
    }
    // the drawn cursor: springs between aims; direct manipulation inside a drag
    if (cur) {
      let x = tr.cx(t), y = tr.cy(t), hold = 0;
      for (const s of st) for (const d of s.drags) { if (t >= d.a && t <= d.b) { const k = smooth((t - d.a) / 0.12); x = lerp(x, d.x(t), k); y = lerp(y, d.y, k); }
        hold += wraps((off) => S(t - d.a + 0.04 + off, 55) - S(t - d.b + off, 32)); }
      const cp = clamp(hold + wraps((off) => st.reduce((v, s) => v + s.press.reduce((u, tp) => u + pulse(S, t - tp + off), 0), 0)));
      const sx = clamp(SW / 2 + x * z - 5, 6, SW - 28), sy = clamp(SH / 2 + y * z - 3, 6, SH - 30);   // parked aside, never off the stage
      cur.style.transform = `translate(${sx.toFixed(2)}px, ${sy.toFixed(2)}px) scale(${(1 - 0.14 * cp).toFixed(4)})`;
    }
    // copy: one line per state, held for the whole state; the old line is gone before the new one fades in (opacity
    // only, nothing pops or overlaps). port: 0.14 s each side of the edge, so the words hold while the shape moves
    lineEls.forEach((p, i) => { const s = st[i];
      const a = i === 0 ? 1 : smooth((t - s.start) / 0.14), b = i === N - 1 ? 1 : 1 - smooth((t - s.end + 0.14) / 0.13);
      const v = a * b, hid = v < 0.5; p.style.opacity = v.toFixed(3);
      if (lineHidden[i] !== hid) { lineHidden[i] = hid; p.setAttribute('aria-hidden', hid ? 'true' : 'false'); } });
    // port: the rail. aria-current and the done marks change only when the state does; the bar slides between labels
    // in the same window the copy swaps in, and the rule above it is drawn in ink (the steps behind you)
    if (railBtns.length) {
      if (own.i !== railCur) {
        railCur = own.i;
        railBtns.forEach((b, i) => { if (i === railCur) b.setAttribute('aria-current', 'step'); else b.removeAttribute('aria-current'); b.classList.toggle('is-done', i < railCur); });
      }
      let f = 0; for (let i = 1; i < N; i++) f += smooth((t - st[i].start + 0.14) / 0.28);
      const i0 = Math.min(N - 1, Math.floor(f)), i1 = Math.min(N - 1, i0 + 1), fr = f - i0;
      const p0 = railPos[i0] || [0, 0], p1 = railPos[i1] || [0, 0], k2 = railVert ? 1 : 0;
      const at2 = lerp(p0[k2], p1[k2], fr), size = railSize;
      railBar.style.transform = railVert ? `translateY(${at2.toFixed(2)}px)` : `translateX(${at2.toFixed(2)}px)`;
      railFill.style.transform = `${railVert ? 'scaleY' : 'scaleX'}(${clamp((at2 + size / 2) / railLen).toFixed(4)})`;
    }
    root.dataset.state = own.i;
    return { t, w, h, r, z, col };
  }
  // numbers only, for checks: continuity across the loop seam, zoom cap
  function sample(t) {
    t = per(t); const z = Math.exp(tr.z(t));
    return { w: tr.w(t), h: tr.h(t), r: tr.r(t), z, col: [tr.R(t), tr.G(t), tr.B(t)], cx: tr.cx(t), cy: tr.cy(t) };
  }

  // ---------- clocks ----------
  let t = mode === 'scroll' ? 0 : o.start, raf = 0, last = 0, inView = true, paused = false, target = 0;
  let held = null, hi = 0, interacted = false, lastSet = -9, keyHandlers = [];
  const now = () => performance.now() / 1000;
  const running = () => !root.dataset.rm && inView && !document.hidden && (mode === 'loop' ? !paused : mode === 'live' ? !held || now() - lastSet < 1.6 : Math.abs(target - t) > 1e-4);
  function frame(ms) {
    raf = 0; if (dead) return; const n = ms / 1000, dt = Math.min(0.05, last ? n - last : 0); last = n; clockNow = now();
    if (mode === 'loop') t = per(t + dt * o.speed);
    else if (mode === 'scroll') { t = snapNext || o.chase <= 0 ? target : t + (target - t) * (1 - Math.exp(-dt / o.chase)); snapNext = false; }
    else if (live && !held) {
      t += dt * o.speed;
      const h = holds[hi];
      if (h && t >= h.at) { t = h.at; activate(h); }
      else if (t >= T) { restart(false); }
    }
    seek(t);
    if (running()) raf = requestAnimationFrame(frame); else last = 0;
  }
  const kick = () => { if (!dead && !raf && running()) { last = 0; raf = requestAnimationFrame(frame); } };

  // ---------- live: holds, the real controls, focus ----------
  function activate(h) {
    held = h; const L = h.L;
    for (const l of layers) l.el.inert = l !== L;
    const step0 = st.indexOf(h.s) + 1, hint = h.j ? h.s.c.hint2 || h.s.c.hint : h.s.c.hint;
    hintEl.querySelector('.um-step').textContent = `${step0} / ${N}`; hintEl.querySelector('.um-hint-t').textContent = hint;
    statusEl.textContent = `Step ${step0} of ${N}. ${hint}.`;
    if (interacted && root.contains(document.activeElement) || interacted === 'kb') {
      const ctl = L.el.querySelector('input, [data-um-ctl]'); ctl?.focus({ preventScroll: true });
    }
  }
  function apiFor(s, L) {
    return {
      c: s.c, get m() { return s.m; }, clock: now,
      set(k, v) { s.lv[k] = v; lastSet = now(); kick(); }, get: (k) => s.lv[k],
      say: (txt) => { if (statusEl) statusEl.textContent = txt; },
      onKey: (fn) => keyHandlers.push({ s, L, fn }),
      act() {
        if (!held || held.s !== s || held.L !== L) return;
        interacted = interacted || true;
        if (root.contains(document.activeElement)) stage.focus({ preventScroll: true });
        L.el.inert = true; t = Math.max(t, held.resume); held = null; hi++; lastSet = now(); kick();
      },
    };
  }
  function wireLive() { keyHandlers = []; for (const L of layers) L.s.def.live?.(L.el, apiFor(L.s, L), L.name); }
  function restart(user) {
    const keep = document.activeElement && root.contains(document.activeElement);
    build(); if (live) wireLive(); hi = 0; held = null;
    t = user ? o.start : 0;    // after the toast, t = 0 is the toast→button morph (the cyclic tails)
    if (keep) stage.focus({ preventScroll: true });
    kick(); seek(t);
  }
  // port: named handlers, so destroy() can remove them
  const onPointer = () => { interacted = interacted || true; };
  const onRootKey = (e) => { if (e.key === 'Tab') interacted = 'kb'; };
  const onDocKey = (e) => {
    if (!held || !inView) return;
    for (const h of keyHandlers) if (h.s === held.s && h.L === held.L && h.fn(e)) { interacted = 'kb'; return; }
  };
  if (live) {
    root.addEventListener('pointerdown', onPointer);
    root.addEventListener('keydown', onRootKey);
    document.addEventListener('keydown', onDocKey);
  }

  // ---------- reduced motion: a static strip (loop, scroll); live keeps working as a stepper ----------
  let strip = null;
  // port: each cell is sized to its state at the strip's column width (text reflows, never scaled down) and shows the
  // state's end, with its copy line under it, in order.
  function buildStrip() {
    strip?.remove(); strip = document.createElement('ol'); strip.className = 'um-strip';
    root.append(strip);
    const cells = conf.map((c0, i) => {
      const def = LIB[c0.type], c = { ...def.defaults, ...c0 };
      const li = document.createElement('li'); li.className = 'um-cell';
      li.innerHTML = `<div class="um-cellbox" aria-hidden="true"><div class="um-shape um-cellshape"></div></div>${mode === 'scroll' ? `<p>${copyHTML(c, i)}</p>` : `<p class="um-vh">${esc((def.say || (() => c0.type))(c))}</p>`}`;
      strip.append(li);
      return { li, def, c, box: li.querySelector('.um-cellbox'), sh: li.querySelector('.um-cellshape') };
    });
    const fit = () => cells.forEach((x) => {
      const pad = 16, avail = Math.max(160, x.box.clientWidth - 2 * pad);
      const ph = x.def.phases(x.c, avail), g0 = ph[ph.length - 1], name = g0.layer || 'main', w = Math.min(g0.w, avail);
      const html = x.def.html(x.c, { ...g0, w }, false);
      x.sh.innerHTML = `<div class="um-layer um-on-${g0.tone} um-${x.c.type}-l" style="display:block;width:${w}px;left:0;top:0">${html[name] || ''}</div>`;
      const layer = x.sh.firstElementChild; layer.inert = true;
      let h = g0.h;
      if (g0.auto) { layer.style.height = 'auto'; h = Math.ceil(layer.offsetHeight); }
      layer.style.height = h + 'px';
      const col = rgbOf(getComputedStyle(root).getPropertyValue(`--um-${g0.tone}`).trim());
      Object.assign(x.sh.style, { width: w + 'px', height: h + 'px', borderRadius: Math.min(g0.r, h / 2, w / 2) + 'px', background: `rgb(${col})`, transform: 'translate(-50%, -50%)' });
      x.box.style.height = h + 2 * pad + 'px';
      const tau = x.def.rest ?? REST[x.c.type] ?? (x.c.dur ?? x.def.dur) - 0.02;
      x.def.update?.(layer, { tau, c: x.c, m: {}, g: { w, h }, S: spring, live: false, lv: {}, clock: tau, amb: 0, layer: name, rm: true });
    });
    fit(); return fit;
  }

  // ---------- events ----------
  const io = new IntersectionObserver(([e]) => { inView = e.isIntersecting; if (inView) kick(); }, { threshold: 0 });
  io.observe(root);
  const onVis = () => kick();
  document.addEventListener('visibilitychange', onVis);
  const onScroll = () => {
    if (mode !== 'scroll' || root.dataset.rm) return;
    const r = root.getBoundingClientRect(), span = r.height - innerHeight;
    target = clamp(-r.top / Math.max(1, span)) * T; kick();
  };
  addEventListener('scroll', onScroll, { passive: true });
  if (pauseBtn) pauseBtn.addEventListener('click', () => { paused = !paused; pauseBtn.setAttribute('aria-pressed', String(paused)); pauseBtn.querySelector('span').textContent = paused ? 'Play' : 'Pause'; kick(); });
  let rz = 0, fitStrip = null;
  const ro = new ResizeObserver(() => { cancelAnimationFrame(rz); rz = requestAnimationFrame(() => { rz = 0; if (dead) return; if (fitStrip) fitStrip(); if (stage.clientWidth && Math.abs(stage.clientWidth - SW) + Math.abs(stage.clientHeight - SH) > 1) { const keepLv = st.map((s) => s.lv); build(); if (live) { wireLive(); st.forEach((s, i) => Object.assign(s.lv, keepLv[i] || {})); if (held) activate(holds[hi]); } seek(t); } }); });

  function setMotion() {
    const rm = RM.matches;
    S = rm && live ? step : spring;
    if (rm && !live) { root.dataset.rm = '1'; pin.hidden = true; fitStrip = buildStrip(); }
    else { delete root.dataset.rm; pin.hidden = false; strip?.remove(); strip = null; fitStrip = null; build(); if (live) wireLive(); hi = 0; held = null; onScroll(); t = mode === 'scroll' ? target : t; seek(t); kick(); }
  }
  RM.addEventListener('change', setMotion);
  ro.observe(root);
  setMotion();

  const api = {
    get t() { return t; }, get T() { return T; }, get mode() { return mode; }, get held() { return held ? { state: held.s.i, type: held.s.c.type, act: held.j } : null; },
    get count() { return N; }, get paused() { return paused; }, get running() { return !!raf; }, get holds() { return holds.map((h) => ({ state: h.s.i, at: h.at, resume: h.resume })); },
    states: () => st.map((s) => ({ type: s.c.type, start: s.start, end: s.end, rest: s.start + (s.def.rest ?? s.dur - 0.02), acts: s.def.acts.map((a) => s.start + a), trigger: s.def.trigger })),
    seek: (x) => { t = x; return seek(x); }, sample, restart: () => restart(true),
    pause() { if (!paused) pauseBtn?.click(); }, play() { if (paused) pauseBtn?.click(); },
    // port: tears down everything it made: observers, listeners, pending frames, its nodes and its marks on the root
    destroy() {
      dead = true;
      io.disconnect(); ro.disconnect(); removeEventListener('scroll', onScroll);
      document.removeEventListener('visibilitychange', onVis); RM.removeEventListener('change', setMotion);
      root.removeEventListener('pointerdown', onPointer); root.removeEventListener('keydown', onRootKey); document.removeEventListener('keydown', onDocKey);
      cancelAnimationFrame(raf); cancelAnimationFrame(rz); raf = 0; rz = 0;
      pin.remove(); strip?.remove(); strip = null; fitStrip = null;
      root.classList.remove('um-on'); delete root.dataset.rm; delete root.dataset.state;
    },
  };
  return api;
}
