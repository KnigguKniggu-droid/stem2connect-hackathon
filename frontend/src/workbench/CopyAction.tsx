'use client';

import { useEffect, useRef, useState, type MouseEvent } from 'react';
import { Check, Copy } from 'lucide-react';

function copyWithSelection(text: string, button: HTMLButtonElement): boolean {
  const field = document.createElement('textarea');
  field.value = text;
  field.readOnly = true;
  field.tabIndex = -1;
  field.className = 'copy-buffer';
  (button.closest('dialog') ?? document.body).append(field);
  try {
    field.focus({ preventScroll: true });
    field.select();
    field.setSelectionRange(0, text.length);
    return document.execCommand('copy');
  } catch {
    return false;
  } finally {
    field.remove();
    button.focus({ preventScroll: true });
  }
}

export function CopyAction({ text, label, fieldLabel, small = false }: {
  text: string;
  label: string;
  fieldLabel: string;
  small?: boolean;
}) {
  const [result, setResult] = useState<{ text: string; copied: boolean }>();
  const timer = useRef<number | undefined>(undefined);
  const selection = useRef<HTMLTextAreaElement>(null);
  const current = result?.text === text ? result : undefined;
  const manual = current?.copied === false;

  useEffect(() => () => window.clearTimeout(timer.current), []);
  useEffect(() => {
    const field = selection.current;
    if (!manual || !field) return;
    field.focus();
    field.setSelectionRange(0, field.value.length);
  }, [manual]);

  async function copy(event: MouseEvent<HTMLButtonElement>) {
    const button = event.currentTarget;
    window.clearTimeout(timer.current);
    let copied = false;
    try {
      if (navigator.clipboard?.writeText) {
        await navigator.clipboard.writeText(text);
        copied = true;
      }
    } catch {
      // Older WebViews and denied clipboard permissions can still allow a selection copy.
    }
    if (!copied && button.isConnected) copied = copyWithSelection(text, button);
    if (!button.isConnected) return;
    setResult({ text, copied });
    if (copied) timer.current = window.setTimeout(() => setResult(undefined), 1600);
  }

  const Icon = current?.copied ? Check : Copy;
  return <>
    <button type="button" className={`btn btn-quiet${small ? ' btn-s' : ''}${current?.copied ? ' is-done' : ''}`} onClick={copy}>
      <Icon size={small ? 13 : 15} aria-hidden="true" />{current?.copied ? 'Copied' : label}
    </button>
    <span className="sr-only" role="status">{current?.copied ? 'Copied to clipboard.' : ''}</span>
    {manual && <div className="copy-select">
      <p className="hint">Select and copy this text.</p>
      <textarea ref={selection} aria-label={fieldLabel} readOnly rows={3} spellCheck={false} value={text}
        onFocus={(event) => event.currentTarget.select()} />
    </div>}
  </>;
}
