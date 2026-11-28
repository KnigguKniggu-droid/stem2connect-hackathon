// Camera rail: a scroll-driven flythrough on NATIVE scroll.
// Vendored for the STEM2Connect story hero from William's own earlier work (rail.js). Local patches, marked
// "st-patch":
//   - `linear: true` draws the rail as straight segments (a CurvePath of lines): the hero's dolly runs straight through
//     each print and reverses for the pull-back, which a Catmull-Rom would bow into a loop;
//   - a station may give `dir` (a view direction) instead of `look` (a point): square-on stops that move with the rail;
//   - the look-ahead takes the tangent of the current stretch, so it never reads across a reversal at the next station;
//   - setPath() swaps the curve on resize and keeps the scroll state (no snap on a phone's toolbar resize);
//   - the rail also reports `frac` (distance share of the current stretch) and `rest` (1 at a stop, 0 in travel);
//   - `land`: the gap under which the damped state lands on the target (the template's 1e-5 crept on for ~1 s);
//   - `follow`: the share of the path's heading the camera takes in travel (1 = the template's full look-ahead);
//   - `aimAt(L)`: an authored pose ({ pos, look }) per located state replaces the curve and look-ahead (the cover
//     flight's camera is keyframed per station); the rail keeps the scroll budget, damping, fling clamp, turn cap, snap.
// - arc-length sampling (getPointAt): equal scroll moves the camera an equal distance
// - stations: the camera travels, then stops (dwells) where something must be read; dwell length is scroll you budget
// - look-ahead while travelling, optional framing target at stations, world-up lookAt (roll is always 0)
// - frame-rate-independent damping, a speed clamp for flings, a yaw/pitch-rate cap, and a snap for big jumps
// Evidence and numbers: William's design rules (principles 1, 2, 9, 10, 11).
import * as THREE from 'three';

const clamp = (v, a = 0, b = 1) => Math.min(b, Math.max(a, v));
const smooth = (t) => t * t * (3 - 2 * t);
// travel easing: mostly smooth in/out so the camera arrives gently, a little linear so mid-travel never crawls
const travelEase = (t) => t + (smooth(t) - t) * 0.75;

function makeCurve(points, linear) {   // st-patch: straight segments on request
  const v = points.map((p) => new THREE.Vector3(...p));
  let curve;
  if (linear) { curve = new THREE.CurvePath(); for (let i = 0; i < v.length - 1; i++) curve.add(new THREE.LineCurve3(v[i], v[i + 1])); }
  else curve = new THREE.CatmullRomCurve3(v, false, 'centripetal');
  curve.arcLengthDivisions = 2000; curve.updateArcLengths();
  return curve;
}

export class Rail {
  /**
   * @param {object} o
   * @param {number[][]} o.points    control points [x,y,z] (≥ 4, or ≥ 2 with linear), drawn through in order
   * @param {Array<{u?:number, pt?:number, dwell?:number, look?:number[], dir?:number[], holdLook?:boolean, travel?:number, id?:string}>} o.stations  stops along the curve: u = 0..1 by arc length,
   *        or pt = a control-point index (u is then measured: guessing u goes wrong when one stretch is much longer than the rest);
   *        travel (vh) overrides the scroll length of the stretch to the next station;
   *        holdLook keeps the station's framing target for the whole travel to the next station (e.g. rising over a product)
   * @param {number} [o.travelVh=260]  scroll (in vh) per full curve length of travel; dwell lengths are added on top (in vh)
   */
  constructor({ points, stations = [{ u: 0 }, { u: 1 }], linear = false, travelVh = 260, travelScale = 1, lookAhead = 0.025, lambda = 7,
    maxSpeed = 0.2, maxTurnDeg = 30, snapGap = 0.35, land = 1e-5, follow = 1, height = 0, up = [0, 1, 0], aimAt = null }) {
    this.aimAt = aimAt;   // st-patch
    this.params = { travelVh, travelScale, lookAhead, lambda, maxSpeed, maxTurnDeg, snapGap, land, follow, height };   // live-tunable (?debug)
    this.up = new THREE.Vector3(...up);
    this.state = { p: 0, target: 0, u: 0, phase: 'dwell', station: 0, t: 0, frac: 0, rest: 1, speed: 0, turnDegPerS: 0 };
    this._q = new THREE.Quaternion(); this._m = new THREE.Matrix4(); this._pos = new THREE.Vector3(); this._look = new THREE.Vector3();
    this._first = true; this.setPath(points, stations, linear);
  }
  /** st-patch: a new curve and stations (on resize), keeping the scroll state; call build() after changing dwells */
  setPath(points, stations, linear = this.linear) {
    this.points = points; this.linear = linear; this.curve = makeCurve(points, linear);
    this.stations = stations.map((s) => ({ dwell: 0, ...s, u: s.pt != null ? this.uAtPoint(points[s.pt]) : s.u })).sort((a, b) => a.u - b.u);
    return this.build();
  }
  /** arc-length u of the curve sample nearest a point (used for stations authored by control point) */
  uAtPoint(p, n = 1500) {
    const q = new THREE.Vector3(...p), v = new THREE.Vector3(); let best = 0, bd = Infinity;
    for (let i = 0; i <= n; i++) { this.curve.getPointAt(i / n, v); const d = v.distanceToSquared(q); if (d < bd) { bd = d; best = i / n; } }
    return best;
  }
  /** the scroll budget: [dwell0][travel0→1][dwell1]… in vh. Call again after changing params or stations. */
  build() {
    const segs = []; let at = 0; const st = this.stations;
    for (let i = 0; i < st.length; i++) {
      if (st[i].dwell > 0) { segs.push({ kind: 'dwell', i, from: at, len: st[i].dwell }); at += st[i].dwell; }
      if (i < st.length - 1) {   // travel length: per-station override (vh) or proportional to distance; travelScale shortens it for lite mode
        const len = Math.max(1, (st[i].travel != null ? st[i].travel : (st[i + 1].u - st[i].u) * this.params.travelVh) * this.params.travelScale);
        segs.push({ kind: 'travel', i, from: at, len }); at += len; }
    }
    this.segs = segs; this.totalVh = at;
    return this;
  }
  /** map scroll progress (0..1 over the runway) to curve position u, phase and station */
  locate(p) {
    const vh = clamp(p) * this.totalVh;
    let s = this.segs[this.segs.length - 1];
    for (const g of this.segs) if (vh <= g.from + g.len) { s = g; break; }
    const t = clamp((vh - s.from) / s.len); const a = this.stations[s.i];
    if (s.kind === 'dwell') return { u: a.u, phase: 'dwell', station: s.i, t, frac: 0 };
    const b = this.stations[s.i + 1], e = travelEase(t);
    return { u: a.u + (b.u - a.u) * e, phase: 'travel', station: s.i, t, to: s.i + 1, frac: e };
  }
  /** runway progress from native scroll: the runway element is a tall section of height totalVh + 100vh */
  progressFrom(runway) {
    const r = runway.getBoundingClientRect(); const len = r.height - innerHeight;
    return len > 0 ? clamp(-r.top / len) : 0;
  }
  /** advance the damped state toward the scroll target and place the camera. dt in seconds. */
  update(camera, targetP, dt) {
    const P = this.params, S = this.state; S.target = clamp(targetP);
    const gap = S.target - S.p, prevP = S.p, prevU = S.u;
    let step = 0;
    if (this._first || Math.abs(gap) > P.snapGap) { S.p = S.target; this._first = false; S.snapped = true; }   // anchor jumps: snap (hide it behind a cover if it shows)
    else {
      S.snapped = false;
      step = gap * (1 - Math.exp(-P.lambda * dt));                              // frame-rate independent
      const maxStep = P.maxSpeed * dt;                                          // fling clamp: progress per second
      step = clamp(step, -maxStep, maxStep); S.p += step;
      if (Math.abs(S.target - S.p) < P.land) S.p = S.target;   // st-patch: land (the template's 1e-5 let the tail creep ~1 s)
    }
    let L = this.locate(S.p), aim = this.aim(L);
    // turn-rate cap: the camera may rotate at most maxTurnDeg per second (rotation is the comfort budget). If the path
    // asks for more, the travel slows to match, so the aim never lags off the subject (no empty frames on a fast scroll)
    const maxA = THREE.MathUtils.degToRad(P.maxTurnDeg) * dt;
    let ang = camera.quaternion.angleTo(aim.want);
    if (!S.snapped && dt > 0 && ang > maxA && step !== 0) {
      S.p = prevP + step * Math.max(0.15, maxA / ang); L = this.locate(S.p); aim = this.aim(L); ang = camera.quaternion.angleTo(aim.want);
    }
    Object.assign(S, L);
    S.rest = L.phase === 'dwell' ? 1 : 0;
    S.speed = dt > 0 ? (S.u - prevU) / dt : 0;
    camera.position.copy(aim.pos);
    if (S.snapped || ang <= maxA || dt === 0) camera.quaternion.copy(aim.want);
    else camera.quaternion.slerp(aim.want, maxA / ang);
    S.turnDegPerS = dt > 0 ? THREE.MathUtils.radToDeg(Math.min(ang, maxA)) / dt : 0;
    return S;
  }
  /** st-patch: snap the state to a progress (no damping; for paused or one-off frames) */
  jump(camera, targetP) { this._first = true; return this.update(camera, targetP, 0); }
  /** camera position and wanted rotation at a located state: look-ahead while travelling, station framing near stops */
  aim(L) {
    const P = this.params;
    if (this.aimAt) {   // st-patch: an authored pose
      const a = this.aimAt(L), pos = this._pos.copy(a.pos);
      this._m.lookAt(pos, a.look, this.up);
      return { pos, want: new THREE.Quaternion().setFromRotationMatrix(this._m) };
    }
    const pos = this.curve.getPointAt(clamp(L.u), this._pos); pos.y += P.height;
    // st-patch: the look-ahead is the direction of the current stretch (never across a reversal at the next station)
    let ahead;
    if (L.phase === 'travel') {
      const a = this.stations[L.station].u, b = this.stations[L.to].u, eps = Math.min(1e-3, (b - a) / 4);
      ahead = this.curve.getTangentAt(clamp(L.u + P.lookAhead, a + eps, b - eps), this._look).normalize();
      // st-patch: `follow` < 1 takes only that share of the path's heading (from the stretch's square-on view), so a
      // fling isn't held back by the turn cap: the camera still looks ahead, by a few degrees
      const sd = this.stations[L.station].dir || this.stations[L.to].dir;
      if (P.follow < 1 && sd) ahead.lerp(new THREE.Vector3(...sd).normalize(), 1 - P.follow).normalize();
    } else {
      ahead = this.curve.getTangentAt(clamp(L.u, 1e-3, 1 - 1e-3), this._look).normalize();
    }
    const lookDir = (st) => (st.dir ? new THREE.Vector3(...st.dir).normalize() : st.look ? new THREE.Vector3(...st.look).sub(pos).normalize() : null);
    let frame = 0, look = null;
    if (L.phase === 'dwell') { look = lookDir(this.stations[L.station]); frame = 1; }
    else { const nb = this.stations[L.to], na = this.stations[L.station];
      if ((na.look || na.dir) && na.holdLook) { look = lookDir(na); frame = 1; }            // keep framing the subject for the whole stretch
      else {
        if (nb.look || nb.dir) { look = lookDir(nb); frame = smooth(clamp((L.t - 0.55) / 0.45)); }
        if ((na.look || na.dir) && L.t < 0.45) { look = lookDir(na); frame = smooth(clamp(1 - L.t / 0.45)); }
      } }
    const dir = look ? ahead.clone().lerp(look, frame).normalize() : ahead.clone();
    if (dir.lengthSq() < 1e-8) dir.set(0, 0, -1);
    this._m.lookAt(pos, pos.clone().add(dir), this.up);
    return { pos, want: new THREE.Quaternion().setFromRotationMatrix(this._m) };
  }
  /** sample the rail for tools (clearance tests, debug drawing) */
  samples(n = 400) { const out = []; for (let i = 0; i <= n; i++) out.push(this.curve.getPointAt(i / n).toArray()); return out; }
  /** world position of the camera at a station (for placing text and framing) */
  stationPose(i) {
    const st = this.stations[i]; const pos = this.curve.getPointAt(st.u).clone(); pos.y += this.params.height;
    let look = st.dir ? pos.clone().add(new THREE.Vector3(...st.dir)) : st.look ? new THREE.Vector3(...st.look) : this.curve.getPointAt(clamp(st.u + this.params.lookAhead)).add(new THREE.Vector3(0, this.params.height, 0));
    if (look.distanceTo(pos) < 1e-3) look = pos.clone().add(this.curve.getTangentAt(clamp(st.u)));   // end of the rail: look along the path
    const q = new THREE.Quaternion().setFromRotationMatrix(new THREE.Matrix4().lookAt(pos, look, this.up));
    return { pos, look, q, forward: new THREE.Vector3(0, 0, -1).applyQuaternion(q), right: new THREE.Vector3(1, 0, 0).applyQuaternion(q), up: new THREE.Vector3(0, 1, 0).applyQuaternion(q) };
  }
}
