'use client';

import { useEffect, useRef, useState, type FormEvent } from 'react';
import { Activity, ArrowDownToLine, ArrowRight, ArrowUpRight, Beaker, Binary, BookOpen, Braces, ChevronRight, CircleAlert, Database, FileSearch, Layers3, LoaderCircle, Radar, ScanLine, ShieldCheck, SlidersHorizontal, Sparkles } from 'lucide-react';
import schemaExample from '../../../shared/mock_response.json';
import { EvidenceDialog, Modal, figureKey, type AuditState } from '@/components/EvidenceDialog';
import { ExperimentPane } from '@/components/ExperimentPane';
import { DatasetsPane } from '@/components/DatasetsPane';
import { api, FALLBACK_PRESETS, findingTone, INSTITUTES, safeUrl, SOURCE_LABELS, type Analysis, type Finding, type PlotAudit, type Preset } from '@/lib/contracts';

const DOMAINS = ['AI & computer science', 'Computer architecture', 'Math & statistics', 'Physics & engineering', 'Earth & environmental science', 'Education & social science', 'General scientific research'];
const FILTERS = [ { id: 'all', title: 'All findings' }, { id: 'CONTRADICTION', title: 'Contradictions' }, { id: 'CONFOUNDED', title: 'Confounded' }, { id: 'CONSENSUS', title: 'Consensus' }, { id: 'UNTESTED', title: 'Untested' }, { id: 'visual', title: 'Plot flags' } ];
const MOCK = schemaExample as Analysis;

type AuditPayload = PlotAudit & { paper_id: string; figure_id: string };
type AnalysisOrigin = 'preset' | 'live' | 'mock';

function RunStatus({ origin, partial, busy, connection }: { origin?: AnalysisOrigin; partial: boolean; busy: boolean; connection: 'connecting' | 'online' | 'offline' }) {
  if (busy) return <span className="run-status"><LoaderCircle size={13} className="spin"/> Analyzing</span>;
  if (origin === 'mock') return <span className="run-status amber"><i/> Mock preview</span>;
  if (origin === 'preset') return <span className="run-status teal"><i/> Cached preset</span>;
  if (origin === 'live') return <span className={`run-status ${partial ? 'amber' : 'teal'}`}><i/>{partial ? 'Partial analysis' : 'Live analysis'}</span>;
  return <span className={`run-status ${connection === 'offline' ? 'amber' : 'neutral'}`}><i/>{connection === 'offline' ? 'API offline' : connection === 'online' ? 'API ready' : 'Connecting'}</span>;
}

function FindingCard({ finding, analysis, marked, onOpen }: { finding: Finding; analysis: Analysis; marked: boolean; onOpen: () => void }) {
  const tone = findingTone(finding.status);
  const verified = analysis.mode === 'mock' ? 0 : finding.evidence.filter((e) => e.verified).length;
  return <button className={`finding-card finding-${tone.tone}`} type="button" onClick={onOpen}>
    <span className="finding-top"><span className={`status-chip ${tone.tone}`}><i/>{tone.label}</span><ChevronRight size={18} className="finding-arrow" aria-hidden="true" /></span>
    <strong>{finding.dimension}</strong>
    <span className="finding-description">{finding.consensus_summary}</span>
    {finding.confounding_factor && <span className="finding-confound"><SlidersHorizontal size={14}/><span>{finding.confounding_factor}</span></span>}
    <span className="finding-footer"><span><BookOpen size={14}/>{finding.evidence.length} {finding.evidence.length === 1 ? 'excerpt' : 'excerpts'}</span>{verified > 0 && <span className="verification"><ShieldCheck size={15}/>{verified} source {verified === 1 ? 'match' : 'matches'}</span>}{marked && <span className="amber"><ScanLine size={14}/> Plot flagged</span>}</span>
  </button>;
}

export default function Workbench() {
  const [view, setView] = useState<'workbench' | 'datasets'>('workbench');
  const [analysis, setAnalysis] = useState<Analysis>();
  const [origin, setOrigin] = useState<AnalysisOrigin>();
  const [presets, setPresets] = useState(FALLBACK_PRESETS);
  const [activePreset, setActivePreset] = useState<string>();
  const [hypothesis, setHypothesis] = useState(FALLBACK_PRESETS[0].hypothesis);
  const [domain, setDomain] = useState(DOMAINS[0]);
  const [filter, setFilter] = useState('all');
  const [busy, setBusy] = useState(false);
  const [connection, setConnection] = useState<'connecting' | 'online' | 'offline'>('connecting');
  const [notice, setNotice] = useState<string>();
  const [selectedFinding, setSelectedFinding] = useState<number>();
  const [showAttribution, setShowAttribution] = useState(false);
  const [audits, setAudits] = useState<Record<string, AuditState>>({});
  const [auditing, setAuditing] = useState(false);
  const [synthesisNote, setSynthesisNote] = useState<string>();
  const activeRequest = useRef<AbortController | undefined>(undefined);
  const generation = useRef(0);
  const findingSection = useRef<HTMLElement>(null);

  useEffect(() => {
    const initial = new AbortController();
    const initialGeneration = generation.current;
    api<{ presets: Preset[] }>('/api/presets', { signal: initial.signal }).then((payload) => {
      if (initial.signal.aborted) return;
      setConnection('online');
      if (payload.presets.length) {
        setPresets(payload.presets);
        if (generation.current === initialGeneration) loadPreset(payload.presets[0]);
      }
    }).catch(() => { if (!initial.signal.aborted) setConnection('offline'); });
    return () => { initial.abort(); activeRequest.current?.abort(); generation.current += 1; };
  }, []);

  async function audit(next: Analysis, tag: number) {
    const targets = next.papers.flatMap((paper) => paper.figures.map((figure) => ({ paper, figure })));
    if (!targets.length || next.mode === 'mock') return;
    setAuditing(true);
    const feedback: Record<string, AuditState> = {};
    const payload: AuditPayload[] = [];
    const { auditPlot } = await import('@/lib/plotAuditor');
    for (const { paper, figure } of targets) {
      if (generation.current !== tag) return;
      const key = figureKey(paper.paper_id, figure.figure_id);
      const url = safeUrl(figure.image_url);
      try {
        if (!url) throw new Error('Figure URL is unavailable.');
        const result = await auditPlot(url);
        feedback[key] = { result };
        payload.push({ paper_id: paper.paper_id, figure_id: figure.figure_id, ...result });
      } catch (error) { feedback[key] = { error: error instanceof Error ? error.message : 'Figure audit unavailable.' }; }
      if (generation.current === tag) setAudits({ ...feedback });
    }
    if (generation.current !== tag) return;
    setAuditing(false);
    if (!payload.length) {
      setSynthesisNote('No browser plot labels were available for synthesis.');
      return;
    }
    try {
      const updated = await api<Analysis>('/api/synthesize', { method: 'POST', body: JSON.stringify({ query_id: next.query_id, figure_audits: payload }) });
      if (generation.current === tag) setAnalysis(updated);
    } catch {
      if (generation.current === tag) setSynthesisNote('Local plot tags are visible. The server synthesis was unavailable.');
    }
  }

  function accept(next: Analysis, source: AnalysisOrigin, tag: number) {
    if (generation.current !== tag) return;
    setOrigin(source);
    setAnalysis(next);
    setFilter('all');
    setSelectedFinding(undefined);
    setAudits({});
    void audit(next, tag).catch(() => {
      if (generation.current !== tag) return;
      setAuditing(false);
      setSynthesisNote('The browser plot auditor could not start.');
    });
  }

  async function run(path: string, source: AnalysisOrigin, init?: RequestInit) {
    activeRequest.current?.abort();
    const request = new AbortController();
    activeRequest.current = request;
    const tag = ++generation.current;
    setBusy(true);
    setAuditing(false);
    setNotice(undefined);
    setSynthesisNote(undefined);
    try {
      const next = await api<Analysis>(path, { ...init, signal: request.signal });
      if (request.signal.aborted || generation.current !== tag) return;
      setConnection('online');
      if (source === 'preset') { setHypothesis(next.hypothesis); setDomain(next.domain); }
      accept(next, next.mode === 'mock' ? 'mock' : source, tag);
      if (window.matchMedia('(max-width: 740px)').matches) findingSection.current?.scrollIntoView({ block: 'start', behavior: 'instant' });
    } catch (error) {
      if (request.signal.aborted || generation.current !== tag) return;
      if (error instanceof TypeError) setConnection('offline');
      setNotice(`${source === 'preset' ? 'Preset unavailable.' : 'Analysis could not start.'} ${error instanceof Error ? error.message : 'Try again.'}${analysis ? ' The previous result is still shown.' : ''}`);
    } finally { if (!request.signal.aborted && generation.current === tag) setBusy(false); }
  }

  function loadPreset(preset: Preset) {
    setActivePreset(preset.id);
    setHypothesis(preset.hypothesis);
    void run(`/api/presets/${encodeURIComponent(preset.id)}`, 'preset');
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    const text = hypothesis.trim();
    if (text.length < 12) return;
    setActivePreset(undefined);
    void run('/api/analyze', 'live', { method: 'POST', body: JSON.stringify({ hypothesis: text, domain }) });
  }

  function cancelRun() {
    if (!busy) return;
    activeRequest.current?.abort();
    generation.current += 1;
    setBusy(false);
    setNotice(analysis ? 'Request canceled. The previous result is still shown.' : 'Request canceled.');
  }

  function retryAudit() {
    if (!analysis || auditing || busy) return;
    setSynthesisNote(undefined);
    const tag = generation.current;
    void audit(analysis, tag).catch(() => {
      if (generation.current !== tag) return;
      setAuditing(false);
      setSynthesisNote('The browser plot auditor could not start.');
    });
  }

  function showMock() {
    activeRequest.current?.abort();
    setActivePreset(undefined);
    setNotice(undefined);
    setBusy(false);
    setAuditing(false);
    setSynthesisNote(undefined);
    setHypothesis(MOCK.hypothesis);
    setDomain(MOCK.domain);
    accept(MOCK, 'mock', ++generation.current);
  }

  const auditedFlags = Object.entries(audits).filter(([, item]) => 'result' in item && item.result.is_anomalous);
  const getFlagged = (finding: Finding) => finding.evidence.some((segment) => analysis?.papers.find((paper) => paper.paper_id === segment.paper_id)?.figures.some((figure) => auditedFlags.some(([key]) => key === figureKey(segment.paper_id, figure.figure_id))));
  const items = (analysis?.synthesis_matrix ?? []).map((finding, index) => ({ finding, index })).filter(({ finding }) => filter === 'all' || (filter === 'visual' ? getFlagged(finding) : finding.status === filter));
  const currentFinding = selectedFinding === undefined ? undefined : analysis?.synthesis_matrix[selectedFinding];
  const sourcesComplete = analysis?.source_reports?.filter((item) => item.state === 'ok').length;
  const verified = analysis?.mode === 'mock' ? 0 : new Set((analysis?.synthesis_matrix ?? []).flatMap((item) => item.evidence).filter((segment) => segment.verified).map((segment) => `${segment.paper_id}|${segment.locator ?? segment.page}|${segment.quote}`)).size;
  const reportedSources = (analysis?.source_reports ?? []).filter((item) => item.state !== 'ok' && item.state !== 'no_results' && item.state !== 'cached');
  const partial = reportedSources.length > 0 || (analysis?.warnings ?? []).some((warning) => /synthesis: (deterministic fallback|insufficient evidence)|Extraction: no source text/i.test(warning));
  const ranAudits = Object.values(audits).filter((item) => 'result' in item).length;
  const hasFigures = Boolean(analysis?.mode !== 'mock' && analysis?.papers.some((paper) => paper.figures.length > 0));

  return <>
    <header className="app-header"><div className="app-bar">
      <button className="brand" type="button" onClick={() => setView('workbench')}><span className="brand-mark"><Radar size={20}/></span><span>STEM<span>2</span>Connect</span></button>
      <nav aria-label="Product views"><button className={view === 'workbench' ? 'nav-active' : ''} aria-current={view === 'workbench' ? 'page' : undefined} onClick={() => setView('workbench')} type="button"><Layers3 size={16}/> Workbench</button><button className={view === 'datasets' ? 'nav-active' : ''} aria-current={view === 'datasets' ? 'page' : undefined} onClick={() => setView('datasets')} type="button"><Database size={16}/> Datasets</button></nav>
      <button className="attribution-link" type="button" onClick={() => setShowAttribution(true)}><Sparkles size={16}/> <span>AI attribution</span></button>
    </div></header>
    <main className="app-main" id="main-content">
      {view === 'datasets' ? <DatasetsPane /> : <>
        <div className="view-header"><div><h1>Research workbench</h1><p>Compare evidence, identify protocol differences, and plan a test.</p></div><RunStatus origin={origin} partial={partial} busy={busy} connection={connection}/></div>
        <div className="workbench-grid">
          <section className="pane input-pane" aria-labelledby="hypothesis-title">
            <div className="pane-heading"><span className="section-icon teal"><Beaker size={17}/></span><div><h2 id="hypothesis-title">Hypothesis</h2><p>Choose a preset or run a search</p></div></div>
            <div className="input-content">
              <div className="subhead"><h3>Research presets</h3></div><div className="preset-list">{presets.map((preset, index) => <button type="button" className={`preset-card ${activePreset === preset.id ? 'preset-active' : ''}`} key={preset.id} disabled={busy} onClick={() => loadPreset(preset)}><span className="preset-icon">{index === 0 ? <FileSearch size={17}/> : <Binary size={17}/>}</span><span><strong>{preset.title}</strong><small>{preset.description}</small></span><ArrowUpRight size={15}/></button>)}</div>
              <form className="analysis-form" onSubmit={submit}>
                <label htmlFor="hypothesis">Your hypothesis</label><textarea id="hypothesis" name="hypothesis" rows={5} value={hypothesis} onChange={(event) => { setHypothesis(event.target.value); setActivePreset(undefined); }} maxLength={1600} placeholder="What claim do you want to test?" />
                <label htmlFor="domain">Research domain</label><select id="domain" value={domain} onChange={(event) => { setDomain(event.target.value); setActivePreset(undefined); }}>{Array.from(new Set([...DOMAINS, domain])).map((value) => <option key={value}>{value}</option>)}</select>
                <button className="primary-button" type="submit" disabled={busy || hypothesis.trim().length < 12}>{busy ? <LoaderCircle size={18} className="spin" /> : <SearchIcon/>}{busy ? 'Analyzing…' : 'Analyze hypothesis'}{!busy && <ArrowRight size={15} className="button-tail"/>}</button>
                {busy && <button className="text-button cancel-button" type="button" onClick={cancelRun}>Cancel request</button>}
              </form>
              {notice && <p className="inline-error" role="status"><CircleAlert size={15}/>{notice}</p>}
              {connection === 'offline' && <div className="offline-note"><p>The analysis API is unreachable. You can open an illustrative blueprint sample.</p><button className="text-button" type="button" onClick={showMock}><ArrowDownToLine size={14}/> Open mock preview</button></div>}
              <div className="source-section"><div className="subhead"><h3>Research sources</h3></div><div className="provider-list">{Array.from(new Set([...INSTITUTES, ...((analysis?.mode !== 'mock' && analysis?.stats.institutes_queried) || [])])).map((name) => {
                const report = analysis?.source_reports?.find((item) => item.source.toLowerCase() === name.toLowerCase());
                return <span className={`provider-chip ${report?.state === 'ok' || report?.state === 'cached' ? 'provider-ok' : ''}`} key={name} title={report ? `${SOURCE_LABELS[report.state] || report.state}${report.detail ? ` · ${report.detail}` : ''}` : `${name} is a configured source`}><i/>{name}</span>;
              })}</div></div>
            </div>
          </section>
          <section className="pane findings-pane" aria-labelledby="findings-title" ref={findingSection}>
            <div className="pane-heading"><span className="section-icon blue"><Layers3 size={17}/></span><div><h2 id="findings-title">Evidence matrix</h2><p>Compare findings across research protocols</p></div>{busy && <LoaderCircle className="spin pane-spinner" size={18}/>}</div>
            {analysis ? <>
              <div className="metric-strip" aria-label={analysis.mode === 'mock' ? 'Illustrative sample metrics' : 'Analysis metrics'}><div><small>{analysis.mode === 'mock' ? 'Example papers' : 'Papers analyzed'}</small><strong>{analysis.stats.papers_analyzed}</strong></div><div><small>Source matches</small><strong>{verified}</strong></div><div><small>Plot flags</small><strong>{auditedFlags.length}</strong></div></div>
              <div className="results-body">
                {origin === 'mock' && <div className="soft-alert"><CircleAlert size={15}/>Example findings and metrics from the blueprint. Excerpts are unverified.</div>}
                {reportedSources.length > 0 && <details className="provider-details"><summary>{reportedSources.length} provider {reportedSources.length === 1 ? 'notice' : 'notices'} {sourcesComplete !== undefined ? `· ${sourcesComplete} available` : ''}</summary>{reportedSources.map((item) => <p key={item.source}><strong>{item.source}</strong> · {SOURCE_LABELS[item.state] || item.state}{item.detail ? ` · ${item.detail}` : ''}</p>)}</details>}
                {(analysis.warnings ?? []).filter((warning) => origin !== 'mock' || warning !== MOCK.warnings?.[0]).map((warning, index) => <p className="soft-alert" key={index}><CircleAlert size={15}/>{warning}</p>)}
                <div className="filters" aria-label="Filter evidence findings">{FILTERS.map((option) => <button key={option.id} type="button" aria-pressed={filter === option.id} onClick={() => setFilter(option.id)}>{option.title}</button>)}</div>
                {items.length ? <div className="findings-list">{items.map(({ finding, index }) => <FindingCard key={`${index}-${finding.dimension}`} finding={finding} analysis={analysis} marked={getFlagged(finding)} onOpen={() => setSelectedFinding(index)}/>)}</div> : <div className="small-empty">{filter === 'visual' ? <ScanLine size={24}/> : <FileSearch size={24}/>}<p>{filter === 'all' ? 'No evidence findings were returned.' : filter === 'visual' && auditing ? 'Plot classification is running.' : 'No findings matched this filter.'}</p></div>}
                {hasFigures && <div className="matrix-audit-state" aria-live="polite"><ScanLine size={16}/>{auditing ? 'Auditing source figures locally…' : `${ranAudits} ${ranAudits === 1 ? 'figure' : 'figures'} classified in browser`}</div>}
                {synthesisNote && <p className="detail-footnote">{synthesisNote}</p>}
              </div>
            </> : <div className="matrix-empty"><div className="empty-orbit"><FileSearch size={35}/></div><h3>{busy ? 'Examining the hypothesis' : 'No analysis selected'}</h3><p>{busy ? 'Retrieval and synthesis can take a moment.' : 'Open a research preset or analyze a hypothesis to compare findings and inspect their source excerpts.'}</p></div>}
          </section>
          <ExperimentPane analysis={analysis} />
        </div>
      </>}
    </main>
    {currentFinding && analysis && <EvidenceDialog analysis={analysis} finding={currentFinding} audits={audits} auditing={auditing} onClose={() => setSelectedFinding(undefined)}/>}
    {showAttribution && <Modal title="AI architecture and attribution" onClose={() => setShowAttribution(false)}><div className="dialog-scroll attribution-dialog"><dl><div><dt><Activity size={18}/> Evidence analysis</dt><dd>Configured inference assists with search, comparison, and risk drafting. A separate text check verifies source matches.</dd></div><div><dt><ScanLine size={18}/> Browser plot classifier</dt><dd>TensorFlow.js runs a Teachable Machine-compatible plot model locally if model assets are available. The tag describes the plot’s appearance.</dd></div><div><dt><Braces size={18}/> Experiment code</dt><dd>Selected risk controls are inserted into a downloadable, editable Python template. The built-in benchmark runs its own fixed preset.</dd></div><div><dt><Sparkles size={18}/> Development tools</dt><dd>OpenAI Codex assisted with implementation and testing. The README lists model and tool credits.</dd></div></dl></div></Modal>}
  </>;
}

function SearchIcon() {
  return <FileSearch size={17}/>;
}
