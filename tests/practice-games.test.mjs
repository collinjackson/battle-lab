// A bot's practice results (web/bot.js) and the switch on /bots (web/bots.js). The page tests need a browser (playtest-browser.mjs);
// the relay is stubbed and every bot but Battle Lab's is made up.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import test from 'node:test';
import { gameText, record } from '../web/bot.js';
import { PHONE, WEB, shot, site, skip } from './playtest-browser.mjs';

const T = 1798545600, D = 86400, WIDE = { viewport: { width: 1280, height: 900 } };
const vs = (name, won, lost, drawn = 0, unfinished = 0) => ({ name, won, drawn, lost, unfinished });
const seats = [{ name: 'weekend-bot', co: 'Max', version: 'v0.4.1', ours: false }, { name: 'Greedy', co: 'Andy', version: null, ours: true }];
const game = (n, map, more) => ({ id: '0123456789', n, map, at: T - n * 3600, day: 14, winner: 1, left: false, seats, ...more });
const BOT = { name: 'weekend-bot', author: 'saturday', source: null, on: true, state: 'up', games: 92,
  versions: [{ label: 'v0.4.1', note: 'Buys Anti-Air when it sees a Bomber.', at: T - 4 * D, games: 70, against: [vs('FlakBot 53', 1, 11), vs('Counterpoint', 5, 8, 1), vs('JakeMan', 8, 6, 0, 2), vs('Commander Wars Normal', 7, 6, 1), vs('Greedy', 12, 2)] },
    { label: 'v0.3.0', note: '<b>First</b> version', at: T - 20 * D, games: 22, against: [vs('FlakBot 53', 0, 9), vs('Greedy', 7, 5, 1)] }],
  recent: [game(1, 'Caustic Finale'), game(0, 'Amber Valley', { winner: null, day: 20 }), game(1, 'Celeste', { winner: null, day: null, left: true })] };

test('words', () => {
  assert.deepEqual(BOT.recent.map(gameText), ['weekend-bot won on day 14', 'draw on day 20', 'not finished, weekend-bot left']);
  assert.equal(record(BOT.versions[1].against), 'FlakBot 53 0-9, Greedy 7-5 (1 drawn)');
  assert.equal(record([vs('Greedy', 0, 0, 0, 1)]), '');
});

async function open(browser, at, path, view, answer) {
  const c = await browser.newContext(view), p = await c.newPage(), bad = [];
  p.on('pageerror', (e) => bad.push(e.message));
  await p.route((u) => /^\/bots(\/[^.]*)?$/.test(u.pathname), (r) => r.fulfill({ body: readFileSync(join(WEB, new URL(r.request().url()).pathname === '/bots' ? 'bots.html' : 'bot.html'), 'utf8'), contentType: 'text/html' }));
  await p.route('**/playtest/api/**', (r) => { const a = answer(r.request()); return a ? r.fulfill({ json: a }) : r.fulfill({ status: 404, json: {} }); });
  await p.goto(at + path);
  return { p, bad };
}
const fits = async (p) => assert.ok(await p.evaluate(() => document.documentElement.scrollWidth <= innerWidth), 'the page is wider than the screen');

test('a bot’s results', { skip }, () => site(async (browser, at) => {
  for (const [size, view] of [['phone', PHONE], ['wide', WIDE]]) {
    const { p, bad } = await open(browser, at, '/bots/weekend-bot', view, (q) => (q.url().endsWith('/practice/weekend-bot.json') ? BOT : null));
    await p.getByText('JakeMan').waitFor();
    assert.deepEqual(await p.locator('tbody tr').allInnerTexts().then((x) => x.map((t) => t.split(/\s*\t\s*/).join('|'))), ['FlakBot 53|1|11|0|0', 'Counterpoint|5|8|1|0', 'JakeMan|8|6|0|2', 'Commander Wars Normal|7|6|1|0', 'Greedy|12|2|0|0']);
    assert.equal(await p.getByText('<b>First</b> version').count(), 1);
    assert.equal(await p.locator('.games a').count(), 2);       // a game that wasn't finished has no replay
    assert.doesNotMatch(await p.locator('#bot').innerText(), /rating|league|seal|discord/i);
    await fits(p); await shot(p, `practice-bot-${size}`);
    assert.deepEqual(bad, []);
  }
  const none = await open(browser, at, '/bots/nobody', PHONE, () => null);
  await none.p.getByText('No bot by that name plays practice games.').waitFor();
}));

test('the switch', { skip }, () => site(async (browser, at) => {
  const mine = (practice) => ({ user: { login: 'saturday' }, open: true, max: 3, max_games: 4, modules: false, licenses: [], ladder: null, practice: practice && { per_day: 12 },
    bots: [{ name: 'weekend-bot', hidden: false, enabled: true, held: false, state: 'up', key: { hint: 'x7Qa', issued: T }, source: null, contact: null, games: 2, renamed: null, test: null, ladder: null, practice }] });
  const off = { on: false, today: 0, games: 0, version: null }, posts = [];
  let now = mine(off);
  const { p, bad } = await open(browser, at, '/bots', PHONE, (q) => { if (q.method() === 'POST') { const b = q.postDataJSON(); posts.push(b); now = mine({ on: b.on, today: b.on ? 4 : 0, games: b.on ? 70 : 0, version: 'v0.4.1' }); } return now; });
  const play = p.getByLabel('Practice games');
  await p.getByText('Up to 12 unranked games a day').waitFor();
  await fits(p); await shot(p, 'practice-off');
  await play.click();
  await p.getByText('4 of 12 games today · v0.4.1').waitFor();
  assert.equal(await p.getByText('Its results', { exact: true }).getAttribute('href'), '/bots/weekend-bot');
  await fits(p); await shot(p, 'practice-on');
  await play.click();
  await p.getByText('Up to 12 unranked games a day').waitFor();
  assert.deepEqual(posts, [{ do: 'practice', name: 'weekend-bot', on: true }, { do: 'practice', name: 'weekend-bot', on: false }]);
  assert.deepEqual(bad, []);
  const shut = await open(browser, at, '/bots', PHONE, () => mine(null));
  await shut.p.getByText('Test connection').waitFor();
  assert.equal(await shut.p.getByLabel('Practice games').count(), 0);
}));
