// The deck: the 12 studies behind the three cached presets. Generated from backend/presets/*.json (facts only:
// titles, years, index, matrix stance counts, verified quote counts, our own figure redraws). Regenerate if presets change.
import data from './studies.json';

export type StanceCounts = { supports: number; refutes: number; limitation: number; context: number };
export type Study = {
  id: string; preset: 'long-context' | 'quantization' | 'maize-irrigation'; presetTitle: string;
  short: string; title: string; year: string; index: string; url: string;
  stances: StanceCounts; verifiedQuotes: number; figure: { src: string; caption: string } | null;
};
export const STUDIES = data as Study[];
export const PRESET_ORDER = ['long-context', 'quantization', 'maize-irrigation'] as const;
export const STANCE_MARK: Record<keyof StanceCounts, string> = { supports: '▲', refutes: '▼', limitation: '◆', context: '●' };
