// A made-up ladder, as server/ladder.py sends it, for tests/ladder.test.mjs. No bot here is real.
const T = 1798545600, D = 86400;
const seat = (name, co, version, more = {}) => ({ name, co, version: version ?? null, ours: false, gone: false, ...more });
const ours = (name, co) => seat(name, co, null, { ours: true });
export const GAMES = [
  { id: '0123456789', n: 2, map: 'Caustic Finale', at: T - 3600, day: 17, winner: 2, forfeit: null, seats: [seat('slow-poke', 'Max'), seat('Sami-Rush', 'Andy', 'v0.4.1')] },
  { id: '0123456789', n: 1, map: 'Caustic Finale', at: T - 5200, day: 20, winner: null, forfeit: null, seats: [seat('Sami-Rush', 'Max', 'v0.4.1'), seat('slow-poke', 'Andy')] },
  { id: '0123456788', n: 2, map: 'Amber Valley', at: T - D, day: 14, winner: 2, forfeit: null, seats: [seat('Sami-Rush', 'Jess', 'v0.4.1'), ours('FlakBot 53', 'Sami')] },
  { id: '0123456788', n: 1, map: 'Amber Valley', at: T - D - 1900, day: 4, winner: 1, forfeit: 2, seats: [seat('paper-tiger', 'Jess', 'a1b2c3d'), seat('Sami-Rush', 'Sami', 'v0.4.1')] }];
const row = (name, rating, pm, games, more = {}) => ({ name, author: null, ours: true, league: null, placement: null, rating, pm, games, version: null, state: 'up', ...more });
const theirs = (author, version, league, state = 'up') => ({ ours: false, author, version, league, state });
const NAMES = ['A League', 'B League', 'C League'];
export const LEAGUES = [{ name: 'A League', line: 1800 }, { name: 'B League', line: 1560 }, { name: 'C League', line: null }];
const BOTS = [['Moonlit Pike', 2012, 'fernhill'], ['copper-kettle', 1931, 'oldmill'], ['Bramble', 1874, 'juniper_j'], ['Sami-Rush', 1741, 'pixelpusher', 'v0.4.1'], ['paper-tiger', 1622, 'nellfan', 'a1b2c3d', 'down'], ['Quiet Harbor', 1588, 'tidewater', 'v1.2'],
  ['lost-umbrella', 1449, 'rainyday', '2026-12-28'], ['Marmalade', 1391, 'breakfast'], ['tin-whistle', 1288, 'pennylane', 'v0.9']];
const league = (x) => NAMES[LEAGUES.findIndex((l) => l.line == null || x >= l.line)];
export const LIST = { season: '2027-01', seasons: ['2026-12'], leagues: LEAGUES, placement: 6, again: 2, active: 20, fixed: 1500, games: GAMES,
  ours: [row('FlakBot 53', 1934, 58, 84), row('Counterpoint', 1658, 49, 90), row('Greedy', 1500, 0, 84)],
  rows: [...BOTS.map(([name, rating, author, version = null, state], i) => row(name, rating, 60 + i * 3, 90 - i * 4, theirs(author, version, league(rating), state))),
    row('slow-poke', null, null, 2, { ...theirs('turtle_time', null, null), placement: [2, 6] })] };
export const SEASON = { season: '2026-12', ended: T, active: 20, leagues: LEAGUES, next_leagues: LEAGUES, ours: LIST.ours.map(({ name, rating, pm, games }) => ({ name, rating, pm, games })),
  rows: [...BOTS.map(([name, rating, author, version = null], i) => { const now = league(rating), was = name === 'Bramble' ? 'B League' : name === 'lost-umbrella' ? 'B League' : now;
    return { place: i + 1, name, author, gone: false, league: was, next: now, moved: was === now ? null : NAMES.indexOf(now) < NAMES.indexOf(was) ? 'up' : 'down', rating, pm: 60 + i * 3, games: 200 - i * 9, versions: version ? [{ label: 'v0.1', games: 40 }, { label: version, games: 90 }] : [{ label: null, games: 130 }] }; }),
    { place: null, name: 'weekend-bot', author: 'saturday', gone: false, league: 'C League', next: null, moved: null, rating: 1402, pm: 190, games: 8, versions: [{ label: null, games: 8 }] }] };
let r = 1500; const history = [];
for (let i = 0; i <= 39; i++) { r += [22, 14, 31, -18, 9, 26, -12, 17, -22, 12][i % 10] * (i < 20 ? .8 : .55); history.push([T - 26 * D + i * 57600, Math.round(r), Math.round(i < 24 ? 170 - i * 4.4 : i === 24 ? 104 : 104 - (i - 24) * 2.7), i * 2]); }
export const BOT = { name: 'Sami-Rush', author: 'pixelpusher', source: 'https://github.com/example/sami-rush', ours: false, on: true, state: 'up', season: '2027-01', league: 'B League', placement: null, outlook: { line: 1560, next: { name: 'A League', line: 1800, at: 1864 }, track: null }, past: [{ season: '2026-12', place: 4, of: 9, league: 'B League' }], rating: 1741, pm: 64, games: 78, version: 'v0.4.1',
  history: [...history.slice(0, -1), [T - 3600, 1741, 64, 78]],
  changes: [{ label: null, at: T - 26 * D }, { label: 'v0.3.0', at: T - 20 * D }, { label: 'v0.4.1', at: T - 10 * D }],
  versions: [
    { label: 'v0.4.1', at: T - 10 * D, note: 'Buys Anti-Air when it sees a Bomber.', games: 30, quiet: [T - 3 * D] },
    { label: 'v0.3.0', at: T - 20 * D, note: null, games: 30, quiet: [] },
    { label: null, at: T - 26 * D, note: null, games: 18, quiet: [] }],
  opponents: [['Counterpoint', true, 19, 3, 12], ['paper-tiger', false, 13, 1, 6], ['Greedy', true, 14, 0, 2], ['FlakBot 53', true, 1, 1, 6]].map(([name, ours, won, drawn, lost]) => ({ name, ours, gone: false, won, drawn, lost })),
  recent: GAMES.filter((g) => g.seats.some((s) => s.name === 'Sami-Rush')) };
export const RULES = { per_day: 12 };
export const DOWN = { ...BOT, name: 'lost-umbrella', author: 'rainyday', source: null, rating: 1449, pm: 78, history: BOT.history.map(([at, v, pm, n]) => [at, v - 292, pm, n]), recent: [], outlook: { line: 1560, next: { name: 'A League', line: 1800, at: 1878 }, track: 'C League' } };
export const FEW = { ...LIST, seasons: [], leagues: [{ name: 'C League', line: null }], rows: LIST.rows.slice(3).map((r) => ({ ...r, league: r.league && 'C League' })) };
