'use client';

import { useEffect, useRef, type ReactNode } from 'react';
import { ArrowUpRight, BookOpenText, CircleAlert, ScanLine, ShieldCheck, X } from 'lucide-react';
import type { Analysis, Evidence, Figure, Finding, Paper, PaperFinding, PaperSetup, PlotAudit } from '@/lib/contracts';
import { findingTone, PLOT_FLAG_THRESHOLD, safeUrl } from '@/lib/contracts';

export type AuditState = { result: PlotAudit } | { error: string };
export const figureKey = (paperId: string, figureId: string) => `${paperId}/${figureId}`;

export function Modal({ title, children, onClose, wide = false }: { title: string; children: ReactNode; onClose: () => void; wide?: boolean }) {
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => { dialog.current?.showModal(); }, []);
  return <dialog ref={dialog} className={`detail-dialog ${wide ? 'detail-wide' : ''}`} onCancel={onClose} aria-labelledby="dialog-title" onClick={(event) => {
    if (event.target === event.currentTarget) onClose();
  }}>
    <div className="dialog-frame">
      <div className="dialog-head"><h2 id="dialog-title">{title}</h2><button className="icon-button" aria-label="Close panel" onClick={onClose}><X size={20} /></button></div>
      {children}
    </div>
  </dialog>;
}

const SETUP_LABELS: [keyof PaperSetup, string][] = [
  ['model', 'Model'], ['hardware', 'Hardware'], ['precision', 'Precision'],
  ['dataset_or_workload', 'Workload'], ['context_length', 'Context'], ['metric', 'Metric'],
];

const PAPER_FINDING_LABELS: Record<PaperFinding['kind'], string> = {
  CLAIM: 'Claim', SETUP: 'Setup', LIMITATION: 'Limitation', NEGATIVE_RESULT: 'Negative result',
};

export function EvidenceReference({ segment, paper, mock, showStance = false }: { segment: Evidence; paper?: Paper; mock: boolean; showStance?: boolean }) {
  const verified = segment.verified === true && Boolean(segment.quote?.trim()) && !mock;
  const url = !mock && [segment.url, segment.source_url, paper?.url, paper?.source_url, paper?.pdf_url]
    .map((value) => safeUrl(value)).find(Boolean);
  const locator = segment.locator || (segment.page != null ? `Page ${segment.page}` : undefined);
  const stance = segment.stance.toUpperCase();
  const tone = stance === 'SUPPORTS' ? 'green' : stance === 'REFUTES' ? 'red' : 'amber';

  return <div className="source-reference">
    <div className="tag-row">
      {showStance && <span className={`status-chip ${tone}`}>{stance.toLowerCase()}</span>}
      <span className={`status-chip ${verified ? 'green' : 'neutral'}`}>
        {verified ? <ShieldCheck size={13} /> : <CircleAlert size={13} />}
        {verified ? 'Source match verified' : mock ? 'Mock excerpt' : 'Match unverified'}
      </span>
    </div>
    <blockquote>{segment.quote || 'No excerpt was supplied.'}</blockquote>
    {url ? <a className="text-link" href={url} target="_blank" rel="noreferrer">Open source{locator && ` · ${locator}`} <ArrowUpRight size={14} /></a> : <span className="evidence-origin">{locator || segment.source_badge}</span>}
  </div>;
}

function PaperDetails({ paper, mock }: { paper: Paper; mock: boolean }) {
  const fields = SETUP_LABELS.filter(([key]) => Boolean(paper.setup[key]));
  const findings = (paper.findings ?? []).filter((item) => item.summary.trim() && item.evidence.paper_id === paper.paper_id);
  return <>
    {fields.length > 0 && <dl className="setup-grid">{fields.map(([key, label]) => {
      const evidence = paper.setup_evidence?.[key];
      return <div key={key}><dt>{label}</dt><dd>
        {paper.setup[key]}
        {evidence?.paper_id === paper.paper_id && <details className="source-disclosure setup-source">
          <summary>Source for {label.toLowerCase()}</summary>
          <EvidenceReference segment={evidence} paper={paper} mock={mock} />
        </details>}
      </dd></div>;
    })}</dl>}
    {findings.length > 0 && <details className="source-disclosure paper-findings">
      <summary>Reported findings ({findings.length})</summary>
      <ul className="source-reference-list">{findings.map(({ kind, summary, evidence }, index) => <li key={`${kind}-${index}`}>
        <p className="paper-finding-summary"><strong>{PAPER_FINDING_LABELS[kind]}</strong> {summary}</p>
        <EvidenceReference segment={evidence} paper={paper} mock={mock} />
      </li>)}</ul>
    </details>}
  </>;
}

function EvidenceCard({ segments, paper, mock }: { segments: Evidence[]; paper?: Paper; mock: boolean }) {
  const first = segments[0];
  const sourceType = typeof paper?.provenance === 'string' ? { pdf: 'PDF', xml: 'Full-text XML', abstract: 'Abstract', metadata: 'Metadata' }[paper.provenance] : undefined;
  return <article className="evidence-card">
    <h3>{paper?.title || first.paper_id}</h3>
    <div className="evidence-origin">{paper?.sources?.join(' · ') || first.source_badge}{sourceType && <><span>·</span>{sourceType}</>}</div>
    {segments.map((segment, index) => <div key={`${segment.paper_id}-${index}`} className="evidence-excerpt">
      <EvidenceReference segment={segment} paper={paper} mock={mock} showStance />
    </div>)}
    {paper && <PaperDetails paper={paper} mock={mock} />}
  </article>;
}
function FigureCard({ paper, figure, audit, active }: { paper: Paper; figure: Figure; audit?: AuditState; active: boolean }) {
  const url = safeUrl(figure.image_url);
  const confidence = audit && 'result' in audit ? Math.floor(audit.result.confidence * 1000) / 10 : null;
  const belowThreshold = audit && 'result' in audit && audit.result.confidence < PLOT_FLAG_THRESHOLD;
  return <article className="figure-card">
    {url && <a href={url} target="_blank" rel="noreferrer" className="figure-image" aria-label={`Open figure ${figure.figure_id}`}>
      {/* Publishers and the backend retain ownership of these source figures. */}
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img src={url} alt={figure.caption || `Figure from ${paper.title}`} loading="lazy" />
    </a>}
    <div className="figure-body"><h4>{figure.caption || figure.figure_id}</h4>
      <p>{paper.title}{(figure.locator || figure.page) && ` · ${figure.locator || `Page ${figure.page}`}`}</p>
      {audit && 'result' in audit ? <div className={`result-audit ${belowThreshold ? 'audit-uncertain' : ''}`}>
        <div><ScanLine size={15} />{audit.result.predicted_class}</div><span>{confidence?.toFixed(1)}% confidence{belowThreshold ? ' · Below flag threshold' : ''}</span>
        <progress value={confidence ?? 0} max={100} aria-label="Browser classifier confidence" />
      </div> : <p className="audit-empty">{audit && 'error' in audit ? audit.error : active ? 'Auditing in browser…' : 'Awaiting browser audit'}</p>}
    </div>
  </article>;
}

export function EvidenceDialog({ analysis, finding, audits, auditing, onClose }: { analysis: Analysis; finding: Finding; audits: Record<string, AuditState>; auditing: boolean; onClose: () => void }) {
  const mock = analysis.mode === 'mock';
  const references = new Set(finding.evidence.map((e) => e.paper_id));
  const papers = analysis.papers.filter((paper) => references.has(paper.paper_id));
  const figures = mock ? [] : papers.flatMap((paper) => paper.figures.map((figure) => ({ paper, figure })));
  const status = findingTone(finding.status);
  return <Modal title="Evidence comparison" onClose={onClose} wide>
    <div className="dialog-scroll">
      <span className={`status-chip ${status.tone}`}>{status.label}</span>
      <h3 className="dialog-topic">{finding.dimension}</h3>
      <p className="detail-footnote">{mock ? 'Illustrative interpretation' : 'Analysis interpretation'}</p>
      <p className="dialog-lede">{finding.consensus_summary}</p>
      {finding.confounding_factor && <div className="confound-block"><CircleAlert size={17}/><div><strong>Protocol difference</strong><p>{finding.confounding_factor}</p></div></div>}
      <h4 className="detail-label"><BookOpenText size={16} /> Source excerpts</h4>
      {finding.evidence.length ? <div className="evidence-grid">{Array.from(references).map((paperId) => <EvidenceCard key={paperId} segments={finding.evidence.filter((segment) => segment.paper_id === paperId)} paper={analysis.papers.find((paper) => paper.paper_id === paperId)} mock={mock} />)}</div> : <p className="subtle">No source excerpts were supplied for this finding.</p>}
      <p className="detail-footnote">Source verification checks excerpt text against the retrieved paper. Use the source to assess the AI-assisted analysis and summaries.</p>
      <h4 className="detail-label"><ScanLine size={16} /> Source figures</h4>
      {figures.length ? <div className="evidence-grid">{figures.map(({ paper, figure }) => <FigureCard key={figureKey(paper.paper_id, figure.figure_id)} paper={paper} figure={figure} audit={audits[figureKey(paper.paper_id, figure.figure_id)]} active={auditing}/>)}</div> : <p className="subtle">{mock ? 'The illustrative example has no source figures.' : 'No readable figures were supplied for these papers.'}</p>}
      {figures.length > 0 && <p className="detail-footnote">The browser model tags visual patterns. Non-clean labels become advisory flags at {PLOT_FLAG_THRESHOLD * 100}% confidence or higher.</p>}
    </div>
  </Modal>;
}
