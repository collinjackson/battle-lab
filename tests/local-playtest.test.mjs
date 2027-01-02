// Playtests in this browser (docs/local-playtest.md): the form with and without an account, and a set played, cancelled, resumed, kept and
// replayed, in a real browser. The API is stubbed, on a made-up map; the games are real (vendor/workshop, tools/vendor_workshop.sh).
//   PLAYWRIGHT=/path/to/playwright-core node --test tests/local-playtest.test.mjs
import assert from 'node:assert/strict';
import test from 'node:test';
import { existsSync, readFileSync } from 'node:fs';
import { join } from 'node:path';
import { lanes, localBots } from '../web/local-playtest.js';
import { botOf, seatNames } from '../web/local-playtest-game.js';
import { gameStats, report, round } from '../web/local-playtest-report.js';
import { PHONE, shot, site, skip as noBrowser, WEB } from './playtest-browser.mjs';

const VENDOR = join(WEB, '../vendor'), skip = noBrowser || (!existsSync(join(VENDOR, 'workshop/referee.wasm')) && 'run tools/vendor_workshop.sh');

test('who plays which seat', () => {
  const job = { n: 0, teams: ['1', '2'], labels: ['X', 'Y'] };
  assert.deepEqual(seatNames(job), ['X (A)', 'Y (B)']);
  assert.deepEqual(seatNames({ ...job, n: 1 }), ['Y (B)', 'X (A)']);
  assert.deepEqual(seatNames({ ...job, teams: ['1', '2', '2', '1'] }), ['X (A1)', 'Y (B1)', 'Y (B2)', 'X (A2)']);
  assert.deepEqual(seatNames({ n: 0, teams: ['1', '2', '3'], labels: ['X', 'X'] }), ['X (1)', 'X (2)', 'X (3)']);
  assert.equal(botOf({ ...job, n: 3 }, 0), 1);
});
test('a core stays free, four games at most', () => {
  assert.deepEqual([[1, 8], [2, 8], [4, 8], [10, 8], [8, 2]].map((a) => lanes(...a)), [1, 1, 3, 4, 2]);
});
test('only bots that both the relay offers and this site has', () => {
  assert.deepEqual(localBots({ local_bots: [{ id: 'greedy' }, { id: 'elsewhere' }] }).map((b) => b.id), ['greedy']);
  assert.deepEqual(localBots({}), []);
});
test('numbers round as Python does', () => {
  assert.deepEqual([[0.5, 0], [1.5, 0], [2.5, 0], [0.125, 2], [0.375, 2], [2.675, 2], [14.25, 1], [14.35, 1], [1234.5, 0], [0, 1]].map((a) => round(...a)), [0, 2, 2, 0.12, 0.38, 2.67, 14.2, 14.3, 1234, 0]);
});
test('a draw, and a set without a finished game', () => {
  const start = { day: 1, players: [{ id: 1 }, { id: 2 }], units: {}, buildings: [] };
  const s = gameStats({ turns: [{ start, steps: [], over: { winners: [], message: 'Day limit (30): a draw' } }] }, { kind: {}, cost: {} });
  assert.equal(s.winner, null); assert.equal(s.reason, 'day limit');
  assert.equal(report({ slots: [{ n: 0, state: 'fault' }], lineup: [{ id: 'a' }, { id: 'a' }], teams: null }, { kind: {} }), null);
});

// A made-up map: an HQ, a Base and Cities a side, turned around.
const ROWS = [[42, 39, 34, 1, 1, 34, 1, 1], [34, 1, 1, 2, 1, 1, 34, 1], [1, 34, 1, 1, 2, 1, 1, 34], [1, 1, 34, 1, 1, 34, 44, 47]];
const MAP = { id: 12345, name: 'Test Map', author: 'someone', width: 8, height: 4, lab: false, armies: [{ code: 'os', country: 'Orange Star' }, { code: 'bm', country: 'Blue Moon' }], problem: null,
  local: { v: 'v1', problem: null, map: { 'Terrain Map': ROWS[0].map((_, x) => ROWS.map((r) => r[x])), 'Predeployed Units': [] } } };
const WIDE = { ...MAP, width: 20, local: { ...MAP.local, map: { ...MAP.local.map, 'Terrain Map': MAP.local.map['Terrain Map'].flatMap((c, x) => (x === 4 ? [...Array(12).fill([34, 1, 1, 34]), c] : [c])) } } };   // longer games
const rules = { fog: true, funds: true, units: true, teams: true, ffa: true, ghosts: true, max_side: 40, max_area: 1000 };
const OPEN = [['greedy', 'Greedy'], ['jakeman', 'JakeMan'], ['commanderwars-normal', 'Commander Wars Normal'], ['commanderwars-counterpoint', 'Counterpoint']]
  .map(([id, label]) => ({ id, label, rules, note: '', author: 'someone', link: 'https://example.com', license: 'MIT' }));
const ME = { signin_ready: true, user: null, left_today: null, daily: 10, waiting: 0, cap: 12, cos: ['Andy', 'Max'], units: ['Infantry', 'Stealth', 'Black Bomb'], caveat: 'A first look.', local_bots: OPEN,
  bots: [{ id: 'flakbot', label: 'FlakBot 53', default: true, rules }, ...OPEN] };
const SUBMITTED = 'ab'.repeat(32);
const TYPES = { js: 'text/javascript', wasm: 'application/wasm', json: 'application/json', svg: 'image/svg+xml' };

async function open(browser, at, me, { phone = false, map = MAP, bots = [], missing = 0, reply = null } = {}) {
  const ctx = await browser.newContext({ ...(phone ? PHONE : {}), acceptDownloads: true }), asked = [], errors = [], got = [];
  await ctx.route((u) => u.origin !== at && u.protocol !== 'blob:', (r) => r.abort());
  await ctx.route(/\/(libaw|workshop)\//, (r) => {
    const f = join(VENDOR, new URL(r.request().url()).pathname);
    return existsSync(f) ? r.fulfill({ path: f, contentType: TYPES[f.split('.').pop()] }) : r.fulfill({ status: 404 });
  });
  await ctx.route('**/playtest/api/**', (r) => {
    const api = new URL(r.request().url()).pathname.replace('/playtest/api/', '');
    if (api === `hosted-bots/${SUBMITTED}.wasm`) { if (missing) return r.fulfill({ status: missing, json: {} }); got.push(api); return r.fulfill({ path: join(VENDOR, 'workshop/bots/greedy.wasm'), contentType: 'application/wasm' }); }
    if (api === 'new') { asked.push(r.request().postDataJSON()); return r.fulfill({ status: 429, json: { error: 'stubbed' } }); }
    if (reply && api === 'p/0123abcdef.json') return r.fulfill({ json: reply });
    if (api === 'map' && !map) return r.fulfill({ status: 401, json: { error: 'Battle Lab doesn’t have this map yet. Sign in to load it from AWBW.' } });
    return r.fulfill({ json: { me: { ...ME, ...me }, map, bots: { bots } }[api] ?? { playtests: [] } });
  });
  const p = await ctx.newPage();
  p.on('pageerror', (e) => { if (!/NetworkError|Load failed|access control checks/.test(e.message)) errors.push(e.message); });   // Firefox and WebKit report the requests stopped above
  p.on('dialog', (d) => d.accept());
  await p.goto(`${at}/maps/playtest`);
  await p.waitForFunction(() => document.querySelector('#go').onclick);
  return { ctx, p, asked, errors, got };
}
const over = (p, text = 'Finished') => p.waitForFunction((t) => document.querySelector('.status-stat .v')?.textContent === t, text, { timeout: 90000 });
const fits = (p) => p.evaluate(() => document.documentElement.scrollWidth <= innerWidth);

test('signed out: a set played here, its replay, its rerun, and deleting it', { skip }, () => site(async (browser, at) => {
  for (const phone of [false, true]) {
    const { ctx, p, asked, errors } = await open(browser, at, {}, { phone });
    assert.equal(await p.locator('select[name=bot]').inputValue(), 'commanderwars');
    assert.ok(await p.locator('input[name=place][value=here]').isChecked());
    assert.ok(await p.locator('#vis').isHidden());
    // A bot of ours asks for a sign-in instead.
    await p.locator('select[name=bot]').selectOption('flakbot');
    assert.equal(await p.locator('#go').textContent(), 'Sign in with Twitch');
    assert.ok(await p.locator('#place').isHidden());
    await p.locator('select[name=bot]').selectOption('greedy');
    await p.locator('select[name=bot2]').selectOption('jakeman');
    await p.locator('input[name=map]').fill('12345');
    await p.getByRole('link', { name: 'Test Map' }).waitFor();
    await p.locator('#seeds summary').click();
    assert.ok(await p.getByLabel('Game 1 bot seed').isHidden());
    await p.getByLabel('Game 1 luck seed').fill('7');
    assert.ok(await fits(p));
    await p.locator('#go').click();
    await p.waitForURL(/\?local=[0-9a-f]{10}$/);
    await over(p);
    assert.match(await p.locator('.status-stat .s').textContent(), /^4 of 4 games .*Kept in this browser$/);
    assert.match(await p.locator('#result .lead').textContent(), /played in this browser/);
    assert.equal(await p.locator('#game-0 .seed').textContent(), '7');
    await p.locator('.heat-map').waitFor();
    assert.ok(await fits(p));
    const [file] = await Promise.all([p.waitForEvent('download'), p.getByRole('button', { name: 'Download report' }).click()]);
    const saved = JSON.parse(readFileSync(await file.path()));
    assert.equal(saved.played, 'in a browser, not by Battle Lab'); assert.equal(saved.report.games, 4);
    // The replay comes from this browser, then the form from the set.
    const page = p.url();
    await p.locator('#game-1 a').click();
    await p.waitForFunction(() => document.querySelector('#r-kind')?.textContent === 'Playtest in this browser');
    await p.goto(page);
    await p.getByRole('link', { name: 'Rerun' }).click();
    await p.waitForFunction(() => document.querySelector('input[name=map]')?.value === '12345' && document.querySelector('select[name=bot2]').value === 'jakeman');
    await p.locator('#here a').waitFor();
    await p.goto(page);
    await p.getByRole('button', { name: 'Delete' }).click();
    await p.waitForURL(`${at}/maps/playtest`);
    await p.goto(page);
    await p.getByText('No such playtest in this browser').waitFor();
    assert.deepEqual(asked, []); assert.deepEqual(errors, []);
    await ctx.close();
  }
}));

test('the setting off: the form as it was', { skip }, () => site(async (browser, at) => {
  const out = await open(browser, at, { local_bots: [] });
  assert.ok(await out.p.locator('#go').isDisabled());
  assert.ok(await out.p.locator('#place').isHidden());
  await out.ctx.close();
  const on = await open(browser, at, { user: { login: 'tester' }, left_today: 3, local_bots: [] });     // no games in the browser
  await on.p.locator('select[name=bot]').selectOption('greedy');
  assert.ok(await on.p.locator('#place').isHidden());
  assert.ok(await on.p.locator('#vis').isVisible());
  await on.ctx.close();
}));

test('a map that Battle Lab doesn’t have: a sign-in, and the map is still there after it', { skip }, () => site(async (browser, at) => {
  const { ctx, p } = await open(browser, at, {}, { map: null });
  await p.route('**/auth/twitch/**', (r) => r.fulfill({ contentType: 'text/html', body: '<script>location.replace("/maps/playtest")</script>' }));
  await p.locator('input[name=map]').fill('777');
  const link = p.locator('#map-facts a', { hasText: 'Sign in with Twitch' });
  await link.waitFor();
  assert.match(await p.locator('#map-facts').textContent(), /doesn’t have this map yet/);
  await p.route('**/playtest/api/me', (r) => r.fulfill({ json: { ...ME, user: { login: 'tester' }, left_today: 3 } }));
  await p.route('**/playtest/api/map?**', (r) => r.fulfill({ json: { ...MAP, id: 777 } }));
  await link.click();
  await p.getByRole('link', { name: 'Test Map' }).waitFor();
  assert.equal(await p.locator('input[name=map]').inputValue(), '777');
  await ctx.close();
}));

test('a big set signed out is a mix of the open bots, and a small one is one bot again', { skip }, () => site(async (browser, at) => {
  const { ctx, p, errors } = await open(browser, at, {}), v = (n) => p.locator(`select[name=${n}]`).inputValue();
  await p.locator('input[name=map]').fill('12345');
  await p.getByRole('link', { name: 'Test Map' }).waitFor();
  await p.locator('select[name=games]').selectOption('100');
  assert.deepEqual([await v('bot'), await v('games')], ['mix', '96']);
  assert.ok(await p.locator('select[name=bot2]').isHidden());
  await p.locator('select[name=games]').selectOption('4');
  assert.deepEqual([await v('bot'), await v('bot2'), await v('games')], ['commanderwars', 'commanderwars', '4']);
  await p.locator('select[name=bot]').selectOption('greedy');
  await p.locator('select[name=games]').selectOption('100');
  assert.equal(await v('bot'), 'greedy');   // picked, so it stays
  await p.locator('select[name=bot]').selectOption('mix');
  await p.locator('select[name=games]').selectOption('16');
  await p.locator('#go').click();
  await p.waitForURL(/local=/); await over(p);
  const rec = await p.evaluate(async () => (await (await import('/local-playtest.js')).all())[0]);
  assert.deepEqual(rec.report.pairings.wins.map((r) => r.map(([, n]) => n)), Array(4).fill([1, 1, 1, 1]));
  assert.equal(rec.report.pairings.wins.flat().reduce((t, [w]) => t + w, 0), rec.report.wins['1']);
  assert.match(await p.locator('main').innerHTML(), /commanderwars-rs\/tree\/90db225b8db8326b4125a10bb986a8662d240ad5/);   // the source of the file served here
  // Game 2's first player is the first bot, as the table says, in the replay too.
  const doc = await p.evaluate(async (id) => (await import('/local-playtest.js')).gameOf(`${id}/1`), rec.id);
  assert.deepEqual(doc.meta.players.map((x) => x.name.replace(/ \(.*/, '')), ['Greedy', 'JakeMan']);
  assert.match(await p.locator('#game-1').innerText(), /Greedy\s+JakeMan/);
  const text = await p.locator('main').innerText();
  const same = [0, 1, 2, 3].reduce((t, i) => t + rec.report.pairings.wins[i][i][0], 0);
  assert.ok(text.includes(`Same bot on both sides: first player won ${same} of 4 (Greedy `));
  assert.match(text, /one action in ten is random/); assert.match(text, /No 95% interval/); assert.ok(await fits(p));
  await p.getByRole('link', { name: 'Rerun' }).click();
  await p.waitForFunction(() => document.querySelector('select[name=bot]')?.value === 'mix' && document.querySelector('select[name=games]').value === '16');
  assert.deepEqual(errors, []);
  await ctx.close();
}));

test('1,000 games: pages of 100, a closed tab, and the last replay', { skip }, () => site(async (browser, at) => {
  const { ctx, p, errors } = await open(browser, at, {});
  await p.locator('input[name=map]').fill('12345');
  await p.getByRole('link', { name: 'Test Map' }).waitFor();
  await p.locator('select[name=bot]').selectOption('greedy');
  await p.locator('select[name=games]').selectOption('1000');
  assert.match(await p.locator('#eta').textContent(), /for 1,000 games/);
  await p.locator('#go').click();
  await p.waitForURL(/local=/);
  await p.evaluate(async () => {   // on so small a map they'd all be over in seconds: the tab closes early
    const L = await import('/local-playtest.js'), id = new URLSearchParams(location.search).get('local');
    while ((await L.load(id)).slots.filter((s) => s.state === 'done').length < 20) await new Promise((ok) => setTimeout(ok, 20));
  });
  const url = p.url();
  await p.close();
  const two = await ctx.newPage();
  await two.goto(url);
  await two.getByRole('button', { name: 'Play the rest' }).waitFor();
  assert.ok(Number((await two.locator('.status-stat .s').textContent()).split(' ')[0]) >= 20);   // kept one by one
  await two.getByRole('button', { name: 'Play the rest' }).click();
  await over(two);
  assert.equal(await two.locator('tr[id^=game-]').count(), 100);
  await two.getByLabel('Games shown').selectOption('9');
  assert.ok(await fits(two));
  await two.locator('#game-999 a').click();
  await two.waitForFunction(() => document.querySelector('#r-kind')?.textContent === 'Playtest in this browser');
  await two.goto(url);
  await two.getByRole('link', { name: 'Rerun' }).click();
  await two.waitForFunction(() => document.querySelector('select[name=games]')?.value === '1000' && /1,000 of 1,000/.test(document.querySelector('#seeds-sum').textContent));
  assert.equal(await two.locator('#seed-rows .gn').count(), 100);
  assert.deepEqual(errors, []);
  await ctx.close();
}));

test('a submitted bot plays here too, signed out, as the version it was picked with', { skip }, () => site(async (browser, at) => {
  const mine = { name: 'tank-rush', author: 'ann', note: 'Submitted by ann. Open source, runs on Battle Lab.', version: 'v2', module: SUBMITTED, link: 'https://github.com/ann/tank-rush', license: 'MIT', rules: { ...rules, funds: [1000, 1500, 2000, 2500, 3000] }, caps: {}, games: 0, up: true, free_games: 8, credit_per_game: 1 };
  const { ctx, p, asked, errors, got } = await open(browser, at, {}, { bots: [mine, { ...mine, name: 'on-a-laptop', module: undefined, session: true }] });
  await p.locator('select[name=bot]').selectOption('on-a-laptop'); assert.ok(await p.locator('#place').isHidden());
  await p.locator('select[name=bot]').selectOption('tank-rush'); assert.ok(await p.locator('input[name=place][value=here]').isChecked()); assert.ok(await p.locator('input[name=place][value=servers]').isEnabled());
  await p.locator('input[name=map]').fill('12345'); await p.getByRole('link', { name: 'Test Map' }).waitFor();
  await p.locator('#go').click(); await p.waitForURL(/local=/); await over(p);
  assert.match(await p.locator('main').innerText(), /tank-rush, submitted by ann\. Open source \(MIT\), version v2/);
  assert.equal(got.length, 1);   // one download for all the workers
  assert.deepEqual(asked, []); assert.deepEqual(errors, []); await ctx.close();
  for (const [missing, why] of [[404, /This version of the bot isn’t offered any more/], [429, /The bot can’t be downloaded right now/]]) {
    const gone = await open(browser, at, {}, { bots: [mine], missing });
    await gone.p.locator('select[name=bot]').selectOption('tank-rush'); await gone.p.locator('input[name=map]').fill('12345'); await gone.p.getByRole('link', { name: 'Test Map' }).waitFor();
    await gone.p.locator('#go').click(); await gone.p.getByText(why).waitFor(); await gone.ctx.close();
  }
}));

test('a report from our servers has no 95% interval when its bots play alike', { skip }, () => site(async (browser, at) => {
  const seat = (wins) => ({ wins, rate: wins / 20, lo: 0.3, hi: 0.7 });
  const set = (lineup) => ({ id: '0123abcdef', created: 1798800000, status: 'done', games: 20, map: { id: 12345, name: 'Test Map', width: 20, height: 20, armies: [{ code: 'os', country: 'Orange Star' }, { code: 'bm', country: 'Blue Moon' }] }, cos: ['Andy', 'Andy'], rules: { funds: 1000, fog: false }, feature: { state: 'off' }, visibility: 'public', lineup, slots: [],
    report: { games: 20, wins: { 1: 11, 2: 9, draw: 0 }, avg_day: 14, days: [14], series: { days: [1, 2], all_days: 14, properties: { 1: [3, 3], 2: [3, 3] }, income: { 1: [3000, 3000], 2: [3000, 3000] } }, seats: { 1: seat(11), 2: seat(9), draws: 0, decided: 20, first_share: [0.34, 0.74], separates: false } } });
  const greedy = { kind: 'house', id: 'greedy', label: 'Greedy' }, other = { kind: 'outside', name: 'tank-rush', label: 'tank-rush' };
  for (const [b, bare] of [[greedy, true], [other, false]]) {
    const { ctx, p, errors } = await open(browser, at, {}, { reply: set([b, b]) });
    await p.goto(`${at}/maps/playtest?id=0123abcdef`); await p.getByRole('heading', { name: 'Seats' }).waitFor();
    const text = await p.locator('main').innerText();
    assert.equal(/No 95% interval/.test(text), bare); assert.equal(/30%–70%/.test(text), !bare); assert.deepEqual(errors, []); await ctx.close();
  }
}));

test('signed in: our servers on request, and what they can’t play only here', { skip }, () => site(async (browser, at) => {
  const { ctx, p, asked } = await open(browser, at, { user: { login: 'tester' }, left_today: 3 });
  assert.equal(await p.locator('select[name=bot]').inputValue(), 'flakbot');
  assert.ok(await p.locator('#place').isHidden());
  await p.locator('input[name=map]').fill('12345');
  await p.getByRole('link', { name: 'Test Map' }).waitFor();
  await p.locator('select[name=bot]').selectOption('greedy');
  assert.ok(await p.locator('input[name=place][value=here]').isChecked());
  await p.locator('input[name=place][value=servers]').check();
  assert.ok(await p.locator('#left').isVisible());
  await p.locator('#go').click();
  await p.getByText('stubbed').waitFor();
  assert.deepEqual(asked[0].bots, ['greedy', 'greedy']);
  await ctx.close();
  // A long set: our servers are mentioned.
  const long = await open(browser, at, { user: { login: 'tester' }, left_today: 3 }, { map: { ...MAP, width: 40, height: 25 } });
  await long.p.locator('select[name=bot]').selectOption('jakeman');
  await long.p.locator('input[name=map]').fill('12345');
  await long.p.getByText(/^About \d+ (min|seconds) for 4 games/).waitFor();
  assert.doesNotMatch(await long.p.locator('#eta').textContent(), /Our servers/);
  await long.p.locator('select[name=games]').selectOption('100');
  await long.p.getByText('Our servers play on without this page open.').waitFor();
  await long.ctx.close();
  // None left today, and ours aren't playing the open bots.
  const none = await open(browser, at, { user: { login: 'tester' }, left_today: 0, bots: ME.bots.slice(0, 1) });
  await none.p.locator('select[name=bot]').selectOption('greedy');
  assert.ok(await none.p.locator('input[name=place][value=servers]').isDisabled());
  assert.ok(await none.p.locator('#go').isEnabled());
  await none.p.locator('select[name=bot]').selectOption('flakbot');
  assert.ok(await none.p.locator('#go').isDisabled());
  assert.match(await none.p.locator('#place-note').textContent(), /No playtests left today/);
  await none.ctx.close();
}));

test('closing the page, playing the rest, another tab, and canceling', { skip }, () => site(async (browser, at) => {
  const { ctx, p, errors } = await open(browser, at, {}, { map: WIDE });
  await p.locator('input[name=map]').fill('12345');
  await p.getByRole('link', { name: 'Test Map' }).waitFor();
  await p.locator('select[name=games]').selectOption('100');
  await p.locator('#go').click();
  await p.waitForURL(/\?local=/);
  await p.waitForFunction(() => /^[1-9]\d* of 96/.test(document.querySelector('.status-stat .s')?.textContent ?? ''));
  const url = p.url(), two = await ctx.newPage();
  await two.goto(url);
  await two.getByText('Another tab is playing it.').waitFor();
  await p.close();
  await over(two, 'Stopped');
  const n = Number((await two.locator('.status-stat .s').textContent()).split(' ')[0]);
  assert.ok(n >= 1);
  await two.getByRole('button', { name: 'Play the rest' }).click();
  await two.waitForFunction((k) => Number(document.querySelector('.status-stat .s').textContent.split(' ')[0]) > k, n);
  await two.getByRole('button', { name: 'Cancel playtest' }).click();
  await two.getByRole('button', { name: 'Yes, cancel it' }).click();
  await over(two, 'Canceled');
  assert.ok(await two.locator('.stats .wins').isVisible());
  assert.deepEqual(errors, []);
  await ctx.close();
}));
