import type { PlotAudit } from '@/lib/contracts';
import { preparePixels, type PlotReply } from './plotInference';

type Pending = { url: string; resolve: (value: PlotAudit) => void; reject: (error: Error) => void };

let worker: Worker | undefined;
let workerUnavailable = false;
let nextId = 0;
const pending = new Map<number, Pending>();

function getWorker() {
  if (workerUnavailable || typeof Worker === 'undefined') return;
  if (worker) return worker;
  try {
    const instance = new Worker(new URL('./plotAuditor.worker.ts', import.meta.url), { type: 'module' });
    instance.onmessage = async (event: MessageEvent<PlotReply>) => {
      const reply = event.data;
      const job = pending.get(reply.id);
      if (!job) return;
      if ('layout' in reply) {
        try {
          const pixels = await preparePixels(job.url, reply.layout);
          if (pending.has(reply.id)) instance.postMessage({ id: reply.id, pixels }, [pixels.data.buffer]);
        } catch (error) {
          pending.delete(reply.id);
          job.reject(error instanceof Error ? error : new Error('Figure could not be prepared for the classifier.'));
        }
        return;
      }
      pending.delete(reply.id);
      if ('result' in reply) job.resolve(reply.result);
      else job.reject(new Error(reply.error));
    };
    instance.onerror = () => {
      instance.terminate();
      worker = undefined;
      workerUnavailable = true;
      for (const job of pending.values()) job.reject(new Error('The plot classifier worker could not run.'));
      pending.clear();
    };
    worker = instance;
  } catch { workerUnavailable = true; }
  return worker;
}

export async function auditPlot(url: string): Promise<PlotAudit> {
  const instance = getWorker();
  if (!instance) {
    const { inferPlot, plotLayout } = await import('./plotInference');
    return inferPlot(await preparePixels(url, await plotLayout()));
  }

  const id = ++nextId;
  return new Promise((resolve, reject) => {
    pending.set(id, { url, resolve, reject });
    try { instance.postMessage({ id }); }
    catch (error) { pending.delete(id); reject(error); }
  });
}
