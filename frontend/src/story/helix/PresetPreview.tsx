'use client';

// The presets list's hover preview (data-element list-preview sits on the server-rendered list; this is its island):
// one floating frame holding each preset's four covers, shown beside the pointer over a row, pinned beside the row on
// keyboard focus. Logic in ./preview.ts (William's own earlier work initPreviewList). Decoration only: aria-hidden.
import { useEffect, useRef } from 'react';
import { STUDIES } from '../data/studies';
import { coverMasters, paintCover, studyIndex } from './covers';
import { previewList } from './preview';

const PV_W = 116; // css px per cover in the frame (matches --pv-w in sections.css)

export function PresetPreview({ presets }: { presets: string[] }) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const frame = ref.current;
    const section = frame?.closest('section');
    if (!frame || !section) return;
    let dead = false;
    coverMasters().then((m) => {
      if (dead) return;
      frame.querySelectorAll<HTMLCanvasElement>('canvas[data-id]').forEach((c) => {
        const i = studyIndex(c.dataset.id || '');
        if (i >= 0) paintCover(c, m[i], PV_W);
      });
    }).catch(() => { /* no preview pictures: the frame stays empty and hidden */ });
    const stop = previewList({ frame, rows: Array.from(section.querySelectorAll<HTMLElement>('.st-prow[data-preset]')) });
    return () => { dead = true; stop(); };
  }, []);

  return <div ref={ref} className="st-pv" aria-hidden="true">
    {presets.map((id) => <div key={id} className="st-pv-group" data-preset={id}>
      {STUDIES.filter((s) => s.preset === id).map((s) => <canvas key={s.id} data-id={s.id} width={PV_W} height={Math.round(PV_W * 4 / 3)} />)}
    </div>)}
  </div>;
}
