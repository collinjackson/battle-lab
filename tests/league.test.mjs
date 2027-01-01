// The league's pages (web/league.js) and the way in on /bots. The page tests need a browser (playtest-browser.mjs); the relay is stubbed, and every bot but Battle Lab's and
// the open-source ones is made up, as are all ratings.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import test from 'node:test';
import { lateText, placing, replayOf, resultText, verified } from '../web/league.js';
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
  assert.equal(resultText({ ...GAMES[1], failed: 'no_answer' }), 'Sami-Rush won: Old Bot stopped answering');
  assert.deepEqual([GAMES[0], { ...GAMES[0], late: {} }, { ...GAMES[0], late: { 1: 5, 2: 1 } }].map(lateText), [[], [], ['JakeMan gave no answer on 5 of its turns', 'Sami-Rush gave no answer on 1 of its turns']]);
  assert.equal(resultText({ ...GAMES[0], fuel: true }), 'Sami-Rush won: JakeMan ran out of fuel');
  assert.equal(resultText({ ...GAMES[0], time: 60 }), 'Sami-Rush won: JakeMan ran out of time (60 minutes)');
  assert.equal(replayOf(GAMES[1]), '/replay?game=%2Fleague%2Fapi%2Fgame%2F40-2%2Freplay.json&kind=arena');
  assert.deepEqual(['own', 'open', 'sealed'].map((kind) => verified({ kind })), [null, 'Verified: this bot picks its own moves. Its code is open source.', 'Verified: this bot picks its own moves. Its code stays private.']);
  assert.equal(verified({ kind: 'own', proven: { proven: 6, asked: 6 } }), 'Verified: this bot picks its own moves. 6 of 6 random turns proven.');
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
    for (const [path, name, text] of [['/league', 'list', '<i>juniper</i> · B League · v3 · placement 2 of 6'], ['/league/sami-rush', 'bot', 'B League at 1704'], ['/league/season/2027-02', 'season', '▲ up to B League']]) {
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

// One list of everyone (server/practice.py, ratings()), before the league is open and after.
test('verified bots and others in one list', { skip }, () => site(async (browser, at) => {
  const x = (kind, name, page, league, rating, pm, games, placement = null) => ({ kind, name, author: 'someone', page, league, version: null, rating, pm, games, placement, provisional: rating != null && pm > 120 });
  const rows = [x('sealed', 'FlakBot 53', null, null, 2005, 274, null), x('own', 'weekend-bot', '/bots/weekend-bot', null, 1812, 236, 8), x('open', 'Greedy', null, null, 1500, 0, null), x('own', '<b>new</b>', '/bots/new', null, null, null, 3, [3, 6])];
  for (const [size, view] of [['phone', PHONE], ['wide', WIDE]]) {
    const { p, bad } = await open(browser, at, '/league', view, { '/playtest/api/ratings.json': { placement: 6, rows } });
    await p.getByText('3 of 6 games').waitFor();
    assert.deepEqual(await p.locator('tbody tr').evaluateAll((l) => l.map((r) => [r.querySelector('strong').textContent, r.querySelector('.check')?.getAttribute('aria-label') ?? null, r.innerText.includes('provisional')])),
      [['FlakBot 53', verified({ kind: 'sealed' }), true], ['weekend-bot', null, true], ['Greedy', verified({ kind: 'open' }), false], ['<b>new</b>', null, false]]);
    assert.equal(await p.getByRole('img', { name: /^Verified: this bot picks its own moves/ }).count(), 2);
    assert.equal(await p.getByRole('link', { name: 'weekend-bot' }).getAttribute('href'), '/bots/weekend-bot');
    assert.doesNotMatch(await p.locator('#league').innerText(), /sealed|season/i);
    await fits(p); await shot(p, `ratings-${size}`);
    assert.deepEqual(bad, []);
  }
  const { p } = await open(browser, at, '/league', WIDE, { '/league/api/league.json': LIST, '/playtest/api/ratings.json': { placement: 6, rows: [x('sealed', 'Bramble', '/league/bramble', B, 1900, 60, 90), ...rows.slice(1)] } });
  await p.getByText('someone · B League').waitFor();
  await p.getByText('March 2027 season').waitFor();
}));
