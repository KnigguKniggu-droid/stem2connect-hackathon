'use client';

import { ArrowRight, LoaderCircle, Search } from 'lucide-react';
import type { Analysis } from './model';
import { DRAFT_CLAIM_LIMIT, pendingDraftClaims, type DraftReview } from './useDraftClaims';
import './draft-claims.css';

export function DraftClaimReview({ review, busy, onSelect, onSearch, onCancel, onOpen }: {
  review: DraftReview;
  busy?: { kind: string; claimId?: string };
  onSelect: (id: string) => void;
  onSearch: () => void;
  onCancel: () => void;
  onOpen: (id: string, number: number, text: string, analysis: Analysis) => void;
}) {
  const searching = busy?.kind === 'draft-search';
  const searchDisabled = Boolean(busy) || pendingDraftClaims(review).length === 0;
  return <section className="draft-review" aria-labelledby="draft-claim-review" aria-busy={searching || undefined}>
    <h3 id="draft-claim-review" tabIndex={-1}>Review draft claims</h3>
    {review.claims.length === 0 ? <p className="hint">No claims were identified. Add a specific, testable statement and review the draft again.</p> : <>
      <p className="hint">Select up to {DRAFT_CLAIM_LIMIT} claims for separate searches. {review.selected.length} selected.</p>
      <ol className="draft-claims">
        {review.claims.map((claim, index) => {
          const selected = review.selected.includes(claim.id);
          const outcome = review.outcomes.get(claim.id);
          const analyzed = outcome?.state === 'complete' ? outcome.analysis.stats.papers_analyzed : undefined;
          const current = searching && busy.claimId === claim.id;
          return <li className="draft-claim" key={claim.id}>
            <label className="draft-selection">
              <input type="checkbox" checked={selected} onChange={() => onSelect(claim.id)}
                disabled={Boolean(busy) || claim.issue !== null || (!selected && review.selected.length >= DRAFT_CLAIM_LIMIT)} />
              <span className="draft-claim-text">{claim.text}</span>
            </label>
            <div className="draft-claim-state">
              {claim.issue !== null && <p className="hint draft-warning">Needs revision. {claim.issue}</p>}
              {current && <p className="hint">Searching this claim…</p>}
              {!current && outcome?.state === 'failed' && <p className="hint draft-warning">Search failed. {outcome.message}</p>}
              {!current && outcome?.state === 'canceled' && <p className="hint">Search canceled.</p>}
              {outcome?.state === 'complete' && <>
                <p className="hint">{outcome.analysis.mode === 'mock' ? 'Illustrative result'
                  : analyzed == null ? 'Result ready · study count unknown'
                  : `Result ready · ${analyzed} ${analyzed === 1 ? 'study' : 'studies'} analyzed`}</p>
                <button type="button" className="btn btn-secondary" disabled={Boolean(busy)}
                  onClick={() => onOpen(claim.id, index + 1, claim.text, outcome.analysis)}>
                  Open evidence for claim {index + 1}<ArrowRight size={15} className="wb-go" aria-hidden="true" />
                </button>
              </>}
            </div>
          </li>;
        })}
      </ol>
      <div className="draft-review-actions">
        <button type="button" className="btn btn-primary btn-sweep" aria-disabled={searchDisabled || undefined}
          onClick={searchDisabled ? undefined : onSearch}>
          {searching ? <LoaderCircle size={16} className="spin" aria-hidden="true" /> : <Search size={16} aria-hidden="true" />}
          {searching ? 'Searching selected claims…' : 'Search selected claims'}
        </button>
        {searching && <button type="button" className="btn btn-quiet" onClick={onCancel}>Cancel claim searches</button>}
      </div>
    </>}
  </section>;
}
