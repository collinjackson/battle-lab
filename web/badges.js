// A bot's badges (which ones: server/badges.py): their art, names and texts, for the League, the bots' pages and wherever else a bot is listed.
// Our own pixel art: 15x15 with the corners cut, an 11x11 glyph in the middle. "#" is white, "o" a light.
import { el } from './ladder.js';

const GREEN = ['#1f9d57', '#0f5132', '#55cf8b'];        // fill, edge, top. Lab-run and Proofs share it: either one makes a bot verified
export const BADGES = {
  hosted: { name: 'Lab-run', text: 'Runs on Battle Lab’s machines. Counts as verified.', colors: GREEN, glyph: [       // the dish of our icon (web/favicon.svg)
    '...........', '..#....oo..', '..##...oo..', '..###.#....', '..####.....', '...####....', '....####...', '....##.##..', '....##.....', '...####....', '.########..'] },
  proofs: { name: 'Proofs', text: 'Proves its turns. Counts as verified.', colors: GREEN, glyph: [
    '...........', '...........', '..#########', '.##########', '.#..##..##.', '....##..##.', '....##..##.', '...##...##.', '...##...##.', '..##....###', '...........'] },
  committed: { name: 'Committed', text: 'Its code’s ID was published before its games.', colors: ['#3f7fd0', '#1d3f73', '#86b5ee'], glyph: [
    '...........', '###########', '#....#....#', '#.#####...#', '#.#.#.#.###', '#.#####...#', '#.#...#.###', '#.#####...#', '###########', '...........', '...........'] },
  web: { name: 'Web', text: 'Runs in a browser (WebAssembly).', colors: ['#8a5cd6', '#45257d', '#bd9bf0'], glyph: [
    '...#####...', '.##.#.#.##.', '.#########.', '#..#...#..#', '#..#...#..#', '###########', '#..#...#..#', '#..#...#..#', '.#########.', '.##.#.#.##.', '...#####...'] },
};
const ORDER = Object.keys(BADGES), SIDE = 15, NS = 'http://www.w3.org/2000/svg';
const known = (list) => ORDER.filter((k) => list?.includes(k));

/** {color: path data} of a badge's picture. */
export function art(key) {
  const { colors: [fill, edge, top], glyph } = BADGES[key], last = SIDE - 1, out = {};
  for (let y = 0; y < SIDE; y++) for (let x = 0; x < SIDE; x++) {
    if (x % last === 0 && y % last === 0) continue;
    const c = { '#': '#ffffff', o: '#ffe38a' }[glyph[y - 2]?.[x - 2]] ?? (x % last === 0 || y % last === 0 ? edge : y === 1 ? top : fill);
    out[c] = `${out[c] ?? ''}M${x} ${y}h1v1h-1z`;
  }
  return out;
}
export function badgeIcon(key, size = SIDE) {
  const make = (tag, attrs) => { const e = document.createElementNS(NS, tag); for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v); return e; };
  const svg = make('svg', { width: size, height: size, viewBox: `0 0 ${SIDE} ${SIDE}`, 'shape-rendering': 'crispEdges', 'aria-hidden': 'true' });
  svg.append(...Object.entries(art(key)).map(([fill, d]) => make('path', { fill, d })));
  return svg;
}

/** Whether a bot with these badges picks its own moves, as far as can be checked. */
export const isVerified = (list) => known(list).some((k) => k === 'hosted' || k === 'proofs');
/** [[key, name, text]] of a bot's badges. proven: {"proven", "asked"}, its random turns. */
export const badgeTexts = (list, proven) => known(list).map((k) => [k, BADGES[k].name, `${BADGES[k].text}${k === 'proofs' && proven ? ` ${proven.proven} of ${proven.asked} random turns proven.` : ''}`]);

const lines = (texts) => texts.map(([k, name, text]) => el('div', {}, badgeIcon(k, 30), el('p', {}, el('b', { textContent: name }), ` ${text}`)));
/** GitHub's own mark, as its files come: black on a light page, white on a dark one (lab.css shows one of them). */
const mark = (size) => ['black', 'white'].map((c) => el('img', { className: `on-${c === 'black' ? 'light' : 'dark'}`, src: `/github-mark-${c}.svg`, alt: '', style: `height:${size}px` }));
/** What each badge means, for under a list. */
export const badgeKey = () => el('div', { className: 'badge-key' }, ...lines(badgeTexts(ORDER)),
  el('div', {}, el('span', { className: 'repo' }, ...mark(22)), el('p', {}, el('b', { textContent: 'GitHub' }), ' Its code is in a public repository. The mark beside a name links to it.')));

/** The link to a bot's repository on GitHub, for after its badges: GitHub's own mark, as its files come (docs/sources.md), black on a light page and white on a dark one.
 * GitHub's rules allow no other color or drawing of it, and no badge or tile around it. '' for any other address. */
export function repoLink(url, name, size = SIDE) {
  if (!/^https:\/\/github\.com\/[\w.-]+\/[\w.-]+$/.test(url ?? '')) return '';
  return el('a', { className: 'repo', href: url, target: '_blank', rel: 'nofollow ugc noopener', title: `${name} on GitHub`, ariaLabel: `${name} on GitHub` },
    ...mark(size));
}

/** Whose bot it is. For one that runs here, whoever submitted it may not have written it: its repository's owner comes first. "ann", or "cat, submitted by ann". */
export function author({ author, submitted, repo }) {
  const owner = submitted && /^https:\/\/github\.com\/([\w.-]+)\//.exec(repo ?? '')?.[1];
  return !submitted ? author ?? '' : owner?.toLowerCase() === author?.toLowerCase() ? owner : `${owner ? `${owner}, ` : ''}submitted by ${author}`;
}

// One explanation for the whole page: the lists around it are drawn again while it shows.
let tip, from, held;
function hide() { tip?.remove(); from = null; held = false; }
function show(button, texts) {
  if (!tip) {
    tip = el('div', { className: 'badge-tip', ariaHidden: 'true' });        // the button says the same
    document.addEventListener('pointerdown', (e) => { if (from && !from.contains(e.target) && !tip.contains(e.target)) hide(); });
    document.addEventListener('keydown', (e) => { if (e.key === 'Escape') hide(); });
    addEventListener('scroll', hide, { passive: true, capture: true });
    addEventListener('resize', hide);
  }
  from = button;
  tip.replaceChildren(...lines(texts));
  document.body.append(tip);
  const at = button.getBoundingClientRect(), { width, height } = tip.getBoundingClientRect(), { clientWidth: w, clientHeight: h } = document.documentElement;
  tip.style.left = `${Math.max(8, Math.min(at.left, w - width - 8))}px`;
  tip.style.top = `${at.bottom + 4 + height > h ? Math.max(8, at.top - height - 4) : at.bottom + 4}px`;
}

/** A bot's badges: one button, which explains them on hover, focus and tap. '' without any. */
export function badges(list, { size = SIDE, proven } = {}) {
  const texts = badgeTexts(list, proven);
  if (!texts.length) return '';
  const b = el('button', { type: 'button', className: 'badges', ariaLabel: texts.map(([, name, text]) => `${name}: ${text}`).join(' ') }, ...texts.map(([k]) => badgeIcon(k, size)));
  b.onpointerenter = (e) => { if (e.pointerType === 'mouse' && !held) show(b, texts); };
  b.onpointerleave = (e) => { if (e.pointerType === 'mouse' && !held) hide(); };
  b.onfocus = () => { if (b.matches(':focus-visible')) show(b, texts); };
  b.onblur = hide;
  b.onclick = () => { if (held && from === b) hide(); else { show(b, texts); held = true; } };
  return b;
}
