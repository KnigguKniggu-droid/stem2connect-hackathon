'use client';

// "How it works" (element `ui-morph`, scroll mode): one shape morphs through seven of the workbench's real states.
// Built from William's own earlier work (vendored here: ui-morph.js, states.js, ui-morph.css). The engine touches
// `window` and `document` at module load, so it is imported inside the effect, after the fonts it measures with.
import { useEffect, useLayoutEffect, useRef, type CSSProperties } from 'react';
import type { UiMorph } from './ui-morph';
import { TOUR_COUNT, TOUR_LABEL, TOUR_STEPS, tourStates } from './tourData';
import bench from './bench-long-context.webp';
import './ui-morph.css';
import './tour.css';

const PER = 0.72;   // viewport heights of scroll per state (ui-morph `per`; the reserved height in ui-morph.css reads it)
// The engine has been ready in this document. Module state on purpose (StudyHelix does the same): it survives a client
// navigation and resets on a reload. On a client remount (Back from /workbench) the tall scroll height is reserved in a
// layout effect, inside the commit, because React runs the passive effect (and so the async engine) only after the
// page has risen, and the browser restores the old scroll offset at the commit: without the height it lands lower.
let tourLive = false;

export function Tour() {
  const host = useRef<HTMLDivElement>(null);

  useLayoutEffect(() => {
    if (tourLive && !matchMedia('(prefers-reduced-motion: reduce)').matches) host.current?.classList.add('st-um-hold');
  }, []);

  useEffect(() => {
    const el = host.current;
    if (!el || typeof IntersectionObserver !== 'function' || typeof ResizeObserver !== 'function') return;
    let dead = false;
    let api: UiMorph | undefined;
    (async () => {
      const [{ uiMorph }, states] = await Promise.all([import('./ui-morph.js'), tourStates()]);
      // the faces are measured at build: wait for both families, Plex Mono included (code, locator, hash)
      // and the workbench capture step 1 opens on, decoded, so the first frame is never an empty card
      const shot = new Image(); shot.src = bench.src;
      try { await Promise.all([document.fonts.load('13px "IBM Plex Mono"'), document.fonts.load('600 15px "IBM Plex Sans Variable"'), shot.decode().catch(() => undefined)]); await document.fonts.ready; }
      catch { /* measure with what is loaded */ }
      if (dead) return;
      try { api = uiMorph(el, { mode: 'scroll', states, fill: 0.88, fillNarrow: 0.96, readable: 1, zoomMax: 1.45, per: PER }); }
      catch (error) { el.classList.remove('um-on'); throw error; }
      el.dataset.ready = '1'; // only now hide the readable fallback and reserve the scroll height (Kartikeya, 2026-11-26)
      el.classList.remove('st-um-hold');   // the same height, now from the engine's own rule
      tourLive = !el.dataset.rm;
      if (new URLSearchParams(window.location.search).has('tourdebug')) (window as unknown as { __tour?: UiMorph }).__tour = api;
    })().catch(() => {
      if (dead) return;
      tourLive = false;
      el.classList.remove('st-um-hold');
      api?.destroy();
      el.classList.remove('um-on');
      delete el.dataset.rm;
      delete el.dataset.state;
      el.querySelector(':scope > .um-pin')?.remove();
      el.querySelector(':scope > .um-strip')?.remove();
    });
    return () => {
      dead = true;
      api?.destroy();
      delete el.dataset.ready;
      el.classList.remove('st-um-hold');
      const w = window as unknown as { __tour?: UiMorph };
      if (w.__tour === api) delete w.__tour;
    };
  }, []);

  return <section className="st-tour st-section" data-element="ui-morph" aria-labelledby="st-tour-h">
    <div className="st-wrap"><h2 id="st-tour-h">How it works</h2>
      {/* the faces show cached data after a search picture: say so (STORY.md facts list: never live-run rows) */}
      <p className="st-tour-note">Every value shown is from the cached Reading long context preset.</p></div>
    <div ref={host} className="um st-tour-um" data-mode="scroll" aria-label={TOUR_LABEL}
      style={{ '--um-n': TOUR_COUNT, '--um-per': PER } as CSSProperties}>
      <ol className="st-tour-fallback">{TOUR_STEPS.map((step, i) => <li key={i}>
        <span className="um-n">{String(i + 1).padStart(2, '0')} · {step.name}</span>
        <span className="um-ct"><span className="um-do">{step.do}</span> <span className="um-get">{step.get}</span></span></li>)}</ol>
    </div>
  </section>;
}
