// states.js — the ui-morph state library, vendored from William's own earlier work  and re-dressed for the
// STEM2Connect story page. Kept from the template: the state contract, the 24-grid icon set (1.75 stroke), the press
// pulse, smootherstep and the switch's two-edge knob. Replaced: the twelve demo states (music player, chart, palette…)
// by seven of the workbench's own states. Their words and numbers arrive through the config, built in tourData.ts from
// backend/presets/long-context.json and the workbench's own helpers; nothing in this file invents a label or a value.
//
// Each state:
//   dur       seconds the state owns on the timeline; acts happen inside it
//   acts      [τ…] local times of its visible triggers (`complete` states have no hold; their trigger is their progress)
//   trigger   'click' | 'drag' | 'key' | 'complete'
//   phases(c, maxW)  [{ at, w, h, r, tone, auto? }]  port: maxW is the stage's readable width, and `auto: true` makes
//             the engine take the height from the content at the fitted width, so text reflows on a phone, never shrinks
//   html(c, g, live)  markup at the fitted size g = { w, h }; `data-um-aim` names cursor targets
//   cursor(c, m)  the drawn cursor's script: { keys: [[τ, aim | {x,y}, dx, dy]], press: [τ] }
//   update(el, k) writes the layer for this frame; pure in k (k.tau = seconds into the state, k.rm = reduced motion,
//             in which case it must show the state's end without needing measurements)
//   rest      port: τ of the state's rest frame (its entrance and act done, its copy held): the rail jumps here, the
//             reduced-motion strip and the screenshots show it
//
// Port (round 3, "add life"): inside each face the action happens as a pure function of τ, so scrolling back plays it
// backwards: the camera goes from the workbench into its Live search form, the mode switches to Hypothesis, the five
// indices arrive in reading order, the matrix fills cell by cell, the quote's drawer slides in and its rule draws
// before "Quote found in source" shows, the risks arrive in rank order and a switch flips, the new line is written into
// the starter under its blue rule, and the sha256 line arrives after Download .py is pressed. Entrances use the
// enter-kinds (I4-S2) roles as numbers ('up': rise out of a small blur), shortened to the control register (0.3 s).

const esc = (s) => String(s ?? '').replace(/[&<>"]/g, (ch) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[ch]));
const clamp = (v, a = 0, b = 1) => Math.min(b, Math.max(a, v));
export const dragEase = (x) => { x = clamp(x); return x * x * x * (x * (6 * x - 15) + 10); };   // smootherstep (engine uses it)
const smooth = (x) => { x = clamp(x); return x * x * (3 - 2 * x); };
const easeOut = (x) => 1 - (1 - clamp(x)) ** 3;                                   // opacity, blur: ≈ cubic-bezier(.33,1,.68,1)
const expoOut = (x) => { x = clamp(x); return x >= 1 ? 1 : 1 - 2 ** (-10 * x); };  // travel: ≈ cubic-bezier(.16,1,.3,1)
const inOut = (x) => { x = clamp(x); return x < 0.5 ? 4 * x * x * x : 1 - (-2 * x + 2) ** 3 / 2; };   // wipes, rules: ≈ (.65,0,.35,1)
// enter-kinds role 'up' (I4-S2) as a pure function of x = seconds since the element's turn: a short rise out of a small
// blur, then the inline styles are cleared, so a settled face is plain CSS. Never a scale: words never pop in.
function enter(el, x, { dy = 10, dx = 0, blur = 4, dur = 0.3, fade = 0.22 } = {}) {
  const key = x <= 0 ? -1 : x >= dur ? 1 : x;
  if (el._ek === key) return; el._ek = key;
  const st = el.style;
  if (key === 1) { st.opacity = ''; st.transform = ''; st.filter = ''; return; }
  const m = expoOut(x / dur), o = easeOut(x / fade);
  st.opacity = o.toFixed(3);
  st.transform = `translate(${(dx * (1 - m)).toFixed(2)}px, ${(dy * (1 - m)).toFixed(2)}px)`;
  st.filter = o < 1 ? `blur(${(blur * (1 - o)).toFixed(2)}px)` : '';
}

// one 24-grid set, 1.75 stroke, round caps; the shapes follow the lucide icons the workbench uses
const P = {
  search: '<circle cx="11" cy="11" r="7.5"/><path d="m20.5 20.5-4.2-4.2"/>',
  arrowRight: '<path d="M5 12h14M12.5 5.5 19 12l-6.5 6.5"/>',
  arrowUpRight: '<path d="M7 17 17 7M8 7h9v9"/>',
  shield: '<path d="M20 13c0 5-3.5 7.5-7.66 8.95a1 1 0 0 1-.67-.01C7.5 20.5 4 18 4 13V6a1 1 0 0 1 1-1c2 0 4.5-1.2 6.24-2.72a1.17 1.17 0 0 1 1.52 0C14.51 3.81 17 5 19 5a1 1 0 0 1 1 1z"/><path d="m9 12 2 2 4-4"/>',
  copy: '<rect x="8" y="8" width="13" height="13" rx="2"/><path d="M16 8V5a2 2 0 0 0-2-2H5a2 2 0 0 0-2 2v9a2 2 0 0 0 2 2h3"/>',
  download: '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><path d="m7 10 5 5 5-5"/><path d="M12 15V3"/>',
  loader: '<path d="M21 12a9 9 0 1 1-6.22-8.56"/>',
};
export const icon = (n, s = 20, cls = '') =>
  `<svg class="um-ic ${cls}" width="${s}" height="${s}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${P[n] || ''}</svg>`;
const $ = (el, s) => el.querySelector(s);

// a press: down fast, up slower (0 → 1 → 0)
export const pulse = (S, x, len = 0.1) => S(x + 0.04, 55) - S(x + 0.04 - len, 32);
// two stacked labels: the old one is gone before the new one fades in (opacity only, nothing pops or overlaps)
const swap = (box, m) => { if (!box) return; const [a, b] = box.children; if (!b) return;
  a.style.opacity = (1 - smooth(m * 2)).toFixed(3); b.style.opacity = smooth(m * 2 - 1).toFixed(3); };

// =============================================================================== the library
export const LIB = {
  // 1. Opens on the workbench itself (the capture the hero hands over), the camera goes into its Live search form, which
  //    becomes QuestionPanel's form with the same mode (Hypothesis): the cursor clicks into the claim (its focus ring
  //    comes up), then presses "Search for evidence". With `from` ≠ `mode` the indicator stretches to the new mode
  claim: {
    dur: 2.75, acts: [1.5, 2.3], trigger: 'click', rest: 2.56,
    defaults: { modes: [], from: 0, mode: 0, label: '', text: '', submit: '', copy: '', bench: null },
    phases: (c, maxW) => {
      const w = Math.min(860, maxW), b = c.bench;
      return [
        ...(b ? [{ at: 0, w, h: Math.round((w * b.h) / b.w), r: 10, tone: 'card', layer: 'bench' }] : []),
        { at: b ? 0.95 : 0, w: Math.min(560, maxW), h: 320, r: 14, tone: 'card', auto: true },
      ];
    },
    html: (c, g) => ({
      // the aim sits on the capture's "Change question" button in the claim bar (Evidence view at 1440 × 900)
      bench: c.bench ? `<div class="ut-bench" data-element="bench-handoff"><img class="ut-bench-img" src="${esc(c.bench.src)}" width="${c.bench.w}" height="${c.bench.h}" alt="" draggable="false"><i class="ut-bench-aim" data-um-aim="bform"></i></div>` : '',
      main: `<div class="ut-claim${g.w < 440 ? ' ut-narrow' : ''}">
      <div class="ut-seg"><i class="ut-seg-ind"></i>${c.modes.map((m, i) => `<span${i === c.mode ? ' data-um-aim="seg"' : ''}>${esc(m)}</span>`).join('')}</div>
      <p class="ut-label">${esc(c.label)}</p>
      <p class="ut-field" data-um-aim="field">${esc(c.text)}</p>
      <span class="ut-submit" data-um-aim="btn">${icon('search', 17)}<span>${esc(c.submit)}</span>${icon('arrowRight', 16)}</span></div>`,
    }),
    cursor: (c) => ({ keys: [[0.05, c.bench ? { x: 150, y: 40 } : 'btn', 30, 40, 0.8], ...(c.bench ? [[0.42, 'bform', 6, 4]] : []),
      c.from !== c.mode ? [1.12, 'seg', 0, 5] : [1.15, 'field', 0, 10, 0.7], [1.82, 'btn', 4, 6, 0.86]], press: [1.5, 2.3] }),
    update(el, k) {
      if (k.layer === 'bench') {   // the camera pushes toward the form before the cut (scene register; the image only)
        el.querySelector('.ut-bench-img').style.transform = `scale(${(1 + 0.5 * (k.rm ? 0 : smooth((k.tau - 0.45) / 0.55))).toFixed(4)})`;
        return;
      }
      const { from, mode: to } = k.c, x = k.tau - 1.5;
      // the template switch's two edges: the leading edge moves fast, the trailing edge slow, so the indicator stretches
      const lead = k.rm ? 1 : clamp(k.S(x, 30, 1)), trail = k.rm ? 1 : clamp(k.S(x, 12, 1)), d = to - from;
      const L = d >= 0 ? from + d * trail : from + d * lead, R = d >= 0 ? from + 1 + d * lead : from + 1 + d * trail;
      $(el, '.ut-seg-ind').style.transform = `translateX(calc(${L.toFixed(4)} * (100% + 2px))) scaleX(${(R - L).toFixed(4)})`;
      const on = lead > 0.5 ? to : from;
      el.querySelectorAll('.ut-seg > span').forEach((s, i) => s.classList.toggle('is-on', i === on));
      if (from === to) $(el, '.ut-field').style.setProperty('--foc', (k.rm ? 0 : clamp(k.S(x, 20, 1)) - clamp(k.S(k.tau - 2.3, 20, 1))).toFixed(3));
      $(el, '.ut-submit').style.setProperty('--press', (k.rm ? 0 : clamp(pulse(k.S, k.tau - 2.3))).toFixed(3));
    },
    say: (c) => `the claim form, ${c.modes[c.mode]} chosen, with ${c.submit}`,
  },

  // 2. the wait: the button's own "Searching…" and the server's stage line; its five indices arrive in reading order
  //    (no counts, no ticks: nothing here claims a result)
  search: {
    dur: 1.7, acts: [1.6], trigger: 'complete', rest: 1.55,
    defaults: { label: '', lead: '', sources: [] },
    phases: (c, maxW) => [{ at: 0, w: Math.min(480, maxW), h: 124, r: 40, tone: 'ink', auto: true }],
    html: (c) => ({ main: `<div class="ut-search" data-element="I4-S2">
      <p class="ut-search-top">${icon('loader', 24, 'ut-spin')}<b>${esc(c.label)}</b></p>
      <p class="ut-search-line">${esc(c.lead)} ${c.sources.map((s, i) => `<span class="ut-src">${esc(s)}${i < c.sources.length - 1 ? ',' : ''}</span>`).join(' ')}</p></div>` }),
    cursor: () => ({ keys: [[0.12, { x: 200, y: 96 }]] }),
    update(el, k) {
      $(el, '.ut-spin').style.transform = `rotate(${(k.rm ? 0 : k.tau * 420).toFixed(1)}deg)`;
      el.querySelectorAll('.ut-src').forEach((s, i) => enter(s, k.rm ? 9 : k.tau - 0.3 - i * 0.1, { dy: 8 }));
    },
    say: (c) => `the search: ${c.lead} ${c.sources.join(', ')}`,
  },

  // 3. CenterPanel's "Findings × studies" matrix with the preset's real cells and the real legend; the chrome comes with
  //    the shape, the cells fill in reading order once it has settled, then the cursor opens the challenging cell
  matrix: {
    dur: 2.5, acts: [1.9], trigger: 'click', rest: 2.35,
    defaults: { corner: 'Finding', cols: [], rows: [], legend: [], legendCheck: '', pick: [0, 1] },
    phases: (c, maxW) => [{ at: 0, w: Math.min(700, maxW), h: 340, r: 10, tone: 'card', auto: true }],
    html: (c, g) => {
      const cell = (x, r, i) => (x
        ? `<span class="ut-c ut-s-${x.stance}"${r === c.pick[0] && i === c.pick[1] ? ' data-um-aim="cell"' : ''}><i>${x.mark}</i><span class="ut-c-w">${esc(x.label)}</span>${x.verified ? icon('shield', 13, 'ut-c-ok') : ''}${x.count > 1 ? `<small class="ut-c-n">${x.count}</small>` : ''}</span>`
        : '<span class="ut-c ut-c-empty">·</span>');
      // narrow: a soft hyphen at each camel-case join ("Needle·Bench"), used only if a study's name must break
      const head = (h) => (g.w < 560 ? esc(h).replace(/([a-z])([A-Z])/g, '$1­$2') : esc(h));
      return { main: `<div class="ut-mx${g.w < 560 ? ' ut-narrow' : ''}" data-element="I4-S2" style="--cols:${c.cols.length}">
        <div class="ut-mx-head"><span class="ut-mx-corner">${esc(c.corner)}</span>${c.cols.map((h) => `<span>${head(h)}</span>`).join('')}</div>
        ${c.rows.map((row, r) => `<div class="ut-mx-row"><div class="ut-mx-rh"><span class="ut-chip ut-t-${row.tone}"><i>${row.mark}</i>${esc(row.status)}</span><span class="ut-mx-dim">${esc(row.dimension)}</span></div>${row.cells.map((x, i) => cell(x, r, i)).join('')}</div>`).join('')}
        <p class="ut-legend">${c.legend.map((l) => `<span class="ut-s-${l.stance}"><i>${l.mark}</i>${esc(l.label)}</span>`).join('')}<span>${icon('shield', 12)}${esc(c.legendCheck)}</span></p></div>` };
    },
    cursor: () => ({ keys: [[0.05, { x: -60, y: 170 }], [1.05, 'cell', 26, 10]], press: [1.9] }),
    update(el, k) {
      el.querySelectorAll('.ut-c').forEach((c, j) => enter(c, k.rm ? 9 : k.tau - 0.32 - j * 0.045, { dy: 6, blur: 3 }));
      el.querySelectorAll('.ut-legend > span').forEach((s, j) => enter(s, k.rm ? 9 : k.tau - 0.95 - j * 0.04, { dy: 4, blur: 2 }));
      const cell = $(el, '[data-um-aim="cell"]'); if (!cell) return;
      cell.style.setProperty('--hov', (k.rm ? 0 : clamp(k.S(k.tau - 1.4, 20, 1))).toFixed(3));
      cell.style.setProperty('--press', (k.rm ? 0 : clamp(pulse(k.S, k.tau - 1.9))).toFixed(3));
    },
    say: (c) => `the findings-by-studies matrix, ${c.rows.length} findings by ${c.cols.length} studies`,
  },

  // 4. EvidenceDrawer's quote: the drawer's contents slide in from the right, the blue margin rule draws down the exact
  //    words, and only then "Quote found in source" shows (the check is the result); the cursor goes to the locator
  quote: {
    dur: 2.1, acts: [2.0], trigger: 'complete', rest: 1.95,
    defaults: { paper: '', meta: '', stance: 'refutes', mark: '', stanceLabel: '', verified: '', quote: '', locator: '', copyLabel: '' },
    phases: (c, maxW) => [{ at: 0, w: Math.min(540, maxW), h: 280, r: 12, tone: 'card', auto: true }],
    html: (c) => ({ main: `<div class="ut-q" data-element="I4-S2">
      <p class="ut-q-paper">${esc(c.paper)}</p><p class="ut-q-meta">${esc(c.meta)}</p>
      <p class="ut-q-tags"><span class="ut-stance ut-s-${c.stance}"><i>${c.mark}</i>${esc(c.stanceLabel)}</span><span class="ut-verified">${icon('shield', 14)}${esc(c.verified)}</span></p>
      <blockquote class="ut-q-text"><i class="ut-rule"></i>${esc(c.quote)}</blockquote>
      <p class="ut-q-foot"><span class="ut-loc" data-um-aim="loc">${esc(c.locator)}${icon('arrowUpRight', 13)}</span><span class="ut-copy">${icon('copy', 14)}${esc(c.copyLabel)}</span></p></div>` }),
    cursor: () => ({ keys: [[0.1, { x: 220, y: -40 }], [1.25, 'loc', 40, 22]] }),
    update(el, k) {
      $(el, '.ut-q').style.transform = `translateX(${(k.rm ? 0 : 36 * (1 - expoOut(k.tau / 0.5))).toFixed(2)}px)`;
      $(el, '.ut-rule').style.transform = `scaleY(${(k.rm ? 1 : inOut((k.tau - 0.35) / 0.45)).toFixed(4)})`;
      enter($(el, '.ut-verified'), k.rm ? 9 : k.tau - 0.82, { dy: 0, dx: -6, blur: 3 });
    },
    say: (c) => `a quote marked ${c.verified}, ${c.locator}`,
  },

  // 5. PlanPanel's ranked risks arrive in rank order; the one control that is off by default switches from
  //    "Apply control" to "Control on", and the count in the head changes with it
  risks: {
    dur: 2.2, acts: [1.25], trigger: 'click', rest: 2.05,
    defaults: { title: '', before: '', after: '', rows: [], flip: -1, offLabel: '', onLabel: '' },
    phases: (c, maxW) => [{ at: 0, w: Math.min(600, maxW), h: 280, r: 12, tone: 'card', auto: true }],
    html: (c, g) => ({ main: `<div class="ut-rk${g.w < 500 ? ' ut-narrow' : ''}" data-element="I4-S2">
      <p class="ut-rk-head"><b>${esc(c.title)}</b><span class="ut-swap"><span>${esc(c.before)}</span><span>${esc(c.after)}</span></span></p>
      <ol class="ut-rk-list">${c.rows.map((r, i) => {
        const flip = i === c.flip;
        return `<li class="ut-rk-row${r.on ? ' is-on' : ''}${flip ? ' is-flip' : ''}"><i class="ut-rk-rule"></i><span class="ut-rk-n">${r.rank}</span>
          <span class="ut-rk-body"><span class="ut-sev ut-sev-${r.sev}"><i>${esc(r.mark)}</i>${esc(r.sevLabel)}</span><b>${esc(r.title)}</b></span>
          <span class="ut-sw-wrap"><span class="ut-sw${r.on ? ' is-on' : ''}"${flip ? ' data-um-aim="sw"' : ''}><i class="ut-knob"></i></span>
          <span class="ut-swap ut-sw-l">${flip ? `<span>${esc(c.offLabel)}</span><span>${esc(c.onLabel)}</span>` : `<span>${esc(r.on ? c.onLabel : c.offLabel)}</span>`}</span></span></li>`;
      }).join('')}</ol></div>` }),
    cursor: () => ({ keys: [[0.05, 'sw', 46, 34], [0.82, 'sw', 6, 6]], press: [1.25] }),
    update(el, k) {
      el.querySelectorAll('.ut-rk-row').forEach((r, i) => enter(r, k.rm ? 9 : k.tau - 0.3 - i * 0.08, { dy: 8, blur: 3 }));
      const S = k.S, x = k.tau - 1.25, m = k.rm ? 1 : clamp(S(x, 20, 1));
      const sw = $(el, '.is-flip .ut-sw'); if (!sw) return;
      // the template switch's two edges: the leading edge moves fast, the trailing edge slow, so the knob stretches.
      // port: the knob moves by transform (it used `left`, a layout shift every frame); only its width is set
      const W = 42, pad = 3, d = 20, travel = W - 2 * pad - d;
      const L = travel * (k.rm ? 1 : S(x, 12, 0.9)), R = d + travel * (k.rm ? 1 : S(x, 30, 0.9));
      const kn = $(sw, '.ut-knob'); kn.style.transform = `translateX(${L.toFixed(2)}px)`; kn.style.width = Math.max(d * 0.6, R - L).toFixed(2) + 'px';
      sw.style.setProperty('--m', m.toFixed(3));
      $(el, '.is-flip .ut-rk-rule').style.transform = `scaleY(${m.toFixed(4)})`;
      swap($(el, '.is-flip .ut-sw-l'), m); swap($(el, '.ut-rk-head .ut-swap'), m);
    },
    say: (c) => `the ranked risks, ${c.rows[c.flip]?.title ?? 'one risk'} switched to ${c.onLabel}`,
  },

  // 6. the Python starter as PlanPanel shows it: the filename, "+N lines from N controls", the patched lines marked "+";
  //    the line the new control adds is written in (a wipe from the left) under its growing blue rule
  starter: {
    dur: 2.0, acts: [1.9], trigger: 'complete', rest: 1.85,
    defaults: { file: '', hintBefore: '', hint: '', lines: [] },
    phases: (c, maxW) => [{ at: 0, w: Math.min(620, maxW), h: 300, r: 10, tone: 'card', auto: true }],
    html: (c, g) => ({ main: `<div class="ut-code${g.w < 500 ? ' ut-narrow' : ''}">
      <p class="ut-code-head"><span class="ut-file">${esc(c.file)}</span><span class="ut-swap ut-code-hint"><span>${esc(c.hintBefore || c.hint)}</span><span>${esc(c.hint)}</span></span></p>
      <div class="ut-code-body">${c.lines.map((l) => `<span class="ut-ln${l.add ? ' is-add' : ''}${l.fresh ? ' is-fresh' : ''}"><i class="ut-ln-rule"></i><span class="ut-ln-no">${esc(l.no)}</span><span class="ut-ln-t">${esc(l.text) || ' '}</span>${l.tag ? `<span class="ut-ln-tag">${esc(l.tag)}</span>` : ''}</span>`).join('')}</div></div>` }),
    cursor: () => ({ keys: [[0.1, { x: 230, y: 150 }]] }),
    update(el, k) {
      const w = k.rm ? 1 : inOut((k.tau - 0.45) / 0.5);
      for (const f of el.querySelectorAll('.is-fresh')) {
        f.querySelector('.ut-ln-rule').style.transform = `scaleY(${(k.rm ? 1 : inOut((k.tau - 0.35) / 0.3)).toFixed(4)})`;
        f.querySelector('.ut-ln-t').style.clipPath = w < 1 ? `inset(0 ${(100 * (1 - w)).toFixed(2)}% 0 0)` : '';
        for (const s of f.querySelectorAll('.ut-ln-no, .ut-ln-tag')) s.style.opacity = smooth(w * 2).toFixed(3);
      }
      swap($(el, '.ut-code-hint'), w);
    },
    say: (c) => `the starter ${c.file}, ${c.hint}`,
  },

  // 7. the finish: PlanPanel's "Download .py" is pressed, then the sha256 line of exactly that script arrives
  download: {
    dur: 1.6, acts: [0.7], trigger: 'click', rest: 1.48,
    defaults: { label: '', hash: '' },
    phases: (c, maxW) => [{ at: 0, w: Math.min(380, maxW), h: 120, r: 22, tone: 'ink', auto: true }],
    html: (c) => ({ main: `<div class="ut-dl"><p class="ut-dl-btn" data-um-aim="dl">${icon('download', 22)}<b>${esc(c.label)}</b></p>${c.hash ? `<p class="ut-dl-hash">${esc(c.hash)}</p>` : ''}</div>` }),
    cursor: () => ({ keys: [[0.05, 'dl', 40, 40, 1], [0.4, 'dl', 14, 8, 1]], press: [0.7] }), shapePress: [0.7],
    update(el, k) { const h = $(el, '.ut-dl-hash'); if (h) enter(h, k.rm ? 9 : k.tau - 0.85, { dy: 6, blur: 3 }); },
    say: (c) => `${c.label}${c.hash ? `, ${c.hash}` : ''}`,
  },
};
