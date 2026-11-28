'use client';

// The four study covers of one preset, as small DOM canvases in its row of the presets list. They are the landing
// slots of the study helix (data-hx-slot = study id): the helix engine hides each one while its cover is still in the
// helix; a fixed twin painted the same way (StudyHelix .st-hx-fly) flies in from the stage's grid cell by transform
// (FLIP) and hands over on the same frame it lands. Without the engine (reduced
// motion, no WebGL, no script) they are simply there; before they are painted each shows its binding colour.
import { useEffect, useRef } from 'react';
import { STUDIES } from '../data/studies';
import { coverLabel } from '../data/cover';
import { coverMasters, paintCover, studyIndex } from './covers';

// css px the backing store is painted for: the largest the thumbnail is shown, the stage grid cell at the swap
// (min(44vw, 68svh) / 4 at 1440 x 900 is ~145 px), so the swap from the WebGL card is not a blur step
export const FLIGHT_W = 160;

export function PresetCovers({ preset }: { preset: string }) {
  const ref = useRef<HTMLDivElement>(null);
  const studies = STUDIES.filter((s) => s.preset === preset);

  useEffect(() => {
    let dead = false;
    coverMasters().then((m) => {
      const root = ref.current;
      if (dead || !root) return;
      root.querySelectorAll<HTMLCanvasElement>('canvas[data-id]').forEach((c) => {
        const i = studyIndex(c.dataset.id || '');
        if (i < 0) return;
        paintCover(c, m[i], Math.max(FLIGHT_W, c.clientWidth));
        c.classList.add('is-drawn');
      });
    }).catch(() => { /* the binding colours stay */ });
    return () => { dead = true; };
  }, []);

  return <div ref={ref} className="st-pcovers" role="list" aria-label={`The ${studies.length} studies in this preset`}>
    {studies.map((s) => <span key={s.id} className="st-pcov" role="listitem" data-hx-slot={s.id} data-preset={s.preset}>
      <canvas role="img" aria-label={coverLabel(s)} data-id={s.id} data-allow-blank="" width={FLIGHT_W} height={Math.round(FLIGHT_W * 4 / 3)} />
    </span>)}
  </div>;
}
