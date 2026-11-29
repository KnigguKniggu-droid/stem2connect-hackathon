'use client';

// Story hero, round 3 (William: "the text in the centre, moving with the camera in perspective; something more
// immersive and 3D than the sand; the scroll should tell the story, the project and the goal"). data-element="rail":
// a scroll-driven camera flight through the 12 real study covers (sheetwork 01-ring Gallery → Loop → Spiral, the
// 03-helix pass-through) into the real workbench screen (product-page zoom-out, reversed). Each station's copy is real
// HTML riding the camera in 3D (I2-40, vendor/dom-on-3d.js), held square-on and 1:1 where it is read. Engine:
// ./fly-engine.ts (three.js, lazy); world: ./fly-world.ts; plan and budgets: ./fly-plan.ts.
//
// States: the server renders six stations as stacked stills (public/story/flight, baked from the live scene by
// ./bake/bake-flight.mjs), which is also the reduced-motion and the no-WebGL page; station 0's still is the poster the
// live canvas hands over from, at the same framing (both contain-fitted to the same reference frame). With motion and
// WebGL, a layout effect turns the section into the runway before paint (so a remount on Back lands where it was).
// The old point-field hero is ./Hero.tsx (kept; swap the import in Story.tsx to restore it).
import Link from 'next/link';
import { useCallback, useEffect, useLayoutEffect, useRef, useState, type CSSProperties, type ReactNode } from 'react';
import { INSTITUTES } from '@/lib/contracts';
import { NAMES, NARROW_MQ, holdSpan, runVh, type LayoutId } from './fly-plan';
import { LAYOUTS, TOP_STATIONS } from './fly-world';
import type { Fly } from './fly-engine';
import './fly.css';

const NO_GL = 'st-fly-gl';   // sessionStorage: '0' = this browser has no WebGL2 for the hero (stay with the stills)
let glProbe: boolean | null = null;
/** WebGL2 here? Asked once per document (one short-lived context), remembered for the session. */
function hasGl() {
  if (glProbe != null) return glProbe;
  try { const v = sessionStorage.getItem(NO_GL); if (v === '0' || v === '1') return (glProbe = v === '1'); } catch { /* storage blocked */ }
  try {
    const c = document.createElement('canvas'), g = c.getContext('webgl2');
    glProbe = !!g; g?.getExtension('WEBGL_lose_context')?.loseContext();
  } catch { glProbe = false; }
  try { sessionStorage.setItem(NO_GL, glProbe ? '1' : '0'); } catch { /* ok */ }
  return glProbe;
}
// The flight has run in this document. On a client remount (Back from /workbench) the first commit is then already the
// runway, with no state change after it: the page has its full height when the router restores the scroll, so the
// browser's scroll anchoring has nothing to correct (a stacked first commit grew the page by ~6 viewports above the
// reader, and the page rose onto the wrong section before snapping back). Module state on purpose: it resets on a
// reload, where the server render must match (StudyHelix and Tour do the same).
let flyRan = false;
const remountLive = () => typeof window !== 'undefined' && flyRan && !matchMedia('(prefers-reduced-motion: reduce)').matches && hasGl();
const still = (k: number, l: LayoutId) => `/story/flight/s${k}-${l}.webp`;
// the studies the cached matrix marks as refuting (studies.json stances.refutes > 0): NeedleBench, KIVI, SKVQ
const CHIPS = [1, 4, 6];

function Still({ k }: { k: number }) {
  const first = k === 0;
  return <picture className="fly-still" aria-hidden="true">
    <source media={NARROW_MQ} srcSet={still(k, 'narrow')} width={390} height={844} />
    <img src={still(k, 'wide')} srcSet={first ? `${still(0, 'wide')} 1x, /story/flight/s0-wide@2x.webp 2x` : undefined} width={1440} height={900} alt=""
      loading={first ? 'eager' : 'lazy'} fetchPriority={first ? 'high' : 'low'} decoding={first ? 'sync' : 'async'} />
  </picture>;
}

const COPY: ReactNode[] = [
  <>
    <h1 id="fly-h1" className="fly-h1">Before you run the experiment, read the disagreement.</h1>
    <p className="fly-line">A research workbench · STEM2Connect AI Hackathon 2026 · Scientific Research track</p>
  </>,
  <>
    <h2 id="fly-h-1">Weeks of setup can fail on a caveat that’s already in print.</h2>
  </>,
  <>
    <h2 id="fly-h-2">Search {INSTITUTES.length} literature indexes for evidence about one claim.</h2>
    <p className="fly-line">{INSTITUTES.map((name) => name.replace(/ /g, '\u00a0')).join('\u00a0· ')}</p>
  </>,
  <>
    <h2 id="fly-h-3">The studies line up, and the disagreement shows, quote by quote.</h2>
    <p className="fly-line"><span className="fly-ref"><i aria-hidden="true">▼</i> refutes</span> NeedleBench, KIVI and SKVQ, in the cached presets</p>
  </>,
  <>
    <h2 id="fly-h-4">Where a benchmark is registered, each risk becomes a control and a runnable Python starter.</h2>
    <p className="fly-line">Registered for Reading long context and Low-bit inference</p>
  </>,
  <>
    <h2 id="fly-h-5">Bring a question, a hypothesis or a draft abstract.</h2>
    <div className="fly-ctas">
      <Link className="st-cta" href="/workbench">Open the workbench</Link>
      <a className="fly-quiet" href="#presets">or start from a preset</a>
    </div>
  </>,
];

export function FlyHero() {
  const hostRef = useRef<HTMLElement>(null);
  const artRef = useRef<HTMLDivElement>(null);
  const viewRef = useRef<HTMLDivElement>(null);
  const camRef = useRef<HTMLDivElement>(null);
  const barsRef = useRef<(HTMLElement | null)[]>([]);
  const flyRef = useRef<Fly | null>(null);
  const [mode, setMode] = useState<'stacked' | 'live'>(() => (remountLive() ? 'live' : 'stacked'));
  const [layout, setLayout] = useState<LayoutId>(() => (remountLive() && matchMedia(NARROW_MQ).matches ? 'narrow' : 'wide'));
  const [cur, setCur] = useState(0);
  const [ready, setReady] = useState(false);
  const [paused, setPaused] = useState(false);
  // a resumed mount starts on the reader's station, not station 0: no poster (it is station 0's frame) under the canvas
  const [resumed] = useState(remountLive);

  // Before paint: the layout, and the runway when the flight can run (motion allowed, WebGL not known to fail). The
  // section's height is then reserved in the commit, so the browser's scroll restoration on Back lands where it was.
  useLayoutEffect(() => {
    const narrow = matchMedia(NARROW_MQ), rm = matchMedia('(prefers-reduced-motion: reduce)');
    const decide = () => {
      setLayout(narrow.matches ? 'narrow' : 'wide');
      setMode(!rm.matches && hasGl() ? 'live' : 'stacked');
    };
    decide();
    narrow.addEventListener('change', decide); rm.addEventListener('change', decide);
    return () => { narrow.removeEventListener('change', decide); rm.removeEventListener('change', decide); };
  }, []);

  // live → stills, keeping the reader on the same station (the engine failed, or motion was turned off)
  const toStacked = useCallback((k: number) => {
    const host = hostRef.current;
    flyRan = false; setMode('stacked'); setReady(false);
    if (!host) return;
    requestAnimationFrame(() => {
      const r = host.getBoundingClientRect();
      if (r.bottom > 0 && r.top < 0) host.querySelectorAll<HTMLElement>('.fly-st')[k]?.scrollIntoView({ block: 'start', behavior: 'instant' });
      dispatchEvent(new Event('resize'));
    });
  }, []);

  // the engine
  useEffect(() => {
    const host = hostRef.current, art = artRef.current, view = viewRef.current, root = camRef.current;
    if (mode !== 'live' || !host || !art || !view || !root) return;
    let cancelled = false, fly: Fly | null = null;
    const labels = [...root.querySelectorAll<HTMLElement>(':scope > .fly-st')];
    const chips = [...root.querySelectorAll<HTMLElement>(':scope > .fly-chip')].map((el) => ({ el, study: Number(el.dataset.study) }));
    let lastK = -1;
    dispatchEvent(new Event('resize'));   // sections below that measured the page once re-measure (the runway is taller)
    (async () => {
      const { createFly } = await import('./fly-engine');
      if (cancelled) return;
      fly = await createFly({
        host, art, view, root, labels, chips, layout,
        onFrame: (s) => {
          barsRef.current.forEach((b, k) => { if (b) b.style.transform = `scaleX(${k === 0 ? 1 : Math.min(1, Math.max(0, s - (k - 1))).toFixed(3)})`; });
          const k = Math.round(s);
          if (k !== lastK) { lastK = k; setCur(k); host.dataset.station = String(k); }
        },
        onGl: (on) => { if (on) host.dataset.gl = ''; else delete host.dataset.gl; },
      });
      if (cancelled) { fly.destroy(); return; }
      flyRef.current = fly; flyRan = true;
      host.dataset['3d'] = '';
      setReady(true);
      if (process.env.NODE_ENV !== 'production') {   // stills and checks: ?fly=<story time> freezes the camera there
        const q = new URLSearchParams(location.search).get('fly');
        if (q != null && q !== '') fly.seek(Number(q));
        if (new URLSearchParams(location.search).has('fly-bake')) host.dataset.bake = '';
      }
    })().catch(() => {
      if (cancelled) return;
      glProbe = false; flyRan = false;
      try { sessionStorage.setItem(NO_GL, '0'); } catch { /* ok */ }
      toStacked(Math.max(0, lastK));
    });
    return () => {
      cancelled = true;
      fly?.destroy(); flyRef.current = null;
      delete host.dataset['3d']; delete host.dataset.gl; delete host.dataset.station;
    };
  }, [mode, layout, toStacked]);

  useEffect(() => { flyRef.current?.pause(paused); }, [paused, ready]);

  // Stills (no WebGL, reduced motion, before the engine): the station across the middle of the screen is the
  // current one (Kartikeya's no-WebGL midpoint choice, kept for the chapter rail).
  useEffect(() => {
    const host = hostRef.current;
    if (mode !== 'stacked' || !host) return;
    const panels = [...host.querySelectorAll<HTMLElement>('.fly-st')];
    let frame: number | null = null;
    const update = () => {
      frame = null;
      const mid = innerHeight / 2;
      const k = panels.findIndex((el) => { const r = el.getBoundingClientRect(); return r.top <= mid && mid < r.bottom; });
      if (k >= 0) { setCur(k); barsRef.current.forEach((b, j) => { if (b) b.style.transform = `scaleX(${j <= k ? 1 : 0})`; }); }
    };
    const schedule = () => { if (frame === null) frame = requestAnimationFrame(update); };
    const ac = new AbortController(), opts = { passive: true, signal: ac.signal };
    addEventListener('scroll', schedule, opts); addEventListener('resize', schedule, opts);
    schedule();
    return () => { ac.abort(); if (frame !== null) cancelAnimationFrame(frame); };
  }, [mode]);

  /** scroll to station k's hold (live) or its still (stacked) */
  const go = useCallback((k: number) => {
    const host = hostRef.current; if (!host) return;
    if (mode === 'live') {
      const r = host.getBoundingClientRect(), run = r.height - innerHeight, total = runVh(layout);
      const [a, b] = holdSpan(layout, k), at = (k === 0 ? a : (a + b) / 2) / total;
      scrollTo({ top: scrollY + r.top + at * run, behavior: 'instant' });
    } else host.querySelectorAll<HTMLElement>('.fly-st')[k]?.scrollIntoView({ block: 'start' });
  }, [mode, layout]);

  // Tab into a station that isn't on screen: the camera goes there (a transformed layer can't be scrolled into view)
  const onFocus = (k: number) => () => { if (mode === 'live' && flyRef.current && Math.abs(flyRef.current.s - k) > 0.3) go(k); };

  const live = mode === 'live';
  const style = { '--fly-run-w': runVh('wide'), '--fly-run-n': runVh('narrow') } as CSSProperties;
  return <section ref={hostRef} className={`st-hero fly${live ? ' is-live' : ''}`} style={style} data-element="rail" aria-labelledby="fly-h1">
    <div className="fly-stage" data-element="camera-rail">
      <div ref={artRef} className="fly-art" aria-hidden="true">
        {live && !resumed && <picture className="fly-poster">
          <source media={NARROW_MQ} srcSet={still(0, 'narrow')} width={390} height={844} />
          <img src={still(0, 'wide')} srcSet={`${still(0, 'wide')} 1x, /story/flight/s0-wide@2x.webp 2x`} width={1440} height={900} alt="" fetchPriority="high" />
        </picture>}
      </div>
      <div ref={viewRef} className="fly-view">
        <div ref={camRef} className="fly-cam" data-element="I2-40">
          {COPY.map((c, k) => <article key={k} className="fly-st" data-fly-st={k} onFocus={onFocus(k)} data-top={TOP_STATIONS.includes(k) ? '' : undefined}
            style={{ '--y': LAYOUTS.wide.labelY[k], '--y-n': LAYOUTS.narrow.labelY[k] } as CSSProperties}
            aria-labelledby={k === 0 ? 'fly-h1' : `fly-h-${k}`}>
            <Still k={k} />
            <div className="fly-copy">{c}</div>
          </article>)}
          {CHIPS.map((id) => <span key={id} className="fly-chip" data-study={id} aria-hidden="true" data-element="refute-mark"><i>▼</i> refutes</span>)}
        </div>
      </div>
      <nav className="fly-rail" aria-label="Story chapters" data-element="scroll-chapters">
        <ol>
          {NAMES.map((n, k) => <li key={n}>
            <button type="button" onClick={() => go(k)} aria-current={k === cur ? 'step' : undefined}>
              <span className="fly-rail-name">{n}</span>
              <i className="fly-rail-bar" aria-hidden="true"><b ref={(el) => { barsRef.current[k] = el; }} /></i>
            </button>
          </li>)}
        </ol>
        <span className="fly-rail-now" aria-hidden="true">{NAMES[cur]}</span>
        {live && ready && <button type="button" className="fly-pause" aria-pressed={paused} onClick={() => setPaused((p) => !p)}>
          {paused ? 'Resume' : 'Pause'}<span className="fly-pause-x"> motion</span>
        </button>}
      </nav>
    </div>
  </section>;
}
