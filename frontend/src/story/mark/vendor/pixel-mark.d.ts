// Types for the vendor I5-G28 port (pixel-mark.js). allowJs is off, so this file is what TypeScript reads.
export interface MarkOptions {
  slots: number; ellipse: number; bound: { x: number; y: number };
  scale: [number, number]; stretchX: [number, number]; stretchY: [number, number];
  clear: number; tries: number; move: number; moveEase: [number, number, number, number];
  scaleDelay: number; scaleDur: number; rowStagger: number; hold: number; extraGap: number;
  empty: number; colourStep: number; seed: number;
}
export declare const OPTIONS: { mark: MarkOptions };

export interface MarkHandle {
  /** one full cycle through every glyph, in ms */
  readonly loop: number;
  readonly cells: number;
  readonly glyphs: number;
  seek(ms: number): void;
  setPaused(paused: boolean): void;
  /** cancels the clock, disconnects the observer, removes the cells; safe to call twice */
  destroy(): void;
}

export declare function createMark(
  el: HTMLElement,
  opts?: { sentinel?: Element | null; frozenAt?: number; mark?: Partial<MarkOptions> },
): MarkHandle;
