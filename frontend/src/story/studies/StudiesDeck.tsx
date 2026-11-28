'use client';

import Link from 'next/link';
import { useLayoutEffect, useRef } from 'react';
import { STUDIES, type Study } from '@/story/data/studies';
import { COVER_RATIO, coverFonts, coverImage, coverLabel, drawCover } from '@/story/data/cover';
import { formations, rnd, type Formations } from './vendor/card-motion.js';
import './vendor/card-motion.css';

// I4-V2 (William's own earlier work "formations", after premotio.com): one deck of the twelve study covers,
// re-formed into seven layouts by the list beside it. The list is the real control: scrolling through the sticky stage
// walks it (each formation gets 70svh), a row click or the arrow keys pick one. A change is FLIP between poses,
// 900 ms power3.inOut, 18 ms apart; the deck rests once formed and never moves on its own.
// Server render = the engine's first frame (the stack pile, same boxes and transforms), so turning the engine on is
// transform-only and the tall scroll height lands below the fold (CLS 0). Phone (≤ 640 px): grid and list only, no
// engine. Reduced motion: the engine snaps (no travel). No script: a plain grid of the covers' faces (studies.css).

const FORMS = [['stack', 'Stack'], ['fan', 'Fan'], ['grid', 'Grid'], ['line', 'Line'], ['arc', 'Arc'], ['spiral', 'Spiral'], ['scatter', 'Scatter']] as const;
const SAID: Record<string, string> = {
  stack: 'in one pile', fan: 'fanned like a hand of cards', grid: 'in a grid, all twelve at once', line: 'in one overlapping line',
  arc: 'hung along a line', spiral: 'wound into a spiral', scatter: 'scattered across the table',
};
const ASPECT = 1 / COVER_RATIO; // width / height
const N = STUDIES.length;
// the template's stack pose for card i (LAYOUTS.stack, seed 7), as a share of the card's own box so the server can
// write it without knowing the stage: x ±5% of the width, y ±2.5% of the height, ±4°; card 0 (RULER) on top
const stackPose = (i: number): React.CSSProperties => ({
  transform: `translate3d(${((rnd(i, 1, 7) - 0.5) * 10).toFixed(3)}%,${((rnd(i, 2, 7) - 0.5) * 5).toFixed(3)}%,0) rotate(${((rnd(i, 3, 7) - 0.5) * 8).toFixed(2)}deg)`,
  zIndex: N - i,
});

function Face({ s }: { s: Study }) {
  return <span className="sd-face" aria-hidden="true">
    <span className="sd-face-meta">{s.index} · {s.year}</span>
    <span className="sd-face-title">{s.short}</span>
    <span className="sd-face-preset">{s.presetTitle}</span>
  </span>;
}

// the hash target of a cold load, while the first mount of this document is deciding (see the layout effect)
let coldHash: string | null | undefined;

function hashTarget(hash: string) {
  if (hash.length <= 1) return null;
  try {
    return document.getElementById(decodeURIComponent(hash.slice(1)));
  } catch {
    return null;
  }
}

export function StudiesDeck() {
  const ref = useRef<HTMLElement>(null);

  // a layout effect: the deck is tall (and in its formation) inside the commit, which matters on Back, where React holds
  // passive effects until the page has risen and the browser restores scroll at the commit
  useLayoutEffect(() => {
    const root = ref.current;
    if (!root) return;
    const ac = new AbortController(), { signal } = ac;
    const phoneQ = matchMedia('(max-width: 640px)');
    const cards = [...root.querySelectorAll<HTMLLIElement>('.cm-f-card')];
    const rows = [...root.querySelectorAll<HTMLButtonElement>('.cm-f-row[data-form]')];
    let engine: Formations | null = null;

    // ---- the covers: drawn once the faces are loaded, at the largest size a card reaches, figures included ----
    let drawnAt = 0;
    const draw = async () => {
      const css = Math.max(...cards.map((c) => c.offsetWidth));
      const w = Math.round(Math.min(720, Math.max(240, css * Math.min(2, devicePixelRatio || 1))));
      if (w <= drawnAt * 1.2) return;
      drawnAt = w;
      await coverFonts();
      if (signal.aborted || w !== drawnAt) return;
      // wait for the figure redraws briefly, so a cover isn't drawn twice in the first second
      const imgs = STUDIES.map((s) => (s.figure ? coverImage(s.figure.src) : Promise.resolve(null)));
      const late = await Promise.race([Promise.all(imgs).then(() => false), new Promise<boolean>((r) => setTimeout(() => r(true), 1200))]);
      if (signal.aborted || w !== drawnAt) return;
      cards.forEach((card, i) => {
        const cv = card.querySelector('canvas'), ctx = cv?.getContext('2d'), s = STUDIES[i];
        if (!cv || !ctx) return;
        const paint = (img: HTMLImageElement | null) => {
          if (signal.aborted || w !== drawnAt) return;
          cv.width = w; cv.height = Math.round(w * COVER_RATIO); drawCover(ctx, s, w, img); card.dataset.drawn = '';
        };
        if (!s.figure) paint(null);
        else if (!late) void imgs[i].then(paint);
        else { paint(null); void imgs[i].then((img) => { if (img) paint(img); }); }
      });
    };

    // ---- the engine: on from 641 px up, off (and fully restored) on phones ----
    const phoneRows = () => rows.forEach((b) => {
      const on = b.dataset.form === 'grid'; b.setAttribute('aria-checked', String(on)); b.tabIndex = on ? 0 : -1;
    });
    const mode = () => {
      engine?.destroy(); engine = null;
      if (phoneQ.matches) phoneRows();
      else engine = formations(root, {
        scroll: true, aspect: ASPECT, start: 'stack', signal, label: 'Arrange the deck',
        describe: (name, n) => `${n} covers ${SAID[name] ?? name}`,
      });
      void draw();
    };
    // A cold load of /studies#sd-list: the browser has already scrolled the hash target to the top of the short,
    // server-rendered page, and the engine's scroll height then pushes it down by the deck's runway. A hash target that
    // sits where the browser put it (its scroll-margin from the top) at the first mount is put back there once the deck
    // is tall; anything else (a restored scroll, a reader who has scrolled on, a later client mount) is left alone.
    // Decided once per document load, so a second mount in the same commit (Strict Mode) keeps the decision.
    if (coldHash === undefined) {
      const el = hashTarget(location.hash);
      const at = !!el && !!(root.compareDocumentPosition(el) & Node.DOCUMENT_POSITION_FOLLOWING)
        && Math.abs(el.getBoundingClientRect().top - (parseFloat(getComputedStyle(el).scrollMarginTop) || 0)) < 4;
      coldHash = at ? location.hash : null;
      requestAnimationFrame(() => { coldHash = null; });
    }
    mode();
    const hashEl = coldHash && coldHash === location.hash ? hashTarget(coldHash) : null;
    hashEl?.scrollIntoView({ block: 'start', inline: 'nearest', behavior: 'instant' });
    phoneQ.addEventListener('change', mode, { signal });
    addEventListener('pr:restored', () => engine?.snap(), { signal }); // page-rise restored the scroll: no travel

    return () => { ac.abort(); engine?.destroy(); engine = null; };
  }, []);

  return <section ref={ref} className="cm-f sd-deck" data-element="I4-V2" aria-labelledby="sd-deck-h">
    <div className="cm-f-stage">
      <div className="cm-f-list">
        <h2 id="sd-deck-h" className="sd-deck-h sd-label">Arrange the deck</h2>
        <div className="sd-forms" role="radiogroup" aria-labelledby="sd-deck-h">
          {FORMS.map(([id, label], i) => <button key={id} type="button" className="cm-f-row" data-form={id} role="radio"
            aria-checked={i === 0} tabIndex={i === 0 ? 0 : -1} aria-label={label}>
            <span className="cm-f-arrow" aria-hidden="true">→</span>
            <span className="cm-f-word">{[...label].map((ch, j) => <span key={j} className="cm-f-ch" aria-hidden="true">{ch}</span>)}</span>
          </button>)}
        </div>
        {/* a router link, not a bare hash: a bare hash entry has no router state and Back from the workbench can't restore it */}
        <Link className="sd-to-list" href="#sd-list">List<span aria-hidden="true">↓</span></Link>
        <p className="cm-f-status sd-label" role="status" />
      </div>
      <div className="cm-f-scene">
        <ul className="cm-f-deck" aria-label="The twelve study covers">
          {STUDIES.map((s, i) => <li key={s.id} className="cm-f-card sd-card" data-preset={s.preset} style={stackPose(i)}>
            <Face s={s} />
            <canvas role="img" aria-label={coverLabel(s)} width={4} height={3} />
          </li>)}
        </ul>
      </div>
    </div>
  </section>;
}
