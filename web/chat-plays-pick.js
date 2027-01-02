// Picking a move on the board of "Chat plays" (docs/chat-plays.md), as in a game: a unit, where it goes, what it does there. What comes out is the line to type in
// chat, which is copied. The choices come from the legal actions alone, through libaw's own helpers (js/logic.js).
import { movesByDest, attackTargets, menuAt, pickTile, buildsAt, key as at } from '/libaw/web/js/logic.js';
import { keyOf, spot, tile, whyNot } from './chat-plays-notation.js';
import { $, el, TILE, svgBoard, frameBox, viewer, dim } from './chat-plays-screen.js';

const SVG = 'http://www.w3.org/2000/svg';
/** The actions as libaw's helpers take them. A unit's number is its tile. */
export const asLegal = (actions) => actions.map((a) => {
  const line = keyOf(a), aim = a.target && spot(a.target);
  if (a.kind === 'build') return { type: 'build', unit: a.unit, at: spot(a.from), line };
  if (a.kind !== 'move') return { type: a.kind, super: a.super, line };
  const type = a.then === 'seam' ? 'attack_seam' : a.then;
  return { type: 'move', unit_id: a.from, path: a.to === a.from ? [spot(a.from)] : [spot(a.from), spot(a.to)], len: a.len, line, then: type === 'unload' ? { type, to: aim } : { type, target: aim } };
});
const nearest = (acts) => [...acts].sort((a, b) => (a.path.length - b.path.length) || a.len - b.len)[0];
const GO = { fill: '#2456ff', 'fill-opacity': 0.55, stroke: '#fff', 'stroke-opacity': 0.6 }, FOE = { fill: '#ff2f3c', 'fill-opacity': 0.65, stroke: '#fff', 'stroke-opacity': 0.8 };
let costs = null;

/** Puts a text on the clipboard; whether it worked. The click may have been in the board's frame, which then has the focus. */
async function copy(text) {
  for (const w of [window, svgBoard()?.ownerDocument.defaultView]) { try { await w.navigator.clipboard.writeText(text); return true; } catch { /* the next way */ } }
  const t = el('textarea', { value: text, readOnly: true }); t.style.cssText = 'position:fixed;top:0;opacity:0';
  document.body.append(t); t.select();
  try { return document.execCommand('copy'); } catch { return false; } finally { t.remove(); }
}
/** Shows a line, and copies it. */
export async function hand(text) {
  $('line').textContent = text; $('line').classList.remove('old', 'none'); $('copy').disabled = false;
  const ok = await copy(text);
  if ($('line').textContent === text) say(ok ? 'Copied. Paste it in chat.' : 'Press Copy, then paste it in chat.');
  return ok;
}
export const say = (text) => { $('picked').textContent = text; };

export class Picker {
  /** onLine(line): a move was picked. */
  constructor({ onLine }) {
    this.onLine = onLine; this.legal = []; this.units = {}; this.on = null;
    $('copy').onclick = () => hand($('line').textContent);
    for (const b of document.querySelectorAll('#pick [data-line]')) b.onclick = () => { this.#back(); onLine(b.dataset.line); };
    addEventListener('keydown', (e) => { if (e.key === 'Escape') this.#back(); });
    addEventListener('pointerdown', (e) => { if (!$('menu').hidden && !$('menu').contains(e.target)) this.#back(); });
    fetch('/libaw/data/units.json').then((r) => r.json()).then((u) => { costs = u; }).catch(() => {});
  }
  /** The position to pick in, or null when there is nothing to pick. What was being picked stays, if it's still possible. */
  set(position) {
    this.legal = position ? asLegal(position.actions) : []; this.units = position?.units ?? {};
    const has = (t) => this.legal.some((a) => a.line.startsWith(`${t} `));
    if (!this.on || this.aim || !has(this.on)) this.#back(); else { $('menu').hidden = true; this.#marks(); }
    for (const b of document.querySelectorAll('#pick [data-line]')) { const l = b.dataset.line, can = l === 'finish' ? !!position : this.legal.some((a) => a.line === l); b.disabled = !can; if (['power', 'super'].includes(l)) b.hidden = !can; }
    const svg = svgBoard();
    if (svg && svg !== this.svg) {
      this.svg = svg; svg.style.touchAction = 'manipulation';
      svg.addEventListener('click', (e) => { const t = viewer().board.tileOf(e); if (t) this.tap(...t); });
      // The viewer's own taps (two to zoom, a long one for a unit's range) would get in the way; the page itself can still be pinched.
      for (const e of ['touchstart', 'touchmove', 'touchend', 'pointerdown', 'pointerup', 'dblclick']) svg.ownerDocument.defaultView.addEventListener(e, (x) => x.stopImmediatePropagation(), { capture: true, passive: true });
      svg.ownerDocument.addEventListener('keydown', (e) => { if (e.key === 'Escape') this.#back(); });
    }
  }
  /** The list and its arrows were drawn again. */
  again() { dim(!!this.on); }
  #back() { this.on = this.aim = null; $('menu').hidden = true; this.#marks(); }
  #done(action) { this.#back(); this.onLine(action.line); }
  tap(x, y) {
    const k = at(x, y), t = tile(x, y), u = this.units[t];
    if (!this.legal.length) { say('It isn’t Chat’s turn.'); return; }
    if (this.aim) { const a = this.aim.get(k); if (a) this.#done(nearest(a)); else this.#back(); return; }
    if (!$('menu').hidden) { this.#back(); return; }
    if (this.on) {
      const there = movesByDest(this.legal, this.on).get(k), foes = attackTargets(this.legal, this.on).get(k);
      if (there) { this.#menu(there, x, y); return; }
      if (foes) { this.#done(nearest(foes)); return; }   // from the nearest tile; for another, that tile first
    }
    this.#back();
    if (this.legal.some((a) => a.unit_id === t)) { this.on = t; this.#marks(); say('Now where it goes, or what it attacks.'); return; }
    const builds = buildsAt(this.legal, x, y);
    if (builds.length) { const cost = (a) => costs?.[a.unit]?.cost ?? 0; this.#open(x, y, builds.sort((a, b) => cost(a) - cost(b)).map((a) => [a.unit, () => this.#done(a), cost(a) ? cost(a).toLocaleString('en-US') : ''])); return; }
    if (u) say(u.mine && !u.moved ? `${u.kind} ${t.toUpperCase()} can’t move` : whyNot({ tiles: [t] }, this.units));
  }
  #menu(acts, x, y) {
    const entries = menuAt(acts);
    if (entries.length === 1 && entries[0].kind === 'wait') { this.#done(entries[0].actions[0]); return; }
    this.#open(x, y, entries.map((m) => [m.label, () => {
      const aims = new Map();
      for (const a of m.actions) { const p = pickTile(a), k = p && at(...p); if (k) aims.set(k, [...(aims.get(k) ?? []), a]); }
      if (aims.size < 2) { this.#done(m.actions[0]); return; }
      this.aim = aims; this.#marks(); say('Now the target.');
    }]));
  }
  /** A menu beside the tile; on a phone, along the bottom (chat-plays.css). */
  #open(x, y, items) {
    const m = $('menu'), c = svgBoard().getScreenCTM(), f = frameBox(), px = (i) => f.left + c.e + c.a * TILE * i, py = (j) => f.top + c.f + c.d * TILE * j;
    m.replaceChildren(...items.map(([label, run, note]) => el('button', { type: 'button', role: 'menuitem', onclick: () => { m.hidden = true; run(); } }, el('span', { textContent: label }), ...(note ? [el('small', { textContent: note })] : []))));
    m.hidden = false;
    const w = m.offsetWidth, h = m.offsetHeight, right = px(x + 1) + 6;
    m.style.left = `${Math.max(4, right + w > innerWidth - 4 ? px(x) - 6 - w : right)}px`; m.style.top = `${Math.max(4, Math.min(py(y), innerHeight - h - 4))}px`;
  }
  #marks() {
    this.layer?.remove(); this.layer = null; dim(!!this.on);
    const svg = svgBoard(), under = viewer()?.board?.layers?.marks;
    if (!this.on || !svg || !under) return;
    const g = this.layer = svg.ownerDocument.createElementNS(SVG, 'g');
    const put = (k, more) => { const [x, y] = k.split(',').map(Number), r = svg.ownerDocument.createElementNS(SVG, 'rect'); for (const [n, v] of Object.entries({ x: x * TILE + 1, y: y * TILE + 1, width: TILE - 2, height: TILE - 2, rx: 6, ...more })) r.setAttribute(n, v); g.append(r); };
    if (this.aim) for (const k of this.aim.keys()) put(k, FOE);
    else { for (const k of movesByDest(this.legal, this.on).keys()) put(k, GO); for (const k of attackTargets(this.legal, this.on).keys()) put(k, FOE); }
    put(at(...spot(this.on)), { fill: 'none', stroke: '#fff', 'stroke-width': 3 });
    under.append(g);
  }
}
