// Vendored for the STEM2Connect story hero from William's own earlier work (cues.js): only fovForSpeed. The fog
// and streaks of that file are left out: the point field's shader does its own depth fade, and streaks would be a
// second near-field layer over thin chart strokes (flash risk).
// Evidence: William's design rules principle 12 (an FOV change is a zoom: small, eased, monotonic).

/** widen FOV a little with speed: eased, capped (default +6°), the same for forward and backward travel */
export function fovForSpeed(camera, baseFov, speed, dt, { gain = 30, cap = 6, lambda = 4, lambdaBack = lambda } = {}) {
  const want = baseFov + Math.min(cap, Math.abs(speed) * gain);
  const k = want < camera.fov ? lambdaBack : lambda;   // st-patch: narrowing back may be quicker (a stop is a stop)
  let next = camera.fov + (want - camera.fov) * (1 - Math.exp(-k * dt));
  if (Math.abs(want - next) < 0.02) next = want;   // st-patch: land exactly (a stop's framing is exact); the template's 1e-3 step floor could stall short
  if (next !== camera.fov) { camera.fov = next; camera.updateProjectionMatrix(); }
}
