// The twelve covers, drawn once per page load with the shared cover design (../data/cover.ts) into 600 x 800 "master"
// canvases. The helix uses each master as a CanvasTexture; every DOM copy (fallback grid, preset thumbnails, list
// preview) is painted FROM the master with a stepped high-quality downscale, so a thumbnail and the texture it swaps
// with at the landing are the same picture filtered the same way (William's design rules "Landing in the page": the twins must
// look identical at the swap). No three.js here.
import { STUDIES } from '../data/studies';
import { COVER_RATIO, coverFonts, coverImage, drawCover } from '../data/cover';

export const MASTER_W = 600;
let masters: Promise<HTMLCanvasElement[]> | null = null;

/** The 12 master covers, in STUDIES order (long context 0-3, low-bit 4-7, maize 8-11). Drawn once, after the fonts. */
export function coverMasters(): Promise<HTMLCanvasElement[]> {
  if (!masters) {
    masters = (async () => {
      await coverFonts();
      const imgs = await Promise.all(STUDIES.map((s) => (s.figure ? coverImage(s.figure.src) : Promise.resolve(null))));
      return STUDIES.map((s, i) => {
        const c = document.createElement('canvas');
        c.width = MASTER_W; c.height = Math.round(MASTER_W * COVER_RATIO);
        const ctx = c.getContext('2d');
        if (ctx) drawCover(ctx, s, MASTER_W, imgs[i]);
        return c;
      });
    })();
    masters.catch(() => { masters = null; });
  }
  return masters;
}

export const studyIndex = (id: string) => STUDIES.findIndex((s) => s.id === id);

/** Paint a master into a DOM canvas whose backing store is cssW x dpr wide (halving steps, then one high-quality draw). */
export function paintCover(canvas: HTMLCanvasElement, src: HTMLCanvasElement, cssW: number) {
  const dpr = Math.min(2, window.devicePixelRatio || 1);
  const w = Math.max(8, Math.round(cssW * dpr)), h = Math.round(w * COVER_RATIO);
  let from: HTMLCanvasElement = src;
  while (from.width / 2 >= w * 1.15) {
    const half = document.createElement('canvas');
    half.width = Math.round(from.width / 2); half.height = Math.round(from.height / 2);
    const hc = half.getContext('2d');
    if (!hc) break;
    hc.imageSmoothingEnabled = true; hc.imageSmoothingQuality = 'high';
    hc.drawImage(from, 0, 0, half.width, half.height);
    from = half;
  }
  if (canvas.width !== w || canvas.height !== h) { canvas.width = w; canvas.height = h; }
  const ctx = canvas.getContext('2d');
  if (!ctx) return;
  ctx.imageSmoothingEnabled = true; ctx.imageSmoothingQuality = 'high';
  ctx.clearRect(0, 0, w, h);
  ctx.drawImage(from, 0, 0, w, h);
}
