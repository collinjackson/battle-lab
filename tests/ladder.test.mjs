// The unverified ladder's pages (web/ladder.js) and the switch on /bots (web/bots.js). The page tests need a browser
// (playtest-browser.mjs); the relay is stubbed and every bot is made up.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import test from 'node:test';
import { against, count, groups, lastDay, monthText, plot, progress, resultText, shortId, ticks, versionText } from '../web/ladder.js';
import { BOT, DOWN, FEW, LIST, RULES, SEASON } from './ladder-fixture.mjs';
import { PHONE, WEB, shot, site, skip } from './playtest-browser.mjs';

const WIDE = { viewport: { width: 1280, height: 900 } };

test('a long ID is shown by its first 12 digits', () => {
  const hex = '818559209bae'.padEnd(64, '0');
  assert.deepEqual([hex, `sha256:${hex}`].map(shortId), [`${hex.slice(0, 5)}…${hex.slice(-5)}`, `${hex.slice(0, 5)}…${hex.slice(-5)}`]);
  assert.deepEqual(['', '2026-12-08', '818559209bae', 'sha256:xyz', undefined].map(shortId), ['', '', '', '', '']);
});

test('words', () => {
  const g = (more) => ({ seats: [{ name: 'a' }, { name: 'b' }], day: 12, winner: null, forfeit: null, ...more });
  assert.equal(resultText(g({ winner: 2 })), 'b won on day 12');
  assert.equal(resultText(g({})), 'draw on day 12');
  assert.equal(resultText(g({ winner: 1, forfeit: 2 })), 'b went offline and lost');
  assert.equal(versionText(null), 'version not given');
  assert.equal(versionText('v0.4.1'), 'v0.4.1');
  assert.equal(versionText('a1b2c3d'), 'version a1b2c3d');
  assert.equal(against({ won: 5, drawn: 0, lost: 4 }), '5-4');
  assert.equal(against({ won: 5, drawn: 1, lost: 4 }), '5-4, 1 drawn');
  assert.equal(count(1, 'game'), '1 game');
});

test('leagues, seasons and the way up', () => {
  assert.equal(monthText('2027-01'), 'January 2027');
  assert.equal(lastDay('2028-02'), 'Feb 29');
  assert.deepEqual(groups(LIST).map((g) => [g.name, g.line, g.rows.map((r) => r.name)]), [['A League', 1800, ['Moonlit Pike', 'FlakBot 53', 'copper-kettle', 'Bramble']],
    ['B League', 1560, ['Sami-Rush', 'Counterpoint', 'paper-tiger', 'Quiet Harbor']], ['C League', null, ['Greedy', 'lost-umbrella', 'Marmalade', 'tin-whistle']], ['Placement', null, ['slow-poke']]]);
  // A bot promoted, or slipping, stays in its league's group whatever its rating.
  assert.equal(groups({ ...LIST, rows: [{ ...LIST.rows[8], league: 'A League' }] })[0].rows.at(-1).name, 'tin-whistle');
  assert.deepEqual(groups(FEW).map((g) => [g.name, g.rows.length]), [['C League', 9], ['Placement', 1]]);
  assert.deepEqual(progress(BOT), { percent: 59, text: '1741, A League at 1864', why: 'A League’s line is 1800, and a bot moves up when it’s over that by its ±64.' });
  // Full exactly at the rating that moves it up, not a point before.
  for (let r = 1500; r < 1900; r++) assert.equal(progress({ ...BOT, rating: r }).percent === 100, r >= 1864, `${r}`);
  assert.equal(progress(DOWN).percent, 0);
  assert.equal(progress({ ...BOT, outlook: { ...BOT.outlook, next: null } }), null);
  assert.equal(progress({ ...BOT, outlook: null }), null);
});

test('the chart stays inside its box, and version labels never overlap', () => {
  assert.deepEqual(ticks(1480, 1820), [1500, 1600, 1700, 1800]);
  for (const W of [280, 358, 688]) {
    const many = Array.from({ length: 30 }, (_, i) => ({ label: `v0.${i}.0-long-label`, at: BOT.history[i][0] }));
    const p = plot(BOT.history, many, W);
    for (const [, x, y] of `${p.line}${p.band}`.matchAll(/(-?[\d.]+),(-?[\d.]+)/g)) assert.ok(+x >= 0 && +x <= W && +y >= 0 && +y <= p.H, `${x},${y}`);
    const shown = p.marks.filter((m) => m.text).map((m) => { const w = m.text.length * 6.5 + 8; return m.left ? [m.x - w, m.x] : [m.x, m.x + w]; });
    assert.ok(shown.length > 1);
    shown.reduce((a, b) => { assert.ok(a[1] <= b[0] + 1e-6); return b; });
  }
  assert.ok(plot([[5, 1500, 0, 1], [5, 1500, 0, 2]], [], 300).line.includes('NaN') === false);
});

async function open(browser, at, path, view, routes) {
  const c = await browser.newContext(view), p = await c.newPage(), bad = [];
  p.on('pageerror', (e) => bad.push(e.message));
  p.on('dialog', (d) => { bad.push('dialog'); d.dismiss(); });
  await p.route((u) => /^\/(ladder|bots)(\/[^.]*)?$/.test(u.pathname), (r) => r.fulfill({ body: readFileSync(join(WEB, /^\/bots\/(?!new$)/.test(new URL(r.request().url()).pathname) ? 'bot.html' : `${new URL(r.request().url()).pathname.split('/')[1]}.html`), 'utf8'), contentType: 'text/html' }));
  await p.route('**/playtest/api/**', (r) => { const u = new URL(r.request().url()).pathname, a = routes[u]; return a === undefined ? r.fulfill({ status: 404, json: {} }) : r.fulfill({ json: typeof a === 'function' ? a(r.request()) : a }); });
  await p.goto(at + path);
  await p.locator('#app > *, .own').first().waitFor();
  return { p, bad };
}
// Not innerWidth: a phone's grows to fit what sticks out.
const fits = async (p) => assert.ok(await p.evaluate(() => document.documentElement.scrollWidth) <= p.viewportSize().width, 'nothing sticks out sideways');

test('the pages', { skip }, () => site(async (browser, at) => {
  for (const [size, view] of [['phone', PHONE], ['wide', WIDE]]) {
    const a = await open(browser, at, '/ladder', view, { '/playtest/api/ladder.json': LIST });
    assert.match(await a.p.locator('tbody').nth(1).innerText(), /^B League from 1560\s+1\s+Sami-Rush\s+pixelpusher · v0\.4\.1\s+1741 ±69\s+78\s+Counterpoint/);
    assert.match(await a.p.locator('tbody').nth(3).innerText(), /^Placement\s+slow-poke\s+turtle_time · version not given\s+placement 2 of 6$/);
    await fits(a.p); await shot(a.p, `ladder-${size}`);
    const b = await open(browser, at, '/ladder/Sami-Rush', view, { '/playtest/api/ladder/Sami-Rush.json': BOT });
    await b.p.locator('.chart svg').hover();
    assert.match(await b.p.locator('.tip').innerText(), /±\d+\n.* games\nv/);
    await b.p.mouse.move(0, 0);
    assert.match(await b.p.locator('.versions').innerText(), /plays differently than before, same version/);
    await fits(b.p); await shot(b.p, `bot-${size}`);
    assert.match(await b.p.locator('.progress').innerText(), /^1741, A League at 1864\n/);
    const c = await open(browser, at, '/ladder/lost-umbrella', view, { '/playtest/api/ladder/lost-umbrella.json': DOWN });
    assert.equal(await c.p.locator('.track').innerText(), 'On track to start next season in C League');
    await fits(c.p); await shot(c.p, `track-${size}`);
    const f = await open(browser, at, '/ladder', view, { '/playtest/api/ladder.json': FEW });
    await fits(f.p); await shot(f.p, `start-${size}`);
    const e = await open(browser, at, '/ladder/season/2026-12', view, { '/playtest/api/ladder/season/2026-12.json': SEASON });
    assert.match(await e.p.locator('#app').innerText(), /December 2026[\s\S]*Bramble[\s\S]*up to A League[\s\S]*down to C League[\s\S]*Inactive: under 20 games\s+weekend-bot/);
    await fits(e.p); await shot(e.p, `season-${size}`);
    assert.deepEqual([...a.bad, ...b.bad, ...c.bad, ...e.bad, ...f.bad], []);
  }
}));

test('a bot’s name, version and note are only ever text', { skip }, () => site(async (browser, at) => {
  const X = '<img src=x onerror=alert(1)>', d = { ...BOT, name: X, author: X, version: X, versions: [{ ...BOT.versions[0], label: X, note: X }], changes: [{ label: X, at: BOT.changes[0].at }] };
  const { p, bad } = await open(browser, at, `/ladder/${encodeURIComponent(X)}`, PHONE, { [`/playtest/api/ladder/${encodeURIComponent(X)}.json`]: d });
  await p.locator('.versions').waitFor();
  assert.equal(await p.locator('#app img').count(), 0);
  await fits(p);
  assert.deepEqual(bad, []);
}));

test('the switch on /bots', { skip }, () => site(async (browser, at) => {
  const mine = (ladder, more = {}) => ({ user: { login: 'pixelpusher' }, open: true, max: 3, max_games: 4, modules: false, licenses: [], ladder: RULES,
    bots: [{ name: 'Sami-Rush', hidden: false, enabled: true, held: false, state: 'up', key: { hint: 'x7Qa', issued: BOT.changes[0].at }, source: null, contact: null, games: 2, renamed: null, test: null, ladder, ...more }] });
  const off = { on: false, rating: null, pm: null, league: null, placement: [0, 6], games: 0, today: 0, version: null }, on = { ...off, on: true, rating: 1741, pm: 64, league: 'B League', placement: null, games: 78, today: 6, version: 'v0.4.1' };
  for (const [size, view] of [['phone', PHONE], ['wide', WIDE]]) {
    const posts = [];
    let now = mine(off);
    const { p, bad } = await open(browser, at, '/bots/Sami-Rush#ranked', view, { '/playtest/api/my-bots': (q) => { if (q.method() === 'POST') { const b = q.postDataJSON(); posts.push(b); now = mine({ ...on, on: b.on }); } return now; } });
    const play = p.getByLabel('Play on the ladder');
    assert.equal(await play.isChecked(), false);
    await fits(p); await shot(p, `switch-off-${size}`);
    await play.click();
    await p.getByText('Rating 1741 ±64 · B League · v0.4.1 · 6 of 12 games today').waitFor();
    await shot(p, `switch-on-${size}`);
    await play.click();
    await p.getByText('Up to 12 rated games a day').waitFor();
    assert.deepEqual(posts, [{ do: 'ladder', name: 'Sami-Rush', on: true }, { do: 'ladder', name: 'Sami-Rush', on: false }]);
    assert.deepEqual(bad, []);
  }
  const shut = await open(browser, at, '/bots/Sami-Rush#ranked', PHONE, { '/playtest/api/my-bots': { ...mine(off), ladder: null } });
  assert.equal(await shut.p.locator('.ladder').count(), 0);
}));
