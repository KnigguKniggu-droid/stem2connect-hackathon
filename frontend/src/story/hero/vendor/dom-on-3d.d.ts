// Types for the vendored dom-on-3d.js (William's own earlier work, with st-patches). allowJs is off.
import type { Camera, Object3D } from 'three';

export interface DomOn3D {
  add(el: HTMLElement, anchor: Object3D, o?: { origin?: 'center' | 'top' }): () => void;
  update(): void;
  setSize(w: number, h: number): void;
  setPpu(px: number): void;
  depth(anchor: Object3D): number;
  dispose(): void;
  readonly ppu: number;
}
export function domOn3D(o: { view: HTMLElement; root: HTMLElement; camera: Camera & { projectionMatrix: { elements: ArrayLike<number> } }; ppu?: number }): DomOn3D;
