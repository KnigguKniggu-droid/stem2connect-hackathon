import bundledPresets from '../../../shared/presets.json';
import plotAuditPolicy from '../../../shared/plot-audit.json';

export type SourceState = 'ok' | 'no_results' | 'partial' | 'unavailable' | 'auth_required' | 'rate_limited' | 'deferred' | 'cached' | 'catalog';
export type SourceQueryReport = { query: string; state: SourceState; count: number; detail?: string | null };
export type SourceReport = { source: string; state: SourceState; detail?: string; queries?: SourceQueryReport[] };
export type PlotAudit = { predicted_class: string; confidence: number; is_anomalous: boolean };
export type Figure = { figure_id: string; image_url: string; caption: string; page?: number | null; locator?: string | null; tm_audit?: PlotAudit | null };
export type PaperSetup = {
  hardware?: string | null;
  precision?: string | null;
  dataset_or_workload?: string | null;
  model?: string | null;
  metric?: string | null;
  context_length?: string | null;
};
export type PaperFinding = {
  kind: 'CLAIM' | 'SETUP' | 'LIMITATION' | 'NEGATIVE_RESULT';
  summary: string;
  evidence: Evidence;
};
export type PaperSource = {
  source: string;
  external_id?: string | null;
  url?: string | null;
  pdf_url?: string | null;
  license?: string | null;
  institutions?: string[];
  repositories?: { id: string; name: string }[];
  venue?: string | null;
  citation_count?: number | null;
};
export type Paper = {
  paper_id: string;
  doi?: string | null;
  arxiv_version?: string | null;
  title: string;
  sources: string[];
  source_provenance?: PaperSource[];
  year?: number | null;
  url?: string | null;
  source_url?: string | null;
  pdf_url?: string | null;
  provenance?: string | Record<string, unknown> | null;
  setup: PaperSetup;
  setup_evidence?: Partial<Record<keyof PaperSetup, Evidence>>;
  findings?: PaperFinding[];
  figures: Figure[];
  evidence?: Evidence[];
};
export type TableComputation = {
  hits: number;
  measurements: number;
  row_header: string;
  row_value: string;
  column_header: string;
  denominator_header: string;
};
export type TableMeasurement = {
  value: string;
  unit: '%' | 'm/s' | '°' | 'ppm' | 'm³/m³';
  metric_header: string;
  row_header: string;
  row_value: string;
  column_header: string;
  arxiv_version?: string | null;
  publisher_table?: string | null;
  ci95_half_width?: string | null;
  standard_deviation?: string | null;
};
export type Evidence = {
  paper_id: string;
  source_badge: string;
  stance: 'SUPPORTS' | 'REFUTES' | 'QUALIFIES' | string;
  quote: string;
  citation_summary?: string | null;
  table_computation?: TableComputation | null;
  table_measurement?: TableMeasurement | null;
  page?: number | null;
  verified: boolean;
  url?: string | null;
  source_url?: string | null;
  locator?: string | null;
  provenance?: string | Record<string, unknown> | null;
  figure_id?: string | null;
};
export type Finding = {
  dimension: string;
  status: 'CONTRADICTION' | 'CONFOUNDED' | 'CONSENSUS' | string;
  consensus_summary: string;
  confounding_factor?: string | null;
  visual_audit_note?: string | null;
  evidence: Evidence[];
};
export type Risk = {
  risk_id: string;
  severity: 'HIGH' | 'MEDIUM' | 'LOW' | string;
  title: string;
  description: string;
  mitigation: string;
  evidence?: Evidence[];
  control?: string | null;
  enabled_by_default: boolean;
};
export type StarterCode = {
  language: string;
  filename: string;
  base_code: string;
  risk_patches: Record<string, string>;
  benchmark_profile?: 'quantization' | 'long-context' | 'generic' | null;
};
export type Analysis = {
  query_id: string;
  hypothesis: string;
  domain: string;
  mode?: string;
  warnings?: string[];
  source_reports?: SourceReport[];
  stats: {
    papers_analyzed?: number;
    paper_candidates?: number;
    institutes_queried: string[];
    contradictions_found: number;
    figures_audited: number;
    anomalous_figures_flagged: number;
    stage_seconds?: Partial<Record<'total' | 'query_expansion' | 'literature_search' | 'paper_review' | 'cross_paper_synthesis', number>>;
  };
  papers: Paper[];
  synthesis_matrix: Finding[];
  premortem_risks: Risk[];
  starter_code: StarterCode;
};
export type Preset = { id: string; title: string; hypothesis: string; description: string };
export type Dataset = { provider: string; title: string; url: string; description: string };
export type DatasetResponse = { datasets: Dataset[]; sources: SourceReport[] };
export type Benchmark = { results: { label: string; value: number | string; unit?: string | null }[]; notes: string[] };

export const API_BASE = (process.env.NEXT_PUBLIC_API_BASE_URL || '').replace(/\/+$/, '');
export const PLOT_FLAG_THRESHOLD = plotAuditPolicy.flag_threshold;
export const PLOT_CLEAN_CLASS = plotAuditPolicy.clean_class;
export const INSTITUTES = ['arXiv', 'OpenAlex', 'Semantic Scholar', 'CORE', 'NIH/PMC', 'OpenAIRE', 'Europe PMC', 'DataCite'];
export const FALLBACK_PRESETS: Preset[] = bundledPresets;

/** A failed API response. The message is the server's detail (or "API returned <status>"); status is kept for callers
 *  that report server readiness, so a JSON error body never hides a 502. */
export class ApiError extends Error {
  readonly status: number;
  constructor(message: string, status: number) { super(message); this.name = 'ApiError'; this.status = status; }
}

export async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers: { ...init?.headers, ...(init?.body ? { 'Content-Type': 'application/json' } : {}) },
  });
  if (!response.ok) {
    let detail = '';
    try {
      const payload = await response.json();
      if (typeof payload.detail === 'string') detail = payload.detail;
    } catch { /* HTTP status still describes the failure. */ }
    throw new ApiError(detail || `API returned ${response.status}`, response.status);
  }
  return response.json() as Promise<T>;
}

export function safeUrl(value?: string | null, base = API_BASE): string | undefined {
  if (!value) return undefined;
  try {
    const url = new URL(value, base || (typeof window === 'undefined' ? 'http://localhost:3000' : window.location.origin));
    return ['https:', 'http:'].includes(url.protocol) && !url.username && !url.password ? url.href : undefined;
  } catch { return undefined; }
}

export function findingTone(status: string) {
  if (status === 'CONTRADICTION') return { label: 'Contradiction', tone: 'red' };
  if (status === 'CONFOUNDED') return { label: 'Confounded', tone: 'amber' };
  if (status === 'CONSENSUS') return { label: 'Consensus', tone: 'green' };
  if (status === 'SINGLE_STUDY') return { label: 'Single study', tone: 'neutral' };
  if (status === 'UNTESTED') return { label: 'Untested', tone: 'neutral' };
  return { label: status.replaceAll('_', ' ').toLowerCase(), tone: 'neutral' };
}

export const SOURCE_LABELS: Record<SourceState, string> = {
  ok: 'Available', no_results: 'No matches', partial: 'Partial results',
  unavailable: 'Unavailable', auth_required: 'Key required', rate_limited: 'Rate limited',
  deferred: 'Not sent', cached: 'Cached', catalog: 'Catalog link',
};

const PATCH_MARKER = /^([\t ]*)# VERITASLAB_RISK_PATCHES[\t ]*$/m;
export function compileStarter(code: StarterCode, selection: string[], base = code.base_code) {
  const patches = selection.map((id) => code.risk_patches[id]?.trimEnd()).filter(Boolean);
  if (!PATCH_MARKER.test(base)) return { source: base, missingMarker: patches.length > 0 };
  return { source: base.replace(PATCH_MARKER, (_marker, indent: string) =>
    patches.map((patch) => patch.split('\n').map((line) => line.trim() ? `${indent}${line}` : '').join('\n')).join('\n'),
  ), missingMarker: false };
}
