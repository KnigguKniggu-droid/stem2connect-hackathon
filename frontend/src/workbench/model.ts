// William's workbench types and pure helpers. Contract types come from Codex's contracts.ts.
export * from '@/lib/contracts';
import type { Analysis, Evidence, Finding, Paper, PaperSetup, PaperSource, Risk, StarterCode } from '@/lib/contracts';
import { compileStarter, safeUrl } from '@/lib/contracts';

export const PRODUCT_NAME = 'STEM2Connect AI Hackathon';

export type Origin = 'preset' | 'live' | 'offline' | 'mock';
export type Stance = 'supports' | 'refutes' | 'limitation' | 'context' | 'mixed' | 'other';

export function hasMatchedQuote(item: Evidence): boolean {
  return item.verified === true && item.citation_summary == null && typeof item.quote === 'string' && Boolean(item.quote.trim());
}

export function citedSummary(item: Evidence): { text: string; url: string } | undefined {
  if (item.verified || item.quote !== '' || typeof item.citation_summary !== 'string' || !item.citation_summary.trim()) return;
  const page = item.page;
  if (page == null || !Number.isInteger(page) || page < 1 || item.locator !== `PDF page ${page}`) return;
  const url = typeof item.url === 'string' && item.url.startsWith('https://') ? safeUrl(item.url) : undefined;
  if (url && new URL(url).hash === `#page=${page}`) return { text: item.citation_summary, url };
}

export const STANCE_META: Record<Stance, { mark: string; label: string }> = {
  supports: { mark: '▲', label: 'Supports' },
  refutes: { mark: '▼', label: 'Refutes' },
  limitation: { mark: '◆', label: 'Limitation' },
  context: { mark: '●', label: 'Context' },
  mixed: { mark: '◐', label: 'Mixed' },
  other: { mark: '○', label: 'Other' },
};

export function stanceOf(value: string): Stance {
  const s = value.toUpperCase();
  if (s === 'SUPPORTS') return 'supports';
  if (s === 'REFUTES') return 'refutes';
  if (s === 'LIMITATION' || s === 'QUALIFIES' || s === 'NEGATIVE_RESULT') return 'limitation';
  if (s === 'CONTEXT') return 'context';
  return 'other';
}

export function combineStances(items: Evidence[]): Stance | undefined {
  if (!items.length) return undefined;
  const set = new Set(items.map((e) => stanceOf(e.stance)));
  if (set.has('supports') && set.has('refutes')) return 'mixed';
  for (const s of ['refutes', 'supports', 'limitation', 'context'] as Stance[]) if (set.has(s)) return s;
  return 'other';
}

export const STATUS_META: Record<string, { label: string; tone: string; mark: string }> = {
  CONTRADICTION: { label: 'Contradiction', tone: 'refute', mark: '▼▲' },
  CONFOUNDED: { label: 'Confounded', tone: 'limit', mark: '◆' },
  CONSENSUS: { label: 'Consensus', tone: 'support', mark: '▲▲' },
  SINGLE_STUDY: { label: 'Single study', tone: 'neutral', mark: '●' },
  UNTESTED: { label: 'Untested', tone: 'neutral', mark: '○' },
};
export const statusMeta = (status: string) => STATUS_META[status] ?? { label: status.replaceAll('_', ' ').toLowerCase(), tone: 'neutral', mark: '○' };

/** Short column label: the part before a colon when it is short ("KIVI", "RULER"), otherwise the first words. */
export function shortTitle(paper: Paper): string {
  const head = paper.title.split(':')[0].trim();
  const base = head.length <= 22 ? head : paper.title.split(/\s+/).slice(0, 3).join(' ') + '…';
  return paper.year ? `${base} ’${String(paper.year).slice(2)}` : base;
}

/** Papers that carry matrix evidence come first, ordered by how many findings they inform. */
export function matrixColumns(analysis: Analysis): Paper[] {
  const weight = new Map<string, number>();
  for (const row of analysis.synthesis_matrix) for (const e of row.evidence) weight.set(e.paper_id, (weight.get(e.paper_id) ?? 0) + 1);
  return [...analysis.papers].sort((a, b) => (weight.get(b.paper_id) ?? 0) - (weight.get(a.paper_id) ?? 0));
}

export const cellEvidence = (row: Finding, paperId: string) => row.evidence.filter((e) => e.paper_id === paperId);

export const SETUP_FIELDS: { key: keyof PaperSetup; label: string }[] = [
  { key: 'model', label: 'Model' },
  { key: 'dataset_or_workload', label: 'Data / workload' },
  { key: 'metric', label: 'Metric' },
  { key: 'precision', label: 'Precision' },
  { key: 'context_length', label: 'Context length' },
  { key: 'hardware', label: 'Hardware' },
];

export function methodRows(papers: Paper[]) {
  return SETUP_FIELDS.map(({ key, label }) => {
    const values = papers.map((p) => (p.setup?.[key] ?? '').toString().trim());
    const reported = values.filter(Boolean);
    const distinct = new Set(reported.map((v) => v.toLowerCase()));
    return { key, label, values, reported: reported.length, differs: distinct.size > 1 };
  }).filter((row) => row.reported > 0);
}

const SEVERITY_RANK: Record<string, number> = { HIGH: 0, MEDIUM: 1, LOW: 2 };
export function rankRisks(risks: Risk[]): Risk[] {
  return [...risks].sort((a, b) => (SEVERITY_RANK[a.severity] ?? 3) - (SEVERITY_RANK[b.severity] ?? 3)
    || (b.evidence?.length ?? 0) - (a.evidence?.length ?? 0));
}

/** Compile with Codex's compileStarter, then mark which output lines came from which control. */
export function compileWithMarks(code: StarterCode, selection: string[]) {
  const { source, missingMarker } = compileStarter(code, selection);
  const marks = new Map<number, string>();
  if (!missingMarker && selection.length) {
    const baseLines = code.base_code.split('\n');
    const start = baseLines.findIndex((l) => /# VERITASLAB_RISK_PATCHES/.test(l));
    if (start >= 0) {
      let cursor = start;
      for (const id of selection) {
        const patch = code.risk_patches[id]?.trimEnd();
        if (!patch) continue;
        for (let i = 0; i < patch.split('\n').length; i += 1) marks.set(cursor++, id);
      }
    }
  }
  return { source, missingMarker, marks };
}

export async function sha256(text: string): Promise<string> {
  const data = new TextEncoder().encode(text);
  const hash = await crypto.subtle.digest('SHA-256', data);
  return Array.from(new Uint8Array(hash)).map((b) => b.toString(16).padStart(2, '0')).join('');
}

const STOP = new Set('a an the of and or to in on for with without by at from is are be been being that this these those than then into across over under can could will would should may might does do did not no all any each every more most less least very while when where which who whom whose how what why it its as if per vs versus'.split(' '));
export function datasetQuery(text: string): string {
  const words = text.toLowerCase().replace(/[^a-z0-9\s-]/g, ' ').split(/\s+/).filter((w) => w.length > 2 && !STOP.has(w));
  return Array.from(new Set(words)).slice(0, 5).join(' ').slice(0, 120);
}

export type AblationRow = { label: string; value: number | string; unit?: string | null };
export type AblationVariant = { variant_id: string; label: string; risk_ids: string[]; results: AblationRow[]; notes: string[]; available: boolean };
export type AblationControl = {
  risk_id: string; title: string; control: string; available: boolean; headline: string;
  changed: { label: string; unit: string; baseline: number; variant: number; delta: number; ratio?: number }[];
  added: AblationRow[]; removed: AblationRow[];
  contrasts: { group: string; unit: string; items: { label: string; value: number | string }[]; ratio: number | null }[];
};
export type Ablation = { query_id: string; workload: string; selected_risk_ids: string[]; variants: AblationVariant[]; controls: AblationControl[]; notes: string[] };

export type DrawerTarget =
  | { kind: 'row'; row: number; paperId?: string }
  | { kind: 'paper'; paperId: string; field?: keyof PaperSetup }
  | { kind: 'risk'; riskId: string };

export function sameSourceDocument(left?: string, right?: string): boolean {
  return !!left && !!right && left.split('#', 1)[0] === right.split('#', 1)[0];
}

export function paperPageUrl(paper?: Paper): string | undefined {
  const article = safeUrl(paper?.url);
  const pdf = safeUrl(paper?.pdf_url);
  if (article && !sameSourceDocument(article, pdf) && !/(?:\.pdf|\/pdf)\/?$/i.test(new URL(article).pathname)) return article;
  const doi = typeof paper?.doi === 'string' ? paper.doi.trim() : '';
  if (doi && /^10\.\d{4,9}\/[a-z0-9][-a-z0-9._;()/:+]*$/i.test(doi)) return `https://doi.org/${doi}`;
}

export function quoteSourceUrl(item: Evidence, paper?: Paper): string | undefined {
  return safeUrl(item.url) ?? safeUrl(item.source_url) ?? safeUrl(paper?.pdf_url) ?? safeUrl(paper?.url);
}

/** Human label for where a paper's evidence came from. */
export function provenanceLabel(value: unknown): string | null {
  if (value === 'pdf') return 'Full-text PDF';
  if (value === 'jats' || value === 'xml') return 'PMC full-text XML';
  if (value === 'publisher_jats') return 'Publisher full-text XML';
  if (value === 'core_text') return 'CORE repository text';
  if (value === 'abstract') return 'Abstract only';
  if (value === 'metadata') return 'Metadata only';
  return null;
}

const INDEX_HOSTS = new Map([
  ['OpenAlex', ['openalex.org']],
  ['CORE', ['core.ac.uk', 'www.core.ac.uk']],
  ['Semantic Scholar', ['semanticscholar.org', 'www.semanticscholar.org']],
  ['NIH/PMC', ['pmc.ncbi.nlm.nih.gov']],
  ['arXiv', ['arxiv.org', 'www.arxiv.org']],
]);

export function indexRecordUrl(source: PaperSource): string | undefined {
  const hosts = INDEX_HOSTS.get(source.source);
  if (!hosts) return undefined;
  for (const candidate of [source.external_id, source.url]) {
    const url = safeUrl(candidate);
    if (url && hosts.includes(new URL(url).hostname)) return url;
  }
  return undefined;
}

export function formatValue(value: number | string): string {
  if (typeof value !== 'number') return value;
  return Number.isInteger(value) ? String(value) : value.toPrecision(3);
}
