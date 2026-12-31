// The league's pages (web/league.js) and the way in on /bots. The page tests need a browser (playtest-browser.mjs); the relay is stubbed, and every bot but Battle Lab's and
// the open-source ones is made up, as are all ratings.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import test from 'node:test';
import { groups, placing, replayOf, resultText } from '../web/league.js';
import { BOT as OLD } from './ladder-fixture.mjs';
import { PHONE, WEB, shot, site, skip } from './playtest-browser.mjs';

const T = 1798545600, D = 86400, WIDE = { viewport: { width: 1280, height: 900 } }, B = 'B League', C = 'C League';
const row = (id, name, author, kind, version, league, rating, pm, games, placement = null) => ({ id, name, author, kind, version, league, rating, pm, games, placement, off: false });
const seat = (id, name, co, version, gone = false) => ({ id, name, co, version, kind: 'sealed', gone });
const GAMES = [{ id: 41, attempt: 1, map: 'Caustic Finale', at: T - 3600, day: 17, winner: 2, forfeit: null, round: 5, seats: [seat('jakeman', 'JakeMan', 'Max', 'v2'), seat('sami-rush', 'Sami-Rush', 'Andy', 'v2')] },
  { id: 40, attempt: 2, map: 'Amber Valley', at: T - 9000, day: null, winner: 1, forfeit: 2, round: 4, seats: [seat('sami-rush', 'Sami-Rush', 'Jess', 'v2'), seat('old-bot', 'Old Bot', 'Sami', 'v1', true)] }];
const LIST = { season: '2027-03', seasons: ['2027-02'], leagues: [{ name: B, line: 1640 }, { name: C, line: null }], placement: 6, active: 20, per_day: 6, games: [{ ...GAMES[0], id: 43, day: 30, limit: { props: [19, 26] } }, ...GAMES],
  next: [{ id: 42, map: 'Celeste', round: 9, seats: [{ name: 'Greedy', co: 'Max' }, { name: 'Counterpoint', co: 'Jess' }] }],
  rows: [row('search-ai', 'FlakBot 53', 'Battle Lab', 'sealed', 'v1', B, 1934, 58, 118), row('bramble', 'Bramble', '<i>juniper</i>', 'sealed', 'v3', B, 1602, 160, 104, [2, 6]), row('sami-rush', 'Sami-Rush', 'pixelpusher', 'sealed', 'v2', C, 1571, 64, 78),
    row('greedy', 'Greedy', 'Battle Lab', 'open', 'v1', C, 1500, 0, 122), row('slow-poke', 'Slow Poke', 'turtle_time', 'open', 'v1', null, null, null, 2, [2, 6])] };
const BOT = { ...row('sami-rush', 'Sami-Rush', 'pixelpusher', 'sealed', 'v2', C, 1571, 64, 78), season: '2027-03', source: null, commitment: 'x', past: [{ season: '2027-02', place: 6, of: 12, league: C }],
  outlook: { line: null, next: { name: B, line: 1640, at: 1704 }, track: null }, opponents: [{ id: 'jakeman', name: 'JakeMan', gone: false, won: 13, drawn: 1, lost: 11 }, { id: 'old-bot', name: 'Old Bot', gone: true, won: 6, drawn: 0, lost: 2 }],
  history: OLD.history.map(([a, r, pm, n]) => [a, r - 170, pm, n]), changes: [{ label: 'v1', at: T - 26 * D }, { label: 'v2', at: T - 10 * D }],
  versions: [{ label: 'v2', note: 'Buys Anti-Air when it sees a Bomber.', at: T - 10 * D, games: 30 }, { label: 'v1', note: null, at: T - 26 * D, games: 48 }], recent: GAMES };
const SEASON = { season: '2027-02', ended: T, active: 20, leagues: LIST.leagues, rows: [{ id: 'bramble', name: 'Bramble', author: 'juniper', gone: false, place: 1, league: C, next: B, moved: 'up', rating: 1700, pm: 60, games: 90, versions: [{ label: 'v2', games: 90 }] },
  { id: 'old-bot', name: 'Old Bot', author: 'x', gone: true, place: null, league: C, next: null, moved: null, rating: 1400, pm: 200, games: 4, versions: [] }] };

test('words', () => {
  assert.deepEqual(GAMES.map(resultText), ['Sami-Rush won on day 17', 'Sami-Rush won: Old Bot failed']);
  assert.equal(resultText({ ...GAMES[0], winner: null }), 'draw on day 17');
  const at = (winner, props) => resultText({ ...GAMES[0], winner, limit: { props } });
  assert.deepEqual([at(2, [19, 26]), at(1, [26, 19]), at(null, [20, 20]), at(2, null)], ['Sami-Rush won on properties at the day limit (26-19)', 'JakeMan won on properties at the day limit (26-19)',
    'draw at the day limit: same number of properties (20-20)', 'Sami-Rush won on properties at the day limit']);
  assert.equal(resultText({ ...GAMES[1], unsigned: true }), 'Sami-Rush won: Old Bot failed (Battle Lab’s word: its loader signed no proof)');
  assert.equal(resultText({ ...GAMES[0], fuel: true }), 'Sami-Rush won: JakeMan ran out of fuel');
  assert.equal(resultText({ ...GAMES[0], time: 60 }), 'Sami-Rush won: JakeMan ran out of time (60 minutes)');
  assert.equal(replayOf(GAMES[1]), '/replay?game=%2Fleague%2Fapi%2Fgame%2F40-2%2Freplay.json&kind=arena');
  assert.deepEqual(groups(LIST).map((g) => [g.name, g.rows.map((r) => r.id)]), [[B, ['search-ai', 'bramble']], [C, ['sami-rush', 'greedy']], ['Placement', ['slow-poke']]]);
  assert.equal(placing(LIST.rows[1]), 'placement 2 of 6');
});

async function open(browser, at, path, view, answer) {
  const c = await browser.newContext(view), p = await c.newPage(), bad = [];
  p.on('pageerror', (e) => bad.push(e.message));
  await p.route((u) => /^\/(league|bots)(\/(?!api)[^.]*)?$/.test(u.pathname), (r) => r.fulfill({ body: readFileSync(join(WEB, `${new URL(r.request().url()).pathname.split('/')[1]}.html`), 'utf8'), contentType: 'text/html' }));
  await p.route((u) => /^\/(league|playtest)\/api\//.test(u.pathname), (r) => { const a = answer[new URL(r.request().url()).pathname]; return a ? r.fulfill({ json: a }) : r.fulfill({ status: 404, json: {} }); });
  await p.goto(at + path);
  return { p, bad };
}
const fits = async (p) => assert.ok(await p.evaluate(() => document.documentElement.scrollWidth <= innerWidth), 'the page is wider than the screen');

test('the pages', { skip }, () => site(async (browser, at) => {
  const all = { '/league/api/league.json': LIST, '/league/api/bot/sami-rush.json': BOT, '/league/api/season/2027-02.json': SEASON };
  for (const [size, view] of [['phone', PHONE], ['wide', WIDE]]) {
    for (const [path, name, text] of [['/league', 'list', '<i>juniper</i> · sealed · v3 · placement 2 of 6'], ['/league/sami-rush', 'bot', 'B League at 1704'], ['/league/season/2027-02', 'season', '▲ up to B League']]) {
      const { p, bad } = await open(browser, at, path, view, all);
      await p.getByText(text).waitFor();
      if (name === 'list') await p.getByText('Sami-Rush won on properties at the day limit (26-19)').waitFor();
      assert.equal(await p.getByRole('link', { name: 'Old Bot' }).count(), 0);
      await fits(p); await shot(p, `league-${name}-${size}`);
      assert.deepEqual(bad, []);
    }
  }
  for (const [path, text] of [['/league', 'The league isn’t open.'], ['/league/x', 'No bot by that name is in the league.']]) await (await open(browser, at, path, PHONE, {})).p.getByText(text).waitFor();
}));

test('the way in on /bots', { skip }, () => site(async (browser, at) => {
  const mine = (league) => ({ user: { login: 'saturday' }, open: true, max: 3, max_games: 4, modules: false, licenses: [], ladder: null, practice: { per_day: 12 }, league,
    bots: [{ name: 'weekend-bot', hidden: false, enabled: true, held: false, state: 'up', key: { hint: 'x7Qa', issued: T }, source: null, contact: null, games: 2, renamed: null, test: null, ladder: null, practice: { on: true, today: 4, games: 70, version: 'v0.4.1' } }] });
  const { p } = await open(browser, at, '/bots', PHONE, { '/playtest/api/my-bots': mine(true) });
  await p.getByText('Want help sealing it? Ask on Discord. If we seal it for you, we can see its code.').waitFor();
  await fits(p); await shot(p, 'league-way-in');
  const shut = await open(browser, at, '/bots', PHONE, { '/playtest/api/my-bots': mine(false) });
  await shut.p.getByText('Test connection').waitFor();
  assert.equal(await shut.p.getByText(/seal|discord\./i).count(), 0);
}));
