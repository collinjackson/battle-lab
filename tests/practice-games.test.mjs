// Practice games on /bots (web/bots.js) and a bot's versions (web/versions.js); its page has its own tests (bot-profile.test.mjs). The page tests need a browser (playtest-browser.mjs);
// the relay is stubbed and every bot but Battle Lab's is made up.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import test from 'node:test';
import { backText, needsText, ratingText, updatesText, updateText, warnText } from '../web/versions.js';
import { PHONE, botPages, shot, site, skip } from './playtest-browser.mjs';

const T = 1798545600, D = 86400, WIDE = { viewport: { width: 1280, height: 900 } };
const vs = (name, won, lost, drawn = 0, unfinished = 0) => ({ name, won, drawn, lost, unfinished });
const BOT = { name: 'weekend-bot', author: 'saturday', source: null, on: true, state: 'up', games: 92,
  versions: [{ label: 'v0.4.1', note: 'Buys Anti-Air when it sees a Bomber.', at: T - 4 * D, games: 70, against: [vs('FlakBot 53', 1, 11), vs('Counterpoint', 5, 8, 1), vs('JakeMan', 8, 6, 0, 2), vs('Commander Wars Normal', 7, 6, 1), vs('Greedy', 12, 2)] },
    { label: 'v0.3.0', note: '<b>First</b> version', at: T - 20 * D, games: 22, against: [vs('FlakBot 53', 0, 9), vs('Greedy', 7, 5, 1)] }],
  log: [{ label: 'v0.4.1', note: 'Buys Anti-Air when it sees a Bomber.', at: T - 4 * D, to: T, start: [1700, 180], end: [1812, 120], won: 33, lost: 33, drawn: 2, unfinished: 2, how: null, commitment: { value: 'ab'.repeat(32), kind: 'proof', at: T }, against: [vs('FlakBot 53', 1, 11), vs('Greedy', 12, 2)] },
    { label: 'v0.3.0', note: '<b>First</b> version', at: T - 20 * D, to: T - 20 * D, start: null, end: [1700, 180], won: 7, lost: 14, drawn: 1, unfinished: 0, how: 'sealed', commitment: null, against: [vs('FlakBot 53', 0, 9), vs('Greedy', 7, 5, 1)] }], };

test('words', () => {
  const v = { rating: [1771, 74], games: 51, kept: true };
  assert.deepEqual([v, { ...v, games: 1 }, { ...v, rating: [800, 0] }, { ...v, games: null }, { ...v, rating: null, games: 2 }, { ...v, rating: null, games: null }, { ...v, rating: null, games: null, kept: false }, { ...v, games: 0 }].map(ratingText),
    ['Rating 1771 ±74 after 51 rated games', 'Rating 1771 ±74 after 1 rated game', 'Rating 800 after 51 rated games', 'Rating 1771 ±74', 'No rating: 2 rated games', 'No rating', '', 'No rated games']);
});

async function open(browser, at, path, view, answer) {
  const c = await browser.newContext(view), p = await c.newPage(), bad = [];
  p.on('pageerror', (e) => bad.push(e.message));
  await p.route('**/playtest/api/**', (r) => { const a = answer(r.request()); return a ? r.fulfill({ json: a }) : r.fulfill({ status: 404, json: {} }); });
  await botPages(p);
  await p.goto(at + path);
  return { p, bad };
}
const fits = async (p) => assert.ok(await p.evaluate(() => document.documentElement.scrollWidth <= innerWidth), 'the page is wider than the screen');

test('the switch', { skip }, () => site(async (browser, at) => {
  const mine = (practice) => ({ user: { login: 'saturday' }, open: true, max: 3, max_games: 4, modules: false, licenses: [], ladder: null, practice: practice && { per_day: 12 },
    bots: [{ name: 'weekend-bot', hidden: false, enabled: true, held: false, state: 'up', key: { hint: 'x7Qa', issued: T }, source: null, contact: null, games: 2, renamed: null, test: null, ladder: null, practice }] });
  const off = { on: false, today: 0, games: 0, version: null }, posts = [];
  let now = mine(off);
  const { p, bad } = await open(browser, at, '/bots/weekend-bot#ranked', PHONE, (q) => { if (q.method() === 'POST') { const b = q.postDataJSON(); posts.push(b); now = mine({ on: b.on, today: b.on ? 4 : 0, games: b.on ? 70 : 0, version: 'v0.4.1' }); } return now; });
  const play = p.getByLabel('Practice games');
  await p.getByText('Up to 12 unranked games a day').waitFor();
  await fits(p); await shot(p, 'practice-off');
  await play.click();
  await p.getByText('4 of 12 games today · v0.4.1').waitFor();
  assert.equal(await p.getByText('Its results', { exact: true }).getAttribute('href'), '#results');
  await fits(p); await shot(p, 'practice-on');
  await play.click();
  await p.getByText('Up to 12 unranked games a day').waitFor();
  assert.deepEqual(posts, [{ do: 'practice', name: 'weekend-bot', on: true }, { do: 'practice', name: 'weekend-bot', on: false }]);
  assert.deepEqual(bad, []);
  // Hidden: its results are still there for its owner, and it's on no list of ratings.
  const hid = await open(browser, at, '/bots/weekend-bot#ranked', PHONE, () => { const d = mine({ on: false, rated: true, hidden_ok: false, today: 0, games: 70, version: 'v0.4.1' }); d.bots[0].hidden = true; return d; });
  assert.equal(await hid.p.getByText('Its results', { exact: true }).getAttribute('href'), '#results');
  assert.equal(await hid.p.getByText('All ratings').count(), 0); await fits(hid.p); assert.deepEqual(hid.bad, []);
  const shut = await open(browser, at, '/bots/weekend-bot#ranked', PHONE, () => mine(null));
  await shut.p.getByText('No games yet.').waitFor();
  assert.equal(await shut.p.getByLabel('Practice games').count(), 0);
}));

test('the rating', { skip }, () => site(async (browser, at) => {
  const R = (rating, pm, games, placement = null) => ({ rating, pm, games, placement, provisional: pm > 120 });
  assert.deepEqual([needsText({ ...R(1812, 90, 30), needs: { league: 'A League', steps: ['8 more rated games', 'get verified'] } }), needsText(R(1790, 88, 90))], ['A League: 8 more rated games, then get verified.', '']);
  // The switch says that the rating is public, and asks for it; turning on a second bot of the owner's says that it turns off the first.
  const P0 = { rated: false, rating: null, verified: null, hidden_ok: false, on: false, today: 0, games: 0, version: 'v1' };
  const mine = (...ps) => ({ user: { login: 'saturday' }, open: true, max: 3, max_games: 4, modules: false, licenses: [], ladder: null, practice: { per_day: 12 },
    bots: ps.map((practice, i) => ({ name: ['weekend-bot', 'other-bot'][i], hidden: false, enabled: true, held: false, state: 'up', key: { hint: 'x7Qa', issued: T }, source: null, contact: null, games: 2, renamed: null, test: null, ladder: null, practice })) });
  const posts = [];
  let now = mine(P0);
  const { p, bad } = await open(browser, at, '/bots/weekend-bot#ranked', PHONE, (q) => { if (q.method() === 'POST') { posts.push(q.postDataJSON()); now = mine({ ...P0, on: true, rated: true, rating: R(null, null, 3, [3, 6]), games: 3 }, P0); } return now; });
  await p.getByText('Its results and rating are public. It runs on your computer, so we can’t check who picks its moves, and it isn’t verified.').waitFor();
  await fits(p); await shot(p, 'rating-off');
  await p.getByText('Up to 12 rated games a day against Battle Lab’s bots while it’s online.').waitFor();
  const others = await open(browser, at, '/bots/weekend-bot#ranked', PHONE, () => ({ ...mine(P0), practice: { per_day: 12, authors: true } }));
  await others.p.getByText('Up to 12 rated games a day against Battle Lab’s bots and other authors’ while it’s online.').waitFor();
  await fits(others.p); await shot(others.p, 'rating-off-authors'); assert.deepEqual(others.bad, []);
  // With the Proofs badge it is verified.
  const v = await open(browser, at, '/bots/weekend-bot#ranked', PHONE, () => mine({ ...P0, proofs: true }));
  await v.p.getByText('Its results and rating are public. It’s verified by proofs of its turns.').waitFor();
  assert.equal(await v.p.getByText('we can’t check who picks its moves').count(), 0); assert.deepEqual(v.bad, []);
  await p.getByLabel('Rated games').click();
  await p.getByText('3 of 6 games until it has a rating').waitFor();
  await p.goto(`${at}/bots/other-bot#ranked`);
  await p.getByText('You can have one bot in rated games at a time. Turning this on turns off weekend-bot’s once the game it’s playing ends. weekend-bot keeps its rating.').waitFor();
  assert.deepEqual(posts, [{ do: 'practice', name: 'weekend-bot', on: true, rated: true }]);
  await p.getByLabel('Rated games').click();
  await p.waitForTimeout(200);
  assert.deepEqual(posts[1], { do: 'practice', name: 'other-bot', on: true, rated: true });
  await fits(p); await shot(p, 'rating-on');
  // Online and without a game: why, and until when.
  for (const [waits, text] of [[{ why: 'day', from: Date.UTC(2027, 0, 2) / 1000 }, 'It has had its games for today. The next one can start at 00:00 UTC on January 2.'], [{ why: 'line', from: null }, 'Waiting for a free place. Games that people ask for come first.'], [{ why: 'offline', from: null }, 'Your bot is offline. Its games start once it connects.']]) {
    const x = await open(browser, at, '/bots/weekend-bot#ranked', PHONE, () => mine({ ...P0, on: true, rated: true, rating: R(1812, 236, 8), waits }));
    await x.p.getByText(text).waitFor();
    await fits(x.p); await shot(x.p, `waits-${waits.why}`); assert.deepEqual(x.bad, []);
  }
  // One that already played before there were ratings: nothing is turned on for it.
  now = mine({ ...P0, on: true, games: 40 });
  const old = await open(browser, at, '/bots/weekend-bot#ranked', PHONE, (q) => { if (q.method() === 'POST') posts.push(q.postDataJSON()); return now; });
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
  const { p, bad } = await open(browser, at, '/bots/weekend-bot#ranked', PHONE, (q) => { if (q.method() === 'POST') { const b = q.postDataJSON(); posts.push(b); now = b.commitment === 'x' ? { error: 'Paste the commitment.' } : mine({ ...l, commitment: c }); } return now; });
  await p.getByRole('button', { name: 'Commit to this version: weekend-bot' }).click();
  await p.getByLabel('Commitment').fill(zk);
  await fits(p); await shot(p, 'commit-form');
  await p.getByRole('button', { name: 'Commit', exact: true }).click();
  await p.getByText(`${zk.slice(0, 5)}…${zk.slice(-5)}`, { exact: true }).waitFor();      // short, and copied whole
  await p.evaluate(() => { Object.defineProperty(navigator, 'clipboard', { value: { writeText: async (t) => { window.COPIED = t; } } }); });
  await p.getByRole('button', { name: 'Copy the whole ID' }).click();
  await p.getByText('Copied', { exact: true }).waitFor();
  assert.equal(await p.evaluate(() => window.COPIED), zk);
  await p.getByRole('button', { name: 'New commitment: weekend-bot' }).waitFor();
  await fits(p); await shot(p, 'commit-set');
  // In a league: what's left of its updates, and what one does, before it's confirmed.
  const B = await open(browser, at, '/bots/weekend-bot#ranked', PHONE, () => mine({ ...l, commitment: c, rating: { rating: 1812, pm: 90, games: 30, placement: null, provisional: false, league: 'A League' }, updates: { league: 'A League', left: 0, most: 2, per: 'season' }, warn: [4, 3] }));
  await B.p.getByText('Keep it online: without 4 more rated games in the next 3 days it becomes inactive and loses its league.').waitFor();
  await B.p.getByRole('button', { name: 'New commitment: weekend-bot' }).click();
  await B.p.getByText('Another one now moves it down a league until next season. After an update it plays 6 placement games.').waitFor();
  await fits(B.p); await shot(B.p, 'update-limit');
  assert.deepEqual(B.bad, []);
  assert.deepEqual(posts, [{ do: 'commit', name: 'weekend-bot', commitment: zk }]);
  assert.deepEqual(bad, []);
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

test('a bot that runs on Battle Lab', { skip }, () => site(async (browser, at) => {
  const v = (tag, sha, status = 'passed') => ({ repo: 'https://github.com/nellfan/tank-rush', tag, file: 'tank-rush.wasm', license: 'MIT', commit: 'ab12cd34'.repeat(5), sha256: sha.repeat(64), status, why: null });
  const P0 = { rated: false, rating: null, verified: null, hidden_ok: false, on: false, today: 0, games: 0, version: null, commitment: null, waits: null }, C = { value: `sha256:${'f'.repeat(64)}`, kind: 'open', at: T };
  const mine = (practice, module, more = {}) => ({ user: { login: 'saturday' }, open: true, max: 3, max_games: 4, modules: true, rated_modules: true, licenses: ['MIT'], ladder: null, practice: { per_day: 12 },
    bots: practice ? [{ name: 'tank-rush', hidden: false, enabled: true, held: false, state: module.playing ? 'up' : 'down', key: null, module, source: null, contact: null, games: 1, renamed: null, test: null, ladder: null, practice }] : [], ...more });
  const posts = [];
  let now = mine();
  const answer = (q) => { if (q.method() === 'POST') { posts.push(q.postDataJSON()); now = mine({ ...P0, on: true, rated: true, waits: { why: 'offline', from: null } }, { playing: null, last: { ...v('v1', 'f', 'queued'), ahead: 0 } }); } return now; };
  const { p, bad } = await open(browser, at, '/bots/new', PHONE, answer);
  const choose = async (q) => { await q.getByText('Get verified (optional)').click(); await q.locator('#webassembly summary').click(); }, form = p.locator('#webassembly');
  // The form asks for everything at once.
  await choose(p);
  await p.getByText('We run exactly this file, and don’t compare it with the source.').waitFor();
  for (const [label, text] of [['Name (letters', 'tank-rush'], ['Public GitHub repository', 'https://github.com/nellfan/tank-rush'], ['Release tag', 'v1'], ['The .wasm file', 'tank-rush.wasm']]) await form.getByLabel(label).fill(text);
  await p.getByLabel('License').selectOption('MIT');
  await p.getByLabel('Rated games, once it passes its checks').check();
  await fits(p); await shot(p, 'module-form');
  await p.getByRole('button', { name: 'Submit for checks' }).click();
  await p.waitForURL(`${at}/bots/tank-rush#versions`);
  await p.getByText(/Version v1 ↗: waiting for its checks/).waitFor();
  await p.getByRole('link', { name: 'Ranked', exact: true }).click();
  await p.getByText('Its games start once a version passes its checks.').waitFor();
  assert.deepEqual(posts, [{ do: 'add', name: 'tank-rush', hidden: false, contact: '', module: { repo: 'https://github.com/nellfan/tank-rush', tag: 'v1', file: 'tank-rush.wasm', license: 'MIT' }, rated: true }]);
  // A relay that reads the license itself: no list to pick from, and a refusal keeps what was typed.
  const sent = [], why = 'No license found in nellfan/tank-rush at v2. Add a LICENSE file (GitHub can add one for you) and make a new release.';
  const finds = mine(null, null, { finds_license: true }), typed = [['Name (letters', 'tank-rush'], ['Public GitHub repository', 'https://github.com/nellfan/tank-rush'], ['Release tag', 'v2'], ['The .wasm file', 'tank-rush.wasm']];
  const y = await open(browser, at, '/bots/new', PHONE, (q) => { if (q.method() === 'POST') { sent.push(q.postDataJSON()); return { error: why }; } return finds; });
  await choose(y.p);
  await y.p.getByText('The repository needs a license file at that release.').waitFor();
  assert.equal(await y.p.locator('select[name=license]').count(), 0);
  for (const [label, text] of typed) await y.p.locator('#webassembly').getByLabel(label).fill(text);
  await y.p.getByLabel('Rated games, once it passes its checks').check();
  await y.p.getByRole('button', { name: 'Submit for checks' }).click();
  await y.p.getByText(why).waitFor();
  for (const [label, text] of typed) assert.equal(await y.p.locator('#webassembly').getByLabel(label).inputValue(), text);
  assert.ok(await y.p.getByLabel('Rated games, once it passes its checks').isChecked()); assert.deepEqual(sent[0].module, { repo: 'https://github.com/nellfan/tank-rush', tag: 'v2', file: 'tank-rush.wasm' });
  await fits(y.p); await shot(y.p, 'module-no-license'); assert.deepEqual(y.bad, []);
  const z = await open(browser, at, '/bots/tank-rush#versions', PHONE, () => mine(P0, { playing: v('v1', 'f'), last: { ...v('v2', 'e', 'queued'), ahead: 0, license: 'MIT OR Apache-2.0' } }, { finds_license: true }));
  await z.p.getByText(/Plays version v1 ↗: passed its checks\. License: MIT\./).waitFor(); await z.p.getByText(/Version v2 ↗: waiting for its checks\. License: MIT OR Apache-2\.0\./).waitFor();
  await shot(z.p, 'module-license');
  // Off, and how it goes on.
  const passed = { playing: v('v1', 'f'), last: v('v1', 'f') };
  for (const [name, practice, text, view = PHONE] of [['off', P0, 'Up to 12 rated games a day against Battle Lab’s bots. Its results and rating are public. It counts as verified, because Battle Lab runs it.'],
    ['on', { ...P0, on: true, rated: true, today: 4, games: 30, version: 'v1', commitment: C, rating: { rating: 1012, pm: 90, games: 30, placement: null, provisional: false } }, 'Rating 1012 ±90', WIDE],
    ['share', { ...P0, on: true, rated: true, waits: { why: 'share', from: Date.UTC(2027, 1, 1) / 1000 } }, 'Your account’s part of the money set aside for these games is used up. The next one can start at 00:00 UTC on February 1.'],
    ['closed', { ...P0, on: true, rated: true, waits: { why: 'closed', from: null } }, 'Battle Lab has paused the bots that run here. Ratings stay as they are.']]) {
    const x = await open(browser, at, '/bots/tank-rush#ranked', view, () => mine(practice, passed));
    await x.p.getByText(text).waitFor();
    assert.equal(await x.p.getByText(/runs on your computer|Commit to this version|New commitment|Get a rating|Practice games/).count(), 0);
    await fits(x.p); await shot(x.p, `module-${name}`); assert.deepEqual(x.bad, []);
  }
  // While the setting is off there is no word of it.
  const shut = await open(browser, at, '/bots/new', PHONE, () => mine(null, null, { rated_modules: false }));
  await choose(shut.p);
  await shut.p.getByText('it can be picked for playtests, unranked.').waitFor();
  assert.equal(await shut.p.getByLabel('Rated games').count(), 0);
  assert.deepEqual([...bad, ...shut.bad], []);
}));
