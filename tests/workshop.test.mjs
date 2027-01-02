// The page that writes a bot (/bots/write, docs/workshop.md), whole, in a headless browser on
// tools/workshop_serve.py: compile, play, test, every kind of mistake, saving, backups, and that the
// code goes nowhere. Needs vendor/workshop (tools/vendor_workshop.sh) and a playwright-core folder:
//   PLAYWRIGHT=/path/to/node_modules/playwright-core node --test tests/workshop.test.mjs
// SHOTS=folder saves pictures. TIMES=1 prints how long things took.
import test, { before, after } from 'node:test';
import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { createHash } from 'node:crypto';
import { existsSync, readFileSync, writeFileSync, mkdtempSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { referee, loadBot, playGame, gameSetup, GAMES } from '../web/workshop-run.js';
import { OPPONENTS, MAPS } from '../web/workshop-foes.js';
import { launch, PHONE, shot, codeOf, setCode } from './playtest-browser.mjs';

const ROOT = resolve(fileURLToPath(import.meta.url), '../..'), V = join(ROOT, 'vendor/workshop'), PORT = Number(process.env.PORT ?? 8794), URL_ = `http://127.0.0.1:${PORT}/bots/write`;
const skip = !existsSync(join(V, 'lib/battlelab.ts')) ? 'run tools/vendor_workshop.sh' : !process.env.PLAYWRIGHT && 'set PLAYWRIGHT';
const noVendor = !existsSync(join(V, 'lib/battlelab.ts')) && 'run tools/vendor_workshop.sh';
const say = (...a) => process.env.TIMES && console.log(...a);
let server, browser;
before(async () => {
  if (skip) return;
  server = spawn('python3', ['-I', join(ROOT, 'tools/workshop_serve.py'), String(PORT)], { stdio: ['ignore', 'pipe', 'inherit'] });
  await new Promise((ok) => server.stdout.once('data', ok));
  const m = await import(pathToFileURL(join(process.env.PLAYWRIGHT, 'index.js')).href);
  browser = await launch(m.chromium ?? m.default.chromium);
});
after(async () => { await browser?.close(); server?.kill(); });

/** A page of its own, ready to play. `code` is put in the editor first. libaw's art, so no test asks AWBW for pictures. */
async function open(code, opts = {}) {
  const ctx = await browser.newContext({ viewport: { width: 1360, height: 900 }, colorScheme: 'light', acceptDownloads: true, ...opts });
  await ctx.addInitScript(() => { if (!localStorage.getItem('battle-lab-look')) localStorage.setItem('battle-lab-look', JSON.stringify({ art: 'libaw', v: 2 })); });
  await ctx.addInitScript(() => { const send = navigator.sendBeacon.bind(navigator); navigator.sendBeacon = (u, b) => { b.text().then((t) => console.log(`BEACON ${t}`)); return send(u, b); }; });   // Playwright has no bodies of beacons
  const page = await ctx.newPage(), errors = [], requests = [], beacons = [];
  page.on('console', (m) => { if (m.text().startsWith('BEACON ')) beacons.push(JSON.parse(m.text().slice(7))); });
  page.on('pageerror', (e) => errors.push(e.message));
  ctx.on('request', (r) => requests.push({ url: r.url(), method: r.method(), body: r.postData() }));
  await page.goto(URL_);
  await ready(page);
  if (code != null) await setCode(page, code);
  return { ctx, page, errors, requests, beacons };
}
const ready = (page) => page.waitForFunction(() => !document.getElementById('play').disabled, null, { timeout: 60000 });
const text = (page, sel) => page.locator(sel).innerText();
async function play(page) { await page.click('#play'); await page.waitForFunction(() => document.getElementById('stop').hidden, null, { timeout: 60000 }); }
const bot = (body, more = '') => `export function score(a: Action): f64 {\n${body}\n}\n${more}`;

test('the example plays a whole game on the board, and its module is one that hosted bots take', { skip }, async () => {
  const { ctx, page, errors } = await open();
  await page.waitForFunction(() => window.__workshop.board);   // the empty map, before any game
  await shot(page, 'start');
  await play(page);
  assert.match(await text(page, '#result'), /(Your bot|Greedy) won on day \d+\.|A draw/);
  await page.waitForFunction(() => /Day [2-9]/.test(document.getElementById('at').textContent), null, { timeout: 30000 });   // it plays on the board by itself
  await shot(page, 'game');
  const [d] = await Promise.all([page.waitForEvent('download'), page.click('#wasm')]);
  const wasm = readFileSync(await d.path()), m = new WebAssembly.Module(wasm);
  assert.deepEqual(WebAssembly.Module.imports(m), [{ module: 'libaw', name: 'ask', kind: 'function' }]);
  const names = WebAssembly.Module.exports(m).map((e) => e.name);
  for (const n of ['memory', 'arena_alloc', 'arena_pick']) assert.ok(names.includes(n), n);
  assert.ok(wasm.length < 100_000);
  if (process.env.WASM_OUT) writeFileSync(process.env.WASM_OUT, wasm);
  assert.deepEqual(errors, []);
  say('times', await page.evaluate(() => window.__workshop), 'module', wasm.length);
  await ctx.close();
});

test('a change that stops the attacks loses game 1, the example wins it, and twenty games give a rate', { skip }, async () => {
  const { ctx, page } = await open();
  const example = await codeOf(page);
  await setCode(page, example.replace(/  if \(a\.isAttack\).*\n/, ''));
  await play(page);
  assert.match(await text(page, '#result .say'), /Greedy won/);
  await setCode(page, example);
  await play(page);
  assert.match(await text(page, '#result .say'), /Your bot won/);
  await page.click('#test');
  await page.waitForFunction(() => /^Won/.test(document.querySelector('#tests .say')?.textContent ?? ''), null, { timeout: 60000 });
  const won = Number(/Won (\d+) of 20/.exec(await text(page, '#tests .say'))[1]);
  assert.equal(await page.locator('.grid20 button.win').count(), won);
  say('twenty games', won, await page.evaluate(() => window.__workshop.test));
  await shot(page, 'test');
  // A game of the twenty, watched: the same result as its cell.
  const cell = page.locator('.grid20 button').nth(5), as = await cell.innerText();
  await cell.click();
  await page.waitForFunction(() => /^Game 6:/.test(document.querySelector('#result .muted')?.textContent ?? ''));
  assert.match(await text(page, '#result .say'), { Won: /Your bot won/, Lost: /Greedy won/, Draw: /draw/ }[as]);
  await ctx.close();
});

test('every opponent plays on every map, loaded when it is chosen, with its license and source', { skip }, async () => {
  const { ctx, page, errors, requests } = await open(), asked = (id) => requests.filter((r) => r.url.endsWith(`/bots/${id}.wasm`)).length;
  assert.deepEqual(await page.locator('#opp option').allInnerTexts(), OPPONENTS.map((o) => o.name));
  assert.equal(await page.inputValue('#opp'), 'greedy');
  for (const o of OPPONENTS) assert.equal(asked(o.id), 0, `${o.id} before it's played`);
  for (const [i, o] of OPPONENTS.entries()) {
    const m = MAPS[i % MAPS.length];
    await page.selectOption('#opp', o.id); await page.selectOption('#map', m.id);
    const about = await text(page, '#about');
    assert.ok(about.includes(o.license) && about.includes(o.by) && about.includes(m.name), about);
    assert.equal(await page.locator('#about a').nth(1).getAttribute('href'), o.source);
    const l = await ctx.request.get(new URL(await page.locator('#about a').first().getAttribute('href'), URL_).href);
    assert.match(await l.text(), o.license.startsWith('LGPL') ? /GNU LESSER GENERAL PUBLIC LICENSE[\s\S]*GNU GENERAL PUBLIC LICENSE/ : /Permission is hereby granted/);
    const t = Date.now(); await play(page);
    say(o.name, m.name, (await text(page, '#result .say')), `${Date.now() - t} ms`);
    assert.match(await text(page, '#result .say'), /won on day|draw/);
    assert.equal(asked(o.id), 1);
  }
  await shot(page, 'opponents');
  await page.reload(); await ready(page);   // both choices are kept
  assert.equal(await page.inputValue('#opp'), OPPONENTS.at(-1).id);
  assert.deepEqual(errors, []);
  await ctx.close();
});

test('dark mode follows the system and the site\u2019s setting, and the menu is the site’s', { skip }, async () => {
  const { ctx, page } = await open(null, { colorScheme: 'dark' });
  const lum = (sel, p = 'backgroundColor') => page.evaluate(([s, p]) => { const c = document.createElement('canvas').getContext('2d'); c.fillStyle = getComputedStyle(document.querySelector(s))[p]; c.fillRect(0, 0, 1, 1); const [r, g, b] = c.getImageData(0, 0, 1, 1).data; return (r + g + b) / 765; }, [sel, p]);
  await play(page);
  await page.waitForFunction(() => /Day [2-9]/.test(document.getElementById('at').textContent), null, { timeout: 30000 });
  assert.ok(await lum('body') < 0.3 && await lum('.ed') < 0.35 && await lum('.ed .cm-content', 'color') > 0.6);
  await shot(page, 'dark');
  assert.equal(await page.locator('.site-nav a').first().evaluate((a) => a.firstChild.textContent.trim()), 'League');
  const bg = () => page.evaluate(() => new URL(document.querySelector('#board iframe').src).search);
  const before = await bg();
  await page.evaluate(() => { localStorage.setItem('battle-lab-theme', 'light'); });
  await page.reload(); await ready(page);
  assert.ok(await lum('body') > 0.7, 'the setting wins over the system');
  await page.waitForFunction(() => document.querySelector('#board iframe'));
  assert.notEqual(await bg(), before);
  await ctx.close();
});

test('look-ahead: danger, risk and matchup, and nothing breaks off the map or without a unit', { skip: noVendor }, async () => {
  const read = (f) => readFileSync(join(V, f)), units = JSON.parse(readFileSync(join(ROOT, 'vendor/libaw/data/units.json')));
  const map = JSON.parse(read('maps/skirmish.json')), g = map.gameState;
  const put = (id, owner, name, x, y) => g.units.push({ units_id: id, units_players_id: owner, units_name: name, units_x: x, units_y: y, units_hit_points: 10, units_fuel: units[name].fuel, units_ammo: units[name].ammo, units_moved: 0, units_cargo1_units_id: 0, units_cargo2_units_id: 0, units_sub_dive: 'N', countries_code: 'os' });
  put(1, 101, 'Infantry', 3, 1); put(2, 102, 'Tank', 9, 1); put(3, 102, 'Artillery', 9, 2);
  // The Tank drives 6 along the road, so it hits 7 tiles away and no farther (past a plain); the Artillery only hits 2 or 3 tiles away.
  const wasm = await compile(`export function score(a: Action): f64 {
  if (a.index) return 0;
  const u = unitAt(3, 1), none = unitAt(0, 0), T = unitAt(9, 1);
  log([danger(u, 3, 1), danger(u, 2, 8), danger(u, 8, 1), danger(u, 7, 2), danger(none, 1, 1), danger(u, 255, 255), danger(u, 0, -1), matchup(none), a.risk, baseDamage(TANK, INFANTRY), baseDamage(-1, TANK), i32(canAttack(T, 3, 1)), i32(canAttack(T, 2, 8)), i32(canAttack(unitAt(9, 2), 9, 5)), i32(canAttack(unitAt(9, 2), 9, 3)), i32(canAttack(none, 1, 1)), i32(canAttack(T, 255, 255)), i32(canAttack(build(APC), 1, 3))].map<string>((v: i32) => v.toString()).join());
  log([matchup(build(TANK)), matchup(build(APC)), matchup(build(INFANTRY))].map<string>((v: i32) => v.toString()).join());
  return 0;
}
function build(type: i32): Unit { const all = actions(); for (let i = 0; i < all.length; i++) if (all[i].isBuild && all[i].unit.type == type) return all[i].unit; return unitAt(0, 0); }
`);
  g.players[0].players_funds = 20000; map.players[0].funds = 20000;
  const ref = await referee(await WebAssembly.compile(read('referee.wasm'))), me = await loadBot(ref, 'me', wasm), other = await loadBot(ref, 'Random', read('bots/random.wasm'));
  const r = playGame(ref, JSON.stringify(map), [me, other], 1, { watch: 0 });
  assert.equal(r.strikes.filter((s) => s.seat === 0).length, 0, String(r.strikes[0]?.error));
  const [a, b] = r.logs[0].text.split('\n').map((l) => l.split(',').map(Number));
  say('look-ahead', a, b);
  assert.ok(a[0] > 0, 'the Tank reaches'); assert.equal(a[1], 0, 'out of reach');
  assert.ok(a[3] > 75, 'Tank and Artillery add up'); assert.ok(a.every((x) => x <= 100)); assert.deepEqual(a.slice(9), [75, 0, 1, 0, 1, 0, 0, 0, 0], 'the rules on their own');
  assert.deepEqual(a.slice(4, 8), [0, 0, 0, 0]);
  // By hand, against a Tank (7,000) and an Artillery (6,000): a Tank does 55% and 70%, and takes as much; Infantry does 5% and 15%, and takes 75% and 90%.
  assert.deepEqual(b, [-350, -5000, -200]);
});

const MISTAKES = [
  ['a name that doesn’t exist', bot('  return a.gian;'), '#errors', 2, /gian/],
  ['a missing score()', 'export function scoer(a: Action): f64 { return 1; }', '#errors', null, /export function score/],
  ['a syntax error', bot('  if (a.isBuild return 1;\n  return 0;'), '#errors', 2, /expected/],
  ['a closure', bot('  const x = a.x;\n  const u = units().filter((v) => v.x == x);\n  return u.length;'), '#errors', 3, /outer one’s variables/],
  ['Math.random', bot('  return Math.random();'), '#errors', null, /Math\.random isn’t available/],
  ['an index outside an array', bot('  const all = units();\n  return all[1000].x;'), '#bugs', 3, /outside the array/],
  ['a division by zero', bot('  const n = count(BOMBER);\n  return day() / n;'), '#bugs', 3, /divided by zero/],
  ['a loop that never ends', bot('  let n = 0;\n  while (a.x >= 0 || n >= 0) { n = (n + 1) & 7; }\n  return n;'), '#bugs', 3, /Out of fuel/],
  ['endless recursion', bot('  return down(a.x);', 'function down(n: i32): f64 { return down(n + 1) + 1; }\n'), '#bugs', 4, /calls itself/],
  ['too much memory', bot('  let n = 0;\n  while (true) { const b = new Array<f64>(100000); n += b.length; if (n < 0) return 1; }\n  return 0;'), '#bugs', 3, /memory/],
  ['asking too early', `const all = units().length;\n${bot('  return all;')}`, '#bugs', null, /inside score\(\)/],
  ['a bot that does nothing', bot('  return 0;'), '#bugs', null, /never did anything/],
];
for (const [what, code, at, line, says] of MISTAKES) test(`a mistake is explained: ${what}`, { skip }, async () => {
  const { ctx, page, errors } = await open(code);
  const t = Date.now();
  await play(page);
  const got = await text(page, at);
  say(what, '->', got.replace(/\n/g, ' | '), `${Date.now() - t} ms`);
  assert.match(got, says);
  if (line) {
    assert.match(got, new RegExp(`Line ${line}\\b`));
    await page.locator(`${at} button`).first().click();   // takes you to the line
    assert.equal(await page.evaluate(() => window.__workshop.editor.line), line);
    assert.ok(await page.locator('.ed .bad').count() >= 1);
  }
  if (what === 'a loop that never ends') await shot(page, 'endless');
  assert.deepEqual(errors, []);
  await ctx.close();
});

test('Stop ends a run, and the page plays on', { skip }, async () => {
  const { ctx, page } = await open(bot('  let n = 1;\n  for (let i = 0; i < 20000000; i++) n = n * 31 + i;\n  return n;'));
  await page.click('#play'); await page.waitForTimeout(250); await page.click('#stop');
  await page.waitForFunction(() => document.getElementById('busy').textContent === 'Stopped.');
  await setCode(page, bot('  return a.isBuild ? 2 : a.isCapture ? 3 : 0;'));
  await play(page);
  assert.match(await text(page, '#result .say'), /won|draw/);
  await ctx.close();
});

test('log() shows under the board', { skip }, async () => {
  const { ctx, page } = await open(bot('  if (a.index == 0) log("funds " + myFunds().toString());\n  return 0;'));
  await play(page);
  assert.match(await text(page, '#result .log'), /Day 1: funds 4000/);
  await ctx.close();
});

test('the code is kept, backed up and restored, and never leaves the page', { skip }, async () => {
  const secret = 'zanzibar90210', { ctx, page, requests, beacons } = await open(bot('  return a.isBuild ? 2 : 0;', `// ${secret}\n`));
  await page.waitForFunction(() => /^Saved/.test(document.getElementById('saved').textContent));
  await play(page);
  await page.click('#test'); await page.waitForFunction(() => document.getElementById('stop').hidden && /^Won/.test(document.querySelector('#tests .say')?.textContent ?? ''), null, { timeout: 60000 });
  const [d] = await Promise.all([page.waitForEvent('download'), page.click('#save')]);
  const file = join(mkdtempSync(join(tmpdir(), 'bot-')), 'my-bot.ts');
  await d.saveAs(file);
  assert.match(readFileSync(file, 'utf8'), new RegExp(secret));
  await page.reload(); await ready(page);
  assert.match(await codeOf(page), new RegExp(secret));
  page.on('dialog', (x) => x.accept());
  await page.click('#reset'); await page.waitForFunction((s) => !window.__workshop.editor.value.includes(s), secret);
  await page.setInputFiles('#file', file);
  await page.waitForFunction((s) => window.__workshop.editor.value.includes(s), secret);
  // Only this site's own files were asked for, with nothing in them from the page.
  const out = requests.filter((r) => !r.url.startsWith('blob:'));
  assert.ok(out.length > 20);
  const visits = out.filter((r) => r.url.endsWith('/analytics/visit'));   // the site's anonymous count of visits: the page's address, nothing of the code
  assert.equal(beacons.length, visits.length); for (const b of beacons) { assert.equal(b.p, '/bots/write'); assert.deepEqual(Object.keys(b), ['p', 'ref', 'rh', 's']); }
  for (const r of out.filter((x) => !visits.includes(x))) {
    assert.ok(r.url.startsWith(`http://127.0.0.1:${PORT}/`), r.url);
    assert.equal(r.method, 'GET', r.url);
    assert.equal(r.body, null, r.url);
    assert.ok(!decodeURIComponent(r.url).includes(secret));
  }
  // And the browser itself refuses anything else.
  assert.equal(await page.evaluate(() => fetch('https://example.com/').then(() => 'sent', () => 'refused')), 'refused');
  await ctx.close();
});

test('on a phone: code, then the game, with nothing wider than the screen', { skip }, async () => {
  const { ctx, page } = await open(null, PHONE);
  const wide = () => page.evaluate(() => document.documentElement.scrollWidth - innerWidth);
  assert.ok(await wide() <= 0, 'the code tab fits');
  assert.ok(await page.locator('#editor').isVisible()); assert.ok(!await page.locator('#board').isVisible());
  await shot(page, 'phone-code');
  await play(page);
  assert.ok(await page.locator('#board').isVisible()); assert.ok(!await page.locator('#editor').isVisible());
  await page.waitForFunction(() => /Day [2-9]/.test(document.getElementById('at').textContent), null, { timeout: 30000 });
  assert.ok(await wide() <= 0, 'the game tab fits');
  assert.ok(await page.evaluate(() => document.getElementById('at').getBoundingClientRect().right <= innerWidth - 12), 'the day fits');
  await shot(page, 'phone-game');
  await page.click('#tab-code'); await page.click('#test');
  await page.waitForFunction(() => /^Won/.test(document.querySelector('#tests .say')?.textContent ?? ''), null, { timeout: 60000 });
  assert.ok(await wide() <= 0, 'the results fit');
  await shot(page, 'phone-test');
  await ctx.close();
});

test('the page’s content security policy names its one inline script', () => {
  const html = readFileSync(join(ROOT, 'web/workshop.html'), 'utf8'), inline = [...html.matchAll(/<script>([\s\S]*?)<\/script>/g)];
  assert.equal(inline.length, 1);
  assert.ok(html.includes(`'sha256-${createHash('sha256').update(inline[0][1]).digest('base64')}'`));
  assert.match(html, /connect-src 'self' blob:;/);
});

/** A bot compiled as the page compiles it, in Node. */
async function compile(code) {
  const asc = (await import(join(V, 'asc/asc.js'))).default, out = {}, lib = (f) => readFileSync(join(V, 'lib', f), 'utf8'), files = { 'main.ts': lib('main.ts'), 'bot.ts': code, 'lib/battlelab.ts': lib('battlelab.ts') };
  const { error, stderr } = await asc.main(['main.ts', '--lib', 'lib', '-o', 'bot.wasm', '-O', '--runtime', 'stub', '--use', 'abort=main/_abort'],
    { readFile: (n, d) => files[n] ?? files[`${d}/${n}`] ?? null, writeFile: (n, b) => { out[n] = b; }, listFiles: (d) => (d === 'lib' ? ['battlelab.ts'] : []) });
  assert.ok(!error, stderr.toString());
  return out['bot.wasm'];
}

test('the twenty games: the same every time, and even for both sides', { skip: noVendor }, async () => {
  const read = (f) => readFileSync(join(V, f)), units = JSON.parse(readFileSync(join(ROOT, 'vendor/libaw/data/units.json')));
  const ref = await referee(await WebAssembly.compile(read('referee.wasm')));
  const greedy = await loadBot(ref, 'Greedy', read('bots/greedy.wasm')), other = await loadBot(ref, 'Hinted', read('bots/hinted.wasm'));
  for (const { id } of MAPS) {
  const starts = new Set(), map = read(`maps/${id}.json`).toString(), g0 = JSON.parse(map).gameState, W = g0.terrain.length, H = g0.terrain[0].length;
  // The map itself: every tile of one half is the other's, turned, and so is every owner.
  const kind = (t) => ({ 42: 'H', 47: 'H', 39: 'B', 44: 'B', 40: 'P', 45: 'P', 38: 'C', 43: 'C' })[t] ?? (t >= 15 && t <= 25 ? 'road' : t);
  for (let x = 0; x < W; x++) for (let y = 0; y < H; y++) assert.equal(kind(g0.terrain[x][y].terrain_id), kind(g0.terrain[W - 1 - x][H - 1 - y].terrain_id), `${id} ${x},${y}`);
  for (let n = 0; n < GAMES; n++) {
    const s = gameSetup(map, units, n), again = gameSetup(map, units, n);
    assert.equal(s.map, again.map);
    const us = JSON.parse(s.map).gameState.units, half = s.extra.length;
    assert.equal(us.length, half * 2 + (s.even ? 1 : 0));
    for (let i = 0; i < half; i++) {
      assert.equal(us[i].units_name, us[i + half].units_name);
      assert.deepEqual([us[i].units_x + us[i + half].units_x, us[i].units_y + us[i + half].units_y], [W - 1, H - 1]);
    }
    starts.add(s.extra.join());
    const a = playGame(ref, s.map, [greedy, other], s.seed, { record: true }), b = playGame(ref, s.map, [greedy, other], s.seed, { record: true });
    assert.equal(a.record.final_hash, b.record.final_hash);
    assert.equal(a.strikes.length, 0);
  }
  assert.equal(starts.size, GAMES / 2);
  }
});
