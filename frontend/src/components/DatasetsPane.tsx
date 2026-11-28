'use client';

import { useEffect, useRef, useState, type FormEvent } from 'react';
import { ArrowUpRight, Database, Globe2, LoaderCircle, Map, Satellite, Search, Waypoints } from 'lucide-react';
import { api, safeUrl, SOURCE_LABELS, type DatasetResponse } from '@/lib/contracts';

const CATALOGS = [
  { title: 'Kaggle', icon: Database, description: 'Community datasets and benchmark collections.', url: 'https://www.kaggle.com/datasets' },
  { title: 'Data.gov', icon: Map, description: 'Open data from U.S. government agencies.', url: 'https://data.gov/' },
  { title: 'WHO Global Health Observatory', sourceAlias: 'WHO GHO', icon: Globe2, description: 'Global public-health indicators and aggregate data.', url: 'https://www.who.int/data/gho' },
  { title: 'NASA Earthdata', icon: Satellite, description: 'Earth observations and remote-sensing collections.', url: 'https://search.earthdata.nasa.gov/' },
];

export function DatasetsPane() {
  const [query, setQuery] = useState('');
  const [request, setRequest] = useState<{ query: string; data?: DatasetResponse; error?: string }>();
  const [loading, setLoading] = useState(false);
  const controller = useRef<AbortController | undefined>(undefined);
  useEffect(() => () => controller.current?.abort(), []);

  async function search(event: FormEvent) {
    event.preventDefault();
    const term = query.trim();
    if (!term) return;
    controller.current?.abort();
    const pending = new AbortController();
    controller.current = pending;
    setLoading(true);
    setRequest(undefined);
    try {
      const data = await api<DatasetResponse>(`/api/datasets?q=${encodeURIComponent(term)}`, { signal: pending.signal });
      if (!pending.signal.aborted) setRequest({ data, query: term });
    } catch (error) {
      if (!pending.signal.aborted) setRequest({ error: error instanceof Error ? error.message : 'Dataset search unavailable.', query: term });
    } finally { if (!pending.signal.aborted) setLoading(false); }
  }
  return <section className="dataset-view" aria-labelledby="catalog-heading">
    <div className="section-icon teal"><Database size={19}/></div><h1 id="catalog-heading">Dataset catalog</h1>
    <p className="view-description">Search research data across four public catalogs.</p>
    <form className="dataset-form" onSubmit={search}><label htmlFor="dataset-search">Dataset topic</label><div><span className="dataset-input"><Search size={18}/><input id="dataset-search" value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Try satellite rainfall or student learning" maxLength={140}/></span><button className="primary-button" disabled={!query.trim() || loading}>{loading ? <LoaderCircle size={17} className="spin" /> : <Search size={17}/>}Search</button></div></form>
    <div className="catalog-grid">{CATALOGS.map(({ title, sourceAlias, icon: Icon, description, url }) => {
      const source = request?.data?.sources.find((item) => [title, sourceAlias].some((name) => name?.toLowerCase() === item.source.toLowerCase()));
      return <article key={title} className="catalog-card"><span className="section-icon teal"><Icon size={17}/></span><h2>{title}</h2><p>{description}</p>{source && <p className="catalog-status" title={source.detail}>{SOURCE_LABELS[source.state] || source.state}{source.detail ? ` · ${source.detail}` : ''}</p>}<a className="text-link" href={url} target="_blank" rel="noreferrer">Browse catalog <ArrowUpRight size={14}/></a></article>;
    })}</div>
    <div className="dataset-results" aria-live="polite">
      {loading && <p className="subtle">Searching catalogs…</p>}
      {request?.error && <p className="inline-error">Dataset search is unavailable. Catalog links remain available. {request.error}</p>}
      {request?.data && <><h2><Waypoints size={19}/> Results for “{request.query}”</h2>{request.data.datasets.length ? <ul>{request.data.datasets.map((item, index) => {
        const url = safeUrl(item.url);
        return <li key={`${item.provider}-${item.url}-${index}`}><span className="status-chip neutral">{CATALOGS.find((catalog) => catalog.sourceAlias === item.provider)?.title || item.provider}</span><h3>{item.title}</h3><p>{item.description}</p>{url && <a className="text-link" href={url} target="_blank" rel="noreferrer">Open dataset <ArrowUpRight size={14}/></a>}</li>;
      })}</ul> : <p className="subtle">No matches were returned. Check the catalog statuses above.</p>}</>}
    </div>
  </section>;
}
