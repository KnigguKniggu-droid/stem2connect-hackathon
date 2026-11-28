'use client';

import { useEffect, useRef, useState, type FormEvent } from 'react';
import { ArrowUpRight, LoaderCircle, Search } from 'lucide-react';
import { api, datasetQuery, safeUrl, SOURCE_LABELS, type Analysis, type Dataset, type DatasetResponse } from './model';

const CATALOGS = [
  { id: 'Kaggle', name: 'Kaggle', url: 'https://www.kaggle.com/datasets', what: 'Community datasets and benchmarks' },
  { id: 'Data.gov', name: 'Data.gov', url: 'https://catalog.data.gov/dataset', what: 'U.S. government open data' },
  { id: 'WHO GHO', name: 'WHO Global Health Observatory', url: 'https://www.who.int/data/gho', what: 'Global health indicators' },
  { id: 'NASA Earthdata', name: 'NASA Earthdata', url: 'https://search.earthdata.nasa.gov/search', what: 'Earth observation collections' },
];
const COLLAPSED_RESULTS = 3;

function resultItem(dataset: Dataset) {
  const url = safeUrl(dataset.url);
  return <li key={dataset.url}>
    {url ? <a href={url} target="_blank" rel="noreferrer">{dataset.title}<ArrowUpRight size={12} aria-hidden="true" /></a> : dataset.title}
    {dataset.description && <span className="hint">{dataset.description.slice(0, 140)}{dataset.description.length > 140 ? '…' : ''}</span>}
  </li>;
}

export function DatasetsPanel({ analysis }: { analysis?: Analysis }) {
  const [query, setQuery] = useState('');
  const [state, setState] = useState<{ q: string; data?: DatasetResponse; error?: string }>();
  const [loading, setLoading] = useState(false);
  const [expanded, setExpanded] = useState<Record<string, boolean>>({});
  const controller = useRef<AbortController | undefined>(undefined);
  const queryOwnedByReader = useRef(false);

  async function search(q: string) {
    const term = q.trim();
    if (!term) return;
    controller.current?.abort();
    const c = new AbortController(); controller.current = c;
    setLoading(true);
    setState(undefined);
    setExpanded({});
    try {
      const data = await api<DatasetResponse>(`/api/datasets?q=${encodeURIComponent(term)}`, { signal: c.signal });
      if (!c.signal.aborted) setState({ q: term, data });
    } catch (error) {
      if (!c.signal.aborted) setState({ q: term, error: error instanceof Error ? error.message : 'Search failed.' });
    } finally { if (!c.signal.aborted) setLoading(false); }
  }

  useEffect(() => {
    if (!queryOwnedByReader.current) {
      setQuery(analysis && analysis.mode !== 'mock' ? datasetQuery(analysis.hypothesis) : '');
    }
  }, [analysis?.query_id]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => () => controller.current?.abort(), []);

  function submit(e: FormEvent) {
    e.preventDefault();
    if (!query.trim()) return;
    queryOwnedByReader.current = true;
    void search(query);
  }

  const results = state?.data?.datasets.filter((dataset) => (dataset as { kind?: string }).kind !== 'catalog') ?? [];
  const reports = new Map(state?.data?.sources.map((report) => [report.source.toLowerCase(), report]));
  const foundIn = new Set(results.map((dataset) => dataset.provider.toLowerCase())).size;
  const incomplete = CATALOGS.filter(({ id }) => {
    const status = reports.get(id.toLowerCase())?.state;
    return status !== 'ok' && status !== 'no_results';
  }).length;
  const announcement = loading ? 'Searching four dataset catalogs…' : state?.data ? [
    results.length ? `${results.length} dataset result${results.length === 1 ? '' : 's'} from ${foundIn} catalog${foundIn === 1 ? '' : 's'}.` : 'No dataset matches returned.',
    incomplete ? `${incomplete} catalog${incomplete === 1 ? '' : 's'} could not complete the search.` : '',
  ].filter(Boolean).join(' ') : '';

  return <section id="dataset-panel" className="pane pane-data view view-data" aria-labelledby="d-title">
    <div className="pane-head view-head"><h2 id="d-title" tabIndex={-1}>Data to test it</h2></div>
    <div className="pane-body">
      <form className="ds-form" onSubmit={submit} role="search" aria-labelledby="ds-label">
        <label id="ds-label" htmlFor="ds-q" className="field-label">Search the four Devpost dataset catalogs</label>
        <div className="ds-row"><input id="ds-q" value={query} maxLength={140} onChange={(e) => { queryOwnedByReader.current = true; setQuery(e.target.value); }} placeholder="e.g. rainfall satellite, student learning" />
          <button className="btn btn-secondary" disabled={!query.trim() || loading} aria-label="Search datasets">{loading ? <LoaderCircle size={15} className="spin" aria-hidden="true" /> : <Search size={15} aria-hidden="true" />}</button></div>
      </form>
      <p className="hint ds-status" role="status" aria-atomic="true">{announcement}</p>
      {state?.error && <p className="note note-warn" role="alert">Dataset search failed: {state.error}. The catalogs below still open directly.</p>}
      <ul className="catalogs">{CATALOGS.map((cat, index) => {
        const provider = cat.id.toLowerCase();
        const report = reports.get(provider);
        const items = results.filter((dataset) => dataset.provider.toLowerCase() === provider);
        const browseUrl = cat.id === 'NASA Earthdata' && state && !items.length
          ? cat.url + '?' + new URLSearchParams({ q: state.q }).toString()
          : cat.url;
        const extra = items.slice(COLLAPSED_RESULTS);
        const isExpanded = Boolean(expanded[cat.id]);
        const extraId = `ds-extra-${index}`;
        const disclosure = isExpanded ? 'Show fewer results' : `Show ${extra.length} more result${extra.length === 1 ? '' : 's'}`;
        return <li key={cat.id} className="catalog">
          <div className="catalog-head"><strong>{cat.name}</strong>
            <span className={`src-state ${report?.state === 'ok' ? 'ok' : ''}`}>{loading ? 'Searching…' : report ? SOURCE_LABELS[report.state] ?? report.state : state ? 'No response' : 'Not searched yet'}</span></div>
          <p className="hint">{cat.what}{report?.detail && report.state !== 'ok' ? ` · ${report.detail}` : ''}</p>
          {items.length > 0 && <ul className="ds-items">{items.slice(0, COLLAPSED_RESULTS).map(resultItem)}</ul>}
          {extra.length > 0 && <>
            <button type="button" className="btn btn-secondary btn-s ds-more" aria-expanded={isExpanded} aria-controls={extraId}
              aria-label={`${disclosure} from ${cat.name}`} onClick={() => setExpanded((current) => ({ ...current, [cat.id]: !current[cat.id] }))}>{disclosure}</button>
            <div id={extraId} hidden={!isExpanded}>{isExpanded && <ul className="ds-items">{extra.map(resultItem)}</ul>}</div>
          </>}
          {state?.data && !items.length && report?.state === 'no_results' && <p className="hint">No matches for “{state.q}”.</p>}
          <a className="locator wb-link" href={browseUrl} target="_blank" rel="noreferrer">Browse {cat.name}<ArrowUpRight size={12} aria-hidden="true" /></a>
        </li>;
      })}</ul>
      <p className="hint">Each result links to its owner. Check the license and access terms there.</p>
    </div>
  </section>;
}
