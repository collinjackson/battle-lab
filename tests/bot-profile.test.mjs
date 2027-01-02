// A bot's profile (web/bot.js), its picture and the picker (web/bot-picture.js), and the form on /bots. The page tests need a browser (playtest-browser.mjs); the relay is stubbed,
// every bot but Battle Lab's and the open-source ones is made up, and no picture is asked of AWBW: ART, a folder of its files, stands in for it, or no picture loads.
import assert from 'node:assert/strict';
import { existsSync, readFileSync } from 'node:fs';
import { basename, join } from 'node:path';
import test from 'node:test';
import { covered, endText, facts, historyOf, placingText, totals } from '../web/bot.js';
import { scale, sources, standing } from '../web/bot-picture.js';
import { versionNow } from '../web/versions.js';
import { PHONE, WEB, shot, site, skip } from './playtest-browser.mjs';

const T = 1798545600, D = 86400, WIDE = { viewport: { width: 1280, height: 900 } }, DARK = { colorScheme: 'dark' }, LIGHT = { colorScheme: 'light' };
const n = (won, lost, drawn = 0, unfinished = 0) => ({ won, lost, drawn, unfinished });
const row = (name, page, ...x) => ({ name, ...(page ? { page } : {}), ...n(...x) });
const TANK = { kind: 'unit', name: 'Tank', army: 'os', label: 'Orange Star Tank' }, CO = { kind: 'co', name: 'Sami', label: 'Sami' };
const by = { opponent: [row('FlakBot', '/bots/flakbot', 1, 20), row('Counterpoint', '/bots/counterpoint', 8, 13, 1), row('JakeMan', '/bots/jakeman', 12, 9, 0, 2), row('Greedy', '/bots/greedy', 19, 3, 1), row('An unlisted bot', null, 2, 1)],
  seat: [row('1', null, 24, 20, 1, 1), row('2', null, 18, 26, 1, 1)], map: [row('Caustic Finale', null, 22, 24, 1, 2), row('Amber Valley', null, 20, 22, 1)], co: [row('Sami', null, 30, 20, 2, 2), row('Max', null, 12, 26)] };
const ALL = { ...n(42, 46, 2, 2), by, win_day: 13.4, turn_s: 2.6, lost_by: { time: 3, left: 2 } };
const version = (n, label, at, to, x) => ({ n, label, at, to, by, lost_by: {}, ...x });
const V2 = version(0, 'v0.4.1', T - 9 * D, T, { ...n(28, 22, 1), win_day: 12.1, turn_s: 2.1 }), V1 = version(1, 'v0.3.0', T - 24 * D, T - 9 * D - 3600, { ...n(14, 24, 1, 2), by: { ...by, map: [] } });
const history = Array.from({ length: 30 }, (_, i) => [T - 24 * D + i * 0.8 * D, Math.round(1560 + 210 * (1 - Math.exp(-i / 9)) + 32 * Math.sin(i * 1.3)), Math.round(190 - i * 4), 6 + i * 3]);
history.push([T, 1771, 74, 92]);       // as the relay sends it: the last point is the rating now
const game = (i, result, name, map, more) => ({ map, at: T - i * 5400, day: 14, how: null, result, left: null, seat: 1, me: { name: 'weekend-bot', co: 'Sami', version: i < 3 ? 'v0.4.1' : 'v0.3.0', n: i < 3 ? 0 : 1 }, them: { name, page: `/bots/${name.toLowerCase().replace(' ', '-')}`, co: 'Max', version: null },
  replay: `/playtest/api/p/0123456789/game/${i}.json`, ...more });
const RECENT = [game(1, 'won', 'Greedy', 'Caustic Finale', { how: 'HQ captured' }), game(2, 'lost', 'FlakBot', 'Amber Valley', { day: 30, how: 'day limit' }), game(3, 'unfinished', 'JakeMan', 'Celeste', { day: null, replay: null, left: { by: 'me' } })];
const PRACTICE = { kind: 'practice', history, changes: [{ n: 1, label: 'v0.3.0', at: T - 24 * D }, { n: 0, label: 'v0.4.1', at: T - 9 * D }], record: { all: ALL, versions: [V2, V1], since: null }, recent: RECENT,
  log: [{ label: 'v0.4.1', note: 'Buys Anti-Air when it sees a Bomber.', at: T - 9 * D, to: T, start: [1700, 120], end: [1771, 74], ...n(28, 22, 1), how: null, commitment: null, against: [] }] };
const R = { rating: 1771, pm: 74, games: 92, placement: null, provisional: false, league: null, inactive: false, needs: null };
const long = (from, to) => from + '0'.repeat(64 - from.length - to.length) + to, ID = (c) => `sha256:${c.repeat(64)}`, note = 'Plays the **air war** better:\n- buys Anti-Air when it sees a Bomber\n- keeps Fighters near its `HQ`\n\nHow it got there: [my notes](https://example.com/notes).';
const VERSIONS = [{ key: 'v0.4.1|', name: 'v0.4.1', label: 'v0.4.1', at: T - 9 * D, id: `sha256:${long('f2948', 'cf823')}`, kind: 'sealed', current: true, rating: [1771, 74], games: 51, kept: true, note, edited: T - D },
  { key: 'v0.3.0|', name: null, label: 'v0.3.0', at: T - 24 * D, id: long('a41d7', '09b5e'), kind: 'proof', current: false, rating: [1700, 120], games: 41, kept: true, note: null },
  { key: 'v0.2.0|', name: 'Early bird', label: 'v0.2.0', at: T - 30 * D, id: `sha256:${long('7c0e2', 'd318a')}`, kind: 'open', source: 'https://github.com/example/weekend-bot/tree/dddddddddddddddddddddddddddddddddddddddd', current: false, rating: null, games: 2, kept: true, note: 'First open one.', written: T - 2 * D },
  { key: '|', name: null, label: null, at: T - 40 * D, id: null, kind: null, current: false, rating: null, games: null, kept: false, note: null }];
const BOT = { ours: false, hidden: false, mine: false, own: true, name: 'weekend-bot', author: 'saturday', about: 'Plays Sami and captures early. Loses to Bombers, mostly: https://example.com', picture: TANK, source: 'https://github.com/example/weekend-bot', state: 'up', playing: true, verified: null, pick: 'weekend-bot',
  version: 'v0.4.1', commitment: null, rating: R, parts: [PRACTICE], versions: VERSIONS.map(({ key, ...v }) => v), playtests: [{ id: '00112233', map: 'Ridge Draft', at: T - 2 * D, games: 2, bots: [{ name: 'weekend-bot', page: '/bots/weekend-bot' }, { name: 'FlakBot', page: '/bots/flakbot' }] }] };
const LEAGUE = { ...PRACTICE, kind: 'league', record: { all: { ...ALL, ...n(50, 30), lost_by: { failed: 1 }, by: { opponent: [row('JakeMan', '/bots/jakeman', 30, 22), row('Greedy', '/bots/greedy', 20, 8)], seat: [row('1', null, 26, 14), row('2', null, 24, 16)], map: [row('Celeste', null, 50, 30)], co: [row('Sami', null, 50, 30)] } }, versions: [], since: T - 30 * D }, recent: [game(0, 'won', 'JakeMan', 'Celeste', { forfeit: true, failed: 'no_answer' })], log: [] };
const COS = ['Andy', 'Jake', 'Jess', 'Max', 'Sami'], UNITS = ['Infantry', 'Mech', 'Recon', 'APC', 'Tank', 'Md.Tank', 'Neotank', 'Mega Tank', 'Artillery', 'Rocket', 'Anti-Air', 'Missile', 'Piperunner', 'B-Copter', 'T-Copter', 'Fighter', 'Bomber', 'Stealth', 'Black Bomb', 'Battleship', 'Carrier', 'Cruiser', 'Sub', 'Lander', 'Black Boat'];
const CHOICES = { co: COS, two: ['Jess', 'Sami'], unit: UNITS, building: ['HQ', 'City', 'Base', 'Airport', 'Port', 'Lab', 'Com Tower'], armies: { os: 'Orange Star', bm: 'Blue Moon', uw: 'Umber Wilds' },
  terrain: ['Plain', 'Mountain', 'Wood', 'Road', 'Bridge', 'River', 'Sea', 'Reef', 'Shoal', 'Pipe', 'Pipe Seam', 'Missile Silo', 'Teleport Tile'] };

test('the version in a line about its bot', () => {
  assert.equal(versionNow({ name: null, label: null, at: T, id: null }), '');       // its author named none: the date is in the history
  assert.equal(versionNow({ name: null, label: 'awbot-s360000', at: T, id: null }), 'awbot-s360000');
  assert.equal(versionNow({ name: 'Version 2', label: 'x', at: T, id: null }), 'Version 2');
  assert.equal(versionNow({ name: null, label: 'x', at: T, id: ID('8') }), 'version 88888…88888');
  assert.equal(versionNow({ name: 'v0.4.1', at: T, id: ID('8') }), 'v0.4.1 (88888…88888)');
  assert.equal(versionNow(null, '3'), 'version 3'); assert.equal(versionNow(null, 'a1b2c3d'), 'version a1b2c3d'); assert.equal(versionNow(null, null), '');
});

test('words', () => {
  assert.deepEqual(RECENT.map(endText), ['HQ captured, day 14', 'day limit, day 30', 'weekend-bot left']);
  const g = (more) => endText({ ...RECENT[1], how: null, ...more });
  assert.deepEqual([g({ limit: { props: [19, 26] } }), g({ limit: { props: [19, 26] }, seat: 2, result: 'won' }), g({ limit: { props: null }, result: 'drawn' }), g({ time: 60 }), g({ fuel: true, late: 2 }), g({ forfeit: true, unsigned: true, day: null })],
    ['on properties at the day limit (19-26), day 30', 'on properties at the day limit (26-19), day 30', 'same number of properties at the day limit, day 30', 'weekend-bot ran out of time (60 minutes), day 30',
      'weekend-bot ran out of fuel, day 30, no answer on 2 of its turns', 'weekend-bot failed (Battle Lab’s word: its loader signed no proof)']);
  assert.equal(totals(ALL), '42 won, 46 lost, 2 drawn, 2 unfinished'); assert.equal(totals(n(1, 0)), '1 won, 0 lost');
  assert.deepEqual(facts(ALL), [['Average win', 'day 13.4'], ['Average turn', '2.6 s'], ['Lost on time', 3], ['Lost by going offline', 2]]); assert.deepEqual(facts({ lost_by: {} }), []);
  assert.deepEqual([placingText({ rating: null, placement: [3, 6] }), placingText(R)], ['3 of 6 games until it has a rating', '']);
  assert.deepEqual([covered(by.map, 92), covered(by.map, 95), covered([row('x', null, 1, 0)], 1)], ['92 games', '92 of 95 games', '1 game']);
  assert.equal(historyOf(PRACTICE, V2).length + historyOf(PRACTICE, V1).length, 31);
});

test('pictures', () => {
  const at = 'https://awbw.amarriner.com/terrain/';
  assert.deepEqual([CO, TANK, { kind: 'unit', name: 'Mega Tank', army: 'uw', label: 'Umber Wilds Mega Tank' }, { kind: 'building', name: 'Com Tower', army: 'os', label: 'Orange Star Com Tower' }, { kind: 'terrain', name: 'Pipe Seam', label: 'Pipe Seam' }, { kind: 'terrain', name: 'Missile Silo', label: 'Missile Silo' }].map(sources),
    [[`${at}co-portraits/aw2/sami.png`, `${at}co-portraits/ds/sami.png`], [`${at}aw2/ostank.gif`], [`${at}aw2/uwmegatank.gif`], [`${at}aw2/orangestarcomtower.gif`], [`${at}aw2/hpipeseam.gif`], [`${at}aw2/missilesilo.gif`]]);
  const co = (set) => sources({ ...CO, set }).map((x) => x.slice(at.length)), AW2 = 'co-portraits/aw2/sami.png', DS = 'co-portraits/ds/sami.png';
  assert.deepEqual([co('ds'), co('aw2'), co('../x')], [[DS, AW2], [AW2, DS], [AW2, DS]]);        // the other one, if AWBW hasn't the chosen one
  // [width, height] in 48 and in 96 pixels: a portrait fills the box, a tile leaves a border, and nothing is cut.
  const sizes = [[48, 48], [16, 16], [13, 13], [16, 31], [16, 25], [16, 21]];
  assert.deepEqual(sizes.map(([w, h]) => [scale(w, h, 48), scale(w, h, 96)]), [[1, 2], [2, 5], [2, 5], [1, 3], [1, 3], [2, 4]]);
  for (const [w, h] of sizes) for (const box of [48, 96]) assert.ok(w * scale(w, h, box) <= box && h * scale(w, h, box) <= box);
});

test('the link to a repository', { skip }, () => site(async (browser, at) => {
  const look = async (more, view, theme) => {
    const { p, bad } = await open(browser, at, '/bots/weekend-bot', view, () => ({ ...BOT, ...more }));
    await p.getByRole('heading', { name: 'weekend-bot' }).waitFor(); if (theme) await p.evaluate((t) => { document.documentElement.dataset.theme = t; }, theme);
    await p.waitForFunction(() => [...document.querySelectorAll('.repo img')].every((i) => i.complete));
    const mark = p.getByRole('link', { name: 'weekend-bot on GitHub' }), plain = await p.locator('.head').getByRole('link', { name: 'Source ↗' }).count();
    const seen = await mark.evaluateAll((l) => l.flatMap((a) => [...a.querySelectorAll('img')].filter((i) => i.getClientRects().length).map((i) => [new URL(i.src).pathname, i.naturalWidth > 0 && Math.abs(i.clientWidth / i.clientHeight - 98 / 96) < .06])));
    const box = (await mark.count()) ? await mark.boundingBox() : null; assert.ok(!box || box.width >= 36 && box.height >= 36, JSON.stringify(box));
    assert.equal(await p.locator('button .repo, button img').count(), 0); assert.deepEqual(bad, []); await fits(p); await p.context().close();
    return { seen: seen.map(([f, ok]) => (ok ? f : `bad ${f}`)), plain };
  };
  const BLACK = { seen: ['/github-mark-black.svg'], plain: 0 }, WHITE = { seen: ['/github-mark-white.svg'], plain: 0 }, NONE = { seen: [], plain: 1 }, source = 'https://github.com/example/weekend-bot';
  const pub = { source, badges: ['open'] };
  for (const size of [PHONE, WIDE]) {
    assert.deepEqual([await look(pub, { ...size, ...LIGHT }), await look(pub, { ...size, ...DARK })], [BLACK, WHITE]);
    assert.deepEqual([await look(pub, { ...size, ...LIGHT }, 'dark'), await look(pub, { ...size, ...DARK }, 'light')], [WHITE, BLACK]);       // as chosen in Settings
  }
  assert.deepEqual(await look({ source, badges: [] }, { ...PHONE, ...LIGHT }), NONE);        // GitHub hasn't said that it is public
  for (const other of ['https://gitlab.com/example/weekend-bot', 'https://github.com.example.org/a/b', 'https://example.org/github.com/b']) assert.deepEqual(await look({ source: other, badges: ['open'] }, { ...PHONE, ...LIGHT }), NONE, other);
}));

/** art: whether ART's files are there, or what stands in for a file of this name: an SVG, or null for a 404. */
async function open(browser, at, path, view, answer, art = true) {
  const c = await browser.newContext(view), p = await c.newPage(), bad = [], asked = [];
  p.on('pageerror', (e) => bad.push(e.message));
  await p.route('https://awbw.amarriner.com/**', (r) => { const f = join(process.env.ART ?? '/nonexistent', basename(new URL(r.request().url()).pathname)); asked.push(basename(f)); if (typeof art === 'function') { const body = art(basename(f)); return r.fulfill(body ? { body, contentType: 'image/svg+xml' } : { status: 404, body: '' }); } return art && existsSync(f) ? r.fulfill({ body: readFileSync(f), contentType: f.endsWith('png') ? 'image/png' : 'image/gif' }) : r.fulfill({ status: 404, body: '' }); });
  await p.route((u) => /^\/bots(\/[^.]*)?$/.test(u.pathname), (r) => r.fulfill({ body: readFileSync(join(WEB, /^\/bots(\/new)?$/.test(new URL(r.request().url()).pathname) ? 'bots.html' : 'bot.html'), 'utf8'), contentType: 'text/html' }));
  await p.route('**/playtest/api/**', (r) => { const a = answer(r.request()); return a ? r.fulfill({ status: a.error ? 400 : 200, json: a }) : r.fulfill({ status: 404, json: {} }); });
  await p.goto(at + path);
  return { p, bad, asked };
}
const fits = async (p) => assert.ok(await p.evaluate(() => document.documentElement.scrollWidth <= innerWidth), 'the page is wider than the screen');
const full = (p, name) => process.env.SHOTS && p.screenshot({ path: join(process.env.SHOTS, `${name}.png`), fullPage: true });

test('a profile', { skip }, () => site(async (browser, at) => {
  for (const [size, view] of [['phone-light', { ...PHONE, ...LIGHT }], ['phone-dark', { ...PHONE, ...DARK }], ['wide-light', { ...WIDE, ...LIGHT }], ['wide-dark', { ...WIDE, ...DARK }]]) {
    const { p, bad } = await open(browser, at, '/bots/weekend-bot', view, (q) => (q.url().endsWith('/profile/weekend-bot.json') ? BOT : null));
    await p.getByRole('heading', { name: 'weekend-bot' }).waitFor();
    const text = await p.locator('#bot').innerText();
    assert.match(text, /By saturday · v0\.4\.1 \(f2948…cf823\) · Source/); assert.ok(text.includes(BOT.about)); assert.match(text, /1771 ±74\s+rating/); assert.match(text, /92 games: 42 won, 46 lost, 2 drawn, 2 unfinished/);
    assert.match(text, /Version history\s+v0\.4\.1\s*f2948…cf823\s*Current\s+since .* · Rating 1771 ±74 after 51 rated games/); assert.match(text, /Plays the air war better:\s+buys Anti-Air when it sees a Bomber\s+keeps Fighters near its HQ\s+How it got there: my notes\. edited /); assert.doesNotMatch(text, /author’s note|Reported by/); assert.match(text, /a41d7…09b5e\s+Dec .* · Rating 1700 ±120 after 41 rated games/); assert.match(text, /No rating: 2 rated games/);
    assert.deepEqual(await p.getByRole('link', { name: 'my notes' }).evaluate((a) => [a.href, a.rel, a.target]), ['https://example.com/notes', 'nofollow ugc noopener', '_blank']);
    assert.equal(await p.locator('.versions button:not(.copy-id)').count(), 0);      // only its author may change it
    assert.equal(await p.locator('.versions').getByRole('link', { name: 'Source ↗' }).getAttribute('href'), VERSIONS[2].source);
    assert.deepEqual(await p.getByLabel('Version').locator('option').evaluateAll((o) => o.map((x) => x.textContent.replace(/, \w+ \d+$/, ''))), ['All versions', 'v0.4.1 (f2948…cf823)', 'a41d7…09b5e']);
    assert.deepEqual(await p.locator('.chart text.v').allTextContents(), ['a41d7…09b5e', 'v0.4.1', '1771']); await p.getByText('1 older').click(); assert.match(await p.locator('.older').innerText(), /Version of \w+ \d+, 2026/);
    assert.equal(await p.locator('.about a').count(), 0);      // what the author writes stays text
    assert.equal(await p.locator('#bot').getByRole('link', { name: 'Playtest', exact: true }).getAttribute('href'), '/maps/playtest?bot=weekend-bot'); assert.equal(await p.getByRole('link', { name: 'Edit profile' }).count(), 0);
    assert.equal(await p.getByRole('img', { name: 'Orange Star Tank' }).count(), 1);
    assert.deepEqual(await p.locator('summary').allInnerTexts(), ['1 older', 'By opponent 92 games', 'By seat 92 games', 'By map 92 games', 'By CO 92 games', 'By version 92 games']);
    assert.equal(await p.getByRole('link', { name: 'Replay' }).count(), 2);       // an unfinished game has none
    assert.equal(await p.locator('.chart .change').count() > 0, true);
    await p.waitForTimeout(150); await fits(p); await full(p, `profile-${size}`);
    await p.getByLabel('Version').selectOption('2');
    assert.match(await p.locator('#bot').innerText(), /41 games: 14 won, 24 lost, 1 drawn, 2 unfinished/); assert.equal(await p.locator('.games .won').count(), 0);
    assert.equal(await p.getByText('By map').count(), 0); assert.equal(await p.evaluate(() => document.activeElement.tagName), 'SELECT');
    for (const s of await p.locator('summary').all()) await s.click();
    await fits(p); assert.deepEqual(bad, []);
  }
}));

test('league and practice games, and bots with little to show', { skip }, () => site(async (browser, at) => {
  const both = { ...BOT, own: false, picture: CO, verified: { kind: 'sealed' }, badges: ['hosted', 'committed'], rating: { ...R, league: 'B League', needs: { league: 'A League', steps: ['8 more rated games', 'get verified'] } }, parts: [LEAGUE, PRACTICE], mine: true, sealed: { commitment: 'sha256:1', ciphertext: 'sha256:2', loader: 'sha256:3', since: '2026-12-28' }, past: [{ season: '2026-12', place: 2, of: 9, league: 'B League' }] };
  const { p, bad } = await open(browser, at, '/bots/weekend-bot', PHONE, () => both);
  await p.getByText('80 games: 50 won, 30 lost').waitFor();
  const text = await p.locator('#bot').innerText();
  assert.match(text, /B League\s+league\s+1771 ±74\s+rating/); assert.match(text, /A League: 8 more rated games, then get verified\./); assert.match(text, /JakeMan stopped answering, day 14/); assert.match(text, /Counted since/); assert.match(text, /place 2 of 9/); assert.doesNotMatch(text, /can’t check/);
  assert.equal(await p.getByRole('button', { name: /^Private: .*Committed: / }).count(), 1); assert.equal(await p.getByRole('link', { name: 'Edit profile' }).count(), 0);
  await p.waitForTimeout(150); await fits(p); await full(p, 'profile-league');
  await p.getByRole('combobox', { name: 'Games' }).selectOption('1');
  await p.getByText('92 games: 42 won').waitFor(); await fits(p);
  const five = await open(browser, at, '/bots/weekend-bot', { ...PHONE, viewport: { width: 320, height: 640 } }, () => ({ ...both, name: 'the-longest-bot-name-20', badges: ['hosted', 'proofs', 'committed', 'open', 'web'] }));
  await five.p.getByRole('button', { name: /^WebAssembly: .* Proofs: .* Committed: / }).waitFor(); await fits(five.p); await shot(five.p, 'profile-five-badges');
  const empty = { ...BOT, about: null, picture: null, source: null, state: 'down', pick: null, version: null, rating: null, versions: [], parts: [], playtests: [] };
  const e = await open(browser, at, '/bots/weekend-bot', PHONE, () => empty);
  await e.p.getByText('Offline').waitFor();
  assert.equal(await e.p.locator('#bot h3, #bot table, #bot .figures, #bot .row').filter({ visible: true }).count(), 0); assert.equal(await e.p.locator('.bot-pic').innerText(), 'W');
  await shot(e.p, 'profile-empty');
  const greedy = await open(browser, at, '/bots/greedy', PHONE, () => ({ ...empty, ours: true, own: false, name: 'Greedy', rating: { ...R, rating: 1500, pm: 0 }, fixed: true }));
  await greedy.p.getByText('This rating never changes: every other rating is measured from it.').waitFor(); assert.match(await greedy.p.locator('.figures').innerText(), /^1500\s+rating$/);
  const house = await open(browser, at, '/bots/flakbot', PHONE, () => ({ ...both, ours: true, own: false, name: 'FlakBot', parts: both.parts.filter((x) => x.kind === 'practice') }));
  await house.p.getByRole('heading', { name: 'Games against bots from home' }).waitFor(); assert.equal(await house.p.getByRole('heading', { name: 'Record' }).count(), 0); await fits(house.p);
  const broken = await open(browser, at, '/bots/weekend-bot', PHONE, () => BOT, false);       // AWBW has no such file: the plain default
  await broken.p.waitForTimeout(200); assert.equal(await broken.p.locator('.bot-pic').innerText(), 'W');
  const none = await open(browser, at, '/bots/nobody', PHONE, () => null);
  await none.p.getByText('No such bot').waitFor();
  assert.deepEqual([...bad, ...e.bad, ...broken.bad, ...none.bad], []);
}));

test('the games it is playing now come first, and go when they end', { skip }, () => site(async (browser, at) => {
  const seat = (name) => ({ name, key: name, co: 'Sami', rating: 1200 }), g = (key, day, ...names) => ({ key, map: 'Some Field', day, board: null, href: `/replay?game=${key}`, seats: names.map(seat) });
  const feed = { at: T, featured: 'g2', rows: [], leagues: [], games: [], playing: [g('g1', 9, 'Weekend-Bot', 'Greedy'), g('g2', 4, 'JakeMan', 'Greedy')] };
  const { p, bad } = await open(browser, at, '/bots/nobody', PHONE, () => BOT);
  await p.clock.install(); await p.route('**/league/api/live.json', (r) => r.fulfill({ json: feed }));
  await p.goto(`${at}/bots/weekend-bot`);
  const now = p.locator('#now');
  await now.getByText('Day 9 · Some Field').waitFor(); await fits(p);
  assert.equal(await now.locator('.match').count(), 1); assert.equal(await now.locator('.match a').getAttribute('href'), '/arena?game=g1');       // live there, though another game is the featured one
  assert.ok(await p.evaluate(() => document.querySelector('#now').getBoundingClientRect().top < document.querySelector('.versions').getBoundingClientRect().top));
  feed.playing = feed.playing.slice(1); await p.clock.runFor(13000);
  await now.waitFor({ state: 'hidden' }); assert.deepEqual(bad, []);
}));

test('the history from a relay that lacks it, and of one of ours', { skip }, () => site(async (browser, at) => {
  const { versions, ...old } = BOT, lines = (p) => p.locator('.versions li').allInnerTexts(), seen = async (d) => { const x = await open(browser, at, '/bots/weekend-bot', PHONE, () => d); await x.p.locator('.versions li').first().waitFor(); assert.deepEqual(x.bad, []); return lines(x.p); };
  assert.match((await seen(old))[0], /^v0\.4\.1\s*Current\s+since .* · Rating 1771 ±74\s+Buys Anti-Air/);
  assert.match((await seen({ ...old, parts: [], commitment: { value: ID('8') } }))[0], /^v0\.4\.1\s*88888…88888\s*Current/);
  const ours = { name: null, label: null, at: null, id: ID('9'), kind: 'sealed', rating: [1400, 90], games: null, kept: false, note: 'Attacks sooner.' };
  const X = '<b>Loses</b> <img src=x onerror=alert(1)>', rude = await open(browser, at, '/bots/weekend-bot', PHONE, () => ({ ...BOT, about: X, versions: [{ ...VERSIONS[0], name: X, note: `${X} [x](javascript:alert(1)) [${X}](https://example.com) **open ${'x'.repeat(200)}` }] }));
  await rude.p.locator('.note a').waitFor(); assert.equal(await rude.p.locator('#bot b:not(.figures b), #bot img[src=x]').count(), 0); assert.equal(await rude.p.locator('.note a').count(), 1); await fits(rude.p); assert.deepEqual(rude.bad, []);
  const [a, b] = await seen({ ...BOT, versions: [{ ...ours, current: true }, { ...ours, current: false, at: T }] });
  assert.match(a, /^99999…99999\s*Current\s+Rating 1400 ±90\s+Attacks sooner\.$/); assert.match(b, /^99999…99999\s+Dec/);
}));

test('a bot of ours with another name now: its old address becomes the new one', { skip }, () => site(async (browser, at) => {
  const go = async (path, d) => { const x = await open(browser, at, path, PHONE, () => d); await x.p.getByRole('heading', { name: 'weekend-bot' }).waitFor(); assert.deepEqual(x.bad, []); return x.p.evaluate(() => location.pathname + location.search); };
  assert.equal(await go('/bots/old-name?from=league', { ...BOT, moved: 'weekend-bot' }), '/bots/weekend-bot?from=league');
  assert.equal(await go('/bots/weekend-bot', BOT), '/bots/weekend-bot');
}));

const OWN = (more, out) => ({ user: { login: 'saturday' }, open: true, max: 3, max_games: 4, max_description: 280, max_note: 300, max_title: 30, unwritten: false, modules: false, licenses: [], ladder: null, practice: null,
  bots: [{ name: 'weekend-bot', hidden: false, enabled: true, held: false, state: 'up', key: { hint: 'x7Qa', issued: T }, source: null, contact: null, description: null, picture: null, games: 2, renamed: null, test: null, ladder: null, practice: null, ...more }], ...out });
test('an author writes notes on their bot’s page', { skip }, () => site(async (browser, at) => {
  for (const [size, view] of [['phone', { ...PHONE, ...LIGHT }], ['wide', { ...WIDE, ...DARK }]]) {
    const posts = [], WHY = 'Another version of weekend-bot is called v0.4.1.';
    let refuse = true, versions = VERSIONS;
    const { p, bad } = await open(browser, at, '/bots/weekend-bot#versions', view, (q) => {
      if (q.method() === 'POST') { posts.push(q.postDataJSON()); if (refuse) return { error: WHY }; versions = VERSIONS.map((v) => (v.key === posts.at(-1).version ? { ...v, name: posts.at(-1).title || null, note: posts.at(-1).note || null } : v)); }
      if (q.url().endsWith('/my-bots')) return OWN();
      return { ...BOT, mine: true, versions };
    });
    await p.getByRole('button', { name: 'Edit v0.4.1 (f2948…cf823)' }).waitFor(); await fits(p); await full(p, `versions-${size}`);
    await p.getByRole('button', { name: 'Edit a41d7…09b5e' }).click();
    const box = p.getByLabel('What changed?'), title = p.getByLabel('Name (optional, public)'), save = p.getByRole('button', { name: 'Save' });
    assert.equal(await title.inputValue(), ''); assert.equal(await title.getAttribute('maxlength'), '30'); await title.fill('v0.4.1');
    await box.fill('x'.repeat(301)); await p.getByText('Markdown works. 301 of 300 characters').waitFor(); await save.click(); assert.equal(posts.length, 0);
    await box.fill('New opening:\n- two Infantry first\n- then a **Tank**'); await save.click();
    await p.getByText(WHY).waitFor(); assert.match(await box.inputValue(), /^New opening:/); await fits(p); await full(p, `versions-edit-${size}`);
    refuse = false; await title.fill('Fast start'); await save.click(); await p.getByText('New opening:').waitFor(); assert.equal(await p.locator('.note strong').last().innerText(), 'Tank');
    assert.deepEqual(posts.at(-1), { do: 'note', name: 'weekend-bot', version: 'v0.3.0|', note: 'New opening:\n- two Infantry first\n- then a **Tank**', title: 'Fast start' });
    await p.getByRole('button', { name: 'Edit Fast start (a41d7…09b5e)' }).click(); await p.getByRole('button', { name: 'Cancel' }).click(); await p.getByText('New opening:').waitFor();
    await p.getByRole('button', { name: 'Edit Early bird (7c0e2…d318a)' }).click(); await title.fill(''); await save.click(); await p.getByRole('button', { name: 'Edit 7c0e2…d318a' }).waitFor(); assert.equal(posts.at(-1).title, '');
    assert.deepEqual(bad, []);
  }
}));

test('the profile’s form', { skip }, () => site(async (browser, at) => {
  const posts = [], mine = OWN;
  let now = mine();
  for (const [size, view] of [['phone', { ...PHONE, ...LIGHT }], ['wide', { ...WIDE, ...DARK }]]) {
    now = mine(); posts.length = 0;
    const { p, bad, asked } = await open(browser, at, '/bots/weekend-bot#settings', view, (q) => {
      if (q.url().includes('/profile/')) return null;
      if (q.url().endsWith('/pictures')) return CHOICES;
      if (q.method() === 'POST') { const b = q.postDataJSON(); posts.push(b); if (b.description === 'refused') return { error: 'Write the description in other words.' }; now = mine({ description: b.description || null, picture: b.picture && { ...b.picture, label: 'Orange Star Tank' } }); }
      return now;
    });
    await p.getByRole('button', { name: 'Edit profile: weekend-bot' }).click();
    assert.deepEqual(asked, []);        // no picture is loaded before the picker is opened
    await p.getByLabel('Description').fill('x'.repeat(281)); await p.getByText('281 of 280 characters').waitFor(); assert.ok(await p.getByRole('button', { name: 'Save' }).isDisabled());
    await p.getByRole('button', { name: 'Choose a picture' }).click();
    const on = () => p.locator('.pic-grid [aria-pressed=true]').evaluateAll((l) => l.map((b) => b.title)), ds = (n) => p.getByRole('button', { name: `${n}, Dual Strike portrait`, exact: true });
    await ds('Sami').waitFor(); assert.equal(await p.locator('.pic-grid button').count(), 7); assert.equal(await ds('Andy').count(), 0);      // five COs, two of them twice
    await p.getByRole('button', { name: 'Sami', exact: true }).click(); assert.deepEqual(await on(), ['Sami']); assert.deepEqual(await p.locator('.pic-pick').evaluate((e) => e.value), { kind: 'co', name: 'Sami' });
    await ds('Sami').click(); assert.deepEqual(await on(), ['Sami, Dual Strike portrait']); assert.deepEqual(await p.locator('.pic-pick').evaluate((e) => e.value), { kind: 'co', name: 'Sami', set: 'ds' });
    assert.equal(asked.length > 0 && asked.every((f) => f.endsWith('.png')), true);      // only the COs so far
    await p.waitForTimeout(150); await fits(p); await full(p, `picker-cos-${size}`);
    await p.getByRole('button', { name: 'Terrain', exact: true }).click(); await p.waitForTimeout(150); await full(p, `picker-terrain-${size}`);
    await p.getByRole('button', { name: 'Buildings', exact: true }).click(); await p.getByLabel('Army').selectOption('bm');
    await p.getByRole('button', { name: 'Blue Moon HQ' }).waitFor();
    await p.getByRole('button', { name: 'Units', exact: true }).click(); assert.equal(await p.getByLabel('Army').inputValue(), 'bm');
    await p.getByLabel('Army').selectOption('os'); await p.getByRole('button', { name: 'Orange Star Tank' }).click();
    assert.equal(await p.getByRole('button', { name: 'Orange Star Tank' }).getAttribute('aria-pressed'), 'true');
    assert.ok(await p.locator('.pic-grid').evaluate((g) => g.scrollHeight <= g.clientHeight), 'a picture is cut off');
    await p.waitForTimeout(150); await fits(p); await full(p, `picker-units-${size}`);
    await p.getByLabel('Description').fill('refused'); await p.getByRole('button', { name: 'Save' }).click();
    await p.getByText('Write the description in other words.').waitFor(); assert.equal(await p.getByLabel('Description').inputValue(), 'refused');
    await p.getByLabel('Description').fill('Plays Sami.'); await p.getByRole('button', { name: 'Save' }).click();
    await p.getByText('Plays Sami.').waitFor();
    assert.deepEqual(posts.at(-1), { do: 'profile', name: 'weekend-bot', description: 'Plays Sami.', picture: { kind: 'unit', name: 'Tank', army: 'os' } });
    await p.waitForTimeout(150); await fits(p); await full(p, `bot-settings-${size}`);
    await p.getByRole('button', { name: 'Edit profile: weekend-bot' }).click(); await p.getByRole('button', { name: 'No picture' }).click(); await p.getByRole('button', { name: 'Save' }).click();
    await p.waitForTimeout(150); assert.equal(posts.at(-1).picture, null); assert.deepEqual(bad, []);
  }
  now = mine({}, { unwritten: true });
  const off = await open(browser, at, '/bots/weekend-bot#settings', PHONE, (q) => (q.url().includes('/profile/') ? null : now));
  await off.p.getByText('Battle Lab turned off descriptions and pictures for this account.').waitFor(); assert.equal(await off.p.getByRole('button', { name: /^Edit profile/ }).count(), 0);
}));

const art = (w, h, color) => `<svg xmlns="http://www.w3.org/2000/svg" width="${w}" height="${h}"><rect width="100%" height="100%" fill="${color}"/></svg>`, RED = [255, 0, 0], GREEN = [0, 255, 0], BLUE = [0, 0, 255];
/** The colors of an element as it's drawn, at each [x, y] in it. */
async function colors(p, box, at) {
  return p.evaluate(async ([png, at]) => { const i = new Image(); i.src = `data:image/png;base64,${png}`; await i.decode(); const c = Object.assign(document.createElement('canvas'), { width: i.width, height: i.height }).getContext('2d'); c.drawImage(i, 0, 0); return at.map(([x, y]) => [...c.getImageData(x, y, 1, 1).data].slice(0, 3)); }, [(await box.screenshot()).toString('base64'), at]);
}
const boxes = (p, list, size) => p.evaluate(async ([list, size]) => { const { pictureBox } = await import('/bot-picture.js'); document.querySelector('#bot').replaceChildren(...list.map((x) => pictureBox(x, 'weekend-bot', size))); }, [list, size]);

test('where a unit stands', () => {
  const at = 'https://awbw.amarriner.com/terrain/aw2/';
  assert.equal(standing(TANK, 13, 13, 3), `url(${at}ostank.gif) calc(50% + -1.5px) calc(50% + 1.5px) / 39px 39px no-repeat, url(${at}plain.gif) 50% 50% / 48px auto`);
  assert.equal(standing({ kind: 'unit', name: 'Black Boat', army: 'ge' }, 16, 16, 6), `url(${at}geblackboat.gif) calc(50% + 0px) calc(50% + 0px) / 96px 96px no-repeat, url(${at}sea.gif) 50% 50% / 96px auto`);
  const on = (x) => standing({ ...TANK, on: x }, 13, 13, 3).split(', ').slice(1);
  assert.deepEqual([on('Road'), on('Wood')], [[`url(${at}hroad.gif) 50% 50% / 48px auto`], [`url(${at}wood.gif) 50% 100% / 48px auto no-repeat`, `url(${at}plain.gif) 50% 50% / 48px auto`]]);       // Plain shows through a Wood
  assert.match(standing(TANK, 16, 17, 2), /calc\(50% \+ -1px\) \/ 32px 34px/);       // one that is taller than its tile keeps its feet
});

test('a unit stands on a tile, and is shown without one', { skip }, () => site(async (browser, at) => {
  const ship = { kind: 'unit', name: 'Cruiser', army: 'os', label: 'Orange Star Cruiser' }, city = { kind: 'building', name: 'City', army: 'os', label: 'Orange Star City' };
  const files = { 'ostank.gif': art(13, 13, '#f00'), 'oscruiser.gif': art(16, 14, '#f00'), 'orangestarcity.gif': art(16, 22, '#f00'), 'plain.gif': art(16, 16, '#0f0'), 'sea.gif': art(16, 16, '#00f') };
  const draw = async (size, without = []) => { const x = await open(browser, at, '/bots/weekend-bot', { ...WIDE, ...DARK }, () => BOT, (f) => (without.includes(f) ? null : files[f])); await boxes(x.p, [TANK, ship, city], size); await x.p.waitForTimeout(200); return { ...x, box: (i) => x.p.locator('.bot-pic').nth(i) }; };
  for (const size of [32, 48, 96]) {
    const { p, box, bad } = await draw(size), k = size / 16, mid = size / 2, seen = (i) => colors(p, box(i), [[mid, 0], [mid, mid], [mid, 2 * k - 1], [mid, 2 * k], [mid, 15 * k - 1], [mid, 15 * k]]);
    assert.deepEqual(await seen(0), [GREEN, RED, GREEN, RED, RED, GREEN], `a 13 by 13 unit in ${size} pixels`);        // whole pixels of the tile above and below it
    assert.deepEqual((await seen(1)).slice(0, 2), [BLUE, RED]);
    assert.equal(await box(2).locator('img').count(), 1); assert.equal(await box(2).evaluate((e) => e.style.background), '');       // a building is as it was
    assert.deepEqual(await box(0).evaluate((e) => [e.textContent, e.getAttribute('role'), e.getAttribute('aria-label')]), ['', 'img', 'Orange Star Tank']); assert.deepEqual(bad, []);
  }
  const bare = await draw(48, ['plain.gif']), [corner, middle] = await colors(bare.p, bare.box(0), [[24, 1], [24, 24]]);
  assert.deepEqual(middle, RED); assert.notDeepEqual(corner, GREEN);
  const gone = await draw(48, ['ostank.gif']);
  assert.deepEqual(await gone.box(0).evaluate((e) => [e.textContent, e.style.background]), ['W', '']);
}));

test('the terrain under a unit', { skip }, () => site(async (browser, at) => {
  const mine = OWN, ON = { ...Object.fromEntries(UNITS.map((u) => [u, ['Plain', 'Wood', 'Road']])), Infantry: ['Plain', 'Wood', 'Road', 'Mountain'], Cruiser: ['Sea', 'Reef'] };
  for (const [size, view] of [['phone', { ...PHONE, ...DARK }], ['wide', { ...WIDE, ...LIGHT }]]) {
    const posts = [];
    let choices = { ...CHOICES, on: ON }, now = mine();
    const { p, bad } = await open(browser, at, '/bots/weekend-bot#settings', view, (q) => {
      if (q.url().includes('/profile/')) return null;
      if (q.url().endsWith('/pictures')) return choices;
      if (q.method() === 'POST') { const b = q.postDataJSON(); posts.push(b.picture); now = mine({ picture: { ...b.picture, label: b.picture.on ? `Orange Star ${b.picture.name} on a ${b.picture.on}` : `Orange Star ${b.picture.name}` } }); }
      return now;
    });
    const edit = async () => { await p.getByRole('button', { name: 'Edit profile: weekend-bot' }).click(); await p.getByRole('button', { name: 'Choose a picture' }).click(); };
    const row = p.getByRole('group', { name: 'Terrain' }), unit = (n) => p.getByRole('button', { name: `Orange Star ${n}`, exact: true }), tile = (n) => row.getByRole('button', { name: n, exact: true });
    const state = async () => [await row.getByRole('button').evaluateAll((l) => l.map((b) => b.title)), await row.locator('[aria-pressed=true]').evaluateAll((l) => l.map((b) => b.title).join()), await p.locator('.pic-now .muted').innerText(), await p.locator('.pic-pick').evaluate((e) => e.value)];
    const value = (name, on) => ({ kind: 'unit', name, army: 'os', ...(on ? { on } : {}) });
    await edit(); await p.getByRole('button', { name: 'Sami', exact: true }).click(); await p.getByRole('button', { name: 'Units', exact: true }).click();
    assert.equal(await row.count(), 0);       // no unit is chosen yet
    await unit('Tank').click(); assert.deepEqual(await state(), [ON.Tank, 'Plain', 'Orange Star Tank', value('Tank')]);
    await tile('Road').click(); assert.deepEqual(await state(), [ON.Tank, 'Road', 'Orange Star Tank on a Road', value('Tank', 'Road')]);
    assert.equal(await tile('Road').evaluate((b) => b === document.activeElement), true); assert.equal(await unit('Tank').getAttribute('aria-pressed'), 'true');
    await p.waitForTimeout(200); await fits(p); await full(p, `picker-stands-${size}`);
    await unit('Infantry').click(); assert.deepEqual(await state(), [ON.Infantry, 'Road', 'Orange Star Infantry on a Road', value('Infantry', 'Road')]);       // it stays for the next unit
    await unit('Cruiser').click(); assert.deepEqual(await state(), [ON.Cruiser, 'Sea', 'Orange Star Cruiser', value('Cruiser')]);        // unless that one can't be there
    await unit('Tank').click(); await tile('Road').click(); await tile('Plain').click(); assert.deepEqual((await state()).slice(1), ['Plain', 'Orange Star Tank', value('Tank')]);
    await tile('Wood').click(); await p.getByRole('button', { name: 'Terrain', exact: true }).click(); assert.equal(await row.count(), 0);
    await p.getByRole('button', { name: 'Save' }).click(); await p.getByRole('button', { name: 'Edit profile: weekend-bot' }).waitFor(); assert.deepEqual(posts, [value('Tank', 'Wood')]);
    await edit(); await tile('Wood').waitFor(); assert.deepEqual(await state(), [ON.Tank, 'Wood', 'Orange Star Tank on a Wood', value('Tank', 'Wood')]);        // as it was saved
    await p.getByRole('button', { name: 'No picture' }).click(); assert.equal(await row.count(), 0);
    // A relay from before this offers no terrain, and would refuse it.
    choices = CHOICES; now = mine({ picture: TANK }); await p.reload(); await edit(); await unit('Infantry').click();
    assert.equal(await row.count(), 0); assert.deepEqual(await p.locator('.pic-pick').evaluate((e) => e.value), value('Infantry')); assert.deepEqual(bad, []);
  }
}));

test('every kind of picture beside a portrait', { skip: skip || (!process.env.ART && 'set ART') }, () => site(async (browser, at) => {
  const { p } = await open(browser, at, '/bots/weekend-bot', { ...WIDE, ...LIGHT }, () => BOT), c = (kind, name, label = name, army) => ({ kind, name, label, army });
  const all = [CO, c('co', 'Max'), TANK, c('unit', 'Md.Tank', 'Umber Wilds Md.Tank', 'uw'), c('unit', 'Infantry', 'Orange Star Infantry', 'os'), c('unit', 'Battleship', 'Orange Star Battleship', 'os'), c('building', 'HQ', 'Orange Star HQ', 'os'), c('building', 'Com Tower', 'Orange Star Com Tower', 'os'), c('building', 'City', 'Orange Star City', 'os'),
    c('terrain', 'Mountain'), c('terrain', 'Sea'), c('terrain', 'Missile Silo'), c('terrain', 'Pipe Seam'), c('co', 'Nobody'), null];
  await p.evaluate(async (list) => { const { pictureBox } = await import('/bot-picture.js'); document.querySelector('#bot').replaceChildren(...[96, 48].flatMap((s) => { const d = document.createElement('p'); d.style.cssText = 'display:flex;flex-wrap:wrap;gap:8px'; d.append(...list.map((x) => pictureBox(x, 'weekend-bot', s))); return d; })); }, all);
  await p.waitForTimeout(300);
  const drawn = await p.locator('.bot-pic img').evaluateAll((l) => l.map((i) => [i.width / i.naturalWidth, i.getBoundingClientRect(), i.parentElement.getBoundingClientRect()]));
  assert.equal(drawn.length, 18); assert.equal(await p.locator('.bot-pic[style*="plain.gif"]').count(), 6); assert.equal(await p.locator('.bot-pic[style*="sea.gif"]').count(), 2);      // the units are backgrounds
  for (const [k, a, b] of drawn) { assert.ok(Number.isInteger(k)); assert.ok(a.left >= b.left && a.right <= b.right && a.top >= b.top && a.bottom <= b.bottom); }
  await shot(p, 'pictures');
}));
