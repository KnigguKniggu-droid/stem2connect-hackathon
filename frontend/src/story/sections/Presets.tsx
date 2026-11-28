import Link from 'next/link';
import presetList from '../../../../shared/presets.json';
import longContext from '../../../../backend/presets/long-context.json';
import quantization from '../../../../backend/presets/quantization.json';
import maizeIrrigation from '../../../../backend/presets/maize-irrigation.json';
import { RiseHeading } from '../type/RiseHeading';
import { PresetCovers } from '../helix/PresetCovers';
import { PresetPreview } from '../helix/PresetPreview';
import './sections.css';

// "Try a cached preset": the three cached presets as a ruled list (not cards). Titles from shared/presets.json (the
// workbench's own list), the claim tested is each preset's hypothesis from backend/presets/*.json, and the counts are
// read from the cached files themselves (papers, synthesis-matrix findings, pre-mortem risks). Server component: the
// preset files never reach the browser bundle (the client islands get preset ids only).
// Each row shows its four study covers (helix/PresetCovers.tsx): the landing slots of the study helix above (I8-A8a).
// list-preview (helix/PresetPreview.tsx, William's own earlier work): over a row the covers follow the pointer.
type Cached = { hypothesis: string; papers: unknown[]; synthesis_matrix: unknown[]; premortem_risks: unknown[] };
const CACHED: Record<string, Cached> = {
  'long-context': longContext as Cached,
  quantization: quantization as Cached,
  'maize-irrigation': maizeIrrigation as Cached,
};
const ROWS = presetList.filter((p) => CACHED[p.id]).map((p) => {
  const c = CACHED[p.id];
  return { id: p.id, title: p.title, claim: c.hypothesis || p.hypothesis, counts: [c.papers.length, c.synthesis_matrix.length, c.premortem_risks.length] as const };
});
const plural = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`;
const countLine = ([p, f, r]: readonly [number, number, number]) => `${plural(p, 'paper', 'papers')}, ${plural(f, 'finding', 'findings')} and ${plural(r, 'risk', 'risks')}`;
const SAME = new Set(ROWS.map((row) => countLine(row.counts))).size === 1;

export function Presets() {
  const lede = SAME && ROWS.length ? `Each one is cached, with ${countLine(ROWS[0].counts)}.` : 'Each one is cached.';
  return <section className="st-presets st-section" id="presets" aria-labelledby="st-presets-h">
    <div className="st-wrap">
      <RiseHeading id="st-presets-h" lede={lede}>Try a cached preset</RiseHeading>
      <div className="st-plist" data-element="list-preview">
        <div className="st-plist-head" aria-hidden="true"><span>Preset</span><span>Claim tested</span></div>
        <ol className="st-plist-rows">
          {ROWS.map((row) => <li key={row.id} className="st-prow" data-element="prow-hover" data-preset={row.id}>
            <h3 className="st-prow-title">{row.title}</h3>
            <p className="st-prow-claim"><span className="st-prow-label">Claim tested<span className="st-sx-sr">:</span></span> <q>{row.claim}</q>
              {SAME ? null : <span className="st-prow-counts">{countLine(row.counts)}</span>}</p>
            <div className="st-prow-go">
              <PresetCovers preset={row.id} />
              <Link className="st-prow-open" href={`/workbench?preset=${row.id}`}>
                Open preset<span className="st-sx-sr">: {row.title}</span><span className="st-prow-arrow" aria-hidden="true">→</span>
              </Link>
            </div>
          </li>)}
        </ol>
        <PresetPreview presets={ROWS.map((row) => row.id)} />
      </div>
    </div>
  </section>;
}
