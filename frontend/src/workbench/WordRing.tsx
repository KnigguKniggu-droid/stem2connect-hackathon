'use client';

import { useEffect, useId, useRef, useState } from 'react';
import { createWordRing } from '@/story/mark/vendor/word-ring.js';
import './wordring.css';

// I5-C7 (William's own earlier work, after olhalazarieva.com), as the one live-search wait in the workbench centre pane.
// Not a page loader: it shows only while a live search runs (minutes), has no progress number (the server reports
// none) and no self-hide. The vendor code lives with the other replica ports in src/story/mark/vendor/.
// Words, both ≤ 25 characters, from the repo: the five adapters in backend/fetcher.py, and the QuestionPanel stages.
const OUTER = 'Checking five sources';
const INNER = 'search · read · compare';

function clock(total: number) {
  const s = Math.max(0, Math.floor(total));
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), sec = String(s % 60).padStart(2, '0');
  return h ? `${h}:${String(m).padStart(2, '0')}:${sec}` : `${m}:${sec}`;
}

/** elapsedSeconds: shown as given. startedAt (ms since epoch, e.g. Workbench's busy.started): the ring ticks it itself. */
export function WordRing({ elapsedSeconds, startedAt }: { elapsedSeconds?: number; startedAt?: number }) {
  const stage = useRef<HTMLDivElement>(null);
  const uid = useId().replace(/:/g, '');
  const [live, setLive] = useState(false);
  const [ticked, setTicked] = useState<number>();

  useEffect(() => {
    const host = stage.current;
    if (!host || window.matchMedia('(prefers-reduced-motion: reduce)').matches) return; // the poster is the still ring
    const css = getComputedStyle(host);
    const token = (name: string, fallback: string) => css.getPropertyValue(name).trim() || fallback;
    const ring = createWordRing(host, { outer: OUTER, inner: INNER, outerColor: token('--ink', css.color), innerColor: token('--ink-2', css.color) });
    let on = true;
    void ring.ready.then((ok) => { if (on && ok) setLive(true); });
    return () => { on = false; ring.destroy(); setLive(false); };
  }, []);

  useEffect(() => {
    if (elapsedSeconds != null || startedAt == null) return;
    const tick = () => setTicked((Date.now() - startedAt) / 1000);
    tick();
    const id = window.setInterval(tick, 1000);
    return () => window.clearInterval(id);
  }, [elapsedSeconds, startedAt]);

  const seconds = elapsedSeconds ?? ticked;

  return <div className="wordring" data-element="I5-C7">
    <div ref={stage} className={`wordring__stage${live ? ' is-live' : ''}`} aria-hidden="true">
      {/* Poster: the ring at rest, drawn flat. First paint, reduced motion and no WebGL all show this. */}
      <svg className="wordring__poster" viewBox="0 0 280 160" focusable="false">
        <defs>
          <path id={`${uid}-o`} d="M 26 66 A 114 30 0 0 0 254 66" />
          <path id={`${uid}-i`} d="M 34 94 A 106 24 0 0 0 246 94" />
        </defs>
        {/* the template's rest roll (tilt −0.6 + wobble 0.4 rad), seen from its camera */}
        <g transform="rotate(-10 140 80)">
          <path className="wordring__rim" d="M 26 66 A 114 30 0 0 1 254 66" />
          <path className="wordring__rim" d="M 34 94 A 106 24 0 0 1 246 94" />
          <text className="wordring__p-outer"><textPath href={`#${uid}-o`} startOffset="50%" textAnchor="middle">{OUTER}</textPath></text>
          <text className="wordring__p-inner"><textPath href={`#${uid}-i`} startOffset="50%" textAnchor="middle">{INNER}</textPath></text>
        </g>
      </svg>
    </div>
    <p className="wordring__sr">{OUTER}: search, read, compare.</p>
    <p className="wordring__note">Live search can take several minutes.</p>
    {seconds != null && <p className="wordring__time"><span className="wordring__num">{clock(seconds)}</span> elapsed</p>}
  </div>;
}
