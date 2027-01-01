// The league (server/league.py): /league is the list, /league/ID one bot's page, /league/season/2027-01 a season's final standings.
// Bots' names, authors and notes are other people's words: they only ever become text.
import { against, chart, day, el, heading, lastDay, link, monthText, progress, rating, short } from './ladder.js';
import { backText, needsText, versionHistory } from './versions.js';

const API = '/league/api', RULES = 'https://github.com/collinjackson/battle-lab/blob/main/docs/league.md';
export const replayOf = (g) => `/replay?game=${encodeURIComponent(`${API}/game/${g.id}-${g.attempt}/replay.json`)}&kind=arena`;
/** "Bramble won on day 14", "Bramble won on properties at the day limit (26-19)", "Bramble won: copper-kettle failed". */
export function resultText(g) {
  const name = (n) => g.seats[n - 1].name;
  if (g.forfeit) return `${name(g.winner)} won: ${name(g.forfeit)} ${g.failed === 'no_answer' ? 'stopped answering' : 'failed'}${g.unsigned ? ' (Battle Lab’s word: its loader signed no proof)' : ''}`;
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

const page = (x) => `/league/${encodeURIComponent(x.id)}`;
const named = (x) => (x.gone ? x.name : link(page(x), x.name));
const gameItem = (g) => el('li', {}, link(replayOf(g), g.map), `: ${[resultText(g), ...lateText(g)].join('. ')}`, el('br'),
  el('small', {}, ...g.seats.flatMap((s, i) => [i ? ' vs ' : '', named(s), ` (${s.co}, ${s.version})`]), ` · ${short(g.at)}`));
const games = (list) => el('ul', { className: 'games' }, ...list.map(gameItem));
const table = (...bodies) => el('table', {}, el('thead', {}, el('tr', {}, el('th', { className: 'rank', textContent: '#' }), el('th', { textContent: 'Bot' }), el('th', { className: 'num', textContent: 'Rating' }), el('th', { className: 'num', textContent: 'Games' }))), ...bodies);

/** What the check beside a verified bot says, or null. */
export const verified = (r) => (r.proven ? `Verified: this bot picks its own moves. ${r.proven.proven} of ${r.proven.asked} random turns proven.` : { open: 'Verified: this bot picks its own moves. Its code is open source.', sealed: 'Verified: this bot picks its own moves. Its code stays private.' }[r.kind] ?? null);
const check = (r) => (verified(r) ? el('span', { className: 'check', role: 'img', ariaLabel: verified(r), title: verified(r), textContent: '✓' }) : '');

// all: everyone with a rating (server/practice.py, ratings()), to split by kind if that's ever needed; or null. d: the league, or null while it isn't open.
function list(all, d) {
  const row = (r, i) => el('tr', {}, el('td', { className: 'rank', textContent: r.rating == null ? '' : i + 1 }),
    el('td', { className: 'who' }, el('strong', {}, r.page ? link(r.page.split('/').map(encodeURIComponent).join('/'), r.name) : r.name), check(r), el('small', { textContent: [r.author, r.league, r.version, r.rating == null ? '' : placing(r), r.provisional ? 'provisional' : '', r.inactive ? 'inactive' : r.off ? 'on a break' : ''].filter(Boolean).join(' · ') })),
    ...(r.rating == null ? [el('td', { className: 'num', colSpan: 2, textContent: `${r.placement[0]} of ${r.placement[1]} games` })] : [rating(r), el('td', { className: 'num', textContent: r.games ?? '' })]));
  const rows = all?.rows ?? d.rows.map((r) => ({ ...r, page: page(r) }));
  return [el('h2', { textContent: d ? 'League' : 'Ratings' }),
    el('p', {}, el('span', { className: 'check', ariaHidden: 'true', textContent: '✓' }), ` Verified: it picks its own moves. ${rows.some((r) => r.proven) ? 'It runs on Battle Lab’s machines with no internet, or proves random turns.' : 'It runs on Battle Lab’s machines with no internet.'}`, rows.some((r) => !verified(r)) ? ' The others run on their authors’ computers, and we can’t check who picks their moves.' : ''),
    d ? el('p', {}, link(RULES, 'Rules', { target: '_blank', rel: 'noopener' })) : '',
    d?.season ? el('h3', { textContent: `${monthText(d.season)} season, until ${lastDay(d.season)}` }) : '',
    rows.length ? table(el('tbody', {}, ...rows.map(row))) : el('p', { textContent: 'No bots yet.' }),
    ...(d?.games.length ? [el('h3', { textContent: 'Latest games' }), games(d.games)] : []),
    ...(d?.next.length ? [el('h3', { textContent: 'Next games' }), el('ul', { className: 'games' }, ...d.next.map((g) => el('li', { textContent: `${g.map}: ${g.seats.map((s) => `${s.name} (${s.co})`).join(' vs ')}` })))] : []),
    ...(d?.seasons.length ? [el('h3', { textContent: 'Past seasons' }), el('p', { className: 'seasons' }, ...d.seasons.map((x) => link(`/league/season/${x}`, monthText(x))))] : [])];
}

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

function bot(d) {
  const figure = (value, small, label) => el('div', {}, el('b', {}, String(value), small ? el('small', { textContent: ` ${small}` }) : ''), el('span', { textContent: label }));
  const up = progress(d);
  return [el('p', {}, link('/league', '← League')),
    el('div', { className: 'top' }, el('h2', { textContent: d.name }), el('span', { className: 'tag up', textContent: 'Verified', title: verified(d) }), d.off ? el('span', { className: 'tag', textContent: 'On a break' }) : ''),
    el('p', { className: 'muted' }, `By ${d.author} · ${d.kind === 'sealed' ? 'its code stays private' : 'open source'}`, d.source ? ' · ' : '', d.source ? link(d.source, 'Source ↗', { target: '_blank', rel: 'nofollow ugc noopener' }) : ''),
    el('div', { className: 'figures' }, ...(d.rating == null ? [] : [figure(d.rating, d.pm ? `±${d.pm}` : '', 'rating')]), ...(d.placement ? [figure(`${d.placement[0]} of ${d.placement[1]}`, '', 'placement games')] : []),
      ...(d.league ? [figure(d.league, '', 'league')] : []), figure(d.version, '', 'version')),
    up ? el('div', { className: 'progress' }, el('div', { className: 'bar', ariaHidden: 'true' }, el('i', { style: `width:${up.percent}%` })), el('p', { textContent: `${d.outlook.next.name} at ${d.outlook.next.at}` })) : '',
    ...[needsText(d), backText(d)].filter(Boolean).map((t) => el('p', { textContent: t })),
    d.outlook?.track ? el('p', { className: 'track', textContent: `On track to start next season in ${d.outlook.track}` }) : '',
    d.alone ? el('p', { className: 'muted', textContent: `The nearest bot is ${d.alone} points away, so this one plays about 2 games a day.` }) : '',
    ...(d.history.length > 1 ? [el('h3', { textContent: d.changes.length > 1 ? 'Rating, with each new version' : 'Rating' }), chart(d)] : []),
    ...(d.opponents.length ? [el('h3', { textContent: 'Won and lost against' }), el('ul', { className: 'against' }, ...d.opponents.map((o) => el('li', {}, named(o), ` ${against(o)}`)))] : []),
    ...versionHistory(d.log),
    ...(d.sealed ? [el('h3', { textContent: 'Its private code, sealed' }), el('ul', { className: 'versions sealed' }, ...[['Commitment', d.sealed.commitment], ['Ciphertext', d.sealed.ciphertext], ['Loader', d.sealed.loader], ['Sealed', d.sealed.since]].map(([k, v]) => el('li', {}, el('strong', { textContent: k }), ` ${v}`)))] : []),
    ...(d.past.length ? [el('h3', { textContent: 'Past seasons' }), el('ul', { className: 'games' }, ...d.past.map((x) => el('li', {}, link(`/league/season/${x.season}`, monthText(x.season)), `: ${x.league ? `${x.league}, ` : ''}place ${x.place} of ${x.of}`)))] : []),
    ...(d.recent.length ? [el('h3', { textContent: 'Games' }), games(d.recent)] : [])];
}

async function main(app) {
  const old = /^\/league\/season\/(\d{4}-\d\d)\/?$/.exec(location.pathname)?.[1], id = !old && /^\/league\/([^/]+)\/?$/.exec(location.pathname)?.[1];
  const say = (text) => app.replaceChildren(el('h2', { textContent: 'League' }), el('p', { textContent: text }));
  let r, d, all = null;
  try {
    r = await fetch(old ? `${API}/season/${old}.json` : id ? `${API}/bot/${id}.json` : `${API}/league.json`, { cache: 'no-store' });
    d = r.ok ? await r.json() : null;
    if (!old && !id) { const a = await fetch('/playtest/api/ratings.json', { cache: 'no-store' }); all = a.ok ? await a.json() : null; }
  } catch { return say('Battle Lab can’t be reached. Reload the page to try again.'); }
  if (!d && !all) return say(r.status !== 404 ? 'Battle Lab can’t be reached. Reload the page to try again.' : old ? 'There are no standings for that season.' : id ? 'No bot by that name is in the league.' : 'The league isn’t open.');
  if (id) document.title = `Battle Lab · ${d.name}`;
  if (old) document.title = `Battle Lab · League, ${monthText(old)}`;
  app.replaceChildren(...(old ? season(d) : id ? bot(d) : list(all, d)));
}
if (typeof document !== 'undefined' && document.getElementById('league')) main(document.getElementById('league'));
