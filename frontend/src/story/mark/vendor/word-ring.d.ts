// Types for the vendor I5-C7 port (word-ring.js). allowJs is off, so this file is what TypeScript reads.
export interface WordRingOptions {
  /** outer band, IBM Plex Sans 600, ≤ 25 characters */
  outer: string;
  /** inner band, IBM Plex Mono 400, ≤ 25 characters */
  inner: string;
  outerColor: string;
  innerColor: string;
  sans?: string;
  mono?: string;
}
export interface WordRingHandle {
  /** resolves true once the first WebGL frame is drawn; false without WebGL, on failure, or after destroy() */
  ready: Promise<boolean>;
  /** cancels the frame loop, disconnects observers, disposes GPU resources and removes the canvas; safe to call twice */
  destroy(): void;
}
export declare const OPT: {
  ring: { dist: number; fit: number; tilt: number; spinOuter: number; spinInner: number;
    wobble: { x: [number, number, number]; z: [number, number, number]; y: [number, number] };
    lift: { outer: number; inner: number } };
  type: { outerPx: number; innerPx: number; outerReps: number; innerReps: number; backAlpha: number };
};
export declare function hasWebGL(): boolean;
export declare function createWordRing(host: HTMLElement, opts: WordRingOptions): WordRingHandle;
