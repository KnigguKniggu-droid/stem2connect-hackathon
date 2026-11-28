import Link from 'next/link';
import { PRESET_ORDER, STUDIES } from '@/story/data/studies';

// The deck is never without its list (card-motion README): the same twelve studies as a ruled list, server-rendered,
// so the page reads with no script at all. Ordered by preset as the workbench lists them; each row carries the paper
// (its source, in a new tab) and the cached preset it belongs to (/workbench?preset=<id>, a page change).
const ROWS = [...STUDIES].sort((a, b) => PRESET_ORDER.indexOf(a.preset) - PRESET_ORDER.indexOf(b.preset));

export function StudiesList() {
  return <section className="sd-list st-wrap" id="sd-list" data-element="study-list" aria-labelledby="sd-list-h">
    <div className="sd-list-head">
      <h2 id="sd-list-h">The list</h2>
      <p>Every study with its source, year and preset. A paper opens at its source; a preset opens in the workbench.</p>
    </div>
    <div className="sd-cols">
      <div className="sd-thead sd-label" aria-hidden="true"><span>Source · year</span><span>Study</span><span>Preset</span><span /></div>
      <ol className="sd-rows">
        {ROWS.map((s) => <li key={s.id} className="sd-row" data-element="row-hover">
          <p className="sd-row-meta"><span className="sd-sr">Source and year: </span>{s.index} · {s.year}</p>
          <div className="sd-row-name">
            <h3 className="sd-row-short">{s.short}</h3>
            <p className="sd-row-title">{s.title}</p>
          </div>
          <p className="sd-row-preset"><span className="sd-sr">Preset: </span>{s.presetTitle}</p>
          <div className="sd-row-links">
            <a className="sd-a" href={s.url} target="_blank" rel="noopener noreferrer">
              Paper<span className="sd-sr">: {s.title} (opens in a new tab)</span><i aria-hidden="true">↗</i>
            </a>
            <Link className="sd-a" href={`/workbench?preset=${s.preset}`}>
              Open preset<span className="sd-sr">: {s.presetTitle}</span><i aria-hidden="true">→</i>
            </Link>
          </div>
        </li>)}
      </ol>
    </div>
  </section>;
}
