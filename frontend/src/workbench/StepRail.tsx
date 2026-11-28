'use client';

import { useLayoutEffect, useRef } from 'react';
import { reducedMotion, spring, type Spring } from './motion';
import { VIEWS, type View } from './views';

// The step rail in the top bar (after the story hero's chapter rail, fly.css .fly-rail): a numeral and a name per
// step. The current step is marked by shape and text, never colour alone: its numeral sits in a filled tile, its name
// takes weight, aria-current="step", and a 2 px bar under it slides to the new step on a critically damped spring
// (gesture-physics, damping 1, response 0.22 s: settled inside 250 ms). In side by side the bar spans Evidence and Plan. Reduced motion: it
// moves at once. Steps that have nothing to show yet are aria-disabled (still focusable, with a reason).
export function StepRail({ view, enabled, spanBoth, onStep }: {
  view: View; enabled: Record<View, boolean>; spanBoth: boolean; onStep: (view: View, keyboard: boolean) => void;
}) {
  const list = useRef<HTMLOListElement>(null);
  const bar = useRef<HTMLElement>(null);
  const motion = useRef<{ x: Spring; w: Spring } | undefined>(undefined);
  const placed = useRef(false);

  useLayoutEffect(() => {
    const host = list.current, marker = bar.current;
    if (!host || !marker) return;
    let x = 0, w = 0;
    const paint = () => { marker.style.transform = `translateX(${x.toFixed(2)}px) scaleX(${(w / 100).toFixed(4)})`; };
    motion.current ??= {
      x: spring({ response: 0.22, onUpdate: (v) => { x = v; paint(); } }),
      w: spring({ response: 0.22, onUpdate: (v) => { w = v; paint(); } }),
    };
    const springs = motion.current;
    const measure = () => {
      const buttons = host.querySelectorAll<HTMLElement>(':scope > li > button');
      const i = VIEWS.findIndex((v) => v.id === view);
      const [a, b] = spanBoth && (view === 'matrix' || view === 'plan') ? [buttons[1], buttons[2]] : [buttons[i], buttons[i]];
      if (!a || !b || !a.offsetWidth) return undefined;
      return { left: a.offsetLeft + 6, width: b.offsetLeft + b.offsetWidth - a.offsetLeft - 12 };
    };
    const place = (animate: boolean) => {
      const m = measure();
      if (!m) return;
      if (!animate || !placed.current || reducedMotion()) { springs.x.set(m.left); springs.w.set(m.width); }
      else { springs.x.to(m.left); springs.w.to(m.width); }
      placed.current = true;
      marker.style.opacity = '1';
    };
    place(true);
    const resize = new ResizeObserver(() => place(false));
    resize.observe(host);
    return () => resize.disconnect();
  }, [view, spanBoth]);

  useLayoutEffect(() => () => { motion.current?.x.stop(); motion.current?.w.stop(); }, []);

  return <nav className="wb-rail" aria-label="Workbench steps" data-element="step-rail">
    <ol ref={list}>{VIEWS.map((step) => {
      const current = step.id === view;
      const lit = current || (spanBoth && (view === 'matrix' || view === 'plan') && (step.id === 'matrix' || step.id === 'plan'));
      const off = !enabled[step.id];
      return <li key={step.id}>
        <button type="button" className={lit ? 'is-lit' : undefined} aria-current={current ? 'step' : undefined}
          aria-disabled={off || undefined} aria-describedby={off ? 'wb-rail-why' : undefined} aria-keyshortcuts={String(step.n)}
          onClick={(event) => { if (!off) onStep(step.id, event.detail === 0); }}>
          <span className="wb-rail-n num" aria-hidden="true">{step.n}</span>
          <span className="wb-rail-name">{step.rail}</span>
        </button>
      </li>;
    })}</ol>
    <i ref={bar} className="wb-rail-bar" aria-hidden="true" />
    <span id="wb-rail-why" className="sr-only">Opens after a search or a cached preset.</span>
  </nav>;
}
