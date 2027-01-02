// A bot's page (/bots/NAME; server/profiles.py). Its owner, signed in, has tabs there with everything else about it (own() in bots.js). Names, notes and descriptions are other people's words: they only ever become text.
import { author, authorLink, badges, isVerified, repoLink } from './badges.js';
import { pictureBox } from './bot-picture.js';
import { nowPlaying } from './league-home.js';
import { chart, codeId, count, day, el, link, monthText, progress, short, shortId } from './ladder.js';
import { backText, needsText, versionHistory, versionLabel, versionNow, versionShort } from './versions.js';

/** "3 of 6 games until it has a rating", or '' once it has one. */
export const placingText = (r) => (r?.placement && r.rating == null ? `${r.placement[0]} of ${r.placement[1]} games until it has a rating` : '');

const RESULT = { won: 'Won', lost: 'Lost', drawn: 'Draw', unfinished: 'Unfinished' };
/** How a game ended: "HQ captured, day 14", "on properties at the day limit (26-19), day 30", "Greedy stopped answering". */
export function endText(g) {
  const loser = g.result === 'won' ? g.them.name : g.me.name, n = g.limit?.props;
  const how = g.left ? `${g.left.by === 'me' ? g.me.name : g.them.name} left` : g.forfeit ? `${loser} ${g.failed === 'no_answer' ? 'stopped answering' : 'failed'}${g.unsigned ? ' (Battle Lab’s word: its loader signed no proof)' : ''}`
    : g.fuel ? `${loser} ran out of fuel` : g.time ? `${loser} ran out of time (${g.time} minutes)`
      : g.limit ? `${g.result === 'drawn' ? 'same number of' : 'on'} properties at the day limit${n ? ` (${(g.seat === 2 ? [n[1], n[0]] : n).join('-')})` : ''}` : g.how ?? '';
  return [how, g.day ? `day ${g.day}` : '', g.late ? `no answer on ${g.late} of its turns` : ''].filter(Boolean).join(', ');
}
export const games = (x) => x.won + x.lost + x.drawn + x.unfinished;
/** "33 won, 33 lost, 2 drawn". */
export const totals = (x) => [`${x.won} won`, `${x.lost} lost`, x.drawn && `${x.drawn} drawn`, x.unfinished && `${x.unfinished} unfinished`].filter(Boolean).join(', ');
/** What else there is to say of a record: [[label, value]], only what is known. */
export const facts = (x) => [['Average win', x.win_day && `day ${x.win_day}`], ['Average turn', x.turn_s != null && `${x.turn_s} s`], ['Lost on time', x.lost_by.time], ['Lost by going offline', x.lost_by.left], ['Lost by failing', x.lost_by.failed]].filter(([, v]) => v);
// "n" is a version's place in the page's "versions". One that isn't there, or from a relay that doesn't send it yet, goes by the label it came with.
const same = (a, b) => (a?.n != null || b?.n != null ? a?.n === b?.n : (a?.label ?? null) === (b?.label ?? null));
/** The part of a rating's history that one version played. v: {n, label, at, to}. */
export function historyOf({ history, changes }, v) {
  return history.filter(([at]) => at >= v.at && at <= v.to + 5 && same(changes.filter((c) => c.at <= at).at(-1), v));
}

const named = (x) => (x.page ? link(x.page.split('/').map(encodeURIComponent).join('/'), x.name) : x.name);
/** "92 games", or "80 of 92 games" for a group that lacks some: a game played from home with proofs has no seat, map or CO on record. */
export const covered = (rows, all) => { const n = rows.reduce((sum, x) => sum + games(x), 0); return n < all ? `${n} of ${count(all, 'game')}` : count(n, 'game'); };
function group(all, title, first, rows, open) {
  if (!rows.length) return '';
  const cols = [['Games', games], ['Won', (x) => x.won], ['Lost', (x) => x.lost], ...(rows.some((x) => x.drawn) ? [['Drawn', (x) => x.drawn]] : []), ...(rows.some((x) => x.unfinished) ? [['Unfin.', (x) => x.unfinished]] : [])];
  return el('details', { open }, el('summary', {}, title, el('small', { textContent: ` ${covered(rows, all)}` })),
    el('table', {}, el('thead', {}, el('tr', {}, el('th', { textContent: first }), ...cols.map(([t]) => el('th', { className: 'num', textContent: t, ...(t === 'Unfin.' ? { title: 'Unfinished' } : {}) })))),
      el('tbody', {}, ...rows.map((x) => el('tr', {}, el('td', { className: 'who' }, named(x)), ...cols.map(([, f]) => el('td', { className: 'num', textContent: f(x) })))))));
}
/** The version as its history has it. x: one of a part's, with "n". */
const known = (d, x) => d.versions?.[x.n] ?? { label: x.label, at: x.at };

function record(d, rec, v, title = 'Record') {
  const x = v ?? rec.all, f = facts(x), by = (...a) => group(games(x), ...a);
  return [el('h3', { textContent: title }), el('p', { textContent: `${count(games(x), 'game')}: ${totals(x)}` }),
    f.length ? el('dl', { className: 'facts' }, ...f.map(([k, t]) => el('div', {}, el('dt', { textContent: k }), el('dd', { textContent: t })))) : '',
    rec.since ? el('p', { className: 'muted', textContent: `Counted since ${day(rec.since)}.` }) : '',
    by('By opponent', 'Opponent', x.by.opponent, true), by('By seat', 'Seat', x.by.seat.map((s) => ({ ...s, name: `Player ${s.name}` }))), by('By map', 'Map', x.by.map), by('By CO', 'CO', x.by.co),
    !v && rec.versions.length > 1 ? by('By version', 'Version', rec.versions.map((y) => ({ ...y, name: versionLabel(known(d, y)) }))) : ''];
}

const gameItem = (g) => el('li', {}, el('div', {}, el('strong', { className: g.result, textContent: RESULT[g.result] }), ' against ', named(g.them), g.replay ? el('span', { className: 'replay' }, link(`/replay?game=${encodeURIComponent(g.replay)}&kind=arena`, 'Replay')) : ''),
  el('small', { textContent: [`${g.me.co} vs ${g.them.co}`, g.tier && `Tier ${g.tier}`, g.map, endText(g), short(g.at)].filter(Boolean).join(' · ') }));

/** The chart, record and games: of the league or practice games, and of one version or all. */
function results(d) {
  const root = el('div', {});
  let part = d.parts[0], v = null;
  const choose = (label, options, at, pick) => { const s = el('select', {}, ...options.map((t, i) => el('option', { value: i, textContent: t }))); s.value = at; s.onchange = () => { pick(Number(s.value)); draw(label); }; return el('label', {}, label, s); };
  const draw = (focus) => {
    const vs = part.record?.versions ?? [], recent = v ? part.recent.filter((g) => same({ n: g.me.n, label: g.me.version }, v)) : part.recent, history = v ? historyOf(part, v) : part.history;
    const filters = [d.parts.length > 1 ? choose('Games', d.parts.map((p) => ({ league: 'League', practice: 'Practice games' }[p.kind])), d.parts.indexOf(part), (i) => { part = d.parts[i]; v = null; }) : '',
      vs.length > 1 ? choose('Version', ['All versions', ...vs.map((x) => `${versionLabel(known(d, x))}, ${short(x.at)}`)], vs.indexOf(v) + 1, (i) => { v = vs[i - 1] ?? null; }) : ''].filter(Boolean);
    root.replaceChildren(...[filters.length ? el('div', { className: 'filters' }, ...filters) : '',
      ...(history.length > 1 ? [el('h3', { textContent: 'Rating' }), chart({ name: d.name, history, changes: part.changes.map((c) => ({ at: c.at, label: versionShort(known(d, c)), full: versionLabel(known(d, c)) })) })] : []),
      ...(part.record ? record(d, part.record, v, d.ours && part.kind === 'practice' ? 'Games against bots from home' : 'Record') : []),
      ...(recent.length ? [el('h3', { textContent: 'Latest games' }), el('ul', { className: 'games' }, ...recent.map(gameItem))] : [])].filter(Boolean));
    if (focus) [...root.querySelectorAll('.filters label')].find((x) => x.firstChild.textContent === focus)?.querySelector('select').focus();
  };
  draw();
  return root;
}

/** The version that plays now: "v0.4.1 (f2948…cf823)", "version f2948…cf823". The ID stays on one line. */
const current = (d) => { const v = d.versions?.find((x) => x.current), t = versionNow(v, d.version), [, words, id] = /^(.*?)(\(?\w{5}…\w{5}\)?)?$/.exec(t); return t ? el('span', {}, words, id ? el('span', { className: 'which', textContent: id }) : '') : ''; };
const by = (d) => { const t = author({ ...d, repo: d.source }); return t.startsWith('submitted') ? `S${t.slice(1)}` : `By ${t}`; };
function header(d) {
  const r = d.rating, rated = r?.rating != null, up = d.outlook ? progress({ ...r, outlook: d.outlook }) : null;
  const state = d.off ? 'On a break' : d.state === 'up' ? 'Online' : d.state ? (d.state === 'off' ? 'Not playing' : 'Offline') : '';
  const repo = d.badges?.includes('open') ? repoLink(d.source, d.name, 30) : '';        // once GitHub has said that it is public; until then, and on other hosts, a plain link
  const figure = (value, more, label) => el('div', {}, el('b', {}, String(value), more ? el('small', { textContent: ` ${more}` }) : ''), el('span', { textContent: label }));
  return [el('p', {}, d.mine ? link('/bots', '← Your bots') : link('/league', '← All ratings')),
    d.hidden ? el('p', { className: 'muted', textContent: 'This bot is hidden: other people can’t see this page.' }) : '',
    el('div', { className: 'head' }, pictureBox(d.picture, d.name, 96), el('div', { className: 'id' },
      el('div', { className: 'top' }, el('h2', { textContent: d.name }), badges(d.badges, { size: 30, proven: d.verified?.proven }), repo, state ? el('span', { className: `tag ${state === 'Online' ? 'up' : ''}`, textContent: state }) : ''),
      el('p', { className: 'muted' }, ...[d.author ? el('span', {}, ...authorLink(by(d), { ...d, repo: d.source })) : '', current(d), d.source && !repo ? link(d.source, 'Source ↗', { target: '_blank', rel: 'nofollow ugc noopener' }) : ''].filter(Boolean).flatMap((x, i) => (i ? [' · ', x] : [x]))))),
    d.about ? el('p', { className: 'about', textContent: d.about }) : '',
    rated ? el('div', { className: 'figures' }, r.league ? figure(r.league, '', 'league') : '', figure(r.rating, r.pm ? `±${r.pm}` : '', ['rating', r.provisional ? 'provisional' : '', r.inactive ? 'inactive' : ''].filter(Boolean).join(', '))) : '',
    d.fixed ? el('p', { className: 'muted', textContent: 'This rating never changes: every other rating is measured from it.' }) : '',
    placingText(r) ? el('p', {}, el('strong', { textContent: placingText(r) })) : '',
    ...[needsText(r), backText(r)].filter(Boolean).map((t) => el('p', { textContent: t })),
    up ? el('div', { className: 'progress' }, el('div', { className: 'bar', ariaHidden: 'true' }, el('i', { style: `width:${up.percent}%` })), el('p', { textContent: `${d.outlook.next.name} at ${d.outlook.next.at}` })) : '',
    d.outlook?.track ? el('p', { textContent: `On track to start next season in ${d.outlook.track}` }) : '',
    d.alone ? el('p', { className: 'muted', textContent: `The nearest bot is ${d.alone} points away, so this one plays about 2 games a day.` }) : '',
    d.verified?.proven ? el('p', { textContent: `It runs on its author’s computer and picks its own moves: ${d.verified.proven.proven} of ${d.verified.proven.asked} random turns proven.` }) : d.own && !isVerified(d.badges) ? el('p', { className: 'muted', textContent: 'It runs on its author’s computer, so we can’t check who picks its moves.' }) : '',
    d.submitted && isVerified(d.badges) ? el('p', { className: 'muted', textContent: 'Battle Lab runs the file from its GitHub release. Nobody has compared it with the source.' }) : '',
    d.now ?? '',
    d.pick || d.mine ? el('div', { className: 'row' }, d.pick ? link(`/maps/playtest?bot=${encodeURIComponent(d.pick)}`, 'Playtest', { className: 'btn go' }) : '', d.mine ? link('#settings', 'Edit profile', { className: 'btn' }) : '') : ''];
}

/** The same from a relay that doesn't send "versions" yet. */
const before = (d) => {
  const log = d.parts.find((p) => p.log?.length)?.log ?? [], id = d.commitment?.value ?? null;
  if (!log.length) return id ? [{ label: d.version, at: d.commitment.at ?? null, id, kind: d.commitment.kind ?? 'sealed', current: true, rating: null, games: null, kept: false, note: null }] : [];
  return log.map((v, i) => ({ label: v.label, at: v.at, id: v.commitment?.value ?? null, kind: v.commitment?.kind, current: !i, rating: v.end, games: null, kept: false, note: v.note }));
};
const versions = (d) => d.versions ?? before(d);
/** What its page has under its versions. */
function played(d) {
  return [d.parts.length ? results(d) : '',
    ...(d.playtests.length ? [el('h3', { textContent: 'Public playtests' }), el('ul', { className: 'games' }, ...d.playtests.map((x) => el('li', {}, link(`/maps/playtest?id=${encodeURIComponent(x.id)}`, x.map || x.id), el('br'),
      el('small', { textContent: [x.bots[0].name === x.bots[1].name ? `${x.bots[0].name} on both sides` : x.bots.map((b) => b.name).join(' vs '), count(x.games, 'game'), short(x.at)].join(' · ') }))))] : []),
    ...(d.sealed ? [el('h3', { textContent: 'Its private code' }), el('ul', { className: 'versions sealed' }, ...[['Commitment', d.sealed.commitment], ['Ciphertext', d.sealed.ciphertext], ['Loader', d.sealed.loader], ['Since', d.sealed.since]].map(([k, v]) => el('li', {}, el('strong', { textContent: k }), ' ', shortId(v) ? codeId(v, k.toLowerCase()) : String(v))))] : []),
    ...(d.past?.length ? [el('h3', { textContent: 'Past seasons' }), el('ul', { className: 'games' }, ...d.past.map((x) => el('li', {}, link(`/league/season/${x.season}`, monthText(x.season)), `: ${x.league ? `${x.league}, ` : ''}place ${x.place} of ${x.of}`)))] : [])].filter((x) => x !== '');
}

/** What everyone sees of a bot (for its owner, also while it's hidden), null if there is no such page, undefined if the relay can't be reached. */
async function load(name) {
  try {
    const r = await fetch(`/playtest/api/profile/${encodeURIComponent(name)}.json`, { cache: 'no-store', credentials: 'same-origin' });
    if (r.status === 404) return null;
    const d = r.ok ? await r.json() : undefined;
    return d?.parts ? d : undefined;
  } catch { return undefined; }
}
async function main(app) {
  const say = (title, ...text) => app.replaceChildren(el('h2', { textContent: title }), el('p', {}, ...text), el('p', {}, link('/league', '← All ratings')));
  let name = /^\/bots\/([^/]+)/.exec(location.pathname)?.[1] ?? '';
  try { name = decodeURIComponent(name); } catch { /* as it is */ }
  const d = await load(name);
  if (d === undefined) { say('Battle Lab can’t be reached', 'Reload the page to try again.'); return; }
  if (d?.moved) history.replaceState(null, '', `/bots/${encodeURIComponent(d.moved)}${location.search}${location.hash}`);       // one of ours that has another name now
  let whose = false;
  const now = d ? nowPlaying(d.name) : null, top = (x) => header({ ...x, now });       // the same element each time the page is drawn
  if (!d || d.mine) {        // no public page: it may be a bot of theirs that Battle Lab turned off
    try { whose = await (await import('./bots.js')).own(app, { name: d?.name ?? name, d, load, header: top, results: played, versions }); } catch (e) { if (!d) throw e; }
    if (whose === true) return;
  }
  if (!d) { say('No such bot', 'There is no public bot by that name.', ...(whose === 'out' ? [' Is it yours? ', link('/auth/twitch/start?back=%2Fbots', 'Sign in')] : [])); return; }
  document.title = `Battle Lab · ${d.name}`;
  app.replaceChildren(...[...top({ ...d, mine: false }), ...versionHistory(versions(d)), ...played(d)].filter((x) => x !== ''));
}
if (typeof document !== 'undefined' && document.getElementById('bot')) main(document.getElementById('bot'));
