// Types for the vendored speed-cues.js (William's own earlier work, fovForSpeed only). allowJs is off.
import type { PerspectiveCamera } from 'three';
export function fovForSpeed(camera: PerspectiveCamera, baseFov: number, speed: number, dt: number, o?: { gain?: number; cap?: number; lambda?: number; lambdaBack?: number }): void;
