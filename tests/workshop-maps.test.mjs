// The maps of /bots/tutorial that aren't ours (docs/workshop.md): AWBW's from the menu, by link or number, and the map editor's draft.
// The maps here are made up, so that no AWBW map is in the repo. The browser test needs PLAYWRIGHT, as tests/workshop.test.mjs does.
import test, { before, after } from 'node:test';
import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { existsSync, mkdtempSync, readFileSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { referee, loadBot, playGame, gameSetup } from '../web/workshop-run.js';
import { mapIdOf, catalog, fromInfo, fromDraft, problemOf, playable } from '../web/workshop-maps.js';
import { toJson } from '../web/map-core.js';
import { OPPONENTS, AWBW } from '../web/workshop-foes.js';
import { launch, shot } from './playtest-browser.mjs';

const ROOT = resolve(fileURLToPath(import.meta.url), '../..'), V = join(ROOT, 'vendor/workshop'), L = join(ROOT, 'vendor/libaw'), PORT = Number(process.env.PORT ?? 8797), SITE = `http://127.0.0.1:${PORT}`;
const noVendor = !existsSync(join(V, 'maps/valley.json')) && 'run tools/vendor_workshop.sh', skip = noVendor || (!process.env.PLAYWRIGHT && 'set PLAYWRIGHT');
const json = (f) => JSON.parse(readFileSync(f, 'utf8'));
const dir = mkdtempSync(join(tmpdir(), 'maps-'));

/** A map_info with everything on it: Gray Sky (81 City, 82 Base, 85 HQ ...) and Blue Moon, Ports, Com Towers, an Airport, a Pipe with a Seam, and predeployed units. Mirrored left to right. */
function info(change = {}) {
  const terrain = json(join(L, 'data/terrain.json')), id = (name) => Number(Object.keys(terrain).find((k) => terrain[k].name === name)), W = 16, H = 10;
  const T = Array.from({ length: W }, () => Array(H).fill(1)), put = (x, y, a, b = a) => { T[x][y] = id(a); T[W - 1 - x][y] = id(b); };
  for (let x = 0; x < W; x++) T[x][9] = 28;
  put(1, 4, 'Grey Sky HQ', 'Blue Moon HQ'); put(1, 2, 'Grey Sky City', 'Blue Moon City'); put(2, 5, 'Grey Sky Base', 'Blue Moon Base'); put(2, 8, 'Grey Sky Port', 'Blue Moon Port');
  put(3, 1, 'Neutral Airport'); put(4, 6, 'Neutral City'); put(5, 2, 'Neutral City'); put(6, 7, 'Neutral Com Tower');
  T[7][0] = T[8][0] = id('HPipe'); T[7][1] = T[8][1] = 113;
  const unit = (kind, x, y, cc, hp = 10) => ({ 'Unit ID': json(join(L, 'data/units.json'))[kind].id, 'Unit X': x, 'Unit Y': y, 'Unit HP': hp, 'Country Code': cc });
  return { Name: 'Everything', Author: 'Battle Lab', 'Terrain Map': T, 'Predeployed Units': [unit('Infantry', 13, 5, 'bm'), unit('Tank', 3, 4, 'gs', 7), unit('Tank', 12, 4, 'bm'), unit('Recon', 0, 0, 'pc')], ...change };
}
let server, browser;
before(() => { writeFileSync(join(dir, '9000001.json'), JSON.stringify(info())); });
after(async () => { await browser?.close(); server?.kill(); });

test('a map’s number from what people paste', () => {
  for (const [t, n] of [['36927', 36927], [' https://awbw.amarriner.com/prevmaps.php?maps_id=77060 ', 77060], ['awbw.amarriner.com/design.php?maps_id=5&x=1', 5], ['hello', null], ['12345678', null], ['https://awbw.amarriner.com/game.php?games_id=9', null], ['', null]]) assert.equal(mapIdOf(t), n, t);
});

test('a map with everything on it is played by every opponent, and its starts match on both sides', { skip: noVendor }, async () => {
  const units = json(join(L, 'data/units.json')), { AWBW_COUNTRIES } = await import(pathToFileURL(join(L, 'web/js/art.js')).href);
  const cat = catalog(json(join(L, 'data/terrain.json')), json(join(L, 'web/assets/terrain-map.json')), AWBW_COUNTRIES), map = fromInfo(cat, info(), units);
  assert.equal(map.units.length, 3, 'the unit of an army that isn’t on the map is left out');
  const text = playable(cat, map, units), t = JSON.parse(text), g = t.gameState;
  assert.deepEqual(t.players.map((p) => [p.id, p.funds]), [[101, 4000], [102, 0]]);   // Blue Moon is before Grey Sky in AWBW's order
  assert.deepEqual(g.units.map((u) => [u.units_name, u.units_players_id, u.units_hit_points]).sort(), [['Infantry', 101, 10], ['Tank', 101, 10], ['Tank', 102, 7]].sort());
  assert.ok(t.libaw.seams);
  for (const [[x, y], [a, b]] of t.libaw.spots[0].map((s, i) => [s, t.libaw.spots[1][i]])) { assert.deepEqual([a, b], [15 - x, y]); assert.ok(!g.units.some((u) => u.units_x === x && u.units_y === y)); }
  const ref = await referee(await WebAssembly.compile(readFileSync(join(V, 'referee.wasm'))));
  for (const o of OPPONENTS) {
    const bot = await loadBot(ref, o.id, readFileSync(join(V, `bots/${o.id}.wasm`)));
    for (const n of [0, 3]) { const s = gameSetup(text, units, n), r = playGame(ref, s.map, [bot, bot], s.seed); assert.equal(r.strikes.length, 0, o.id); assert.ok(r.result.day > 1); }
  }
  // What can't be played says so.
  const sea = info(); for (const c of sea['Terrain Map']) c.fill(28);
  assert.match(problemOf(cat, fromInfo(cat, { ...sea, 'Predeployed Units': [] }, units)), /0 armies/);
  const three = info(); three['Terrain Map'][8][5] = Number(Object.keys(json(join(L, 'data/terrain.json'))).find((k) => json(join(L, 'data/terrain.json'))[k].name === 'Green Earth HQ'));
  assert.throws(() => playable(cat, fromInfo(cat, three, units), units), /3 armies/);
  const big = info({ 'Predeployed Units': [] }); while (big['Terrain Map'].length < 41) big['Terrain Map'].push(Array(10).fill(1));
  assert.match(problemOf(cat, fromInfo(cat, big, units)), /41×10/);
  assert.throws(() => fromInfo(cat, info({ 'Terrain Map': [[99999]] }), units), /terrain/);
  assert.equal(fromDraft(cat, 'nonsense', units), null);
  assert.equal(fromDraft(cat, JSON.stringify({ map: toJson(map) }), units).units.length, 3);
});

test('the menu: AWBW’s maps, a link, the map editor’s draft, and what can’t be loaded', { skip }, async () => {
  server = spawn('python3', ['-I', join(ROOT, 'tools/workshop_serve.py'), String(PORT)], { stdio: ['ignore', 'pipe', 'inherit'], env: { ...process.env, WORKSHOP_MAPS: dir } });
  await new Promise((ok) => server.stdout.once('data', ok));
  const m = await import(pathToFileURL(join(process.env.PLAYWRIGHT, 'index.js')).href);
  browser = await launch(m.chromium ?? m.default.chromium);
  const page = await (await browser.newContext({ viewport: { width: 1360, height: 900 } })).newPage(), errors = [], asked = [];
  page.on('pageerror', (e) => errors.push(e.message)); page.on('request', (r) => { if (r.url().includes('/playtest/api/map')) asked.push(r.url()); });
  await page.addInitScript(() => localStorage.setItem('battle-lab-look', JSON.stringify({ art: 'libaw', v: 2 })));
  const ready = () => page.waitForFunction(() => !document.getElementById('play').disabled && document.querySelector('#map optgroup')), idle = () => page.waitForFunction(() => document.getElementById('stop').hidden);
  await page.goto(`${SITE}/bots/write`); await ready();
  assert.deepEqual(await page.locator('#map option:not([hidden])').allInnerTexts(), ['Skirmish', ...AWBW.map((m) => m.name), 'Another map…']);
  await page.selectOption('#map', 'other'); await page.fill('#other-id', '9000001'); await page.click('#other button'); await page.waitForFunction(() => /by Battle Lab: 16×10/.test(document.getElementById('about').textContent));
  assert.match(await page.innerText('#about'), /Pipe Seams can’t be broken here/);
  assert.equal(await page.getAttribute('#about a[href*=prevmaps]', 'href'), 'https://awbw.amarriner.com/prevmaps.php?maps_id=9000001');
  await page.click('#play'); await page.waitForSelector('#result .say'); await idle(); assert.ok(!(await page.locator('#bugs li').count()));
  await page.click('#test'); await page.waitForFunction(() => /of 20 against .* on Everything/.test(document.querySelector('#tests .say')?.textContent));
  await shot(page, 'map-awbw');
  // A reload: the same map, from the browser's own copy.
  const before = asked.length; await page.reload(); await ready(); await page.waitForFunction(() => document.getElementById('map').value === '9000001' && /16×10/.test(document.getElementById('about').textContent));
  assert.equal(asked.length, before);
  // A map that can't be had: the one before stays.
  await page.selectOption('#map', String(AWBW[0].id)); await page.waitForFunction(() => /doesn't have that map/.test(document.getElementById('map-note').textContent));
  assert.equal(await page.inputValue('#map'), '9000001');
  await page.selectOption('#map', 'other'); assert.ok(await page.locator('#draft').isHidden());
  await page.fill('#other-id', 'not a map'); await page.click('#other button'); await page.waitForFunction(() => /isn’t an AWBW map/.test(document.getElementById('map-note').textContent));
  await shot(page, 'map-other');
  await page.fill('#other-id', 'https://awbw.amarriner.com/prevmaps.php?maps_id=9000001'); await page.click('#other button'); await page.waitForFunction(() => document.getElementById('other').hidden);
  // The map editor's draft.
  const W = 9, H = 7, rows = Array.from({ length: H }, () => Array(W).fill(1)); rows[3][1] = 42; rows[3][7] = 47; rows[2][1] = 39; rows[4][7] = 44;
  await page.evaluate((terrain) => localStorage.setItem('battle-lab-editor', JSON.stringify({ map: { format: 'battle-lab-map', version: 1, name: 'My draft', width: 9, height: 7, terrain, units: [] } })), rows);
  await page.selectOption('#map', 'other'); await page.click('#draft'); await page.waitForFunction(() => /My draft: 9×7/.test(document.getElementById('about').textContent));
  await page.click('#play'); await page.waitForSelector('#result .say'); await idle();
  await page.reload(); await ready(); await page.waitForFunction(() => document.getElementById('map').value === 'draft');
  assert.deepEqual(errors, []);
});
