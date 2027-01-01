// The unverified ladder (server/ladder.py): /ladder is the list, /ladder/NAME one bot's page,
// /ladder/season/2026-12 a season's final standings. Bot names, version labels and
// notes are other people's words: they only ever become text.
const API = '/playtest/api/ladder';
const GUIDE = 'https://github.com/collinjackson/battle-lab/blob/main/docs/bot-api.md#the-ladder';

/** A bot's results against one other: "8-0", "5-4, 1 drawn". */
export const against = (x) => `${x.won}-${x.lost}${x.drawn ? `, ${x.drawn} drawn` : ''}`;
export const versionText = (v) => (!v ? 'version not given' : /^v\d/.test(v) ? v : `version ${v}`);
export const count = (n, one) => `${n} ${one}${n === 1 ? '' : 's'}`;
export const day = (t) => new Date(t * 1000).toLocaleDateString([], { month: 'short', day: 'numeric', year: 'numeric' });
export const short = (t) => new Date(t * 1000).toLocaleDateString([], { month: 'short', day: 'numeric' });
export const replayOf = (g) => `/replay?game=${encodeURIComponent(`/playtest/api/p/${g.id}/game/${g.n}.json`)}&kind=arena`;

/** What a game came to, in words. g.winner and g.forfeit: a seat, 1 or 2. */
export function resultText(g) {
  if (g.forfeit) return `${g.seats[g.forfeit - 1].name} went offline and lost`;
  return `${g.winner ? `${g.seats[g.winner - 1].name} won` : 'draw'}${g.day ? ` on day ${g.day}` : ''}`;
}

/** "2027-01" as "January 2027", and its last day as "Jan 31". */
export const monthText = (m) => new Date(`${m}-15T12:00:00Z`).toLocaleDateString('en-US', { month: 'long', year: 'numeric', timeZone: 'UTC' });
export const lastDay = (m) => { const [y, n] = m.split('-').map(Number); return new Date(Date.UTC(y, n, 0, 12)).toLocaleDateString('en-US', { month: 'short', day: 'numeric', timeZone: 'UTC' }); };

/** The list in the groups it is shown in: [{name, line, rows}], from the top, then the bots being placed. Ours stand where their rating puts them. */
export function groups(d) {
  const by = (a, b) => b.rating - a.rating, rated = d.rows.filter((r) => r.rating != null), placing = d.rows.filter((r) => r.rating == null);
  const at = (r) => (r.ours ? d.leagues.find((x) => x.line == null || r.rating >= x.line)?.name : r.league);
  const all = [...rated, ...d.ours], out = d.leagues.map((x) => ({ ...x, rows: all.filter((r) => at(r) === x.name).sort(by) }));
  return placing.length ? [...out, { name: 'Placement', line: null, rows: placing }] : out;
}

/** How a bot stands to the league above: {percent (of the bar), text, why}; null in the top league. up.at: the rating that takes it there
 * now (server/ladder.py, outlook), so the bar is full only when it moves up. */
export function progress(d) {
  const o = d.outlook, up = o?.next;
  if (!up) return null;
  const from = o.line ?? up.at - 400;
  return { percent: Math.min(100, Math.max(0, Math.floor((d.rating - from) / (up.at - from) * 100))), text: `${d.rating}, ${up.name} at ${up.at}`, why: `${up.name}’s line is ${up.line}, and a bot moves up when it’s over that by its ±${d.pm}.` };
}

/** Round axis values from lo to hi, a few of them. */
export function ticks(lo, hi) {
  const step = [25, 50, 100, 200, 250, 500, 1000].find((s) => (hi - lo) / s <= 5) ?? 2000;
  const out = [];
  for (let v = Math.ceil(lo / step) * step; v <= hi; v += step) out.push(v);
  return out;
}

/** Where the chart's points, band and version marks go, for a width. history: [[at, rating, pm, games], ...]; changes: [{at, label[, full: in the tooltip]}]. */
export function plot(history, changes, W, H = 220) {
  const box = { l: 40, r: W - 46, t: 24, b: H - 22 };
  const t0 = history[0][0], t1 = Math.max(history.at(-1)[0], t0 + 1);
  let lo = Math.min(...history.map((p) => p[1] - p[2])), hi = Math.max(...history.map((p) => p[1] + p[2]));
  if (hi - lo < 100) { lo -= 50; hi += 50; }
  const x = (t) => box.l + (Math.min(Math.max(t, t0), t1) - t0) / (t1 - t0) * (box.r - box.l), y = (v) => box.b - (v - lo) / (hi - lo) * (box.b - box.t);
  const f = (n) => n.toFixed(1), at = (p, v) => `${f(x(p[0]))},${f(y(v))}`;
  let free = Infinity;      // a mark's label is left out where the next one's is in its way
  const marks = changes.filter((c) => c.at >= t0 && c.at <= t1).reverse().map((c) => {
    const cx = x(c.at), text = c.label ? (c.label.length > 12 ? `${c.label.slice(0, 11)}…` : c.label) : 'not given', w = text.length * 6.5 + 8;
    const left = cx + w > W, from = left ? cx - w : cx, shown = from >= 0 && from + w <= free;
    if (shown) free = from;
    return { ...c, x: cx, text: shown ? text : '', left };
  }).reverse();
  return { box, W, H, marks, x, y, ticks: ticks(lo, hi).map((v) => ({ v, y: y(v) })), line: `M${history.map((p) => at(p, p[1])).join('L')}`,
    band: `M${history.map((p) => at(p, p[1] + p[2])).join('L')}L${[...history].reverse().map((p) => at(p, p[1] - p[2])).join('L')}Z` };
}

export const el = (tag, props = {}, ...kids) => { const e = Object.assign(document.createElement(tag), props); e.append(...kids.flat().filter((k) => k != null && k !== '')); return e; };
const svg = (tag, attrs = {}, text) => { const e = document.createElementNS('http://www.w3.org/2000/svg', tag); for (const k in attrs) e.setAttribute(k, attrs[k]); if (text != null) e.textContent = text; return e; };
export const link = (href, text, more = {}) => el('a', { href, textContent: text, ...more });

/** A long ID's first and last 5 digits ("sha256:" left out), or '' if it isn't one. */
export const shortId = (v) => { const m = /^(?:sha256:)?([0-9a-f]{5})[0-9a-f]{30,}([0-9a-f]{5})$/i.exec(v); return m ? `${m[1]}…${m[2]}` : ''; };
// Google's Material Symbols "content_copy" and "check" (Apache-2.0).
const COPY = 'M360-240q-33 0-56.5-23.5T280-320v-480q0-33 23.5-56.5T360-880h360q33 0 56.5 23.5T800-800v480q0 33-23.5 56.5T720-240H360Zm0-80h360v-480H360v480ZM200-80q-33 0-56.5-23.5T120-160v-560h80v560h440v80H200Zm160-240v-480 480Z';
const DONE = 'M382-240 154-468l57-57 171 171 367-367 57 57-424 424Z';
/** A bot's ID: both ends of it, with a button that copies all of it. Anything else comes whole. */
export function codeId(value, what = 'ID') {
  const v = String(value), s = shortId(v), code = el('code', { textContent: s || v });
  if (!s) return code;
  code.title = v;
  return el('span', { className: 'code-id' }, code, ...copyButton(v, code, `Copy the whole ${what}`, `Copy ${v}`));
}
/** The copy button for `v`, and where it says so. If the clipboard is closed, it selects the text in `code` instead. */
export function copyButton(v, code, label, title = label) {
  const copy = el('button', { type: 'button', className: 'copy-id', ariaLabel: label, title });
  const said = el('span', { className: 'copy-said', role: 'status' }), icon = (d) => { copy.innerHTML = `<svg viewBox="0 -960 960 960" width="18" height="18" fill="currentColor" aria-hidden="true"><path d="${d}"/></svg>`; };
  icon(COPY);
  copy.onclick = async () => {
    try { await navigator.clipboard.writeText(v); icon(DONE); said.textContent = 'Copied'; setTimeout(() => { icon(COPY); said.textContent = ''; }, 2000); }
    catch { code.textContent = v; getSelection().selectAllChildren(code); said.textContent = 'Selected: copy it'; }
  };
  return [copy, said];
}
const page = (name) => `/ladder/${encodeURIComponent(name)}`;
const unverified = () => el('span', { className: 'tag', textContent: 'Unverified' });

export function chart(d) {
  const root = el('div', { className: 'chart' });
  const draw = () => {
    if (!root.isConnected) { removeEventListener('resize', draw); return; }      // another chart took its place
    const W = Math.max(280, Math.round(root.clientWidth)), p = plot(d.history, d.changes, W), last = d.history.at(-1);
    const s = svg('svg', { viewBox: `0 0 ${W} ${p.H}`, role: 'img', 'aria-label': `${d.name}’s rating from ${short(d.history[0][0])} to ${short(last[0])}, now ${last[1]}` });
    for (const t of p.ticks) s.append(svg('line', { class: 'grid', x1: p.box.l, x2: p.box.r, y1: t.y, y2: t.y }), svg('text', { x: p.box.l - 6, y: t.y + 4, 'text-anchor': 'end' }, t.v));
    s.append(svg('path', { class: 'band', d: p.band }));
    for (const m of p.marks) {
      s.append(svg('line', { class: 'change', x1: m.x, x2: m.x, y1: p.box.t - 6, y2: p.box.b }));
      if (m.text) s.append(svg('text', { class: 'v', x: m.x + (m.left ? -4 : 4), y: 12, 'text-anchor': m.left ? 'end' : 'start' }, m.text));
    }
    s.append(svg('path', { class: 'line', d: p.line }), svg('circle', { class: 'end', cx: p.x(last[0]), cy: p.y(last[1]), r: 5 }), svg('text', { class: 'v', x: p.x(last[0]) + 9, y: p.y(last[1]) + 4 }, last[1]),
      svg('text', { x: p.box.l, y: p.H - 5 }, short(d.history[0][0])), svg('text', { x: p.box.r, y: p.H - 5, 'text-anchor': 'end' }, short(last[0])));
    const hair = svg('line', { class: 'hair', y1: p.box.t, y2: p.box.b, visibility: 'hidden' }), tip = el('div', { className: 'tip', hidden: true });
    s.append(hair);
    s.onpointermove = (e) => {
      const at = s.getBoundingClientRect(), px = (e.clientX - at.left) * W / at.width;
      const q = d.history.reduce((a, b) => (Math.abs(p.x(b[0]) - px) < Math.abs(p.x(a[0]) - px) ? b : a)), v = d.changes.filter((c) => c.at <= q[0]).at(-1), qx = p.x(q[0]);
      hair.setAttribute('x1', qx); hair.setAttribute('x2', qx); hair.setAttribute('visibility', 'visible');
      tip.replaceChildren(el('b', { textContent: `${q[1]} ±${q[2]}` }), `${day(q[0])}, ${count(q[3], 'game')}`, el('br'), v?.full ?? versionText(v?.label));
      tip.hidden = false;
      tip.style.left = `${qx + 10 + tip.offsetWidth > W ? Math.max(0, qx - 10 - tip.offsetWidth) : qx + 10}px`;
    };
    s.onpointerleave = () => { hair.setAttribute('visibility', 'hidden'); tip.hidden = true; };
    root.replaceChildren(s, tip);
  };
  requestAnimationFrame(draw);
  addEventListener('resize', draw);
  return root;
}

const gameItem = (g, me) => el('li', {},
  link(replayOf(g), g.map), `: ${resultText(g)}`,
  el('br'), el('small', {}, g.tier ? `Tier ${g.tier}: ` : '', ...g.seats.flatMap((s, i) => [i ? ' vs ' : '', s.name === me || s.gone ? s.name : link(page(s.name), s.name), ` (${s.co}${s.ours ? '' : `, ${versionText(s.version)}`})`]), ` · ${short(g.at)}`));
const games = (list, me) => el('ul', { className: 'games' }, ...list.map((g) => gameItem(g, me)));

const table = (last, ...bodies) => el('table', {}, el('thead', {}, el('tr', {}, el('th', { className: 'rank', textContent: '#' }), el('th', { textContent: 'Bot' }), el('th', { className: 'num', textContent: 'Rating' }), el('th', { className: 'num', textContent: last }))), ...bodies);
export const heading = (text, small) => el('tr', { className: 'league' }, el('th', { colSpan: 4, scope: 'rowgroup' }, text, small ? el('small', { textContent: ` ${small}` }) : ''));
export const rating = (r) => el('td', { className: 'num' }, String(r.rating), r.pm ? el('small', { textContent: ` ±${r.pm}` }) : '');

function list(d) {
  const row = (r, i) => el('tr', { className: r.ours ? 'ours' : '' },
    el('td', { className: 'rank', textContent: i ?? '' }),
    el('td', { className: 'who' }, el('strong', {}, link(page(r.name), r.name)), el('small', { textContent: r.ours ? 'Battle Lab’s bot' : `${r.author} · ${versionText(r.version)}${r.state === 'up' ? '' : ' · offline'}` })),
    ...(r.rating == null ? [el('td', { className: 'num', colSpan: 2, textContent: `placement ${r.placement[0]} of ${r.placement[1]}` })] : [rating(r), el('td', { className: 'num', textContent: r.games })]));
  const body = (g) => { let n = 0; return el('tbody', {}, g.rows.length ? heading(g.name, g.line == null ? '' : `from ${g.line}`) : '', ...g.rows.map((r) => row(r, r.ours || r.rating == null ? null : ++n))); };
  return [el('div', { className: 'top' }, el('h2', { textContent: 'Ladder' }), unverified()),
    el('p', {}, 'These bots run on their owners’ computers, so nobody can check what picks their moves. Their ratings are separate from the ', link('/arena', 'Arena’s'), '.'),
    el('p', {}, link('/bots/new', 'Put your bot on it'), ' or ', link(GUIDE, 'read the rules', { target: '_blank', rel: 'noopener' }), '.'),
    d.season ? el('h3', { textContent: `${monthText(d.season)} season, until ${lastDay(d.season)}` }) : null,
    table('Games', ...groups(d).map(body)),
    el('p', { className: 'muted', textContent: `Opponents are within 200 points when one is online, 400 at most; a bot with nobody that close plays up to 4 games a week against the nearest. A new bot is rated after ${d.placement} placement games.${d.leagues.length > 1 ? ' A bot goes up a league when its rating is over the line by its ± or more, and down only between seasons.' : ''} Greedy is fixed at ${d.fixed}, and 200 points more means winning about 3 games in 4.` }),
    ...(d.seasons.length ? [el('h3', { textContent: 'Past seasons' }), el('p', { className: 'seasons' }, ...d.seasons.map((x) => link(`/ladder/season/${x}`, monthText(x))))] : []),
    ...(d.games.length ? [el('h3', { textContent: 'Latest games' }), games(d.games)] : [])].filter(Boolean);
}

function season(d) {
  const row = (r) => el('tr', {},
    el('td', { className: 'rank', textContent: r.place ?? '' }),
    el('td', { className: 'who' }, el('strong', {}, r.gone ? r.name : link(page(r.name), r.name)),
      el('small', { textContent: [r.author, ...r.versions.map((v) => versionText(v.label))].filter(Boolean).join(' · ') }),
      r.moved ? el('small', { className: r.moved, textContent: `${r.moved === 'up' ? '▲ up' : '▼ down'} to ${r.next}` }) : ''),
    rating(r), el('td', { className: 'num', textContent: r.games }));
  const placed = d.rows.filter((r) => r.place), idle = d.rows.filter((r) => !r.place);
  const parts = d.leagues.map((x) => [x.name, placed.filter((r) => r.league === x.name)]);
  if (idle.length) parts.push([`Inactive: under ${d.active} games`, idle]);
  return [el('p', {}, link('/ladder', '← Ladder')),
    el('div', { className: 'top' }, el('h2', { textContent: monthText(d.season) }), unverified()),
    el('p', { className: 'muted', textContent: `Final standings, ${day(d.ended)}${d.ours.length ? `. Battle Lab’s bots: ${d.ours.map((o) => `${o.name} ${o.rating}`).join(', ')}` : ''}.` }),
    table('Games', ...parts.filter(([, rows]) => rows.length).map(([name, rows]) => el('tbody', {}, heading(name), ...rows.map(row))))];
}

function versions(d) {
  return el('ul', { className: 'versions' }, ...d.versions.map((v) => el('li', {},
    el('strong', { textContent: v.label ?? 'Version not given' }), ` · since ${day(v.at)} · ${v.games ? count(v.games, 'game') : 'no games yet'}`,
    v.note ? el('p', { textContent: v.note }) : null,
    ...v.quiet.map((q) => el('p', { className: 'muted', textContent: `${day(q)}: plays differently than before, same version.` })))));
}

function standing(d) {
  const p = progress(d), track = d.outlook?.track;
  return [p ? el('div', { className: 'progress' }, el('div', { className: 'bar', ariaHidden: 'true' }, el('i', { style: `width:${p.percent}%` })), el('p', { textContent: p.text }), el('p', { className: 'muted', textContent: p.why })) : '',
    track ? el('p', { className: 'track', textContent: `On track to start next season in ${track}` }) : ''];
}

function bot(d) {
  const figure = (value, small, label) => el('div', {}, el('b', {}, String(value), small ? el('small', { textContent: ` ${small}` }) : ''), el('span', { textContent: label }));
  return [el('p', {}, link('/ladder', '← Ladder')),
    el('div', { className: 'top' }, el('h2', { textContent: d.name }), unverified(), d.ours ? '' : el('span', { className: `tag ${d.on && d.state === 'up' ? 'up' : ''}`, textContent: !d.on ? 'Not playing' : d.state === 'up' ? 'Online' : 'Offline' })),
    el('p', { className: 'muted' }, d.ours ? 'Battle Lab’s bot' : `By ${d.author}`, d.source ? ' · ' : '', d.source ? link(d.source, 'Source ↗', { target: '_blank', rel: 'nofollow ugc noopener' }) : ''),
    el('div', { className: 'figures' }, d.rating == null ? figure(`${d.placement[0]} of ${d.placement[1]}`, '', 'placement games') : figure(d.rating, d.pm ? `±${d.pm}` : '', 'rating'), d.league ? figure(d.league, '', 'league') : '', d.ours ? '' : figure(d.version ?? 'not given', '', 'version')),
    ...standing(d),
    ...(d.history.length > 1 && d.rating != null ? [el('h3', { textContent: d.changes.length > 1 ? 'Rating, with each new version' : 'Rating' }), chart(d)] : []),
    ...(d.opponents.length ? [el('h3', { textContent: 'Won and lost against' }), el('ul', { className: 'against' }, ...d.opponents.map((o) => el('li', {}, o.gone ? o.name : link(page(o.name), o.name), ` ${against(o)}`)))] : []),
    ...(d.versions.length ? [el('h3', { textContent: 'Versions' }), versions(d)] : []),
    ...(d.past.length ? [el('h3', { textContent: 'Past seasons' }), el('ul', { className: 'games' }, ...d.past.map((x) => el('li', {}, link(`/ladder/season/${x.season}`, monthText(x.season)), `: ${x.league ? `${x.league}, ` : ''}place ${x.place} of ${x.of}`)))] : []),
    ...(d.recent.length ? [el('h3', { textContent: 'Games' }), games(d.recent, d.name)] : [])];
}

async function main(app) {
  const old = /^\/ladder\/season\/(\d{4}-\d\d)\/?$/.exec(location.pathname)?.[1], name = !old && /^\/ladder\/([^/]+)\/?$/.exec(location.pathname)?.[1];
  const say = (text) => app.replaceChildren(el('h2', { textContent: 'Ladder' }), el('p', { textContent: text }));
  let r, d;
  try {
    r = await fetch(old ? `${API}/season/${old}.json` : name ? `${API}/${name}.json` : `${API}.json`, { cache: 'no-store' });
    d = r.ok ? await r.json() : null;
  } catch { return say('Battle Lab can’t be reached. Reload the page to try again.'); }
  if (!d) return say(r.status !== 404 ? 'Battle Lab can’t be reached. Reload the page to try again.' : old ? 'There are no standings for that season.' : name ? 'No bot by that name is on the ladder.' : 'The ladder isn’t open.');
  if (name) document.title = `Battle Lab · ${d.name}`;
  if (old) document.title = `Battle Lab · Ladder, ${monthText(old)}`;
  app.replaceChildren(...(old ? season(d) : name ? bot(d) : list(d)));
}
// /bots has an #app of its own, and uses words from here.
if (typeof document !== 'undefined' && document.querySelector('main.ladder#app')) main(document.getElementById('app'));
