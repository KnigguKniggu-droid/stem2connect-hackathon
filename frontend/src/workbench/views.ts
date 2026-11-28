// The workbench's views, one at a time at every width (the step rail on wider screens, the bottom tab bar on phones).
// The ids are the phone tab ids from round 3 (data-phone-tab), kept so selectors and state names stay the same.
export type View = 'question' | 'matrix' | 'plan' | 'data';

export const VIEWS: { id: View; n: number; rail: string; heading: string }[] = [
  { id: 'question', n: 1, rail: 'Ask', heading: 'q-title' },
  { id: 'matrix', n: 2, rail: 'Evidence', heading: 'm-title' },
  { id: 'plan', n: 3, rail: 'Plan', heading: 'p-title' },
  { id: 'data', n: 4, rail: 'Data', heading: 'd-title' },
];

export const SIDE_BY_SIDE = '(min-width: 1280px)';
export const PHONE_LAYOUT = '(max-width: 760px)';
export const sideBySideViews = (view: View) => view === 'matrix' || view === 'plan';
