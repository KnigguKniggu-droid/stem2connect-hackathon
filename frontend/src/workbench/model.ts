// William's workbench types and pure helpers. Contract types come from Codex's contracts.ts.
export * from '@/lib/contracts';
import type { Analysis, Evidence, Finding, Paper, PaperSetup, PaperSource, Risk, StarterCode, TableComputation, TableMeasurement } from '@/lib/contracts';
import { compileStarter, safeUrl } from '@/lib/contracts';
import publisherTables from '../../../shared/publisher-tables.json';

export const PRODUCT_NAME = 'STEM2Connect AI Hackathon';

export type Origin = 'preset' | 'live' | 'offline' | 'mock';
export type Stance = 'supports' | 'refutes' | 'limitation' | 'context' | 'mixed' | 'other';

const ARXIV_PIN = /^(?:[0-9]{2}(?:0[1-9]|1[0-2])\.[0-9]{4,5}|[a-z][a-z0-9-]*\/[0-9]{2}(?:0[1-9]|1[0-2])[0-9]{3})v[1-9][0-9]*$/;
const ARXIV_TABLE_ANCHOR = /^#(?:(?:S{1,3}x?|A)[1-9][0-9]*\.){0,8}T([1-9][0-9]*)$/;

function isCanonicalArxivPin(value: unknown): value is string {
  return typeof value === 'string' && value.length <= 64 && value === value.trim() && ARXIV_PIN.test(value);
}

function isPmcTable(source: URL, locator: string | null | undefined): boolean {
  return source.origin === 'https://pmc.ncbi.nlm.nih.gov' && /^\/articles\/PMC[1-9]\d+\/$/.test(source.pathname)
    && /^#[A-Za-z][A-Za-z0-9._-]{0,120}$/.test(source.hash) && !source.search
    && /\S › Table [1-9][0-9]*$/i.test(locator ?? '');
}

export function hasMatchedQuote(item: Evidence): boolean {
  return item.verified === true && item.table_computation == null && item.table_measurement == null && item.citation_summary == null
    && typeof item.quote === 'string' && Boolean(item.quote.trim());
}

export function citedSummary(item: Evidence): { text: string; url: string } | undefined {
  if (item.verified || item.table_computation != null || item.table_measurement != null || item.quote !== ''
    || typeof item.citation_summary !== 'string' || !item.citation_summary.trim()) return;
  const page = item.page;
  if (page == null || !Number.isInteger(page) || page < 1 || item.locator !== `PDF page ${page}`) return;
  const url = typeof item.url === 'string' && item.url.startsWith('https://') ? safeUrl(item.url) : undefined;
  if (url && new URL(url).hash === `#page=${page}`) return { text: item.citation_summary, url };
}

export function computedTable(item: Evidence): { computation: TableComputation; url: string } | undefined {
  const computation = item.table_computation;
  if (!computation || item.table_measurement != null || item.verified !== false || item.quote !== '' || item.citation_summary != null || item.page != null) return;
  const { hits, measurements, row_header, row_value, column_header, denominator_header } = computation;
  if (!Number.isSafeInteger(hits) || !Number.isSafeInteger(measurements) || hits < 0 || measurements < 1 || hits > measurements) return;
  if ([item.locator, row_header, row_value, column_header, denominator_header].some((value) => typeof value !== 'string' || !value.trim())) return;
  const url = typeof item.url === 'string' && item.url.startsWith('https://') ? safeUrl(item.url) : undefined;
  if (url && isPmcTable(new URL(url), item.locator)) return { computation, url };
}

function validTableSpread(value: unknown): boolean {
  return typeof value === 'string' && value === value.trim() && /^[0-9]{1,12}(?:\.[0-9]{1,12})?$/.test(value);
}

export function measuredTable(item: Evidence): { measurement: TableMeasurement; url: string } | undefined {
  const measurement = item.table_measurement;
  if (!measurement || item.table_computation != null || item.verified !== false || item.quote !== '' || item.citation_summary != null || item.page != null) return;
  const { value, unit, metric_header, row_header, row_value, column_header, arxiv_version, publisher_table, ci95_half_width, standard_deviation } = measurement;
  if ([item.locator, value, metric_header, row_header, row_value, column_header].some((field) => typeof field !== 'string' || !field.trim())) return;
  if (value !== value.trim() || !/^[+\-−]?[0-9]{1,12}(?:\.[0-9]{1,12})?$/.test(value)) return;
  if (publisher_table != null) {
    if (typeof publisher_table !== 'string' || !Object.prototype.hasOwnProperty.call(publisherTables, publisher_table) || arxiv_version != null) return;
    const table = publisherTables[publisher_table as keyof typeof publisherTables];
    if (!table.units.includes(unit) || item.url !== table.url || item.locator !== table.label || item.paper_id !== `doi:${table.doi}`) return;
    const hasStandardDeviation = 'standard_deviation' in table && table.standard_deviation;
    if (hasStandardDeviation ? !validTableSpread(standard_deviation) || ci95_half_width != null : standard_deviation != null) return;
    if (ci95_half_width != null && !validTableSpread(ci95_half_width)) return;
    return { measurement, url: table.url };
  }
  if (unit !== '%' || ci95_half_width != null || standard_deviation != null) return;
  const url = typeof item.url === 'string' ? safeUrl(item.url) : undefined;
  if (!url) return;
  const source = new URL(url);
  if (arxiv_version != null) {
    const anchor = ARXIV_TABLE_ANCHOR.exec(source.hash);
    const label = item.locator ?? '';
    const locator = /(?:^|\S › )Table ([1-9][0-9]*)$/i.exec(label);
    if (isCanonicalArxivPin(arxiv_version) && source.hash.length <= 121 && anchor && locator?.[1] === anchor[1]
      && label === label.trimEnd() && item.url === `https://arxiv.org/html/${arxiv_version}${source.hash}`) return { measurement, url };
    return;
  }
  if (isPmcTable(source, item.locator)) return { measurement, url };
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
  if (paper?.arxiv_version != null) {
    return isCanonicalArxivPin(paper.arxiv_version) ? `https://arxiv.org/abs/${paper.arxiv_version}` : undefined;
  }
  const article = safeUrl(paper?.url);
  const pdf = safeUrl(paper?.pdf_url);
  if (article && !sameSourceDocument(article, pdf) && !/(?:\.pdf|\/pdf)\/?$/i.test(new URL(article).pathname)) return article;
  const doi = typeof paper?.doi === 'string' ? paper.doi.trim() : '';
  if (doi && /^10\.\d{4,9}\/[a-z0-9][-a-z0-9._;()/:+]*$/i.test(doi)) return `https://doi.org/${doi}`;
}

export function quoteSourceUrl(item: Evidence, paper?: Paper): string | undefined {
  if (item.table_measurement != null) return measuredTable(item)?.url;
  if (item.table_computation != null) return computedTable(item)?.url;
  return safeUrl(item.url) ?? safeUrl(item.source_url) ?? safeUrl(paper?.pdf_url) ?? safeUrl(paper?.url);
}

/** Human label for where a paper's evidence came from. */
export function provenanceLabel(value: unknown): string | null {
  if (value === 'pdf') return 'Full-text PDF';
  if (value === 'jats' || value === 'xml') return 'PMC full-text XML';
  if (value === 'publisher_pdf') return 'Publisher full-text PDF';
  if (value === 'publisher_jats') return 'Publisher full-text XML';
  if (value === 'arxiv_html') return 'Versioned arXiv full-text HTML';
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
  ['OpenAIRE', ['explore.openaire.eu', 'api.openaire.eu']],
  ['Europe PMC', ['europepmc.org', 'www.europepmc.org', 'www.ebi.ac.uk']],
  ['DataCite', ['commons.datacite.org', 'api.datacite.org']],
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
