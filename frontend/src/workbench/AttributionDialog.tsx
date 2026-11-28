'use client';

import { useEffect, useRef } from 'react';
import { X } from 'lucide-react';
import { dismissDialog } from './dialogFocus';

const LAYERS = [
  { name: 'Retrieval and extraction', who: 'Qwen 3 4B via Ollama (local)', what: 'Expands your claim into a supporting and a challenging query, then pulls setup, claims and limitations from each paper. Every quote is kept only if its exact words are found at its page or section in the retrieved source.' },
  { name: 'Cross-paper comparison', who: 'Qwen 3 4B via Ollama, with deterministic fallbacks', what: 'Groups excerpts into findings, marks consensus, confounds and untested gaps, and ranks risks to your experiment. Where a benchmark is registered, controls are fixed, runnable code patches.' },
  { name: 'Plot classifier', who: 'Google Teachable Machine → TensorFlow.js, in your browser', what: 'Suggests one of four plot appearances for each figure. Suggestions only; the figure and its page link stay beside the label.' },
  { name: 'Control ablation', who: 'Registered Python benchmark; the long-context preview also calls a small local model (qwen2.5:0.5b via Ollama)', what: 'Runs a synthetic preview with no controls, all controls, and each control alone, and reports what each one changes. Only the computing presets have registered controls.' },
  { name: 'Fine-tuning experiment', who: 'Hugging Face Transformers + PEFT (NF4 QLoRA)', what: 'A small extractor adapter was trained and tested on held-out papers. It did not pass the grounding check, so the app does not use it.' },
];
const BUILDERS = [
  { name: 'Claude Code (Anthropic)', what: "William's frontend workbench, the ablation route and its tests, and relay coordination" },
  { name: 'OpenAI Codex', what: "Kartikeya's backend: retrieval, parsing, verification, synthesis, presets, QLoRA workflow, App Inventor companion" },
  { name: 'ECC 2.2.3', what: 'Agent harness plugin, installed at project scope for both coding agents (see the README for how each used it)' },
];

export function AttributionDialog({ trigger, onClose }: { trigger: HTMLButtonElement; onClose: () => void }) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => { if (ref.current && !ref.current.open) ref.current.showModal(); }, []);
  const dismiss = () => dismissDialog(ref.current, trigger, onClose);
  return <dialog ref={ref} className="drawer drawer-narrow" aria-labelledby="ai-title" onCancel={(e) => { e.preventDefault(); dismiss(); }} onClick={(e) => { if (e.target === e.currentTarget) dismiss(); }}>
    <div className="drawer-frame">
      <header className="drawer-head"><div><p className="label-s">Disclosure</p><h2 id="ai-title">How the AI works</h2></div>
        <button type="button" className="btn btn-icon" aria-label="Close" onClick={dismiss}><X size={18} /></button></header>
      <div className="drawer-body">
        <h3 className="label-s">In the app</h3>
        <dl className="ai-list">{LAYERS.map((l) => <div key={l.name}><dt>{l.name}<span>{l.who}</span></dt><dd>{l.what}</dd></div>)}</dl>
        <h3 className="label-s">Used to build it</h3>
        <dl className="ai-list">{BUILDERS.map((b) => <div key={b.name}><dt>{b.name}</dt><dd>{b.what}</dd></div>)}</dl>
      </div>
    </div>
  </dialog>;
}
