'use client';

import { Database, FileQuestion, FlaskConical, Table2 } from 'lucide-react';
import type { View } from './views';

// Phones: the step rail's own control as a bottom tab bar (same state, same handler, same disabled steps).
export type PhoneTab = View;
const TABS: { id: PhoneTab; label: string; Icon: typeof Table2 }[] = [
  { id: 'question', label: 'Ask', Icon: FileQuestion },
  { id: 'matrix', label: 'Evidence', Icon: Table2 },
  { id: 'plan', label: 'Plan', Icon: FlaskConical },
  { id: 'data', label: 'Data', Icon: Database },
];

export function PhoneNav({ tab, onTab, enabled }: { tab: PhoneTab; onTab: (t: PhoneTab, keyboard: boolean) => void; enabled: Record<PhoneTab, boolean> }) {
  return <nav className="phone-nav" aria-label="Workbench sections" data-element="glass">{TABS.map(({ id, label, Icon }) =>
    <button key={id} type="button" aria-current={tab === id ? 'page' : undefined} aria-controls={id === 'data' ? 'dataset-panel' : undefined}
      aria-disabled={!enabled[id] || undefined} aria-describedby={!enabled[id] ? 'wb-phone-why' : undefined}
      onClick={(event) => { if (enabled[id]) onTab(id, event.detail === 0); }}>
      <Icon size={20} aria-hidden="true" /><span>{label}</span>{!enabled[id] && <i className="dot-empty" aria-hidden="true" />}
    </button>)}
    <span id="wb-phone-why" className="sr-only">Opens after a search or a cached preset.</span>
  </nav>;
}
