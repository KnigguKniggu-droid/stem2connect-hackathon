'use client';

// "The twelve studies", data-element I8-A8a (recipe: sheetwork 03-helix.js A8a part + A-sites.md I8-A8a; engine in
// ./engine.ts). Server-rendered and readable without script: the heading, one line, the twelve covers as a grid (CSS
// tiles with each study's short title until the covers are painted) and the link to the formations route. The engine
// lazy-loads three.js inside the effect, never under reduced motion; it turns the runway on (the tall scroll height)
// only when the section is off screen, so nothing in view moves (CLS 0). No WebGL: the painted grid stays.
// The landing slots are the cover thumbnails in the presets list (sections/Presets.tsx, ./PresetCovers.tsx).
import Link from 'next/link';
import { useEffect, useLayoutEffect, useRef, type CSSProperties } from 'react';
import { STUDIES, STANCE_MARK, type Study } from '../data/studies';
import { coverLabel } from '../data/cover';
import { coverMasters, paintCover } from './covers';
import { runScreens, startHelix, type Helix } from './engine';   // no three.js in here: three loads inside the effect
import { FLIGHT_W } from './PresetCovers';
import './helix.css';

const LABEL = 'The twelve study covers wound round a helix. Scrolling turns it and brings each cover to the front in full colour; at the end they settle into the presets list below.';
const pad = (n: number) => String(n).padStart(2, '0');
const tally = (s: Study) => (Object.keys(s.stances) as (keyof Study['stances'])[])
  .filter((k) => s.stances[k] > 0).map((k) => `${STANCE_MARK[k]} ${s.stances[k]}`).join('  ');
const FLIER_W = 100;            // css px of a flying twin before its scale
// The stage has been on in this document: on a client-side return (Back from /workbench) reserve the runway at once.
// Module state on purpose: it survives client navigation and resets on a reload, where the browser restores the scroll
// before hydration and an early runway would push the content in view (sessionStorage did exactly that: CLS 1).
let wasLive = false;
const readFlag = () => wasLive;
const writeFlag = (on: boolean) => { wasLive = on; };
const reduced = () => matchMedia('(prefers-reduced-motion: reduce)').matches;

export function StudyHelix() {
  const secRef = useRef<HTMLElement>(null);
  const runRef = useRef<HTMLDivElement>(null);
  const pinRef = useRef<HTMLDivElement>(null);
  const stageRef = useRef<HTMLDivElement>(null);
  const cellsRef = useRef<HTMLDivElement>(null);
  const gridRef = useRef<HTMLOListElement>(null);
  const nowRef = useRef<HTMLDivElement>(null);
  const flyRef = useRef<HTMLDivElement>(null);

  // Back from /workbench restores the old scroll offset, measured with the runway on, after this commit. If the stage
  // has been on in this document, reserve the runway before paint so that offset lands on the same content (the
  // presets list), not on the short fallback's Close section. The engine then starts without any layout change.
  useLayoutEffect(() => {
    const sec = secRef.current;
    if (!sec || !readFlag() || reduced()) return;
    sec.style.setProperty('--hx-run', runScreens().toFixed(3));
    sec.classList.add('is-live');
  }, []);

  useEffect(() => {
    const sec = secRef.current, run = runRef.current, pin = pinRef.current, stage = stageRef.current;
    const cellsEl = cellsRef.current, grid = gridRef.current, now = nowRef.current, fly = flyRef.current;
    if (!sec || !run || !pin || !stage || !cellsEl || !grid || !now || !fly) return;
    const fliers = Array.from(fly.children) as HTMLCanvasElement[];
    let dead = false, helix: Helix | null = null, retry = 0;
    const ac = new AbortController();

    // 1 the covers on the fallback grid: the reduced-motion and no-WebGL picture (and the list a screen reader reads)
    coverMasters().then((m) => {
      if (dead) return;
      grid.querySelectorAll<HTMLCanvasElement>('canvas[data-i]').forEach((c) => {
        paintCover(c, m[Number(c.dataset.i)], c.clientWidth || 200);
        c.classList.add('is-drawn');
      });
      fliers.forEach((c, i) => paintCover(c, m[i], FLIGHT_W));   // painted exactly like the thumbnails they stand in for
    }).catch(() => { /* the CSS tiles stay */ });

    if (reduced()) { writeFlag(false); return () => { dead = true; }; }

    // 2 the front-cover caption (aria-hidden: the list below carries the same text for assistive tech)
    const [nEl, tEl, mEl, kEl] = Array.from(now.children) as HTMLElement[];
    const setNow = (i: number) => {
      if (i < 0) {
        nEl.textContent = '3 presets · 12 studies';
        tEl.textContent = 'Four papers behind each cached preset';
        mEl.textContent = ''; kEl.textContent = '';
        return;
      }
      const s = STUDIES[i];
      nEl.textContent = `${pad(i + 1)} / ${pad(STUDIES.length)} · ${s.index} · ${s.year}`;
      tEl.textContent = s.title; mEl.textContent = s.presetTitle; kEl.textContent = tally(s);
    };

    // 3 the engine, near the section: three.js, the covers, then a WebGL probe; on only when switching moves nothing
    const anchorShift = (change: () => void) => {   // run a layout change, keeping what is in view where it was
      const anchor = document.elementFromPoint(window.innerWidth / 2, window.innerHeight * 0.6);
      const before = anchor?.getBoundingClientRect().top ?? 0;
      change();
      const after = anchor?.getBoundingClientRect().top ?? before;   // scroll anchoring may already have kept it
      if (Math.abs(after - before) > 0.5) window.scrollTo({ top: window.scrollY + after - before, behavior: 'instant' });
    };
    const tryOn = () => {
      if (!helix || dead) return true;
      if (sec.classList.contains('is-live')) { helix.go(); writeFlag(true); return true; }   // reserved before paint
      const r = sec.getBoundingClientRect(), vh = window.innerHeight;
      if (r.top < vh && r.bottom > 0) return false;           // in view: wait until it is not
      if (r.bottom <= 0) anchorShift(() => sec.classList.add('is-live'));   // above: keep the view where it is
      else sec.classList.add('is-live');                                     // below: nothing in view moves
      helix.go();
      writeFlag(true);
      return true;
    };
    const boot = async () => {
      const [THREE, masters] = await Promise.all([import('three'), coverMasters()]);
      if (dead) return;
      const byId = new Map(Array.from(document.querySelectorAll<HTMLElement>('[data-hx-slot]')).map((el) => [el.dataset.hxSlot, el]));
      const pockets = STUDIES.map((s) => byId.get(s.id) ?? null);
      const list = pockets.find(Boolean)?.closest('ol, ul, .st-plist') ?? null;
      helix = startHelix({
        THREE, run, pin, stage, cells: Array.from(cellsEl.children) as HTMLElement[], covers: masters,
        pale: STUDIES.map((s) => s.preset === 'quantization'), pockets, fliers, flierW: FLIER_W,
        watch: list ? [run, list] : [run], label: LABEL, onFront: setNow,
      });
      if (!helix) {                                           // no WebGL: the painted grid is the section
        writeFlag(false);
        if (sec.classList.contains('is-live')) anchorShift(() => { sec.classList.remove('is-live'); sec.style.removeProperty('--hx-run'); });
        return;
      }
      sec.style.setProperty('--hx-run', runScreens().toFixed(3));
      if (!tryOn()) {
        const wait = () => { cancelAnimationFrame(retry); retry = requestAnimationFrame(() => { if (tryOn()) ac.abort(); }); };
        window.addEventListener('scroll', wait, { passive: true, signal: ac.signal });
        window.addEventListener('resize', wait, { passive: true, signal: ac.signal });
      }
    };
    const near = new IntersectionObserver((es) => {
      if (!es.some((e) => e.isIntersecting)) return;
      near.disconnect();
      boot().catch(() => {                                    // three.js or the covers failed: the grid is the section
        if (dead) return;
        writeFlag(false);
        helix?.destroy(); helix = null;
        if (sec.classList.contains('is-live')) anchorShift(() => { sec.classList.remove('is-live'); sec.style.removeProperty('--hx-run'); });
      });
    }, { rootMargin: '200% 0px 200% 0px' });
    near.observe(sec);

    return () => {
      dead = true;
      near.disconnect(); ac.abort(); cancelAnimationFrame(retry);
      helix?.destroy(); helix = null;
      sec.classList.remove('is-live');
      sec.style.removeProperty('--hx-run');
    };
  }, []);

  const first = STUDIES[0];
  return <section ref={secRef} className="st-helix st-section" data-element="I8-A8a" aria-labelledby="st-helix-h"
    style={{ '--hx-n': STUDIES.length } as CSSProperties}>
    <div ref={runRef} className="st-hx-run">
      <div ref={pinRef} className="st-hx-pin">
        <div ref={stageRef} className="st-hx-stage" />
        <div ref={cellsRef} className="st-hx-cells" aria-hidden="true">{STUDIES.map((s) => <span key={s.id} />)}</div>
        <div className="st-wrap st-hx-copy">
          <div className="st-hx-head">
            <h2 id="st-helix-h">The twelve studies</h2>
            <p className="st-hx-lede">The four papers behind each cached preset, one cover each.</p>
          </div>
          <div ref={nowRef} className="st-hx-now" aria-hidden="true">
            <p className="st-hx-n">{`01 / ${pad(STUDIES.length)} · ${first.index} · ${first.year}`}</p>
            <p className="st-hx-title">{first.title}</p>
            <p className="st-hx-meta">{first.presetTitle}</p>
            <p className="st-hx-tally">{tally(first)}</p>
          </div>
          <Link className="st-hx-all" href="/studies">See all twelve in formations<span className="st-hx-arrow" aria-hidden="true">→</span></Link>
        </div>
      </div>
    </div>
    <div ref={flyRef} className="st-hx-fly" aria-hidden="true">
      {STUDIES.map((s) => <canvas key={s.id} data-preset={s.preset} width={FLIGHT_W} height={Math.round(FLIGHT_W * 4 / 3)} />)}
    </div>
    <ol ref={gridRef} className="st-wrap st-hx-grid">
      {STUDIES.map((s, i) => <li key={s.id} className="st-hx-item" data-preset={s.preset}>
        <span className="st-hx-tile" aria-hidden="true"><span className="st-hx-tile-meta">{s.index} · {s.year}</span><span className="st-hx-tile-t">{s.short}</span></span>
        <canvas className="st-hx-art" data-i={i} width={300} height={400} aria-hidden="true" />
        <span className="st-hx-sr">{coverLabel(s)}</span>
      </li>)}
    </ol>
  </section>;
}
