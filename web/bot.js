// A bot's practice games (/bots/NAME; server/practice.py): what it won and lost against Battle Lab's bots, version by version.
// Bot names, version labels and notes are other people's words: they only ever become text.
import { count, replayOf, versionText } from './ladder.js';

/** What a practice game came to, in words. winner: a seat, 1 or 2. */
export function gameText(g) {
  if (g.left && g.winner) return `${g.seats[g.winner - 1].name} won, ${g.seats[2 - g.winner].name} left`;
  if (g.left) return `not finished, ${g.seats.find((s) => !s.ours).name} left`;
  return `${g.winner ? `${g.seats[g.winner - 1].name} won` : 'draw'}${g.day ? ` on day ${g.day}` : ''}`;
}
/** "Rating 1812 ±220, provisional", or how far off it is. */
export const ratingText = (r) => (r.placement ? `${r.placement[0]} of ${r.placement[1]} games until it has a rating` : `Rating ${r.rating} ±${r.pm}${r.provisional ? ', provisional' : ''}${r.league ? `, ${r.league}` : ''}`);
/** "Get verified to enter A League.", when its rating is high enough for it. */
export const needsText = (r) => (r?.needs ? `${r.needs.step} to enter ${r.needs.league}.` : '');
/** An older version's results on one line: "FlakBot 53 1-11, Greedy 12-2 (1 drawn)". */
export const record = (list) => list.filter((x) => x.won + x.lost + x.drawn).map((x) => `${x.name} ${x.won}-${x.lost}${x.drawn ? ` (${x.drawn} drawn)` : ''}`).join(', ');

const day = (t, more = {}) => new Date(t * 1000).toLocaleDateString([], { month: 'short', day: 'numeric', ...more });
const el = (tag, props = {}, ...kids) => { const e = Object.assign(document.createElement(tag), props); e.append(...kids.flat().filter((k) => k != null && k !== '')); return e; };
const link = (href, text, more = {}) => el('a', { href, textContent: text, ...more });
const about = (v) => `since ${day(v.at, { year: 'numeric' })} · ${v.games ? count(v.games, 'game') : 'no games yet'}`;

const committed = (v) => (v.commitment ? el('p', { className: 'muted' }, `Committed on ${day(v.commitment.at, { year: 'numeric' })}: `, el('code', { textContent: v.commitment.value })) : '');

function table(list) {
  const left = list.some((x) => x.unfinished), heads = ['Won', 'Lost', 'Drawn', ...(left ? ['Unfinished'] : [])];
  return el('table', {}, el('thead', {}, el('tr', {}, el('th', { textContent: 'Against' }), ...heads.map((t) => el('th', { className: 'num', textContent: t })))),
    el('tbody', {}, ...list.map((x) => el('tr', {}, el('td', { className: 'who', textContent: x.name }), ...[x.won, x.lost, x.drawn, ...(left ? [x.unfinished] : [])].map((n) => el('td', { className: 'num', textContent: n }))))));
}

function page(d) {
  const [now, ...old] = d.versions, up = d.on && d.state === 'up';
  return [el('p', {}, link('/bots', '← Bots')),
    el('div', { className: 'top' }, el('h2', { textContent: d.name }), el('span', { className: 'tag', textContent: d.proven ? 'Verified' : d.rating ? 'Unverified' : 'Unranked' }), el('span', { className: `tag ${up ? 'up' : ''}`, textContent: !d.on ? 'Not playing' : up ? 'Online' : 'Offline' })),
    el('p', { className: 'muted' }, `By ${d.author}`, d.source ? ' · ' : '', d.source ? link(d.source, 'Source ↗', { target: '_blank', rel: 'nofollow ugc noopener' }) : ''),
    d.rating ? el('p', {}, el('strong', { textContent: ratingText(d.rating) })) : '',
    needsText(d.rating) ? el('p', { textContent: needsText(d.rating) }) : '',
    el('p', { textContent: d.proven ? `It runs on its author’s computer and picks its own moves: ${d.proven.proven} of ${d.proven.asked} random turns proven.` : d.rating ? 'It runs on its author’s computer, so we can’t check who picks its moves.' : 'Practice games against Battle Lab’s bots. It runs on its author’s computer, so its games aren’t rated.' }),
    d.rating ? el('p', {}, link('/league', 'All ratings')) : '',
    ...(now ? [el('h3', { textContent: now.label ? versionText(now.label) : 'Version not given' }), el('p', { className: 'muted', textContent: about(now) }), now.note ? el('p', { textContent: now.note }) : '', committed(now), now.against.length ? table(now.against) : '', el('p', { className: 'muted', textContent: 'A bot that stops answering can lose a game by its turns running out.' })] : [el('p', { textContent: 'No games yet.' })]),
    ...(old.length ? [el('h3', { textContent: 'Earlier versions' }), el('ul', { className: 'versions' }, ...old.map((v) => el('li', {},
      el('strong', { textContent: v.label ?? 'Version not given' }), ` · ${about(v)}`, v.note ? el('p', { textContent: v.note }) : null, committed(v), record(v.against) ? el('p', { className: 'muted', textContent: record(v.against) }) : null)))] : []),
    ...(d.recent.length ? [el('h3', { textContent: 'Games' }), el('ul', { className: 'games' }, ...d.recent.map((g) => el('li', {}, g.left ? g.map : link(replayOf(g), g.map), `: ${gameText(g)}`, el('br'),
      el('small', { textContent: `${g.seats.map((s) => `${s.name} (${s.co}${s.ours ? '' : `, ${versionText(s.version)}`})`).join(' vs ')} · ${day(g.at)}` }))))] : [])];
}

async function main(app) {
  const say = (title, text) => app.replaceChildren(el('h2', { textContent: title }), el('p', { textContent: text }), el('p', {}, link('/bots', '← Bots')));
  let r, d;
  try {
    r = await fetch(`/playtest/api/practice/${/^\/bots\/([^/]+)/.exec(location.pathname)?.[1]}.json`, { cache: 'no-store' });
    d = r.ok ? await r.json() : null;
  } catch { return say('Battle Lab can’t be reached', 'Reload the page to try again.'); }
  if (!d) return r.status === 404 ? say('No results', 'No bot by that name plays practice games.') : say('Battle Lab can’t be reached', 'Reload the page to try again.');
  document.title = `Battle Lab · ${d.name}`;
  app.replaceChildren(...page(d));
}
if (typeof document !== 'undefined' && document.getElementById('bot')) main(document.getElementById('bot'));
