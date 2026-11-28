import { RiseHeading } from '../type/RiseHeading';
import './sections.css';

// "Where the evidence comes from": the five indices the live search queries (backend/fetcher.py, in its order) and the
// four dataset catalogs the dataset browser queries (backend/datasets.py CATALOGS, with that file's one-line notes),
// then the quote check (pipeline.cite_quote; AttributionDialog wording) and the plot classifier (public/tm-model).
const INDICES = ['OpenAlex', 'NIH/PMC', 'CORE', 'Semantic Scholar', 'arXiv'];
const CATALOGS = [
  { name: 'Kaggle', note: 'Public user-published datasets. Check the license and contents of each dataset.' },
  { name: 'Data.gov', note: 'Public catalog metadata from participating US government bodies.' },
  { name: 'WHO Global Health Observatory', note: 'Public aggregated population indicators and country-level time series.' },
  { name: 'NASA Earthdata', note: 'Earth observations and geoscience collection metadata. Files may require Earthdata Login.' },
];

export function Sources() {
  return <section className="st-sources st-section" id="sources" aria-labelledby="st-sources-h">
    <div className="st-wrap">
      <RiseHeading id="st-sources-h">Where the evidence comes from</RiseHeading>
      <div className="st-src-grid">
        <div className="st-src-group st-src-group--idx">
          <h3 className="st-src-cap">Five indices, searched for studies</h3>
          <p className="st-src-note">Your claim becomes a <span className="st-stance st-stance--up" aria-hidden="true">▲</span> supporting
            and a <span className="st-stance st-stance--down" aria-hidden="true">▼</span> challenging query.</p>
          <ol className="st-src-list">{INDICES.map((name) => <li key={name} className="st-src-name">{name}</li>)}</ol>
        </div>
        <div className="st-src-group st-src-group--cat">
          <h3 className="st-src-cap">Four dataset catalogs, from Devpost Resources</h3>
          <p className="st-src-note">Each result links to the owning service for access and terms.</p>
          <ol className="st-src-list">{CATALOGS.map((c) => <li key={c.name} className="st-src-row">
            <span className="st-src-name">{c.name}</span><span className="st-src-desc">{c.note}</span></li>)}</ol>
        </div>
      </div>
      <div className="st-src-facts">
        <div className="st-fact st-fact--quote">
          <h3 className="st-fact-head">Every quote is checked against its source</h3>
          <p>A quote is kept only if its exact words are found in the retrieved source at its locator, a PDF page or a
            PMC section.</p>
        </div>
        <div className="st-fact">
          <h3 className="st-fact-head">Plot labels are suggestions</h3>
          <p>A Google Teachable Machine export with four classes runs in your browser and suggests a plot appearance for each
            figure. The figure and its page link stay beside the label.</p>
        </div>
      </div>
    </div>
  </section>;
}
