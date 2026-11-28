// Types for the vendored rail.js (William's own earlier work, with st-patches). allowJs is off.
import type { Camera, Curve, Quaternion, Vector3 } from 'three';

export interface RailStation { u?: number; pt?: number; dwell?: number; look?: number[]; dir?: number[]; holdLook?: boolean; travel?: number; id?: string }
export interface RailState {
  p: number; target: number; u: number; phase: 'dwell' | 'travel'; station: number; t: number; to?: number;
  frac: number; rest: number; speed: number; turnDegPerS: number; snapped?: boolean;
}
export interface RailLocated { u: number; phase: 'dwell' | 'travel'; station: number; t: number; to?: number; frac: number }
export interface RailParams { travelVh: number; travelScale: number; lookAhead: number; lambda: number; maxSpeed: number; maxTurnDeg: number; snapGap: number; land: number; follow: number; height: number }
export class Rail {
  constructor(o: { points: number[][]; stations?: RailStation[]; linear?: boolean } & Partial<RailParams> & { up?: number[]; aimAt?: ((L: RailLocated) => { pos: Vector3; look: Vector3 }) | null });
  params: RailParams;
  state: RailState;
  stations: (RailStation & { u: number; dwell: number })[];
  curve: Curve<Vector3>;
  totalVh: number;
  setPath(points: number[][], stations: RailStation[], linear?: boolean): this;
  build(): this;
  locate(p: number): { u: number; phase: 'dwell' | 'travel'; station: number; t: number; to?: number; frac: number };
  update(camera: Camera, targetP: number, dt: number): RailState;
  jump(camera: Camera, targetP: number): RailState;
  samples(n?: number): number[][];
  stationPose(i: number): { pos: Vector3; look: Vector3; q: Quaternion; forward: Vector3; right: Vector3; up: Vector3 };
}
