'use client';

import { useEffect, useLayoutEffect, useMemo, useRef, useState, type CSSProperties } from 'react';
import { ArrowRight, BookOpen, Check, Download, FlaskConical, LoaderCircle, Play, TriangleAlert } from 'lucide-react';
import controlCatalog from '../../../shared/benchmark-controls.json';
import { CopyAction } from './CopyAction';
import { api, compileWithMarks, formatValue, hasMatchedQuote, rankRisks, sha256, type Ablation, type Analysis, type Origin } from './model';
import type { OpenEvidence } from './Workbench';
import { useFlip } from './motion';

const SEVERITY = { HIGH: { label: 'High risk', mark: '!!!' }, MEDIUM: { label: 'Medium risk', mark: '!!' }, LOW: { label: 'Low risk', mark: '!' } } as Record<string, { label: string; mark: string }>;
type BenchmarkProfile = NonNullable<Analysis['starter_code']['benchmark_profile']>;
const LEGACY_PROFILES: Partial<Record<string, BenchmarkProfile>> = {
  'stem2connect_quantization.py': 'quantization',
  'stem2connect_long_context.py': 'long-context',
  'stem2connect_generic.py': 'generic',
};
const CONTROL_SCOPES = new Map<string, Partial<Record<BenchmarkProfile, string>>>(
  Object.values(controlCatalog).map(control => [control.patch, control.scopes]),
);

const NONE = new Set<string>();
const order = (i: number) => ({ '--i': Math.min(i, 8) }) as CSSProperties;

// Added lines are keyed by their control and offset (base lines by their base index), so a toggle mounts exactly the
// lines it inserts; those carry .ln-fresh once: the accent bar grows (scaleY) and the text fades in. No height change.
function CodeView({ source, marks, fresh }: { source: string; marks: Map<number, string>; fresh: Set<string> }) {
  const pre = useRef<HTMLPreElement>(null);
  useLayoutEffect(() => {
    const host = pre.current;
    const first = host?.querySelector<HTMLElement>('.ln-fresh');
    if (!host || !first) return;
    const top = first.offsetTop;
    if (top < host.scrollTop || top + first.offsetHeight > host.scrollTop + host.clientHeight) host.scrollTop = Math.max(0, top - 24);
  }, [fresh]);
  const perControl = new Map<string, number>();
  let base = 0;
  return <pre ref={pre} className="code" tabIndex={0} aria-label="Python starter script" data-element="code-insert"><code>{source.split('\n').map((line, i) => {
    const mark = marks.get(i);
    let key = `b${base}`;
    if (mark) { const n = perControl.get(mark) ?? 0; perControl.set(mark, n + 1); key = `${mark}:${n}`; } else base += 1;
    return <span key={key} className={`ln ${mark ? 'ln-add' : ''} ${mark && fresh.has(mark) ? 'ln-fresh' : ''} ${line.trimStart().startsWith('#') ? 'ln-comment' : ''}`}>
      <span className="ln-no" aria-hidden="true">{mark ? '+' : i + 1}</span><span className="ln-text">{line || ' '}</span>{mark && <span className="ln-tag">{mark}</span>}
    </span>;
  })}</code></pre>;
}

function AblationView({ data, baselineOnly }: { data: Ablation; baselineOnly: boolean }) {
  const selected = data.variants.find((v) => v.variant_id === 'selected') ?? data.variants[0];
  const rowCount = selected.results.length;
  const caption = baselineOnly
    ? `Synthetic baseline · ${rowCount} measured ${rowCount === 1 ? 'row' : 'rows'}`
    : `${selected.label} · ${rowCount} measured rows`;
  return <div className="ablation" aria-live="polite" data-element="ablation-arrive">
    {data.controls.length > 0 && <ol className="effects">{data.controls.map((c, i) => <li key={c.risk_id} className={c.available ? '' : 'effect-off'} style={order(i)}>
      <p className="effect-head"><span className="tag">{c.risk_id}</span><strong>{c.title}</strong></p>
      <p className="effect-line">{c.headline}</p>
      <code className="effect-code">{c.control}</code>
    </li>)}</ol>}
    <table className="results">
      <caption>{caption}</caption>
      <thead><tr><th scope="col">Condition</th><th scope="col" className="num">Value</th><th scope="col">Unit</th></tr></thead>
      <tbody>{selected.results.map((row, i) => <tr key={i} style={order(data.controls.length + i)}><td>{row.label}</td><td className="num">{formatValue(row.value)}</td><td>{row.unit}</td></tr>)}</tbody>
    </table>
    {!baselineOnly && <p className="hint">Variants run: {data.variants.map((v) => `${v.label} (${v.results.length})`).join(' · ')}</p>}
    {data.notes.map((n) => <p key={n} className="hint">{n}</p>)}
  </div>;
}

function PlanContent({ analysis, origin, onOpen, hidden }: { analysis: Analysis; origin?: Origin; onOpen: OpenEvidence; hidden: boolean }) {
  const risks = useMemo(() => rankRisks(analysis.premortem_risks), [analysis.premortem_risks]);
  const code = analysis.starter_code;
  const [overrides, setOverrides] = useState<Record<string, boolean>>({});
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState<string>();
  const [hash, setHash] = useState<string>();
  const [ablation, setAblation] = useState<{ key: string; data?: Ablation; error?: string }>();
  const [running, setRunning] = useState(false);
  const controller = useRef<AbortController | undefined>(undefined);
  const [saved, setSaved] = useState(false);
  const savedTimer = useRef<number | undefined>(undefined);
  useEffect(() => () => { controller.current?.abort(); window.clearTimeout(savedTimer.current); }, []);
  const riskList = useRef<HTMLOListElement>(null);
  useFlip(riskList, risks.map((r) => r.risk_id).join(','));

  // Patch order follows the pre-mortem list, the same order the ablation route uses.
  const selection = analysis.premortem_risks.filter((r) => overrides[r.risk_id] ?? r.enabled_by_default).map((r) => r.risk_id).filter((id) => code.risk_patches[id]);
  const base = draft ?? code.base_code;
  const { source, marks, missingMarker } = useMemo(() => compileWithMarks({ ...code, base_code: base }, selection), [code, base, selection.join(',')]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { let live = true; sha256(source).then((h) => live && setHash(h)).catch(() => undefined); return () => { live = false; }; }, [source]);
  const filename = (code.filename || 'experiment.py').replace(/[^A-Za-z0-9._-]+/g, '_');
  const key = selection.join(',');
  // Controls switched on since the last render: their lines mount with .ln-fresh (cleared after the 200 ms grow).
  const previous = useRef(selection);
  const [fresh, setFresh] = useState<Set<string>>(NONE);
  useLayoutEffect(() => {
    const added = selection.filter((id) => !previous.current.includes(id));
    previous.current = selection;
    if (added.length) setFresh(new Set(added));
    const timer = window.setTimeout(() => setFresh(NONE), 700);
    return () => window.clearTimeout(timer);
  }, [key]); // eslint-disable-line react-hooks/exhaustive-deps
  const canRun = origin === 'preset' || origin === 'live';
  const hasControls = Object.keys(code.risk_patches).length > 0;
  const profile = code.benchmark_profile ?? LEGACY_PROFILES[code.filename];
  const hasRegisteredBaseline = profile === 'quantization' || profile === 'long-context';
  const baselineOnly = !hasControls && origin === 'live' && hasRegisteredBaseline && (
    analysis.papers.some((paper) => paper.evidence?.some(hasMatchedQuote))
    || analysis.synthesis_matrix.some((row) => row.evidence.some(hasMatchedQuote))
  );
  const actionLabel = baselineOnly ? 'Run synthetic baseline' : `Compare ${selection.length || 'no'} control${selection.length === 1 ? '' : 's'}`;

  function download() {
    const url = URL.createObjectURL(new Blob([source], { type: 'text/x-python;charset=utf-8' }));
    const a = document.createElement('a'); a.href = url; a.download = filename; a.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
    setSaved(true);
    window.clearTimeout(savedTimer.current);
    savedTimer.current = window.setTimeout(() => setSaved(false), 1600);
  }
  async function compare() {
    controller.current?.abort();
    const c = new AbortController(); controller.current = c;
    setRunning(true); setAblation(undefined);
    try {
      const data = await api<Ablation>('/api/benchmark/ablation', { method: 'POST', signal: c.signal, body: JSON.stringify({ query_id: analysis.query_id, risk_ids: selection }) });
      if (!c.signal.aborted) setAblation({ key, data });
    } catch (error) {
      if (!c.signal.aborted) setAblation({ key, error: error instanceof Error ? error.message : 'Comparison unavailable.' });
    } finally { if (!c.signal.aborted) setRunning(false); }
  }
  const shown = ablation?.key === key ? ablation : undefined;

  // Two columns on wide screens: the ranked risks with their switches, and the starter beside them, sticky, with its
  // actions, hash and the control comparison. One column on narrow screens and in side by side.
  return <div className="plan-grid" hidden={hidden}>
    <div className="block plan-risks">
      <h3 className="label-s">Risks, ranked <span className="hint-inline">{selection.length} control{selection.length === 1 ? '' : 's'} applied</span></h3>
      {risks.length ? <ol className="risks" ref={riskList} data-element="risk-flip">{risks.map((risk, i) => {
        const patch = code.risk_patches[risk.risk_id];
        const operation = profile ? CONTROL_SCOPES.get(patch)?.[profile] : undefined;
        const operationId = operation ? `control-operation-${risk.risk_id}` : undefined;
        const on = selection.includes(risk.risk_id);
        const sev = SEVERITY[risk.severity] ?? { label: risk.severity, mark: '' };
        return <li key={risk.risk_id} className={`risk ${on ? 'risk-on' : ''}`} data-severity={risk.severity.toLowerCase()} data-flip={risk.risk_id}>
          <div className="risk-top">
            <span className="risk-rank num">{i + 1}</span>
            <span className={`sev sev-${risk.severity.toLowerCase()}`}><span aria-hidden="true">{sev.mark}</span>{sev.label}</span>
            {patch ? <label className="switch"><input type="checkbox" role="switch" aria-describedby={operationId} checked={on} onChange={() => setOverrides((o) => ({ ...o, [risk.risk_id]: !on }))} /><span aria-hidden="true" /><span className="switch-text">{on ? 'Control on' : 'Apply control'}</span></label>
              : <span className="hint-inline">No code control</span>}
          </div>
          <h4>{risk.title}</h4>
          <p>{risk.description}</p>
          <p className="mitigation"><strong>Suggested mitigation</strong> {risk.mitigation}</p>
          {operation && <p className="control-operation" id={operationId}><strong>Synthetic control</strong> {operation}</p>}
          {(risk.evidence?.length ?? 0) > 0 && <button type="button" className="btn btn-quiet btn-s" onClick={(event) => onOpen({ kind: 'risk', riskId: risk.risk_id }, event.currentTarget)}><BookOpen size={13} aria-hidden="true" />{risk.evidence!.length} source excerpt{risk.evidence!.length > 1 ? 's' : ''}</button>}
        </li>;
      })}</ol> : <p className="empty-inline">The analysis returned no ranked risks.{!hasRegisteredBaseline && ' The starter below is a generic control check.'}</p>}
    </div>

    <div className="plan-side">
      <div className="block plan-code">
        <div className="code-head">
          <h3 className="label-s"><span className="mono">{filename}</span></h3>
          {(() => { const text = marks.size ? `+${marks.size} line${marks.size > 1 ? 's' : ''} from ${selection.length} control${selection.length > 1 ? 's' : ''}` : 'base script';
            return <span key={text} className="hint-inline lines-hint">{text}</span>; })()}
        </div>
        {editing
          ? <textarea className="code code-editor" aria-label="Editable starter code" spellCheck={false} value={base} onChange={(event) => setDraft(event.target.value)} />
          : <CodeView source={source} marks={marks} fresh={fresh} />}
        {missingMarker && <p className="note note-warn"><TriangleAlert size={14} aria-hidden="true" />This script has no patch marker, so controls can&apos;t be inserted.</p>}
        <div className="actions">
          <button type="button" className={`btn btn-primary btn-sweep${saved ? ' is-done' : ''}`} onClick={download}>{saved ? <Check size={15} aria-hidden="true" /> : <Download size={15} aria-hidden="true" />}Download .py</button>
          <span className="sr-only" role="status">{saved ? 'Download started.' : ''}</span>
          <CopyAction text={source} label="Copy" fieldLabel="Python script text" />
          <button type="button" className="btn btn-quiet" onClick={() => setEditing(!editing)}>{editing ? 'Preview starter' : 'Edit starter'}</button>
          {draft !== undefined && <button type="button" className="btn btn-quiet" onClick={() => setDraft(undefined)}>Reset starter</button>}
        </div>
        <p className="hint">Run it with <code className="mono">python3 {filename}</code>. It uses only the Python standard library{/ollama/i.test(source) ? ' plus a local Ollama model' : ''}. Each line is one JSON measurement.</p>
        {hash && <p className="hint mono hash" title={hash}>sha256 {hash.slice(0, 16)}…</p>}
      </div>

      {(hasControls || baselineOnly) && <div className="block plan-compare">
        <h3 className="label-s"><FlaskConical size={14} aria-hidden="true" /> {baselineOnly ? 'Synthetic baseline' : 'What does each control change?'}</h3>
        {baselineOnly
          ? <p className="hint">This analysis has zero runnable controls. Run the registered benchmark on synthetic inputs.</p>
          : <p className="hint">Runs the built-in synthetic preview with no controls, all selected controls, and each control alone, then compares them. It runs on the server&apos;s registered benchmark, not your downloaded file.</p>}
        <button type="button" className="btn btn-secondary" disabled={!canRun || running} onClick={compare}>
          {running ? <LoaderCircle size={15} className="spin" aria-hidden="true" /> : <Play size={15} aria-hidden="true" />}
          {running ? (baselineOnly ? 'Running baseline…' : 'Comparing…') : actionLabel}
        </button>
        {!canRun && <p className="hint">Needs the analysis server.</p>}
        {shown?.error && <p className="note note-warn" role="alert">{shown.error}</p>}
        {shown?.data && <AblationView data={shown.data} baselineOnly={baselineOnly} />}
      </div>}
    </div>
  </div>;
}

export function PlanPanel({ analysis, pending, origin, onOpen, onAsk, onNext }: { analysis?: Analysis; pending: boolean; origin?: Origin; onOpen: OpenEvidence; onAsk: () => void; onNext: () => void }) {
  return <section className="pane pane-plan view view-plan" aria-labelledby="p-title">
    <div className="pane-head view-head"><h2 id="p-title" tabIndex={-1}>Experiment plan</h2></div>
    <div className="pane-body">
      {analysis && <PlanContent key={analysis.query_id} analysis={analysis} origin={origin} onOpen={onOpen} hidden={pending} />}
      {pending && <p className="hint" role="status">The plan opens when the new evidence is ready.</p>}
      {!analysis && !pending && <div className="empty-state"><h3>The plan appears here</h3><p>Ranked risks, synthetic controls, and a Python starter appear here after a search.</p>
          <button type="button" className="btn btn-secondary" onClick={onAsk}>Ask a question or open a preset<ArrowRight size={15} className="wb-go" aria-hidden="true" /></button></div>}
    </div>
    <div className="view-next plan-next">
      <button type="button" className="btn btn-secondary btn-fill wb-next" onClick={onNext}>Next: find data to test it<ArrowRight size={16} className="wb-go" aria-hidden="true" /></button>
    </div>
  </section>;
}
