// The tour's content, derived from the cached long-context preset with the workbench's own helpers, so every value
// on the story page is the value the workbench shows for /workbench?preset=long-context. UI labels are the
// workbench's own strings (QuestionPanel, CenterPanel, EvidenceDrawer, PlanPanel); captions follow design/STORY.md.
import longContext from '../../../../backend/presets/long-context.json';
// The workbench at 1440 × 900 on /workbench?preset=long-context (Chrome, 1.5×), the frame the hero hands over to:
// step 1 opens on it, then the camera goes into its Live search form. Re-shoot after the workbench layout changes.
import bench from './bench-long-context.webp';
import {
  cellEvidence, combineStances, compileWithMarks, matrixColumns, rankRisks, sha256, shortTitle, stanceOf,
  STANCE_META, statusMeta, provenanceLabel, type Analysis,
} from '@/workbench/model';

const A = longContext as unknown as Analysis;

// PlanPanel's severity labels (not exported there)
const SEVERITY: Record<string, { label: string; mark: string; key: string }> = {
  HIGH: { label: 'High risk', mark: '!!!', key: 'high' },
  MEDIUM: { label: 'Medium risk', mark: '!!', key: 'medium' },
  LOW: { label: 'Low risk', mark: '!', key: 'low' },
};
const plural = (n: number, word: string) => `${n} ${word}${n === 1 ? '' : 's'}`;

export type TourState = { type: string; copy: string; name: string; get: string; [key: string]: unknown };

// the workbench pane each step happens in (the panes' own headings), so the rail reads as a map of the page
const Q = 'Your research question', E = 'Evidence matrix', P = 'Experiment plan';
/** The seven steps: the pane, a short name for the rail, what you do (ink), what you get (grey). Copy is from the facts
 *  list in design/STORY.md (inputs, the five indices, the quote check, controls); the faces use the workbench's labels. */
export const STEPS = [
  { pane: Q, name: 'Claim', do: 'State a question, a hypothesis or a draft abstract.', get: 'This preset tests a hypothesis about tasks at 128K tokens.' },
  { pane: Q, name: 'Search', do: 'Search for evidence.', get: 'It asks five indices for support and for challenge.' },
  { pane: E, name: 'Matrix', do: 'Read the findings against the studies.', get: 'Each cell says whether a study supports, refutes, limits or gives context.' },
  { pane: E, name: 'Quote', do: 'Open a cell.', get: 'Its quote is text-matched against the source at its locator: a PDF page or a PMC section.' },
  { pane: P, name: 'Risks', do: 'Switch on a ranked risk.', get: 'That turns on its synthetic control.' },
  { pane: P, name: 'Starter', do: 'Read the starter.', get: 'Each control adds its lines to one runnable Python script, marked +.' },
  { pane: P, name: 'Run', do: 'Download .py and run it.', get: 'Each line it prints is one JSON measurement.' },
] as const;
const step = (i: number) => ({ pane: STEPS[i].pane, name: STEPS[i].name, copy: STEPS[i].do, get: STEPS[i].get });

function matrix() {
  const columns = matrixColumns(A);
  const rows = A.synthesis_matrix.map((finding) => {
    const status = statusMeta(finding.status);
    return {
      status: status.label, mark: status.mark, tone: status.tone, dimension: finding.dimension,
      cells: columns.map((paper) => {
        const items = cellEvidence(finding, paper.paper_id);
        const stance = combineStances(items);
        if (!stance) return null;
        return { stance, mark: STANCE_META[stance].mark, label: STANCE_META[stance].label, verified: items.some((e) => e.verified), count: items.length };
      }),
    };
  });
  // the cell the cursor opens: the first source-matched "Refutes" cell (the claim's challenge)
  let pick: [number, number] = [0, 0];
  outer: for (let r = 0; r < rows.length; r += 1) for (let c = 0; c < columns.length; c += 1) {
    const cell = rows[r].cells[c];
    if (cell?.stance === 'refutes' && cell.verified) { pick = [r, c]; break outer; }
  }
  return { columns, rows, pick };
}

export async function tourStates(): Promise<TourState[]> {
  const { columns, rows, pick } = matrix();
  const finding = A.synthesis_matrix[pick[0]];
  const paper = columns[pick[1]];
  const evidence = cellEvidence(finding, paper.paper_id).find((e) => e.verified && stanceOf(e.stance) === 'refutes')
    ?? cellEvidence(finding, paper.paper_id)[0];
  const stance = stanceOf(evidence.stance);
  const locator = evidence.locator || (evidence.page != null ? `PDF page ${evidence.page}` : 'Location not given');

  // risks: the preset's default selection, then the first off control (in ranked order) switched on
  const code = A.starter_code;
  const ranked = rankRisks(A.premortem_risks);
  const isOn = (id: string, extra?: string) => id === extra || Boolean(A.premortem_risks.find((r) => r.risk_id === id)?.enabled_by_default);
  const flipRisk = ranked.find((r) => !r.enabled_by_default && code.risk_patches[r.risk_id]);
  const selection = (extra?: string) => A.premortem_risks.filter((r) => isOn(r.risk_id, extra)).map((r) => r.risk_id).filter((id) => code.risk_patches[id]);
  const before = selection();
  const after = selection(flipRisk?.risk_id);

  // the starter after the flip, exactly as PlanPanel compiles it; the excerpt is the patch with its neighbours
  const { source, marks } = compileWithMarks(code, after);
  const beforeLines = compileWithMarks(code, before).marks.size;
  const hint = (n: number, controls: number) => (n ? `+${plural(n, 'line')} from ${plural(controls, 'control')}` : 'base script');
  const lines = source.split('\n');
  const marked = [...marks.keys()].sort((a, b) => a - b);
  const from = Math.max(0, (marked[0] ?? 0) - 3), to = Math.min(lines.length, (marked[marked.length - 1] ?? 0) + 1);   // ends on the newest line
  const excerpt = lines.slice(from, to).map((text, j) => {
    const i = from + j, tag = marks.get(i);
    return { no: tag ? '+' : String(i + 1), text, add: Boolean(tag), tag: tag ?? '', fresh: Boolean(tag && tag === flipRisk?.risk_id) };
  });
  const filename = (code.filename || 'experiment.py').replace(/[^A-Za-z0-9._-]+/g, '_');
  let hash = '';
  try { hash = `sha256 ${(await sha256(source)).slice(0, 16)}…`; } catch { hash = ''; }   // crypto.subtle needs a secure context

  return [
    {
      type: 'claim', ...step(0), bench: { src: bench.src, w: bench.width, h: bench.height },
      modes: ['Question', 'Hypothesis', 'Draft abstract'], from: 1, mode: 1, label: 'State the claim you plan to test.',   // from = mode: the preset's mode, as in the capture
      text: A.hypothesis, submit: 'Search for evidence',
    },
    {
      type: 'search', ...step(1),
      label: 'Searching…', lead: 'Search', sources: ['arXiv', 'OpenAlex', 'NIH/PMC', 'CORE', 'Semantic Scholar'],
    },
    {
      type: 'matrix', ...step(2),
      corner: 'Finding', cols: columns.map(shortTitle), rows, pick,
      legend: (['supports', 'refutes', 'limitation', 'context'] as const).map((s) => ({ stance: s, mark: STANCE_META[s].mark, label: STANCE_META[s].label })),
      legendCheck: 'quote matched in source',
    },
    {
      type: 'quote', ...step(3),
      paper: paper.title, meta: [paper.year, paper.sources.join(' + '), provenanceLabel(paper.provenance)].filter(Boolean).join(' · '),
      stance, mark: STANCE_META[stance].mark, stanceLabel: STANCE_META[stance].label,
      verified: evidence.verified ? 'Quote found in source' : 'Not matched to source', quote: evidence.quote, locator, copyLabel: 'Copy citation',
    },
    {
      type: 'risks', ...step(4),
      title: 'Risks, ranked', before: `${plural(before.length, 'control')} applied`, after: `${plural(after.length, 'control')} applied`,
      offLabel: 'Apply control', onLabel: 'Control on', flip: flipRisk ? ranked.indexOf(flipRisk) : -1,
      rows: ranked.map((r, i) => {
        const sev = SEVERITY[r.severity] ?? { label: r.severity, mark: '', key: 'low' };
        return { rank: i + 1, sev: sev.key, mark: sev.mark, sevLabel: sev.label, title: r.title, on: before.includes(r.risk_id) };
      }),
    },
    {
      type: 'starter', ...step(5),
      file: filename, hintBefore: hint(beforeLines, before.length), hint: hint(marks.size, after.length), lines: excerpt,
    },
    {
      type: 'download', ...step(6),
      label: 'Download .py', hash,
    },
  ];
}

export const TOUR_COUNT = STEPS.length;
/** Readable steps rendered on the server; shown until the morph engine starts (and if it never does). */
export const TOUR_STEPS = STEPS;
export const TOUR_LABEL = 'The workbench for the Reading long context preset, then one shape that becomes it step by step: the claim '
  + 'form with Hypothesis chosen, the search across five indices, the findings-by-studies matrix filling in, a quote found '
  + 'in its source, the ranked risks with one more control switched on, the patched Python starter, and Download .py with '
  + 'its sha256 line.';
