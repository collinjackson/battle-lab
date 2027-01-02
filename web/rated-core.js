// The rated game the Arena shows (web/rated.js): the pure parts. Tested in tests/rated.test.mjs.
// Everything here is made from the public League feed (/league/api/live.json) and the public replay of a game in it, so a game
// that the feed leaves out (a hidden or held bot's) can't be picked, and nothing says that there is one.

/** How much a game is worth showing: a bot from outside first, then a bot's first rated games, then close ratings. */
export function score(g, rows) {
  const two = g.seats.map((s) => rows.get(s.key));
  if (!two.every(Boolean)) return -1;
  const [a, b] = g.seats.map((s) => s.rating);
  return (two.some((r) => r.kind === 'own') ? 200 : 0) + (two.some((r) => r.rating == null) ? 100 : two.some((r) => r.provisional) ? 50 : 0)
    + (a != null && b != null ? Math.max(0, 100 - Math.abs(a - b) / 4) : 0);
}

/** The featured game of a feed, or null: the one the feed names (ARENA_RATED, server/league_live.py), else the best that can be watched. The same feed always gives the same
 * game: a tie goes to the first key. not: keys to leave out. */
export function pick(d, not = new Set()) {
  const open = (d?.playing ?? []).filter((g) => g.href && !not.has(g.key));
  if (d && 'featured' in d) return open.find((g) => g.key === d.featured) ?? null;
  const rows = new Map((d?.rows ?? []).map((r) => [r.key, r])), all = open.map((g) => [score(g, rows), g]).filter(([n]) => n >= 0);
  return all.sort(([n, a], [m, b]) => m - n || (a.key < b.key ? -1 : 1))[0]?.[1] ?? null;
}

/** Whether the feed still has a game: being played, being checked, or among the results. */
export const listed = (d, key) => ['playing', 'next', 'games'].some((k) => d[k].some((g) => g.key === key));

/** The address of a game's replay, from its link in the feed. Only this site's own. */
export function replayOf(g) {
  const at = new URLSearchParams(String(g.href).split('?')[1]).get('game');
  return at && /^\/(league|playtest)\/api\//.test(at) ? at : null;
}

/** Where a link to a game goes once the game is over: its replay. Null while it's being played or checked, or if it isn't known. A game from home keeps its address after it leaves the feed. */
export function replayLink(d, key) {
  if (!key || ['playing', 'next'].some((k) => d?.[k]?.some((g) => g.key === key))) return null;
  const g = d?.games?.find((x) => x.key === key), home = /^home:([0-9a-f]{6,20})-(\d{1,3})$/.exec(key);
  if (g) return g.href && replayOf(g) ? g.href : null;
  return home ? `/replay?game=${encodeURIComponent(`/playtest/api/p/${home[1]}/game/${home[2]}.json`)}&kind=arena` : null;
}

/** The ratings list beside a rated game: the top bots, and the two playing (on), who may have no rating yet. */
export function standings(rows, names, top) {
  const on = new Set(names), rated = rows.filter((r) => r.rating != null && !r.inactive && (!r.off || on.has(r.name))).sort((a, b) => b.rating - a.rating).map((r, i) => ({ ...r, place: i + 1 }));
  return [...rated.filter((r, i) => i < top || on.has(r.name)), ...rows.filter((r) => r.rating == null && on.has(r.name))].map((r) => ({ place: r.place ?? null, name: r.name, page: r.page ?? null, rating: r.rating, pm: r.pm, on: on.has(r.name) }));
}

/** The turns of a replay that are over. The last one of a game from home is still being played ("live") until the next begins. */
export function finished(doc) {
  const t = doc?.turns ?? [], last = t.at(-1);
  return doc?.meta?.live && last?.live && !last.over ? t.slice(0, -1) : t;
}

/** A turn as the Arena's board takes it (lab.js): the bots by their names in the League. */
export function boardOf(t, g, rows, speed = 1.5) {
  const ids = Object.keys(t.names ?? {}).sort((a, b) => a - b);
  const names = Object.fromEntries(ids.map((id, i) => [id, g.seats[i]?.name ?? t.names[id]]));
  const seats = Object.fromEntries(ids.map((id, i) => { const s = g.seats[i], r = rows.get(s?.key); return [id, { name: names[id], rated: s ? { page: s.page ?? null, picture: s.picture ?? null, rating: s.rating ?? null, pm: r?.pm ?? null } : null }]; }));
  return { ...t, game: g.key, rated: true, live: false, hurry: speed > 1.5, names, exhibition: { map: g.map, seats, anim_speed: speed } };
}

/** How fast a turn plays with this many more waiting: quick bots play faster than anyone can watch. Above 1.5 the board also leaves out Ghost Input's cursor. */
export const speedFor = (waiting) => (waiting >= 6 ? 3 : waiting >= 3 ? 2.5 : waiting >= 1 ? 2 : 1.5);

/** "Live", or how far behind the page is. behind: ms since the turn on the board came; waiting: how many came after it. */
export const liveText = (waiting, behind) => (!waiting ? 'Live' : behind < 60000 ? 'Under 1 min behind' : `${Math.floor(behind / 60000)} min behind`);

/** Where a page starts: at the newest turn, or at the first if the game has just begun. */
export const startAt = (turns) => (turns <= 6 ? 0 : turns - 1);

/** What the relay calls a game's picks: number() of desk/rated_desk.py. 'record' has the models' records. */
export function pickNumber(key) {
  let h = 7;
  for (const c of new TextEncoder().encode(String(key))) h = (h * 131 + c) % 9999999967;
  return `9${String(h).padStart(10, '0')}`;
}

/** What the odds on a game are under. */
export const oddsKey = (key) => `${key}:odds`;

/** The AI models' picks on a game (/stream-picks.json): [{id, label, side: 1 or 2, name, gold, reason, record, result}]. Only what fits the game is taken.
 * at: the odds on its side in percent, from odds (the list under oddsKey()), or null: even money. win: what the stake gains.
 * winner: undefined while the board isn't at the end; then 1, 2 or null, and result is "right", "wrong" or "draw". */
export function modelPicks(picks, records, g, winner, odds) {
  const of = new Map((records ?? []).filter((r) => /^\d+ of [1-9]\d*$/.test(r.side)).map((r) => [r.username, r.side]));
  const o = (odds ?? []).find((x) => x.side === g.seats[0].name && x.price > 0 && x.price < 1);
  return (picks ?? []).flatMap((p) => {
    const side = g.seats.findIndex((s) => s.name === p.side) + 1, gold = Math.round(p.price * 200);
    if (!side || !p.label || !(gold > 0)) return [];
    const at = !o ? null : Math.round(100 * (side === 1 ? o.price : 1 - o.price));
    return [{ id: p.username, label: p.label, side, name: p.side, gold, at, win: at ? Math.round(gold * (100 - at) / at) : gold, reason: p.reason || '', record: of.get(p.username) ?? '', result: winner === undefined ? '' : winner === null ? 'draw' : winner === side ? 'right' : 'wrong' }];
  }).sort((a, b) => (a.id < b.id ? -1 : 1));
}

/** The AI models' standing over all rated games they picked on, most gold first: [{id, label, right, games, gold}], from the relay's 'record'. */
export const modelStandings = (records) => (records ?? []).flatMap((r) => {
  const m = /^(\d+) of ([1-9]\d*)$/.exec(r.side), gold = Number(r.reason);
  return m && r.label && /^[+-]\d+$/.test(r.reason) ? [{ id: r.username, label: r.label, right: +m[1], games: +m[2], gold }] : [];
}).sort((a, b) => b.gold - a.gold || (a.id < b.id ? -1 : 1));

/** How a pick ended, in words. */
export const pickResult = (p) => ({ right: `Right, +${p.win.toLocaleString('en-US')}`, wrong: `Wrong, −${p.gold}`, draw: 'Draw, stake back' })[p.result] ?? '';
