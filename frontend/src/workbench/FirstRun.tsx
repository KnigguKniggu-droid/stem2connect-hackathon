'use client';

import { ArrowRight, LoaderCircle } from 'lucide-react';
import type { Preset } from './model';
import { PRESET_FACTS } from './Workbench';

// The three cached presets, shown once, on the Ask view under the question box: the shortest path to a result.
// Outlined selectable cards, never a second filled
// action ("Search for evidence" is the filled one). Counts are read from the bundled preset files, so maize shows no
// code controls. The open preset keeps an accent margin rule and aria-pressed.
export function PresetCards({ presets, activePreset, busy, onPreset }: {
  presets: Preset[]; activePreset?: string; busy?: { kind: string }; onPreset: (p: Preset) => void;
}) {
  return <div className="fr-presets">
    <h3 className="fr-title">Or start from a cached preset <span className="tag tag-cache">instant · no LLM call</span></h3>
    <ul className="fr-list">{presets.map((preset) => {
      const facts = PRESET_FACTS[preset.id];
      const open = activePreset === preset.id;
      return <li key={preset.id}>
        <button type="button" className="fr-preset" aria-pressed={open} disabled={Boolean(busy)} onClick={() => onPreset(preset)}>
          <span className="fr-preset-title">{preset.title}</span>
          <span className="fr-preset-claim">{preset.hypothesis}</span>
          {facts && <span className="fr-preset-meta num">
            {`${facts.papers} studies · ${facts.findings} findings · ${facts.risks} risks`}{facts.controls > 0 ? ` · ${facts.controls} code controls` : ''}
          </span>}
          {open && busy?.kind === 'preset'
            ? <LoaderCircle className="fr-go spin" size={18} aria-label="Loading" />
            : <ArrowRight className="fr-go wb-go" size={18} aria-hidden="true" />}
        </button>
      </li>;
    })}</ul>
  </div>;
}
