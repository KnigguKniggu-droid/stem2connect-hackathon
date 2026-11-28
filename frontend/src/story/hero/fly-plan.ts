// The cover flight's plan: what the server render, the CSS and the engine must agree on (no three.js here, so the
// component can read it synchronously). Scroll budgets are in viewport heights of the pinned stage.
//
// Storyboard (STORY.md "Element plan", row `rail`):
// | # | Station  | Picture (the 12 study covers, then the real workbench)       | Copy (centred, riding the camera)        |
// | 0 | ring     | covers on a slowly turning ring round the h1                 | h1 + the project line                    |
// | 1 | loop     | the cards turn outward: a drum seen from 12° above           | the problem                              |
// | 2 | spiral   | the drum stretches into a rising spiral; the camera at its mouth | the search (five open indices)       |
// | 3 | line-up  | through the spiral; it uncoils into a matrix, refuters marked ▼ | the matrix                            |
// | 4 | screen   | the line-up parts on the real workbench capture              | the plan (controls, Python starter)      |
// | 5 | door     | the camera moves in until the screen fills the view          | the CTA, then the tour below             |

export const STATIONS = 6;
export const NAMES = ['Why', 'Problem', 'Search', 'Matrix', 'Plan', 'Start'] as const;

/** narrow = phones and portrait screens: their own composition (fewer covers, smaller ring, copy centred) */
export const NARROW_MQ = '(max-width: 699.98px), (max-aspect-ratio: 1/1)';
export type LayoutId = 'wide' | 'narrow';

// dwell k = scroll at rest on station k (its copy is read there; holds of ~1 viewport);
// travel k = scroll from station k to k + 1. The first hold is short (the h1 is read on arrival), the last leads out.
export const BUDGET: Record<LayoutId, { dwell: number[]; travel: number[] }> = {
  wide: { dwell: [0.55, 1, 1, 1.1, 1, 0.75], travel: [1.15, 1.25, 1.5, 1.3, 1.05] },
  narrow: { dwell: [0.45, 0.8, 0.8, 0.9, 0.8, 0.6], travel: [0.9, 1, 1.15, 1, 0.85] },
};
export const runVh = (l: LayoutId) => BUDGET[l].dwell.reduce((a, b) => a + b, 0) + BUDGET[l].travel.reduce((a, b) => a + b, 0);

/** the scroll offset (in viewports of the pinned run) where station k's hold starts and ends */
export function holdSpan(l: LayoutId, k: number): [number, number] {
  const b = BUDGET[l]; let at = 0;
  for (let i = 0; i < k; i++) at += b.dwell[i] + b.travel[i];
  return [at, at + b.dwell[k]];
}
