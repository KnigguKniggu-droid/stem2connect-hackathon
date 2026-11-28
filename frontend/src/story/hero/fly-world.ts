// The cover flight's world: where the 12 study covers stand at each station, and where the camera stands to see them.
// Units: one card is 1 wide and 4/3 tall. Formations after William's own earlier project, Sheetwork (01-ring: Gallery → Loop → Spiral)
// and 03-helix (D17: the camera passes up through the spiral), then a line-up and the workbench screen (product-page
// zoom-out, reversed). Every station is composed for a centred column of copy over clear paper: the covers frame
// the copy, they never sit under it at a hold.
import * as THREE from 'three';
import type { LayoutId } from './fly-plan';

export const CARD_H = 4 / 3;
const DEG = Math.PI / 180, TAU = Math.PI * 2;
const clamp = (v: number, a = 0, b = 1) => Math.min(b, Math.max(a, v));
const smooth = (t: number) => t * t * (3 - 2 * t);
const inOut = (t: number) => (t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2);
const lerp = (a: number, b: number, t: number) => a + (b - a) * t;

export type Layout = {
  id: LayoutId;
  ref: [number, number];   // the reference frame: the scene is composed for it and contain-fitted to any other size
  fov: number;             // vertical FOV at the reference aspect
  cards: number[];         // which studies (indices into STUDIES), in ring order
  rows: number[][];        // the line-up: rows of ring slots (one row per preset)
  ring: { R: number; elev: number; dist: number; ndcY: number; face: number; back: number };   // back: the far half's opacity
  loop: { fill: number; tilt: number; dist: number; ndcY: number };
  spiral: { r: number; perTurn: number; step: number; rise: number; mouth: number; start: number };
  line: { gx: number; gy: number; dist: number; ndcY: number; ahead: number };
  screen: { w: number; behind: number; fit4: number; ndcY4: number; side5: number | null };
  labelY: number[];        // each station's copy: centre height, NDC (+1 = top of the frame)
  gap: number;             // copy hung from the top (TOP_STATIONS): px under the header bar
  D: number;               // the copy's distance in front of the camera at its station (rendered 1:1 there)
};

// The 12 studies are long-context 0-3, quantization 4-7, maize 8-11 (studies.json order).
export const LAYOUTS: Record<LayoutId, Layout> = {
  wide: {
    id: 'wide', ref: [1440, 900], fov: 34,
    cards: [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11],
    rows: [[0, 1, 2, 3], [4, 5, 6, 7], [8, 9, 10, 11]],
    ring: { R: 5.0, elev: 23, dist: 12.6, ndcY: 0.08, face: 0.5, back: 0 },
    loop: { fill: 0.94, tilt: 12, dist: 8.6, ndcY: -0.5 },
    spiral: { r: 1.75, perTurn: 6, step: 0.36, rise: 16, mouth: 1.3, start: 2.2 },
    line: { gx: 1.28, gy: 1.86, dist: 15.5, ndcY: -0.38, ahead: 5.5 },
    screen: { w: 6.4, behind: 2.2, fit4: 0.5, ndcY4: -0.36, side5: 72 },
    labelY: [0, 0.46, 0, 0.55, 0.5, 0], gap: 28,
    D: 6,
  },
  narrow: {
    id: 'narrow', ref: [390, 844], fov: 50,
    cards: [0, 1, 2, 3, 4, 5, 6, 7],
    rows: [[0, 1, 2, 3], [4, 5, 6, 7]],
    ring: { R: 1.4, elev: 36, dist: 10.2, ndcY: 0.44, face: 0.5, back: 0.9 },   // the whole ring, above the copy
    loop: { fill: 0.94, tilt: 12, dist: 7.4, ndcY: -0.56 },
    spiral: { r: 1.25, perTurn: 4, step: 0.5, rise: 16, mouth: 1.0, start: 2.4 },
    line: { gx: 1.16, gy: 1.9, dist: 11.4, ndcY: -0.3, ahead: 5.5 },
    screen: { w: 6.4, behind: 2.2, fit4: 0.86, ndcY4: -0.3, side5: null },   // the door bleeds at the sides
    labelY: [-0.24, 0.52, 0, 0.62, 0.6, 0], gap: 20,
    D: 6,
  },
};

/** stations whose copy sits above its picture: hung from a fixed line under the header, whatever the copy's height */
export const TOP_STATIONS = [1, 3, 4];
/** the sticky header's height (story/mark/header.css), which the hero runs under */
export const headerPx = (w: number) => (w > 720 ? 92 : 68);
/** the chapter rail's glass bar at the foot of the stage (fly.css .fly-rail: 52 px tall, 12 px up; 8 at 699 px and under) */
export const railPx = (w: number) => (w > 699 ? 64 : 60);
const DOOR_PAD = 12;   // the door's screen clears the header bar and the rail by this much

/** vertical FOV so the reference frame is contained in this aspect (the poster is `object-fit: contain` the same way) */
export function fovFor(L: Layout, aspect: number) {
  const refA = L.ref[0] / L.ref[1];
  if (aspect >= refA) return L.fov;
  return 2 * Math.atan(Math.tan((L.fov * DEG) / 2) * (refA / aspect)) / DEG;
}

export type Pose = { pos: THREE.Vector3; look: THREE.Vector3; q: THREE.Quaternion };
export type CardPose = { p: THREE.Vector3; q: THREE.Quaternion; s: number; bend: number; alpha: number; fade: number };

/** A camera whose view axis has (yaw, pitch), placed so `target` sits at NDC height ndcY, `dist` away. */
function frame(target: THREE.Vector3, dist: number, yawDeg: number, pitchDeg: number, ndcY: number, fovDeg: number): Pose {
  const yaw = yawDeg * DEG, p = pitchDeg * DEG, a = Math.atan(ndcY * Math.tan((fovDeg * DEG) / 2));
  const dirT = new THREE.Vector3(-Math.sin(yaw) * Math.cos(p + a), Math.sin(p + a), -Math.cos(yaw) * Math.cos(p + a));
  const f = new THREE.Vector3(-Math.sin(yaw) * Math.cos(p), Math.sin(p), -Math.cos(yaw) * Math.cos(p));
  const pos = target.clone().addScaledVector(dirT, -dist), look = pos.clone().add(f);
  return { pos, look, q: qLook(pos, look) };
}
const _m = new THREE.Matrix4(), UP = new THREE.Vector3(0, 1, 0);
function qLook(pos: THREE.Vector3, look: THREE.Vector3) { _m.lookAt(pos, look, UP); return new THREE.Quaternion().setFromRotationMatrix(_m); }

/** Everything that depends on the layout and the aspect: station poses and formation anchors. Rebuilt on resize. */
export function buildWorld(L: Layout, aspect: number, hPx: number = L.ref[1]) {
  const N = L.cards.length, fov = fovFor(L, aspect), fovBase = fov;
  // --- 0 ring: centred on the origin, seen from `elev` above; the copy sits in its middle ---
  const C0 = new THREE.Vector3(0, 0, 0);
  const pose0 = frame(C0, L.ring.dist, 0, -L.ring.elev, L.ring.ndcY, fov);
  // --- 1 loop: the same centre, cards tangent (a drum); seen from 12° above, low in the frame ---
  const rL = N / (TAU * L.loop.fill);
  const pose1 = frame(C0, L.loop.dist, 0, -L.loop.tilt, L.loop.ndcY, fov);
  // --- 2 spiral: rises away from the camera along T (tilted `rise` up from the floor), faces in; camera at its mouth ---
  const T = new THREE.Vector3(0, Math.sin(L.spiral.rise * DEG), -Math.cos(L.spiral.rise * DEG));
  const X = new THREE.Vector3(1, 0, 0), U = new THREE.Vector3().crossVectors(X, T);   // U: the up side of the tube
  const M = new THREE.Vector3(0, 0.2, -0.6);                                           // the mouth
  const pose2p = M.clone().addScaledVector(T, -L.spiral.mouth);
  const pose2: Pose = { pos: pose2p, look: pose2p.clone().add(T), q: qLook(pose2p, pose2p.clone().add(T)) };
  const tubeEnd = L.spiral.start + (N - 1) * L.spiral.step;
  // --- 3 line-up: a wall ahead of the tube's far end, seen level; the copy above it ---
  const exit = M.clone().addScaledVector(T, tubeEnd + 1.2);
  const W = new THREE.Vector3(0, exit.y - 0.6, exit.z - L.line.ahead);
  const pose3 = frame(W, L.line.dist, 0, 0, L.line.ndcY, fov);
  // --- 4 screen: the workbench capture behind the wall; 5: the camera moves in until it fills the band between the
  //     header bar and the chapter rail (its own top bar clears the site's; wide keeps a side margin, narrow bleeds) ---
  const sw = L.screen.w, sh = sw / 1.6;
  const S = new THREE.Vector3(0, W.y, W.z - L.screen.behind);
  const tanV = Math.tan((fov * DEG) / 2), tanH = tanV * aspect;
  const d4 = sw / (2 * tanH * L.screen.fit4);
  const pose4 = frame(S, Math.max(d4, (sh / 2 + 0.6) / tanV), 0, 0, L.screen.ndcY4, fov);
  const wPx = hPx * aspect, top5 = headerPx(wPx) + DOOR_PAD, bot5 = railPx(wPx) + DOOR_PAD;
  const fitV = Math.max(0.3, (hPx - top5 - bot5) / hPx), side = L.screen.side5;
  const fitH = side == null ? 0 : Math.max(0.3, (wPx - 2 * side) / wPx);
  const d5 = Math.max(sh / (2 * tanV * fitV), fitH ? sw / (2 * tanH * fitH) : 0);
  const pose5 = frame(S, d5, 0, 0, (bot5 - top5) / hPx, fov);
  const poses = [pose0, pose1, pose2, pose3, pose4, pose5];
  // travel waypoints (quadratic Bézier control points): 1→2 cranes in under the drum's front cards, 2→3 runs on the
  // tube's axis, 3→4 drifts up a little as the wall parts
  const mid = [
    null,
    pose1.pos.clone().lerp(pose2.pos, 0.5).add(new THREE.Vector3(0, -1.4, 0.6)),
    exit.clone().addScaledVector(T, -0.4),
    null,
    null,
  ] as (THREE.Vector3 | null)[];
  return { L, N, fov, fovBase, aspect, poses, mid, rL, T, X, U, M, W, S, sw, sh, tubeEnd };
}
export type World = ReturnType<typeof buildWorld>;

// -------- the camera between stations --------
const _a = new THREE.Vector3(), _b = new THREE.Vector3(), _q = new THREE.Quaternion();
/** camera pose at story time s ∈ [0, 5] (k + eased travel share) */
export function cameraAt(w: World, s: number, out: { pos: THREE.Vector3; look: THREE.Vector3 }) {
  const k = Math.min(Math.floor(s), w.poses.length - 2), f = clamp(s - k);
  const A = w.poses[k], B = w.poses[k + 1], m = w.mid[k];
  if (f <= 0) { out.pos.copy(A.pos); out.look.copy(A.look); return out; }
  if (f >= 1) { out.pos.copy(B.pos); out.look.copy(B.look); return out; }
  if (m) { // quadratic Bézier through the waypoint
    const u = 1 - f;
    out.pos.copy(A.pos).multiplyScalar(u * u).addScaledVector(m, 2 * u * f).addScaledVector(B.pos, f * f);
  } else out.pos.lerpVectors(A.pos, B.pos, f);
  // look: the facing direction turns from A's to B's (slerp), so the view never swings through a look-at point
  _q.slerpQuaternions(A.q, B.q, k === 2 ? smooth(clamp((f - 0.35) / 0.65)) : f);
  out.look.copy(out.pos).add(_a.set(0, 0, -1).applyQuaternion(_q));
  return out;
}

// -------- the covers at each station --------
const Y = new THREE.Vector3(0, 1, 0), Xa = new THREE.Vector3(1, 0, 0);
const _m2 = new THREE.Matrix4(), _x = new THREE.Vector3(), _y = new THREE.Vector3(), _z = new THREE.Vector3();

/** formation f (0..5) for ring slot i; turn = the ring's turn (deg) */
export function formation(w: World, f: number, i: number, turn: number, out: CardPose) {
  const { L, N } = w;
  out.s = 1; out.bend = 0; out.alpha = 1; out.fade = 0;
  const a = TAU * i / N + Math.PI / 2 + turn * DEG;   // slot 0 starts at the front
  if (f === 0) {   // gallery: cards face the camera; the back of the ring pales (it passes behind the copy's air)
    out.p.set(Math.cos(a) * L.ring.R, 0, Math.sin(a) * L.ring.R);
    out.q.setFromAxisAngle(Xa, -L.ring.elev * DEG * L.ring.face);
    const front = Math.sin(a);   // 1 front, -1 back
    out.alpha = lerp(L.ring.back, 1, smooth(clamp((front + 0.55) / 0.9)));
    out.fade = lerp(0.55, 0, smooth(clamp((front + 0.2) / 1.0)));
    return out;
  }
  if (f === 1) {   // loop: tangent, a drum (outward at the front, the back shows the sheets' plain backs)
    out.p.set(Math.cos(a) * w.rL, 0, Math.sin(a) * w.rL);
    out.q.setFromAxisAngle(Y, Math.PI / 2 - a);
    out.bend = 1 / w.rL;
    out.fade = lerp(0.35, 0, smooth(clamp((Math.sin(a) + 0.3) / 1.1)));
    return out;
  }
  if (f === 2) {   // spiral: a rising tube, faces in; card k is k steps along the axis
    const ang = TAU * i / L.spiral.perTurn + Math.PI * 0.5;
    const r = _x.copy(w.X).multiplyScalar(Math.cos(ang)).addScaledVector(w.U, Math.sin(ang));
    out.p.copy(w.M).addScaledVector(w.T, L.spiral.start + i * L.spiral.step).addScaledVector(r, L.spiral.r);
    _z.copy(r).negate();                       // face: inward
    _y.copy(w.T);                              // up: along the axis (the far edge is the top)
    _x.crossVectors(_y, _z).normalize();
    _y.crossVectors(_z, _x).normalize();
    out.q.setFromRotationMatrix(_m2.makeBasis(_x, _y, _z));
    out.bend = -1 / L.spiral.r;
    return out;
  }
  // line-up (3) and the screen stations (4, 5)
  const row = L.rows.findIndex((r) => r.includes(i)), col = L.rows[row].indexOf(i);
  const cols = L.rows[row].length, rows = L.rows.length;
  const x = (col - (cols - 1) / 2) * L.line.gx, y = ((rows - 1) / 2 - row) * L.line.gy + 0.12;
  const refutes = REFUTES.has(i);
  if (f === 3) {
    out.p.set(w.W.x + x, w.W.y + y, w.W.z + (refutes ? 0.35 : 0));
    out.q.identity();
    out.fade = refutes ? 0 : 0.42;           // the disagreement shows: the refuting studies stay full ink and step forward
    return out;
  }
  // 4, 5: the long-context row files into the screen's own matrix column heads; the other rows part to the sides
  if (row === 0) {
    const [cx, cy] = HEADS[col], k = 0.105;
    out.p.set(w.S.x + (cx / 1440 - 0.5) * w.sw, w.S.y + (0.5 - cy / 900) * w.sh + k * CARD_H * 0.25, w.S.z + 0.03);
    out.q.identity(); out.s = k; out.alpha = 0; out.fade = 0;
    return out;
  }
  const side = x < 0 ? -1 : 1;
  out.p.set(w.W.x + x + side * (w.sw * 0.5 + 2.5), w.W.y + y, w.W.z - 0.5);
  out.q.setFromAxisAngle(Y, -side * 35 * DEG);
  out.alpha = 0; out.fade = 0.6;
  return out;
}
// the matrix column heads in the 1440 × 900 capture (workbench-1440.webp, the Evidence view): RULER, NeedleBench, Lost in
// the Middle, LongBench v2, each at its label's centre (printed by bake/capture-workbench.mjs)
const HEADS: [number, number][] = [[367, 435], [652, 435], [909, 435], [1190, 435]];
// studies that refute the preset's claim in the cached matrix (studies.json stances.refutes > 0): NeedleBench, KIVI, SKVQ
export const REFUTES = new Set<number>();
export function setRefutes(ids: number[]) { REFUTES.clear(); ids.forEach((i) => REFUTES.add(i)); }

/** how the cards travel from formation k to k+1: per-card delay (0..1) and the share of the travel the move takes */
function order(w: World, k: number, i: number, turn: number) {
  const N = w.N;
  if (k === 0) { const a = TAU * i / N + Math.PI / 2 + turn * DEG; return (1 - Math.sin(a)) / 2; }   // front first
  if (k === 1) return i / (N - 1);                // into the tube in slot order
  if (k === 2) return i / (N - 1);                // out of the tube as the camera passes them
  if (k === 3) { const row = w.L.rows.findIndex((r) => r.includes(i)); return row === 0 ? 0.25 + 0.1 * w.L.rows[0].indexOf(i) : 0.2 * (row - 1); }
  return 0;
}
const SPREAD = [0.45, 0.5, 0.55, 0.4, 0];
const WINDOW: [number, number][] = [[0, 1], [0, 0.9], [0.18, 1], [0, 0.85], [0, 1]];

const _A: CardPose = { p: new THREE.Vector3(), q: new THREE.Quaternion(), s: 1, bend: 0, alpha: 1, fade: 0 };
const _B: CardPose = { p: new THREE.Vector3(), q: new THREE.Quaternion(), s: 1, bend: 0, alpha: 1, fade: 0 };
/** card i at story time s */
export function cardAt(w: World, s: number, i: number, turn: number, out: CardPose) {
  const k = Math.min(Math.floor(s), 4), f = clamp(s - k);
  formation(w, k, i, turn, _A);
  if (f <= 0 || k >= 4) return copyPose(_A, out);   // stations 4 and 5 share the formation
  formation(w, k + 1, i, turn, _B);
  const [w0, w1] = WINDOW[k], sp = SPREAD[k];
  const g = clamp((f - w0) / (w1 - w0));
  const t = inOut(clamp((g - sp * order(w, k, i, turn)) / (1 - sp)));
  out.p.lerpVectors(_A.p, _B.p, t);
  out.q.slerpQuaternions(_A.q, _B.q, t);
  out.s = lerp(_A.s, _B.s, t); out.bend = lerp(_A.bend, _B.bend, t);
  // fades lead the move out of view and trail it into view
  out.alpha = _B.alpha < _A.alpha ? lerp(_A.alpha, _B.alpha, smooth(clamp((t - 0.35) / 0.65))) : lerp(_A.alpha, _B.alpha, smooth(clamp(t / 0.6)));
  out.fade = lerp(_A.fade, _B.fade, t);
  return out;
}
function copyPose(a: CardPose, o: CardPose) { o.p.copy(a.p); o.q.copy(a.q); o.s = a.s; o.bend = a.bend; o.alpha = a.alpha; o.fade = a.fade; return o; }

/** the screen's opacity at story time s: it comes up as the wall parts */
export const screenAlpha = (s: number) => smooth(clamp((s - 3.15) / 0.5));
/** paper fog (aerial perspective) per station, in camera distance: [near, far, max] */
export function fogAt(w: World, s: number): [number, number, number] {
  const F: [number, number, number][] = w.L.id === 'wide'
    ? [[9, 17, 0.75], [7, 13, 0.7], [3.4, 6.6, 0.82], [9, 18, 0.6], [9, 20, 0.5], [6, 20, 0.2]]
    : [[8, 14, 0.75], [6, 12, 0.7], [3.0, 6.0, 0.82], [9, 18, 0.6], [9, 20, 0.5], [6, 20, 0.2]];
  const k = Math.min(Math.floor(s), 4), f = smooth(clamp(s - k));
  const a = F[k], b = F[k + 1];
  return [lerp(a[0], b[0], f), lerp(a[1], b[1], f), lerp(a[2], b[2], f)];
}
