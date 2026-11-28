'use client';

import { useState, type FormEvent } from 'react';
import { ArrowRight, LoaderCircle, Search } from 'lucide-react';
import { INSTITUTES, type Preset } from './model';
import { PresetCards } from './FirstRun';

const MODES = [
  { id: 'question', label: 'Question', hint: 'What do you want to find out?', placeholder: 'Does retrieval accuracy at 128K tokens predict multi-hop reasoning accuracy at the same length?' },
  { id: 'hypothesis', label: 'Hypothesis', hint: 'State the claim you plan to test.', placeholder: 'A model that retrieves one fact at 128K tokens can reason over several facts at 128K.' },
  { id: 'abstract', label: 'Draft abstract', hint: 'Paste your draft. The search uses its claims.', placeholder: 'We propose… We expect… We will measure…' },
] as const;
const DOMAINS = ['AI & computer science', 'Computer architecture', 'Biology & medicine', 'Math & statistics', 'Physics & engineering', 'Earth & environmental science', 'Education & social science'];

// Step 1, Ask: one calm column like the story hero (a large line, then the form, then the cached presets, once).
// The first-run job is done here: what the tool does, the box, and three presets that work at once.
export function QuestionPanel({ presets, activePreset, busy, onPreset, onAnalyze, onCancel }: {
  presets: Preset[]; activePreset?: string; busy?: { kind: string; started: number };
  onPreset: (p: Preset) => void; onAnalyze: (text: string, domain: string) => void; onCancel: () => void;
}) {
  const [mode, setMode] = useState<(typeof MODES)[number]['id']>('hypothesis');
  const [text, setText] = useState('');
  const [domain, setDomain] = useState(DOMAINS[0]);
  const current = MODES.find((m) => m.id === mode)!;
  const ready = text.trim().length >= 12;

  function submit(event: FormEvent) {
    event.preventDefault();
    if (ready && !busy) onAnalyze(text.trim(), domain);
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
          <button key={m.id} type="button" role="radio" aria-checked={mode === m.id} onClick={() => setMode(m.id)}>{m.label}</button>)}</div>
        <label htmlFor="claim" className="field-label">{current.hint}</label>
        <textarea id="claim" rows={mode === 'abstract' ? 7 : 3} maxLength={4000} value={text} placeholder={current.placeholder} onChange={(e) => setText(e.target.value)} />
        {!ready && text.length > 0 && <p className="hint">Write at least 12 characters.</p>}
        <div className="ask-row">
          <div className="field-row">
            <label htmlFor="domain" className="field-label">Field</label>
            <select id="domain" value={domain} onChange={(e) => setDomain(e.target.value)}>{DOMAINS.map((d) => <option key={d}>{d}</option>)}</select>
          </div>
          <div className="ask-go">
            {busy && <button type="button" className="btn btn-quiet" onClick={onCancel}>Cancel</button>}
            <button className="btn btn-primary btn-sweep" type="submit" disabled={!ready || Boolean(busy)}>
              {busy?.kind === 'live' ? <LoaderCircle size={16} className="spin" aria-hidden="true" /> : <Search size={16} aria-hidden="true" />}
              {busy?.kind === 'live' ? 'Searching…' : 'Search for evidence'}{!busy && <ArrowRight size={15} className="wb-go" aria-hidden="true" />}
            </button>
          </div>
        </div>
        <p className="hint ask-honest">A live search checks five sources ({INSTITUTES.join(', ')}) and reads the open full text. On a laptop model it takes 1–4 minutes.</p>
      </form>

      <PresetCards presets={presets} activePreset={activePreset} busy={busy} onPreset={onPreset} />
    </div>
  </section>;
}
