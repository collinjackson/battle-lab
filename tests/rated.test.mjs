// The rated game on the Arena: how it's picked (web/rated-core.js), and the page as it goes from a rated game to the Arena's own and back (web/rated.js).
// The page tests need a browser (playtest-browser.mjs) and libaw's pages (tools/vendor_libaw.sh). Every bot and rating is made up, and the relay is stubbed.
import assert from 'node:assert/strict';
import { existsSync, readFileSync } from 'node:fs';
import { join } from 'node:path';
import test from 'node:test';
import { boardOf, finished, listed, liveText, modelPicks, modelStandings, oddsKey, pick, pickNumber, pickResult, replayLink, replayOf, speedFor, standings, startAt } from '../web/rated-core.js';
import { PHONE, WEB, shot, site, skip } from './playtest-browser.mjs';

const row = (key, kind, rating, more = {}) => ({ key, name: key.toUpperCase(), page: `/bots/${key.toUpperCase()}`, kind, rating, pm: 80, provisional: false, ...more });
const ROWS = [row('a', 'open', 1000), row('b', 'sealed', 1100), row('c', 'open', 800), row('new', 'sealed', null), row('out', 'own', 1600)];
const at = (key) => `/replay?game=${encodeURIComponent(`/playtest/api/p/${key}/game/0.json`)}&kind=arena`;
const game = (key, x, y, more = {}) => ({ key, map: 'Small Field', day: 3, href: at(key), seats: [x, y].map((k) => { const r = ROWS.find((z) => z.key === k); return { key: k, name: r.name, page: `/bots/${r.name}`, picture: null, rating: r.rating, co: 'Andy' }; }), ...more });
const feed = (playing = [], games = [], more = {}) => ({ at: 1798800000, rows: ROWS, playing, next: [], games, leagues: [], closed: [], seasons: [], season: null, mine: false, ...more });

test('which game is featured: a bot from outside, first games, close ratings, and a tie by key', () => {
  const far = game('1', 'b', 'c'), near = game('2', 'a', 'b'), first = game('3', 'new', 'c'), outside = game('4', 'out', 'c');
  const of = (...g) => pick(feed(g))?.key;
  assert.equal(of(far, near), '2');
  assert.equal(of(far, near, first), '3');
  assert.equal(of(far, near, first, outside), '4');
  assert.equal(of(game('z', 'a', 'b'), game('y', 'b', 'a')), 'y');
  assert.equal(of({ ...outside, href: null }), undefined);
  assert.equal(of({ ...outside, seats: [outside.seats[0], { ...outside.seats[1], key: 'not in the list' }] }), undefined);
  assert.equal(pick(feed([far, outside]), new Set(['4'])).key, '1');
  assert.equal(pick(null), null);
  // The relay's choice, when it makes one.
  assert.equal(pick(feed([far, outside], [], { featured: '1' })).key, '1');
  assert.equal(pick(feed([far, outside], [], { featured: null })), null);
});

test('a game’s turns, address and place in the feed', () => {
  const t = (turn, more = {}) => ({ turn, player: 1, steps: [], names: { 1: 'x (A)', 2: 'y (B)' }, ...more });
  assert.equal(finished({ meta: { live: true }, turns: [t(0, { live: true }), t(1, { live: true })] }).length, 1);      // from home: the last one goes on
  assert.equal(finished({ meta: { live: true }, turns: [t(0), t(1)] }).length, 2);        // the League's own runner sends turns that are over
  assert.equal(finished({ meta: {}, turns: [t(0, { live: true }), t(1, { live: true, over: {} })] }).length, 2);
  assert.equal(finished(null).length, 0);
  const b = boardOf(t(4), game('k', 'out', 'b'), new Map(ROWS.map((r) => [r.key, r])));
  assert.deepEqual([b.game, b.turn, b.names, b.exhibition.seats[1].rated.rating, b.hurry], ['k', 4, { 1: 'OUT', 2: 'B' }, 1600, false]);
  assert.equal(replayOf(game('k', 'a', 'b')), '/playtest/api/p/k/game/0.json');
  assert.equal(replayOf({ href: '/replay?game=https%3A%2F%2Fexample.test%2Fx' }), null);
  assert.ok(listed(feed([], [game('k', 'a', 'b')]), 'k') && !listed(feed(), 'k'));
  // A link to a game goes to its replay once it's over, also after it has left the feed (only a game from home has an address then).
  assert.equal(replayLink(feed([game('k', 'a', 'b')]), 'k'), null);
  assert.equal(replayLink(feed([], [game('k', 'a', 'b')]), 'k'), game('k', 'a', 'b').href);
  assert.equal(replayLink(feed(), 'home:c09b51cba2-0'), '/replay?game=%2Fplaytest%2Fapi%2Fp%2Fc09b51cba2%2Fgame%2F0.json&kind=arena');
  assert.equal(replayLink(feed(), 'league:abc'), null); assert.equal(replayLink(feed(), null), null);
  assert.deepEqual([0, 1, 3, 6].map(speedFor), [1.5, 2, 2.5, 3]);
  assert.deepEqual([liveText(0, 9e6), liveText(2, 5000), liveText(2, 200000)], ['Live', 'Under 1 min behind', '3 min behind']);
  assert.deepEqual([1, 6, 7].map(startAt), [0, 0, 6]);
  assert.deepEqual(standings(ROWS, ['C', 'NEW'], 2).map((r) => [r.place, r.name, r.on]), [[1, 'OUT', false], [2, 'B', false], [4, 'C', true], [null, 'NEW', true]]);
  assert.ok(!standings(ROWS.map((r) => ({ ...r, off: r.name === 'B' })), ['C'], 9).some((r) => r.name === 'B'));
});

const SAID = (game, gold = 60) => [{ label: 'Sonnet 5.5', username: 'Claude', side: 'OUT', price: gold / 200, reason: 'Its rating is 500 higher' }, { label: 'Terra', username: 'GPT', side: 'B', price: 0.1, reason: 'From day 4: <b>more</b> units' }, { label: 'Helium', username: 'Gemini', side: 'OUT', price: 1, reason: '' }];
const RECORDS = [{ label: 'Sonnet 5.5', username: 'Claude', side: '7 of 11', price: 0.64, reason: '+120' }, { label: 'Terra', username: 'GPT', side: 'x', price: 0, reason: '' }];
test('the AI models’ picks on a game', () => {
  assert.deepEqual(['record', 'league:ca9076945a7d92246ab4', 'home:82a221ce37-1'].map(pickNumber), ['95422934456', '90565547803', '98673791705']);        // as tests/test_rated_desk.py has them
  const g = game('k', 'out', 'b'), of = (w) => modelPicks(SAID(), RECORDS, g, w);
  assert.deepEqual(of().map((p) => [p.id, p.side, p.name, p.gold, p.record, p.result]), [['Claude', 1, 'OUT', 60, '7 of 11', ''], ['GPT', 2, 'B', 20, '', ''], ['Gemini', 1, 'OUT', 200, '', '']]);
  assert.deepEqual(of(1).map(pickResult), ['Right, +60', 'Wrong, −20', 'Right, +200']);
  assert.deepEqual(of(null).map(pickResult), Array(3).fill('Draw, stake back'));
  const at = (side) => modelPicks(SAID(), RECORDS, g, 2, [{ side, price: 0.8, reason: '85' }]);
  assert.deepEqual(at('OUT').map((p) => [p.at, pickResult(p)]), [[80, 'Wrong, −60'], [20, 'Right, +80'], [80, 'Wrong, −200']]);
  assert.deepEqual(at('B').map((p) => p.at), [null, null, null]);            // not this game's odds: even money
  assert.deepEqual(modelPicks(SAID(), null, game('k', 'a', 'c')), []);       // another game's
  assert.deepEqual(modelPicks(null, null, g), []);
});

test('the AI models\u2019 standing: most gold first, and only what reads as a record', () => {
  const r = (username, side, reason) => ({ username, label: username + ' 1', side, reason, price: 0.5 });
  assert.deepEqual(modelStandings([r('Claude', '18 of 26', '+685'), r('GPT', '3 of 9', '-120'), r('Gemini', '17 of 26', '+1135'), r('X', '0 of 0', '+0'), r('Y', '1 of 2', 'hello')]).map((m) => [m.id, m.right, m.games, m.gold]),
    [['Gemini', 17, 26, 1135], ['Claude', 18, 26, 685], ['GPT', 3, 9, -120]]);
  assert.deepEqual(modelStandings(null), []);
});

test('the site serves its files', () => {
  const sh = readFileSync(join(WEB, '../deploy/web.sh'), 'utf8'), app = readFileSync(join(WEB, '../server/app.py'), 'utf8');
  for (const f of ['rated.js', 'rated-core.js']) assert.ok(sh.includes(`$HERE/web/${f}`) && sh.includes(`|${f}|`) && app.includes(`"${f}"`), f);
});

// A 4 by 4 board: each side has an HQ and an Infantry; each turn moves one of them.
const board = (turn, more = {}) => {
  const player = turn % 2 + 1, day = Math.floor(turn / 2) + 1, unit = (id, owner, x, y) => ({ id, owner, kind: 'Infantry', x, y, hp: { lo: 100, hi: 100 }, moved: false, fuel: 99, ammo: 0 });
  const p = (id, co) => ({ id, co, team: String(id), order: id, funds: 1000, meter: 0, cop_cost: 27000, scop_cost: 54000, power: 'N', eliminated: false });
  return { format: 'libaw-storyboard', version: 1, day, turn, player, countries: { 1: 'os', 2: 'bm' }, names: { 1: 'one (A)', 2: 'two (B)' }, steps: [{ type: 'end' }],
    start: { day, current: player, width: 4, height: 4, terrain: [42, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 47], buildings: [[0, 0, { terrain: 42, owner: 1, capture: 20 }], [3, 3, { terrain: 47, owner: 2, capture: 20 }]], units: { 1: unit(1, 1, 1, 0), 2: unit(2, 2, 2, 3) }, players: [p(1, 'Andy'), p(2, 'Max')], weather: 'C', fog: false, funds_per_property: 1000, unit_limit: 50, powers: true }, ...more };
};
const HOUSE = { ...board(8), game: 1798800001, live: true, names: { 1: 'Fangbot', 2: 'Moonbot' }, exhibition: { map: 'House Field', mode: 'live', max_days: 20, seats: { 1: { name: 'Fangbot', engine: 'greedy AI' }, 2: { name: 'Moonbot', engine: 'greedy AI' } } } };
const MARKET = { market: { id: 7, status: 'open', title: 'Arena game #1798800001: Fangbot vs Moonbot', external_id: '1798800001', outcomes: [{ id: 1, name: 'Fangbot', price: 0.5 }, { id: 2, name: 'Moonbot', price: 0.5 }] }, phase: 'live', trades: [], model: [], updated_at: '2027-01-01T00:00:00Z' };
const LIBAW = join(WEB, '../vendor/libaw'), no = skip || (!existsSync(join(LIBAW, 'web/replay.html')) && 'needs tools/vendor_libaw.sh');

/** S: what the relay says now: {feed, games: {key: its replay}, me}. The page's clock stands still but for run() and until(), which let the page finish its
 * requests after each of its seconds: how fast the machine is changes nothing. */
async function arena(browser, at, S, view, q = '') {
  const c = await browser.newContext(view), p = await c.newPage(), bad = [], asked = [], picked = [];
  p.on('pageerror', (e) => { if (!/Failed to fetch/.test(e.message)) bad.push(e.message); });
  const T0 = Date.parse('2027-01-01T00:00:00Z'), open = new Set();
  await p.clock.install({ time: T0 });
  await p.clock.pauseAt(T0 + 1000);
  p.on('request', (r) => open.add(r));
  for (const e of ['requestfinished', 'requestfailed']) p.on(e, (r) => open.delete(r));
  await p.route((u) => u.origin !== at, (r) => r.abort());
  await p.route((u) => u.origin === at && !/^\/[^/]*\.(js|css|svg|html)$/.test(u.pathname), (r) => {
    const u = new URL(r.request().url()).pathname, f = u.startsWith('/libaw/') && join(LIBAW, u.slice(7)), json = (d) => (d ? r.fulfill({ json: d }) : r.fulfill({ status: 404, json: {} }));
    if (u === '/arena') return r.fulfill({ body: readFileSync(join(WEB, 'exhibition.html'), 'utf8'), contentType: 'text/html' });
    if (f) return existsSync(f) ? r.fulfill({ body: readFileSync(f), contentType: { js: 'text/javascript', html: 'text/html', json: 'application/json', css: 'text/css' }[f.split('.').pop()] ?? 'application/octet-stream' }) : json(null);
    if (u === '/league/api/live.json' || u.startsWith('/playtest/api/p/')) asked.push([u, r.request().headers().cookie]);
    if (u === '/league/api/live.json') return json(S.feed);
    if (u.startsWith('/playtest/api/p/')) return json(S.games[u.split('/')[4]]);
    if (u === '/stream-picks.json') { const n = new URL(r.request().url()).searchParams.get('game'); picked.push(n); return S.picks === undefined ? json(null) : json({ picks: n === pickNumber('record') ? S.records ?? [] : S.picks[n] ?? [] }); }
    if (u === '/exhibition.json') return json(HOUSE);
    if (u === '/market/v1/state') return json(S.market ?? MARKET);
    if (u === '/market/v1/me') return json({ account: { username: 'eve', gold: 900, betting_power: 900, positions: S.holds ? [{ outcome_id: 1, outcome_name: 'Fangbot', shares: 10, total_cost: 5 }] : [], open_orders: [] } });
    return json(u.endsWith('leaderboard') ? { entries: [] } : u.endsWith('.json') ? {} : null);
  });
  if (S.holds) await p.addInitScript(() => localStorage.setItem('battle-lab-market-session', 'x'));
  if (S.tab) await p.addInitScript((id) => sessionStorage.setItem('battle-lab-tab:/arena', id), S.tab);
  await p.goto(`${at}/arena${q}`);
  // Nothing is being asked for, and a while later still nothing: what an answer led to has begun too.
  const settled = async () => { for (let quiet = 0; quiet < 3;) { await p.waitForTimeout(5); await p.evaluate(() => 0); quiet = open.size ? 0 : quiet + 1; } };
  const run = async (s) => { for (let i = 0; i < s; i++) { await p.clock.runFor(1000); await settled(); } };
  /** Runs the page's clock until the text in `where` matches, for at most s of its seconds. */
  const until = async (where, what, s = 60) => {
    for (let i = 0; ; i++) {
      const now = await p.locator(where).evaluateAll((l) => l.map((e) => e.innerText).join(' '));
      if (what.test(now)) return;
      assert.ok(i < s, `${where} after ${s} s: ${now}`);
      await run(1);
    }
  };
  await settled();
  return { p, c, bad, asked, picked, run, until, seats: () => p.locator('#players').innerText(), text: (id) => p.locator(id).innerText() };
}
const live = (n) => ({ format: 'libaw-game', meta: { live: true }, turns: Array.from({ length: n }, (_, i) => board(i)) });
const ended = (n) => ({ format: 'libaw-game', meta: {}, turns: [...live(n - 1).turns, board(n - 1, { over: { winners: ['1'], losers: ['2'], message: '' } })] });

test('from a rated game to its result, and to the Arena’s own game', { skip: no }, () => site(async (browser, at) => {
  for (const [size, view] of [['phone', PHONE], ['wide', { viewport: { width: 1280, height: 900 } }], ['dark', { viewport: { width: 1280, height: 900 }, colorScheme: 'dark' }]]) {
    const S = { feed: feed([game('r1', 'out', 'b'), game('r2', 'a', 'c')]), games: { r1: live(2), r2: live(2) } };
    const { p, bad, asked, run, until, seats, text } = await arena(browser, at, S, view);
    await until('#mmeta', /^Live · .*Day 1/);
    assert.equal(await text('#mtitle'), 'OUT vs B');
    assert.match(await seats(), /OUT\s+1600 ±80[^]*B\s+1100 ±80/);
    assert.equal(await p.locator('#players').getByRole('link', { name: 'OUT' }).getAttribute('href'), '/bots/OUT');
    assert.equal(await text('#bbar .bb-grow'), 'Featured rated game');
    // Beside it: the ratings with the two players marked, and the other game's market only for who asks.
    assert.equal(await p.locator('#xbet').isVisible(), false);
    assert.match(await text('#xleague'), /1\s+OUT playing\s+1600 ±80\s+2\s+B playing\s+1100[^]*3\s+A\s+1000/);
    assert.deepEqual(await p.locator('#xleague tr.on a').allInnerTexts(), ['OUT', 'B']);
    assert.equal(await p.locator('#rated-line').isVisible(), false);
    assert.equal(await p.getByRole('tab', { name: 'Commentary' }).count(), 0);
    assert.equal(await p.locator('#mk-band').count(), 0);
    assert.ok(asked.every(([, cookie]) => !cookie));
    assert.ok(await p.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    await shot(p, `arena-rated-${size}`);
    // The Arena's own game, and back.
    await p.getByRole('tab', { name: 'Bet' }).click();
    assert.match(await text('#xbet'), /This market is on the Arena’s own game/);
    await shot(p, `arena-rated-bet-${size}`);
    await p.getByRole('button', { name: 'Show that game' }).click();
    await run(4);
    assert.match(await seats(), /Fangbot[^]*Moonbot/);
    assert.equal(await text('#bbar .bb-grow'), 'Bot game, not rated');
    assert.match(await text('#rated-line'), /^Rated game now: OUT vs B\./);
    assert.doesNotMatch(await text('#xbet'), /not the one on the board/);
    await shot(p, `arena-house-${size}`);
    await run(25);
    assert.match(await seats(), /Fangbot/);      // it stays where the visitor put it
    await p.getByRole('button', { name: 'Watch it' }).click();
    await run(4);
    assert.match(await seats(), /OUT/);
    // It ends: for a moment it's in no list, then among the results. The next one waits for it.
    S.games.r1 = ended(3); S.feed = feed([game('r2', 'a', 'c')]);
    await until('#gameover span', /^OUT wins$/);
    S.feed = feed([game('r2', 'a', 'c')], [game('r1', 'out', 'b')]);
    await run(3);
    assert.match(await seats(), /OUT/);
    await until('#mtitle', /^A vs C$/);
    S.games.r2 = ended(3); S.feed = feed([], [game('r2', 'a', 'c')]);
    await until('#players', /Fangbot[^]*Moonbot/, 90);
    assert.equal(await p.locator('#rated-line').isVisible(), false);
    assert.equal(await p.getByRole('tab', { name: 'League' }).count(), 0);
    assert.deepEqual(bad, []);
    await p.context().close();
  }
}));

test('the models’ picks beside a rated game, and who was right', { skip: no }, () => site(async (browser, at) => {
  const desk = { viewport: { width: 1280, height: 900 } }, tv = { viewport: { width: 1280, height: 720 } };
  for (const [size, view, q, box] of [['phone', PHONE, '', '.xpicks'], ['wide', desk, '', '.xpicks'], ['stream', tv, '?stream=1', '#sx-desk'], ['stream-phone', { viewport: { width: 1080, height: 1920 } }, '?stream=1&layout=vertical', '#sx-desk']]) {
    const S = { feed: feed([game('r1', 'out', 'b')]), games: { r1: live(2) }, picks: {} }, { p, bad, picked, run, until, text } = await arena(browser, at, S, view, q);
    await until(q ? '#sx-pt' : '#mmeta', /Live/);
    assert.equal(await p.locator(box).isVisible(), false);       // none yet: no empty box
    S.picks[pickNumber(oddsKey('r1'))] = [{ side: 'OUT', price: 0.8, reason: '80' }]; S.picks[pickNumber('r1')] = SAID(); S.records = RECORDS;
    await until(box, /Helium/);
    const first = await text(box);
    assert.match(first, /AI models’ picks, in play gold[^]*Sonnet 5\.5[^]*60 on OUT at 80%[^]*Its rating is 500 higher[^]*Terra[^]*20 on B at 20%[^]*From day 4: <b>more<\/b> units[^]*200 on OUT/);
    const standing = async () => assert.match(q ? await text(box) : await text('.xmodels'), q ? /7 of 11 right/ : /1\s+Sonnet 5\.5 Claude\s+7 of 11\s+\+/);     // as the game began, to its end
    await standing(); assert.doesNotMatch(first, /Right|Wrong/);
    if (q) assert.ok(await p.locator('#sx-pt').evaluate((e) => e.offsetHeight > 10) && await p.getByText('Add your bot').isVisible());
    await shot(p, `arena-picks-${size}`);
    assert.ok(await p.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    const n = picked.length;
    await run(40); assert.equal(picked.length, n);       // all three are there: not asked for again
    S.records = [{ ...RECORDS[0], side: '8 of 12' }];
    S.games.r1 = ended(3); S.feed = feed([], [{ ...game('r1', 'out', 'b'), winner: 1 }]);
    await until(box, /Right/);
    const last = await text(box);
    assert.match(last, /Right, \+15[^]*Wrong, −20[^]*Right, \+50/); await standing();
    await shot(p, `arena-picks-${size}-after`);
    await until(q ? '#sx-seats' : '#players', /Fangbot/);
    if (!q) assert.equal(await p.locator('.xpicks').isVisible(), false);
    assert.doesNotMatch(await p.locator('body').innerText(), /AI models’ picks/);
    assert.deepEqual(bad, []);
    await p.context().close();
  }
}));

test('a tab that was taken away isn’t opened again for who had it open', { skip: no }, () => site(async (browser, at) => {
  const { p, bad, run } = await arena(browser, at, { tab: 'xt-board', feed: feed([game('r1', 'out', 'b')]), games: { r1: live(2) } }, PHONE);
  await run(8);
  assert.deepEqual(await p.locator('#players .smeter .stars').evaluateAll((l) => l.map((e) => e.title)), ['0 / 27,000 (COP) / 54,000 (SCOP)', '0 / 27,000 (COP) / 54,000 (SCOP)']);      // and each CO's power meter
  assert.deepEqual([await p.locator('#xboard').isVisible(), await p.locator('#xleague').isVisible()], [false, true]);
  assert.deepEqual(bad, []);
  await p.context().close();
}));

test('a game that leaves the public feed leaves the page, and nothing says so', { skip: no }, () => site(async (browser, at) => {
  const S = { feed: feed([game('r1', 'out', 'b')]), games: { r1: live(2) } }, { p, bad, run, seats } = await arena(browser, at, S, PHONE);
  await run(8);
  assert.match(await seats(), /OUT/);
  S.feed = feed([]); S.feed.rows = ROWS.filter((r) => r.key !== 'out');
  assert.ok(await p.locator('#xleague').isVisible());
  await run(24);
  assert.ok(await p.locator('#xbet').isVisible());       // the pane there was before
  assert.match(await seats(), /Fangbot/);
  assert.doesNotMatch(await p.locator('body').innerText(), /OUT\b|[Hh]idden/);
  S.feed = null;      // the League closes
  await run(12);
  assert.match(await seats(), /Fangbot/);
  assert.deepEqual(bad, []);
}));

test('who holds a bet stays on that game, and may look at the other', { skip: no }, () => site(async (browser, at) => {
  const S = { holds: true, feed: feed([game('r1', 'out', 'b')]), games: { r1: live(2) } }, { p, bad, run, seats } = await arena(browser, at, S, PHONE);
  await run(15);
  assert.match(await seats(), /Fangbot/);
  await p.getByRole('button', { name: 'Watch it' }).click();
  await run(4);
  assert.match(await seats(), /OUT/);
  assert.ok(await p.locator('#xbet').isVisible());
  await p.getByRole('button', { name: 'Show that game' }).click();
  await run(4);
  assert.match(await seats(), /Fangbot/);
  assert.deepEqual(bad, []);
}));

test('an address can name the game, and can turn rated games off', { skip: no }, () => site(async (browser, at) => {
  const S = { feed: feed([game('r1', 'out', 'b'), game('r2', 'a', 'c')]), games: { r1: live(2), r2: live(2) } };
  const one = await arena(browser, at, S, PHONE, '?game=r2');
  await one.run(8);
  assert.equal(await one.text('#mtitle'), 'A vs C');
  const off = await arena(browser, at, S, PHONE, '?rated=0');
  await off.run(15);
  assert.match(await off.seats(), /Fangbot/);
  assert.equal(off.asked.length, 0);
}));

test('the stream', { skip: no }, () => site(async (browser, at) => {
  for (const [name, view, q] of [['stream', { viewport: { width: 1280, height: 720 } }, '?stream=1'], ['stream-phone', { viewport: { width: 1080, height: 1920 } }, '?stream=1&layout=vertical']]) {
    const S = { feed: feed([game('r1', 'out', 'b')]), games: { r1: live(2) } }, { p, bad, run, until, text } = await arena(browser, at, S, view, q);
    await until('#sx-pt', /^Rated · Live/);
    assert.match(await text('#sx-seats'), /OUT[^]*1600[^]*B[^]*1100/);
    assert.match(await text('#sx-stand'), /League[^]*OUT\s+1600 ±80/);
    assert.equal(await p.locator('.sx-join').isVisible(), true);
    assert.equal(await text('#sx-day'), 'Day 1');       // not the day limit of the game underneath
    for (const id of ['#sx-odds', '#sx-desk']) assert.equal(await p.locator(id).isVisible(), false);
    await shot(p, `arena-${name}`);
    // The Arena's own game ends meanwhile: its result is shown once the stream is back on it.
    S.market = { ...MARKET, market: { ...MARKET.market, id: 8, title: 'Arena game #1798800002: Fangbot vs Moonbot', external_id: '1798800002' }, updated_at: '2027-01-01T01:00:00Z',
      last_result: { market_id: 7, title: MARKET.market.title, status: 'resolved', resolved_at: new Date(await p.evaluate(() => Date.now())).toISOString(), winning_outcome: { name: 'Fangbot' }, results: [] } };
    await run(16);
    assert.equal(await p.locator('#sx-result').count(), 0);
    S.games.r1 = ended(3); S.feed = feed([], [game('r1', 'out', 'b')]);
    await run(28);
    assert.match(await text('#sx-seats'), /OUT/);
    await until('#sx-seats', /Fangbot[^]*Moonbot/);
    assert.equal(await text('#sx-pt'), 'Bot game, not rated');
    assert.match(await text('#sx-result'), /The Arena’s last game\s+Fangbot wins/i);
    assert.equal(await text('.sx-join'), 'Add your bot: battlelab.tv/bots');
    assert.equal(await p.locator('.sx-join').isVisible(), true);       // the Arena's own games too
    await shot(p, `arena-${name}-back`);
    assert.deepEqual(bad, []);
  }
}));
