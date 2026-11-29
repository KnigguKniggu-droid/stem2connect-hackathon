'use client';

import { ArrowUpRight, ImageOff, LoaderCircle, ScanLine } from 'lucide-react';
import { useState } from 'react';
import { PLOT_FLAG_THRESHOLD, safeUrl, type Figure, type Paper, type PlotAudit } from './model';
import type { AuditState } from './Workbench';

function resolve(figure: Figure, audit?: AuditState): { result?: PlotAudit; pending?: boolean; error?: string } {
  if (audit && 'result' in audit) return { result: audit.result };
  if (audit && 'pending' in audit) return { pending: true };
  if (figure.tm_audit) return { result: figure.tm_audit };
  if (audit && 'error' in audit) return { error: audit.error };
  return {};
}

export function FigureThumb({ paper, figure, audit, onOpen }: { paper: Paper; figure: Figure; audit?: AuditState; onOpen: (trigger: HTMLButtonElement) => void }) {
  const url = safeUrl(figure.image_url);
  const { result, pending } = resolve(figure, audit);
  const suggestion = result && (result.confidence < PLOT_FLAG_THRESHOLD ? 'no confident pattern match' : `suggested ${result.predicted_class}`);
  const [broken, setBroken] = useState(false);
  return <button type="button" className="thumb" onClick={(event) => onOpen(event.currentTarget)} aria-label={`Figure from ${paper.title}${suggestion ? `, ${suggestion}` : ''}`}>
    {url && !broken
      // eslint-disable-next-line @next/next/no-img-element
      ? <img src={url} alt="" loading="lazy" onError={() => setBroken(true)} />
      : <span className="thumb-missing"><ImageOff size={16} aria-hidden="true" /></span>}
    {pending && <span className="thumb-tag"><LoaderCircle size={11} className="spin" aria-hidden="true" /></span>}
    {result?.is_anomalous && <span className="thumb-tag flag"><ScanLine size={11} aria-hidden="true" />flag</span>}
  </button>;
}

export function FigureCard({ paper, figure, audit }: { paper: Paper; figure: Figure; audit?: AuditState }) {
  const url = safeUrl(figure.image_url);
  const { result, pending, error } = resolve(figure, audit);
  const [broken, setBroken] = useState(false);
  const pct = result ? Math.round(result.confidence * 1000) / 10 : 0;
  const below = result ? result.confidence < PLOT_FLAG_THRESHOLD : false;
  const locator = figure.locator || (figure.page ? `PDF page ${figure.page}` : undefined);
  const pageUrl = figure.page && paper.pdf_url ? safeUrl(`${paper.pdf_url}#page=${figure.page}`) : safeUrl(paper.url);
  return <figure className="fig-card">
    <a className="fig-img" href={url} target="_blank" rel="noreferrer" aria-label="Open the full-size figure">
      {url && !broken
        // eslint-disable-next-line @next/next/no-img-element
        ? <img src={url} alt={figure.caption || `Figure from ${paper.title}`} loading="lazy" onError={() => setBroken(true)} />
        : <span className="thumb-missing"><ImageOff size={20} aria-hidden="true" />Figure image unavailable</span>}
    </a>
    <figcaption>
      <p className="fig-caption">{figure.caption || figure.figure_id}</p>
      {locator && (pageUrl ? <a className="locator" href={pageUrl} target="_blank" rel="noreferrer">{locator}<ArrowUpRight size={13} aria-hidden="true" /></a> : <span className="locator">{locator}</span>)}
      <div className={`suggest ${result?.is_anomalous ? 'suggest-flag' : ''}`}>
        <span className="label-s"><ScanLine size={13} aria-hidden="true" /> {below ? 'Plot classifier' : 'Plot classifier suggests'}</span>
        {pending && <p className="hint"><LoaderCircle size={12} className="spin" aria-hidden="true" /> Classifying in your browser…</p>}
        {error && !result && <p className="hint">{error}</p>}
        {!pending && !error && !result && <p className="hint">Not classified yet.</p>}
        {result && <>
          <p className="suggest-class">{below ? 'No confident pattern match' : result.predicted_class}</p>
          <div className="meter" role="meter" aria-valuemin={0} aria-valuemax={100} aria-valuenow={pct} aria-label="Classifier confidence"><span style={{ width: `${pct}%` }} /><i style={{ left: `${PLOT_FLAG_THRESHOLD * 100}%` }} aria-hidden="true" /></div>
          <p className="hint num">{pct.toFixed(1)}% confidence · {result.is_anomalous ? 'flagged for review' : below ? `below the ${PLOT_FLAG_THRESHOLD * 100}% flag line` : 'no flag'}</p>
          <p className="hint">A suggestion about how the plot looks, from a Teachable Machine model running in your browser. Check the figure yourself.</p>
        </>}
      </div>
    </figcaption>
  </figure>;
}
