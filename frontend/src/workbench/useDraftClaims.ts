'use client';

import { useEffect, useRef, useState } from 'react';
import { api, type Analysis } from './model';

export const DRAFT_CLAIM_LIMIT = 4;

type DraftClaim = { id: string; start: number; end: number; text: string; issue: string | null };
type DraftTarget = { source: string; domain: string };
type DraftOutcome = { state: 'complete'; analysis: Analysis } | { state: 'failed'; message: string } | { state: 'canceled' };
export type DraftReview = DraftTarget & { claims: DraftClaim[]; selected: string[]; outcomes: Map<string, DraftOutcome> };
type DraftBusy = { kind: 'draft-review' | 'draft-search'; started: number; claimId?: string };
type DraftOperation = DraftTarget & { controller: AbortController; kind: DraftBusy['kind']; claimId?: string };

function exactClaims(payload: unknown, source: string): DraftClaim[] {
  const response = payload as { offset_encoding?: unknown; claims?: unknown } | null;
  if (response?.offset_encoding !== 'unicode_code_points' || !Array.isArray(response.claims)) {
    throw new Error('The server returned an invalid claim review.');
  }
  const codePoints = Array.from(source);
  const seen = new Set<string>();
  let previousEnd = 0;
  return response.claims.map((value) => {
    const claim = value as DraftClaim | null;
    if (!claim || typeof claim.id !== 'string' || !claim.id || seen.has(claim.id)
      || !Number.isInteger(claim.start) || !Number.isInteger(claim.end) || claim.start < previousEnd
      || claim.end <= claim.start || claim.end > codePoints.length || typeof claim.text !== 'string'
      || (claim.issue !== null && typeof claim.issue !== 'string')
      || codePoints.slice(claim.start, claim.end).join('') !== claim.text) {
      throw new Error('The reviewed claims could not be matched to the original draft.');
    }
    seen.add(claim.id);
    previousEnd = claim.end;
    return claim;
  });
}

export function pendingDraftClaims(review: DraftReview) {
  return review.claims.filter((claim) => claim.issue === null && review.selected.includes(claim.id)
    && review.outcomes.get(claim.id)?.state !== 'complete');
}

export function useDraftClaims({ onStart, reachable, failed }: {
  onStart: () => void; reachable: () => void; failed: (error: unknown) => void;
}) {
  const [review, setReview] = useState<DraftReview>();
  const [busy, setBusy] = useState<DraftBusy>();
  const [notice, setNotice] = useState<DraftTarget & { message: string; warning: boolean }>();
  const operation = useRef<DraftOperation | undefined>(undefined);
  useEffect(() => () => { operation.current?.controller.abort(); }, []);

  function begin(target: DraftTarget, kind: DraftOperation['kind']) {
    const active = { ...target, kind, controller: new AbortController() };
    operation.current = active;
    onStart();
    setNotice(undefined);
    setBusy({ kind, started: Date.now() });
    return active;
  }

  function finish(active: DraftOperation) {
    if (operation.current !== active) return;
    operation.current = undefined;
    setBusy(undefined);
  }

  function saveOutcome(id: string, outcome: DraftOutcome) {
    setReview((current) => current && { ...current, outcomes: new Map(current.outcomes).set(id, outcome) });
  }

  async function intake(source: string, domain: string) {
    if (operation.current) return;
    const active = begin({ source, domain }, 'draft-review');
    try {
      const claims = exactClaims(await api<unknown>('/api/draft/claims', {
        method: 'POST', body: JSON.stringify({ draft: source }), signal: active.controller.signal,
      }), source);
      if (active.controller.signal.aborted) return;
      reachable();
      const selected = claims.filter((claim) => claim.issue === null).slice(0, DRAFT_CLAIM_LIMIT).map((claim) => claim.id);
      setReview({ source, domain, claims, selected, outcomes: new Map() });
    } catch (error) {
      if (active.controller.signal.aborted) return;
      failed(error);
      setNotice({ source, domain, warning: true, message: error instanceof Error ? `Draft review failed. ${error.message}` : 'Draft review failed.' });
    } finally {
      finish(active);
    }
  }

  function select(id: string) {
    if (operation.current) return;
    setReview((current) => {
      if (!current?.claims.some((claim) => claim.id === id && claim.issue === null)) return current;
      const selected = current.selected.includes(id) ? current.selected.filter((key) => key !== id)
        : current.selected.length < DRAFT_CLAIM_LIMIT ? [...current.selected, id] : current.selected;
      return { ...current, selected };
    });
  }

  async function search() {
    if (operation.current || !review) return;
    const queue = pendingDraftClaims(review);
    if (!queue.length) return;
    const { source, domain } = review;
    const active: DraftOperation = begin({ source, domain }, 'draft-search');
    try {
      for (const claim of queue) {
        if (active.controller.signal.aborted) break;
        active.claimId = claim.id;
        setBusy((current) => current && { ...current, claimId: claim.id });
        try {
          const analysis = await api<Analysis>('/api/analyze', {
            method: 'POST', body: JSON.stringify({ hypothesis: claim.text, domain }), signal: active.controller.signal,
          });
          if (active.controller.signal.aborted) break;
          if (analysis?.hypothesis !== claim.text || typeof analysis.query_id !== 'string' || !analysis.query_id.trim()) {
            throw new Error('The server returned a result that could not be matched to this claim.');
          }
          reachable();
          saveOutcome(claim.id, { state: 'complete', analysis });
        } catch (error) {
          if (active.controller.signal.aborted) break;
          failed(error);
          saveOutcome(claim.id, { state: 'failed', message: error instanceof Error ? error.message : 'Search failed.' });
        }
      }
    } finally {
      finish(active);
    }
  }

  function replaceAnalysis(id: string, analysis: Analysis) {
    setReview((current) => {
      const previous = current?.outcomes.get(id);
      if (!current || previous?.state !== 'complete' || previous.analysis.query_id !== analysis.query_id) return current;
      return { ...current, outcomes: new Map(current.outcomes).set(id, { state: 'complete', analysis }) };
    });
  }

  function cancel() {
    const active = operation.current;
    if (!active) return;
    active.controller.abort();
    finish(active);
    if (active.claimId) saveOutcome(active.claimId, { state: 'canceled' });
    const message = active.kind === 'draft-review' ? 'Draft review canceled.' : 'Claim searches canceled. Completed results are still available.';
    setNotice({ source: active.source, domain: active.domain, message, warning: false });
  }

  return { review, busy, notice, intake, select, search, replaceAnalysis, cancel };
}
