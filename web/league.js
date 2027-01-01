// The league (server/league.py): /league is the list (league-home.js), /league/season/2027-01 a season's final standings. /league/ID leads to the bot's profile (bot.js).
// Bots' names, authors and notes are other people's words: they only ever become text.
import { day, el, heading, link, monthText, rating } from './ladder.js';

const API = '/league/api';
export const replayOf = (g) => `/replay?game=${encodeURIComponent(`${API}/game/${g.id}-${g.attempt}/replay.json`)}&kind=arena`;
/** "Bramble won on day 14", "Bramble won on properties at the day limit (26-19)", "Bramble won: copper-kettle failed". */
export function resultText(g) {
  const name = (n) => g.seats[n - 1].name;
  if (g.forfeit) return `${name(g.winner)} won: ${name(g.forfeit)} ${g.failed === 'no_answer' ? 'stopped answering' : g.failed === 'left' ? 'left' : 'failed'}${g.unsigned ? ' (Battle Lab’s word: its loader signed no proof)' : ''}`;
  if (g.fuel) return `${name(g.winner)} won: ${name(3 - g.winner)} ran out of fuel`;
  if (g.time) return `${name(g.winner)} won: ${name(3 - g.winner)} ran out of time (${g.time} minutes)`;
  if (g.limit) {
    const n = g.limit.props, count = n ? ` (${(g.winner === 2 ? [n[1], n[0]] : n).join('-')})` : '';
    return g.winner ? `${name(g.winner)} won on properties at the day limit${count}` : `draw at the day limit: same number of properties${count}`;
  }
  return `${g.winner ? `${name(g.winner)} won` : 'draw'}${g.day ? ` on day ${g.day}` : ''}`;
}
/** ["copper-kettle gave no answer on 5 of its turns"], for each bot whose loader had to end turns for it, the winner too. */
export const lateText = (g) => Object.entries(g.late ?? {}).map(([n, turns]) => `${g.seats[n - 1].name} gave no answer on ${turns} of its turns`);
/** "placement 2 of 6", for a bot with a new version or in a new season too. */
export const placing = (r) => (r.placement ? `placement ${r.placement[0]} of ${r.placement[1]}` : '');

const page = (x) => `/bots/${encodeURIComponent(x.id)}`;
const named = (x) => (x.gone ? x.name : link(page(x), x.name));
const table = (...bodies) => el('table', {}, el('thead', {}, el('tr', {}, el('th', { className: 'rank', textContent: '#' }), el('th', { textContent: 'Bot' }), el('th', { className: 'num', textContent: 'Rating' }), el('th', { className: 'num', textContent: 'Games' }))), ...bodies);

function season(d) {
  const row = (r) => el('tr', {}, el('td', { className: 'rank', textContent: r.place ?? '' }),
    el('td', { className: 'who' }, el('strong', {}, named(r)), el('small', { textContent: [r.author, ...r.versions.map((v) => v.label)].filter(Boolean).join(' · ') }),
      r.moved ? el('small', { className: r.moved, textContent: `${r.moved === 'up' ? '▲ up' : '▼ down'} to ${r.next}` }) : ''),
    rating(r), el('td', { className: 'num', textContent: r.games }));
  const placed = d.rows.filter((r) => r.place), idle = d.rows.filter((r) => !r.place), parts = d.leagues.map((x) => [x.name, placed.filter((r) => r.league === x.name)]);
  if (idle.length) parts.push([`Inactive: under ${d.active} games`, idle]);
  return [el('p', {}, link('/league', '← League')), el('h2', { textContent: monthText(d.season) }), el('p', { className: 'muted', textContent: `Final standings, ${day(d.ended)}.` }),
    table(...parts.filter(([, rows]) => rows.length).map(([name, rows]) => el('tbody', {}, heading(name), ...rows.map(row))))];
}

async function main(app) {
  const old = /^\/league\/season\/(\d{4}-\d\d)\/?$/.exec(location.pathname)?.[1], id = !old && /^\/league\/([^/]+)\/?$/.exec(location.pathname)?.[1];
  if (id) { location.replace(`/bots/${id}`); return; }
  const say = (text) => app.replaceChildren(el('h2', { textContent: 'League' }), el('p', { textContent: text }));
  if (!old) return (await import('./league-home.js')).start(app, say);
  let r, d;
  try {
    r = await fetch(`${API}/season/${old}.json`, { cache: 'no-store' });
    d = r.ok ? await r.json() : null;
  } catch { return say('Battle Lab can’t be reached. Reload the page to try again.'); }
  if (!d) return say(r.status === 404 ? 'There are no standings for that season.' : 'Battle Lab can’t be reached. Reload the page to try again.');
  document.title = `Battle Lab · League, ${monthText(old)}`;
  app.replaceChildren(...season(d));
}
if (typeof document !== 'undefined' && document.getElementById('league')) main(document.getElementById('league'));
