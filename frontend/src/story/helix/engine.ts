// Study helix engine, data-element I8-A8a. No template exists; built from the recipe sources the plan names:
//  - William's sheetwork build (skill-test/sheetwork/site/js/chapters/03-helix.js, the A8a part only, plus the
//    deform / afterimage code of core/scene.js and the maths of core/util.js), ported to TypeScript and to one mesh
//    per cover. The sheetwork chapter harness is NOT used (CLS 1.0); this engine reads native scroll itself.
//  - The A8a numbers in docs/research/33-premotio-like/A-sites.md and A-candidates.jsonl ([M] below).
//  - William's design rules "Landing in the page" for the landing.
// What it does: the 12 covers start as the presets' 3 x 4 index grid, curl into a helix as the stage pins (the camera
// cranes up and back to its station, then never moves), the helix slides up and turns with scroll (position =
// progress x N), the front cover is full strength and the rest wash to a pale duotone; fast scroll opens the helix
// (radius x1.5, spacing x1.4), ripples the cards and leaves a pale afterimage (desktop only); the pointer bows the card
// under it toward you. At the end the covers unwind back into the grid; when the stage releases, each cover's DOM twin
// (its thumbnail in the presets list) takes the grid cell on the same frame and flies, scroll-owned, into its own row
// (never beside another row, never over text: see 4 in frame()).
// Everything is a function of scrollY, so stopping holds it and reversing plays it back.
import type * as T from 'three';

type Three = typeof T;

// ---- numbers: [M] measured on A8a (A-sites.md / A-candidates.jsonl), [S] from sheetwork 03-helix.js, [E] ours ----
export const HX = {
  turns: 2,          // [E] 12 covers, 60 deg apart (A8a: 21 cards on 5 turns, 86 deg); more turns leaves gaps
  arc: 0.62,         // [E] card width as an arc of the helix, rad (A8a: 1 rad). R = card width / arc
  rise: 0.36,        // [E] vertical step per card, card height 1.333 (A8a 0.8 per card for a 1.95 card at 4.2 per turn)
  fov: 40,           // [E] A8a fov 70 at 2.5 R; 40 keeps the type on the side covers less stretched
  fit: 0.38,         // [M 0.42] helix radius / half the view width at the axis (desktop); ours a little narrower
  fitPhone: 0.84,    // [S 0.85] portrait: the helix nearly fills the width
  // scroll, in pin heights (100svh)
  entryFrom: -0.3, entryTo: 0.5,    // grid -> helix as the stage pins (A8a: the row curls into the helix)
  travelFrom: 0.55,  // position 0 here
  perCard: 0.28,     // [E] A8a 1 screen per card; 12 covers are a section of a page, not a site
  gatherGap: 0.12, gather: 0.8, hold: 0.26,   // helix -> grid, then a held grid before the release
  spread: 0.5,       // per-card stagger of the curl and the unwind
  arcOut: 0.7,       // cards come toward you on the way in and out of the helix (world units)
  // velocity
  velK: 3,           // [M] l = clamp(|v| / 3); ours in pin heights per second
  openLambda: 9,     // [M] lerp 0.15 per frame
  openR: 0.5,        // [M] radius 2 -> 3
  openSpace: 0.4,    // [M] spacing 1 -> 1.4
  ripple: 0.14,      // [S] curl per unit of signed velocity (A8a: a +-1.5 sine ripple)
  trailMax: 0.5,     // [S 0.6] afterimage kept per frame at full opening (A8a damp up to 0.9). Desktop only
  bulge: 0.26,       // [S 0.32] the card under the pointer bows toward you (A8a: a Gaussian bulge 0.5)
  // colour (light theme: the rest wash toward the paper, A8a's dark duotone inverted)
  inkFloor: 0.08, inkFall: 0.8, washMax: 0.42, orient: 0.22,
  // camera entry crane (owner round 2: "camera movements"); a still camera from the end of the curl on
  camStartZ: 0.8, camStartY: -1.15, camStartLook: -0.55,
  // landing (4 in frame())
  shrink: 0.6,       // lane: pin heights of scroll for the grid to shrink into the list's cover column after the release
  dealOut: 0.4,      // deal: pin heights of scroll for the grid to slide off the right edge with the stage
  landAt: 0.5,       // a row has landed when its slots' top reaches this share of the viewport height
  landSpan: 0.42,    // the last approach, from this much lower (viewport heights): the covers come in as the row does
  hover: 0.04,       // lane: how far above (viewport heights) and right of its slots a row's covers ride in, at most
  edge: 24,          // lane: px between the bottom edge and the first row's covers while they wait for it
};
export const runScreens = () => 1 + HX.travelFrom + 11 * HX.perCard + HX.gatherGap + HX.gather + HX.hold; // runway, in 100svh

const clamp = (x: number, a = 0, b = 1) => Math.min(b, Math.max(a, x));
const lerp = (a: number, b: number, t: number) => a + (b - a) * t;
const remap = (x: number, a: number, b: number) => clamp((x - a) / (b - a));
const smoothstep = (a: number, b: number, x: number) => { const t = remap(x, a, b); return t * t * (3 - 2 * t); };
const inOut = (t: number, k = 2.1) => (t < 0.5 ? Math.pow(2 * t, k) / 2 : 1 - Math.pow(2 * (1 - t), k) / 2);
const damp = (x: number, target: number, lambda: number, dt: number) => lerp(x, target, 1 - Math.exp(-lambda * dt));
const stagger = (u: number, rank: number, spread: number) => clamp((u - rank * spread) / Math.max(1e-6, 1 - spread));

// ---- shaders (sheetwork core/scene.js DEFORM + POSTER, per-mesh uniforms instead of instance attributes) ----
const VERT = /* glsl */`
uniform vec2 uSize; uniform float uBend; uniform float uCurl; uniform vec3 uCamFwd;
varying vec2 vUv; varying float vShade; varying float vFacing;
// bend = signed curvature 1/R about the card's vertical axis (> 0 wraps the edges back: outside of the helix);
// curl = half-sine bow across the width (> 0 pushes the middle back, < 0 bulges it toward you)
vec3 deform(vec2 st) {
  vec2 q = (st - 0.5) * uSize;
  vec3 p = vec3(q, 0.0);
  if (abs(uBend) > 1e-5) { float a = q.x * uBend; p.x = sin(a) / uBend; p.z = -(1.0 - cos(a)) / uBend; }
  p.z -= uCurl * sin(3.14159265 * st.x);
  return p;
}
void main() {
  vUv = uv;
  vec3 p = deform(uv);
  vec3 n = normalize(cross(deform(uv + vec2(0.01, 0.0)) - p, deform(uv + vec2(0.0, 0.01)) - p));
  vShade = 0.86 + 0.14 * n.z;                       // 1 when flat
  vFacing = dot(normalize(mat3(modelMatrix) * n), -uCamFwd);
  gl_Position = projectionMatrix * viewMatrix * modelMatrix * vec4(p, 1.0);
}`;
const FRAG = /* glsl */`
uniform sampler2D uTex; uniform float uInk, uWash, uAlpha, uEdge, uOrient, uDpr;
uniform vec3 uPaper, uGround, uDuoA, uDuoB, uRule;
varying vec2 vUv; varying float vShade; varying float vFacing;
void main() {
  vec3 c;
  if (gl_FrontFacing) {
    c = texture2D(uTex, vUv).rgb;
    float l = dot(c, vec3(0.299, 0.587, 0.114));
    c = mix(mix(uDuoA, uDuoB, l), c, uInk);          // A8a: only the front card in full colour
    if (uEdge > 0.5) {                                 // pale covers: a 1 css px rule inside the edge (the DOM twin's outline)
      float e = min(min(vUv.x, 1.0 - vUv.x) / max(fwidth(vUv.x), 1e-6), min(vUv.y, 1.0 - vUv.y) / max(fwidth(vUv.y), 1e-6));
      c = mix(uRule, c, clamp(e - uDpr + 0.5, 0.0, 1.0));
    }
  } else {
    c = mix(uPaper, texture2D(uTex, vec2(1.0 - vUv.x, vUv.y)).rgb, 0.12) * 0.95;   // the back of the sheet
  }
  c *= vShade * mix(1.0, 0.72 + 0.28 * abs(vFacing), uOrient);
  c = mix(c, uGround, uWash);
  gl_FragColor = vec4(c * uAlpha, uAlpha);           // premultiplied over the page ground
}`;
const FS_VERT = /* glsl */`varying vec2 vUv; void main() { vUv = uv; gl_Position = vec4(position.xy, 0.0, 1.0); }`;
const TRAIL_FRAG = /* glsl */`
uniform sampler2D tNew, tOld; uniform float uDamp; varying vec2 vUv;
void main() { vec4 n = texture2D(tNew, vUv), o = texture2D(tOld, vUv) * uDamp; gl_FragColor = n + o * (1.0 - n.a); }`;
const COPY_FRAG = /* glsl */`uniform sampler2D tSrc; varying vec2 vUv; void main() { gl_FragColor = texture2D(tSrc, vUv); }`;

type Pose = { p: T.Vector3; q: T.Quaternion; w: number; h: number; bend: number; curl: number; ink: number; wash: number; alpha: number };
type Rect = { x: number; y: number; w: number; h: number };

export type HelixParts = {
  THREE: Three;
  run: HTMLElement;              // the tall runway; the pin sticks inside it
  pin: HTMLElement;              // sticky 100svh stage: canvas host, pointer area
  stage: HTMLElement;            // where the canvas goes (absolute, inset 0 in the pin)
  cells: HTMLElement[];          // the 3 x 4 index grid in the pin, STUDIES order (measured, never drawn)
  covers: HTMLCanvasElement[];   // master covers, STUDIES order
  pale: boolean[];               // covers on the page ground get a 1 px rule
  pockets: (HTMLElement | null)[];   // thumbnail slots in the presets list, STUDIES order (null: no landing)
  fliers: HTMLCanvasElement[];   // the thumbnails' flying twins: always position: fixed (CLS 0), painted the same
  flierW: number;                // their css width; scale = width / flierW
  watch: Element[];              // the loop runs while any of these is near the viewport
  label: string;                 // the canvas's accessible name
  onFront(i: number): void;      // front cover changed (-1: the grid)
};
export type Helix = { go(): void; destroy(): void };

export function startHelix(P: HelixParts): Helix | null {
  const { THREE } = P;
  const N = P.covers.length;
  // probe first: three.js logs console errors when it cannot get a context (no WebGL: the painted grid stays, quietly)
  try {
    const probe = document.createElement('canvas');
    const gl = probe.getContext('webgl2') || probe.getContext('webgl');
    if (!gl) return null;
    gl.getExtension('WEBGL_lose_context')?.loseContext();
  } catch { return null; }
  const canvas = document.createElement('canvas');
  canvas.className = 'st-hx-canvas';
  canvas.setAttribute('role', 'img');
  canvas.setAttribute('aria-label', P.label);
  let renderer: T.WebGLRenderer;
  try {
    renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true, premultipliedAlpha: true, powerPreference: 'high-performance' });
  } catch { return null; }
  if (!renderer.getContext()) { renderer.dispose(); return null; }
  P.stage.appendChild(canvas);
  renderer.setClearColor(0x000000, 0);
  renderer.toneMapping = THREE.NoToneMapping;

  // dev only: ?hx=perCard:0.3,fit:0.4 (every number above is tunable)
  if (process.env.NODE_ENV !== 'production') {
    for (const kv of (new URLSearchParams(location.search).get('hx') || '').split(',')) {
      const [k, v] = kv.split(':'); if (k && v && k in HX) (HX as Record<string, number>)[k] = Number(v);
    }
  }

  const raw = (hex: string) => new THREE.Color().setHex(parseInt(hex.slice(1), 16), THREE.LinearSRGBColorSpace);
  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(HX.fov, 1, 0.05, 200);
  const camFwd = new THREE.Vector3(0, 0, -1);
  const shared = {
    uCamFwd: { value: camFwd }, uDpr: { value: 1 }, uOrient: { value: HX.orient },
    uPaper: { value: raw('#fcfdfe') }, uGround: { value: raw('#f4f6fa') }, uRule: { value: raw('#cad4e6') },
    uDuoA: { value: raw('#121a2c') }, uDuoB: { value: raw('#f4f6fa') },
  };
  const geo = new THREE.PlaneGeometry(1, 1, 24, 32);
  const CW = 1, CH = 4 / 3;            // card, world units (COVER_RATIO)
  const R = CW / HX.arc;
  const blank = (): Pose => ({ p: new THREE.Vector3(), q: new THREE.Quaternion(), w: CW, h: CH, bend: 0, curl: 0, ink: 1, wash: 0, alpha: 1 });
  const maxAniso = renderer.capabilities.getMaxAnisotropy();
  const cards = P.covers.map((cover, i) => {
    const tex = new THREE.CanvasTexture(cover);
    tex.colorSpace = THREE.NoColorSpace; tex.generateMipmaps = true; tex.minFilter = THREE.LinearMipmapLinearFilter;
    tex.anisotropy = Math.min(8, maxAniso);
    const uniforms = {
      ...shared, uTex: { value: tex }, uSize: { value: new THREE.Vector2(CW, CH) }, uBend: { value: 0 }, uCurl: { value: 0 },
      uInk: { value: 1 }, uWash: { value: 0 }, uAlpha: { value: 1 }, uEdge: { value: P.pale[i] ? 1 : 0 },
    };
    const mat = new THREE.ShaderMaterial({
      uniforms, vertexShader: VERT, fragmentShader: FRAG, side: THREE.DoubleSide, transparent: true, depthWrite: true, depthTest: true,
      blending: THREE.CustomBlending, blendSrc: THREE.OneFactor, blendDst: THREE.OneMinusSrcAlphaFactor,
      blendSrcAlpha: THREE.OneFactor, blendDstAlpha: THREE.OneMinusSrcAlphaFactor,
    });
    const mesh = new THREE.Mesh(geo, mat);
    mesh.frustumCulled = false;
    scene.add(mesh);
    return { mesh, mat, tex, uniforms, out: blank(), a: blank(), b: blank(), bul: 0 };
  });

  // ---- afterimage (sheetwork core/scene.js trail): new frame over the old one, kept at uDamp per frame ----
  let trailAmt = 0, rtNew: T.WebGLRenderTarget | null = null, rtA: T.WebGLRenderTarget | null = null, rtB: T.WebGLRenderTarget | null = null;
  const fsGeo = new THREE.PlaneGeometry(2, 2);
  const fsCam = new THREE.OrthographicCamera(-1, 1, 1, -1, 0, 1);
  const trailMat = new THREE.ShaderMaterial({ uniforms: { tNew: { value: null }, tOld: { value: null }, uDamp: { value: 0 } }, vertexShader: FS_VERT, fragmentShader: TRAIL_FRAG, depthTest: false, depthWrite: false });
  const copyMat = new THREE.ShaderMaterial({ uniforms: { tSrc: { value: null } }, vertexShader: FS_VERT, fragmentShader: COPY_FRAG, depthTest: false, depthWrite: false,
    transparent: true, blending: THREE.CustomBlending, blendSrc: THREE.OneFactor, blendDst: THREE.OneMinusSrcAlphaFactor, blendSrcAlpha: THREE.OneFactor, blendDstAlpha: THREE.OneMinusSrcAlphaFactor });
  const fsQuad = new THREE.Mesh(fsGeo, trailMat);
  const fsScene = new THREE.Scene(); fsScene.add(fsQuad);
  const dropTrailTargets = () => { rtNew?.dispose(); rtA?.dispose(); rtB?.dispose(); rtNew = rtA = rtB = null; };
  function makeTrailTargets() {
    const s = renderer.getDrawingBufferSize(new THREE.Vector2());
    const mk = () => new THREE.WebGLRenderTarget(s.x, s.y, { depthBuffer: true });
    dropTrailTargets(); rtNew = mk(); rtA = mk(); rtB = mk();
    for (const r of [rtA, rtB]) { renderer.setRenderTarget(r); renderer.clear(); }
    renderer.setRenderTarget(null);
  }
  function setTrail(a: number) {
    const v = clamp(a, 0, 0.92);
    if (v <= 0.001 && trailAmt > 0.001 && rtA && rtB) { for (const r of [rtA, rtB]) { renderer.setRenderTarget(r); renderer.clear(); } renderer.setRenderTarget(null); }
    trailAmt = v;
  }
  function render() {
    camera.getWorldDirection(camFwd);
    if (trailAmt <= 0.001) { renderer.setRenderTarget(null); renderer.clear(); renderer.render(scene, camera); return; }
    if (!rtA || !rtB || !rtNew) makeTrailTargets();
    renderer.setRenderTarget(rtNew); renderer.clear(); renderer.render(scene, camera);
    trailMat.uniforms.tNew.value = rtNew!.texture; trailMat.uniforms.tOld.value = rtA!.texture; trailMat.uniforms.uDamp.value = trailAmt;
    fsQuad.material = trailMat; renderer.setRenderTarget(rtB); renderer.render(fsScene, fsCam);
    copyMat.uniforms.tSrc.value = rtB!.texture; fsQuad.material = copyMat;
    renderer.setRenderTarget(null); renderer.clear(); renderer.render(fsScene, fsCam);
    [rtA, rtB] = [rtB, rtA];
  }

  // ---- layout (measured on resize; nothing here is read per frame) ----
  let pinW = 1, pinH = 1, runH = 1, D = 8, dGrid = 4, phone = false, dpr = Math.min(2, window.devicePixelRatio || 1);
  let cells: Rect[] = [];
  const canLand = P.pockets.every(Boolean) && P.fliers.length === N;
  // the list's strips (each row's slots, in document order), each cover's row and column there, and the landing mode
  let strips: HTMLElement[] = [], slotRow: number[] = [], slotCol: number[] = [], lane = false;
  function measureList() {
    if (!canLand) return;
    strips = [...new Set(P.pockets.map((el) => el!.parentElement as HTMLElement))]
      .sort((a, b) => (a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING ? -1 : 1));
    slotRow = P.pockets.map((el) => strips.indexOf(el!.parentElement as HTMLElement));
    slotCol = P.pockets.map((el) => Array.prototype.indexOf.call(el!.parentElement!.children, el));
    // lane: no text above the first row's covers stands in their column (wide: the list's last column holds only the
    // covers), so they can come down it. Otherwise (tablet, phone: the covers sit in the text column) they are dealt in
    // from the right edge, along their own row.
    const a = strips[0]?.getBoundingClientRect(), sec = strips[0]?.closest('section');
    lane = !!a && !!sec && ![...sec.querySelectorAll<HTMLElement>('h1, h2, h3, p, a, span, q')].some((el) => {
      if (strips.some((st) => st.contains(el))) return false;
      const r = el.getBoundingClientRect();
      if (r.width < 2 || r.height < 2 || r.top >= a.top - 1) return false;   // screen-reader text; level with or below
      return r.right > a.left - 8 && r.left < a.right + 8;
    });
  }
  function measure() {
    pinW = Math.max(1, P.pin.clientWidth); pinH = Math.max(1, P.pin.clientHeight); runH = P.run.offsetHeight;
    phone = pinW / pinH < 1 || pinW < 700;
    renderer.setPixelRatio(dpr); renderer.setSize(pinW, pinH, false);
    shared.uDpr.value = renderer.getPixelRatio();
    const pr = P.pin.getBoundingClientRect();
    cells = P.cells.map((c) => { const r = c.getBoundingClientRect(); return { x: r.left - pr.left, y: r.top - pr.top, w: r.width, h: r.height }; });
    // the helix axis is the grid's centre (CSS places the grid; one source for both formations)
    let x0 = Infinity, x1 = -Infinity, y0 = Infinity, y1 = -Infinity;
    for (const c of cells) { x0 = Math.min(x0, c.x); x1 = Math.max(x1, c.x + c.w); y0 = Math.min(y0, c.y); y1 = Math.max(y1, c.y + c.h); }
    const ax = cells.length ? (x0 + x1) / 2 / pinW : 0.5, ay = cells.length ? (y0 + y1) / 2 / pinH : 0.5;
    camera.aspect = pinW / pinH;
    camera.setViewOffset(pinW, pinH, (0.5 - ax) * pinW, (0.5 - ay) * pinH, pinW, pinH);
    const tanH = Math.tan((HX.fov * Math.PI) / 360);
    D = R / ((phone ? HX.fitPhone : HX.fit) * tanH * camera.aspect);
    dGrid = Math.max(1, D - R - 0.35);
    if (rtA) makeTrailTargets();
    measureList();
    dirty = true;
  }

  // ---- poses ----
  const Y = new THREE.Vector3(0, 1, 0), v3 = new THREE.Vector3(), dir = new THREE.Vector3();
  const corners: [number, number][] = [[-0.5, 0.5], [0.5, 0.5], [0.5, -0.5], [-0.5, -0.5]];
  function helixPose(i: number, pos: number, open: number, rip: number, bul: number, o: Pose) {
    const u = i - pos;
    const th = u * ((Math.PI * 2 * HX.turns) / N) * (1 + HX.openSpace * open);
    const Rr = R * (1 + HX.openR * open);
    o.p.set(Math.sin(th) * Rr, -HX.rise * u, Math.cos(th) * Rr);
    o.q.setFromAxisAngle(Y, th);
    o.w = CW; o.h = CH; o.bend = 1 / Rr; o.alpha = 1;
    const lit = Math.exp(-HX.inkFall * u * u) * (1 - 0.6 * smoothstep(0.08, 0.5, open));
    o.ink = HX.inkFloor + (1 - HX.inkFloor) * lit;
    o.wash = HX.washMax * (1 - lit);
    o.curl = HX.ripple * rip - HX.bulge * bul;
  }
  // a camera-facing card that covers the pin rect r exactly, dGrid in front of the live camera
  function gridPose(r: Rect, o: Pose) {
    v3.set(((r.x + r.w / 2) / pinW) * 2 - 1, -(((r.y + r.h / 2) / pinH) * 2 - 1), 0.5).unproject(camera);
    dir.copy(v3).sub(camera.position).normalize();
    o.p.copy(camera.position).addScaledVector(dir, dGrid / dir.dot(camFwd));
    o.q.copy(camera.quaternion);
    const wpp = (2 * dGrid * Math.tan((camera.fov * Math.PI) / 360)) / pinH;
    o.w = r.w * wpp; o.h = r.h * wpp; o.bend = 0; o.curl = 0; o.ink = 1; o.wash = 0; o.alpha = 1;
  }
  function mix(o: Pose, a: Pose, b: Pose, t: number) {
    o.p.lerpVectors(a.p, b.p, t).addScaledVector(camFwd, -HX.arcOut * Math.sin(Math.PI * t));
    o.q.slerpQuaternions(a.q, b.q, t);
    o.w = lerp(a.w, b.w, t); o.h = lerp(a.h, b.h, t); o.bend = lerp(a.bend, b.bend, t); o.curl = lerp(a.curl, b.curl, t);
    o.ink = lerp(a.ink, b.ink, t); o.wash = lerp(a.wash, b.wash, t); o.alpha = lerp(a.alpha, b.alpha, t);
  }
  // the camera: cranes up and back to its station while the grid curls into the helix, then stays still (A8a)
  function placeCamera(s: number) {
    const k = inOut(remap(s, HX.entryFrom, HX.entryTo), 1.8);
    camera.position.set(0, lerp(HX.camStartY, 0, k), D * lerp(HX.camStartZ, 1, k));
    camera.up.set(0, 1, 0);
    camera.lookAt(0, lerp(HX.camStartLook, 0, k), 0);
    camera.updateMatrixWorld(true);
    camera.updateProjectionMatrix();
    camera.getWorldDirection(camFwd);
  }

  // ---- pointer (bulge) ----
  const ac = new AbortController();
  const ptr = { x: 0, y: 0, inside: false };
  const onPtr = (e: PointerEvent) => {
    if (e.pointerType !== 'mouse') { ptr.inside = false; return; }
    ptr.x = e.clientX; ptr.y = e.clientY; ptr.inside = true; kick();
  };
  P.pin.addEventListener('pointermove', onPtr, { passive: true, signal: ac.signal });   // never prevents anything
  P.pin.addEventListener('pointerleave', () => { ptr.inside = false; kick(); }, { passive: true, signal: ac.signal });
  const inQuad = (x: number, y: number, q: number[][]) => {
    let sign = 0;
    for (let k = 0; k < 4; k++) {
      const [ax, ay] = q[k], [bx, by] = q[(k + 1) % 4];
      const c = (bx - ax) * (y - ay) - (by - ay) * (x - ax);
      if (Math.abs(c) < 1e-9) continue;
      const sg = c > 0 ? 1 : -1;
      if (!sign) sign = sg; else if (sg !== sign) return false;
    }
    return true;
  };
  function hoverCard(px: number, py: number) {
    let best = Infinity, hit = -1;
    const nrm = new THREE.Vector3();
    for (let i = 0; i < N; i++) {
      const o = cards[i].out;
      nrm.set(0, 0, 1).applyQuaternion(o.q);
      if (o.alpha < 0.5 || -nrm.dot(camFwd) < 0.25) continue;
      const z = v3.copy(o.p).sub(camera.position).dot(camFwd);
      if (z > best || z < camera.near) continue;
      const q = corners.map(([sx, sy]) => {
        v3.set(sx * o.w, sy * o.h, 0).applyQuaternion(o.q).add(o.p).project(camera);
        return [((v3.x + 1) / 2) * pinW, ((1 - v3.y) / 2) * pinH];
      });
      if (inQuad(px, py, q)) { best = z; hit = i; }
    }
    return hit;
  }

  // ---- the loop: runs while the runway or the presets list is near the viewport ----
  let raf = 0, last = performance.now(), dirty = true, dead = false;
  let lastY = NaN, velS = 0, open = 0, rip = 0, front = -2, lastS = NaN, slow = 0, slowWindow = 0;
  const seen = new Set<Element>();
  const pocketState: string[] = new Array(N).fill('');
  const thumbTf: string[] = new Array(N).fill('');
  const visState: boolean[] = new Array(N).fill(true);
  let started = false;
  function kick() { if (!raf && !dead && started) raf = requestAnimationFrame(frame); }

  function frame(now: number) {
    raf = 0;
    if (dead) return;
    const dt = clamp((now - last) / 1000, 1 / 240, 1 / 20); last = now;
    // 1 reads (layout) before any write
    const rr = P.run.getBoundingClientRect();
    const vh = window.innerHeight;
    const y = -rr.top, s = y / pinH, relY = runH - pinH;
    const landingNear = canLand && y > relY - pinH * 0.5 && y < relY + vh * 8;
    const slotRects = landingNear ? P.pockets.map((el) => el!.getBoundingClientRect()) : null;
    const pinTop = Math.min(Math.max(rr.top, 0), rr.bottom - pinH);   // entering: > 0; pinned: 0; released: < 0
    const pinVisible = pinTop < vh && pinTop + pinH > 0;

    // 2 scroll velocity in pin heights per second (A8a: velocity opens the helix)
    let v = 0;
    if (!Number.isNaN(lastY)) { const dy = y - lastY; v = Math.abs(dy) > pinH * 1.5 ? 0 : dy / pinH / dt; }
    lastY = y;
    velS = lerp(velS, clamp(v, -12, 12), 1 - Math.exp(-12 * dt));
    const vel = Math.abs(velS) < 1e-3 ? 0 : velS;
    const travelTo = HX.travelFrom + (N - 1) * HX.perCard, gFrom = travelTo + HX.gatherGap, gTo = gFrom + HX.gather;
    const aw = smoothstep(HX.travelFrom - 0.12, HX.travelFrom + 0.06, s) * (1 - smoothstep(travelTo - 0.12, travelTo + 0.02, s));
    const tgtOpen = clamp(Math.abs(vel) / HX.velK) * aw, tgtRip = clamp(vel / HX.velK, -1, 1) * aw;
    open = Math.abs(tgtOpen - open) < 1e-4 ? tgtOpen : damp(open, tgtOpen, HX.openLambda, dt);
    rip = Math.abs(tgtRip - rip) < 1e-4 ? tgtRip : damp(rip, tgtRip, HX.openLambda, dt);
    setTrail(!phone && pinVisible ? HX.trailMax * smoothstep(0.1, 0.75, open) : 0);

    // 3 camera, then poses
    placeCamera(s);
    const pos = clamp((s - HX.travelFrom) / HX.perCard, 0, N - 1);
    let hover = -1;
    if (ptr.inside && pinVisible && aw > 0.5) hover = hoverCard(ptr.x, ptr.y - pinTop);
    let busy = Math.abs(open - tgtOpen) > 1e-4 || Math.abs(rip - tgtRip) > 1e-4 || trailAmt > 0;
    for (let i = 0; i < N; i++) {
      const c = cards[i];
      const tb = i === hover ? 1 : 0;
      c.bul = Math.abs(tb - c.bul) < 1e-3 ? tb : damp(c.bul, tb, 10, dt);
      if (c.bul !== tb) busy = true;
      helixPose(i, pos, open, rip, c.bul, c.a);
      if (!cells[i]) { mix(c.out, c.a, c.a, 0); continue; }
      gridPose(cells[i], c.b);
      // grid weight: 1 in the grid, 0 on the helix. In: card 0 first. Out: the front card (11) first.
      const tIn = 1 - inOut(stagger(remap(s, HX.entryFrom, HX.entryTo), i / (N - 1), HX.spread));
      const tOut = inOut(stagger(remap(s, gFrom, gTo), (N - 1 - i) / (N - 1), HX.spread));
      const g = s < (HX.entryTo + gFrom) / 2 ? tIn : tOut;
      mix(c.out, c.a, c.b, g);
    }
    // 4 the landing (DOM twins): before the release the cover is in the canvas and its thumbnail waits; from the
    // release its thumbnail takes the grid cell on the same frame and flies into its own row, scroll-owned both ways
    const shown: boolean[] = new Array(N).fill(true);
    const tf: string[] = new Array(N).fill('');
    const st: string[] = new Array(N).fill('');
    if (canLand) {
      // The flying twin is a fixed canvas painted like the thumbnail (P.fliers): placed in viewport px it never
      // judders against the page's own scroll, and its layout box never moves (CLS 0); the thumbnail waits, hidden.
      // A cover is only ever beside its own row: it rides in with its row and lands as the row reaches the landing
      // line (HX.landAt), so it is never left waiting beside another row while the list scrolls under it, and never
      // over text. Two ways, by the list's layout (measureList):
      //  lane (wide: the list's last column holds nothing but the covers): the grid rises with the stage while it
      //    shrinks and slides into that column, then comes down it (one progress for all twelve, so no paths cross).
      //    The first row waits at the bottom edge for its slots; the other rows go on below the edge and come back up
      //    with their own rows. Each row rides in a little above and right of its slots and settles into them.
      //  deal (tablet, phone: the covers share the text column): the grid rides off with the stage, sliding out at
      //    the right edge; each row's four covers come back in from that edge along their own row, into their slots.
      const out = (lane ? HX.shrink : HX.dealOut) * pinH;
      const u = remap(y, relY, relY + out);
      const L = HX.landAt * vh, span = HX.landSpan * vh, vw = pinW;
      const rowLeft: number[] = [], rowRight: number[] = [], rowTop: number[] = [];
      if (slotRects) slotRects.forEach((r, i) => {
        const k = slotRow[i];
        rowLeft[k] = Math.min(rowLeft[k] ?? Infinity, r.left); rowRight[k] = Math.max(rowRight[k] ?? -Infinity, r.right);
        rowTop[k] = Math.min(rowTop[k] ?? Infinity, r.top);
      });
      for (let i = 0; i < N; i++) {
        if (y < relY) { st[i] = 'away'; continue; }
        shown[i] = false;
        if (!slotRects || !cells[i]) { st[i] = ''; continue; }
        const sr = slotRects[i], cell = cells[i], row = slotRow[i], col = slotCol[i];
        const yEnd = Math.max(relY + out, sr.top - rr.top - L);   // landed from here on: the thumbnail shows
        if (y >= yEnd) { st[i] = ''; continue; }
        const k = smoothstep(L, L + span, sr.top);                // 1 while the row is low, 0 at the landing line
        const pageY = cell.y - (y - relY);                         // the cell as it leaves with the stage
        let x: number, yy: number, w: number;
        if (lane) {
          const gap = rowTop[1] !== undefined ? rowTop[1] - rowTop[0] - sr.height : vh;
          const dy = k * Math.min(HX.hover * vh, 0.3 * Math.max(0, gap));
          const dx = k * Math.max(0, Math.min(HX.hover * vh, 0.5 * sr.width, vw - rowRight[row] - 10));
          let to = sr.top - dy;
          if (row === 0) to = Math.min(to, vh - HX.edge - sr.height);
          // x leads (clear of the stage's caption under the grid before the covers move down the page), the right-hand
          // column first so none overtakes; the descent starts early enough that the rising stage never lifts them
          // under the header
          const ex = inOut(remap(u, (3 - col) * 0.02, 0.25 + (3 - col) * 0.02), 2), ey = inOut(remap(u, 0.12, 1), 1.5);
          x = lerp(cell.x, sr.left + dx, ex); w = lerp(cell.w, sr.width, ex); yy = lerp(pageY, to, ey);
        } else {
          const off = vw + 16 - rowLeft[row];                     // the row's strip, just past the right edge
          if (u < 1) {
            const ex = inOut(remap(u, (3 - col) * 0.06, 0.82 + (3 - col) * 0.06), 2);
            x = lerp(cell.x, sr.left + off, ex); w = lerp(cell.w, sr.width, ex); yy = pageY;
          } else { x = sr.left + inOut(k, 1.6) * off; w = sr.width; yy = sr.top; }
        }
        st[i] = 'fly';
        tf[i] = `translate3d(${x.toFixed(2)}px, ${yy.toFixed(2)}px, 0) scale(${(w / P.flierW).toFixed(4)})`;
      }
    }

    // 5 writes: DOM (only on change), then the canvas
    for (let i = 0; i < N; i++) {
      if (!canLand) break;
      if (pocketState[i] !== st[i]) {
        const el = P.pockets[i]!;
        el.classList.toggle('is-away', st[i] === 'away');
        el.classList.toggle('is-flying', st[i] === 'fly');
        pocketState[i] = st[i];
      }
      if (thumbTf[i] !== tf[i]) {
        const t = P.fliers[i];
        t.style.transform = tf[i]; t.style.visibility = tf[i] ? 'visible' : 'hidden'; thumbTf[i] = tf[i];
        // the pale covers' 1 px rule stays 1 px under the flight's scale (the WebGL twin draws it 1 px at any size)
        if (P.pale[i]) { const m = /scale\(([\d.]+)\)/.exec(tf[i]); t.style.outlineWidth = m ? `${(1 / Number(m[1])).toFixed(3)}px` : ''; }
      }
    }
    const f = s > gFrom + HX.gather * 0.15 ? -1 : Math.round(pos);
    if (f !== front) { front = f; P.onFront(f); }
    let visChanged = false;
    for (let i = 0; i < N; i++) if (visState[i] !== shown[i]) { visState[i] = shown[i]; visChanged = true; }
    if (pinVisible && (dirty || busy || visChanged || s !== lastS)) {
      for (let i = 0; i < N; i++) {
        const c = cards[i], o = c.out;
        c.mesh.visible = shown[i] && o.alpha > 0.002;
        c.mesh.position.copy(o.p); c.mesh.quaternion.copy(o.q);
        c.uniforms.uSize.value.set(o.w, o.h);
        c.uniforms.uBend.value = o.bend; c.uniforms.uCurl.value = o.curl;
        c.uniforms.uInk.value = clamp(o.ink); c.uniforms.uWash.value = clamp(o.wash); c.uniforms.uAlpha.value = clamp(o.alpha);
      }
      render();
      dirty = false; lastS = s;
      // adaptive pixel ratio: many slow frames in a 3 s window steps down once (performance.md)
      slowWindow += dt; if (dt > 0.028) slow++;
      if (slowWindow > 3) { if (slow > 40 && dpr > 1.25) { dpr = 1.25; measure(); } slow = 0; slowWindow = 0; }
    }
    if (seen.size || busy) kick();
  }

  // nothing runs until go(): the caller reserves the runway first (CLS), so every measure sees the live layout
  let io: IntersectionObserver | null = null, ro: ResizeObserver | null = null;
  return {
    go() {
      if (started || dead) return;
      started = true;
      io = new IntersectionObserver((es) => {
        for (const e of es) { if (e.isIntersecting) seen.add(e.target); else seen.delete(e.target); }
        kick();   // one frame either way: leaving writes the final state
      }, { rootMargin: '30% 0px 30% 0px' });
      P.watch.forEach((el) => io!.observe(el));
      ro = new ResizeObserver(() => { measure(); kick(); });
      ro.observe(P.pin); ro.observe(P.run);
      window.addEventListener('resize', () => { measure(); kick(); }, { passive: true, signal: ac.signal });
      window.addEventListener('scroll', kick, { passive: true, signal: ac.signal });
      measure();
      kick();
    },
    destroy() {
      dead = true;
      cancelAnimationFrame(raf); raf = 0;
      ac.abort(); io?.disconnect(); ro?.disconnect();
      for (const c of cards) { scene.remove(c.mesh); c.mat.dispose(); c.tex.dispose(); }
      geo.dispose(); fsGeo.dispose(); trailMat.dispose(); copyMat.dispose(); dropTrailTargets();
      renderer.dispose(); renderer.forceContextLoss();
      canvas.remove();
      P.pockets.forEach((el) => el?.classList.remove('is-away', 'is-flying'));
      P.fliers.forEach((t) => { t.style.transform = ''; t.style.visibility = 'hidden'; t.style.outlineWidth = ''; });
    },
  };
}
