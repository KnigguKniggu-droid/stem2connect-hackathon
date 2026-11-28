// Types for the vendored ui-morph.js (allowJs is false). Only what the story page uses.
export interface UiMorphState { type: string; copy?: string; dur?: number; [key: string]: unknown }
export interface UiMorphOptions {
  mode?: 'loop' | 'scroll' | 'live';
  states?: (string | UiMorphState)[];
  fill?: number;
  fillNarrow?: number;
  narrowAt?: number;
  zoomMax?: number;
  zoomMin?: number;
  readable?: number;
  per?: number;
  chase?: number;
}
export interface UiMorphSample { w: number; h: number; r: number; z: number; col: number[]; cx: number; cy: number }
export interface UiMorph {
  readonly t: number;
  readonly T: number;
  readonly count: number;
  readonly running: boolean;
  states(): { type: string; start: number; end: number; acts: number[]; trigger: string }[];
  seek(t: number): unknown;
  sample(t: number): UiMorphSample;
  destroy(): void;
}
export function uiMorph(root: HTMLElement, opts?: UiMorphOptions): UiMorph;
