'use client';

import { CircleDot, Database, Diamond, LoaderCircle, PencilLine } from 'lucide-react';
import type { Origin } from './model';

// The claim under test, under the top bar on every view but Ask: where it came from (a cached preset, a live search,
// the offline copy, a sample), the claim itself, and "Change question". It shows from the first loading frame (the
// preset's own claim, or the text just submitted), so its height is there before the result is.
export type Claim = { title?: string; hypothesis: string; origin?: Origin; pending?: 'preset' | 'live'; analyzed?: number };

const ORIGIN: Record<Origin, { label: string; tone: string; Icon: typeof Database }> = {
  preset: { label: 'Cached preset', tone: 'ok', Icon: Database },
  live: { label: 'Live analysis', tone: 'ok', Icon: CircleDot },
  offline: { label: 'Offline copy of a cached preset', tone: 'warn', Icon: Diamond },
  mock: { label: 'Illustrative sample', tone: 'warn', Icon: Diamond },
};

export function ClaimBar({ claim, changeLabel = 'Change question', onChange }: { claim: Claim; changeLabel?: string; onChange: () => void }) {
  // A live search that analysed no study says so in the warning tone (candidates found is not analysis done).
  const origin = claim.pending ? undefined
    : claim.origin === 'live' && claim.analyzed === 0 ? { label: 'Live search · no studies analysed', tone: 'warn', Icon: Diamond }
    : claim.origin === 'live' && claim.analyzed == null ? { label: 'Live search · study count unknown', tone: 'warn', Icon: Diamond }
    : claim.origin ? ORIGIN[claim.origin] : undefined;
  return <div className="claimbar" data-element="claim-bar">
    <div className="claimbar-in">
      {claim.pending
        ? <span className="origin tone-busy"><LoaderCircle size={14} className="spin" aria-hidden="true" />{claim.pending === 'live' ? 'Live search' : 'Cached preset'}</span>
        : origin && <span className={`origin tone-${origin.tone}`}><origin.Icon size={14} aria-hidden="true" />{origin.label}</span>}
      <p className="claim" title={claim.hypothesis}>
        <span className="sr-only">Claim under test: </span>
        {claim.title && <strong>{claim.title}</strong>}
        <span className="claim-text">{claim.hypothesis}</span>
      </p>
      <button type="button" className="wb-link claim-change" onClick={onChange}><PencilLine size={15} aria-hidden="true" />{changeLabel}</button>
    </div>
  </div>;
}
