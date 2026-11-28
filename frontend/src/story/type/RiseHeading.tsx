'use client';

import { useEffect, useRef } from 'react';
import { riseType } from './type-rise.js';
import './type.css';

// type-rise (William's own earlier work, vendor copy in ./type-rise.js): a section head whose letters rise half their height out
// of a 1.4x stretch, grey to ink, 25 ms apart, played as the section enters. The section measures the
// scroll window, so the short heading block is the only thing split and hidden. Reduced motion: never split, the heading is
// simply set (the rest frame). Use at most one per view.
type Props = {
  children: string;
  id?: string;
  as?: 'h2' | 'h3';
  /** One short line (two at most) under the head; its lines rise out of a mask after the letters. */
  lede?: string;
  className?: string;
};

export function RiseHeading({ children, id, as: Tag = 'h2', lede, className }: Props) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const root = ref.current;
    if (!root || typeof ResizeObserver !== 'function' || matchMedia('(prefers-reduced-motion: reduce)').matches) return;
    const rise = riseType(root, { intro: false, scroll: 'enter', settle: 'calm', box: root.closest('section') ?? root });
    void rise.ready.catch(() => rise.destroy());
    return () => rise.destroy();
  }, []);
  return <div ref={ref} className={className ? `st-rise ${className}` : 'st-rise'} data-element="type-rise">
    <Tag id={id} className="st-rise-h" data-rise="heading">{children}</Tag>
    {lede ? <p className="st-rise-lede" data-rise="text">{lede}</p> : null}
  </div>;
}
