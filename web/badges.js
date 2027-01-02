// A bot's badges (which ones: server/badges.py): their art, names and texts, for the League, the bots' pages and wherever else a bot is listed.
// Our own pixel art: 15x15 with the corners cut, an 11x11 glyph in the middle. "#" is white, "k" dark.
import { el } from './ladder.js';

const GREEN = ['#1f9d57', '#0f5132', '#55cf8b'];        // fill, edge, top. The three that make a bot verified share it
export const BADGES = {
  private: { name: 'Private', text: 'Private code that runs on Battle Lab’s machines. Counts as verified.', colors: GREEN, glyph: [       // sunglasses
    '...........', '...........', '...........', 'kkkkkkkkkkk', 'k#kkk.k#kkk', 'kk#kk.kk#kk', 'kkkkk.kkkkk', '.kkk...kkk.', '...........', '...........', '...........'] },
  wasm: { name: 'WebAssembly', text: 'A WebAssembly module that runs on Battle Lab’s machines. Counts as verified.', colors: GREEN, glyph: [
    '...#####...', '.##.#.#.##.', '.#########.', '#..#...#..#', '#..#...#..#', '###########', '#..#...#..#', '#..#...#..#', '.#########.', '.##.#.#.##.', '...#####...'] },
  proofs: { name: 'Proofs', text: 'Proves its turns. Counts as verified.', colors: GREEN, glyph: [
    '...........', '...........', '..#########', '.##########', '.#..##..##.', '....##..##.', '....##..##.', '...##...##.', '...##...##.', '..##....###', '...........'] },
  committed: { name: 'Committed', text: 'Its code’s ID was published before its games.', colors: ['#3f7fd0', '#1d3f73', '#86b5ee'], glyph: [
    '...........', '###########', '#....#....#', '#.#####...#', '#.#.#.#.###', '#.#####...#', '#.#...#.###', '#.#####...#', '###########', '...........', '...........'] },
};
const ORDER = Object.keys(BADGES), SIDE = 15, NS = 'http://www.w3.org/2000/svg';
/** The badges to show, of the server's list: a bot that we run is a WebAssembly module ("web") or private. */
const known = (list) => ORDER.filter((k) => (k === 'wasm' || k === 'private' ? list?.includes('hosted') && list.includes('web') === (k === 'wasm') : list?.includes(k)));

/** {color: path data} of a badge's picture. */
export function art(key) {
  const { colors: [fill, edge, top], glyph } = BADGES[key], last = SIDE - 1, out = {};
  for (let y = 0; y < SIDE; y++) for (let x = 0; x < SIDE; x++) {
    if (x % last === 0 && y % last === 0) continue;
    const c = { '#': '#ffffff', k: '#0b1f14' }[glyph[y - 2]?.[x - 2]] ?? (x % last === 0 || y % last === 0 ? edge : y === 1 ? top : fill);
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
export const isVerified = (list) => known(list).some((k) => k !== 'committed');
/** [[key, name, text]] of a bot's badges. proven: {"proven", "asked"}, its random turns. */
export const badgeTexts = (list, proven) => known(list).map((k) => [k, BADGES[k].name, `${BADGES[k].text}${k === 'proofs' && proven ? ` ${proven.proven} of ${proven.asked} random turns proven.` : ''}`]);

const lines = (texts) => texts.map(([k, name, text]) => el('div', {}, badgeIcon(k, 30), el('p', {}, el('b', { textContent: name }), ` ${text}`)));
/** GitHub's own mark, as its files come: black on a light page, white on a dark one (lab.css shows one of them). */
const mark = (size) => ['black', 'white'].map((c) => el('img', { className: `on-${c === 'black' ? 'light' : 'dark'}`, src: `/github-mark-${c}.svg`, alt: '', style: `height:${size}px` }));
/** What each badge means, for under a list. */
export const badgeKey = () => el('div', { className: 'badge-key' }, ...lines(ORDER.map((k) => [k, BADGES[k].name, BADGES[k].text])),
  el('div', {}, el('span', { className: 'repo' }, ...mark(22)), el('p', {}, el('b', { textContent: 'GitHub' }), ' Its code is in a public repository. The mark beside a name links to it.')));

/** The link to a bot's repository on GitHub, for after its badges: GitHub's own mark, as its files come (docs/sources.md), black on a light page and white on a dark one.
 * GitHub's rules allow no other color or drawing of it, and no badge or tile around it. '' for any other address. */
export function repoLink(url, name, size = SIDE) {
  if (!/^https:\/\/github\.com\/[\w.-]+\/[\w.-]+$/.test(url ?? '')) return '';
  return el('a', { className: 'repo', href: url, target: '_blank', rel: 'nofollow ugc noopener', title: `${name} on GitHub`, ariaLabel: `${name} on GitHub` },
    ...mark(Math.round(size * (SIDE - 2) / SIDE)));      // as tall as a badge without its dark edge, which can't be seen on a dark page
}

/** Whose bot it is. For one that runs here, whoever submitted it may not have written it: its repository's owner comes first. "ann", or "cat, submitted by ann". */
export function author({ author, submitted, repo }) {
  const owner = submitted && /^https:\/\/github\.com\/([\w.-]+)\//.exec(repo ?? '')?.[1];
  return !submitted ? author ?? '' : owner?.toLowerCase() === author?.toLowerCase() ? owner : `${owner ? `${owner}, ` : ''}submitted by ${author}`;
}

// The house bots' credits that name somebody by their GitHub account: in their projects' own repositories, or the port's.
const ON_GITHUB = ['Robosturm', 'TheMasterCreed', 'ThislsAUsername', 'hevol-awbw'];
const OURS = ['flakintelligence', 'claudepicks'];        // whose bots ours are, by their Twitch names (playtest.OUR_AUTHORS)
/** [[name, its page]] of the people behind a bot. own: somebody added it, signed in with Twitch, so its author is a Twitch name; submitted: and it runs here, from the repository of
 * somebody who may be another. Only the house bots' credits are ours, so only they are looked up by name. */
export function people({ author, own, submitted, repo }) {
  const twitch = (own || submitted || OURS.includes(author)) && /^\w{3,25}$/.test(author ?? '') ? [[author, `https://www.twitch.tv/${author}`]] : [];
  const owner = submitted && /^https:\/\/github\.com\/([\w.-]+)\//.exec(repo ?? '')?.[1];
  if (owner && owner.toLowerCase() !== author?.toLowerCase()) twitch.unshift([owner, `https://github.com/${owner}`]);
  return twitch.length || own || submitted ? twitch : ON_GITHUB.filter((n) => new RegExp(`(^|[ ,(])${n}($|[ ,)])`).test(author ?? '')).map((n) => [n, `https://github.com/${n}`]);
}
// Google's Material Symbols "open_in_new" (Apache-2.0).
const NEW = 'M200-120q-33 0-56.5-23.5T120-200v-560q0-33 23.5-56.5T200-840h280v80H200v560h560v-280h80v280q0 33-23.5 56.5T760-120H200Zm188-212-56-56 372-372H560v-80h280v280h-80v-144L388-332Z';
/** text, whose bot it is, as what to append: the names in it are links to their profiles. */
export function authorLink(text, b) {
  const out = [];
  let at = 0;
  for (const [i, name, url] of people(b).map(([n, u]) => [text.toLowerCase().indexOf(n.toLowerCase()), n, u]).filter(([i]) => i >= 0).sort((a, c) => a[0] - c[0])) {
    if (i < at) continue;
    const a = el('a', { className: 'person', href: url, target: '_blank', rel: 'nofollow ugc noopener', title: `${name} on ${url.includes('twitch') ? 'Twitch' : 'GitHub'}`, textContent: text.slice(i, i + name.length) });
    a.insertAdjacentHTML('beforeend', `<svg viewBox="0 -960 960 960" width="12" height="12" fill="currentColor" role="img" aria-label="opens in a new window"><path d="${NEW}"/></svg>`);
    out.push(text.slice(at, i), a);
    at = i + name.length;
  }
  return [...out, text.slice(at)].filter(Boolean);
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
