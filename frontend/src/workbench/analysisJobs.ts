import { api, ApiError, type Analysis } from '@/lib/contracts';

const JOB_ID = /^[a-f0-9]{32}$/;
const CANCEL_KEY = 'wb:cancel-job';
const POLL_MS = 1250;
const REQUEST_TIMEOUT_MS = 7500;

export const JOB_STAGE_LABELS = {
  queued: 'Waiting for the server',
  query_expansion: 'Planning the search',
  literature_search: 'Finding papers',
  paper_review: 'Reviewing papers',
  cross_paper_synthesis: 'Assembling evidence',
  saving: 'Saving results',
} as const;

type JobStage = keyof typeof JOB_STAGE_LABELS;
const JOB_STATUSES = ['queued', 'running', 'completed', 'failed', 'canceled', 'timed_out'] as const;
type JobStatus = (typeof JOB_STATUSES)[number];
type JobSnapshot = { job_id: string; status: JobStatus; stage: JobStage; elapsed_seconds: number };
export type AnalysisInput = { hypothesis: string; domain: string };
export type JobProgress = {
  stage?: JobStage;
  elapsedSeconds?: number;
  activity?: 'starting' | 'reconnecting' | 'canceling' | 'cancel-pending' | 'opening';
};

const ACTIVITY_LABELS: Record<NonNullable<JobProgress['activity']>, string> = {
  starting: 'Starting search…',
  reconnecting: 'Reconnecting to search…',
  canceling: 'Canceling search…',
  'cancel-pending': 'Cancel requested. Reconnecting…',
  opening: 'Opening results…',
};

export function jobProgressLabel(progress: JobProgress): string {
  if (progress.activity) return ACTIVITY_LABELS[progress.activity];
  return progress.stage ? JOB_STAGE_LABELS[progress.stage] : ACTIVITY_LABELS.starting;
}

export function validJobId(value: unknown): value is string {
  return typeof value === 'string' && JOB_ID.test(value);
}

export function newJobId(): string {
  return Array.from(crypto.getRandomValues(new Uint8Array(16)), (value) => value.toString(16).padStart(2, '0')).join('');
}

export function currentJobId(): string | undefined {
  const value = new URLSearchParams(window.location.search).get('job');
  return validJobId(value) ? value : undefined;
}

export function replaceJobId(value?: string): void {
  const url = new URL(window.location.href);
  if (value) url.searchParams.set('job', value);
  else url.searchParams.delete('job');
  if (url.href !== window.location.href) window.history.replaceState(window.history.state, '', url);
}

export function cancelIntent(id: string): boolean {
  try { return window.sessionStorage.getItem(CANCEL_KEY) === id; } catch { return false; }
}

export function storeCancelIntent(id: string, requested: boolean): void {
  try {
    if (requested) window.sessionStorage.setItem(CANCEL_KEY, id);
    else if (cancelIntent(id)) window.sessionStorage.removeItem(CANCEL_KEY);
  } catch { /* Cancellation continues on the current page if storage is blocked. */ }
}

function readSnapshot(value: unknown, id: string): JobSnapshot {
  if (!value || typeof value !== 'object') throw new Error('The server returned an invalid search status.');
  const { job_id, status, stage, elapsed_seconds } = value as Partial<JobSnapshot>;
  if (job_id !== id || !status || !JOB_STATUSES.includes(status) || !stage
    || !Object.prototype.hasOwnProperty.call(JOB_STAGE_LABELS, stage)
    || typeof elapsed_seconds !== 'number' || !Number.isFinite(elapsed_seconds) || elapsed_seconds < 0) {
    throw new Error('The server returned an invalid search status.');
  }
  return { job_id, status, stage, elapsed_seconds };
}

async function jobRequest<T>(url: string, signal: AbortSignal, method = 'GET', input?: AnalysisInput, interrupt?: AbortSignal): Promise<T> {
  const request = new AbortController();
  const abort = () => request.abort();
  signal.throwIfAborted();
  interrupt?.throwIfAborted();
  signal.addEventListener('abort', abort, { once: true });
  interrupt?.addEventListener('abort', abort, { once: true });
  const timer = window.setTimeout(abort, REQUEST_TIMEOUT_MS);
  try {
    return await api<T>(url, { method, cache: 'no-store', referrerPolicy: 'no-referrer', signal: request.signal,
      body: input ? JSON.stringify(input) : undefined });
  } finally {
    window.clearTimeout(timer);
    signal.removeEventListener('abort', abort);
    interrupt?.removeEventListener('abort', abort);
  }
}

function pollDelay(ms: number, signal: AbortSignal, interrupt?: AbortSignal): Promise<void> {
  signal.throwIfAborted();
  if (interrupt?.aborted) return Promise.resolve();
  return new Promise((resolve) => {
    const finish = () => {
      signal.removeEventListener('abort', finish);
      interrupt?.removeEventListener('abort', finish);
      window.clearTimeout(timer);
      resolve();
    };
    const timer = window.setTimeout(finish, ms);
    signal.addEventListener('abort', finish, { once: true });
    interrupt?.addEventListener('abort', finish, { once: true });
  });
}

type JobOutcome =
  | { state: 'completed'; result: Analysis }
  | { state: 'canceled' | 'failed' | 'timed_out' | 'expired' | 'legacy' };

export async function observeAnalysisJob(id: string, { input, signal, cancelSignal, onProgress, onReachable, onDisconnect }: {
  input?: AnalysisInput; signal: AbortSignal; cancelSignal: AbortSignal;
  onProgress: (progress: JobProgress) => void;
  onReachable: () => void; onDisconnect: (error: unknown) => void;
}): Promise<JobOutcome> {
  const path = `/api/analysis-jobs/${id}`;
  let snapshot: JobSnapshot | undefined;
  let starting = Boolean(input);
  let retriedStart = false;
  let missingOnce = false;
  let retryDelay = POLL_MS;

  while (true) {
    signal.throwIfAborted();
    const canceling = cancelSignal.aborted;
    const interrupt = canceling ? undefined : cancelSignal;
    try {
      if (snapshot?.status !== 'completed') {
        const method = canceling ? 'DELETE' : starting ? 'PUT' : 'GET';
        snapshot = readSnapshot(await jobRequest<unknown>(path, signal, method, method === 'PUT' ? input : undefined, interrupt), id);
        starting = false;
        onReachable();
      }

      const progress = { stage: snapshot.stage, elapsedSeconds: snapshot.elapsed_seconds };
      if (snapshot.status === 'completed') {
        onProgress({ ...progress, activity: 'opening' });
        const result = await jobRequest<Analysis>(`${path}/result`, signal);
        if (result?.query_id !== id || typeof result.hypothesis !== 'string' || (input && result.hypothesis !== input.hypothesis)) {
          throw new Error('The result belongs to a different search.');
        }
        onReachable();
        return { state: 'completed', result };
      }
      if (snapshot.status === 'canceled' || snapshot.status === 'failed' || snapshot.status === 'timed_out') {
        return { state: snapshot.status };
      }
      onProgress({ ...progress, activity: cancelSignal.aborted ? 'canceling' : undefined });
      retryDelay = POLL_MS;
    } catch (error) {
      signal.throwIfAborted();
      if (!canceling && cancelSignal.aborted && snapshot?.status !== 'completed') continue;
      const status = error instanceof ApiError ? error.status : undefined;
      if (starting && !retriedStart && !canceling && (status === 404 || status === 405)) return { state: 'legacy' };
      if (status === 404) {
        // A page may reload while the initial PUT is still reaching the server.
        if (snapshot || missingOnce || (starting && !canceling)) return { state: 'expired' };
        missingOnce = true;
      } else {
        const retryable = error instanceof TypeError || (error instanceof Error && error.name === 'AbortError')
          || status === 408 || (status === 429 && (!starting || canceling)) || (status !== undefined && status >= 500);
        if (!retryable) throw error;
        retriedStart ||= starting;
        onDisconnect(error);
        onProgress({ stage: snapshot?.stage, elapsedSeconds: snapshot?.elapsed_seconds, activity: cancelSignal.aborted ? 'cancel-pending' : 'reconnecting' });
      }
      await pollDelay(retryDelay, signal, interrupt);
      retryDelay = Math.min(retryDelay * 2, 5000);
      continue;
    }
    await pollDelay(POLL_MS, signal, interrupt);
  }
}
