'use client';

// Control-register motion for the workbench (William's design rules, William's own earlier work `control`).
// Everything here answers a state change: a result arriving, a control toggled, a list re-ranked. Nothing runs on idle,
// every loop is cancelled on unmount, and reduced motion lands on the final value at once.
import { useEffect, useLayoutEffect, useRef, useState, type RefObject } from 'react';

export const reducedMotion = () => typeof window !== 'undefined' && window.matchMedia('(prefers-reduced-motion: reduce)').matches;

// motion.js control.bezier.entrance.productive, (0, 0, .38, .9), close enough to an ease-out cubic for a count.
const easeOut = (t: number) => 1 - Math.pow(1 - t, 3);

/** A KPI numeral that counts from its previous value (0 on mount) to the new one in `ms`. Integers only. */
export function useTicker(value: number, ms = 240) {
  const [shown, setShown] = useState(() => (reducedMotion() ? value : 0));
  const current = useRef(shown);
  useEffect(() => {
    const from = current.current;
    if (from === value) return;
    if (reducedMotion()) { current.current = value; setShown(value); return; }
    const start = performance.now();
    let frame = 0;
    const step = (now: number) => {
      const t = Math.min(1, (now - start) / ms);
      const next = Math.round(from + (value - from) * easeOut(t));
      current.current = next;
      setShown(next);
      if (t < 1) frame = requestAnimationFrame(step);
    };
    frame = requestAnimationFrame(step);
    return () => cancelAnimationFrame(frame);
  }, [value, ms]);
  return shown;
}

/** FLIP: when `order` changes, items matched by `[data-flip]` slide from their old place to the new one (220 ms). */
export function useFlip(root: RefObject<HTMLElement | null>, order: string) {
  const tops = useRef(new Map<string, number>());
  const last = useRef(order);
  useLayoutEffect(() => {
    const host = root.current;
    if (!host) return;
    const items = Array.from(host.querySelectorAll<HTMLElement>('[data-flip]'));
    if (last.current !== order && !reducedMotion()) {
      for (const el of items) {
        const before = tops.current.get(el.dataset.flip ?? '');
        const dy = before == null ? 0 : before - el.offsetTop;
        if (dy) el.animate([{ transform: `translateY(${dy}px)` }, { transform: 'none' }], { duration: 220, easing: 'cubic-bezier(.2, 0, .38, .9)' });
      }
    }
    last.current = order;
    tops.current = new Map(items.map((el) => [el.dataset.flip ?? '', el.offsetTop]));
  }, [root, order]);
}

/** True for `ms` after `id` first appears (a new result), so a view can assemble once and never replay on re-render. */
export function useArrival(id: string | undefined, ms: number) {
  const [arriving, setArriving] = useState<string>();
  const seen = useRef<string | undefined>(undefined);
  useLayoutEffect(() => {
    if (!id) return;
    if (seen.current !== id) { seen.current = id; setArriving(id); }
    const timer = window.setTimeout(() => setArriving(undefined), ms);
    return () => window.clearTimeout(timer);
  }, [id, ms]);
  return Boolean(id) && arriving === id;
}

// Spring with Apple's designer parameters, after Emil Kowalski's apple-design notes (MIT, github.com/emilkowalski/skills): damping
// ratio + response (seconds to reach the target), interruptible (a new target keeps the current value and velocity).
// The workbench uses it at dampingRatio 1 only (no overshoot) and only on controls: the step rail's marker.
export type Spring = { to: (target: number) => Spring; set: (value: number) => Spring; stop: () => Spring; readonly value: number };
export function spring({ value = 0, dampingRatio = 1, response = 0.32, onUpdate }: {
  value?: number; dampingRatio?: number; response?: number; onUpdate: (x: number) => void;
}): Spring {
  const k = (2 * Math.PI / response) ** 2, c = 4 * Math.PI * dampingRatio / response;
  let x = value, v = 0, target = value, raf = 0, last = 0;
  const step = (t: number) => {
    const dt = Math.min(0.064, last ? (t - last) / 1000 : 1 / 60); last = t;
    for (let i = 0, n = Math.ceil(dt / 0.004), h = dt / n; i < n; i += 1) { v += (-k * (x - target) - c * v) * h; x += v * h; }
    if (Math.abs(x - target) < 0.05 && Math.abs(v) < 0.05) { x = target; v = 0; raf = 0; last = 0; onUpdate(x); return; }
    onUpdate(x);
    raf = requestAnimationFrame(step);
  };
  const api: Spring = {
    to(next) { target = next; if (!raf) raf = requestAnimationFrame(step); return api; },
    set(next) { cancelAnimationFrame(raf); raf = 0; last = 0; x = target = next; v = 0; onUpdate(x); return api; },
    stop() { cancelAnimationFrame(raf); raf = 0; last = 0; return api; },
    get value() { return x; },
  };
  return api;
}

/** A view that has just been switched to fades in with an 8 px rise (220 ms, ease-out); opacity only under reduced
 *  motion. Web Animations, so a second switch mid-way simply replaces it. Keyboard-initiated switches skip it. */
export function enterView(el: HTMLElement | null) {
  if (!el) return;
  el.getAnimations().forEach((a) => a.cancel());
  const still = reducedMotion();
  el.animate(still ? [{ opacity: 0 }, { opacity: 1 }] : [{ opacity: 0, transform: 'translateY(8px)' }, { opacity: 1, transform: 'none' }],
    { duration: still ? 150 : 220, easing: 'cubic-bezier(.23, 1, .32, 1)' });
}
