// One cover design for every study, drawn to a 2D canvas: used as a WebGL texture (helix) and as a DOM <canvas>
// (formations route, lists). "Library binding": each preset has its own binding colour from the palette tokens;
// an ochre margin rule; the short title large; index · year in mono; a stance tally; our figure redraw when one exists.
import type { Study } from './studies';
import { STANCE_MARK } from './studies';

export const COVER_RATIO = 4 / 3; // height / width
const BINDING: Record<Study['preset'], { ground: string; ink: string; mute: string; rule: string; inset: string }> = {
  'long-context': { ground: '#1c4286', ink: '#f4f6fa', mute: '#b9c6e2', rule: '#e2b540', inset: '#f4f6fa' },
  quantization: { ground: '#f4f6fa', ink: '#121a2c', mute: '#5a6478', rule: '#1c4286', inset: '#fcfdfe' },
  'maize-irrigation': { ground: '#121a2c', ink: '#f4f6fa', mute: '#aab3c4', rule: '#e2b540', inset: '#f4f6fa' },
};

/** Wait for the faces the cover uses; call once before drawing. */
export async function coverFonts(): Promise<void> {
  try {
    await Promise.all([document.fonts.load('600 64px "IBM Plex Sans Variable"'), document.fonts.load('400 20px "IBM Plex Mono"')]);
  } catch { /* draw with fallbacks */ }
}

const images = new Map<string, Promise<HTMLImageElement | null>>();
export function coverImage(src: string): Promise<HTMLImageElement | null> {
  if (!images.has(src)) images.set(src, new Promise((res) => { const i = new Image(); i.decoding = 'async'; i.onload = () => res(i); i.onerror = () => res(null); i.src = src; }));
  return images.get(src)!;
}

function wrap(ctx: CanvasRenderingContext2D, text: string, maxW: number): string[] {
  const words = text.split(/\s+/); const lines: string[] = []; let line = '';
  for (const w of words) { const t = line ? `${line} ${w}` : w; if (ctx.measureText(t).width > maxW && line) { lines.push(line); line = w; } else line = t; }
  if (line) lines.push(line);
  return lines;
}

/** Draw a study's cover into ctx at (0,0) with width w (height = w × COVER_RATIO). img = its figure, if loaded. */
export function drawCover(ctx: CanvasRenderingContext2D, s: Study, w: number, img?: HTMLImageElement | null) {
  const h = Math.round(w * COVER_RATIO), b = BINDING[s.preset], pad = w * 0.08, u = w / 400;
  ctx.save();
  ctx.fillStyle = b.ground; ctx.fillRect(0, 0, w, h);
  ctx.fillStyle = b.rule; ctx.fillRect(pad * 0.45, 0, Math.max(2, 3 * u), h); // margin rule
  ctx.fillStyle = b.mute; ctx.font = `400 ${15 * u}px "IBM Plex Mono", ui-monospace, monospace`; ctx.textBaseline = 'top';
  ctx.fillText(`${s.index} · ${s.year}`, pad, pad);
  // title: largest size (≤ 3 lines) that fits the width
  let size = 64 * u, lines: string[] = [];
  for (; size > 22 * u; size -= 2 * u) {
    ctx.font = `600 ${size}px "IBM Plex Sans Variable", "IBM Plex Sans", system-ui, sans-serif`;
    lines = wrap(ctx, s.short, w - pad * 2);
    if (lines.length <= 3 && lines.every((l) => ctx.measureText(l).width <= w - pad * 2)) break;
  }
  ctx.fillStyle = b.ink; let y = pad + 34 * u;
  for (const l of lines) { ctx.fillText(l, pad, y); y += size * 1.02; }
  // figure redraw on a paper inset, or the full title in small type
  const boxY = y + 18 * u, boxH = h - boxY - pad - 58 * u;
  if (img && boxH > 60 * u) {
    ctx.fillStyle = b.inset; ctx.fillRect(pad, boxY, w - pad * 2, boxH);
    const k = Math.min((w - pad * 2 - 16 * u) / img.width, (boxH - 16 * u) / img.height), iw = img.width * k, ih = img.height * k;
    ctx.drawImage(img, pad + (w - pad * 2 - iw) / 2, boxY + (boxH - ih) / 2, iw, ih);
  } else {
    ctx.fillStyle = b.mute; ctx.font = `400 ${17 * u}px "IBM Plex Sans Variable", system-ui, sans-serif`;
    let ty = boxY; for (const l of wrap(ctx, s.title, w - pad * 2).slice(0, 6)) { ctx.fillText(l, pad, ty); ty += 23 * u; }
  }
  // stance tally and preset
  ctx.fillStyle = b.ink; ctx.font = `600 ${18 * u}px "IBM Plex Sans Variable", system-ui, sans-serif`;
  const tally = (Object.keys(s.stances) as (keyof Study['stances'])[]).filter((k) => s.stances[k] > 0).map((k) => `${STANCE_MARK[k]} ${s.stances[k]}`).join('   ');
  ctx.fillText(tally || 'Not in the matrix', pad, h - pad - 44 * u);
  ctx.fillStyle = b.mute; ctx.font = `400 ${14 * u}px "IBM Plex Mono", ui-monospace, monospace`;
  ctx.fillText(s.presetTitle, pad, h - pad - 16 * u);
  ctx.restore();
}

/** Accessible text for a cover (alt / aria-label). */
export function coverLabel(s: Study): string {
  const t = (Object.keys(s.stances) as (keyof Study['stances'])[]).filter((k) => s.stances[k] > 0).map((k) => `${s.stances[k]} ${k}`).join(', ');
  return `${s.title} (${s.index}, ${s.year}). Preset: ${s.presetTitle}.${t ? ` Matrix stances: ${t}.` : ''}`;
}
