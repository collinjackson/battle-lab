// The League's home (/league; server/league_live.py): every rated bot, who is playing now, the latest results and the games waiting, kept up to date
// from one small feed. Bots' names and authors are other people's words: they only ever become text.
import { author, authorLink, badgeKey, badges, isVerified, repoLink } from './badges.js';
import { boardPicture } from './board-picture.js';
import { pictureBox } from './bot-picture.js';
import { el, lastDay, link, monthText } from './ladder.js';
import { pick } from './rated-core.js';
import { lateText, placing } from './league.js';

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
 * Until the league opens there are no leagues, and it is one list. A bot on a break is left out unless it is still playing; its page stays. */
export function groups(d) {
  const live = playing(d), here = d.rows.filter((r) => !r.off || live[r.key]);
  const rated = here.filter((r) => r.rating != null).sort((a, b) => b.rating - a.rating), names = new Set(d.leagues.map((x) => x.name));
  const out = d.leagues.map((x) => ({ ...x, rows: rated.filter((r) => r.league === x.name) })).filter((x) => x.rows.length), rest = rated.filter((r) => !names.has(r.league));
  const active = rest.filter((r) => !r.inactive), idle = rest.filter((r) => r.inactive), none = here.filter((r) => r.rating == null);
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
  for (const g of d.playing ?? []) for (const s of g.seats) (out[s.key] ??= []).push(g);
  return out;
}

const FIXED = 'This rating never changes: every other rating is measured from it.';
const dot = () => el('i', { className: 'on', ariaHidden: 'true' });
const inArena = (g) => `/arena?game=${encodeURIComponent(g.key)}`;       // the featured game opens there (web/rated.js)
const dayText = (g) => (g.day ? `day ${g.day}` : 'starting');

/** The name before any credits: "Robosturm (Commander Wars), ported by someone" -> "Robosturm". The bot's page has all of it. */
export const shortAuthor = (s) => (s ?? '').split(/,| \(/)[0];

/** The pages of the list: [items] each, at most `room` bots to one. A league's heading is never the last thing on a page. */
export function pages(items, room) {
  const out = [[]];
  let bots = 0;
  items.forEach((x, i) => {
    const head = x[0].startsWith('league ');
    if (bots >= room || (head && bots >= room - 1)) { out.push([]); bots = 0; }
    out.at(-1).push(x);
    if (!head) bots++;
  });
  return out;
}
const WIDE = '(min-width: 900px)', ROW = 58, AROUND = 240;      // a row's height, and what stands above and below the rows
const roomFor = () => (matchMedia(WIDE).matches ? Math.max(6, Math.floor((innerHeight - AROUND) / ROW)) : 10);

function row(r, games, star) {
  const many = (games?.length ?? 0) > 1, live = many ? [el('a', { className: 'live', href: '#now' }, dot(), ` ${games.length} games now`)] : (games ?? []).map((g) => { const text = ` ${g.day ? `Day ${g.day}` : 'Starting'} vs ${g.seats.find((s) => s.key !== r.key).name}`; return g.href ? el('a', { className: 'live', href: g.key === star ? inArena(g) : g.href }, dot(), text) : el('span', { className: 'live' }, dot(), text); });
  const note = [r.rating != null ? placing(r) : '', r.off ? 'on a break' : ''].filter(Boolean).join(', ');
  return el('li', { className: live.length ? 'bot playing' : 'bot' }, el('span', { className: 'place', textContent: r.place ?? '' }), pictureBox(r.picture, r.name, 48),
    el('div', { className: 'who' }, el('strong', {}, bot(r), ' ', badges(r.badges, r), repoLink(r.repo, r.name)), el('small', { className: 'by' }, el('span', {}, ...authorLink(r.submitted ? author(r) : shortAuthor(r.author), { ...r, own: r.kind === 'own' })), ...live)),
    el('div', { className: 'score' }, r.rating == null ? el('small', { textContent: `${r.placement[0]} of ${r.placement[1]} games` }) : [el('b', r.fixed ? { className: 'fixed', title: FIXED, textContent: r.rating } : { textContent: r.rating }), r.pm ? el('span', { className: 'pm', title: r.provisional ? 'Provisional: it can still move a lot' : '', textContent: ` ±${r.pm}` }) : '', note ? el('small', { textContent: note }) : '']));
}

function card(g, star) {
  // No bots' own pictures beside a game: a CO there would look like the one in play.
  const seat = (s) => el('div', { className: 'seat' }, el('div', {}, el('strong', { textContent: s.name }), el('small', { textContent: [s.rating ?? 'no rating yet', s.co].filter(Boolean).join(' · ') })));
  const title = `Watch ${g.seats.map((s) => s.name).join(' vs ')}`;
  return el('li', { className: 'card match' }, g.board ? boardPicture(g.key, AWBW_ART ? g.scene : null, g.board) : '', el('div', { className: 'sides' }, ...g.seats.map(seat), el('p', {}, dot(), ` ${g.day ? `Day ${g.day}` : 'Starting'} · ${g.map}`), star ? el('p', { className: 'in-arena', textContent: 'Watch in the Arena' }) : ''),
    g.href ? el('a', { className: 'cover', href: star ? inArena(g) : g.href, ariaLabel: `${title}${star ? ' in the Arena' : ''}, ${dayText(g)}` }) : '');
}

/** The games that the bot of this name is playing, kept up to date while the page shows; hidden when there are none. */
export function nowPlaying(name) {
  const list = el('ul', { className: 'matches' }), box = el('section', { id: 'now', hidden: true }, el('h3', { textContent: 'Playing now' }), list);
  const look = async () => {
    if (document.hidden) return;
    try {
      const r = await fetch(FEED, { cache: 'no-store', credentials: 'same-origin' });
      if (!r.ok) return;
      const d = await r.json(), star = pick(d)?.key, mine = d.playing.filter((g) => g.seats.some((s) => s.name.toLowerCase() === name.toLowerCase()));
      sync(list, mine.map((g) => [g.key, [g, g.key === star], () => card(g, g.key === star)]));
      box.hidden = !mine.length;
    } catch { /* what it shows stays until the next look */ }
  };
  look(); setInterval(look, EVERY_MS); document.addEventListener('visibilitychange', look);
  return box;
}

/** A result with each name once: ["Greedy beat FlakBot 53", "By forfeit: no answer"]. */
export function beat(g) {
  const name = (n) => g.seats[n - 1].name, w = g.winner, props = g.limit?.props, count = props && (w === 2 ? [props[1], props[0]] : props).join('–');
  const how = g.forfeit ? `by forfeit: ${{ no_answer: 'no answer', left: 'the other bot left' }[g.failed] ?? 'the other bot failed'}${g.unsigned ? ' (Battle Lab’s word: its loader signed no proof)' : ''}`
    : g.fuel ? 'the other bot ran out of fuel' : g.time ? `the other bot ran out of time (${g.time} minutes)` : g.limit ? `day limit, ${props ? `${count} properties` : w ? 'on properties' : 'same number of properties'}` : g.day ? `day ${g.day}` : '';
  return [w ? `${name(w)} beat ${name(3 - w)}` : `${name(1)} and ${name(2)} drew`, how && how[0].toUpperCase() + how.slice(1)];
}
const finals = new Map();        // {address: the promise of a game's last position, {board, scene}, or null}
function final(url) {
  if (!finals.has(url)) finals.set(url, fetch(url).then((r) => (r.ok ? r.json() : null)).catch(() => null));
  return finals.get(url);
}
/** A result's picture: the game's last position, a second way to its replay. g.final is its address; the picture's place goes if there is none. */
function lastPosition(g) {
  const a = el('a', { className: 'last', href: g.href, tabIndex: -1, ariaHidden: 'true' });
  final(g.final).then((x) => { if (x?.board) a.append(boardPicture(`last ${g.key}`, AWBW_ART ? x.scene : null, x.board, 128)); else a.remove(); });
  return a;
}
function result(g, now) {
  const [title, how] = beat(g);
  return el('li', { className: 'result' }, g.final ? lastPosition(g) : '', el('div', { className: 'what' }, link(g.href, title), el('small', {}, `${[how, g.map, ...lateText(g)].filter(Boolean).join(' · ')} · `, el('time', { textContent: ago(g.at, now) }))));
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
  const count = el('a', { className: 'live count', href: '#now' }), notes = el('div'), key = el('details', { className: 'muted foot' }, el('summary', { textContent: 'About the ratings and badges' }), notes, badgeKey()), turn = (by, text, label) => el('button', { type: 'button', className: 'btn', textContent: text, ariaLabel: label, onclick: () => { at += by; show(shown); } }),
    back = turn(-1, '‹', 'Previous bots'), on = turn(1, '›', 'More bots'), where = el('span', { ariaLive: 'polite' }), pager = el('div', { className: 'pager', hidden: true }, back, where, on), when = el('p', { className: 'muted when' }), mine = link('/bots', 'Your bots', { className: 'btn', hidden: true });
  const past = el('p', { className: 'past' });
  const root = el('div', { className: 'home' },
    el('div', { className: 'head' }, el('div', {}, el('h2', { textContent: 'League' }), when), el('div', { className: 'acts' }, mine, link('/bots/new', 'Create bot', { className: 'btn go' }))),
    el('section', { className: 'board-list', ariaLabel: 'Leaderboard' }, count, lists.bots, pager, key),
    el('div', { className: 'side' }, parts.playing, parts.results, parts.next, el('p', { className: 'links' }, link('/bots/guide', 'Bot guide'), link(RULES, 'Rules', { target: '_blank', rel: 'noopener' })), past));
  let at = 0, seen = -1, shown = d;
  function show(d) {
    shown = d;
    const live = playing(d), now = d.at, G = groups(d), star = pick(d)?.key;
    when.textContent = d.season ? `${monthText(d.season)} season, until ${lastDay(d.season)}` : '';
    mine.hidden = !d.mine;
    count.hidden = !d.playing.length;
    count.replaceChildren(dot(), ` ${d.playing.length} ${d.playing.length === 1 ? 'game' : 'games'} now`);
    const all = pages(G.flatMap((g) => [...(g.name ? [[`league ${g.name}`, [g.name, g.line], () => el('li', { className: 'league' }, el('h3', { textContent: g.name }), g.line != null ? el('small', { textContent: `${g.line} and up` }) : '')]] : []), ...g.rows.map((r) => [r.key, [r, live[r.key], !!live[r.key]?.some((x) => x.key === star)], () => row(r, live[r.key], star)])]), roomFor()), size = (p) => p.filter(([k]) => !k.startsWith('league ')).length;
    at = Math.max(0, Math.min(at, all.length - 1));
    sync(lists.bots, all[at], seen === at);
    seen = at;
    const before = all.slice(0, at).reduce((n, p) => n + size(p), 0);
    pager.hidden = all.length < 2; back.disabled = !at; on.disabled = at === all.length - 1;
    where.textContent = `${before + 1}–${before + size(all[at])} of ${all.reduce((n, p) => n + size(p), 0)}`;
    const fixed = d.rows.find((r) => r.fixed);
    notes.replaceChildren(...(fixed ? [el('p', { textContent: `Ratings compare bots on Battle Lab. ${fixed.name} is fixed at ${fixed.rating}. They aren’t AWBW ratings.` })] : []), ...(d.rows.some((r) => !isVerified(r.badges)) ? [el('p', { textContent: 'A bot without a green badge runs on its author’s computer, and we can’t check who picks its moves.' })] : []), ...d.closed.map((x) => el('p', { textContent: closedText(x) })));
    sync(lists.playing, d.playing.map((g) => [g.key, [g, g.key === star], () => card(g, g.key === star)]));
    sync(lists.results, d.games.map((g) => [g.key, g, () => result(g, now)]));
    lists.results.querySelectorAll('time').forEach((t, i) => { t.textContent = ago(d.games[i].at, now); });
    sync(lists.next, d.next.map((g) => [g.key, g, () => el('li', {}, el('span', { textContent: g.seats.map((s) => s.name).join(' vs ') }), el('small', { textContent: g.map }))]));
    parts.playing.hidden = !d.playing.length;
    parts.next.hidden = !d.next.length;
    parts.results.hidden = !d.games.length;
    past.replaceChildren(...(d.seasons.length ? ['Past seasons: ', ...d.seasons.flatMap((x, i) => [i ? ', ' : '', link(`/league/season/${x}`, monthText(x))])] : []));
  }
  show(d);
  let wait;
  addEventListener('resize', () => { clearTimeout(wait); wait = setTimeout(() => show(shown), 150); });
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
