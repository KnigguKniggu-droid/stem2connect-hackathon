'use client';

import { useEffect, useRef } from 'react';
import { X } from 'lucide-react';

// Single-key shortcuts with a help sheet and an off switch, ported from William's own earlier work
// (controls.js `shortcuts`, MIT) to a React hook: one keydown listener that ignores typing targets, modifier keys, IME
// composition and key repeats, and fires nothing behind an open modal ('?' closes this sheet). The sheet is written
// from the same table the handler reads, so it can't list a key that doesn't work. The off switch (WCAG 2.1.4) turns
// the single keys off and is remembered; the "Keyboard shortcuts" button in the top bar still opens the sheet.

export type Shortcut = { key: string; label: string; run: (event: KeyboardEvent) => void };
const TYPING = 'input, textarea, select, [contenteditable]:not([contenteditable="false"])';
const STORE = 'wb:shortcuts';

export function readShortcutsOn() {
  try { return window.localStorage.getItem(STORE) !== 'off'; } catch { return true; }
}
export function writeShortcutsOn(on: boolean) {
  try { window.localStorage.setItem(STORE, on ? 'on' : 'off'); } catch { /* private mode: the choice lasts this visit */ }
}

export function useShortcuts({ keys, on, sheet, onHelp }: {
  keys: Shortcut[]; on: boolean; sheet: React.RefObject<HTMLDialogElement | null>; onHelp: (open: boolean) => void;
}) {
  const latest = useRef({ keys, on, onHelp });
  latest.current = { keys, on, onHelp };
  useEffect(() => {
    const handle = (event: KeyboardEvent) => {
      if (event.defaultPrevented || event.isComposing || event.keyCode === 229) return;
      if (event.ctrlKey || event.metaKey || event.altKey) return;
      const target = event.target instanceof Element ? event.target : null;
      if (target && (target.closest(TYPING) || (target as HTMLElement).isContentEditable)) return;
      const { keys: table, on: enabled, onHelp: help } = latest.current;
      const modal = document.querySelector('dialog[open]');
      if (modal) {
        if (modal === sheet.current && event.key === '?' && enabled) { event.preventDefault(); help(false); }
        return;
      }
      if (!enabled || event.repeat) return;
      if (event.key === '?') { event.preventDefault(); help(true); return; }
      const hit = table.find((k) => k.key === event.key);
      if (hit) { event.preventDefault(); hit.run(event); }
    };
    document.addEventListener('keydown', handle);
    return () => document.removeEventListener('keydown', handle);
  }, [sheet]);
}

export function KeysSheet({ sheet, keys, on, onToggle, onClose }: {
  sheet: React.RefObject<HTMLDialogElement | null>; keys: Shortcut[]; on: boolean; onToggle: () => void; onClose: () => void;
}) {
  const opener = useRef<Element | null>(null);
  useEffect(() => {
    const d = sheet.current;
    opener.current = document.activeElement;
    if (d && !d.open) d.showModal();
  }, [sheet]);
  const dismiss = () => {
    sheet.current?.close();
    const back = opener.current;
    if (back instanceof HTMLElement && back.isConnected && back.getClientRects().length) back.focus({ preventScroll: true });
    onClose();
  };
  return <dialog ref={sheet} className="keys-sheet" aria-labelledby="keys-title" data-element="keys-sheet"
    onCancel={(e) => { e.preventDefault(); dismiss(); }} onClick={(e) => { if (e.target === e.currentTarget) dismiss(); }}>
    <div className="keys-frame">
      <header className="keys-head">
        <h2 id="keys-title">Keyboard shortcuts</h2>
        <button type="button" className="btn btn-icon" aria-label="Close" onClick={dismiss}><X size={18} /></button>
      </header>
      <dl className="keys-list">
        {keys.map((k) => <div key={k.key}><dt><kbd>{k.key}</kbd></dt><dd>{k.label}</dd></div>)}
        <div><dt><kbd>?</kbd></dt><dd>This list</dd></div>
        <div><dt><kbd>Esc</kbd></dt><dd>Close a drawer or this list</dd></div>
      </dl>
      <p className="hint">Single keys work when the cursor is not in a text field.</p>
      <button type="button" className="keys-switch" aria-pressed={on} onClick={onToggle}>
        <span className="keys-switch-track" aria-hidden="true" /><span>Single-key shortcuts<span aria-hidden="true">: {on ? 'on' : 'off'}</span></span>
      </button>
    </div>
  </dialog>;
}
