import type { Metadata } from 'next';
import '@/story/story.css';
import '@/story/studies/studies.css';
import { Header } from '@/story/mark/Header';
import { StudiesDeck } from '@/story/studies/StudiesDeck';
import { StudiesList } from '@/story/studies/StudiesList';
import { PRESET_ORDER, STUDIES } from '@/story/data/studies';

export const metadata: Metadata = {
  title: 'Studies · STEM2Connect AI Hackathon',
  description: 'The twelve studies behind the three cached presets, as one deck of covers and as a list.',
};

// /studies: the twelve studies behind the three cached presets. One deck in seven formations (I4-V2), then the plain
// list. Copy from design/STORY.md's facts list: the preset labels, "cached, 4 papers each", the stance marks.
const PRESETS = PRESET_ORDER.map((id) => STUDIES.find((s) => s.preset === id)?.presetTitle).filter(Boolean) as string[];
const per = PRESET_ORDER.map((id) => STUDIES.filter((s) => s.preset === id).length);
const EACH = per.every((n) => n === per[0]) ? per[0] : 0;
const words = ['zero', 'one', 'two', 'three', 'four', 'five', 'six', 'seven', 'eight', 'nine', 'ten', 'eleven', 'twelve'];

export default function StudiesPage() {
  const lede = `The ${words[STUDIES.length] ?? STUDIES.length} studies behind the ${words[PRESETS.length] ?? PRESETS.length} cached presets: `
    + `${PRESETS.slice(0, -1).join(', ')} and ${PRESETS[PRESETS.length - 1]}${EACH ? `, ${words[EACH]} papers each` : ''}.`;
  return <div className="st sd">
    <a className="skip" href="#sd-main">Skip to content</a>
    <Header />
    <main id="sd-main">
      <div className="sd-intro st-wrap">
        <h1>Twelve studies</h1>
        <div className="sd-intro-copy">
          <p className="sd-lede">{lede}</p>
          <p className="sd-key sd-label">The marks on each cover count its stances in the preset&rsquo;s evidence matrix:
            {' '}<b>▲</b> supports, <b>▼</b> refutes, <b>◆</b> limitation, <b>●</b> context.</p>
        </div>
      </div>
      <StudiesDeck />
      <StudiesList />
    </main>
  </div>;
}
