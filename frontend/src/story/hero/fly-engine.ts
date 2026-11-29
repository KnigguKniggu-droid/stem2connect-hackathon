// The cover flight's engine (data-element="rail"): one WebGL canvas, the 12 study covers drawn once into an atlas,
// the workbench capture as a screen, a camera on a scroll rail (vendor/rail.js, William's own earlier work:
// native scroll, damping, fling clamp, turn ≤ 30°/s, roll 0), and each station's copy riding the camera as real HTML
// (vendor/dom-on-3d.js, I2-40). Imported lazily by FlyHero.tsx, with three.js.
//
// Rules kept here (William's design rules): text is final at its hold (square-on, 1:1), it never grows from small or balloons
// through the lens (an apparent-scale gate), covers fade before the lens (near fade) and pale with distance (paper fog);
// FOV widens ≤ 4° with speed and is exact at rest (speed-cues); one autonomous motion (the ring's turn) with a Pause
// control, which also stops 12 s after the last input; the loop sleeps when nothing moves or the hero is off screen;
// the GL context exists only while the hero is within a viewport of the screen (the presets helix has its own).
// When scrolling settles between visible headings, the current chapter fades in at reading size.
import * as THREE from 'three';
import { Rail, type RailLocated, type RailState } from './vendor/rail.js';
import { fovForSpeed } from './vendor/speed-cues.js';
import { domOn3D, type DomOn3D } from './vendor/dom-on-3d.js';
import { BUDGET, type LayoutId } from './fly-plan';
import { CARD_H, LAYOUTS, TOP_STATIONS, headerPx, buildWorld, cameraAt, cardAt, fogAt, screenAlpha, setRefutes, type CardPose, type World } from './fly-world';
import { STUDIES } from '../data/studies';
import { coverFonts, coverImage, drawCover, COVER_RATIO } from '../data/cover';

const PAPER = '#f4f6fa', BACK = '#e3e8f1', RULE = '#cad4e6';
const TUNE = {
  autoTurn: 2.2,       // deg/s, the ring and the drum (sheetwork 01-ring: 1.8)
  scrollTurn: 34,      // deg of turn per station of story time (0 → 1.5)
  idleStop: 12,        // s after the last input the turn eases to a stop (WCAG 2.2.2 also has the Pause control)
  rail: { lambda: 9, maxSpeed: 0.42, maxTurnDeg: 30, snapGap: 0.3, land: 2e-4 },
  fov: { gain: 22, cap: 4, lambda: 6, lambdaBack: 12 },
  jump: 0.2,           // a scroll jump this big (of the run) in one frame lands at once (Home, a chapter button)
  snapAfter: 250,      // ms without a drawn frame (off screen, a hidden tab): land where the scroll is
  labelQuiet: 170,     // ms without a new scroll target before showing a parked heading
};

const raw = (hex: string) => new THREE.Color().setHex(parseInt(hex.slice(1), 16), THREE.LinearSRGBColorSpace);

const CARD_VERT = /* glsl */`
attribute float iTile; attribute float iAlpha; attribute float iBend; attribute float iFade;
uniform vec3 uFog;
varying vec2 vUv; varying float vA; varying float vF; varying float vTile; varying float vShade;
void main() {
  vUv = uv;
  vec3 p = position;
  float k = iBend;
  if (abs(k) > 1e-4) { float a = p.x * k; p.x = sin(a) / k; p.z = -(1.0 - cos(a)) / k; }
  vec4 mv = viewMatrix * modelMatrix * instanceMatrix * vec4(p, 1.0);
  float d = -mv.z;
  vF = max(smoothstep(uFog.x, uFog.y, d) * uFog.z, iFade);
  vA = iAlpha * smoothstep(0.45, 1.35, d);     // fades before the lens
  vShade = 1.0 - 0.06 * abs(sin(p.x * k));     // a bent sheet darkens a touch toward its edges
  vTile = iTile;
  gl_Position = projectionMatrix * mv;
}`;
const CARD_FRAG = /* glsl */`
uniform sampler2D uAtlas; uniform vec2 uGrid; uniform vec3 uPaper; uniform vec3 uBack;
varying vec2 vUv; varying float vA; varying float vF; varying float vTile; varying float vShade;
void main() {
  if (vA < 0.004) discard;
  vec3 c;
  if (gl_FrontFacing) {
    float col = mod(vTile, uGrid.x), row = floor(vTile / uGrid.x + 0.001);
    c = texture2D(uAtlas, vec2((col + vUv.x) / uGrid.x, 1.0 - (row + 1.0 - vUv.y) / uGrid.y)).rgb;
  } else c = uBack;
  c = mix(c * vShade, uPaper, vF);
  gl_FragColor = vec4(c, vA);
}`;
const SCREEN_VERT = /* glsl */`
uniform vec3 uFog; varying vec2 vUv; varying float vF;
void main() { vUv = uv; vec4 mv = viewMatrix * modelMatrix * vec4(position, 1.0); vF = smoothstep(uFog.x, uFog.y, -mv.z) * uFog.z * 0.5;
  gl_Position = projectionMatrix * mv; }`;
const SCREEN_FRAG = /* glsl */`
uniform sampler2D uTex; uniform float uAlpha; uniform vec2 uSize; uniform float uR; uniform vec3 uRule; uniform vec3 uPaper; uniform float uLoaded;
varying vec2 vUv; varying float vF;
void main() {
  vec2 q = (vUv - 0.5) * uSize; vec2 b = uSize * 0.5 - uR;
  float dd = length(max(abs(q) - b, 0.0)) - uR;
  if (dd > 0.0 || uAlpha < 0.004) discard;
  vec3 c = mix(uPaper, texture2D(uTex, vUv).rgb, uLoaded);
  c = mix(c, uRule, smoothstep(-0.028, -0.014, dd));     // the window's 1 px rule
  c = mix(c, uPaper, vF);
  gl_FragColor = vec4(c, uAlpha);
}`;

export type FlyOpts = {
  host: HTMLElement;          // the hero section (its scroll is the runway)
  art: HTMLElement;           // the canvas goes here, over the poster
  view: HTMLElement;          // dom-on-3d view (perspective)
  root: HTMLElement;          // dom-on-3d camera element; its children include the labels
  labels: HTMLElement[];      // one per station, in order
  chips: { el: HTMLElement; study: number }[];   // the ▼ refutes marks, by study index
  layout: LayoutId;
  onFrame?: (s: number, p: number) => void;     // story time and run progress (for the chapter rail)
  onGl?: (on: boolean) => void;                 // a frame is up (the poster may hand over) / the context is gone
};
export type Fly = Awaited<ReturnType<typeof createFly>>;

export async function createFly(o: FlyOpts) {
  const L = LAYOUTS[o.layout], N = L.cards.length;
  const dev = process.env.NODE_ENV !== 'production';
  setRefutes(L.cards.map((id, i) => (STUDIES[id].stances.refutes > 0 ? i : -1)).filter((i) => i >= 0));

  // ---- the atlas: the 12 covers, drawn once (data/cover.ts), kept for a context that comes back ----
  await coverFonts();
  const imgs = await Promise.all(L.cards.map((id) => (STUDIES[id].figure ? coverImage(STUDIES[id].figure!.src) : Promise.resolve(null))));
  const TW = 512, TH = Math.round(TW * COVER_RATIO), COLS = 4, ROWS = Math.ceil(N / COLS);
  const atlas = document.createElement('canvas');
  atlas.width = TW * COLS; atlas.height = TH * ROWS;
  const actx = atlas.getContext('2d');
  if (!actx) throw new Error('no 2d');
  L.cards.forEach((id, i) => { actx.save(); actx.translate((i % COLS) * TW, Math.floor(i / COLS) * TH); drawCover(actx, STUDIES[id], TW, imgs[i]); actx.restore(); });
  // the screen: the real workbench at 1440 × 900 (@2x on dense wide screens)
  const shot = new Image(); shot.decoding = 'async';
  shot.src = o.layout === 'wide' && devicePixelRatio > 1.25 ? '/story/flight/workbench-2880.webp' : '/story/flight/workbench-1440.webp';
  const shotReady = shot.decode().then(() => true, () => false);

  // ---- camera, world, rail ----
  const camera = new THREE.PerspectiveCamera(L.fov, 1.6, 0.1, 200);
  let W = 0, H = 0, world: World = buildWorld(L, 1.6);
  const b = BUDGET[o.layout];
  const stations = b.dwell.map((d, k) => ({ pt: k, dwell: d * 100, travel: k < b.travel.length ? b.travel[k] * 100 : undefined }));
  const sOf = (l: RailLocated) => (l.phase === 'travel' ? l.station + l.frac : l.station);
  const tmp = { pos: new THREE.Vector3(), look: new THREE.Vector3() };
  const rail = new Rail({ points: stations.map((_, k) => [k, 0, 0]), stations, linear: true, ...TUNE.rail, aimAt: (l) => cameraAt(world, sOf(l), tmp) });

  // ---- DOM on 3D: each station's copy rides the camera; chips ride their cards ----
  const layer: DomOn3D = domOn3D({ view: o.view, root: o.root, camera });
  const labelAnchors = o.labels.map(() => new THREE.Object3D());
  const removers = o.labels.map((el, k) => layer.add(el, labelAnchors[k], { origin: TOP_STATIONS.includes(k) ? 'top' : 'center' }));
  const chipSlots = o.chips.map((c) => L.cards.indexOf(c.study));
  const chipAnchors = o.chips.map(() => new THREE.Object3D());
  o.chips.forEach((c, j) => { if (chipSlots[j] >= 0) removers.push(layer.add(c.el, chipAnchors[j])); else c.el.style.display = 'none'; });
  const labelState = o.labels.map(() => ({ opacity: -1, projected: 0 }));
  const labelOffset = new THREE.Vector3();
  let authoredHalfFrame = 0;
  let restingLabel = -1, restingFade: Animation | undefined;
  const chipState = o.chips.map(() => ({ o: -1 }));

  function placeLabel(k: number, position: THREE.Vector3, rotation: THREE.Quaternion, halfFrame: number, depth: number) {
    const a = labelAnchors[k];
    // Centred copy at its NDC height, or copy hung one gap below the header.
    const ndc = TOP_STATIONS.includes(k) ? 1 - (2 * (headerPx(W) + L.gap)) / H : L.labelY[k];
    labelOffset.set(0, ndc * halfFrame, -depth).applyQuaternion(rotation);
    a.position.copy(position).add(labelOffset);
    a.quaternion.copy(rotation);
  }

  function placeAuthoredLabel(k: number) {
    const { pos, q } = world.poses[k];
    placeLabel(k, pos, q, authoredHalfFrame, L.D);
  }

  function placeLabels() {
    authoredHalfFrame = L.D * Math.tan((world.fovBase * Math.PI) / 360);
    labelAnchors.forEach((_, k) => placeAuthoredLabel(k));
    // At the station, the copy renders at 1:1.
    layer.setPpu(H / (2 * authoredHalfFrame));
  }

  function setRestingLabel(k: number) {
    if (k === restingLabel) return;
    restingFade?.cancel();
    restingFade = undefined;
    if (restingLabel >= 0) delete o.labels[restingLabel].dataset.resting;
    restingLabel = k;
    if (k >= 0) {
      const el = o.labels[k];
      el.dataset.resting = '';
      if (!rm.matches) restingFade = el.animate?.([{ opacity: 0 }, { opacity: 1 }], { duration: 160, easing: 'ease-out' });
    }
  }

  // ---- GL: made when the hero is within a viewport of the screen, dropped when it is farther ----
  type GL = { renderer: THREE.WebGLRenderer; canvas: HTMLCanvasElement; scene: THREE.Scene; cards: THREE.InstancedMesh; cardMat: THREE.ShaderMaterial;
    screen: THREE.Mesh; screenMat: THREE.ShaderMaterial; atlasTex: THREE.CanvasTexture; shotTex: THREE.Texture; attrs: Record<'iTile' | 'iAlpha' | 'iBend' | 'iFade', THREE.InstancedBufferAttribute> };
  let gl: GL | null = null, glFailed = false;
  function makeGL(): GL | null {
    const canvas = document.createElement('canvas');
    canvas.className = 'fly-canvas'; canvas.setAttribute('aria-hidden', 'true');
    // ask for the context first: without WebGL three's constructor logs an error before it throws (no console errors)
    const ctx = canvas.getContext('webgl2', { antialias: true, alpha: false, powerPreference: 'high-performance' });
    if (!ctx) return null;
    let renderer: THREE.WebGLRenderer;
    try { renderer = new THREE.WebGLRenderer({ canvas, context: ctx, antialias: true, alpha: false, powerPreference: 'high-performance' }); }
    catch { return null; }
    if (!renderer.getContext()) { renderer.dispose(); return null; }
    renderer.setClearColor(PAPER, 1);
    renderer.setPixelRatio(Math.min(devicePixelRatio || 1, o.layout === 'narrow' ? 1.5 : 2));
    o.art.appendChild(canvas);
    const scene = new THREE.Scene();
    const atlasTex = new THREE.CanvasTexture(atlas);
    atlasTex.colorSpace = THREE.NoColorSpace; atlasTex.anisotropy = Math.min(8, renderer.capabilities.getMaxAnisotropy());
    atlasTex.minFilter = THREE.LinearMipmapLinearFilter;
    const geo = new THREE.PlaneGeometry(1, CARD_H, 16, 1);
    const cardMat = new THREE.ShaderMaterial({
      uniforms: { uAtlas: { value: atlasTex }, uGrid: { value: new THREE.Vector2(COLS, ROWS) }, uPaper: { value: raw(PAPER) }, uBack: { value: raw(BACK) }, uFog: { value: new THREE.Vector3(9, 17, 0.7) } },
      vertexShader: CARD_VERT, fragmentShader: CARD_FRAG, side: THREE.DoubleSide, transparent: true, depthWrite: false,
    });
    const cards = new THREE.InstancedMesh(geo, cardMat, N);
    cards.instanceMatrix.setUsage(THREE.DynamicDrawUsage); cards.frustumCulled = false;
    const mk = () => new THREE.InstancedBufferAttribute(new Float32Array(N), 1).setUsage(THREE.DynamicDrawUsage) as THREE.InstancedBufferAttribute;
    const attrs = { iTile: mk(), iAlpha: mk(), iBend: mk(), iFade: mk() };
    (Object.keys(attrs) as (keyof typeof attrs)[]).forEach((k) => geo.setAttribute(k, attrs[k]));
    scene.add(cards);
    const shotTex = new THREE.Texture(shot);
    shotTex.colorSpace = THREE.NoColorSpace; shotTex.anisotropy = atlasTex.anisotropy; shotTex.minFilter = THREE.LinearMipmapLinearFilter;
    const screenMat = new THREE.ShaderMaterial({
      uniforms: { uTex: { value: shotTex }, uAlpha: { value: 0 }, uSize: { value: new THREE.Vector2(1, 1) }, uR: { value: 0.09 }, uRule: { value: raw(RULE) },
        uPaper: { value: raw(PAPER) }, uLoaded: { value: 0 }, uFog: { value: new THREE.Vector3(9, 17, 0.7) } },
      vertexShader: SCREEN_VERT, fragmentShader: SCREEN_FRAG, transparent: true, depthWrite: false,
    });
    const screen = new THREE.Mesh(new THREE.PlaneGeometry(1, 1), screenMat);
    screen.renderOrder = -1; screen.frustumCulled = false;
    scene.add(screen);
    shotReady.then((ok) => { if (ok && gl && gl.shotTex === shotTex) { shotTex.needsUpdate = true; screenMat.uniforms.uLoaded.value = 1; wake(); } });
    if (shot.complete && shot.naturalWidth) { shotTex.needsUpdate = true; screenMat.uniforms.uLoaded.value = 1; }
    canvas.addEventListener('webglcontextlost', (e) => { e.preventDefault(); dropGL(); }, { once: true });
    return { renderer, canvas, scene, cards, cardMat, screen, screenMat, atlasTex, shotTex, attrs };
  }
  function dropGL() {
    if (!gl) return;
    const g = gl; gl = null;
    o.onGl?.(false);
    g.cards.geometry.dispose(); g.cardMat.dispose(); g.screen.geometry.dispose(); g.screenMat.dispose(); g.atlasTex.dispose(); g.shotTex.dispose();
    g.renderer.dispose(); g.renderer.forceContextLoss(); g.canvas.remove();
  }

  // ---- size ----
  function resize() {
    const r = o.art.getBoundingClientRect();
    const w = Math.max(1, Math.round(r.width)), h = Math.max(1, Math.round(r.height));
    if (w === W && h === H) return;
    W = w; H = h;
    world = buildWorld(L, W / H, H);
    camera.aspect = W / H; camera.fov = world.fovBase; camera.updateProjectionMatrix();
    gl?.renderer.setSize(W, H, false);
    if (gl) gl.screenMat.uniforms.uSize.value.set(world.sw, world.sh);
    layer.setSize(W, H);
    placeLabels();
    snap = true; wake();
  }

  // ---- state ----
  const rm = matchMedia('(prefers-reduced-motion: reduce)');
  let raf = 0, last = 0, lastDrawn = 0, lastTarget = -1, snap = true, paused = false, frozen: number | null = null, onscreen = true, dead = false;
  let turnAuto = 0, idle = 0, lastSig = '', s = 0, started = false;
  let headingQuietAt = 0, gapWake = 0;
  const pose: CardPose = { p: new THREE.Vector3(), q: new THREE.Quaternion(), s: 1, bend: 0, alpha: 1, fade: 0 };
  const m4 = new THREE.Matrix4(), sc = new THREE.Vector3(), order = Array.from({ length: N }, (_, i) => i);
  const poses = Array.from({ length: N }, () => ({ p: new THREE.Vector3(), q: new THREE.Quaternion(), s: 1, bend: 0, alpha: 1, fade: 0, d: 0 }));
  const chipOff = new THREE.Vector3();

  const progress = () => {
    const r = o.host.getBoundingClientRect(), len = r.height - innerHeight;
    return len > 0 ? Math.min(1, Math.max(0, -r.top / len)) : 0;
  };

  function cancelGapWake() {
    if (gapWake) window.clearTimeout(gapWake);
    gapWake = 0;
  }

  function drawFrame(dt: number) {
    const target = progress(), now = performance.now();
    if (lastTarget >= 0 && lastTarget !== target) {
      headingQuietAt = now + TUNE.labelQuiet;
      cancelGapWake();
    }
    if (now - lastDrawn > TUNE.snapAfter) snap = true;
    if (lastTarget >= 0 && Math.abs(target - lastTarget) > TUNE.jump) snap = true;
    lastDrawn = now; lastTarget = target;
    let st: RailState | null = null;
    if (frozen != null) { s = frozen; cameraAt(world, s, tmp); camera.position.copy(tmp.pos); camera.lookAt(tmp.look); }
    else {
      st = snap || dt <= 0 ? rail.jump(camera, target) : rail.update(camera, target, dt);
      snap = false;
      s = sOf(st);
    }
    // speed cue: FOV widens a little in travel, exact at rest
    if (st && dt > 0 && !rm.matches) fovForSpeed(camera, world.fovBase, st.speed, dt, TUNE.fov);
    else if (camera.fov !== world.fovBase) { camera.fov = world.fovBase; camera.updateProjectionMatrix(); }
    // the ring's turn: on its own (≤ 2.2°/s, fading out as the drum becomes the spiral), and with scroll
    const autoK = (1 - smoothstep(0.9, 1.6, s)) * (paused || frozen != null ? 0 : 1) * (1 - smoothstep(TUNE.idleStop - 2, TUNE.idleStop, idle));
    turnAuto += TUNE.autoTurn * autoK * dt;
    const turn = (frozen != null ? 0 : turnAuto) + TUNE.scrollTurn * Math.min(s, 1.5);
    // cards
    for (let i = 0; i < N; i++) {
      cardAt(world, s, i, turn, pose);
      const P = poses[i]; P.p.copy(pose.p); P.q.copy(pose.q); P.s = pose.s; P.bend = pose.bend; P.alpha = pose.alpha; P.fade = pose.fade;
      P.d = P.p.distanceToSquared(camera.position);
    }
    const [fn, ff, fm] = fogAt(world, s);
    if (gl) {
      order.sort((a, c) => poses[c].d - poses[a].d);   // back to front: the sheets are see-through while they fade
      const A = gl.attrs;
      order.forEach((i, slot) => {
        const P = poses[i];
        m4.compose(P.p, P.q, sc.set(P.s, P.s, P.s)); gl!.cards.setMatrixAt(slot, m4);
        A.iTile.setX(slot, i); A.iAlpha.setX(slot, P.alpha); A.iBend.setX(slot, P.bend * P.s); A.iFade.setX(slot, P.fade);
      });
      gl.cards.instanceMatrix.needsUpdate = true;
      (Object.values(A) as THREE.InstancedBufferAttribute[]).forEach((a) => { a.needsUpdate = true; });
      gl.cardMat.uniforms.uFog.value.set(fn, ff, fm);
      gl.screenMat.uniforms.uFog.value.set(fn, ff, fm);
      gl.screenMat.uniforms.uAlpha.value = screenAlpha(s);
      gl.screen.position.copy(world.S); gl.screen.scale.set(world.sw, world.sh, 1);
      gl.renderer.render(gl.scene, camera);
    }
    camera.updateMatrixWorld();   // the depth gate below reads this frame's view matrix
    const moving = st ? Math.abs(st.target - st.p) > 1e-4 || Math.abs(camera.fov - world.fovBase) > 1e-3 : false;
    // Measure the authored projection even if the last frame recovered its heading.
    if (restingLabel >= 0) placeAuthoredLabel(restingLabel);
    // labels: full at their station, gone by 0.4 of a travel; never shown far from 1:1 (no growth from small, no
    // balloon through the lens)
    labelAnchors.forEach((a, k) => {
      const dk = Math.abs(s - k), depth = layer.depth(a), scale = depth > 0 ? L.D / depth : 0;
      let op = 1 - smoothstep(0.05, 0.4, dk);
      op *= smoothstep(0.78, 0.92, scale) * (1 - smoothstep(1.18, 1.45, scale));
      labelState[k].projected = Math.round(op * 100) / 100;
    });
    // Only scroll, rail position, and camera motion control the handoff. Hover leaves it in place.
    const inGap = st?.phase === 'travel' && labelState.every(({ projected }) => projected <= 0.1);
    const settlingGap = inGap && (st?.turnDegPerS ?? 0) > 0.01;
    const settledInGap = inGap && !moving && !settlingGap;
    const quietRemaining = headingQuietAt - now;
    const resting = settledInGap && quietRemaining <= 0 ? Math.round(s) : -1;
    if (settledInGap && onscreen && quietRemaining > 0) {
      // Check the quiet interval once without keeping the WebGL loop awake.
      if (!gapWake) gapWake = window.setTimeout(() => { gapWake = 0; wake(); }, Math.ceil(quietRemaining));
    } else cancelGapWake();
    if (resting >= 0) {
      const halfFrame = H / (2 * layer.ppu);
      placeLabel(resting, camera.position, camera.quaternion, halfFrame, camera.projectionMatrix.elements[5] * halfFrame);
    }
    labelState.forEach((state, k) => {
      const op = resting >= 0 ? Number(k === resting) : state.projected;
      if (op !== state.opacity) {
        state.opacity = op;
        const el = o.labels[k];
        el.style.opacity = String(op);
        el.style.pointerEvents = op > 0.6 ? 'auto' : 'none';
      }
    });
    setRestingLabel(resting);
    // chips: under their card, at the line-up
    o.chips.forEach((c, j) => {
      const i = chipSlots[j]; if (i < 0) return;
      const P = poses[i];
      chipOff.set(0, -(CARD_H / 2) * P.s - 0.17, 0.02).applyQuaternion(P.q);
      chipAnchors[j].position.copy(P.p).add(chipOff); chipAnchors[j].quaternion.copy(P.q);
      chipAnchors[j].scale.setScalar(L.line.dist / L.D);
      const op = Math.round(P.alpha * (1 - smoothstep(0.12, 0.45, Math.abs(s - 3))) * 100) / 100;
      if (op !== chipState[j].o) { chipState[j].o = op; c.el.style.opacity = String(op); }
    });
    layer.update();
    o.onFrame?.(s, target);
    return moving || settlingGap || autoK > 1e-3;
  }

  function loop(now: number) {
    raf = 0;
    if (dead) return;
    const dt = last ? Math.min(0.05, (now - last) / 1000) : 0;
    last = now;
    const sig = `${Math.round(scrollY)}`;
    if (sig !== lastSig) { lastSig = sig; idle = 0; } else idle += dt;
    const more = drawFrame(dt);
    if (gl && !started) { started = true; requestAnimationFrame(() => o.onGl?.(true)); }
    if (more && onscreen && frozen == null) raf = requestAnimationFrame(loop);
    else last = 0;
  }
  function wake() { if (!raf && !dead && onscreen) raf = requestAnimationFrame(loop); }
  const input = () => { idle = 0; wake(); };

  // ---- lifecycle: on screen (the loop) and near (the context) ----
  const ac = new AbortController(), sig = { signal: ac.signal, passive: true } as const;
  addEventListener('scroll', input, sig);
  addEventListener('pointermove', input, sig);
  addEventListener('keydown', input, sig);
  const ro = typeof ResizeObserver === 'function' ? new ResizeObserver(() => resize()) : null;
  if (ro) ro.observe(o.art); else addEventListener('resize', () => resize(), sig);   // no ResizeObserver: window resize
  const ioScreen = typeof IntersectionObserver === 'function' ? new IntersectionObserver((es) => {
    onscreen = es.some((e) => e.isIntersecting);
    if (onscreen) { snap = true; wake(); }
    else cancelGapWake();
  }) : null;
  ioScreen?.observe(o.host);
  const near = () => {
    if (glFailed || dead) return;
    if (!gl) { gl = makeGL(); if (!gl) { glFailed = true; throw new Error('no webgl'); } started = false; W = 0; resize(); gl.screenMat.uniforms.uSize.value.set(world.sw, world.sh); }
  };
  try { near(); }   // throws without WebGL: the component keeps the stills; nothing of the engine stays behind
  catch (e) {
    dead = true; ac.abort(); ro?.disconnect(); ioScreen?.disconnect(); removers.forEach((r) => r()); layer.dispose();
    o.labels.forEach((el) => { el.style.opacity = ''; el.style.pointerEvents = ''; });
    throw e;
  }
  const ioNear = typeof IntersectionObserver === 'function' ? new IntersectionObserver((es) => {
    const isNear = es.some((e) => e.isIntersecting);
    if (isNear) { try { near(); } catch { /* the stills stay */ } wake(); }
    else dropGL();   // one live WebGL context on the page: the presets helix has its own
  }, { rootMargin: '100% 0px 100% 0px' }) : null;
  ioNear?.observe(o.host);
  resize();

  const api = {
    get ok() { return !!gl; },
    get s() { return s; },
    world: () => world,
    /** freeze at story time s (stills, bakes); null resumes the scroll */
    seek(t: number | null) { frozen = t; snap = true; last = 0; if (raf) { cancelAnimationFrame(raf); raf = 0; } loop(performance.now()); },
    pause(p: boolean) { paused = p; idle = 0; wake(); },
    wake,
    destroy() {
      dead = true; cancelAnimationFrame(raf); ac.abort(); ro?.disconnect(); ioScreen?.disconnect(); ioNear?.disconnect();
      cancelGapWake();
      setRestingLabel(-1);
      dropGL(); removers.forEach((r) => r()); layer.dispose();
      o.labels.forEach((el) => { el.style.opacity = ''; el.style.pointerEvents = ''; });
      o.chips.forEach((c) => { c.el.style.opacity = ''; c.el.style.display = ''; });
      if (dev && (window as unknown as { __fly?: unknown }).__fly === api) delete (window as unknown as { __fly?: unknown }).__fly;
    },
  };
  if (dev) (window as unknown as { __fly?: unknown }).__fly = api;
  loop(performance.now());   // the first frame now: the labels have their transforms before the page switches to them
  return api;
}

function smoothstep(a: number, b: number, v: number) { const t = Math.min(1, Math.max(0, (v - a) / (b - a))); return t * t * (3 - 2 * t); }
