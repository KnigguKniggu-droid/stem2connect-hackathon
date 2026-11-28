import Link from 'next/link';
import './sections.css';

// Close: the AI disclosure in honest layers, then team, track, source and the one filled CTA.
// The layer and builder text is the workbench's own disclosure (src/workbench/AttributionDialog.tsx LAYERS and BUILDERS,
// kept word for word; that file does not export them) and matches the README's "AI contributions and training" table.
// Keep the two in step if either changes.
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
const REPO = 'https://github.com/KnigguKniggu-droid/stem2connect-hackathon';

export function Close() {
  return <section className="st-close st-section" id="close" aria-labelledby="st-close-h">
    <div className="st-wrap">
      <header className="st-close-head">
        <p className="st-kicker">Disclosure</p>
        <h2 id="st-close-h">How the AI works</h2>
      </header>

      <div className="st-ai">
        <div className="st-ai-group">
          <h3 className="st-ai-cap">In the app</h3>
          <dl className="st-ai-list">{LAYERS.map((l) => <div key={l.name} className="st-ai-row">
            <dt><span className="st-ai-name">{l.name}</span><span className="st-ai-who">{l.who}</span></dt>
            <dd>{l.what}</dd>
          </div>)}</dl>
        </div>
        <div className="st-ai-group">
          <h3 className="st-ai-cap">Used to build it</h3>
          <dl className="st-ai-list">{BUILDERS.map((b) => <div key={b.name} className="st-ai-row">
            <dt><span className="st-ai-name">{b.name}</span></dt>
            <dd>{b.what}</dd>
          </div>)}</dl>
        </div>
      </div>

      <div className="st-colophon">
        <dl className="st-credits">
          <div><dt>Team</dt><dd>William Lu, frontend and the ablation route. Kartikeya, backend.</dd></div>
          <div><dt>Track</dt><dd>STEM2Connect AI Hackathon 2026, Scientific Research</dd></div>
          <div><dt>Source</dt><dd><a className="st-close-link" href={REPO} rel="noopener">GitHub repository</a></dd></div>
        </dl>
        <div className="st-close-go">
          <Link className="st-cta st-close-cta" href="/workbench">Open the workbench<span className="st-close-arrow" aria-hidden="true">→</span></Link>
        </div>
      </div>
    </div>
  </section>;
}
