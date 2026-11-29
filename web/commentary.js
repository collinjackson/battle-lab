// The live commentary pane, shared by Battleground and the Arena. The turn on the board comes up as
// a lower third (day, player, CO); each line appears as the board reaches its moment (the step it
// was written for), with a brief mark on that tile of the live board; the turn's headline closes
// it, then the pane fades to black until the next turn fades in.
//   const cast = commentary({ prefix, sub, lines, armyOfPid })
//   cast.card(card)        a turn's card ({game, turn, day, pid, name, co, headline, speaker, final?, steps?})
//   cast.redraw(turn)      that turn's lines changed (lines(card) gives them now)
//   cast.newGame(game); cast.progress({game, turn, done})   (lab.js's lab:progress)
// lines(card) -> [{at: step, text, co, tile}] or null while they load. A card with final: false is
// a turn still being played: its end waits for final.
import { esc } from './lab.js';

export const tileOf = (st) => {
  if (!st) return null;
  const at = st.type === 'fire' ? st.defender?.at : st.type === 'move' ? st.path?.at(-1) : st.at ?? (st.unit ? [st.unit.x, st.unit.y] : null);
  return Array.isArray(at) && at.length === 2 && at.every(Number.isFinite) ? at : null;
};
// {step: text} and {step: CO} as lines, in step order (tiles from the turn's steps).
export const linesFrom = (captions, speakers, steps) => Object.keys(captions ?? {}).map(Number).filter((k) => k >= 0).sort((a, b) => a - b)
  .map((k) => ({ at: k, text: captions[k], co: speakers?.[k] ?? null, tile: tileOf(steps?.[k]) }));

export function commentary({ prefix, sub, lines: linesOf, armyOfPid, max = 40 }) {
  const $ = (id) => document.getElementById(prefix + id);
  const C = { game: null, cards: new Map(), on: null, done: 0, said: new Set(), fading: null, offAt: 0, swap: false };
  const still = matchMedia('(prefers-reduced-motion: reduce)');
  const cast = $('cast');
  // The live board's frame (lab.js keeps the newest last): a soft ring on a tile for a moment.
  function markTile(at) {
    if (!at || still.matches) return;
    const f = [...document.querySelectorAll('#view-board iframe')].filter((x) => !x.classList.contains('leaving')).at(-1);
    const svg = f?.contentDocument?.querySelector('.screen svg');
    if (!svg) return;
    const T = 40, NS = 'http://www.w3.org/2000/svg', r = f.contentDocument.createElementNS(NS, 'rect');
    for (const [k, v] of Object.entries({ x: at[0] * T + 2, y: at[1] * T + 2, width: T - 4, height: T - 4, rx: 6, fill: 'none', stroke: '#ffd34d', 'stroke-width': 4, 'pointer-events': 'none' })) r.setAttribute(k, v);
    r.animate?.([{ opacity: 0 }, { opacity: 1, offset: 0.15 }, { opacity: 1, offset: 0.7 }, { opacity: 0 }], { duration: 2200, easing: 'ease-out' });
    svg.appendChild(r);
    setTimeout(() => r.remove(), 2300);
  }
  // A CO's line in the acting army's colour (another side's CO: plain), the commentator's plain.
  function lineHtml(l, card, cls = '') {
    const army = l.co && l.co === card.co ? armyOfPid(card.pid) : null;
    return `<li class="${cls}${l.co ? ' co' : ''}"${army ? ` style="--army:${army}"` : ''}>${l.co ? `<span class="who">${esc(l.co)}</span>` : ''}${esc(l.text)}</li>`;
  }
  // Everything for the turn now on the board, drawn from scratch (cheap: a few lines).
  function draw() {
    if (C.swap) return;   // fading out the last turn: the new one is drawn once it's black
    const card = C.cards.get(C.on);
    $('empty').hidden = !!card || C.cards.size > 0;
    if (!card) { cast.hidden = C.cards.size === 0; $('lt').hidden = true; $('lines').innerHTML = ''; return; }
    cast.hidden = false;
    const lt = $('lt');
    lt.hidden = false;
    lt.style.setProperty('--army', armyOfPid(card.pid));
    $('lt-day').textContent = `Day ${card.day}`;
    $('lt-who').textContent = card.name ?? '';
    $('lt-sub').textContent = sub(card);
    // The turn's end: the board done with it (Arena), or a live turn's final card with the board at its last step.
    const end = card.final !== false && (C.done === Infinity || (card.steps != null && C.done >= card.steps)), lines = linesOf(card) ?? [];
    const html = [], fresh = [];
    for (const l of lines) {
      if (!(end || C.done >= l.at)) break;
      const k = `${C.game}:${C.on}:${l.at}`;
      if (!C.said.has(k)) { C.said.add(k); fresh.push(l); }
      html.push(lineHtml(l, card, fresh.includes(l) ? 'new' : ''));
    }
    // The headline closes the turn, unless it was one of the lines (then that line is the headline).
    if (end && card.headline && !lines.some((l) => l.text === card.headline)) html.push(lineHtml({ text: card.headline, co: card.speaker }, card, 'wrap'));
    const ol = $('lines');
    ol.innerHTML = html.join('');
    ol.scrollTop = ol.scrollHeight;
    // Only lines reached live get a mark on the board (not a backlog drawn at once on opening).
    if (fresh.length === 1 && C.done !== Infinity) markTile(fresh[0].tile);
    lt.setAttribute('aria-label', `Now: Day ${card.day}, ${card.name}${sub(card) ? `, ${sub(card)}` : ''}`);
    if (end) offAir();
  }
  // The turn's end: the commentary stays up a moment, then the pane fades to black.
  function offAir() {
    if (C.offAt) return;
    C.offAt = Date.now();
    clearTimeout(C.fading);
    C.fading = setTimeout(() => cast.classList.add('off'), still.matches ? 4000 : 3000);
  }
  function onTurn(turn) {
    if (turn === C.on) return;
    const first = C.on == null;
    C.on = turn; C.done = 0; C.offAt = 0; C.swap = false;
    clearTimeout(C.fading);
    // Fade (or stay) to black, then the new turn fades in with its lower third.
    if (first || still.matches) { cast.classList.remove('off'); draw(); return; }
    cast.classList.add('off');
    C.swap = true;
    C.fading = setTimeout(() => { C.swap = false; draw(); cast.classList.remove('off'); }, 450);
  }
  return {
    get game() { return C.game; },
    has: (turn) => C.cards.has(turn),
    on: () => C.on,
    newGame(game) {
      if (String(game) === String(C.game)) return false;
      C.game = game; C.cards = new Map(); C.on = null; C.said = new Set();
      draw();
      return true;
    },
    card(card) {
      if (String(card.game) !== String(C.game)) return;
      C.cards.set(card.turn, card);
      for (const t of [...C.cards.keys()].sort((a, b) => a - b).slice(0, -max)) C.cards.delete(t);
      if (card.turn === C.on) draw();
    },
    redraw(turn) { if (turn === C.on) draw(); },
    progress({ game, turn, done }) {
      if (String(game) !== String(C.game)) return;
      if (turn !== C.on) { onTurn(turn); C.done = done; if (!C.swap) draw(); return; }
      if (done === C.done) return;
      C.done = done;
      draw();
    },
  };
}
