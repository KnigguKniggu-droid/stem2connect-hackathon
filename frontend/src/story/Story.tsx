import './story.css';
import { Header } from './mark/Header';
// The point-field hero is kept: `import { Hero } from './hero/Hero';` restores it (and <Statement /> from './type/Statement').
import { FlyHero as Hero } from './hero/FlyHero';
import { Tour } from './tour/Tour';
import { StudyHelix } from './helix/StudyHelix';
import { Presets } from './sections/Presets';
import { Sources } from './sections/Sources';
import { Close } from './sections/Close';

// Section owners (redesign workflow): hero/ = cover flight (rail, round 3; point-field kept in hero/Hero.tsx), tour/ = ui-morph, type/ + sections/ = type-rise, I7-B9, I7-C2,
// mark/ = I5-G28 header mark, helix/ = I8-A8a study helix (round 2), studies route = card-motion formations. Shared tokens live in src/workbench/workbench.css :root. Story classes use the `st-` prefix.
export default function Story() {
  return <div className="st">
    <a className="skip" href="#st-main">Skip to content</a>
    <Header />
    <main id="st-main">
      {/* hero: why + the goal, told as a flight through the 12 studies into the workbench (round 3); the statement it
          repeated is cut (type/Statement.tsx kept) */}
      <Hero />
      <Tour />
      {/* a calm reading section between the pinned tour and the helix canvas (pacing) */}
      <Sources />
      <StudyHelix />
      <Presets />
      <Close />
    </main>
  </div>;
}
