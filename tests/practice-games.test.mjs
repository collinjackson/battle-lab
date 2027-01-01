// A bot's practice results (web/bot.js) and the switch on /bots (web/bots.js). The page tests need a browser (playtest-browser.mjs);
// the relay is stubbed and every bot but Battle Lab's is made up.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import test from 'node:test';
import { gameText, ratingText } from '../web/bot.js';
import { backText, moved, needsText, score, updatesText, updateText, warnText } from '../web/versions.js';
import { PHONE, WEB, shot, site, skip } from './playtest-browser.mjs';

const T = 1798545600, D = 86400, WIDE = { viewport: { width: 1280, height: 900 } };
const vs = (name, won, lost, drawn = 0, unfinished = 0) => ({ name, won, drawn, lost, unfinished });
const seats = [{ name: 'weekend-bot', co: 'Max', version: 'v0.4.1', ours: false }, { name: 'Greedy', co: 'Andy', version: null, ours: true }];
const game = (n, map, more) => ({ id: '0123456789', n, map, at: T - n * 3600, day: 14, winner: 1, left: false, seats, ...more });
const BOT = { name: 'weekend-bot', author: 'saturday', source: null, on: true, state: 'up', games: 92,
  versions: [{ label: 'v0.4.1', note: 'Buys Anti-Air when it sees a Bomber.', at: T - 4 * D, games: 70, against: [vs('FlakBot 53', 1, 11), vs('Counterpoint', 5, 8, 1), vs('JakeMan', 8, 6, 0, 2), vs('Commander Wars Normal', 7, 6, 1), vs('Greedy', 12, 2)] },
    { label: 'v0.3.0', note: '<b>First</b> version', at: T - 20 * D, games: 22, against: [vs('FlakBot 53', 0, 9), vs('Greedy', 7, 5, 1)] }],
  log: [{ label: 'v0.4.1', note: 'Buys Anti-Air when it sees a Bomber.', at: T - 4 * D, to: T, start: [1700, 180], end: [1812, 120], won: 33, lost: 33, drawn: 2, unfinished: 2, how: null, commitment: { value: 'ab'.repeat(32), kind: 'proof', at: T }, against: [vs('FlakBot 53', 1, 11), vs('Greedy', 12, 2)] },
    { label: 'v0.3.0', note: '<b>First</b> version', at: T - 20 * D, to: T - 20 * D, start: null, end: [1700, 180], won: 7, lost: 14, drawn: 1, unfinished: 0, how: 'sealed', commitment: null, against: [vs('FlakBot 53', 0, 9), vs('Greedy', 7, 5, 1)] }],
  recent: [game(1, 'Caustic Finale'), game(0, 'Amber Valley', { winner: null, day: 20 }), game(1, 'Celeste', { winner: null, day: null, left: true })] };

test('words', () => {
  assert.deepEqual(BOT.recent.map(gameText), ['weekend-bot won on day 14', 'draw on day 20', 'not finished, weekend-bot left']);
  assert.deepEqual(BOT.log.map(score), ['33-33 (2 drawn, 2 unfinished)', '7-14 (1 drawn)']);
  assert.deepEqual([...BOT.log, { ...BOT.log[0], end: null }].map(moved), ['Rating 1700 ±180 to 1812 ±120', 'Rating 1700 ±180', '']);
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
    assert.match(await p.locator('#bot').innerText(), /Dec \d+, 2026 · 22 games, 7-14 \(1 drawn\)[^]*Rating 1700 ±180[^]*its code private/);
    assert.equal(await p.getByText('Reported by its author').count(), 1);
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

test('the rating', { skip }, () => site(async (browser, at) => {
  const R = (rating, pm, games, placement = null) => ({ rating, pm, games, placement, provisional: pm > 120 });
  assert.deepEqual([R(1812, 236, 8), R(1790, 88, 90), R(null, null, 3, [3, 6])].map(ratingText), ['Rating 1812 ±236, provisional', 'Rating 1790 ±88', '3 of 6 games until it has a rating']);
  const A = { ...R(1812, 90, 30), league: 'B League', needs: { league: 'A League', steps: ['8 more rated games', 'get verified'] } };
  assert.deepEqual([ratingText(A), needsText(A), needsText(R(1790, 88, 90))], ['Rating 1812 ±90, B League', 'A League: 8 more rated games, then get verified.', '']);
  assert.equal(gameText(game(0, 'X', { left: true, winner: 2 })), 'Greedy won, weekend-bot left');
  for (const [size, view] of [['phone', PHONE], ['wide', WIDE]]) {
    const { p } = await open(browser, at, '/bots/weekend-bot', view, () => ({ ...BOT, rating: R(1812, 236, 8) }));
    await p.getByText('Rating 1812 ±236, provisional').waitFor();
    await p.getByText('It runs on its author’s computer, so we can’t check who picks its moves.').waitFor();
    assert.equal(await p.getByText('Unverified', { exact: true }).count(), 1);
    assert.doesNotMatch(await p.locator('#bot').innerText(), /sealed|aren’t rated/i);
    await fits(p); await shot(p, `rating-bot-${size}`);
  }
  const up = await open(browser, at, '/bots/weekend-bot', PHONE, () => ({ ...BOT, rating: A }));
  await up.p.getByText('A League: 8 more rated games, then get verified.').waitFor();
  await fits(up.p); await shot(up.p, 'rating-needs');
  // The switch says that the rating is public, and asks for it; turning on a second bot of the owner's says that it turns off the first.
  const P0 = { rated: false, rating: null, verified: null, hidden_ok: false, on: false, today: 0, games: 0, version: 'v1' };
  const mine = (...ps) => ({ user: { login: 'saturday' }, open: true, max: 3, max_games: 4, modules: false, licenses: [], ladder: null, practice: { per_day: 12 },
    bots: ps.map((practice, i) => ({ name: ['weekend-bot', 'other-bot'][i], hidden: false, enabled: true, held: false, state: 'up', key: { hint: 'x7Qa', issued: T }, source: null, contact: null, games: 2, renamed: null, test: null, ladder: null, practice })) });
  const posts = [];
  let now = mine(P0);
  const { p, bad } = await open(browser, at, '/bots', PHONE, (q) => { if (q.method() === 'POST') { posts.push(q.postDataJSON()); now = mine({ ...P0, on: true, rated: true, rating: R(null, null, 3, [3, 6]), games: 3 }, P0); } return now; });
  await p.getByText('Its results and rating are public. It runs on your computer, so we can’t check who picks its moves, and it isn’t verified.').waitFor();
  await fits(p); await shot(p, 'rating-off');
  await p.getByLabel('Rated games').click();
  await p.getByText('3 of 6 games until it has a rating').waitFor();
  await p.getByText('You can have one bot in rated games at a time. Turning this on turns off weekend-bot’s once the game it’s playing ends. weekend-bot keeps its rating.').waitFor();
  assert.deepEqual(posts, [{ do: 'practice', name: 'weekend-bot', on: true, rated: true }]);
  await p.getByLabel('Rated games').last().click();
  await p.waitForTimeout(200);
  assert.deepEqual(posts[1], { do: 'practice', name: 'other-bot', on: true, rated: true });
  await fits(p); await shot(p, 'rating-on');
  // Online and without a game: why, and until when.
  for (const [waits, text] of [[{ why: 'day', from: Date.UTC(2027, 0, 2) / 1000 }, 'It has had its games for today. The next one can start at 00:00 UTC on January 2.'], [{ why: 'line', from: null }, 'Waiting for a free place. Games that people ask for come first.'], [{ why: 'offline', from: null }, 'Your bot is offline. Its games start once it connects.']]) {
    const x = await open(browser, at, '/bots', PHONE, () => mine({ ...P0, on: true, rated: true, rating: R(1812, 236, 8), waits }));
    await x.p.getByText(text).waitFor();
    await fits(x.p); await shot(x.p, `waits-${waits.why}`); assert.deepEqual(x.bad, []);
  }
  // One that already played before there were ratings: nothing is turned on for it.
  now = mine({ ...P0, on: true, games: 40 });
  const old = await open(browser, at, '/bots', PHONE, (q) => { if (q.method() === 'POST') posts.push(q.postDataJSON()); return now; });
  await old.p.getByRole('button', { name: 'Get a rating: weekend-bot' }).click();
  await old.p.waitForTimeout(200);
  assert.deepEqual(posts[2], { do: 'practice', name: 'weekend-bot', on: true, rated: true });
  assert.deepEqual([...bad, ...old.bad], []);
}));

test('a commitment', { skip }, () => site(async (browser, at) => {
  const zk = 'ab'.repeat(32), c = { value: zk, kind: 'proof', at: T };
  const l = { rated: true, rating: { rating: null, pm: null, games: 3, placement: [3, 6], provisional: false }, verified: null, hidden_ok: false, on: true, today: 3, games: 3, version: 'v1', commitment: null };
  const mine = (practice) => ({ user: { login: 'saturday' }, open: true, max: 3, max_games: 4, modules: false, licenses: [], ladder: null, practice: { per_day: 12 },
    bots: [{ name: 'weekend-bot', hidden: false, enabled: true, held: false, state: 'up', key: { hint: 'x7Qa', issued: T }, source: null, contact: null, games: 2, renamed: null, test: null, ladder: null, practice }] });
  const posts = [];
  let now = mine(l);
  const { p, bad } = await open(browser, at, '/bots', PHONE, (q) => { if (q.method() === 'POST') { const b = q.postDataJSON(); posts.push(b); now = b.commitment === 'x' ? { error: 'Paste the commitment.' } : mine({ ...l, commitment: c }); } return now; });
  await p.getByRole('button', { name: 'Commit to this version: weekend-bot' }).click();
  await p.getByLabel('Commitment').fill(zk);
  await fits(p); await shot(p, 'commit-form');
  await p.getByRole('button', { name: 'Commit', exact: true }).click();
  await p.getByText(zk).waitFor();
  await p.getByRole('button', { name: 'New commitment: weekend-bot' }).waitFor();
  await fits(p); await shot(p, 'commit-set');
  // In a league: what's left of its updates, and what one does, before it's confirmed.
  const B = await open(browser, at, '/bots', PHONE, () => mine({ ...l, commitment: c, rating: { rating: 1812, pm: 90, games: 30, placement: null, provisional: false, league: 'A League' }, updates: { league: 'A League', left: 0, most: 2, per: 'season' }, warn: [4, 3] }));
  await B.p.getByText('Keep it online: without 4 more rated games in the next 3 days it becomes inactive and loses its league.').waitFor();
  await B.p.getByRole('button', { name: 'New commitment: weekend-bot' }).click();
  await B.p.getByText('Another one now moves it down a league until next season. After an update it plays 6 placement games.').waitFor();
  await fits(B.p); await shot(B.p, 'update-limit');
  assert.deepEqual(B.bad, []);
  assert.deepEqual(posts, [{ do: 'commit', name: 'weekend-bot', commitment: zk }]);
  const page = await open(browser, at, '/bots/weekend-bot', PHONE, () => ({ ...BOT, rating: l.rating, versions: [{ ...BOT.versions[0], commitment: c }, BOT.versions[1]] }));
  await page.p.getByText(/^Committed on .*: (ab){32}$/).waitFor();
  await fits(page.p); await shot(page.p, 'commit-bot');
  assert.deepEqual([...bad, ...page.bad], []);
}));

test('what the league’s rules mean for a bot, in words', () => {
  const u = (league, left, most, per = 'season') => ({ updates: { league, left, most, per } });
  assert.deepEqual([updatesText({}), updatesText(u('A League', 1, 2)), updatesText(u('S League', 1, 1)), updatesText(u('B League', 1, 1, 'week')), updatesText(u('B League', 0, 1, 'week'))],
    ['', 'A League: 1 of 2 updates left this season.', 'S League: 1 of 1 update left this season.', 'B League: one update every 7 days.', 'B League: one update every 7 days, and it had one.']);
  assert.equal(updateText(u('A League', 1, 2)), 'A League: 1 of 2 updates left this season. After an update it plays 6 placement games.');
  assert.match(updateText(u('A League', 0, 2)), /0 of 2 updates left this season\. Another one now moves it down a league until next season\./);
  assert.equal(warnText({ warn: [4, 3] }), 'Keep it online: without 4 more rated games in the next 3 days it becomes inactive and loses its league.');
  assert.deepEqual([warnText({ warn: null }), backText({ back: 1 }), backText({})], ['', 'Inactive. After 1 more rated game it has a league again.', '']);
});
