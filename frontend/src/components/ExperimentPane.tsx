'use client';

import { useEffect, useMemo, useRef, useState } from 'react';
import { Check, CodeXml, Copy, Download, FlaskConical, FlaskRound, LoaderCircle, PencilLine, Play, RotateCcw, ShieldAlert } from 'lucide-react';
import { EvidenceReference } from '@/components/EvidenceDialog';
import { api, compileStarter, type Analysis, type Benchmark } from '@/lib/contracts';

function StyledCode({ source }: { source: string }) {
  return <pre className="code-block" tabIndex={0}><code>{source.split('\n').map((line, index) => <span className="code-line" key={index}><span className="line-number" aria-hidden="true">{index + 1}</span><span className={line.trimStart().startsWith('#') ? 'code-comment' : /^(def|import|from|for|if|return|with)\s/.test(line.trimStart()) ? 'code-keyword' : ''}>{line || ' '}</span></span>)}</code></pre>;
}

export function ExperimentPane({ analysis }: { analysis?: Analysis }) {
  return <section className="pane experiment-pane" aria-labelledby="experiment-title">
    <div className="pane-heading"><span className="section-icon purple"><FlaskConical size={17} /></span><div><h2 id="experiment-title">Experiment plan</h2><p>Pre-mortem and starter code</p></div></div>
    {analysis ? <ExperimentContent key={analysis.query_id} analysis={analysis} /> : <div className="small-empty"><FlaskRound size={24} /><p>Analyze a hypothesis to see risks and experiment controls.</p></div>}
  </section>;
}

function ExperimentContent({ analysis }: { analysis: Analysis }) {
  const { starter_code: template, premortem_risks: risks } = analysis;
  const [overrides, setOverrides] = useState<Record<string, boolean>>({});
  const [draft, setDraft] = useState<string>();
  const [editing, setEditing] = useState(false);
  const [copyState, setCopyState] = useState('Copy');
  const [result, setResult] = useState<{ index: string; data?: Benchmark; error?: string }>();
  const [running, setRunning] = useState(false);
  const runControl = useRef<AbortController | undefined>(undefined);
  const copyTimer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  useEffect(() => () => { runControl.current?.abort(); clearTimeout(copyTimer.current); }, []);
  const selected = risks.filter((risk) => overrides[risk.risk_id] ?? risk.enabled_by_default).map((risk) => risk.risk_id);
  const base = draft ?? template.base_code;
  const compiled = compileStarter(template, selected, base);
  const mock = analysis.mode === 'mock';
  const runnable = analysis.mode === 'preset' || analysis.mode === 'cached';
  const filename = template.filename ? template.filename.replace(/^veritaslab(?=[_-])/i, 'stem2connect').replace(/[^A-Za-z0-9._-]+/g, '_') : 'experiment.py';
  const runIndex = selected.join(',');
  const shownResult = useMemo(() => result?.index === runIndex ? result : undefined, [result, runIndex]);

  async function copy() {
    try { await navigator.clipboard.writeText(compiled.source); setCopyState('Copied'); }
    catch { setCopyState('Copy unavailable'); }
    clearTimeout(copyTimer.current);
    copyTimer.current = setTimeout(() => setCopyState('Copy'), 2000);
  }

  function download() {
    const url = URL.createObjectURL(new Blob([compiled.source], { type: 'text/x-python;charset=utf-8' }));
    const link = document.createElement('a');
    link.href = url; link.download = filename; link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  async function runBenchmark() {
    runControl.current?.abort();
    const controller = new AbortController();
    runControl.current = controller;
    setRunning(true);
    setResult(undefined);
    try {
      const data = await api<Benchmark>('/api/benchmark', { method: 'POST', signal: controller.signal, body: JSON.stringify({ query_id: analysis.query_id, risk_ids: selected }) });
      if (!controller.signal.aborted) setResult({ index: runIndex, data });
    } catch (error) {
      if (!controller.signal.aborted) setResult({ index: runIndex, error: error instanceof Error ? error.message : 'Benchmark unavailable.' });
    } finally { if (!controller.signal.aborted) setRunning(false); }
  }

  return <div className="experiment-content">
    <div className="subhead"><h3>Pre-mortem</h3><span>{selected.length} enabled</span></div>
    {risks.length ? <div className="risk-list">{risks.map((risk) => {
      const enabled = selected.includes(risk.risk_id);
      const tone = risk.severity === 'HIGH' ? 'red' : risk.severity === 'MEDIUM' ? 'amber' : 'green';
      const evidence = risk.evidence ?? [];
      return <article key={risk.risk_id} className={`risk-card ${enabled ? 'risk-on' : ''}`}>
        <div className="risk-top"><span className={`status-chip ${tone}`}><ShieldAlert size={12}/>{risk.severity.toLowerCase()} risk</span><button className="switch" type="button" role="switch" aria-checked={enabled} aria-label={`Apply mitigation for ${risk.title}`} onClick={() => setOverrides((current) => ({ ...current, [risk.risk_id]: !enabled }))}><span/></button></div>
        <h4>{risk.title}</h4><p>{risk.description}</p>
        {risk.mitigation && <div className="mitigation"><strong>Control</strong> {risk.mitigation}</div>}
        {evidence.length > 0 && <details className="source-disclosure">
          <summary>Risk sources ({evidence.length})</summary>
          <ul className="source-reference-list">{evidence.map((segment, index) => {
            const paper = analysis.papers.find((item) => item.paper_id === segment.paper_id);
            return <li key={`${segment.paper_id}-${index}`}>
              <p>{paper?.title || segment.paper_id}</p>
              <EvidenceReference segment={segment} paper={paper} mock={mock} />
            </li>;
          })}</ul>
        </details>}
      </article>;
    })}</div> : <p className="subtle">No experiment risks were returned.</p>}
    {template.base_code && <div className="code-section">
      <div className="subhead"><h3>Starter code</h3><button className="text-button" type="button" onClick={() => setEditing(!editing)}>{editing ? <Check size={14} /> : <PencilLine size={14} />}{editing ? 'Preview' : 'Edit'}</button></div>
      <div className="code-surface">
        <div className="code-header"><span><CodeXml size={15}/>{filename}</span><button className="text-button" type="button" onClick={copy}>{copyState === 'Copied' ? <Check size={14} /> : <Copy size={14} />}{copyState}</button></div>
        {editing ? <textarea className="code-editor" aria-label="Editable starter code" spellCheck={false} value={base} onChange={(event) => setDraft(event.target.value)} /> : <StyledCode source={compiled.source} />}
      </div>
      {compiled.missingMarker && <p className="detail-footnote">Enabled controls need the <code># VERITASLAB_RISK_PATCHES</code> marker in this script.</p>}
      <div className="code-actions"><button className="secondary-button" type="button" onClick={download}><Download size={15}/> Download .py</button>{draft !== undefined && <button className="text-button" type="button" onClick={() => setDraft(undefined)}><RotateCcw size={14}/> Reset</button>}</div>
      {mock ? <p className="detail-footnote">This blueprint sample is illustrative.</p> : <p className="detail-footnote">Run the downloaded file with Python in an environment you trust. Review the experiment assumptions first.</p>}
      {runnable && !mock && <div className="benchmark-panel">
        <button className="primary-button" type="button" onClick={runBenchmark} disabled={running}>{running ? <LoaderCircle size={17} className="spin" /> : <Play size={17} />}{running ? 'Running…' : 'Run preset benchmark'}</button>
        <p className="detail-footnote">Runs the built-in benchmark with the selected controls.</p>
        {shownResult?.error && <p role="status" className="inline-error">{shownResult.error}</p>}
        {shownResult?.data && <div className="benchmark-results" aria-live="polite"><dl>{shownResult.data.results.map(({ label, value, unit }, index) => <div key={`${label}-${index}`}><dt>{label}</dt><dd>{value}{unit ? ` ${unit}` : ''}</dd></div>)}</dl>{shownResult.data.notes.map((note) => <p className="detail-footnote" key={note}>{note}</p>)}</div>}
      </div>}
    </div>}
  </div>;
}
