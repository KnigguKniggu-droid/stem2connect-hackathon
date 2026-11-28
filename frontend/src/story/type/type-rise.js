// type-rise.js: premotio.com's type entrance, measured and written fresh (William's own earlier work).
//   * heading letters rise half their height out of a 1.4x vertical stretch (origin top) and settle on a damped spring
//     (zeta .5, settled by 85 % of the time), grey to ink, 25 ms apart, 1.4 s each;
//   * paragraph lines rise 120 % out of a mask, .8 s, 40 ms apart, power3.out;
//   * groups overlap by half; the intro plays the whole timeline at 1.2x;
//   * the reveal is played by the scroll: as the section leaves (or before it arrives) the letters fall back out, eased the
//     other way (1 - (1 - u)^2); coming back they rise again, caught up by a critically damped spring (3/s), never snapped.
// No libraries. Reduced motion: opacity only, .4 s, no scroll play. The words stay readable to screen readers: the split copy
// is aria-hidden and an untouched sr-only copy sits next to it.
//
//   import { riseType, marquee } from './type-rise.js';
//   const t = riseType(section, { intro: true, scroll: 'both' });   // [data-rise="heading" | "text" | "block"] inside
//   marquee(document.querySelector('[data-marquee]'));              // the bracketed word that slides through itself
//
// Vendor copy for the story page (src/story/type). Port changes, numbers untouched:
//   * `box`: the element whose rect drives enter/leave (the heading's own section), so a short heading wrapper is split
//     and hidden while the tall section is measured; default the root, as in the template;
//   * a destroy() during the font wait stops the build (React StrictMode mounts twice);
//   * with intro: false the first scroll frame is rendered in the same task as the split, so nothing flashes hidden.

export const TIMING = {
  letters: { duration: 1.4, stagger: 0.025, rise: 50, stretch: 1.4, zeta: 0.5, settle: 0.85, fade: { u: [0.03, 0.3], f: [0.2, 0.8] }, showed: 0.88, lead: 0.8 },
  lines: { duration: 0.8, stagger: 0.04, rise: 120 },
  overlap: 0.5, follow: 0.2, still: 0.4, intro: 1.2, lands: 3, font: 1.5,
};
const clamp = (v, a, b) => Math.min(b, Math.max(a, v));
const smooth = (x) => (x <= 0 ? 0 : x >= 1 ? 1 : x * x * (3 - 2 * x));
const win = (x, [a, b]) => smooth((x - a) / (b - a));
// a damped spring as an ease: decays to 1 % by `settle`, rings at zeta; blended to exactly 1 after `settle` (smootherstep)
export function springEase(zeta = 0.5, settle = 0.85) {
  const k = Math.log(100) / settle, w = (k / zeta) * Math.sqrt(1 - zeta * zeta);
  return (t) => { if (t <= 0) return 0; if (t >= 1) return 1;
    const e = Math.exp(-k * t) * (Math.cos(w * t) + (k / w) * Math.sin(w * t)), a = Math.max(0, (t - settle) / (1 - settle));
    return 1 - e * (1 - a * a * a * (a * (6 * a - 15) + 10)); };
}
const power3 = (t) => 1 - (1 - t) ** 3;
const out2 = (t) => 1 - (1 - t) ** 2;

export function riseType(root, options = {}) {
  const o = { intro: true, scroll: 'both', enter: [0.92, 0.42], leave: [0.75, 0.25], settle: 'spring', start: null, box: null, ...options };
  const reduceQ = matchMedia('(prefers-reduced-motion: reduce)');
  const reduce = () => reduceQ.matches;
  const L = TIMING.letters, ease = o.settle === 'calm' ? power3 : springEase(L.zeta, L.settle);
  const items = [], undo = [];
  let total = 0;

  // ---------- split ----------
  const keepForReaders = (el) => {
    const sr = document.createElement(/^H[1-6]$/.test(el.tagName) ? 'span' : el.tagName);
    if (/^H[1-6]$/.test(el.tagName)) { sr.setAttribute('role', 'heading'); sr.setAttribute('aria-level', el.tagName[1]); }
    const copy = el.cloneNode(true); copy.querySelectorAll('[aria-hidden="true"]').forEach((n) => n.remove()); copy.querySelectorAll('br').forEach((n) => n.replaceWith(' '));
    sr.className = 'rise-sr'; sr.textContent = copy.textContent.replace(/\s+/g, ' ').trim();
    if (el.id) { sr.id = el.id; el.removeAttribute('id'); el.dataset.riseId = sr.id; }
    el.setAttribute('aria-hidden', 'true'); el.after(sr); undo.push(() => { sr.remove(); el.removeAttribute('aria-hidden'); if (el.dataset.riseId) el.id = el.dataset.riseId; });
  };
  function splitChars(el) {
    const html = el.innerHTML; undo.push(() => { el.innerHTML = html; });
    const chars = [];
    const walk = (node) => {
      for (const n of [...node.childNodes]) {
        if (n.nodeType === 1) { if (n.matches('[data-rise-whole]')) { chars.push(n); n.classList.add('rise-char'); continue; } if (n.getAttribute('aria-hidden') !== 'true' || n.textContent.trim()) walk(n); continue; }
        if (n.nodeType !== 3) continue;
        const frag = document.createDocumentFragment();
        for (const part of n.data.split(/(\s+)/)) {
          if (!part) continue;
          if (/^\s+$/.test(part)) { frag.append(document.createTextNode(' ')); continue; }
          const word = document.createElement('span'); word.className = 'rise-word';
          for (const ch of part) { const c = document.createElement('span'); c.className = 'rise-char'; c.textContent = ch; word.append(c); chars.push(c); }
          frag.append(word);
        }
        n.replaceWith(frag);
      }
    };
    walk(el); return chars;
  }
  function splitLines(el) {
    const html = el.innerHTML; undo.push(() => { el.innerHTML = html; });
    const words = [];
    el.innerHTML = el.textContent.trim().split(/\s+/).map((w) => `<span class="rise-w">${w}</span>`).join(' ');
    el.querySelectorAll('.rise-w').forEach((w) => words.push(w));
    const lines = []; let top = null, cur = null;
    for (const w of words) { const t = Math.round(w.offsetTop); if (t !== top) { top = t; cur = []; lines.push(cur); } cur.push(w.textContent); }
    el.innerHTML = lines.map((l) => `<span class="rise-mask"><span class="rise-line">${l.join(' ')}</span></span>`).join('');
    return [...el.querySelectorAll('.rise-line')];
  }

  function build() {
    items.length = 0; let b = 0;
    const heads = [...root.querySelectorAll('[data-rise="heading"]')], texts = [...root.querySelectorAll('[data-rise="text"]')], blocks = [...root.querySelectorAll('[data-rise="block"]')];
    for (const el of [...heads, ...texts]) keepForReaders(el);
    const chars = heads.flatMap(splitChars);
    chars.forEach((c, i) => items.push({ el: c, kind: 'char', start: b + i * L.stagger, dur: L.duration }));
    if (chars.length) b += ((chars.length - 1) * L.stagger + L.lead) * TIMING.overlap;
    const T = TIMING.lines; let s = b, end = b;
    for (const group of [...texts.map(splitLines), ...blocks.map((x) => [...x.children])]) {
      if (!group.length) continue;
      group.forEach((l, i) => items.push({ el: l, kind: 'line', start: s + i * T.stagger, dur: T.duration }));
      const e = (group.length - 1) * T.stagger + T.duration; end = Math.max(end, s + e); s += e * TIMING.follow;
    }
    total = Math.max(end, chars.length ? (chars.length - 1) * L.stagger + L.duration : 0, 0.01);   // every letter settles exactly
    for (const it of items) Object.assign(it, { u: 0, f: 0, turned: 0, base: 0, was: '' });
    root.classList.add('rise-split');
  }

  // ---------- render at timeline progress `at` (0..1) ----------
  let lastAt = 0, backward = false;
  function render(at) {
    const T = at * total, turn = backward ? at > lastAt + 0.02 : at < lastAt - 0.02;
    if (turn) { backward = !backward; for (const it of items) { it.turned = it.u; it.base = it.f; } }
    if (backward ? at < lastAt : at > lastAt) lastAt = at;
    for (const it of items) {
      const u = clamp((T - it.start) / it.dur, 0, 1); let i, op, tf = '';
      if (reduce()) { i = 1; op = smooth(u / (TIMING.still / it.dur)); }
      else if (it.kind === 'char') {
        i = backward ? (it.turned > 0 ? it.base * out2(Math.min(1, u / it.turned)) : 0)
          : it.turned >= 1 ? it.base : it.base + (1 - it.base) * ease(Math.max(0, (u - it.turned) / (1 - it.turned)));
        op = win(u, L.fade.u) * win(i, L.fade.f);
        tf = i >= 1 ? '' : `translateY(${(L.rise * (1 - i)).toFixed(2)}%) scaleY(${(1 + (L.stretch - 1) * (1 - i)).toFixed(4)})`;
      } else { i = power3(u); op = power3(clamp((T - it.start) / (it.dur * 1.1), 0, 1)); tf = i >= 1 ? '' : `translateY(${(TIMING.lines.rise * (1 - i)).toFixed(2)}%)`; }
      it.u = u; it.f = i;
      const key = tf + '|' + op.toFixed(3);
      if (key !== it.was) { it.was = key; it.el.style.transform = tf; it.el.style.opacity = Math.max(0.001, op).toFixed(3); }
    }
    root.style.visibility = at > 0 ? '' : 'hidden';
  }

  // ---------- intro and scroll ----------
  let intro = o.intro ? 0 : 1, introStart = 0, raf = 0, dead = false, lag = { x: 0, v: 0 }, target = 1, shown = -1, furthest = 0;
  function visible() {
    if (o.scroll === 'none' || reduce()) return 1;
    const r = (o.box || root).getBoundingClientRect(), vh = innerHeight || 1, y = r.top / vh, yb = r.bottom / vh;
    const enter = o.scroll === 'leave' ? 1 : clamp((o.enter[0] - y) / (o.enter[0] - o.enter[1]), 0, 1);   // its top, in viewport heights
    if (o.scroll === 'enter') {
      furthest = Math.max(furthest, enter);
      return furthest;
    }
    const leave = clamp((yb - o.leave[1]) / (o.leave[0] - o.leave[1]), 0, 1);  // its bottom
    return Math.min(enter, leave);
  }
  function tick(now) {
    raf = 0; if (dead) return;
    const dt = Math.min(0.1, (now - (tick.last || now)) / 1000); tick.last = now;
    if (intro < 1 && introStart) intro = clamp((now - introStart) / 1000 / (reduce() ? TIMING.still : total / TIMING.intro), 0, 1);
    const t = visible();
    if (t > target && !reduce()) lag.x += t - target;     // coming back: the shown value catches up, it never jumps
    target = t;
    const k = TIMING.lands, a = lag.x, vv = lag.v + k * a, e = Math.exp(-k * dt);   // critically damped toward 0
    lag = { x: (a + vv * dt) * e, v: (lag.v - k * vv * dt) * e };
    if (Math.abs(lag.x) < 1e-4 && Math.abs(lag.v) < 1e-3) lag = { x: 0, v: 0 };
    const at = clamp(Math.min(intro, target - lag.x), 0, 1);
    if (Math.abs(at - shown) > 1e-5) { render(at); shown = at; }
    if ((intro < 1 && introStart) || lag.x !== 0) raf = requestAnimationFrame(tick); else tick.last = 0;
  }
  const kick = () => { if (!raf && !dead) raf = requestAnimationFrame(tick); };
  addEventListener('scroll', kick, { passive: true }); addEventListener('resize', kick);
  let ro = null;
  const ready = (async () => {
    await Promise.race([document.fonts?.ready, new Promise((r) => setTimeout(r, TIMING.font * 1000))]);
    if (dead) return;
    build(); render(0); shown = 0;
    let w = root.offsetWidth;
    ro = new ResizeObserver(() => { if (root.offsetWidth === w) return; w = root.offsetWidth; const s = shown; undo.splice(0).reverse().forEach((f) => f()); build(); lastAt = 0; backward = false; render(s); });
    ro.observe(root);
    if (o.intro && !o.start) play(); else if (!o.intro) { intro = 1; tick(performance.now()); }
  })();
  function play() { introStart = performance.now(); kick(); }

  return {
    ready, play, get total() { return total; }, get shown() { return shown; },
    seek(at) { intro = 1; render(clamp(at, 0, 1)); shown = at; },
    destroy() { dead = true; cancelAnimationFrame(raf); removeEventListener('scroll', kick); removeEventListener('resize', kick); ro?.disconnect();
      undo.splice(0).reverse().forEach((f) => f()); root.classList.remove('rise-split'); root.style.visibility = ''; },
  };
}

// The bracketed word that slides through its own brackets: "(loose)" -> "(oose l)" -> ... A 3 s linear loop, clipped to the
// word's width, paused off screen, in hidden tabs and by a Pause control; no loop under reduced motion.
export function marquee(el, { seconds = 3, pause = null } = {}) {
  const word = el.textContent.trim();
  el.classList.add('rise-marquee'); el.setAttribute('data-rise-whole', '');
  el.innerHTML = `<span class="rise-marquee-size" aria-hidden="true">${word}</span><span class="rise-marquee-track" aria-hidden="true"><span>${word}</span><span>${word}</span></span><span class="rise-sr">${word}</span>`;
  el.style.setProperty('--rise-marquee', `${seconds}s`);
  let onScreen = true, held = false;
  const sync = () => el.classList.toggle('is-held', held || !onScreen || document.hidden);
  const io = new IntersectionObserver(([e]) => { onScreen = e.isIntersecting; sync(); }); io.observe(el);
  document.addEventListener('visibilitychange', sync);
  if (pause) pause.addEventListener('click', () => { held = !held; pause.setAttribute('aria-pressed', held); pause.textContent = held ? 'Play' : 'Pause'; sync(); });
  return { hold(v = true) { held = v; sync(); }, destroy() { io.disconnect(); document.removeEventListener('visibilitychange', sync); el.textContent = word; } };
}
