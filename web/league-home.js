// The League's home (/league; server/league_live.py): every rated bot, who is playing now, the latest results and the games waiting, kept up to date
// from one small feed. Bots' names and authors are other people's words: they only ever become text.
import { badgeKey, badges, isVerified, repoLink } from './badges.js';
import { boardPicture } from './board-picture.js';
import { pictureBox } from './bot-picture.js';
import { el, lastDay, link, monthText } from './ladder.js';
import { lateText, placing, resultText } from './league.js';

const FEED = '/league/api/live.json', EVERY_MS = 12000, MOVE_MS = 350;
const AWBW_ART = true;      // the cards' boards in AWBW's art; false: plain colored squares
const RULES = '/bots/guide#rated-games';
const still = () => matchMedia('(prefers-reduced-motion: reduce)').matches;
const href = (page) => page.split('/').map(encodeURIComponent).join('/');
const bot = (x) => (x.page ? link(href(x.page), x.name) : x.name);

/** "just now", "5 min ago", "3 h ago", "2 days ago". */
export function ago(at, now) {
  const m = Math.floor((now - at) / 60), h = Math.floor(m / 60), d = Math.floor(h / 24);
  return m < 1 ? 'just now' : h < 1 ? `${m} min ago` : d < 1 ? `${h} h ago` : `${d} ${d === 1 ? 'day' : 'days'} ago`;
}

/** The list as it is shown: [{name, line, rows: [row with "place"]}], a league at a time from the top; then the bots with no league, and those without a rating.
 * Until the league opens there are no leagues, and it is one list. */
export function groups(d) {
  const rated = d.rows.filter((r) => r.rating != null).sort((a, b) => b.rating - a.rating), names = new Set(d.leagues.map((x) => x.name));
  const out = d.leagues.map((x) => ({ ...x, rows: rated.filter((r) => r.league === x.name) })).filter((x) => x.rows.length), rest = rated.filter((r) => !names.has(r.league));
  const active = rest.filter((r) => !r.inactive), idle = rest.filter((r) => r.inactive), none = d.rows.filter((r) => r.rating == null);
  if (active.length) out.push({ name: out.length ? 'No league' : null, line: null, rows: active });
  let place = 0;
  for (const g of out) g.rows = g.rows.map((r) => ({ ...r, place: ++place }));
  if (none.length) out.push({ name: 'First games', line: null, rows: none });
  if (idle.length) out.push({ name: 'Inactive', line: null, rows: idle });
  return out;
}

/** {bot: [its games being played]}. */
export function playing(d) {
  const out = {};
  for (const g of d.playing) for (const s of g.seats) (out[s.key] ??= []).push(g);
  return out;
}

const FIXED = 'This rating never changes: every other rating is measured from it.';
const dot = () => el('i', { className: 'on', ariaHidden: 'true' });
const dayText = (g) => (g.day ? `day ${g.day}` : 'starting');

function row(r, games) {
  const live = (games ?? []).map((g) => { const text = ` ${g.day ? `Day ${g.day}` : 'Starting'} vs ${g.seats.find((s) => s.key !== r.key).name}`; return g.href ? el('a', { className: 'live', href: g.href }, dot(), text) : el('span', { className: 'live' }, dot(), text); });
  const note = [r.provisional ? 'provisional' : '', r.rating != null ? placing(r) : '', r.off ? 'on a break' : ''].filter(Boolean).join(', ');
  return el('li', { className: live.length ? 'bot playing' : 'bot' }, el('span', { className: 'place', textContent: r.place ?? '' }), pictureBox(r.picture, r.name, 48),
    el('div', { className: 'who' }, el('strong', {}, bot(r), ' ', badges(r.badges, r), repoLink(r.repo, r.name)), el('small', { className: 'by', textContent: r.author ?? '', title: r.author ?? '' }), ...live),
    el('div', { className: 'score' }, r.rating == null ? el('small', { textContent: `${r.placement[0]} of ${r.placement[1]} games` }) : [el('b', r.fixed ? { className: 'fixed', title: FIXED, textContent: r.rating } : { textContent: r.rating }), r.pm ? el('span', { className: 'pm', textContent: ` ±${r.pm}` }) : '', note ? el('small', { textContent: note }) : '']));
}

function card(g) {
  const seat = (s) => el('div', { className: 'seat' }, pictureBox(s.picture, s.name, 48), el('div', {}, el('strong', { textContent: s.name }), el('small', { textContent: [s.rating ?? 'no rating yet', s.co].filter(Boolean).join(' · ') })));
  const title = `Watch ${g.seats.map((s) => s.name).join(' vs ')}`;
  return el('li', { className: 'card match' }, g.board ? boardPicture(g.key, AWBW_ART ? g.scene : null, g.board) : '', el('div', { className: 'sides' }, ...g.seats.map(seat), el('p', {}, dot(), ` ${g.day ? `Day ${g.day}` : 'Starting'} · ${g.map}`)),
    g.href ? el('a', { className: 'cover', href: g.href, ariaLabel: `${title}, ${dayText(g)}` }) : '');
}

/** The Arena's own game: its bots have no rating here. */
function arenaCard(g) {
  return el('li', { className: 'card match arena' }, g.board ? boardPicture(g.key, AWBW_ART ? g.scene : null, g.board) : '', el('div', { className: 'sides' }, el('p', { className: 'muted' }, 'Arena, not rated'),
    ...g.seats.map((s) => el('div', { className: 'seat' }, el('div', {}, el('strong', { textContent: s.name }), el('small', { textContent: [s.engine, s.co].filter(Boolean).join(' · ') })))), el('p', {}, dot(), ` Day ${g.day} · ${g.map ?? ''}`)),
    el('a', { className: 'cover', href: g.href, ariaLabel: `Watch ${g.seats.map((s) => s.name).join(' vs ')} in the Arena, day ${g.day}` }));
}

function result(g, now) {
  const change = (s) => { const n = s.after != null && s.before != null ? s.after - s.before : 0; return !n ? '' : el('span', {}, `${s.name} ${s.after} `, el('b', { className: n > 0 ? 'up' : 'down', textContent: n > 0 ? `▲${n}` : `▼${-n}` })); };
  return el('li', { className: 'result' }, el('div', {}, link(g.href, [resultText(g), ...lateText(g)].join('. ')), el('small', {}, `${g.seats.map((s) => s.name).join(' vs ')} · ${g.map} · `, el('time', { textContent: ago(g.at, now) }))), el('div', { className: 'change' }, ...g.seats.map(change)));
}

/** Puts items [[key, data, make]] in the list: one that is as it was keeps its element (and its focus), one that moved slides, a new one fades in. */
function sync(list, items, moves = true) {
  const had = new Map([...list.children].map((c) => [c.dataset.key, c])), was = new Map([...had].map(([k, c]) => [k, c.getBoundingClientRect().top])), first = !had.size;
  const next = items.map(([key, data, make]) => {
    const text = JSON.stringify(data), old = had.get(key);
    if (old && old.data === text) return old;
    const e = make(); e.dataset.key = key; e.data = text;
    return e;
  });
  if (next.length !== list.children.length || next.some((e, i) => e !== list.children[i])) list.replaceChildren(...next);
  if (first || !moves || still()) return;
  for (const e of next) {
    const from = was.get(e.dataset.key), by = from == null ? 0 : from - e.getBoundingClientRect().top;
    if (from == null) e.animate([{ opacity: 0, transform: 'translateY(-12px)' }, { opacity: 1, transform: 'none' }], { duration: MOVE_MS, easing: 'ease-out' });
    else if (Math.abs(by) > 1) e.animate([{ transform: `translateY(${by}px)` }, { transform: 'none' }], { duration: MOVE_MS, easing: 'ease-out' });
  }
}

/** "A League opens with 6 verified bots." */
export const closedText = (x) => `${x.name} opens with ${x.bots} ${{ commitment: 'committed bots', verified: 'verified bots' }[x.need] ?? 'bots that we run or that prove every game'}.`;

export function page(d) {
  const lists = { bots: el('ol', { className: 'bots' }), playing: el('ul', { className: 'matches' }), results: el('ul', { className: 'results' }), next: el('ul', { className: 'next' }) };
  const part = (title, list, id) => el('section', { id, hidden: true }, el('h3', { textContent: title }), list);
  const parts = { playing: part('Playing now', lists.playing, 'now'), results: part('Latest results', lists.results), next: part('Next games', lists.next) };
  const count = el('a', { className: 'live count', href: '#now' }), notes = el('div'), key = el('details', { open: !matchMedia('(max-width: 899px)').matches }, el('summary', { textContent: 'What the badges mean' }), badgeKey()), foot = el('div', { className: 'muted foot' }, key, notes), when = el('p', { className: 'muted when' }), mine = link('/bots', 'Your bots', { className: 'btn', hidden: true });
  const past = el('p', { className: 'past' });
  const root = el('div', { className: 'home' },
    el('div', { className: 'head' }, el('div', {}, el('h2', { textContent: 'League' }), when), el('div', { className: 'acts' }, mine, link('/bots/new', 'Create bot', { className: 'btn go' }))),
    el('section', { className: 'board-list', ariaLabel: 'Leaderboard' }, count, lists.bots, foot),
    el('div', { className: 'side' }, parts.playing, parts.results, parts.next, el('p', { className: 'links' }, link('/bots/guide', 'Bot guide'), link(RULES, 'Rules', { target: '_blank', rel: 'noopener' })), past));
  function show(d) {
    const live = playing(d), now = d.at, G = groups(d);
    when.textContent = d.season ? `${monthText(d.season)} season, until ${lastDay(d.season)}` : '';
    mine.hidden = !d.mine;
    count.hidden = !d.playing.length;
    count.replaceChildren(dot(), ` ${d.playing.length} ${d.playing.length === 1 ? 'game' : 'games'} now`);
    sync(lists.bots, G.flatMap((g) => [...(g.name ? [[`league ${g.name}`, [g.name, g.line], () => el('li', { className: 'league' }, el('h3', { textContent: g.name }), g.line != null ? el('small', { textContent: `${g.line} and up` }) : '')]] : []), ...g.rows.map((r) => [r.key, [r, live[r.key]], () => row(r, live[r.key])])]));
    const fixed = d.rows.find((r) => r.fixed);
    notes.replaceChildren(...(fixed ? [el('p', { textContent: `Ratings compare bots on Battle Lab. ${fixed.name} is fixed at ${fixed.rating}. They aren’t AWBW ratings.` })] : []), ...(d.rows.some((r) => !isVerified(r.badges)) ? [el('p', { textContent: 'A bot without Lab-run or Proofs runs on its author’s computer, and we can’t check who picks its moves.' })] : []), ...d.closed.map((x) => el('p', { textContent: closedText(x) })));
    sync(lists.playing, [...d.playing.map((g) => [g.key, g, () => card(g)]), ...(d.arena ? [[d.arena.key, d.arena, () => arenaCard(d.arena)]] : [])]);
    sync(lists.results, d.games.map((g) => [g.key, g, () => result(g, now)]));
    lists.results.querySelectorAll('time').forEach((t, i) => { t.textContent = ago(d.games[i].at, now); });
    sync(lists.next, d.next.map((g) => [g.key, g, () => el('li', {}, el('span', { textContent: g.seats.map((s) => s.name).join(' vs ') }), el('small', { textContent: g.map }))]));
    parts.playing.hidden = !d.playing.length && !d.arena;
    parts.next.hidden = !d.next.length;
    parts.results.hidden = !d.games.length;
    past.replaceChildren(...(d.seasons.length ? ['Past seasons: ', ...d.seasons.flatMap((x, i) => [i ? ', ' : '', link(`/league/season/${x}`, monthText(x))])] : []));
  }
  show(d);
  return { root, show };
}

/** Keeps the page up to date: nothing is asked while the tab is hidden, and one look follows as it shows again. */
export async function start(app, say) {
  const ask = async () => { const r = await fetch(FEED, { cache: 'no-cache' }); return r.ok ? r.json() : r.status; };
  let d, timer, view;
  try { d = await ask(); } catch { d = 0; }
  if (typeof d === 'number') return say(d === 404 ? 'The league isn’t open.' : 'Battle Lab can’t be reached. Reload the page to try again.');
  view = page(d);
  app.replaceChildren(view.root);
  const again = () => { clearTimeout(timer); if (!document.hidden) timer = setTimeout(look, EVERY_MS); };
  async function look() {
    try { const x = await ask(); if (typeof x === 'object') view.show(x); } catch { /* the next look may work */ }
    again();
  }
  document.addEventListener('visibilitychange', () => { clearTimeout(timer); if (!document.hidden) look(); });
  again();
}
