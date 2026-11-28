// Vendor copy of William's own earlier work (the word-ring loader), after olhalazarieva.com; numbers
// read from its bundle, see that folder's MEASURE.md. Re-dressed as a WAIT, not a loader, for the workbench centre pane
// while a live search runs (minutes):
//   - a factory, createWordRing(host, opts) -> { ready, destroy }, instead of module-level code; three.js is imported
//     inside it, so the workbench downloads three only when a live search starts.
//   - cut: the 0–100 % counter (it would be invented progress), the rise-in and the drop-out, skip / Esc, the 14 s
//     safety, the window-wide pointer orbit. The rings start at rest, already turning, behind an SVG poster of the
//     same framing that the component paints first (and keeps under reduced motion or without WebGL).
//   - sized by its host (ResizeObserver), not the window; the camera keeps the template's distance and narrows its
//     field of view, so the perspective is the template's frame cropped to the ring.
//   - type: IBM Plex Sans 600 outer (no condensed heavy), IBM Plex Mono 400 inner; ink read from CSS tokens.
//   - the back of each band is drawn as its own mesh at low opacity, so the mirrored far side stays a texture.
//   - renders only while on screen and the tab is visible; destroy() disposes everything and removes the canvas.

export const OPT = {
  ring: { dist: 6, fit: 0.84, tilt: -0.6, spinOuter: 0.3, spinInner: 0.5,      // [B] fov 50 at 6 for a full window;
                                                                                 // [ours] the fov is solved so the ring spans `fit` of the host width
    wobble: { x: [0.4, 0.05, 0.2], z: [0.2, 0.05, 0.25], y: [0.05, 0.3] },      // [B]
    lift: { outer: 0.18, inner: -0.18 } },                                       // [B] the rest heights after the rise
  type: { outerPx: 190, innerPx: 60, outerReps: 2, innerReps: 0, backAlpha: 0.22 }, // [ours] reps 0 = solved
};

// Paint a word band into a 4096 × 1024 canvas, repeated to fill the circumference. [ours] the template scaled the
// repeats horizontally to fit (it could squeeze the type by a quarter); here the font size is solved so a whole number
// of repeats fits exactly, so the letters keep their own proportions.
function wordTexture(THREE, text, family, weight, basePx, color, fixedReps) {
  const W = 4096, H = 1024, cv = document.createElement('canvas'); cv.width = W; cv.height = H; const g = cv.getContext('2d');
  g.font = `${weight} ${basePx}px ${family}`;
  const w0 = g.measureText(text).width;
  let reps = 1, best = Infinity;
  for (let r = 1; r <= 12; r++) { const px = basePx * W / (r * w0), d = Math.abs(Math.log(px / basePx)); if (d < best) { best = d; reps = r; } }
  if (fixedReps) reps = fixedReps;
  const px = basePx * W / (reps * w0);
  g.font = `${weight} ${px}px ${family}`;
  const w = W / reps;
  g.fillStyle = color; g.textBaseline = 'middle';
  for (let i = 0; i < reps; i++) g.fillText(text, i * w, H / 2);
  const t = new THREE.CanvasTexture(cv); t.colorSpace = THREE.SRGBColorSpace; t.anisotropy = 8;
  return t;
}

export function hasWebGL() {
  try {
    const c = document.createElement('canvas');
    const gl = c.getContext('webgl2') || c.getContext('webgl');
    if (!gl) return false;
    gl.getExtension('WEBGL_lose_context')?.loseContext();
    return true;
  } catch (e) { return false; }
}

// opts: { outer, inner, outerColor, innerColor, sans, mono }
export function createWordRing(host, opts) {
  let dead = false, raf = 0, prev = 0, onScreen = true, visible = !document.hidden;
  let R = null, canvas = null, ro = null, io = null, onVis = null;
  const disposables = [];

  const ready = (async () => {
    if (!hasWebGL()) return false;
    const THREE = await import('three');
    if (dead) return false;
    const sans = opts.sans || '"IBM Plex Sans Variable", "IBM Plex Sans", sans-serif';
    const mono = opts.mono || '"IBM Plex Mono", ui-monospace, monospace';
    await Promise.race([
      Promise.all([document.fonts.load(`600 ${OPT.type.outerPx}px ${sans}`), document.fonts.load(`400 ${OPT.type.innerPx}px ${mono}`)]),
      new Promise((r) => setTimeout(r, 2500)),
    ]).catch(() => {});
    if (dead) return false;

    canvas = document.createElement('canvas');
    canvas.className = 'wordring__canvas';
    canvas.setAttribute('aria-hidden', 'true');
    host.append(canvas);
    R = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true });
    R.setPixelRatio(Math.min(devicePixelRatio, 2)); R.setClearColor(0x000000, 0);
    const scene = new THREE.Scene(), cam = new THREE.PerspectiveCamera(30, 1, 0.1, 100);
    // [B] the template's camera at rest: θ = π/2, φ = π on a sphere of radius `dist`, i.e. on the −x axis
    cam.position.set(-OPT.ring.dist, 0, 0); cam.lookAt(0, 0, 0);

    const geo = new THREE.SphereGeometry(1, 64, 64); disposables.push(geo);
    const band = (tex, side, opacity) => { const m = new THREE.MeshBasicMaterial({ map: tex, transparent: true, side, opacity, depthWrite: false, toneMapped: false }); disposables.push(m); return m; };
    const ring = (text, family, weight, px, color, y, reps) => {
      const tex = wordTexture(THREE, text, family, weight, px, color, reps); disposables.push(tex);
      const g = new THREE.Group();
      const back = new THREE.Mesh(geo, band(tex, THREE.BackSide, OPT.type.backAlpha)); back.renderOrder = 0;
      const front = new THREE.Mesh(geo, band(tex, THREE.FrontSide, 1)); front.renderOrder = 1;
      g.add(back, front); g.position.y = y;
      return g;
    };
    const outer = ring(`${opts.outer}   ·   `, sans, 600, OPT.type.outerPx, opts.outerColor, OPT.ring.lift.outer, OPT.type.outerReps);
    const inner = ring(`${opts.inner}  ·  `, mono, 400, OPT.type.innerPx, opts.innerColor, OPT.ring.lift.inner, OPT.type.innerReps);
    const tiltG = new THREE.Group(), wob = new THREE.Group(); tiltG.rotation.x = OPT.ring.tilt;
    wob.add(outer, inner); tiltG.add(wob); scene.add(tiltG);

    const size = () => {
      const w = Math.max(1, host.clientWidth), h = Math.max(1, host.clientHeight);
      // the ring's silhouette half-angle is asin(1 / dist); make it `fit` of the half-width, then derive the vertical fov
      const half = Math.tan(Math.asin(1 / OPT.ring.dist)) / OPT.ring.fit;
      R.setSize(w, h, false); cam.aspect = w / h; cam.fov = 2 * Math.atan(half / cam.aspect) * 180 / Math.PI; cam.updateProjectionMatrix();
      if (!raf) R.render(scene, cam);
    };
    ro = new ResizeObserver(size); ro.observe(host); size();

    let clock = 0;
    const pose = () => {
      const s = clock / 1000, W = OPT.ring.wobble;
      outer.rotation.y = -OPT.ring.spinOuter * s; inner.rotation.y = -OPT.ring.spinInner * s;
      wob.rotation.x = W.x[0] + W.x[1] * Math.sin(W.x[2] * s); wob.rotation.z = W.z[0] + W.z[1] * Math.cos(W.z[2] * s); wob.position.y = W.y[0] * Math.sin(W.y[1] * s);
    };
    const frame = (now) => {
      raf = 0;
      if (dead || !onScreen || !visible) return;
      clock += Math.min(100, now - prev); prev = now;
      pose(); R.render(scene, cam);
      raf = requestAnimationFrame(frame);
    };
    const wake = () => { if (dead || raf || !onScreen || !visible) return; prev = performance.now(); raf = requestAnimationFrame(frame); };
    onVis = () => { visible = !document.hidden; wake(); };
    document.addEventListener('visibilitychange', onVis);
    io = new IntersectionObserver(([e]) => { onScreen = e.isIntersecting; wake(); }, { threshold: 0 });
    io.observe(host);
    clock = 2600; // [ours] start where the rings have turned to their words, not at the seam
    pose(); R.render(scene, cam);
    wake();
    return true;
  })().catch(() => false);

  function destroy() {
    if (dead) return;
    dead = true;
    if (raf) cancelAnimationFrame(raf);
    raf = 0;
    ro?.disconnect(); io?.disconnect();
    if (onVis) document.removeEventListener('visibilitychange', onVis);
    disposables.forEach((d) => d.dispose());
    if (R) { R.dispose(); R.forceContextLoss(); }
    canvas?.remove();
    R = null; canvas = null;
  }
  return { ready, destroy };
}
