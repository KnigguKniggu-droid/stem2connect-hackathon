// Real HTML riding 3D surfaces (William's own earlier work, William's design rules "Real HTML on 3D surfaces").
// Vendored for the STEM2Connect story hero. Local patches, marked "st-patch":
//   - adopt: the view and the root (the camera element) are rendered by React in place; nothing is re-parented, so
//     React's reconciliation (and Strict Mode's double effect) never meets a node it didn't put there;
//   - no sizing: a label keeps its CSS box (the copy's own width and font sizes); the matrix carries position and
//     rotation only. With ppu = perspective px / distance, a label at that distance square-on renders at 1:1;
//   - `origin` per label: 'center' (translate(-50%, -50%)) or 'top' (translate(-50%, -100%): this translate runs in the
//     camera element's y-up space, so -100% puts the label's top edge on the anchor), so a label can hang from its
//     top edge (copy above a picture keeps its top line where it was put, whatever its height);
//   - no backface cull here: the story hero fades its labels itself (by station and by apparent scale);
//   - `depth(anchor)`: the anchor's distance in front of the camera (the hero's scale gate reads it).
// The maths is three.js's CSS3DRenderer (MIT), as in the template: perspective = projectionMatrix[5] × h/2 px; the
// camera element gets translateZ(perspective) matrix3d(view matrix, y row flipped, translations × ppu) translate(w/2,
// h/2); each label translate(...) matrix3d(world matrix, y column flipped, translations × ppu).

const fmt = (v) => (Math.abs(v) < 1e-10 ? 0 : +v.toFixed(6));

export function domOn3D({ view, root, camera, ppu = 100 }) {
  const items = new Set();
  let w = 0, h = 0, lastCam = '', lastPersp = '';

  function setSize(W, H) { w = W; h = H; lastCam = ''; }
  function add(el, anchor, { origin = 'center' } = {}) {
    const item = { el, anchor, origin, last: '' };
    items.add(item);
    return () => { items.delete(item); el.style.transform = ''; };
  }
  function setPpu(next) {
    if (Math.abs(next - ppu) < 1e-3) return;
    ppu = next; lastCam = '';
    for (const it of items) it.last = '';
  }
  function depth(anchor) {
    anchor.updateWorldMatrix(true, false);
    const e = anchor.matrixWorld.elements, c = camera.matrixWorldInverse.elements;
    return -(c[2] * e[12] + c[6] * e[13] + c[10] * e[14] + c[14]);
  }
  function update() {
    const fov = camera.projectionMatrix.elements[5] * h / 2;          // px from the eye to the plane where 1 unit = 1 px
    const persp = fmt(fov) + 'px';
    if (persp !== lastPersp) { view.style.perspective = persp; lastPersp = persp; }
    camera.updateMatrixWorld();
    const c = camera.matrixWorldInverse.elements, k = ppu;
    const cam = `translateZ(${fmt(fov)}px) matrix3d(${fmt(c[0])},${fmt(-c[1])},${fmt(c[2])},${fmt(c[3])},${fmt(c[4])},${fmt(-c[5])},${fmt(c[6])},${fmt(c[7])},`
      + `${fmt(c[8])},${fmt(-c[9])},${fmt(c[10])},${fmt(c[11])},${fmt(c[12] * k)},${fmt(-c[13] * k)},${fmt(c[14] * k)},${fmt(c[15])}) translate(${w / 2}px,${h / 2}px)`;
    if (cam !== lastCam) { root.style.transform = cam; lastCam = cam; }
    for (const it of items) {
      it.anchor.updateWorldMatrix(true, false);
      const e = it.anchor.matrixWorld.elements;
      const t = `${it.origin === 'top' ? 'translate(-50%,-100%)' : 'translate(-50%,-50%)'} matrix3d(${fmt(e[0])},${fmt(e[1])},${fmt(e[2])},${fmt(e[3])},${fmt(-e[4])},${fmt(-e[5])},${fmt(-e[6])},${fmt(-e[7])},`
        + `${fmt(e[8])},${fmt(e[9])},${fmt(e[10])},${fmt(e[11])},${fmt(e[12] * k)},${fmt(e[13] * k)},${fmt(e[14] * k)},${fmt(e[15])})`;
      if (t !== it.last) { it.el.style.transform = t; it.last = t; }   // only write what changed: each write is a style recalc
    }
  }
  function dispose() {
    for (const it of items) it.el.style.transform = '';
    items.clear();
    view.style.perspective = ''; root.style.transform = '';
  }
  return { add, update, setSize, setPpu, depth, dispose, get ppu() { return ppu; } };
}
