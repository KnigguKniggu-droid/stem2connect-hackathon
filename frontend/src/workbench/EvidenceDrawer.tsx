'use client';

import { useEffect, useRef } from 'react';
import { ArrowUpRight, CircleAlert, FileText, ShieldCheck, Table2, X } from 'lucide-react';
import {
  citedSummary, computedTable, hasMatchedQuote, measuredTable, SETUP_FIELDS, stanceOf, STANCE_META, statusMeta,
  type Analysis, type DrawerTarget, type Evidence, type Origin, type Paper,
  provenanceLabel, indexRecordUrl, paperPageUrl, quoteSourceUrl, sameSourceDocument,
} from './model';
import { FigureCard } from './FigureCard';
import { CopyAction } from './CopyAction';
import { dismissDialog } from './dialogFocus';
import { figureKey, type AuditState } from './Workbench';
import { reducedMotion } from './motion';
import { PHONE_LAYOUT } from './views';

function Quote({ item, paper, mock, focus }: { item: Evidence; paper?: Paper; mock: boolean; focus?: boolean }) {
  const verified = !mock && hasMatchedQuote(item);
  const summary = mock ? undefined : citedSummary(item);
  const table = mock ? undefined : computedTable(item);
  const computation = table?.computation;
  const measured = mock ? undefined : measuredTable(item);
  const measurement = measured?.measurement;
  const stance = stanceOf(item.stance);
  const locator = item.locator || (item.page != null ? `PDF page ${item.page}` : 'Location not given');
  const url = mock ? undefined : table?.url ?? measured?.url ?? summary?.url ?? quoteSourceUrl(item, paper);
  const article = mock ? undefined : paperPageUrl(paper);
  const alternate = article && !sameSourceDocument(url, article) ? `\nPaper page ${article}` : '';
  const counts = computation && `${computation.hits} / ${computation.measurements}`;
  const cells = computation && `${computation.row_header} = ${computation.row_value} · ${computation.column_header} · Denominator column ${computation.denominator_header}`;
  const value = measurement?.publisher_table ? measurement.value.replace(/^-/, '−') : measurement?.value;
  const unit = measurement && (measurement.unit === '%' || measurement.unit === '°' ? measurement.unit : ` ${measurement.unit}`);
  const reading = measurement && `${value}${unit}`;
  const condition = measurement && `${measurement.row_header} = ${measurement.row_value} · ${measurement.column_header}`;
  const uncertainty = measurement?.standard_deviation != null
    ? `Standard deviation ${measurement.standard_deviation}${unit}`
    : measurement?.ci95_half_width != null ? `95% confidence interval half-width ±${measurement.ci95_half_width}${unit}` : '';
  const text = computation ? `Computed from table · ${counts} hits / measurements · ${cells}`
    : measurement ? `Value from table · ${measurement.metric_header} ${reading} · ${condition}${uncertainty ? ` · ${uncertainty}` : ''}`
    : summary?.text ?? `"${item.quote}"`;
  const citation = `${text} (${paper?.title ?? item.paper_id}${paper?.year ? `, ${paper.year}` : ''}, ${locator})${url ? ` ${url}` : ''}${alternate}`;
  return <div className={`quote ${focus ? 'quote-focus' : ''}`}>
    <div className="quote-tags">
      <span className={`stance st-${stance}`}><span aria-hidden="true">{STANCE_META[stance].mark}</span>{STANCE_META[stance].label}</span>
      {verified ? <span className="verified"><ShieldCheck size={13} aria-hidden="true" />Quote found in source</span>
        : table ? <span className="computed-table-label"><Table2 size={13} aria-hidden="true" />Computed from table</span>
        : measured ? <span className="computed-table-label"><Table2 size={13} aria-hidden="true" />Value from table</span>
        : summary ? <span className="cited-summary-label"><FileText size={13} aria-hidden="true" />Cited summary</span>
        : <span className="unverified"><CircleAlert size={13} aria-hidden="true" />{mock ? 'Sample text' : 'Not matched to source'}</span>}
    </div>
    {computation ? <div className="computed-table-copy">
      <p><strong className="num">{counts}</strong> hits / measurements</p>
      <p className="hint">{cells}</p>
    </div>
      : measurement ? <div className="computed-table-copy">
        <p><strong className="num">{reading}</strong> {measurement.metric_header}</p>
        <p className="hint">{condition}</p>
        {uncertainty && <p className="hint">{uncertainty}</p>}
      </div>
      : summary ? <p className="cited-summary-copy">{summary.text}</p>
      : <blockquote className={verified ? 'q-verified' : undefined}>{item.quote || 'No excerpt supplied.'}</blockquote>}
    <div className="quote-foot">
      {url ? <a className="locator" href={url} target="_blank" rel="noreferrer">{locator}<ArrowUpRight size={13} aria-hidden="true" /></a> : <span className="locator">{locator}</span>}
      <CopyAction text={citation} label="Copy citation" fieldLabel="Citation text" small />
    </div>
  </div>;
}

function PaperBlock({ paper, items, mock, audits, focusField, focusPaper }: { paper?: Paper; items: Evidence[]; mock: boolean; audits: Record<string, AuditState>; focusField?: string; focusPaper?: boolean }) {
  if (!paper) return <section className="paper-block">{items.map((e, i) => <Quote key={i} item={e} mock={mock} />)}</section>;
  const setup = SETUP_FIELDS.filter((f) => paper.setup?.[f.key]);
  const indexed = paper.source_provenance ?? [];
  const article = paperPageUrl(paper);
  const showArticle = article && (mock || !items.some((item) => sameSourceDocument(quoteSourceUrl(item, paper), article)));
  return <section className={`paper-block ${focusPaper ? 'paper-focus' : ''}`} aria-label={paper.title}>
    <h3 className="paper-title">{paper.title}</h3>
    <p className="study-meta">{[paper.year, paper.sources.join(' + '), provenanceLabel(paper.provenance)].filter(Boolean).join(' · ')}
      {showArticle && <> · <a href={article} target="_blank" rel="noreferrer">Paper page<ArrowUpRight size={12} aria-hidden="true" /></a></>}</p>
    {indexed.length > 0 && <ul className="indexed">{indexed.map((src, i) => {
      const link = indexRecordUrl(src);
      const facts = [src.venue, src.citation_count != null ? `${src.citation_count} citations` : null, src.license, (src.institutions ?? []).slice(0, 2).join(', ') || null].filter(Boolean);
      const repositories = [...new Set((src.repositories ?? []).map(({ name }) => name.trim()).filter(Boolean))];
      return <li key={`${src.source}-${i}`}>
        <strong>{link ? <a href={link} target="_blank" rel="noreferrer">{src.source}<ArrowUpRight size={11} aria-hidden="true" /></a> : src.source}</strong>
        {facts.length > 0 && <span> · {facts.join(' · ')}</span>}
        {repositories.length > 0 && <span className="indexed-origin">Upstream {repositories.length === 1 ? 'source' : 'sources'} · {repositories.join(', ')}</span>}
      </li>;
    })}</ul>}
    {items.map((e, i) => <Quote key={`${e.locator}-${i}`} item={e} paper={paper} mock={mock} />)}
    {setup.length > 0 && <dl className="setup">{setup.map((f) => {
      const source = paper.setup_evidence?.[f.key];
      return <div key={f.key} className={focusField === f.key ? 'setup-focus' : ''}><dt>{f.label}</dt><dd>{paper.setup[f.key]}
        {source && <Quote item={source} paper={paper} mock={mock} focus={focusField === f.key} />}</dd></div>;
    })}</dl>}
    {paper.figures.length > 0 && !mock && <div className="fig-grid">{paper.figures.map((figure) =>
      <FigureCard key={figure.figure_id} paper={paper} figure={figure} audit={audits[figureKey(paper.paper_id, figure.figure_id)]} />)}</div>}
  </section>;
}

export function EvidenceDrawer({ analysis, origin, target, trigger, audits, onNavigate, onClose }: {
  analysis: Analysis; origin?: Origin; target: DrawerTarget; trigger: HTMLButtonElement;
  audits: Record<string, AuditState>; onNavigate: (t: DrawerTarget) => void; onClose: () => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const snap = useRef<HTMLDivElement>(null);
  const sheet = useRef<{ state: 'opening' | 'open' | 'closing'; timer: number; on: boolean }>({ state: 'opening', timer: 0, on: false });
  const mock = analysis.mode === 'mock' || origin === 'mock';
  // Phones: a bottom sheet built from scroll snap (William's own earlier work): a spacer one screen tall snaps
  // at the start (closed), the sheet at the end (open). Swiping it down is the browser's own scrolling; a scroll that
  // comes to rest on the spacer closes it. Wider screens: the same dialog slides in from the right edge.
  const finish = () => { window.clearTimeout(sheet.current.timer); dismissDialog(dialog.current, trigger, onClose); };
  const latestFinish = useRef(finish);
  useEffect(() => { latestFinish.current = finish; });
  // The swipe: a scroll that comes to rest on the spacer closes it (listener re-attached if effects re-run).
  useEffect(() => {
    const s = snap.current, st = sheet.current;
    if (!s) return;
    const onScroll = () => {
      if (!st.on) return;
      const top = s.scrollTop, max = s.scrollHeight - s.clientHeight;
      if (st.state === 'opening' && top >= max - 2) { window.clearTimeout(st.timer); st.state = 'open'; }
      else if ((st.state === 'open' || st.state === 'closing') && top <= 1) latestFinish.current();
    };
    s.addEventListener('scroll', onScroll, { passive: true });
    return () => s.removeEventListener('scroll', onScroll);
  }, []);
  // Open once: on a phone, two frames after showModal() scroll to the sheet (smooth = the rise; instant when reduced).
  useEffect(() => {
    const d = dialog.current, s = snap.current, st = sheet.current;
    if (!d || d.open) return;
    st.on = window.matchMedia(PHONE_LAYOUT).matches;
    d.showModal();
    // First focus: the Close button, as before (the phone's snap container is itself a focusable scroller).
    d.querySelector<HTMLElement>('.drawer-head .btn-icon')?.focus({ preventScroll: true });
    if (!st.on || !s) { st.state = 'open'; return; }
    s.scrollTop = 0;
    const max = () => s.scrollHeight - s.clientHeight;
    requestAnimationFrame(() => requestAnimationFrame(() => {
      if (reducedMotion()) { s.scrollTop = max(); st.state = 'open'; return; }
      s.scrollTo({ top: max(), behavior: 'smooth' });
      st.timer = window.setTimeout(() => { if (st.state === 'opening') { s.scrollTop = max(); st.state = 'open'; } }, 700);
    }));
  }, []);
  useEffect(() => () => window.clearTimeout(sheet.current.timer), []);
  useEffect(() => { dialog.current?.querySelector('.drawer-body')?.scrollTo({ top: 0 }); }, [target]);

  // Close: a pointer close on a phone takes the sheet down the path a swipe takes; Esc (keyboard) closes at once.
  const dismiss = (animate = true) => {
    const s = snap.current, st = sheet.current;
    if (animate && st.on && s && s.scrollTop > 1 && !reducedMotion() && st.state !== 'closing') {
      st.state = 'closing';
      s.scrollTo({ top: 0, behavior: 'smooth' });
      st.timer = window.setTimeout(finish, 600);
      return;
    }
    if (st.state !== 'closing' || !animate) finish();
  };
  const paperById = (id: string) => analysis.papers.find((p) => p.paper_id === id);

  let eyebrow = '', title = '', body: React.ReactNode = null;
  const row = target.kind === 'row' ? analysis.synthesis_matrix[target.row] : undefined;
  if (target.kind === 'row' && row) {
    const status = statusMeta(row.status);
    const ids = Array.from(new Set(row.evidence.map((e) => e.paper_id)));
    const order = target.paperId ? [target.paperId, ...ids.filter((id) => id !== target.paperId)] : ids;
    eyebrow = 'Finding'; title = row.dimension;
    body = <>
      <p className={`status tone-${status.tone}`}><span aria-hidden="true">{status.mark}</span>{status.label}</p>
      <p className="lede">{row.consensus_summary}</p>
      {row.confounding_factor && <div className="callout"><strong>Why the studies may disagree</strong><p>{row.confounding_factor}</p></div>}
      {row.visual_audit_note && <div className="callout callout-plot"><strong>Plot suggestions</strong><p>{row.visual_audit_note}</p></div>}
      {order.map((id) => <PaperBlock key={id} paper={paperById(id)} items={row.evidence.filter((e) => e.paper_id === id)} mock={mock} audits={audits} focusPaper={id === target.paperId} />)}
    </>;
  } else if (target.kind === 'row') {
    eyebrow = 'Finding'; title = 'Finding unavailable';
    body = <p>Open another finding from the evidence matrix.</p>;
  } else if (target.kind === 'paper') {
    const paper = paperById(target.paperId);
    eyebrow = 'Study'; title = paper?.title ?? target.paperId;
    const findings = paper?.findings ?? [];
    body = paper ? <>
      {findings.length > 0 && <div className="findings">{(['CLAIM', 'NEGATIVE_RESULT', 'LIMITATION', 'SETUP'] as const).map((kind) => {
        const items = findings.filter((f) => f.kind === kind);
        if (!items.length) return null;
        return <section key={kind}><h4 className="label-s">{{ CLAIM: 'Claims', NEGATIVE_RESULT: 'Negative results', LIMITATION: 'Limitations', SETUP: 'Setup' }[kind]}</h4>
          {items.map((f, i) => <div key={i} className="finding-item"><p>{f.summary}</p><Quote item={f.evidence} paper={paper} mock={mock} /></div>)}</section>;
      })}</div>}
      <PaperBlock paper={paper} items={findings.length ? [] : paper.evidence ?? []} mock={mock} audits={audits} focusField={target.field} />
    </> : <p>Study not found.</p>;
  } else {
    const risk = analysis.premortem_risks.find((r) => r.risk_id === target.riskId);
    eyebrow = 'Risk to your experiment'; title = risk?.title ?? target.riskId;
    const ids = Array.from(new Set((risk?.evidence ?? []).map((e) => e.paper_id)));
    body = risk ? <>
      <p className="lede">{risk.description}</p>
      <div className="callout"><strong>Control</strong><p>{risk.mitigation}</p></div>
      {ids.length ? ids.map((id) => <PaperBlock key={id} paper={paperById(id)} items={risk.evidence!.filter((e) => e.paper_id === id)} mock={mock} audits={audits} />)
        : <p className="hint">The server gave no source excerpt for this risk.</p>}
    </> : null;
  }

  return <dialog ref={dialog} className="drawer drawer-sheet" data-element="evidence-drawer" aria-labelledby="drawer-title" aria-describedby="drawer-quote-scope"
    onCancel={(e) => { e.preventDefault(); dismiss(false); }}
    onClick={(e) => { if (e.target === e.currentTarget || e.target === snap.current) dismiss(); }}>
    <div className="drawer-dim" aria-hidden="true" />
    <div className="drawer-snap" ref={snap}>
    <div className="drawer-spacer" aria-hidden="true" onClick={() => dismiss()} />
    <div className="drawer-frame">
      <div className="drawer-handle" aria-hidden="true" />
      <header className="drawer-head">
        <div><p className="label-s">{eyebrow}</p><h2 id="drawer-title">{title}</h2></div>
        <button type="button" className="btn btn-icon" aria-label="Close" onClick={() => dismiss()}><X size={18} /></button>
      </header>
      <div className="drawer-body">
        <p id="drawer-quote-scope" className="hint">“Quote found in source” confirms the words at the listed location. A cited summary uses project wording and links to the exact page.</p>
        {body}
        {target.kind === 'row' && <nav className="drawer-nav" aria-label="Other findings">{analysis.synthesis_matrix.map((row, i) => i === target.row ? null :
          <button key={i} type="button" className="btn btn-quiet btn-s" onClick={() => onNavigate({ kind: 'row', row: i })}>{row.dimension}</button>)}</nav>}
      </div>
    </div>
    </div>
  </dialog>;
}
