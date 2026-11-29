'use client';

import { useCallback, useEffect, useLayoutEffect, useRef, useState, type MouseEvent } from 'react';
import { flushSync } from 'react-dom';
import { TriangleAlert } from 'lucide-react';
import longContextPreset from '../../../backend/presets/long-context.json';
import maizeIrrigationPreset from '../../../backend/presets/maize-irrigation.json';
import quantizationPreset from '../../../backend/presets/quantization.json';
import { api, ApiError, FALLBACK_PRESETS, safeUrl, type Analysis, type PlotAudit, type Preset } from './model';
import type { DrawerTarget, Origin } from './model';
import { TopBar, type Connection, type ModelStatus } from './TopBar';
import { QuestionPanel } from './QuestionPanel';
import { CenterPanel } from './CenterPanel';
import { PlanPanel } from './PlanPanel';
import { DatasetsPanel } from './DatasetsPanel';
import { EvidenceDrawer } from './EvidenceDrawer';
import { AttributionDialog } from './AttributionDialog';
import { PhoneNav } from './PhoneNav';
import { StepRail } from './StepRail';
import { ClaimBar, type Claim } from './ClaimBar';
import { useDraftClaims } from './useDraftClaims';
import { cancelIntent, currentJobId, newJobId, observeAnalysisJob, replaceJobId, storeCancelIntent, validJobId, type AnalysisInput, type JobProgress } from './analysisJobs';
import { KeysSheet, readShortcutsOn, useShortcuts, writeShortcutsOn, type Shortcut } from './KeysSheet';
import { enterView } from './motion';
import { PHONE_LAYOUT, SIDE_BY_SIDE, sideBySideViews, VIEWS, type View } from './views';

export type AuditState = { result: PlotAudit } | { error: string } | { pending: true };
export type OpenEvidence = (target: DrawerTarget, trigger: HTMLButtonElement) => void;
type Busy = { kind: 'preset' | 'live'; started: number; progress?: JobProgress; cancelRequested?: boolean };
type ActiveJob = { id: string; cancel: AbortController };
export const figureKey = (paperId: string, figureId: string) => `${paperId}/${figureId}`;
const OFFLINE: Record<string, Analysis> = {
  'long-context': longContextPreset as unknown as Analysis,
  'maize-irrigation': maizeIrrigationPreset as unknown as Analysis,
  quantization: quantizationPreset as unknown as Analysis,
};
/** Counts for the first-run preset list, read from the bundled preset files (so the numbers are the data's own). */
export const PRESET_FACTS: Record<string, { papers: number; findings: number; risks: number; controls: number }> = Object.fromEntries(
  Object.entries(OFFLINE).map(([id, a]) => [id, {
    papers: a.papers.length, findings: a.synthesis_matrix.length, risks: a.premortem_risks.length,
    controls: Object.keys(a.starter_code.risk_patches ?? {}).length,
  }]),
);

// What each single key does, for the shortcuts sheet (the same table the handler reads).
const KEY_LABELS: Record<View, string> = {
  question: 'Ask: your research question', matrix: 'Evidence: the matrix and its quotes',
  plan: 'Plan: risks, controls and the starter', data: 'Data: the dataset catalogs',
};
const SBS_STORE = 'wb:side-by-side';
const VIEW_SELECTOR: Record<View, string> = { question: '.pane-question', matrix: '#matrix', plan: '.pane-plan', data: '#dataset-panel' };
const TYPING = 'input, textarea, select, [contenteditable]:not([contenteditable="false"])';

function useMedia(query: string) {
  const [match, setMatch] = useState(false);
  useEffect(() => {
    const mq = window.matchMedia(query);
    const sync = () => setMatch(mq.matches);
    sync(); mq.addEventListener('change', sync);
    return () => mq.removeEventListener('change', sync);
  }, [query]);
  return match;
}

/** Focus a view's heading (or any id) after a switch; headings carry tabIndex -1 and draw no ring (not controls). */
function focusId(id: string) {
  const el = document.getElementById(id);
  if (!el || !el.getClientRects().length) return;
  if (el.tabIndex < 0 && !el.hasAttribute('tabindex')) el.tabIndex = -1;
  el.focus({ preventScroll: true });
  if (id === 'draft-claim-review') el.scrollIntoView({ block: 'nearest' });
}

function summarizeModelStatus(payload: unknown): ModelStatus {
  if (!payload || typeof payload !== 'object' || !('extractor' in payload) || !('synthesizer' in payload)) return 'unverified';
  const { extractor, synthesizer } = payload;
  if (extractor === 'available' && synthesizer === 'available') return 'available';
  if (extractor === 'unavailable' && synthesizer === 'unavailable') return 'unavailable';
  if ((extractor === 'available' && synthesizer === 'unavailable') || (extractor === 'unavailable' && synthesizer === 'available')) return 'incomplete';
  return 'unverified';
}

function useLiveModelStatus() {
  const [status, setStatus] = useState<ModelStatus>('checking');
  useEffect(() => {
    let active: AbortController | undefined;
    let lastCheck = -Infinity;
    let timer: number | undefined;

    function check() {
      if (active || Date.now() - lastCheck < 8_000) return;
      lastCheck = Date.now();
      const controller = new AbortController();
      active = controller;
      timer = window.setTimeout(() => controller.abort(), 5_000);
      void api<unknown>('/api/model-readiness', { signal: controller.signal, cache: 'no-store' })
        .then((payload) => {
          if (active === controller) setStatus(controller.signal.aborted ? 'unverified' : summarizeModelStatus(payload));
        })
        .catch(() => { if (active === controller) setStatus('unverified'); })
        .finally(() => {
          if (active !== controller) return;
          window.clearTimeout(timer);
          active = undefined;
        });
    }

    check();
    window.addEventListener('focus', check);
    return () => {
      window.removeEventListener('focus', check);
      const pending = active;
      active = undefined;
      pending?.abort();
      window.clearTimeout(timer);
    };
  }, []);
  return status;
}

export default function Workbench({ initialPreset, initialJob }: { initialPreset?: string; initialJob?: string }) {
  const linkedJob = validJobId(initialJob) ? initialJob : undefined;
  const [linked] = useState(() => (!linkedJob && initialPreset ? FALLBACK_PRESETS.find((p) => p.id === initialPreset) : undefined));
  const [presets, setPresets] = useState<Preset[]>(FALLBACK_PRESETS);
  const [connection, setConnection] = useState<Connection>('connecting');
  const modelStatus = useLiveModelStatus();
  const [analysis, setAnalysis] = useState<Analysis>();
  const [origin, setOrigin] = useState<Origin>();
  const [draftClaim, setDraftClaim] = useState<{ queryId: string; number: number; text: string }>();
  const [activePreset, setActivePreset] = useState<string | undefined>(linked?.id);
  const [busy, setBusy] = useState<Busy | undefined>(() => linkedJob
    ? { kind: 'live', started: Date.now(), progress: { activity: 'reconnecting' } }
    : linked ? { kind: 'preset', started: Date.now() } : undefined);
  const [pending, setPending] = useState<Claim | undefined>(() => (linked ? { title: linked.title, hypothesis: linked.hypothesis, pending: 'preset' } : undefined));
  const [notice, setNotice] = useState<string>();
  const [drawer, setDrawer] = useState<{ target: DrawerTarget; analysis: Analysis; trigger: HTMLButtonElement }>();
  const [audits, setAudits] = useState<Record<string, AuditState>>({});
  const [auditNote, setAuditNote] = useState<string>();
  const [view, setView] = useState<View>(linked || linkedJob ? 'matrix' : 'question');
  const [sideBySide, setSideBySide] = useState(false);
  const [keysOpen, setKeysOpen] = useState(false);
  const [shortcutsOn, setShortcutsOn] = useState(true);
  const [railNote, setRailNote] = useState('');
  const [attributionTrigger, setAttributionTrigger] = useState<HTMLButtonElement>();
  const request = useRef<AbortController | undefined>(undefined);
  const requestGeneration = useRef(0);
  const activeJob = useRef<ActiveJob | undefined>(undefined);
  // Figure checks belong to the displayed result, which a new search can temporarily hide.
  const auditGeneration = useRef(0);
  const sheet = useRef<HTMLDialogElement>(null);
  const wide = useMedia(SIDE_BY_SIDE);
  const spanBoth = sideBySide && wide;
  const hasResult = useRef(false);
  useEffect(() => { hasResult.current = Boolean(analysis); }, [analysis]);
  useEffect(() => () => { auditGeneration.current += 1; }, []);
  const connectionFailure = useCallback((error: unknown) => {
    const status = error instanceof ApiError ? error.status : undefined;
    const offline = error instanceof TypeError || status === 502 || status === 503 || status === 504 || /ECONNREFUSED/.test(String(error));
    if (offline) setConnection('offline');
    else if (status !== undefined && status >= 500) setConnection('error');
  }, []);
  const draft = useDraftClaims({ onStart: () => setNotice(undefined), reachable: () => setConnection('online'), failed: connectionFailure });

  // ---- views: one at a time; each keeps its own scroll; the one switched to fades in with a small rise ----
  const shown = useRef(view);
  const intent = useRef<{ focus?: string; animate: boolean }>({ animate: true });
  const scrolls = useRef<Partial<Record<View, number>>>({});
  const go = useCallback((next: View, how: { focus?: string; animate?: boolean } = {}) => {
    if (next === shown.current) { if (how.focus) focusId(how.focus); return; }
    scrolls.current[shown.current] = window.scrollY;
    intent.current = { focus: how.focus, animate: how.animate ?? true };
    setView(next);
  }, []);
  useLayoutEffect(() => {
    const before = shown.current;
    if (before === view) return;
    shown.current = view;
    const { focus, animate } = intent.current;
    intent.current = { animate: true };
    const both = spanBoth && sideBySideViews(before) && sideBySideViews(view);
    if (!both) {
      window.scrollTo(0, scrolls.current[view] ?? 0);
      if (animate) enterView(document.querySelector<HTMLElement>(VIEW_SELECTOR[view]));
    }
    if (focus) focusId(focus);
  }, [view, spanBoth]);

  useEffect(() => {
    try { setSideBySide(window.localStorage.getItem(SBS_STORE) === '1'); } catch { /* storage blocked: off */ }
    setShortcutsOn(readShortcutsOn());
  }, []);

  const audit = useCallback(async (next: Analysis, tag: number, onSynthesis?: (analysis: Analysis) => void) => {
    const targets = next.papers.flatMap((paper) => paper.figures.map((figure) => ({ paper, figure })));
    if (!targets.length || next.mode === 'mock') return;
    const state: Record<string, AuditState> = Object.fromEntries(targets.map(({ paper, figure }) => [figureKey(paper.paper_id, figure.figure_id), { pending: true }]));
    setAudits({ ...state });
    // The classifier's first import blocks the main thread for about half a second: wait until the matrix has
    // assembled (≈ 560 ms). The pending state above is already shown, so the visible text does not change.
    await new Promise((resolve) => window.setTimeout(resolve, 600));
    if (auditGeneration.current !== tag) return;
    let auditPlot: typeof import('@/lib/plotAuditor').auditPlot;
    try {
      ({ auditPlot } = await import('@/lib/plotAuditor'));
    } catch {
      if (auditGeneration.current === tag) {
        const message = 'The in-browser plot classifier could not load. Reload the workbench to retry.';
        setAudits(Object.fromEntries(Object.keys(state).map((key) => [key, { error: message }])));
        setAuditNote(message);
      }
      return;
    }
    const payload: (PlotAudit & { paper_id: string; figure_id: string })[] = [];
    for (const { paper, figure } of targets) {
      if (auditGeneration.current !== tag) return;
      const key = figureKey(paper.paper_id, figure.figure_id);
      try {
        const url = safeUrl(figure.image_url);
        if (!url) throw new Error('Figure image is unavailable.');
        const result = await auditPlot(url);
        state[key] = { result };
        payload.push({ paper_id: paper.paper_id, figure_id: figure.figure_id, ...result });
      } catch (error) {
        state[key] = { error: error instanceof Error ? error.message : 'Classifier unavailable.' };
      }
      if (auditGeneration.current === tag) setAudits({ ...state });
    }
    if (!payload.length || auditGeneration.current !== tag) return;
    try {
      const updated = await api<Analysis>('/api/synthesize', { method: 'POST', body: JSON.stringify({ query_id: next.query_id, figure_audits: payload }) });
      if (onSynthesis && (updated.query_id !== next.query_id || updated.hypothesis !== next.hypothesis)) {
        throw new Error('The figure response belongs to a different claim.');
      }
      if (auditGeneration.current === tag) {
        setAnalysis(updated);
        onSynthesis?.(updated);
      }
    } catch {
      if (auditGeneration.current === tag) setAuditNote('Plot suggestions are shown locally. The server could not attach them to the findings.');
    }
  }, []);

  const accept = useCallback((next: Analysis, from: Origin, tag: number, onSynthesis?: (analysis: Analysis) => void) => {
    if (requestGeneration.current !== tag) return;
    const auditTag = ++auditGeneration.current;
    setAnalysis(next);
    setOrigin(from);
    setPending(undefined);
    setDrawer(undefined);
    setAudits({});
    setAuditNote(undefined);
    if (from !== 'offline') void audit(next, auditTag, onSynthesis);
    // Keep the reader's Data work in place while the literature result arrives.
    scrolls.current = {};
    if (shown.current !== 'data' && !document.activeElement?.closest(TYPING)) go('matrix');
  }, [audit, go]);

  const run = useCallback(async (path: string, kind: 'preset' | 'live', init?: RequestInit, presetId?: string) => {
    request.current?.abort();
    const controller = new AbortController();
    request.current = controller;
    const tag = ++requestGeneration.current;
    setBusy({ kind, started: Date.now() });
    setNotice(undefined);
    try {
      const next = await api<Analysis>(path, { ...init, signal: controller.signal });
      if (requestGeneration.current !== tag) return;
      setConnection('online');
      setDraftClaim(undefined);
      accept(next, next.mode === 'mock' ? 'mock' : kind, tag);
    } catch (error) {
      if (controller.signal.aborted || requestGeneration.current !== tag) return;
      // Transport errors are independent of model availability.
      connectionFailure(error);
      if (kind === 'preset' && presetId && OFFLINE[presetId]) {
        setDraftClaim(undefined);
        accept(OFFLINE[presetId], 'offline', tag);
        setNotice('The analysis server is unreachable, so this is the offline copy of the cached preset. Live search, figure checks and ablation need the server.');
      } else {
        setNotice(`${kind === 'live' ? 'The live search failed.' : 'The preset could not load.'} ${error instanceof Error ? error.message : ''}`.trim());
        setPending(undefined);
        // Nothing to show in Evidence: back to the question, where the message and the text are.
        if (!hasResult.current) go('question');
      }
    } finally {
      if (requestGeneration.current === tag) setBusy(undefined);
    }
  }, [accept, connectionFailure, go]);

  const loadPreset = useCallback((preset: Preset) => {
    replaceJobId();
    setActivePreset(preset.id);
    setPending({ title: preset.title, hypothesis: preset.hypothesis, pending: 'preset' });
    void run(`/api/presets/${encodeURIComponent(preset.id)}`, 'preset', undefined, preset.id);
  }, [run]);

  const watchJob = useCallback(async (id: string, input?: AnalysisInput) => {
    request.current?.abort();
    const controller = new AbortController();
    request.current = controller;
    const tag = ++requestGeneration.current;
    const isCurrent = () => requestGeneration.current === tag && !controller.signal.aborted;
    const job: ActiveJob = { id, cancel: new AbortController() };
    const canceled = () => job.cancel.signal.aborted;
    if (!input && cancelIntent(id)) job.cancel.abort();
    activeJob.current = job;
    const previousJob = input ? currentJobId() : undefined;
    if (input) replaceJobId(id);
    const started = Date.now();
    setBusy({ kind: 'live', started, cancelRequested: canceled(),
      progress: { activity: input ? 'starting' : canceled() ? 'canceling' : 'reconnecting' } });
    setNotice(undefined);

    function stop(message: string) {
      if (currentJobId() === id) replaceJobId(previousJob);
      setPending(undefined);
      setNotice(message);
      if (!hasResult.current || shown.current === 'question') go('question', { focus: 'claim' });
      else if (shown.current === 'matrix') focusId('m-title');
    }

    const cancelNotice = () => hasResult.current ? 'Search canceled. The previous result is still shown.' : 'Search canceled.';
    try {
      const outcome = await observeAnalysisJob(id, {
        input, signal: controller.signal, cancelSignal: job.cancel.signal,
        onReachable: () => { if (isCurrent()) setConnection('online'); },
        onDisconnect: (error) => { if (isCurrent()) connectionFailure(error); },
        onProgress: (progress) => {
          if (isCurrent()) setBusy({ kind: 'live', started, progress, cancelRequested: canceled() });
        },
      });
      if (!isCurrent()) return;
      storeCancelIntent(id, false);
      if (outcome.state === 'completed') {
        setDraftClaim(undefined);
        accept(outcome.result, outcome.result.mode === 'mock' ? 'mock' : 'live', tag);
        if (canceled()) setNotice('The search finished before it could be canceled.');
      } else if (outcome.state === 'legacy' && input && !canceled()) {
        if (currentJobId() === id) replaceJobId(previousJob);
        activeJob.current = undefined;
        void run('/api/analyze', 'live', { method: 'POST', body: JSON.stringify(input) });
      } else if (outcome.state === 'canceled') {
        stop(cancelNotice());
      } else if (outcome.state === 'timed_out') {
        stop('The search reached the server time limit. Run it again.');
      } else if (outcome.state === 'expired') {
        stop('This search is no longer available. Run it again.');
      } else {
        stop('The live search failed. Run it again.');
      }
    } catch (error) {
      if (!isCurrent()) return;
      connectionFailure(error);
      if (canceled()) {
        setPending(undefined);
        setNotice('Cancellation could not be confirmed. Reload this search to check its status.');
      } else {
        stop(`The live search failed. ${error instanceof Error ? error.message : ''}`.trim());
      }
    } finally {
      if (activeJob.current === job) activeJob.current = undefined;
      if (isCurrent()) setBusy(undefined);
    }
  }, [accept, connectionFailure, go, run]);

  useEffect(() => {
    const initial = new AbortController();
    api<{ presets: Preset[] }>('/api/presets', { signal: initial.signal })
      .then((payload) => { setConnection((c) => (c === 'connecting' ? 'online' : c)); if (payload.presets.length) setPresets(payload.presets); })
      .catch(() => { if (!initial.signal.aborted) setConnection((c) => (c === 'connecting' ? 'offline' : c)); });
    const savedJob = currentJobId() ?? linkedJob;
    const wanted = initialPreset ?? new URLSearchParams(window.location.search).get('preset');
    const preset = wanted ? FALLBACK_PRESETS.find((p) => p.id === wanted) : undefined;
    if (savedJob) {
      setActivePreset(undefined);
      setPending(undefined);
      go('matrix', { animate: false });
      void watchJob(savedJob);
    } else if (preset) {
      loadPreset(preset);
      go('matrix', { animate: false });
    }
    return () => { initial.abort(); request.current?.abort(); requestGeneration.current += 1; };
  }, [loadPreset, watchJob, go, initialPreset, linkedJob]);

  // A preset card or "Search for evidence": the Evidence view opens at once with the loader, and keyboard focus goes
  // to it (the card or button that was pressed is in the view that just closed).
  function loadFromWelcome(preset: Preset) {
    loadPreset(preset);
    go('matrix', { focus: 'matrix' });
  }

  function analyze(hypothesis: string, domain: string) {
    setActivePreset(undefined);
    setPending({ hypothesis, pending: 'live' });
    go('matrix', { focus: 'matrix' });
    void watchJob(newJobId(), { hypothesis, domain });
  }

  function openDraftEvidence(id: string, number: number, text: string, result: Analysis) {
    if (busy || draft.busy) return;
    replaceJobId();
    setActivePreset(undefined);
    setNotice(undefined);
    setDraftClaim({ queryId: result.query_id, number, text });
    accept(result, result.mode === 'mock' ? 'mock' : 'live', requestGeneration.current, (updated) => draft.replaceAnalysis(id, updated));
    go('matrix', { focus: 'matrix' });
  }

  function cancel() {
    if (draft.busy) {
      const focus = draft.busy.kind === 'draft-review' ? 'claim' : 'draft-claim-review';
      draft.cancel();
      go('question', { focus });
      return;
    }
    if (activeJob.current) {
      storeCancelIntent(activeJob.current.id, true);
      activeJob.current.cancel.abort();
      setBusy((current) => current && { ...current, cancelRequested: true, progress: { ...current.progress, activity: 'canceling' } });
      return;
    }
    request.current?.abort();
    requestGeneration.current += 1;
    setBusy(undefined);
    setPending(undefined);
    setNotice(analysis ? 'Search canceled. The previous result is still shown.' : 'Search canceled.');
    // The Cancel button unmounts with the loader. Focus a stable element in the open view.
    if (!analysis || shown.current === 'question') go('question', { focus: 'claim' });
    else focusId('m-title');
  }

  function openDrawer(target: DrawerTarget, trigger: HTMLButtonElement) {
    if (analysis) setDrawer({ target, analysis, trigger });
  }

  function navigateDrawer(target: DrawerTarget) {
    setDrawer((current) => current && { ...current, target });
  }

  // Keep the previous result for Cancel or failure, but show it only with its own claim.
  const visibleAnalysis = pending || busy?.kind === 'live' ? undefined : analysis;
  const displayedDraftClaim = draftClaim?.queryId === visibleAnalysis?.query_id ? draftClaim : undefined;
  const enabled: Record<View, boolean> = { question: true, matrix: Boolean(visibleAnalysis || busy), plan: Boolean(visibleAnalysis), data: true };

  // The step rail, the phone tab bar and the 1-4 keys all land here. Pointer: focus stays on the control pressed.
  // Keyboard on the phone's Data tab: focus goes to its heading (round 3 behaviour).
  function step(next: View, keyboard: boolean) {
    if (!enabled[next]) return;
    go(next, { focus: keyboard && next === 'data' && window.matchMedia(PHONE_LAYOUT).matches ? 'd-title' : undefined });
  }

  function changeQuestion() {
    const focus = displayedDraftClaim && document.getElementById('draft-claim-review') ? 'draft-claim-review' : 'claim';
    go('question', { focus });
  }

  // "Skip to evidence matrix" switches to the Evidence view at every width before the browser follows the link.
  function revealMatrixForSkip(event: MouseEvent<HTMLAnchorElement>) {
    if (event.button !== 0 || event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return;
    if (shown.current !== 'matrix') { scrolls.current[shown.current] = window.scrollY; intent.current = { animate: true }; flushSync(() => setView('matrix')); }
    const matrix = document.getElementById('matrix');
    if (!matrix?.getClientRects().length) return;
    matrix.tabIndex = -1;
    matrix.focus({ preventScroll: true });
  }

  function toggleSideBySide() {
    const on = !sideBySide;
    setSideBySide(on);
    try { window.localStorage.setItem(SBS_STORE, on ? '1' : '0'); } catch { /* storage blocked: this visit only */ }
    if (on && analysis && !sideBySideViews(shown.current)) go('matrix');
  }

  const keys: Shortcut[] = VIEWS.map((v) => ({
    key: String(v.n), label: KEY_LABELS[v.id],
    run: () => {
      if (enabled[v.id]) { setRailNote(''); go(v.id, { focus: v.heading, animate: false }); }
      else setRailNote(`${v.rail} opens after a search or a cached preset.`);
    },
  }));
  useShortcuts({ keys, on: shortcutsOn, sheet, onHelp: (open) => {
    if (open) setKeysOpen(true);
    else sheet.current?.dispatchEvent(new Event('cancel', { cancelable: true }));
  } });

  const presetTitle = analysis && (origin === 'preset' || origin === 'offline') ? presets.find((p) => `preset-${p.id}` === analysis.query_id)?.title : undefined;
  const resultTitle = displayedDraftClaim ? `Draft claim ${displayedDraftClaim.number}` : presetTitle;
  const claim: Claim | undefined = pending ?? (analysis ? {
    title: resultTitle, hypothesis: displayedDraftClaim?.text ?? analysis.hypothesis, origin, analyzed: analysis.stats.papers_analyzed,
  } : undefined);

  return <div className="wb" data-phone-tab={view} data-view={view} data-sbs={sideBySide ? '' : undefined}>
    <a className="skip" href="#matrix" onClick={revealMatrixForSkip}>Skip to evidence matrix</a>
    <h1 className="sr-only">Research workbench</h1>
    <TopBar busy={busy ?? draft.busy} connection={connection} modelStatus={modelStatus} sideBySide={sideBySide} onSideBySide={toggleSideBySide}
      onKeys={() => setKeysOpen(true)} onAttribution={setAttributionTrigger}
      rail={<StepRail view={view} enabled={enabled} spanBoth={spanBoth} onStep={step} />} />
    <PhoneNav tab={view} onTab={step} enabled={enabled} />
    <p className="sr-only" role="status">{railNote}</p>
    <main className="wb-grid wb-main">
      {claim && view !== 'question' && <ClaimBar claim={claim} changeLabel={displayedDraftClaim ? 'Back to draft claims' : undefined} onChange={changeQuestion} />}
      {notice && <p className="note note-warn wb-notice" role="alert"><TriangleAlert size={15} aria-hidden="true" />{notice}</p>}
      <div className="wb-views">
        <QuestionPanel presets={presets} activePreset={activePreset} busy={busy ?? draft.busy} draft={draft} connection={connection} modelStatus={modelStatus}
          onPreset={loadFromWelcome} onAnalyze={analyze} onOpenDraft={openDraftEvidence} onCancel={cancel} />
        <CenterPanel key={displayedDraftClaim?.queryId ?? 'single-analysis'} analysis={visibleAnalysis} origin={origin} busy={busy} audits={audits} auditNote={auditNote} onOpen={openDrawer}
          openTarget={drawer?.target} onAsk={changeQuestion} onCancel={cancel} onNext={() => go('plan', { focus: 'p-title' })} />
        <div className="wb-right">
          <PlanPanel analysis={visibleAnalysis} pending={Boolean(pending || busy?.kind === 'live')} origin={origin} onOpen={openDrawer} onAsk={changeQuestion} onNext={() => go('data', { focus: 'd-title' })} />
          <DatasetsPanel analysis={visibleAnalysis} />
        </div>
      </div>
    </main>
    {drawer && <EvidenceDrawer analysis={drawer.analysis} origin={origin} target={drawer.target} trigger={drawer.trigger}
      audits={audits} onNavigate={navigateDrawer} onClose={() => setDrawer(undefined)} />}
    {attributionTrigger && <AttributionDialog trigger={attributionTrigger} onClose={() => setAttributionTrigger(undefined)} />}
    {keysOpen && <KeysSheet sheet={sheet} keys={keys} on={shortcutsOn} onClose={() => setKeysOpen(false)}
      onToggle={() => { writeShortcutsOn(!shortcutsOn); setShortcutsOn(!shortcutsOn); }} />}
  </div>;
}
