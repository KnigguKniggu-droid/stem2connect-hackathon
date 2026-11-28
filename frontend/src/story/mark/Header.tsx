'use client';

import Link from 'next/link';
import { useEffect, useRef, useState } from 'react';
import { createMark, type MarkHandle } from './vendor/pixel-mark.js';
import './vendor/glass.css';
import './vendor/pixel-mark.css';
import './header.css';

// I5-G28 (William's own earlier work, after eduardbodak.com): the pixel mark re-forms through the workbench's four stance
// marks, in the order the matrix legend lists them: ▲ supports, ▼ refutes, ◆ limitation, ● context
// (src/workbench/model.ts STANCE_META). Every glyph fills rows 0 and 6, so each change takes the template's 3,818 ms.
// The template's title intro is not used: its words pop in from scale 0 and it locks scroll (see vendor/pixel-mark.js).
const GLYPHS = [
  '...#.../..###../..###../.#####./.#####./#######/#######', // ▲ supports
  '#######/#######/.#####./.#####./..###../..###../...#...', // ▼ refutes
  '...#.../..###../.#####./#######/.#####./..###../...#...', // ◆ limitation
  '..###../.#####./#######/#######/#######/.#####./..###..', // ● context
].join('|');

const LABEL = 'Stance marks used in the workbench: supports, refutes, limitation, context';

export function Header() {
  const markRef = useRef<HTMLSpanElement>(null);
  const foldRef = useRef<HTMLSpanElement>(null);
  const handle = useRef<MarkHandle | null>(null);
  // The server can't know the visitor's motion setting: it renders the still glyph (CSS mask) and a Pause button,
  // and the client corrects to a plain still mark under reduced motion. Both paint the same ▲.
  const [motion, setMotion] = useState(true);
  const [paused, setPaused] = useState(false);

  useEffect(() => {
    const mq = window.matchMedia('(prefers-reduced-motion: reduce)');
    const apply = () => setMotion(!mq.matches);
    apply();
    mq.addEventListener('change', apply);
    return () => mq.removeEventListener('change', apply);
  }, []);

  useEffect(() => {
    const el = markRef.current;
    if (!motion || !el) return;
    const q = new URLSearchParams(window.location.search);
    const frozen = q.has('mt') ? Number(q.get('mt')) : undefined; // template parity: ?mt=2100 holds that frame
    const mark = createMark(el, { sentinel: foldRef.current, frozenAt: frozen });
    handle.current = mark;
    return () => { mark.destroy(); handle.current = null; };
  }, [motion]);

  useEffect(() => { handle.current?.setPaused(paused); }, [paused, motion]);

  const glyph = <span ref={markRef} className="pixel-icon" aria-hidden="true" data-pixel-pattern={GLYPHS} />;

  return <>
    {/* "Above the fold" for the mark: the top half of the first screen. The header is sticky, so the mark itself never
        leaves the screen; this sentinel does, and the mark comes to rest on a whole glyph when it goes. */}
    <span ref={foldRef} className="st-mark-fold" aria-hidden="true" />
    <header className="st-mark" data-element="header">
      <div className="st-mark__bar glass">
        <div className="st-mark__lockup">
          {motion
            ? <button type="button" className="st-mark__glyph" data-element="I5-G28" aria-pressed={paused}
                title="Pause the stance mark" onClick={() => setPaused((p) => !p)}>
                {glyph}<span className="st-mark__sr">Pause the stance mark. {LABEL}.</span>
              </button>
            : <span className="st-mark__glyph" data-element="I5-G28">{glyph}<span className="st-mark__sr">{LABEL}.</span></span>}
          <Link href="/" className="st-mark__word">
            <span className="st-mark__name">STEM2Connect</span> <span className="st-mark__event">AI Hackathon</span>
          </Link>
        </div>
        <Link href="/workbench" className="st-cta st-mark__cta">
          <span className="st-mark__cta-long">Open the workbench</span>
          <span className="st-mark__cta-short" aria-hidden="true">Workbench</span>
        </Link>
      </div>
    </header>
  </>;
}
