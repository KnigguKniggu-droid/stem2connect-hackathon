// List hover preview (data-element list-preview), vendored from William's own earlier work
// `initPreviewList`, ported to TypeScript with a destroy (the template starts an endless rAF at module scope).
// Kept from the template: one floating frame follows the pointer over the list (lerp 0.12 per 60 Hz frame), tilts with
// its velocity (template +-8 deg; +-4 here: the frame is a wide row of covers, not one picture), swaps its group with a
// clip-path reveal (CSS, 0.6 s expo-out), keyboard focus pins it beside the row, only on (hover: hover) and
// (pointer: fine). Keep the frame clear of the list text, links, and header, including during the glide.
// Reduced motion anchors the frame. The inline covers remain available on touch and when the frame has no safe space.
const clamp = (x: number, a: number, b: number) => Math.min(b, Math.max(a, x));
const damp = (a: number, b: number, f: number, dt: number) => a + (b - a) * (1 - Math.pow(1 - f, dt * 60));
const GUTTER = 12;
const MAX_TILT = 4;
const SCALES = [1, 0.86, 0.74, 0.64, 0.56];
type Point = [number, number];
type Box = { left: number; top: number; right: number; bottom: number };
type Preference = (scale: number) => Point;

// In the space of possible frame origins, a safe nearest point lies at the requested
// position or on an edge of the viewport or a blocked rectangle.
function nearestClear(point: Point, bounds: Box, blocked: Box[]): Point | null {
  if (bounds.left > bounds.right || bounds.top > bounds.bottom) return null;
  const [wantX, wantY] = point;
  const x = clamp(wantX, bounds.left, bounds.right), y = clamp(wantY, bounds.top, bounds.bottom);
  const clear = (x: number, y: number) => !blocked.some(b => x > b.left && x < b.right && y > b.top && y < b.bottom);
  if (clear(x, y)) return [x, y];

  const xs = new Set([x, bounds.left, bounds.right]);
  const ys = new Set([y, bounds.top, bounds.bottom]);
  for (const box of blocked) {
    xs.add(clamp(box.left, bounds.left, bounds.right));
    xs.add(clamp(box.right, bounds.left, bounds.right));
    ys.add(clamp(box.top, bounds.top, bounds.bottom));
    ys.add(clamp(box.bottom, bounds.top, bounds.bottom));
  }
  let best: Point | null = null, distance = Infinity;
  for (const cx of xs) for (const cy of ys) {
    const d = (cx - wantX) ** 2 + (cy - wantY) ** 2;
    if (d < distance && clear(cx, cy)) { best = [cx, cy]; distance = d; }
  }
  return best;
}

export function previewList({ frame, rows }: { frame: HTMLElement; rows: HTMLElement[] }): () => void {
  const ac = new AbortController();
  const opt: AddEventListenerOptions = { passive: true, signal: ac.signal };
  const fine = matchMedia('(hover: hover) and (pointer: fine)');
  const rm = matchMedia('(prefers-reduced-motion: reduce)');
  const groups = new Map(Array.from(frame.querySelectorAll<HTMLElement>('[data-preset]')).map((g) => [g.dataset.preset || '', g]));
  const links = rows.map((r) => r.querySelector<HTMLElement>('.st-prow-open'));
  const section = frame.closest('section');
  const prose = Array.from(section?.querySelectorAll<HTMLElement>(
    '.st-rise-h, .st-rise-lede, .st-plist-head span, .st-prow-title, .st-prow-claim q',
  ) ?? []);
  const range = document.createRange();
  let raf = 0, last = 0, active: HTMLElement | null = null, fromPointer = false, follow = false;
  let x = 0, y = 0, rot = 0, shownScale = 1, px = 0, py = 0;
  const header = document.querySelector<HTMLElement>('.st header, .st-header, header');

  function locate(preferred: Preference) {
    const frameWidth = frame.offsetWidth, frameHeight = frame.offsetHeight;
    const vw = document.documentElement.clientWidth, vh = innerHeight;
    const rect = section?.getBoundingClientRect();
    if (!rect || !frameWidth || !frameHeight) return null;
    const top = Math.max(0, rect.top, header?.getBoundingClientRect().bottom ?? 0);
    const bottom = Math.min(vh, rect.bottom);
    const text = prose.map(node => { range.selectNodeContents(node); return range.getBoundingClientRect(); });
    const tapTargets = links.flatMap(link => link ? [link.getBoundingClientRect()] : []);
    const protectedRects = [...text, ...tapTargets].filter(r => r.width && r.height && r.bottom > top && r.top < bottom);
    // Try the full frame first, then smaller prints if the text leaves less space.
    // The clearance also accounts for the maximum tilt during pointer movement.
    const tilt = Math.sin(MAX_TILT * Math.PI / 180) / 2;
    for (const scale of SCALES) {
      const width = frameWidth * scale, height = frameHeight * scale;
      const marginX = GUTTER + Math.ceil(height * tilt), marginY = GUTTER + Math.ceil(width * tilt);
      const bounds = { left: marginX, top: top + marginY, right: vw - width - marginX, bottom: bottom - height - marginY };
      const blocked = protectedRects.map(r => ({ left: r.left - width - marginX, top: r.top - height - marginY,
                                               right: r.right + marginX, bottom: r.bottom + marginY }));
      const destination = nearestClear(preferred(scale), bounds, blocked);
      if (destination) return { bounds, blocked, destination, scale };
    }
    return null;
  }
  function anchored(row: HTMLElement, scale: number): Point {
    const w = frame.offsetWidth * scale, h = frame.offsetHeight * scale;
    // beside the row: left of its cover column (wide), or above the link (narrow, where the link sits under the claim)
    const link = row.querySelector<HTMLElement>('.st-prow-open');
    const col = row.querySelector<HTMLElement>('.st-pcovers') ?? link ?? row;
    const r = row.getBoundingClientRect(), l = (link ?? row).getBoundingClientRect(), c = col.getBoundingClientRect();
    let nx = Math.min(c.left, l.left) - 28 - w, ny = r.top + r.height / 2 - h / 2;
    if (c.top > r.top + r.height / 2 || nx < r.left + r.width * 0.3) { nx = l.left; ny = Math.min(c.top, l.top) - 16 - h; }
    return [nx, ny];
  }
  const target = (scale: number): Point => [px + 22, py - frame.offsetHeight * scale - 22];

  function paint(point: Point | null, angle: number, scale = 1) {
    if (!point) {
      frame.classList.remove('is-active');
      frame.style.visibility = 'hidden';
      return;
    }
    [x, y] = point;
    rot = angle;
    shownScale = scale;
    // Shift the centered CSS transform so x and y still denote the scaled frame's top-left corner.
    const tx = x - frame.offsetWidth * (1 - scale) / 2, ty = y - frame.offsetHeight * (1 - scale) / 2;
    frame.style.transform = `translate3d(${tx.toFixed(1)}px, ${ty.toFixed(1)}px, 0) rotate(${rot.toFixed(2)}deg) scale(${scale})`;
    frame.style.visibility = '';
    frame.classList.add('is-active');
  }
  function place(preferred: Preference, angle = 0) {
    const space = locate(preferred);
    paint(space?.destination ?? null, angle, space?.scale);
  }

  function show(row: HTMLElement, viaPointer: boolean) {
    const id = row.dataset.preset || '';
    groups.forEach((g, k) => g.classList.toggle('is-on', k === id));
    const wasOn = frame.classList.contains('is-active');
    active = row;
    fromPointer = viaPointer;
    follow = viaPointer && fine.matches && !rm.matches;
    if (!follow) place(scale => anchored(row, scale));
    else if (!wasOn) place(target);   // first show: at the nearest clear point, no sweep in
    if (follow) loop();
  }
  function hide() { active = null; follow = false; frame.classList.remove('is-active'); }
  function loop() { if (!raf) { last = performance.now(); raf = requestAnimationFrame(tick); } }
  function tick(now: number) {
    raf = 0;
    if (!active || !follow) return;
    const dt = Math.min(0.05, (now - last) / 1000); last = now;
    const space = locate(target);
    if (!space) { paint(null, 0); return; }
    const { destination, scale } = space;
    if (!frame.classList.contains('is-active') || scale !== shownScale) { paint(destination, 0, scale); return; }
    const [tx, ty] = destination;
    const smooth: Point = [damp(x, tx, 0.12, dt), damp(y, ty, 0.12, dt)];
    const next = nearestClear(smooth, space.bounds, space.blocked) ?? destination;
    const remaining = Math.hypot(tx - x, ty - y);
    if (remaining > 0.3 && remaining - Math.hypot(tx - next[0], ty - next[1]) < 0.02) {
      // A blocked gap can pin interpolation to one edge. Move to the clear destination without crossing it.
      paint(destination, 0, scale);
      return;
    }
    const angle = damp(rot, clamp((next[0] - x) * 0.5, -MAX_TILT, MAX_TILT), 0.1, dt);
    paint(next, angle, scale);
    if (Math.abs(x - tx) > 0.3 || Math.abs(y - ty) > 0.3 || Math.abs(rot) > 0.02) raf = requestAnimationFrame(tick);
  }

  window.addEventListener('pointermove', (e) => { px = e.clientX; py = e.clientY; if (active && follow) loop(); }, opt);
  rows.forEach((row, i) => {
    // a real move only (cursor-hover.md, hover intent): a row scrolling under a still pointer opens nothing. The row
    // hears the move before the window updates px/py, so an unchanged position is the browser's synthetic event.
    row.addEventListener('pointermove', (e) => {
      if (e.pointerType === 'touch' || !fine.matches || active === row) return;
      if (e.clientX === px && e.clientY === py) return;
      px = e.clientX; py = e.clientY; show(row, true);
    }, opt);
    row.addEventListener('pointerleave', (e) => { if (e.pointerType !== 'touch' && active === row && fromPointer) hide(); }, opt);
    const link = links[i];
    link?.addEventListener('focus', () => { if (link.matches(':focus-visible')) show(row, false); }, opt);
    link?.addEventListener('blur', () => { if (active === row && !fromPointer) hide(); }, opt);
  });
  const moved = () => {
    if (!active) { frame.style.visibility = 'hidden'; return; } // do not leave a fading frame over moving text
    const row = active;
    if (!follow) { place(scale => anchored(row, scale)); return; }
    place(scale => frame.classList.contains('is-active') && scale === shownScale ? [x, y] : target(scale), rot);
    loop();
  };
  window.addEventListener('scroll', moved, opt);
  window.addEventListener('resize', moved, opt);
  rm.addEventListener('change', () => { if (active) show(active, fromPointer); }, opt);

  return () => {
    ac.abort(); cancelAnimationFrame(raf); raf = 0; active = null;
    frame.classList.remove('is-active'); frame.style.transform = ''; frame.style.visibility = '';
  };
}
