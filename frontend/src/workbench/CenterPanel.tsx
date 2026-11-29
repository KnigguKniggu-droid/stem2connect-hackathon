'use client';

import { useMemo, useRef, useState, type CSSProperties, type KeyboardEvent, type SyntheticEvent } from 'react';
import { ArrowRight, Check, CircleSlash, KeyRound, LoaderCircle, ScanLine, ShieldCheck, Table2, TriangleAlert, X } from 'lucide-react';
import {
  cellEvidence, citedSummary, combineStances, computedTable, hasMatchedQuote, INSTITUTES, matrixColumns, measuredTable, methodRows, PLOT_FLAG_THRESHOLD, shortTitle, SOURCE_LABELS, STANCE_META, statusMeta,
  type Analysis, type DrawerTarget, type Finding, type Origin, type Paper, type SourceQueryReport, type SourceState, type Stance,
  provenanceLabel,
} from './model';
import { figureKey, type AuditState, type OpenEvidence } from './Workbench';
import { FigureThumb } from './FigureCard';
import { WordRing } from './WordRing';
import { jobProgressLabel, type JobProgress } from './analysisJobs';
import { useArrival, useTicker } from './motion';

type Tab = 'matrix' | 'methods' | 'studies';
const FILTERS = [
  { id: 'all', label: 'All' }, { id: 'CONTRADICTION', label: 'Contradictions' }, { id: 'CONFOUNDED', label: 'Confounded' },
  { id: 'CONSENSUS', label: 'Consensus' }, { id: 'UNTESTED', label: 'Untested' }, { id: 'plots', label: 'Plot flags' },
];

function plotFlags(analysis: Analysis | undefined, audits: Record<string, AuditState>) {
  const papers = new Set<string>();
  let figureCount = 0;
  if (!analysis || analysis.mode === 'mock') return { papers, figureCount };
  for (const paper of analysis.papers) for (const figure of paper.figures) {
    const audit = audits[figureKey(paper.paper_id, figure.figure_id)];
    if (audit && 'pending' in audit) continue;
    const result = audit && 'result' in audit ? audit.result : figure.tm_audit;
    if (!result?.is_anomalous) continue;
    papers.add(paper.paper_id);
    figureCount += 1;
  }
  return { papers, figureCount };
}

function gridKeys(event: KeyboardEvent<HTMLDivElement>) {
  const el = event.target as HTMLElement;
  const r = Number(el.dataset.r), c = Number(el.dataset.c);
  if (Number.isNaN(r)) return;
  const move: Record<string, [number, number]> = { ArrowRight: [0, 1], ArrowLeft: [0, -1], ArrowDown: [1, 0], ArrowUp: [-1, 0] };
  const step = move[event.key];
  if (!step) return;
  const next = event.currentTarget.querySelector<HTMLElement>(`[data-r="${r + step[0]}"][data-c="${c + step[1]}"]`);
  if (next) { event.preventDefault(); next.focus(); }
}

// Assembly in reading order (enter-kinds I4-S2's order, control-register timing): the column heads, then each row's
// head and its cells left to right. Steps shrink with size so the last mark starts by about 360 ms.
const delay = (ms: number) => ({ '--d': `${Math.round(ms)}ms` }) as CSSProperties;

// Crosshair: the row and the column head under the pointer or keyboard focus carry data-hot (set on the DOM, no
// re-render); the row index goes to the finding preview under the table, which only re-renders when it changes.
function useCrosshair(onRow: (r: number) => void) {
  const hot = useRef<Element[]>([]);
  return (event: SyntheticEvent<HTMLTableElement>) => {
    hot.current.forEach((el) => el.removeAttribute('data-hot'));
    hot.current = [];
    if (event.type === 'pointerleave' || event.type === 'blur') return;
    const cell = (event.target as Element).closest?.('td, tbody th');
    if (!cell || !event.currentTarget.contains(cell)) return;
    const head = cell.tagName === 'TD' ? event.currentTarget.tHead?.rows[0]?.cells[(cell as HTMLTableCellElement).cellIndex] : undefined;
    hot.current = [cell.parentElement, head].filter((el): el is HTMLElement => Boolean(el));
    hot.current.forEach((el) => el.setAttribute('data-hot', ''));
    const r = Number((cell.parentElement as HTMLElement | null)?.dataset.row);
    if (Number.isInteger(r)) onRow(r);
  };
}

// The finding under the pointer or focus, read without opening anything; "Open finding" opens the same drawer as
// its row head. Defaults to the first row, so the strip is never empty.
function Peek({ analysis, row, columns, onOpen }: { analysis: Analysis; row: { finding: Finding; index: number }; columns: Paper[]; onOpen: OpenEvidence }) {
  const { finding, index } = row;
  const status = statusMeta(finding.status);
  const tally = new Map<Stance, number>();
  for (const paper of columns) {
    const stance = combineStances(cellEvidence(finding, paper.paper_id));
    if (stance) tally.set(stance, (tally.get(stance) ?? 0) + 1);
  }
  const studies = new Set(finding.evidence.map((e) => e.paper_id)).size;
  return <section className="peek" aria-labelledby="peek-title" data-element="finding-peek">
    <div className="peek-in">
      <div className="peek-head">
        <span className={`status tone-${status.tone}`}><span aria-hidden="true">{status.mark}</span>{status.label}</span>
        <h3 id="peek-title" className="peek-title">{finding.dimension}</h3>
      </div>
      {finding.consensus_summary && <p className="peek-summary">{finding.consensus_summary}</p>}
      {finding.confounding_factor && <p className="peek-why"><strong>Why the studies may disagree</strong> {finding.confounding_factor}</p>}
      <div className="peek-foot">
        <p className="peek-tally">{[...tally].map(([stance, n]) => <span key={stance} className={`st-${stance}`}><span aria-hidden="true">{STANCE_META[stance].mark}</span>{n} {STANCE_META[stance].label.toLowerCase()}</span>)}
          <span className="peek-of num">across {studies} stud{studies === 1 ? 'y' : 'ies'}{analysis.mode === 'mock' ? ' (sample)' : ''}</span></p>
        <button type="button" className="btn btn-secondary btn-s" onClick={(event) => onOpen({ kind: 'row', row: index }, event.currentTarget)}>Open finding<ArrowRight size={13} aria-hidden="true" /></button>
      </div>
    </div>
  </section>;
}

function Matrix({ analysis, rows, columns, flagged, assemble, openTarget, onOpen, onPeek }: { analysis: Analysis; rows: { finding: Finding; index: number }[]; columns: Paper[]; flagged: Set<string>; assemble: boolean; openTarget?: DrawerTarget; onOpen: OpenEvidence; onPeek: (r: number) => void }) {
  const crosshair = useCrosshair(onPeek);
  const rowStep = Math.min(60, 220 / Math.max(rows.length, 1));
  const cellStep = Math.min(22, 80 / Math.max(columns.length, 1));
  const openRow = openTarget?.kind === 'row' ? openTarget.row : undefined;
  const openPaper = openTarget && 'paperId' in openTarget ? openTarget.paperId : undefined;
  return <div className="matrix-scroll" onKeyDown={gridKeys} data-element="I4-S2" data-assemble={assemble ? '' : undefined}>
    <table className="matrix" aria-label="Findings by study" onPointerOver={crosshair} onPointerLeave={crosshair} onFocus={crosshair} onBlur={crosshair}>
      <thead><tr>
        <th scope="col" className="corner">Finding</th>
        {columns.map((paper, c) => <th scope="col" key={paper.paper_id} data-open={openTarget?.kind === 'paper' && openPaper === paper.paper_id ? '' : undefined}>
          <button type="button" className="col-head" style={delay(c * cellStep)} data-r={-1} data-c={c} title={paper.title} onClick={(event) => onOpen({ kind: 'paper', paperId: paper.paper_id }, event.currentTarget)}>
            <span>{shortTitle(paper)}</span>{flagged.has(paper.paper_id) && <ScanLine size={12} aria-label="has a flagged plot" />}
          </button>
        </th>)}
      </tr></thead>
      <tbody>{rows.map(({ finding, index }, r) => {
        const status = statusMeta(finding.status);
        const rowStart = 60 + r * rowStep;
        return <tr key={`${index}-${finding.dimension}`} data-row={r} data-open={openRow === index ? '' : undefined}>
          <th scope="row">
            <button type="button" className="row-head" style={delay(rowStart)} data-r={r} data-c={-1} onClick={(event) => onOpen({ kind: 'row', row: index }, event.currentTarget)}>
              <span className={`status tone-${status.tone}`}><span aria-hidden="true">{status.mark}</span>{status.label}</span>
              <span className="row-title">{finding.dimension}</span>
              <ArrowRight size={14} className="row-go" aria-hidden="true" />
            </button>
          </th>
          {columns.map((paper, c) => {
            const items = cellEvidence(finding, paper.paper_id);
            const stance = combineStances(items);
            if (!stance) return <td key={paper.paper_id}><span className="cell cell-empty" style={delay(rowStart + (c + 1) * cellStep)} data-r={r} data-c={c} tabIndex={-1} aria-label={`${paper.title}: no excerpt for this finding`}>·</span></td>;
            const verified = analysis.mode !== 'mock' && items.some(hasMatchedQuote);
            const summaries = analysis.mode === 'mock' ? 0 : items.filter(citedSummary).length;
            const tables = analysis.mode === 'mock' ? 0 : items.filter(computedTable).length;
            const measurements = analysis.mode === 'mock' ? 0 : items.filter(measuredTable).length;
            const excerpts = items.length - summaries - tables - measurements;
            const contents = [
              excerpts && `${excerpts} excerpt${excerpts === 1 ? '' : 's'}`,
              summaries && `${summaries} cited ${summaries === 1 ? 'summary' : 'summaries'}`,
              tables && `${tables} table calculation${tables === 1 ? '' : 's'}`,
              measurements && `${measurements} table value${measurements === 1 ? '' : 's'}`,
            ].filter(Boolean).join(' and ');
            const meta = STANCE_META[stance];
            return <td key={paper.paper_id} data-open={openRow === index && openPaper === paper.paper_id ? '' : undefined}>
              <button type="button" className={`cell st-${stance}`} style={delay(rowStart + (c + 1) * cellStep)} data-r={r} data-c={c}
                aria-label={`${meta.label}: ${contents} from ${paper.title}${verified ? ', source-matched' : ''}`}
                onClick={(event) => onOpen({ kind: 'row', row: index, paperId: paper.paper_id }, event.currentTarget)}>
                <span className="cell-mark" aria-hidden="true">{meta.mark}</span>
                <span className="cell-word">{meta.label}</span>
                {verified && <ShieldCheck size={12} className="cell-check" aria-hidden="true" />}
                {(tables > 0 || measurements > 0) && <Table2 size={12} className="cell-check" aria-hidden="true" />}
                {items.length > 1 && <span className="cell-count num" aria-hidden="true">{items.length}</span>}
              </button>
            </td>;
          })}
        </tr>;
      })}</tbody>
    </table>
  </div>;
}

function Methods({ columns, onOpen }: { columns: Paper[]; onOpen: OpenEvidence }) {
  const rows = methodRows(columns);
  if (!rows.length) return <div className="empty-inline"><p>No study setups were extracted for these papers. Open a study to read its excerpts.</p></div>;
  return <div className="matrix-scroll">
    <table className="matrix methods" aria-label="Study setups compared">
      <thead><tr><th scope="col" className="corner">Setup</th>{columns.map((p) => <th scope="col" key={p.paper_id}><span className="col-head static" title={p.title}>{shortTitle(p)}</span></th>)}</tr></thead>
      <tbody>{rows.map((row) => <tr key={row.key} className={row.differs ? 'differs' : ''}>
        <th scope="row"><span className="row-title">{row.label}</span>{row.differs && <span className="status tone-limit"><span aria-hidden="true">≠</span>Differs</span>}</th>
        {columns.map((paper, c) => {
          const value = row.values[c];
          const source = paper.setup_evidence?.[row.key];
          if (!value) return <td key={paper.paper_id}><span className="method-empty">Not reported</span></td>;
          return <td key={paper.paper_id}>{source
            ? <button type="button" className="method-cell" onClick={(event) => onOpen({ kind: 'paper', paperId: paper.paper_id, field: row.key }, event.currentTarget)}>{value}<span className="src-link">{source.locator || 'Source'}</span></button>
            : <span className="method-cell static">{value}</span>}</td>;
        })}
      </tr>)}</tbody>
    </table>
  </div>;
}

function Studies({ analysis, audits, onOpen }: { analysis: Analysis; audits: Record<string, AuditState>; onOpen: OpenEvidence }) {
  return <ul className="studies">{matrixColumns(analysis).map((paper) => {
    const kinds = (paper.findings ?? []).reduce<Record<string, number>>((acc, f) => ({ ...acc, [f.kind]: (acc[f.kind] ?? 0) + 1 }), {});
    const evidence = paper.evidence ?? [];
    const tables = analysis.mode === 'mock' ? 0 : evidence.filter(computedTable).length;
    const measurements = analysis.mode === 'mock' ? 0 : evidence.filter(measuredTable).length;
    const excerpts = evidence.length - tables - measurements;
    return <li key={paper.paper_id} className="study">
      <button type="button" className="study-main" onClick={(event) => onOpen({ kind: 'paper', paperId: paper.paper_id }, event.currentTarget)}>
        <strong>{paper.title}</strong>
        <span className="study-meta">{[paper.year, paper.sources.join(' + '), provenanceLabel(paper.provenance)].filter(Boolean).join(' · ')}</span>
        <span className="study-counts">{Object.entries(kinds).map(([k, n]) => <span key={k} className="tag">{n} {k.replace('_', ' ').toLowerCase()}{n > 1 ? 's' : ''}</span>)}
          {!paper.findings?.length && (excerpts > 0 || (tables === 0 && measurements === 0)) && <span className="tag">{excerpts} excerpts</span>}
          {tables > 0 && <span className="tag">{tables} table calculation{tables === 1 ? '' : 's'}</span>}
          {measurements > 0 && <span className="tag">{measurements} table value{measurements === 1 ? '' : 's'}</span>}</span>
      </button>
      {paper.figures.length > 0 && <div className="thumbs">{paper.figures.slice(0, 4).map((figure) =>
        <FigureThumb key={figure.figure_id} paper={paper} figure={figure} audit={audits[figureKey(paper.paper_id, figure.figure_id)]} onOpen={(trigger) => onOpen({ kind: 'paper', paperId: paper.paper_id }, trigger)} />)}</div>}
    </li>;
  })}</ul>;
}

function Kpi({ value }: { value: number }) {
  return <>{useTicker(value)}</>;
}

const STAGES = [
  ['query_expansion', 'query expansion'],
  ['literature_search', 'search'],
  ['paper_review', 'paper review'],
  ['cross_paper_synthesis', 'synthesis'],
] as const;

function formatDuration(seconds: number) {
  const rounded = Math.round(seconds);
  if (rounded < 60) return `${rounded} s`;
  return `${Math.floor(rounded / 60)}:${String(rounded % 60).padStart(2, '0')}`;
}

function StageTimes({ stats }: { stats: Analysis['stats'] }) {
  const times = stats.stage_seconds;
  if (times?.total == null) return null;
  const parts = [`Server time ${formatDuration(times.total)}`];
  for (const [key, label] of STAGES) {
    const seconds = times[key];
    if (seconds != null) parts.push(`${label} ${formatDuration(seconds)}`);
  }
  return <p className="hint stage-times num">{parts.join(' · ')}</p>;
}

const LIMITED_SOURCES = new Set<SourceState>(['partial', 'unavailable', 'auth_required', 'rate_limited', 'deferred']);
const DOI_QUERY = /^(?:https?:\/\/(?:dx\.)?doi\.org\/|doi:\s*)?10\.\d{4,9}\/\S+$/i;

function SourceIcon({ state }: { state?: SourceState }) {
  if (!state) return <span className="src-dot idle" aria-hidden="true" />;
  if (state === 'ok' || state === 'cached') return <Check size={14} aria-hidden="true" className="src-ok" />;
  if (state === 'no_results') return <CircleSlash size={14} aria-hidden="true" className="src-mute" />;
  if (state === 'auth_required') return <KeyRound size={14} aria-hidden="true" className="src-warn" />;
  if (LIMITED_SOURCES.has(state) && state !== 'unavailable') return <TriangleAlert size={14} aria-hidden="true" className="src-warn" />;
  return <X size={14} aria-hidden="true" className="src-bad" />;
}

function sourceQueryLabel(query: string, index: number, source: string) {
  const value = query.trim();
  if (DOI_QUERY.test(value)) return 'DOI lookup';
  if (/^https?:\/\/\S+$/i.test(value)) return 'URL lookup';
  const searchLabel = INSTITUTES.includes(source) ? ['Supporting', 'Challenging'][index] : undefined;
  return searchLabel ?? `Query ${index + 1}`;
}

function SourceQuery({ item, index, source }: { item: SourceQueryReport; index: number; source: string }) {
  const completed = item.state === 'ok' || item.state === 'no_results';
  return <li title={item.query}>
    <span className="src-q">{sourceQueryLabel(item.query, index, source)}</span>
    <span className="num">{completed && <>{item.count}<span className="sr-only"> {item.count === 1 ? 'record' : 'records'}</span></>}</span>
    <span className="src-attempt-state">{SOURCE_LABELS[item.state] ?? item.state}</span>
    {item.detail && <span className="src-attempt-detail">{item.detail}</span>}
  </li>;
}

/** Literature indexes and lookups used for this result. */
function Sources({ analysis, origin }: { analysis: Analysis; origin?: Origin }) {
  const reports = analysis.source_reports ?? [];
  return <div className="block sources-block">
    <h3 className="label-s">Sources {origin === 'preset' || origin === 'offline' ? <span className="hint-inline">for this preset</span> : null}</h3>
    <ul className="sources">{Array.from(new Set([...INSTITUTES, ...reports.map((r) => r.source)])).map((name) => {
      const report = reports.find((r) => r.source.toLowerCase() === name.toLowerCase());
      const queries = report?.queries ?? [];
      return <li key={name}>
        <SourceIcon state={report?.state} />
        <span className="src-name">{name}</span>
        <span className="src-state">{report ? SOURCE_LABELS[report.state] ?? report.state : origin ? 'Not used' : 'Not searched yet'}</span>
        {report?.detail && <span className="src-detail">{report.detail}</span>}
        {queries.length > 0 && <ul className="src-queries" aria-label="Search attempts">{queries.map((item, i) =>
          <SourceQuery key={i} item={item} index={i} source={name} />)}</ul>}
      </li>;
    })}</ul>
  </div>;
}

function ViewHead() {
  return <div className="pane-head view-head"><h2 id="m-title" tabIndex={-1}>Evidence matrix</h2></div>;
}

function SearchCoverage({ analysis }: { analysis: Analysis }) {
  const candidates = analysis.stats.paper_candidates;
  const limitedText = analysis.papers.filter(({ provenance }) => provenance === 'abstract' || provenance === 'metadata').length;
  const limitedSources = (analysis.source_reports ?? []).filter(({ state }) => LIMITED_SOURCES.has(state));
  const limits = limitedSources.map(({ source, state }) => `${source} (${SOURCE_LABELS[state].toLowerCase()})`);

  return <>
    {(candidates != null || limitedText > 0) && <p className="hint search-coverage">
      {candidates != null && <span>{candidates} candidate{candidates === 1 ? '' : 's'} found</span>}
      {limitedText > 0 && <span>{limitedText} displayed {limitedText === 1 ? 'record has' : 'records have'} only an abstract or metadata</span>}
    </p>}
    {limits.length > 0 && <p className="note note-warn">Search coverage limited by {limits.join(', ')}.</p>}
  </>;
}

export function CenterPanel({ analysis, origin, busy, audits, auditNote, onOpen, openTarget, onAsk, onCancel, onNext }: {
  analysis?: Analysis; origin?: Origin; busy?: { kind: string; started: number; progress?: JobProgress; cancelRequested?: boolean }; audits: Record<string, AuditState>; auditNote?: string; onOpen: OpenEvidence;
  openTarget?: DrawerTarget; onAsk: () => void; onCancel: () => void; onNext: () => void;
}) {
  const [tab, setTab] = useState<Tab>('matrix');
  const [filter, setFilter] = useState('all');
  const [peek, setPeek] = useState({ id: '', r: 0 });
  const { papers: flagged, figureCount: flaggedFigures } = useMemo(() => plotFlags(analysis, audits), [analysis, audits]);
  const columns = useMemo(() => (analysis ? matrixColumns(analysis) : []), [analysis]);
  // Once per result (query_id), never on a tab, filter or figure-audit re-render.
  const assemble = useArrival(analysis?.query_id, 900);

  if (busy) return <section className="pane pane-center view view-evidence" id="matrix" aria-labelledby="m-title"
    aria-busy="true" data-job-stage={busy.progress?.stage}>
    <ViewHead />
    <div className="empty-state wb-loading">
      {busy.kind === 'live'
        ? <WordRing startedAt={busy.progress ? undefined : busy.started} elapsedSeconds={busy.progress?.elapsedSeconds} />
        : <LoaderCircle size={28} className="spin" aria-hidden="true" />}
      <h3>{busy.progress ? jobProgressLabel(busy.progress) : busy.kind === 'live' ? 'Searching for evidence…' : 'Loading preset…'}</h3>
      {busy.progress && <p>Reload this page to reconnect to the search.</p>}
      {busy.kind === 'live' && <>
        <button type="button" className="btn btn-quiet" disabled={busy.cancelRequested} onClick={onCancel}>Cancel search</button>
      </>}
    </div>
  </section>;

  // First use, before any result (reached by the skip link): what will appear, one action back to the question.
  if (!analysis) return <section className="pane pane-center view view-evidence" id="matrix" aria-labelledby="m-title">
    <ViewHead />
    <div className="empty-state">
      <h3>The evidence matrix appears here</h3>
      <p>Each study’s stance on each finding, with the quote behind it matched to its source.</p>
      <button type="button" className="btn btn-secondary" onClick={onAsk}>Ask a question or open a preset<ArrowRight size={15} className="wb-go" aria-hidden="true" /></button>
    </div>
  </section>;

  const all = analysis.synthesis_matrix.map((finding, index) => ({ finding, index }));
  const rows = all.filter(({ finding }) => filter === 'all' || (filter === 'plots' ? finding.evidence.some((e) => flagged.has(e.paper_id)) : finding.status === filter));
  const sourceEvidence = analysis.mode === 'mock' ? [] : analysis.synthesis_matrix.flatMap((f) => f.evidence);
  const verified = new Set(sourceEvidence.filter(hasMatchedQuote).map((e) => `${e.paper_id}|${e.locator ?? e.page}|${e.quote}`)).size;
  const hasTableComputation = sourceEvidence.some(computedTable);
  const hasTableMeasurement = sourceEvidence.some(measuredTable);
  const audited = Object.values(audits).filter((a) => 'result' in a).length;
  const pending = Object.values(audits).some((a) => 'pending' in a);
  const figures = analysis.mode === 'mock' ? 0 : analysis.papers.reduce((n, p) => n + p.figures.length, 0);
  const conflicts = analysis.synthesis_matrix.filter((f) => f.status === 'CONTRADICTION' || f.status === 'CONFOUNDED').length;
  const warnings = analysis.warnings ?? [];
  const live = origin === 'live';
  const analyzed = analysis.stats.papers_analyzed ?? (live ? undefined : analysis.papers.length);
  const coverageWarnings = warnings.filter((note) => note.startsWith('Requested study 10.'));
  const otherWarnings = warnings.filter((note) => !note.startsWith('Requested study 10.'));

  return <section className="pane pane-center view view-evidence" id="matrix" aria-labelledby="m-title">
    <ViewHead />
    <dl className="kpis" key={analysis.query_id} data-element="kpi-tick">
      <div><dt>{live ? 'Studies analyzed' : 'Studies'}</dt><dd className="num">{analyzed == null ? <span aria-label="Unknown">—</span> : <Kpi value={analyzed} />}</dd></div>
      <div><dt>Source-matched quotes</dt><dd className="num"><Kpi value={verified} /></dd></div>
      <div><dt>Conflicts or confounds</dt><dd className="num"><Kpi value={conflicts} /></dd></div>
      <div><dt>Plot flags</dt><dd className="num"><Kpi value={flaggedFigures} /><small> / {figures} figs</small></dd></div>
    </dl>
    {live && <SearchCoverage analysis={analysis} />}
    {warnings.some((w) => /Synthesis: (?:deterministic fallback|.*\(no source-backed comparison rows\))/i.test(w)) && <p className="note note-warn">The model returned no usable comparisons. Review the excerpts matched to their sources to compare the studies yourself.</p>}
    {coverageWarnings.map((warning) => <p key={warning} className="note note-warn">{warning}</p>)}
    {origin === 'mock' && <p className="note note-warn">Illustrative blueprint sample. These papers, quotes and counts are not real.</p>}
    {otherWarnings.length > 0 && <details className="warnings"><summary>{otherWarnings.length} note{otherWarnings.length > 1 ? 's' : ''} from the server</summary><ul>{otherWarnings.map((w, i) => <li key={i}>{w}</li>)}</ul></details>}
    <div className="ev-tools">
      <div className="tabs" role="tablist" aria-label="Comparison view">
        {([['matrix', `Findings × studies`], ['methods', 'Methods'], ['studies', `Studies (${analysis.papers.length})`]] as [Tab, string][]).map(([id, label]) =>
          <button key={id} role="tab" type="button" aria-selected={tab === id} onClick={() => setTab(id)}>{label}</button>)}
      </div>
      {tab === 'matrix' && <div className="filters" role="group" aria-label="Filter findings">{FILTERS.map((f) => <button key={f.id} type="button" aria-pressed={filter === f.id} onClick={() => setFilter(f.id)}>{f.label}</button>)}</div>}
    </div>
    {tab === 'matrix' && <>
      {rows.length ? <Matrix analysis={analysis} rows={rows} columns={columns} flagged={flagged} assemble={assemble} openTarget={openTarget} onOpen={onOpen}
        onPeek={(r) => setPeek((p) => (p.id === analysis.query_id && p.r === r ? p : { id: analysis.query_id, r }))} />
        : <div className="empty-inline"><p>{filter === 'plots' ? (pending ? 'The browser is still classifying figures.' : 'No finding cites a study with a flagged plot.') : `No ${FILTERS.find((f) => f.id === filter)?.label.toLowerCase()} in this analysis.`}</p><button type="button" className="btn btn-quiet" onClick={() => setFilter('all')}>Show all findings</button></div>}
      <p className="legend" aria-label="Legend" data-assemble={assemble ? '' : undefined}>
        {(['supports', 'refutes', 'limitation', 'context'] as const).map((s) => <span key={s} className={`st-${s}`}><span aria-hidden="true">{STANCE_META[s].mark}</span> {STANCE_META[s].label}</span>)}
        <span><ShieldCheck size={12} aria-hidden="true" /> quote matched in source</span>
        {hasTableComputation && <span><Table2 size={12} aria-hidden="true" /> Computed from table</span>}
        {hasTableMeasurement && <span><Table2 size={12} aria-hidden="true" /> Value from table</span>}
      </p>
      {rows.length > 0 && <Peek analysis={analysis} row={rows[peek.id === analysis.query_id ? Math.min(peek.r, rows.length - 1) : 0]} columns={columns} onOpen={onOpen} />}
    </>}
    {tab === 'methods' && <Methods columns={columns} onOpen={onOpen} />}
    {tab === 'studies' && <Studies analysis={analysis} audits={audits} onOpen={onOpen} />}
    <div className="ev-foot">
      <div className="ev-notes">
        {figures > 0 && <p className="audit-line" aria-live="polite"><ScanLine size={14} aria-hidden="true" />{pending ? 'Classifying figures in your browser…' : `${audited} of ${figures} figures classified in your browser. Non-clean labels at ${PLOT_FLAG_THRESHOLD * 100}%+ confidence receive a suggested flag.`}</p>}
        {auditNote && <p className="hint">{auditNote}</p>}
        {origin === 'live' && <StageTimes stats={analysis.stats} />}
      </div>
      <Sources analysis={analysis} origin={origin} />
    </div>
    <div className="view-next ev-next">
      <button type="button" className="btn btn-primary btn-sweep wb-next" onClick={onNext}>Next: plan the experiment<ArrowRight size={16} className="wb-go" aria-hidden="true" /></button>
    </div>
  </section>;
}
