// Types for the vendor type-rise.js (allowJs is false). Only what the story page imports.
export interface RiseOptions {
  intro?: boolean;
  scroll?: 'both' | 'leave' | 'enter' | 'none';
  enter?: [number, number];
  leave?: [number, number];
  settle?: 'spring' | 'calm';
  start?: unknown;
  /** The element whose rect drives enter/leave (port addition); defaults to the root. */
  box?: Element | null;
}
export interface Rise {
  readonly ready: Promise<void>;
  readonly total: number;
  readonly shown: number;
  play(): void;
  seek(at: number): void;
  destroy(): void;
}
export function riseType(root: HTMLElement, options?: RiseOptions): Rise;
