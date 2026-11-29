'use client';

import { useEffect, useLayoutEffect, useRef, useState, type ClipboardEvent, type FormEvent } from 'react';
import { ArrowRight, LoaderCircle, Search } from 'lucide-react';
import { type Analysis, type Preset } from './model';
import { PresetCards } from './FirstRun';
import { DraftClaimReview } from './DraftClaimReview';
import type { Connection, ModelStatus } from './TopBar';
import type { useDraftClaims } from './useDraftClaims';

const MODES = [
  { id: 'question', label: 'Question', hint: 'What do you want to find out?', placeholder: 'Does retrieval accuracy at 128K tokens predict multi-hop reasoning accuracy at the same length?' },
  { id: 'hypothesis', label: 'Hypothesis', hint: 'State the claim you plan to test.', placeholder: 'A model that retrieves one fact at 128K tokens can reason over several facts at 128K.' },
  { id: 'abstract', label: 'Draft abstract', hint: 'Paste your draft to review its claims before searching.', placeholder: 'We propose… We expect… We will measure…' },
] as const;
const DOMAINS = ['AI & computer science', 'Computer architecture', 'Biology & medicine', 'Math & statistics', 'Physics & engineering', 'Earth & environmental science', 'Education & social science'];
const DRAFT_LIMIT = 4000;
const MODEL_NOTICES: Partial<Record<ModelStatus, string>> = {
  unavailable: 'Live models unavailable. Search can still return source excerpts.',
  incomplete: 'One live model is unavailable. Search may return source excerpts with limited analysis.',
  unverified: 'Live model status unknown. Search and cached presets are still available to try.',
};
const textareaText = (raw: string) => raw.replace(/\r\n?/g, '\n');

// Textarea values normalize line endings. Map its UTF-16 indices back to the raw clipboard text.
function rawIndex(raw: string, displayedIndex: number) {
  let cursor = 0;
  for (let shown = 0; cursor < raw.length && shown < displayedIndex; shown += 1) {
    cursor += raw[cursor] === '\r' && raw[cursor + 1] === '\n' ? 2 : 1;
  }
  return cursor;
}

function editedDraft(raw: string, displayed: string) {
  const before = textareaText(raw);
  let start = 0;
  while (start < before.length && before[start] === displayed[start]) start += 1;
  let oldEnd = before.length;
  let newEnd = displayed.length;
  while (oldEnd > start && newEnd > start && before[oldEnd - 1] === displayed[newEnd - 1]) {
    oldEnd -= 1;
    newEnd -= 1;
  }
  return raw.slice(0, rawIndex(raw, start)) + displayed.slice(start, newEnd) + raw.slice(rawIndex(raw, oldEnd));
}

// Step 1, Ask: one calm column like the story hero (a large line, then the form, then the cached presets, once).
// The first-run job is done here: what the tool does, the box, and three presets that work at once.
export function QuestionPanel({ presets, activePreset, busy, draft, connection, modelStatus, onPreset, onAnalyze, onOpenDraft, onCancel }: {
  presets: Preset[]; activePreset?: string; busy?: { kind: string; started: number; claimId?: string; cancelRequested?: boolean };
  draft: ReturnType<typeof useDraftClaims>; connection: Connection; modelStatus: ModelStatus;
  onPreset: (p: Preset) => void; onAnalyze: (text: string, domain: string) => void; onCancel: () => void;
  onOpenDraft: (id: string, number: number, text: string, analysis: Analysis) => void;
}) {
  const [mode, setMode] = useState<(typeof MODES)[number]['id']>('hypothesis');
  const [text, setText] = useState('');
  const [draftText, setDraftText] = useState('');
  const [domain, setDomain] = useState(DOMAINS[0]);
  const textarea = useRef<HTMLTextAreaElement>(null);
  const pasteCaret = useRef<number | null>(null);
  const current = MODES.find((m) => m.id === mode)!;
  const isDraft = mode === 'abstract';
  const tooLong = isDraft && Array.from(draftText).length > DRAFT_LIMIT;
  const ready = isDraft ? Boolean(draftText.trim()) && !tooLong : text.trim().length >= 12;
  const serviceNotice = connection === 'offline' ? 'Analysis server offline. Cached presets are available.'
    : connection === 'error' ? 'The analysis server reported an error. You can retry or open a cached preset.'
    : connection === 'online' ? MODEL_NOTICES[modelStatus] : undefined;
  const reviewing = busy?.kind === 'draft-review';
  const searchingClaims = busy?.kind === 'draft-search';
  const draftLocked = reviewing || searchingClaims;
  const review = isDraft && draft.review?.source === draftText && draft.review.domain === domain ? draft.review : undefined;
  const draftNotice = isDraft && draft.notice?.source === draftText && draft.notice.domain === domain ? draft.notice : undefined;
  let action = isDraft ? 'Review claims' : 'Search for evidence';
  if (reviewing) action = 'Reviewing claims…';
  else if (busy?.kind === 'live') action = 'Searching…';

  const reviewedSource = draft.review?.source;
  const reviewedDomain = draft.review?.domain;
  useEffect(() => {
    const heading = document.getElementById('draft-claim-review');
    if (heading?.getClientRects().length) heading.focus();
  }, [reviewedSource, reviewedDomain]);

  useLayoutEffect(() => {
    const caret = pasteCaret.current;
    if (caret !== null) textarea.current?.setSelectionRange(caret, caret);
    pasteCaret.current = null;
  }, [draftText]);

  function paste(event: ClipboardEvent<HTMLTextAreaElement>) {
    if (!isDraft || draftLocked || !event.clipboardData.types.includes('text/plain')) return;
    const clipboard = event.clipboardData.getData('text/plain');
    const { selectionStart, selectionEnd } = event.currentTarget;
    const before = draftText.slice(0, rawIndex(draftText, selectionStart));
    const after = draftText.slice(rawIndex(draftText, selectionEnd));
    const next = before + clipboard + after;
    const caret = selectionStart + textareaText(clipboard).length;
    event.preventDefault();
    if (next === draftText) event.currentTarget.setSelectionRange(caret, caret);
    else {
      pasteCaret.current = caret;
      setDraftText(next);
    }
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    if (!ready || busy || review) return;
    if (isDraft) void draft.intake(draftText, domain);
    else onAnalyze(text.trim(), domain);
  }

  return <section className="pane pane-question view view-ask" aria-labelledby="q-title" data-element="first-run">
    <div className="ask">
      <header className="ask-head">
        <h2 id="q-title" className="view-kicker" tabIndex={-1}>Your research question</h2>
        <p className="ask-title">Bring a question, <span className="nowrap">a hypothesis</span> or <span className="nowrap">a draft abstract.</span></p>
        <p className="ask-what">Check a claim against published studies: where they agree, where they disagree, and what your experiment should control for.</p>
      </header>

      <form className="ask-form" onSubmit={submit}>
        <div className="seg" role="radiogroup" aria-label="What are you entering?">{MODES.map((m) =>
          <button key={m.id} type="button" role="radio" aria-checked={mode === m.id} disabled={draftLocked} onClick={() => setMode(m.id)}>{m.label}</button>)}</div>
        <label htmlFor="claim" className="field-label">{current.hint}</label>
        <textarea id="claim" ref={textarea} rows={isDraft ? 7 : 3} maxLength={isDraft ? undefined : 4000} value={isDraft ? textareaText(draftText) : text}
          placeholder={current.placeholder} readOnly={draftLocked} aria-invalid={tooLong || undefined}
          aria-describedby={tooLong ? 'draft-length-warning' : undefined}
          onPaste={paste} onChange={(event) => {
            if (isDraft) {
              const displayed = event.target.value;
              setDraftText((raw) => editedDraft(raw, displayed));
            } else setText(event.target.value);
          }} />
        {tooLong && <p id="draft-length-warning" className="hint">Shorten the draft to {DRAFT_LIMIT} characters or fewer.</p>}
        {!isDraft && !ready && text.length > 0 && <p className="hint">Write at least 12 characters.</p>}
        <div className="ask-row">
          <div className="field-row">
            <label htmlFor="domain" className="field-label">Field</label>
            <select id="domain" value={domain} disabled={draftLocked} onChange={(e) => setDomain(e.target.value)}>{DOMAINS.map((d) => <option key={d}>{d}</option>)}</select>
          </div>
          <div className="ask-go">
            {busy && !searchingClaims && <button type="button" className="btn btn-quiet" disabled={busy.cancelRequested} onClick={onCancel}>{reviewing ? 'Cancel draft review' : 'Cancel'}</button>}
            {!review && <button className="btn btn-primary btn-sweep" type="submit" disabled={!ready || Boolean(busy)}>
              {busy?.kind === 'live' || reviewing ? <LoaderCircle size={16} className="spin" aria-hidden="true" /> : <Search size={16} aria-hidden="true" />}
              {action}{!busy && <ArrowRight size={15} className="wb-go" aria-hidden="true" />}
            </button>}
          </div>
        </div>
        <p className="hint ask-honest">Live search checks a bounded set of papers from literature indexes. If you name an exact arXiv version, it checks that edition directly. A broad search on a laptop model can take several minutes.</p>
        {serviceNotice && <p className="note note-warn">{serviceNotice}</p>}
      </form>

      {draftNotice && <p className="note" role={draftNotice.warning ? 'alert' : 'status'}>{draftNotice.message}</p>}
      {review && <DraftClaimReview review={review} busy={busy} onSelect={draft.select} onSearch={draft.search} onCancel={onCancel} onOpen={onOpenDraft} />}
      <PresetCards presets={presets} activePreset={activePreset} busy={busy} onPreset={onPreset} />
    </div>
  </section>;
}
