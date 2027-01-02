// The screen of "Chat plays" (docs/chat-plays.md): the board in libaw's viewer, the letters and numbers around it, the vote's list and clock. The stream's page
// (chat-plays.js) and the viewers' (chat-plays-view.js) both draw with it.
import { spot } from './chat-plays-notation.js';

export const $ = (id) => document.getElementById(id);
export const el = (tag, props = {}, ...kids) => { const e = Object.assign(document.createElement(tag), props); e.append(...kids); return e; };
export const sleep = (ms) => new Promise((ok) => setTimeout(ok, ms));
const g = (n) => n.toLocaleString('en-US'), art = new URLSearchParams(location.search).get('art') === 'libaw' ? 'libaw' : 'awbw';

// ---- The board ----
export const TILE = 40, SVG = 'http://www.w3.org/2000/svg';
let frame = null, overlay = null;
export const svgBoard = () => frame?.contentDocument?.getElementById('board') ?? null;
export const frameBox = () => frame.getBoundingClientRect();
export const shown = () => !!frame;
export const viewer = () => frame?.contentWindow?.__replay;
/** Draws a turn (a storyboard) as it is at t. */
export async function showTurn(turn, t) {
  if (!frame) {
    const url = URL.createObjectURL(new Blob([JSON.stringify(turn)], { type: 'application/json' }));
    const p = new URLSearchParams({ capture: '1', embed: '1', power: '0', anim: '0', theme: 'dark', bg: '#14171d', tip: '0', pad: 'even', face: 'sides', art, water: `${location.origin}/awbw-water.json`, sb: url });
    frame = el('iframe', { title: 'The game', src: `/libaw/web/replay.html?${p}` });
    $('view').replaceChildren(frame);
    for (let i = 0; !viewer()?.ready; i++) { if (i > 400) throw new Error('The board didn’t load.'); await sleep(50); }
    URL.revokeObjectURL(url);
    new ResizeObserver(() => { rulers(); for (const ms of [60, 400]) setTimeout(rulers, ms); }).observe($('view'));   // the frame's board follows a moment later
  } else await viewer().update(turn, t);
  viewer().renderAt(Math.min(t, viewer().duration)); rulers();
}
/** The column letters and row numbers, in line with the board's tiles. */
function rulers() {
  const svg = frame?.contentDocument?.getElementById('board'), m = svg?.getScreenCTM(), at = $('view').getBoundingClientRect(), box = $('view').parentElement.getBoundingClientRect(), s = viewer()?.start;
  if (!m || !s) return;
  const x = (i) => at.left - box.left + m.e + m.a * TILE * (i + 0.5), y = (j) => at.top - box.top + m.f + m.d * TILE * (j + 0.5);
  const top = y(0) - m.d * TILE * 0.5 - 13, left = x(0) - m.a * TILE * 0.5 - 15, put = (id, n, text, style) => { if ($(id).children.length !== n) $(id).replaceChildren(...Array.from({ length: n }, (_, i) => el('span', { textContent: text(i) }))); [...$(id).children].forEach((e, i) => Object.assign(e.style, style(i))); };
  put('cols', s.width, (i) => String.fromCharCode(65 + i), (i) => ({ left: `${x(i)}px`, top: `${Math.max(10, top)}px` }));
  put('rows', s.height, (j) => String(j + 1), (j) => ({ left: `${Math.max(10, left)}px`, top: `${y(j)}px` }));
  $('host').style.setProperty('--ar', s.width / (s.height + 1));
}
/** Over the board: the listed actions as arrows with their letters, and the tile's name on each unit that can still move and each Base that can build. */
export function draw(options, position) {
  const doc = frame?.contentDocument, svg = doc?.getElementById('board');
  if (!svg) return;
  overlay?.remove();
  overlay = doc.createElementNS(SVG, 'g');
  const put = (tag, a, text) => { const e = doc.createElementNS(SVG, tag); for (const [k, v] of Object.entries(a)) e.setAttribute(k, v); if (text != null) e.textContent = text; overlay.append(e); return e; };
  const mid = (t) => spot(t).map((v) => (v + 0.5) * TILE), write = (x, y, size, fill, text) => put('text', { x, y: y + size * 0.35, 'font-size': size, 'font-weight': 800, 'font-family': 'system-ui, sans-serif', 'text-anchor': 'middle', fill }, text);
  if (position) {
    const ready = new Set(position.actions.filter((a) => a.from && (a.kind === 'build' || a.then !== 'delete')).map((a) => a.from));
    for (const t of ready) { const [x, y] = mid(t); put('rect', { x: x - 18, y: y + 5, width: 36, height: 16, rx: 4, fill: '#000', opacity: 0.75 }); write(x, y + 13, 15, '#fff', t.toUpperCase()); }
  }
  const taken = new Map();
  for (const o of [...options].reverse()) {
    const a = o.action;
    if (!a?.from) continue;
    const color = o.votes ? (o === options[0] ? '#7dffb2' : '#ffffff') : '#c9ced8', from = mid(a.from), to = mid(a.to), aim = a.target && mid(a.target);
    const arrow = (p, c, stroke, dash) => {
      const d = Math.hypot(c[0] - p[0], c[1] - p[1]) || 1, u = [(c[0] - p[0]) / d, (c[1] - p[1]) / d], tip = [c[0] - u[0] * 6, c[1] - u[1] * 6], back = [tip[0] - u[0] * 11, tip[1] - u[1] * 11];
      for (const [w, s] of [[7, '#000'], [4, stroke]]) put('line', { x1: p[0], y1: p[1], x2: back[0], y2: back[1], stroke: s, 'stroke-width': w, 'stroke-linecap': 'round', ...(dash && w === 4 ? { 'stroke-dasharray': '7 7' } : {}) });
      put('path', { d: `M${tip}L${back[0] - u[1] * 9},${back[1] + u[0] * 9}L${back[0] + u[1] * 9},${back[1] - u[0] * 9}Z`, fill: stroke, stroke: '#000', 'stroke-width': 1.5 });
    };
    if (a.to !== a.from) arrow(from, to, color, !o.votes);
    if (aim) arrow(to, aim, '#ff5a46', !o.votes);
    if (o.letter) { const n = taken.get(a.to) ?? 0, x = to[0] + 12 - 24 * (n % 2), y = to[1] - 11 - 22 * (n >> 1); taken.set(a.to, n + 1); put('circle', { cx: x, cy: y, r: 13, fill: color, stroke: '#000', 'stroke-width': 2 }); write(x, y, 18, '#14171d', o.letter.toUpperCase()); }
  }
  svg.append(overlay);
}

/** Fainter arrows while somebody picks a move. */
export const dim = (on) => overlay?.setAttribute('opacity', on ? 0.25 : 1);
export const clear = () => overlay?.remove();
/** For another game, which may be on another map. */
export function newBoard() { frame?.remove(); frame = null; $('cols').replaceChildren(); $('rows').replaceChildren(); }

export function header([a, b], p) {
  $('name-a').textContent = a; $('name-b').textContent = b; $('day').textContent = `Day ${p.day} of 30`;
  p.players.forEach((x, i) => { const e = $(i ? 'side-b' : 'side-a'); e.textContent = `${g(x.funds)} G · ${x.units} ${x.units === 1 ? 'unit' : 'units'} · ${x.properties} ${x.properties === 1 ? 'property' : 'properties'}`; e.classList.toggle('now', p.seat === x.id); });
}
/** The vote's list, and its arrows on the board. options: [{letter, text, votes, by, action}]. onPick(option): a tap on one. */
export function list(options, position, onPick = null) {
  $('list').replaceChildren(...options.map((o, i) => {
    const li = el('li', { className: `${o.votes ? '' : 'idea'}${!i && o.votes ? ' first' : ''}` }, el('span', { className: 'l', textContent: o.letter?.toUpperCase() ?? '' }),
      el('span', {}, o.text, ...(o.by ? [el('small', { textContent: o.by })] : [])), el('span', { className: 'n', textContent: o.votes || '' }));
    if (onPick && o.letter) { Object.assign(li, { tabIndex: 0, role: 'button', onclick: () => onPick(o), onkeydown: (e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); onPick(o); } } }); li.classList.add('pickable'); }
    return li;
  }));
  draw(options, position);
}
export function clock(phase, left = null, share = 0) {
  if ($('phase').textContent !== phase) $('phase').textContent = phase;
  const n = left == null ? '' : String(Math.max(0, Math.ceil(left)));
  if ($('left').textContent !== n) $('left').textContent = n;
  const w = `${Math.round(100 * Math.min(1, Math.max(0, share)))}%`;
  if ($('bar').style.width !== w) $('bar').style.width = w;
}
/** What was played last. past: [{who, text, result}]. */
export function history(past) { $('past').replaceChildren(...past.map((x) => el('li', {}, el('b', { textContent: x.who }), ` ${x.text}`, ...(x.result ? [el('small', { textContent: x.result })] : [])))); }
