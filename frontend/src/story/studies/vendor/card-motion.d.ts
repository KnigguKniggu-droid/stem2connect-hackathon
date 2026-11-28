// Types for the vendored card-motion.js (allowJs is false). Only what the /studies deck uses.
export type Pose = { x: number; y: number; r: number; s: number; z: number };
export interface FormationsOptions {
  duration?: number;
  stagger?: number;
  ease?: (k: number) => number;
  scroll?: boolean;
  aspect?: number;
  cardScale?: number;
  fanSpread?: number;
  room?: number;
  rowEase?: number;
  seed?: number;
  start?: string;
  label?: string;
  describe?: ((name: string, n: number) => string) | null;
  onChange?: ((name: string, i: number) => void) | null;
  onPlace?: ((place: number, progress: number) => void) | null;
  signal?: AbortSignal;
}
export interface Formations {
  readonly formation: string;
  readonly index: number;
  readonly names: string[];
  set(name: string): void;
  snap(): void;
  destroy(): void;
}
export function formations(root: HTMLElement, opts?: FormationsOptions): Formations;
export function rnd(i: number, k?: number, seed?: number): number;
export function reduced(): boolean;
export const eases: { inOut3: (k: number) => number; out2: (k: number) => number; out: (k: number) => number };
