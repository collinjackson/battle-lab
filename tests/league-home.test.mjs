// The League's home page (web/league-home.js), its place in the menu (web/nav.js) and /bots/new (web/bots.js). The page tests need a browser (playtest-browser.mjs).
// The relay is stubbed, and every rating and every bot but Battle Lab's and the open-source ones is made up.
import assert from 'node:assert/strict';
import { existsSync, readFileSync } from 'node:fs';
import { join } from 'node:path';
import test from 'node:test';
import { ago, beat, closedText, groups, playing } from '../web/league-home.js';
import { PHONE, WEB, shot, site, skip } from './playtest-browser.mjs';

const T = 1798800000, WIDE = { viewport: { width: 1280, height: 900 } }, B = 'B League', C = 'C League';
const row = (key, name, kind, league, rating, pm, more = {}) => ({ key, name, author: 'someone', page: `/bots/${key}`, kind, league, rating, pm, games: 9, placement: null, provisional: pm > 120, badges: { own: [], open: ['hosted', 'committed', 'open', 'web'], sealed: ['hosted', 'committed'] }[kind], off: false, inactive: false, picture: null, ...more });
const ROWS = [row('flakbot-53', 'FlakBot 53', 'sealed', B, 1990, 74), row('sami-rush', 'Sami-Rush', 'own', C, 2050, 160), row('greedy', 'Greedy', 'open', C, 800, 0, { fixed: true }), row('tag', '<b>tag</b>', 'own', null, null, null, { placement: [2, 6], author: '<i>eve</i>' }),
  row('idler', 'Idler', 'own', null, 1700, 90, { inactive: true })];
const seat = (key, before, after) => { const r = ROWS.find((x) => x.key === key); return { key, name: r.name, page: r.page, picture: null, rating: r.rating, co: 'Andy', ...(after ? { before, after } : {}) }; };
const game = (key, a, b, more = {}) => ({ key, map: 'Some Field', at: T - 300, day: 17, winner: 1, forfeit: null, late: {}, href: '/replay?game=x', seats: [a, b], ...more });
const PX = 'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==';
const FEED = { at: T, season: '2027-01', seasons: ['2026-12'], mine: false, leagues: [{ name: B, line: 1760 }, { name: C, line: null }], closed: [{ name: 'A League', bots: 6, need: 'verified' }, { name: 'S League', bots: 6, need: 'every_game' }], rows: ROWS,
  playing: [{ key: 'p1', map: 'Some Field', day: 9, board: PX, href: '/replay?game=live', seats: [seat('flakbot-53'), seat('greedy')] }, { key: 'p2', map: 'Other Field', day: null, board: null, href: null, seats: [seat('sami-rush'), seat('greedy')] }],
  games: [game('g1', seat('sami-rush', 2030, 2050), seat('greedy', 800, 800)), game('g0', seat('flakbot-53', 2000, 1990), seat('greedy'), { winner: 2, forfeit: 1, failed: 'no_answer' })],
  next: [{ key: 'n1', map: 'Some Field', seats: [seat('greedy'), seat('flakbot-53')] }] };

test('a result says each name once', () => {
  const g = (more) => beat(game('x', seat('greedy'), seat('flakbot-53'), more));
  assert.deepEqual(g({}), ['Greedy beat FlakBot 53', 'Day 17']);
  assert.deepEqual(g({ winner: 2, day: 30, limit: { props: [22, 30] } }), ['FlakBot 53 beat Greedy', 'Day limit, 30–22 properties']);
  assert.deepEqual(g({ winner: null, limit: { props: [9, 9] } }), ['Greedy and FlakBot 53 drew', 'Day limit, 9–9 properties']);
  assert.deepEqual(g({ forfeit: 2, failed: 'left' }), ['Greedy beat FlakBot 53', 'By forfeit: the other bot left']);
  assert.equal(g({ time: 60 })[1], 'The other bot ran out of time (60 minutes)');
});
test('the list in leagues', () => {
  const g = groups(FEED);
  assert.deepEqual(g.map((x) => [x.name, x.rows.map((r) => [r.place, r.name])]), [[B, [[1, 'FlakBot 53']]], [C, [[2, 'Sami-Rush'], [3, 'Greedy']]], ['First games', [[undefined, '<b>tag</b>']]], ['Inactive', [[undefined, 'Idler']]]]);
  const before = groups({ leagues: [], rows: ROWS.map((r) => ({ ...r, league: null, inactive: false })) });
  assert.deepEqual(before.map((x) => [x.name, x.rows.length]), [[null, 4], ['First games', 1]]);
  assert.deepEqual(groups({ leagues: [], rows: [] }), []);
  // On a break: off the list, unless it still plays.
  const off = ROWS.map((r) => ({ ...r, league: null, off: r.key === 'flakbot-53' })), names = (d) => groups({ leagues: [], rows: off, ...d }).flatMap((x) => x.rows.map((r) => r.key));
  assert.ok(!names({}).includes('flakbot-53') && names({}).length === ROWS.length - 1);
  assert.ok(names({ playing: [{ key: 'p', seats: [seat('flakbot-53'), seat('greedy')] }] }).includes('flakbot-53'));
  assert.deepEqual(Object.entries(playing(FEED)).map(([k, v]) => [k, v.length]), [['flakbot-53', 1], ['greedy', 2], ['sami-rush', 1]]);
});

test('words', () => {
  assert.deepEqual([0, 59, 60, 3599, 3600, 86400, 200000].map((s) => ago(T - s, T)), ['just now', 'just now', '1 min ago', '59 min ago', '1 h ago', '1 day ago', '2 days ago']);
  assert.deepEqual(FEED.closed.map(closedText), ['A League opens with 6 verified bots.', 'S League opens with 6 bots that we run or that prove every game.']);
});

/** answers: what the relay says each time it is asked; null: 404. */
async function open(browser, at, path, view, answers, more = {}) {
  const c = await browser.newContext(view), p = await c.newPage(), bad = [], asked = [];
  p.on('pageerror', (e) => bad.push(e.message));
  await p.clock.install();
  await p.route((u) => /^\/(league|bots)(\/(?!api)[^.]*)?$/.test(u.pathname), (r) => r.fulfill({ body: readFileSync(join(WEB, /^\/bots\/(?!new$)/.test(new URL(r.request().url()).pathname) ? 'bot.html' : `${new URL(r.request().url()).pathname.split('/')[1]}.html`), 'utf8'), contentType: 'text/html' }));
  await p.route((u) => /^\/(league|playtest)\/api\//.test(u.pathname), (r) => {
    const api = new URL(r.request().url()).pathname;
    if (api in more) return r.fulfill({ json: typeof more[api] === 'function' ? more[api](r.request()) : more[api] });
    if (api.startsWith('/league/api/final/')) return r.fulfill({ status: 404, json: {} });
    const d = answers[0];
    if (api.endsWith('/live.json')) { asked.push(api); if (answers.length > 1) answers.shift(); }
    return d ? r.fulfill({ json: api.endsWith('/open.json') ? { open: true } : d }) : r.fulfill({ status: 404, json: {} });
  });
  await p.goto(at + path);
  return { p, bad, asked };
}
const fits = async (p) => assert.ok(await p.evaluate(() => document.documentElement.scrollWidth <= innerWidth), 'the page is wider than the screen');

test('the page', { skip }, () => site(async (browser, at) => {
  for (const [size, view] of [['phone', PHONE], ['wide', WIDE], ['dark', { ...WIDE, colorScheme: 'dark' }]]) {
    const { p, bad } = await open(browser, at, '/league', view, [FEED]);
    await p.getByText('<i>eve</i>').waitFor();
    const bot = (key) => p.locator(`[data-key="${key}"]`);
    assert.equal(await bot('flakbot-53').getByRole('link', { name: 'Day 9 vs Greedy' }).getAttribute('href'), '/arena?game=p1');        // the featured game: the Arena has it
    assert.match(await bot('sami-rush').innerText(), /Starting vs Greedy/);
    assert.equal(await bot('sami-rush').getByRole('link').count(), 2);       // its page and its author's: a game that can't be watched yet is no link
    assert.equal(await p.getByRole('link', { name: 'Watch FlakBot 53 vs Greedy in the Arena, day 9' }).getAttribute('href'), '/arena?game=p1');
    assert.equal(await p.getByText('Watch in the Arena', { exact: true }).count(), 1);
    assert.match(await bot('g0').innerText(), /^Greedy beat FlakBot 53\s+By forfeit: no answer · Some Field · 5 min ago\s*$/);
    assert.ok(!/[▲▼]/.test(await p.locator('#league').innerText()));       // ratings are the list's
    assert.match(await p.locator('.fixed').getAttribute('title'), /never changes/);
    assert.equal(await p.getByRole('link', { name: 'Create bot' }).getAttribute('href'), '/bots/new');
    assert.equal(await p.getByRole('link', { name: 'Your bots' }).count(), 0);
    assert.equal(await p.getByRole('link', { name: 'Bot guide' }).getAttribute('href'), '/bots/guide');
    assert.doesNotMatch(await p.locator('#league').innerText(), /sealed/i);
    assert.equal(await bot('sami-rush').locator('.badges').count(), 0);
    const key = p.locator('details.foot');
    assert.equal(await key.evaluate((e) => e.open), false);
    await fits(p); await shot(p, `league-home-${size}`);
    await key.locator('summary').click();
    assert.match(await key.innerText(), /^About the ratings and badges\s+Ratings compare bots on Battle Lab\. Greedy is fixed at 800\. They aren’t AWBW ratings\.\s+A bot without a green badge runs on its author’s computer[^]*Private\s[^]*WebAssembly\s[^]*Proofs\s[^]*Committed\s[^]*GitHub\s+Its code is in a public repository/);
    assert.equal(await p.locator('.home *').evaluateAll((l) => l.filter((e) => /auto|scroll/.test(getComputedStyle(e).overflowY)).length), 0);      // the page scrolls, nothing in it does
    await fits(p);
    assert.deepEqual(bad, []);
  }
}));

test('the list comes in pages', { skip }, () => site(async (browser, at) => {
  const [at3, at4] = [3, 4].map((i) => ({ key: `b${i}`, name: `Bot ${i}`, page: `/bots/b${i}`, picture: null, rating: 2000 - i, co: 'Andy' }));
  const rows = Array.from({ length: 23 }, (_, i) => row(`b${i}`, `Bot ${i}`, 'own', null, 2000 - i, 90)), two = [game('p2', at3, at4), game('p3', at3, at4)].map((g) => ({ ...g, day: 3, href: null }));
  const { p, bad } = await open(browser, at, '/league', PHONE, [{ ...FEED, leagues: [], rows, playing: two }]), names = () => p.locator('.bot strong a').allTextContents();
  await p.getByText('1–10 of 23').waitFor();
  assert.equal(await p.getByRole('button', { name: 'Previous bots' }).isDisabled(), true);
  assert.match(await p.locator('[data-key=b3]').innerText(), /2 games now/);
  const more = p.getByRole('button', { name: 'More bots' });
  await more.click(); assert.equal((await names())[0], 'Bot 10');
  await p.clock.runFor(12500); assert.equal((await names())[0], 'Bot 10');       // news from the feed doesn't turn the page
  await more.click(); assert.equal((await names()).length, 3);
  assert.match(await p.locator('.pager').innerText(), /21–23 of 23/); assert.equal(await more.isDisabled(), true);
  assert.equal(await p.locator('[data-key=b22] .place').innerText(), '23');
  await fits(p); assert.deepEqual(bad, []);
}));

test('it follows the games, but not in a hidden tab', { skip }, () => site(async (browser, at) => {
  const later = structuredClone(FEED);
  Object.assign(later, { mine: true, playing: [], games: [game('g2', seat('greedy'), seat('sami-rush')), ...later.games] });
  later.rows[1].rating = 2100; later.rows[1].league = B;
  const { p, bad, asked } = await open(browser, at, '/league', { ...PHONE, reducedMotion: 'reduce' }, [FEED, later]);
  await p.locator('[data-key=greedy]').waitFor();
  await p.evaluate(() => { window.kept = document.querySelector('[data-key=idler]'); window.hide = (v) => { Object.defineProperty(document, 'hidden', { value: v, configurable: true }); document.dispatchEvent(new Event('visibilitychange')); }; window.hide(true); });
  await p.clock.runFor(60000);
  assert.equal(asked.length, 1);
  await p.evaluate(() => window.hide(false));
  await p.locator('[data-key=g2]').waitFor();
  assert.equal(asked.length, 2);
  assert.deepEqual(await p.locator('.bot strong a').evaluateAll((l) => l.slice(0, 2).map((a) => a.textContent)), ['Sami-Rush', 'FlakBot 53']);
  assert.ok(await p.evaluate(() => window.kept === document.querySelector('[data-key=idler]')));
  assert.equal(await p.getByText('Playing now').isVisible(), false);
  assert.equal(await p.getByRole('link', { name: 'Your bots' }).getAttribute('href'), '/bots');
  assert.equal(await p.evaluate(() => document.getAnimations().length), 0);
  await p.clock.runFor(12500);
  await p.waitForTimeout(100);
  assert.equal(asked.length, 3);
  assert.deepEqual(bad, []);
}));

test('a result has a picture of its last position, if there is one', { skip }, () => site(async (browser, at) => {
  const pictured = game('g1', seat('sami-rush'), seat('greedy'), { final: '/league/api/final/g1.json' }), gone = game('g0', seat('flakbot-53'), seat('greedy'), { final: '/league/api/final/g0.json' }), old = game('g2', seat('greedy'), seat('flakbot-53'));
  let times = 0;
  const { p, bad } = await open(browser, at, '/league', PHONE, [{ ...FEED, games: [pictured, gone, old] }], { '/league/api/final/g1.json': () => { times++; return { board: PX, scene: null }; } });
  await p.locator('[data-key=g1] .last img').waitFor();
  assert.equal(await p.locator('[data-key=g1] .last').getAttribute('href'), '/replay?game=x');
  assert.deepEqual(await p.locator('[data-key=g1] .last').evaluate((e) => [e.offsetWidth, e.offsetHeight]), [64, 64]);
  assert.equal(await p.locator('[data-key=g1]').getByRole('link').count(), 1);      // one link to a screen reader and the Tab key
  for (const k of ['g0', 'g2']) assert.equal(await p.locator(`[data-key=${k}] .last`).count(), 0);
  const lefts = (q) => q.locator('.result .what').evaluateAll((l) => [...new Set(l.map((e) => Math.round(e.getBoundingClientRect().left - e.closest('.results').getBoundingClientRect().left)))]);
  assert.deepEqual(await lefts(p), [76]);       // the titles line up
  await p.clock.runFor(25000);
  assert.equal(times, 1);
  await fits(p); assert.deepEqual(bad, []);
  const none = await open(browser, at, '/league', PHONE, [{ ...FEED, games: [gone, old] }]);
  await none.p.locator('.last').waitFor({ state: 'detached' });
  await none.p.locator('[data-key=g2]').waitFor();
  assert.deepEqual(await lefts(none.p), [0]);      // no picture at all: no space for one
}));

const LIBAW = join(WEB, '../vendor/libaw/web'), noLibaw = !existsSync(join(LIBAW, 'js/art.js')) && 'needs tools/vendor_libaw.sh';
const SCENE = { turn: 7, w: 2, h: 2, t: [1, 42, 28, 3], o: [[1, 'os']], u: [[0, 'bm', 'Md. Tank'], [3, 'os', 'Infantry']] };
// Made-up places on the sheet.
const WATER = { sheet: 'https://awbw.amarriner.com/terrain/terrain_spritesheet.png', tiles: { clear: Object.fromEntries(['plain', 'wood', 'orangestarhq', 'orangestarcity', ...Array.from({ length: 256 }, (_, i) => `sea${i}`)].map((n) => [n, [0, 0, 16, 16]])) } };
test('what a board is drawn with', { skip: noLibaw }, async () => {
  const { plan } = await import('../web/board-picture.js'), art = await import(join(LIBAW, 'js/art.js')), names = JSON.parse(readFileSync(join(LIBAW, 'assets/terrain-map.json')));
  const d = plan(SCENE, names, WATER.tiles.clear, art);
  assert.deepEqual(d.filter((x) => x.unit), [{ unit: 'bmmd.tank', x: 0, y: 0 }, { unit: 'osinfantry', x: 1, y: 1 }]);
  assert.match(d.find((x) => x.name && x.x === 1 && x.y === 0 && x.name !== 'plain').name, /^orangestar/);
  assert.match(d.find((x) => x.x === 0 && x.y === 1).name, /^sea\d/);
  assert.throws(() => plan({ ...SCENE, t: [1, 1, 1, 9999] }, names, WATER.tiles.clear, art), /no tile/);
});

const ARENA = { key: 'arena:5', map: 'Third Field', day: 4, href: '/arena', board: PX, scene: { ...SCENE, turn: 2 }, seats: [{ name: 'Fangbot', engine: 'FlakBot 53', co: 'Andy' }, { name: '<u>bot</u>', engine: 'Greedy', co: 'Max' }] };
test('boards in AWBW’s art, drawn once a turn, and no Arena game', { skip: skip || noLibaw }, () => site(async (browser, at) => {
  const first = { ...FEED, arena: ARENA, playing: [{ ...FEED.playing[0], scene: SCENE }] }, same = structuredClone(first), next = structuredClone(first);
  same.playing[0].seats[0].rating = 1991; next.playing[0].scene.turn = 8; next.playing[0].day = 10;
  for (const works of [true, false]) {
    const { p, bad } = await open(browser, at, '/bot-picture.js', PHONE, [first, same, next]);
    const got = [];
    await p.route('https://awbw.amarriner.com/**', (r) => { got.push(r.request().url()); return works ? r.fulfill({ contentType: 'image/png', body: Buffer.from(PX.split(',')[1], 'base64') }) : r.abort(); });
    await p.route((u) => u.pathname.startsWith('/libaw/web/'), (r) => { const f = new URL(r.request().url()).pathname.slice('/libaw/web/'.length); return r.fulfill({ body: readFileSync(join(LIBAW, f)), contentType: f.endsWith('.js') ? 'text/javascript' : 'application/json' }); });
    await p.route('**/awbw-water.json', (r) => r.fulfill({ json: WATER }));
    await p.goto(`${at}/league`);
    const card = p.locator('[data-key=p1]');
    await card.waitFor();
    assert.equal(await p.locator('[data-key="arena:5"]').count(), 0);      // not rated, so not here
    await card.scrollIntoViewIfNeeded();
    if (!works) {
      await p.waitForTimeout(300);
      assert.equal(await p.locator('.match canvas').count(), 0);
      assert.equal(await p.locator('.match .board img').count(), 1);
      continue;
    }
    await card.locator('canvas').waitFor();
    assert.ok(got.every((u) => u === WATER.sheet || u.endsWith('/bmmd.tank.gif') || u.endsWith('/osinfantry.gif')), got.join());
    await p.evaluate(() => { window.was = document.querySelector('[data-key=p1] canvas'); });
    await p.clock.runFor(12500);
    await p.getByText('1991').waitFor();
    assert.ok(await p.evaluate(() => window.was === document.querySelector('[data-key=p1] canvas')));
    await p.clock.runFor(12500);
    await card.getByText('Day 10').waitFor();
    await p.waitForFunction(() => { const c = document.querySelector('[data-key=p1] canvas'); return c && c !== window.was; });
    assert.equal(new Set(got).size, got.length);      // each picture is asked for once
    await fits(p); assert.deepEqual(bad, []);
  }
}));

const MENU = (p) => p.locator('.nav-panel a').evaluateAll((l) => l.map((a) => a.firstChild.textContent));
test('the menu has League only for who may see it, and Bots for the others', { skip }, () => site(async (browser, at) => {
  const shut = await open(browser, at, '/league', PHONE, [null]);
  await shut.p.getByText('The league isn’t open.').waitFor();
  assert.deepEqual(await MENU(shut.p), ['Arena', 'Battleground', 'Spectate', 'Maps', 'Playtest', 'Bots', 'News']);
  const { p } = await open(browser, at, '/league', PHONE, [FEED]);
  await p.locator('#nav-league').waitFor({ state: 'attached' });
  assert.deepEqual(await MENU(p), ['League', 'Arena', 'Battleground', 'Spectate', 'Maps', 'Playtest', 'News']);
  assert.equal(await p.locator('.nav-toggle-text').textContent(), 'League');
  await p.goto(`${at}/bots`);
  assert.equal(await p.locator('.nav-toggle-text').textContent(), 'League');
}));

test('/bots/new', { skip }, () => site(async (browser, at) => {
  const API = '/playtest/api/my-bots', mine = (bots, user = { login: 'eve' }) => ({ user, bots, max: 5, open: true });
  const out = await open(browser, at, '/bots/new', PHONE, [null], { [API]: mine([], null) });
  assert.equal(await out.p.getByRole('link', { name: 'Sign in with Twitch' }).getAttribute('href'), '/auth/twitch/start?back=%2Fbots%2Fnew');
  const had = { name: 'old-bot', label: null, state: 'down', games: 0, enabled: true, hidden: false, source: null }, posts = [];
  const { p, bad } = await open(browser, at, '/bots/new', PHONE, [null], { [API]: (q) => { if (q.method() !== 'POST') return mine([had]); posts.push(q.postDataJSON()); return { ...mine([had, { ...had, name: 'new-bot' }]), key: 'KEY-1' }; } });
  await p.getByLabel(/^Name/).fill('new-bot');
  assert.equal(await p.getByText('old-bot').count(), 0);
  assert.equal(await p.getByRole('link', { name: 'Your bots' }).getAttribute('href'), '/bots');
  await fits(p); await shot(p, 'bots-new-phone');
  await p.getByRole('button', { name: 'Add and get its key' }).click();
  await p.getByText('KEY-1').waitFor();
  assert.equal(new URL(p.url()).pathname, '/bots/new');
  assert.equal(posts[0].do, 'add');
  assert.deepEqual(bad, []);
}));

test('the site serves /bots/new and the page’s files', () => {
  const sh = readFileSync(join(WEB, '../deploy/web.sh'), 'utf8');
  assert.ok(sh.indexOf('/bots/new\\"') < sh.indexOf('/bots/:name([^/.]+)\\"') && sh.includes('/(bots|bots.html|bots/new)'));
  for (const f of ['league-home.js', 'board-picture.js', 'bot-picture.js', 'badges.js']) assert.ok(sh.includes(`$HERE/web/${f}`), f);
});

test('what the badges say, by mouse, key and touch', { skip }, () => site(async (browser, at) => {
  const all = row('long', 'A-bot-with-a-name-as-long-as-31', 'own', C, 1480, 130, { badges: ['hosted', 'proofs', 'committed', 'open', 'web'], repo: 'https://github.com/example/long', proven: { proven: 6, asked: 6 } }), feed = { ...FEED, rows: [...ROWS, all] };
  for (const [size, view] of [['phone', { ...PHONE, hasTouch: true }], ['narrow', { viewport: { width: 320, height: 700 }, hasTouch: true }], ['wide', WIDE]]) {
    const { p, bad } = await open(browser, at, '/league', view, [feed]), r = p.locator('[data-key="long"]'), b = r.getByRole('button'), tip = p.locator('.badge-tip');
    await b.waitFor();
    assert.match(await b.getAttribute('aria-label'), /^WebAssembly: .* Proofs: .* 6 of 6 random turns proven\. Committed: /); assert.ok(!/Open source/.test(await p.locator('body').innerText()));
    const mark = r.getByRole('link', { name: 'A-bot-with-a-name-as-long-as-31 on GitHub' }); assert.equal(await mark.getAttribute('href'), 'https://github.com/example/long'); assert.equal(await p.locator('a.repo').count(), 1);       // the others have none
    const box = (x) => x.boundingBox(), row = await box(r), score = await box(r.locator('.score')), name = await box(r.getByRole('link').first()), repo = await box(mark), area = await box(b);
    assert.ok(score.x + score.width <= row.x + row.width + 1 && area.x + area.width <= score.x + 4 && name.width > 60 && area.height >= 24, JSON.stringify({ row, score, name, area }));
    assert.ok(repo.width >= 32 && repo.height >= 36 && repo.x + repo.width <= score.x + 14, JSON.stringify({ repo, score }));
    await r.scrollIntoViewIfNeeded();
    if (size === 'wide') {
      await b.hover(); assert.match(await tip.innerText(), /Proofs/);
      await p.mouse.move(0, 0); assert.equal(await tip.count(), 0);
      await r.getByRole('link').first().focus(); await p.keyboard.press('Tab'); assert.equal(await tip.count(), 1);
      await p.keyboard.press('Escape'); assert.equal(await tip.count(), 0);
    } else {
      await b.tap(); assert.match(await tip.innerText(), /WebAssembly/);
      const t = await box(tip); assert.ok(t.x >= 0 && t.x + t.width <= view.viewport.width && t.y >= 0, JSON.stringify(t));
      await shot(p, `league-badges-${size}`);
      await b.tap(); assert.equal(await tip.count(), 0);
      await b.tap(); await p.getByRole('heading', { name: 'League', exact: true }).tap(); assert.equal(await tip.count(), 0);
    }
    await fits(p); assert.deepEqual(bad, []);
  }
}));
