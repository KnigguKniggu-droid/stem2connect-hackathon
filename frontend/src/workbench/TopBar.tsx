'use client';

import Link from 'next/link';
import { useEffect, useState, type ReactNode } from 'react';
import { Columns2, Info, Keyboard } from 'lucide-react';
import { PRODUCT_NAME } from './model';
import { jobProgressLabel, type JobProgress } from './analysisJobs';

export type Connection = 'connecting' | 'online' | 'offline' | 'error';
export type ModelStatus = 'checking' | 'available' | 'unavailable' | 'incomplete' | 'unverified';
const MODEL_LABELS: Record<ModelStatus, string> = {
  checking: 'Checking live models…',
  available: 'Live models detected',
  unavailable: 'Live models unavailable',
  incomplete: 'Live models incomplete',
  unverified: 'Live model status unknown',
};
const BUSY_LABELS: Record<string, string> = {
  live: 'Searching for evidence', preset: 'Loading preset', 'draft-review': 'Reviewing draft', 'draft-search': 'Searching draft claims',
};

function clock(s: number) {
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`;
}

function Elapsed({ started }: { started: number }) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => { const t = setInterval(() => setNow(Date.now()), 1000); return () => clearInterval(t); }, []);
  const s = Math.max(0, Math.round((now - started) / 1000));
  return <span className="num">{clock(s)}</span>;
}

// A floating glass bar like the story's header (mark/header.css, mark/vendor/glass.css): brand left, the step rail in a
// centred track (1fr auto 1fr, so the status text changing width never moves it), the server state and the tools
// right. Where the result came from is said once, in the claim bar under it; this bar says what the server is doing.
export function TopBar({ busy, connection, modelStatus, rail, sideBySide, onSideBySide, onKeys, onAttribution }: {
  busy?: { kind: string; started: number; progress?: JobProgress }; connection: Connection; modelStatus: ModelStatus; rail: ReactNode;
  sideBySide: boolean; onSideBySide: () => void; onKeys: (trigger: HTMLButtonElement) => void;
  onAttribution: (trigger: HTMLButtonElement) => void;
}) {
  let status: { tone: string; text: string };
  if (busy) status = { tone: 'busy', text: busy.progress ? `Live search · ${jobProgressLabel(busy.progress)}` : BUSY_LABELS[busy.kind] };
  else if (connection === 'offline') status = { tone: 'warn', text: 'Analysis server offline' };
  else if (connection === 'error') status = { tone: 'warn', text: 'Analysis server error' };
  else if (connection === 'connecting') status = { tone: 'idle', text: 'Connecting…' };
  else status = {
    tone: modelStatus === 'available' ? 'ok' : modelStatus === 'checking' ? 'idle' : 'warn',
    text: MODEL_LABELS[modelStatus],
  };

  return <header className="topbar">
    <div className="topbar-bar" data-element="glass">
      <div className="brand">
        <span className="brand-mark" aria-hidden="true"><svg viewBox="0 0 24 24" width="22" height="22"><path d="M4 5h16M4 10h16M4 15h10" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" /><path d="M17.5 13.2l3 5h-6z" fill="var(--ochre)" /></svg></span>
        <Link className="brand-text" href="/"><strong>{PRODUCT_NAME}</strong><span>Research workbench · Scientific Research track</span></Link>
      </div>
      {rail}
      <div className="topbar-tools">
        <p className={`run-state tone-${status.tone}`}><i aria-hidden="true" /><span className="run-text">
          <span role="status" aria-live="polite">{status.text}</span>
          {busy && (!busy.progress || busy.progress.elapsedSeconds != null) && <span aria-hidden="true"> · {busy.progress?.elapsedSeconds != null
            ? <span className="num">{clock(Math.floor(busy.progress.elapsedSeconds))}</span>
            : <Elapsed started={busy.started} />}</span>}
        </span></p>
        <button type="button" className="btn btn-quiet btn-tool wb-sbs" aria-label="Side by side" aria-pressed={sideBySide} title="Evidence and Plan side by side" onClick={onSideBySide}>
          <Columns2 size={16} aria-hidden="true" /><span className="tool-text">Side by side</span>
        </button>
        <button type="button" className="btn btn-quiet btn-tool wb-keys" aria-label="Keyboard shortcuts" aria-keyshortcuts="?" aria-haspopup="dialog" title="Keyboard shortcuts (?)"
          onClick={(event) => onKeys(event.currentTarget)}>
          <Keyboard size={16} aria-hidden="true" />
        </button>
        <button type="button" className="btn btn-quiet btn-tool wb-ai" aria-label="How the AI works" onClick={(event) => onAttribution(event.currentTarget)}>
          <Info size={16} aria-hidden="true" /><span className="tool-text">How the AI works</span>
        </button>
      </div>
    </div>
  </header>;
}
