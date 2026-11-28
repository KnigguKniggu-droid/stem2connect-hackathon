'use client';

import { usePathname } from 'next/navigation';
import { ViewTransition, useEffect, useLayoutEffect, useRef } from 'react';
import './page-rise.css';

// page-rise (William's own earlier work, after Studio Loop E12): on a page change the new page rises over the old
// one, which dims to 30%, in one 1 s move (cubic-bezier(.1,.9,.2,1)); the header holds still on top.
//
// Three ways a page changes here, one picture (keyframes in page-rise.css):
// 1. Link / router.push: React's <ViewTransition>, which Next 16 runs for App Router navigations. The boundary is
//    keyed on the pathname, so a page change is an exit (old page, class pr-dim) and an enter (new page, pr-rise).
//    Search-only and hash-only changes keep the key and never animate; update/share are "none", so no state change
//    inside a page (workbench runs, drawers) ever starts a transition.
// 2. Back / Forward: React deliberately renders a popstate synchronously (it adds SyncLane so the browser can restore
//    scroll), and a sync render is never view-transition eligible. So a traversal that changes the page is intercepted
//    with the Navigation API (scroll restoration deferred), Next's popstate is held and replayed in the next task,
//    where React runs it as an ordinary transition: the same exit/enter as 1. Scroll is restored at the commit.
//    Without the Navigation API or view transitions, Back is left to Next untouched (no animation).
// 3. Full page loads between our own pages (the workbench brand link is a plain <a href="/">): cross-document view
//    transitions, typed pr-doc, in CSS alone.
// The header holds only when both pages carry the story header (.st-mark on / and /studies): page-rise.css names it
// while <html data-pr-hold> is set, which is set here at the click or the popstate, before the old page is captured.
// Into or out of the workbench (its own .topbar), the whole sheet dims or rises, header included.

const HOLD = new Set(['/', '/studies']);
const internal = (a: HTMLAnchorElement) => {
  if (a.target && a.target !== '_self') return null;
  if (a.hasAttribute('download')) return null;
  const href = a.getAttribute('href');
  if (!href || href.startsWith('#')) return null;
  let url: URL;
  try { url = new URL(a.href, location.href); } catch { return null; }
  return url.origin === location.origin ? url : null;
};
const vtAnimations = () => document.documentElement.getAnimations({ subtree: true })
  .filter((a) => (a.effect as KeyframeEffect | null)?.pseudoElement?.startsWith('::view-transition'));

// the slice of the Navigation API used here (lib.dom may not carry it yet)
type NavEvent = Event & {
  navigationType: string; canIntercept: boolean; hashChange: boolean; destination: { url: string; key: string }; signal: AbortSignal;
  intercept(o: { handler: () => Promise<void>; scroll?: 'manual' | 'after-transition' }): void; scroll(): void;
};
type Nav = { currentEntry: { key: string } | null; addEventListener(t: 'navigate', l: (e: NavEvent) => void, o?: AddEventListenerOptions): void };
type Traverse = { to: string; event: NavEvent; done: () => void };
// Tell scroll-driven engines that the page jumped to a restored position (so they can snap, not travel).
const restored = () => dispatchEvent(new Event('pr:restored'));
const pinY = () => document.documentElement.style.setProperty('--pr-y', `${Math.round(scrollY)}px`);
// The new page is captured a frame after the commit, and the scroll can still move in between (scroll anchoring while
// a page's resize observers settle its height). Pseudo-element styles stay live, so --pr-y is pinned again on the first
// frame the transition exists: the capture's own scroll offset, while the sheet is still below the screen.
const pinAtCapture = () => {
  let n = 0;
  const tick = () => { if (vtAnimations().length) pinY(); else if (++n < 30) requestAnimationFrame(tick); };
  requestAnimationFrame(tick);
};

export function PageRise({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const current = useRef(pathname);
  const pushed = useRef(false); // the last change came from a click (focus goes to the new <h1>), not Back/Forward
  const waiters = useRef<{ to: string; resolve: () => void }[]>([]);
  // Back/Forward: where that entry was left (our own record; the browser's restore runs at the commit, before the new
  // page's passive effects, and React defers those until the rise has finished, so an engine that reserves its scroll
  // height in useEffect isn't tall yet). Corrected once, after the rise, if the page grew.
  const restore = useRef<{ to: string; want: number | undefined } | null>(null);

  // Inside React's commit (after Next has scrolled a pushed page to the top): pin --pr-y, the scroll offset the new page
  // is captured at, so page-rise.css can clip the rising snapshot to the screen it will fill (a clean sheet edge,
  // not the whole long page sliding up). Then resolve "the new page is committed" for the Back engine.
  const laid = useRef(pathname);
  useLayoutEffect(() => {
    if (laid.current !== pathname) { laid.current = pathname; pinY(); pinAtCapture(); }
    waiters.current = waiters.current.filter((w) => (w.to === pathname ? (w.resolve(), false) : true));
  }, [pathname]);

  useEffect(() => {
    const ac = new AbortController(), { signal } = ac, root = document.documentElement;
    const flag = (to: string) => {
      if (to === current.current) return;
      if (HOLD.has(current.current) && HOLD.has(to)) root.dataset.prHold = ''; else delete root.dataset.prHold;
    };
    // capture phase: runs before next/link's own click handler, where the navigation starts
    document.addEventListener('click', (e) => {
      if (e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
      const a = (e.target as Element | null)?.closest?.('a[href]') as HTMLAnchorElement | null;
      const url = a && internal(a);
      if (!url || url.pathname === current.current) return;
      pushed.current = true; flag(url.pathname);
    }, { capture: true, signal });

    // ---- Back / Forward ----
    const nav = (window as unknown as { navigation?: Nav }).navigation;
    const canRise = !!nav && typeof document.startViewTransition === 'function';
    let pending: Traverse | null = null, replaying = false;
    const positions = new Map<string, number>();
    let sq = 0;
    if (canRise) addEventListener('scroll', () => {
      if (sq) return;
      sq = requestAnimationFrame(() => { sq = 0; const k = nav!.currentEntry?.key; if (k && !pending && !restore.current) positions.set(k, scrollY); });
    }, { passive: true, signal });
    const committed = (to: string, ms: number) => new Promise<void>((resolve) => {
      const t = setTimeout(resolve, ms);
      waiters.current.push({ to, resolve: () => { clearTimeout(t); resolve(); } });
    });
    if (canRise) nav!.addEventListener('navigate', (e) => {
      if (e.navigationType !== 'traverse' || !e.canIntercept || e.hashChange) return;
      const to = new URL(e.destination.url).pathname;
      if (to === current.current) return; // same page, other search: Next's own handling, no rise
      // A Back or Forward during a rise must release the previous snapshot immediately.
      // Otherwise the old transition can commit before the destination content and lose its scroll.
      for (const animation of vtAnimations()) animation.finish();
      let done!: () => void;
      const handled = new Promise<void>((r) => { done = r; });
      e.signal.addEventListener('abort', () => done(), { once: true });
      const k = nav!.currentEntry?.key; if (k) positions.set(k, scrollY); // the page being left
      pending?.done(); pending = { to, event: e, done };
      const r = restore.current = { to, want: positions.get(e.destination.key) };
      setTimeout(() => { if (restore.current === r) restore.current = null; }, 4000);
      e.intercept({ scroll: 'manual', handler: () => handled });
    }, { signal });

    addEventListener('popstate', (e) => {
      if (replaying) return;
      pushed.current = false; flag(location.pathname);
      const t = pending; pending = null;
      const scroll = () => { try { t?.event.scroll(); } catch { /* aborted, or restored already */ } };
      // not ours, or an entry the router can't restore (no router state: a bare #hash entry): Next handles it as usual
      if (!t || t.to !== location.pathname || !(e.state as { __NA?: boolean } | null)?.__NA) { scroll(); t?.done(); restore.current = null; return; }
      // Hold Next's handler and replay the same event in the next task. Out of the browser's own popstate dispatch,
      // React treats the traversal as an ordinary transition, so it runs the same <ViewTransition> exit/enter as a
      // push (one engine, one picture). The browser's scroll restoration was deferred by intercept() and runs once
      // the page it belongs to is committed, before the new page is captured.
      e.stopImmediatePropagation();
      const state = e.state;
      // (the traversal must settle here, at the commit: React's view transition waits on navigation.transition)
      // The scroll-driven sections reserve their tall heights in layout effects on a client remount (Hero, Tour,
      // StudyHelix), so the page is already its full height here: put the reader exactly where they left (our own
      // record), before the new page is captured, so the sheet rises onto that content and nothing moves after.
      committed(t.to, 2500).then(() => {
        scroll();
        const active = restore.current;
        const want = active?.to === t.to ? active.want : undefined;
        const max = document.documentElement.scrollHeight - innerHeight;
        if (want !== undefined && want <= max + 1 && Math.abs(scrollY - want) > 1) scrollTo({ top: want, behavior: 'instant' });
        pinY(); restored(); t.done();
      });
      setTimeout(() => {
        if (signal.aborted) { t.done(); return; }
        replaying = true;
        try { dispatchEvent(new PopStateEvent('popstate', { state })); } finally { replaying = false; }
      }, 0);
    }, { capture: true, signal });

    return () => { ac.abort(); cancelAnimationFrame(sq); pending?.done(); restore.current = null; delete root.dataset.prHold; };
  }, []);

  useEffect(() => {
    if (pathname === current.current) return;
    current.current = pathname;
    let live = true;
    const root = document.documentElement;
    // after the rise: drop the hold name and, after a click whose link went away with the old page, put focus on the
    // new page's <h1> (transitions.md Rules). Back/Forward keep the browser's focus and scroll.
    const settle = () => {
      if (!live) return;
      delete root.dataset.prHold; root.style.removeProperty('--pr-y');
      const r = restore.current;
      if (r?.to === pathname) {
        restore.current = null;
        if (r.want !== undefined && Math.abs(scrollY - r.want) > 4) { scrollTo({ top: r.want, behavior: 'instant' }); restored(); }
      }
      if (pushed.current && (document.activeElement === document.body || !document.activeElement)) {
        const h = document.querySelector<HTMLElement>('main h1');
        if (h) { if (!h.hasAttribute('tabindex')) h.setAttribute('tabindex', '-1'); h.focus({ preventScroll: true }); }
      }
      pushed.current = false;
    };
    const raf = requestAnimationFrame(() => {
      const running = vtAnimations();
      if (!running.length) settle();
      else Promise.allSettled(running.map((a) => a.finished)).then(settle);
    });
    return () => { live = false; cancelAnimationFrame(raf); };
  }, [pathname]);

  return <ViewTransition key={pathname} enter="pr-rise" exit="pr-dim" update="none" share="none" default="none">
    <div className="pr-view" data-element="page-rise">{children}</div>
  </ViewTransition>;
}
