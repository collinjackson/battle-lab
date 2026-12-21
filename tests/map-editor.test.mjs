// The map editor's pure modules: map-core.js, map-image.js, map-check.js, map-png.js
// (node tests/map-editor.test.mjs). Reads libaw's tables from LIBAW, ../libaw or vendor/libaw.
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import * as M from '../web/map-core.js';
import { buildPalette, fitSize, sampleCells, quantize, quantizeMajority, imageToMap, hexToOklab, clusterColors, defaultMapping, analyzeImage, tileLabels, thinMask, edgeDistance, enclosedCounts, shapeCheck, suggestSize, trimClear } from '../web/map-image.js';
import { checkMap, armies } from '../web/map-check.js';
import { renderMap } from '../web/map-png.js';

const HERE = path.dirname(fileURLToPath(import.meta.url));
export const LIBAW = [process.env.LIBAW, path.join(HERE, '../../libaw'), path.join(HERE, '../vendor/libaw')].find((d) => d && fs.existsSync(path.join(d, 'data/terrain.json')));
assert.ok(LIBAW, 'libaw checked out next to battle-lab (or LIBAW=...)');
const read = (p) => JSON.parse(fs.readFileSync(path.join(LIBAW, p), 'utf8'));
const { AWBW_COUNTRIES, COUNTRY_COLOURS } = { ...(await import(path.join(LIBAW, 'web/js/art.js'))), ...(await import(path.join(LIBAW, 'web/js/game.js'))) };
const cat = M.makeCatalog(read('data/terrain.json'), read('web/assets/terrain-map.json'), AWBW_COUNTRIES);
const units = read('data/units.json');
const KINDS = Object.keys(units);

// ---- catalog ----
assert.equal(cat.order.length, 20, 'every AWBW country with buildings');
assert.equal(cat.names.os, 'Orange Star');
assert.equal(M.buildingId(cat, 'HQ', 'os'), 42);
assert.equal(M.buildingId(cat, 'City', ''), 34);
assert.equal(M.buildingId(cat, 'HQ', ''), null, 'no neutral HQ');
assert.equal(M.buildingId(cat, 'Lab', 'uw'), 222);
assert.equal(M.kindOf(cat, 101), 'pipe');
assert.equal(M.kindOf(cat, 113), 'seam');
assert.equal(M.kindOf(cat, 195), 'teleport');
assert.equal(cat.has(1000), false, 'the Replay Player’s joined seas are not paintable');

// ---- joining ----
{
  const m = M.newMap(5, 5);
  M.paint(cat, m, [[0, 2], [1, 2], [2, 2], [2, 1], [2, 0]], 15);
  assert.deepEqual([M.idAt(m, 0, 2), M.idAt(m, 1, 2), M.idAt(m, 2, 2), M.idAt(m, 2, 1), M.idAt(m, 2, 0)], [15, 15, 20, 16, 16], 'an L of road: H, H, corner WN, V, V');
  M.paint(cat, m, [[3, 2]], 15);
  assert.equal(M.idAt(m, 2, 2), 24, 'a T joins three ways (WNERoad)');
  M.paint(cat, m, [[2, 3]], 15);
  assert.equal(M.idAt(m, 2, 2), 17, 'a crossroads');
  M.paint(cat, m, [[2, 3]], 1);
  assert.equal(M.idAt(m, 2, 2), 24, 'painting over a road rejoins its neighbors');
}
{
  // A bridge over a channel: road on both banks, sea above and below.
  const m = M.newMap(5, 3, M.ID.sea);
  M.paint(cat, m, [[0, 1], [4, 1]], 15, { join: false });
  M.paint(cat, m, [[1, 1], [2, 1], [3, 1]], 26);
  assert.deepEqual([1, 2, 3].map((x) => M.idAt(m, x, 1)), [26, 26, 26], 'H bridges across');
  assert.equal(M.idAt(m, 0, 1), 15, 'the road meets the bridge');
  // A shoal faces its land.
  M.setId(m, 0, 0, 1); M.paint(cat, m, [[1, 0]], 29);
  assert.equal(M.idAt(m, 1, 0), cat.shoalBySide.w, 'land to the west');
}
{
  const m = M.newMap(4, 3);
  M.paint(cat, m, [[0, 1], [1, 1], [2, 1], [3, 1]], 101);
  assert.deepEqual([0, 1, 2, 3].map((x) => M.idAt(m, x, 1)), [110, 102, 102, 108], 'pipe ends and runs: WPipe End (110) at the west end, its pipe to the east');
  M.paint(cat, m, [[1, 1]], 113);
  assert.equal(M.idAt(m, 1, 1), 113, 'a seam along an east-west pipe');
  assert.equal(M.idAt(m, 0, 1), 110, 'the pipe joins the seam');
  // Pipe end ids and the side their pipe lies on, as AWBW's maps have them (107 N end joins a pipe to its south).
  assert.deepEqual([107, 108, 109, 110].map((i) => cat.get(i).arms), ['s', 'w', 'n', 'e'], 'pipe end arms');
  const v = M.newMap(1, 3);
  M.paint(cat, v, [[0, 0], [0, 1], [0, 2]], 101);
  assert.deepEqual([0, 1, 2].map((y) => M.idAt(v, 0, y)), [107, 101, 109], 'a vertical pipe: N end on top, S end below');
  // River into the sea.
  const r = M.newMap(3, 3, 1);
  M.setId(r, 1, 2, M.ID.sea);
  M.paint(cat, r, [[1, 0], [1, 1]], 4);
  assert.equal(M.idAt(r, 1, 1), 5, 'a river runs straight on into the sea (VRiver)');
}

// Joining touches only related neighbors: plains beside a hand-placed road leave it alone.
{
  const m = M.newMap(3, 1);
  M.setId(m, 1, 0, 16);   // a road tile with no neighbors (id 16, not the one joining would pick)
  const before = M.idAt(m, 1, 0);
  M.paint(cat, m, [[0, 0]], M.ID.plain);
  assert.equal(M.idAt(m, 1, 0), before, 'plains beside a road: the road is unchanged');
  M.paint(cat, m, [[0, 0]], 15);
  assert.notEqual(M.idAt(m, 1, 0), before, 'a road beside a road still joins');
  const r = M.newMap(1, 3);
  M.paint(cat, r, [[0, 0], [0, 1], [0, 2]], 15);
  const top = M.idAt(r, 0, 0);
  M.paint(cat, r, [[0, 1]], M.ID.plain);
  assert.notEqual(M.idAt(r, 0, 0), top, 'replacing a road tile re-joins its road neighbors');
}

// ---- symmetry ----
{
  const m = M.newMap(6, 4);
  const sides = ['os', 'bm'];
  M.paint(cat, m, [[0, 0]], M.buildingId(cat, 'HQ', 'os'), { mode: 'rot180', sides });
  assert.equal(M.idAt(m, 5, 3), M.buildingId(cat, 'HQ', 'bm'), 'rotated HQ goes to the other army');
  M.paint(cat, m, [[1, 0], [1, 1]], 15, { mode: 'x', sides });
  assert.equal(M.idAt(m, 4, 0), 16, 'mirrored road');
  M.placeUnits(m, [[2, 1]], 'Tank', 'os', { mode: 'xy', sides: ['os', 'bm', 'ge', 'yc'] });
  assert.deepEqual(m.units.map((u) => `${u.country}@${u.x},${u.y}`).sort(), ['bm@3,1', 'ge@3,2', 'os@2,1', 'yc@2,2']);
  assert.equal(M.turnId(cat, 18, 'x'), 19, 'ESRoad mirrored left-right is SWRoad');
  assert.equal(M.turnId(cat, 18, 'r90'), 19, 'ESRoad turned clockwise is SWRoad');
  assert.equal(M.turnId(cat, 26, 'r90'), 27, 'a bridge turned a quarter');
  assert.equal(M.turnId(cat, 29, 'y'), 30, 'Shoal-N flipped is Shoal-S');
  const s = M.newMap(4, 4);
  M.paint(cat, s, [[0, 0]], 2, { mode: 'rot90' });
  assert.deepEqual([M.idAt(s, 3, 0), M.idAt(s, 3, 3), M.idAt(s, 0, 3)], [2, 2, 2], 'four-way rotation');
  const sc = M.symmetryScore(cat, m, 'rot180', sides);
  assert.ok(sc.off.length > 0, 'the mirrored road and the xy units break rot180 symmetry');
  const fair = M.newMap(5, 5);
  M.paint(cat, fair, [[0, 0]], 42, { mode: 'rot180', sides });
  M.paint(cat, fair, [[1, 3], [2, 3]], 2, { mode: 'rot180', sides });
  assert.equal(M.symmetryScore(cat, fair, 'rot180', sides).off.length, 0);
}

// ---- fill, rect, resize ----
{
  const m = M.newMap(5, 5);
  M.paint(cat, m, [[2, 0], [2, 1], [2, 2], [2, 3], [2, 4]], 2);
  assert.equal(M.fillCells(cat, m, 0, 0).length, 10, 'fill stops at the mountain ridge');
  assert.equal(M.rectCells(m, [3, 3], [1, 1]).length, 9);
  assert.equal(M.brushCells(m, 0, 0, 3).length, 4, 'a brush clipped at the corner');
  M.setUnit(m, 4, 4, 'Infantry', 'os');
  const r = M.resize(cat, m, 3, 7, { dx: -1, dy: 1, fill: M.ID.sea });
  assert.equal(r.width, 3); assert.equal(r.height, 7);
  assert.equal(M.idAt(r, 1, 1), 2, 'tiles moved by the offset');
  assert.equal(M.idAt(r, 0, 0), M.ID.sea, 'new tiles filled');
  assert.equal(r.units.length, 0, 'the unit fell off the cropped edge');
  assert.deepEqual(M.anchorOffset('se', { width: 5, height: 5 }, { width: 7, height: 9 }), { dx: 2, dy: 4 });
  assert.deepEqual(M.anchorOffset('c', { width: 5, height: 5 }, { width: 3, height: 3 }), { dx: -1, dy: -1 });
  assert.equal(M.clampSide(500), M.MAX_SIDE);
}

// ---- AWBW text, units list, JSON ----
{
  const m = M.newMap(3, 2, 28, 'Tiny');
  M.setId(m, 1, 0, 42); M.setId(m, 1, 1, 47);
  assert.equal(M.toCsv(m), '28,42,28\n28,47,28\n');
  const back = M.fromCsv(cat, M.toCsv(m)).map;
  assert.deepEqual(back.terrain, m.terrain);
  const loose = M.fromCsv(cat, '﻿1, 2 ,3\r\n\r\n28;28\n1\t1\t1\t1\n');
  assert.equal(loose.map.width, 4); assert.equal(loose.map.height, 3);
  assert.ok(loose.warnings.some((w) => /padded/.test(w)));
  const odd = M.fromCsv(cat, '1,999,1000\n1046,1,1');
  assert.equal(M.idAt(odd.map, 1, 0), 1, 'unknown id made a plain');
  assert.equal(M.kindOf(cat, M.idAt(odd.map, 2, 0)), 'sea');
  assert.equal(M.kindOf(cat, M.idAt(odd.map, 0, 1)), 'shoal');
  assert.throws(() => M.fromCsv(cat, 'hello, world'), /terrain id/);
  assert.throws(() => M.fromCsv(cat, ''), /No map/);
  M.setUnit(m, 0, 0, 'Lander', 'os'); M.setUnit(m, 2, 1, 'Md.Tank', 'bm'); M.setUnit(m, 2, 0, 'Infantry', 'os');
  const txt = M.unitsText(cat, m);
  assert.match(txt, /^# Orange Star: 2 units$/m);
  assert.match(txt, /^Orange Star Lander at \(0, 0\)$/m);
  assert.match(txt, /^Blue Moon Md\.Tank at \(2, 1\)$/m);
  assert.deepEqual(M.parseUnitsText(cat, txt, KINDS).sort((a, b) => a.x - b.x || a.y - b.y), [...m.units].sort((a, b) => a.x - b.x || a.y - b.y));
  const j = M.toJson(m);
  assert.equal(j.format, 'battle-lab-map');
  assert.deepEqual(j.terrain, [[28, 42, 28], [28, 47, 28]]);
  const jb = M.fromJson(cat, JSON.stringify(j), KINDS).map;
  assert.deepEqual(jb.terrain, m.terrain); assert.equal(jb.name, 'Tiny'); assert.equal(jb.units.length, 3);
  assert.throws(() => M.fromJson(cat, '{"a":1}'), /Battle Lab map/);
  // A libaw storyboard's start (an AWBW game loaded by the relay).
  const sb = { start: { width: 2, height: 1, terrain: [1, 1], buildings: [[1, 0, { terrain: 42, owner: 7, capture: 20 }]], units: { 3: { id: 3, kind: 'Infantry', owner: 7, x: 0, y: 0 } } }, countries: { 7: 'os' } };
  const fs1 = M.fromJson(cat, { format: 'libaw-game', turns: [sb] }).map;
  assert.deepEqual(fs1.terrain, [1, 42]);
  assert.deepEqual(fs1.units, [{ x: 0, y: 0, kind: 'Infantry', country: 'os' }]);
  // The board's state.
  const st = M.boardState(cat, m);
  assert.deepEqual(st.buildings.map(([x, y, b]) => [x, y, b.owner]), [[1, 0, 'os'], [1, 1, 'bm']]);
  assert.equal(Object.keys(st.units).length, 3);
  // The turn file.
  const tf = M.toTurnFile(cat, m, { units, funds: 5000 });
  assert.equal(tf.gameState.players.length, 2);
  assert.equal(tf.gameState.terrain.length, 3, 'terrain by column, as AWBW');
  assert.equal(tf.gameState.buildings[1][0].buildings_players_id, 1);
  assert.equal(tf.gameState.units.find((u) => u.units_name === 'Md.Tank').units_players_id, 2);
}

// ---- image to map ----
{
  assert.deepEqual(fitSize(400, 200, 50), [50, 25]);
  assert.deepEqual(fitSize(10, 1000, 50), [1, 50]);
  const pal = buildPalette(cat);
  const px = (w, h, f) => { const d = new Uint8ClampedArray(w * h * 4); for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) { const [r, g, b, a = 255] = f(x, y); d.set([r, g, b, a], (y * w + x) * 4); } return d; };
  // Quadrants: black, blue, green, brown.
  const img = px(8, 8, (x, y) => (y < 4 ? (x < 4 ? [0, 0, 0] : [30, 80, 200]) : x < 4 ? [120, 200, 80] : [140, 90, 40]));
  const m = imageToMap(cat, img, 8, 8, { size: [2, 2], palette: pal });
  assert.deepEqual(m.terrain, [195, 28, 1, 2], 'black teleport, blue sea, green plain, brown mountain');
  const white = imageToMap(cat, px(2, 2, () => [250, 250, 250]), 2, 2, { size: [1, 1], palette: pal });
  assert.equal(white.terrain[0], 34, 'white is a neutral city');
  const clear = sampleCells(px(2, 2, () => [0, 0, 0, 0]), 2, 2, 1, 1);
  assert.equal(clear[0], null, 'a transparent cell has no color');
  assert.deepEqual(quantize(clear, 1, pal), [1], 'and becomes a plain');
  // Only some terrains allowed.
  const onlySea = buildPalette(cat, { allowed: new Set(['sea', 'plain']) });
  assert.deepEqual(new Set(onlySea.map((p) => p.id)), new Set([1, 28]));
  // Dithering a grey ramp between two colors mixes them.
  const ramp = sampleCells(px(20, 1, () => [128, 128, 128]), 20, 1, 20, 1);
  const two = [{ id: 1, lab: hexToOklab('#000000') }, { id: 2, lab: hexToOklab('#ffffff') }];
  assert.equal(new Set(quantize(ramp, 20, two)).size, 1, 'without dithering: one color');
  assert.equal(new Set(quantize(ramp, 20, two, { dither: true })).size, 2, 'with it: both');
  // Funny mode: armies' buildings.
  const funny = buildPalette(cat, { funny: true, countryColors: COUNTRY_COLOURS });
  assert.ok(funny.some((p) => p.id === M.buildingId(cat, 'HQ', 'os')));
  const orange = imageToMap(cat, px(1, 1, () => [240, 90, 40]), 1, 1, { size: [1, 1], palette: funny });
  assert.equal(cat.get(orange.terrain[0]).country, 'os', 'orange is an Orange Star building in funny mode');
  // An anti-aliased edge: averaging sand and grass misses both; the vote keeps one of them.
  const edge = px(4, 1, (x) => (x < 2 ? [233, 216, 158] : [143, 207, 92]));
  const vote = quantizeMajority(edge, 4, 1, 1, 1, pal);
  assert.ok([1, cat.shoalBySide.n].includes(vote[0]), 'sand or grass');
  assert.deepEqual(quantizeMajority(px(2, 2, () => [0, 0, 0, 0]), 2, 2, 1, 1, pal), [1], 'transparent: plain');
  assert.deepEqual(imageToMap(cat, img, 8, 8, { size: [2, 2], palette: pal, sample: 'average' }).terrain, [195, 28, 1, 2], 'average sampling too');
  // Roads drawn in grey come out joined.
  const road = imageToMap(cat, px(3, 3, (x, y) => (y === 1 ? [156, 156, 156] : [143, 207, 92])), 3, 3, { size: [3, 3], palette: pal });
  assert.deepEqual([road.terrain[3], road.terrain[4], road.terrain[5]], [15, 15, 15]);
}

// ---- image to map: colors, strokes, shapes ----
{
  const pal = buildPalette(cat);
  const px = (w, h, f) => { const d = new Uint8ClampedArray(w * h * 4); for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) { const [r, g, b, a = 255] = f(x, y); d.set([r, g, b, a], (y * w + x) * 4); } return d; };
  const RED = [214, 32, 39], WHITE = [255, 255, 255], CLEAR = [0, 0, 0, 0];
  // Clustering: red, white and transparent, plus a few anti-aliased pinks on the edge, are 3 colors.
  const logo = px(60, 20, (x, y) => (x < 10 ? CLEAR : x === 30 ? [235, 140, 145] : x < 30 ? RED : WHITE));
  const { clusters, labels } = clusterColors(logo, 60, 20);
  assert.equal(clusters.length, 3, 'red, white, transparent (the edge folds into one of them)');
  assert.equal(clusters.filter((c) => c.transparent).length, 1);
  assert.ok(clusters[0].count >= clusters[1].count && clusters[1].count >= clusters[2].count, 'biggest first');
  assert.equal(labels[0], clusters.findIndex((c) => c.transparent));
  assert.equal(labels[15], labels[25], 'one red');
  assert.equal(clusterColors(px(5, 5, () => [10, 200, 30]), 5, 5).clusters.length, 1, 'a flat image is one color');
  // Each color one terrain, with sensible defaults: red strokes a mountain, white a plain, transparent the sea.
  const keys = defaultMapping(clusters, pal);
  const keyOf = (pred) => keys[clusters.findIndex(pred)];
  const isRed = (c) => !c.transparent && c.lab[1] > 0.15;
  assert.equal(keyOf((c) => c.transparent), 'sea');
  assert.equal(keyOf((c) => !c.transparent && c.lab[0] > 0.95), 'plain');
  assert.equal(keyOf(isRed), 'mountain');
  assert.equal(new Set(keys).size, 3, 'no two colors share a terrain');
  // A color between two terrains: the old nearest-terrain vote flips tile by tile (a checkerboard);
  // with clusters, the whole patch is one terrain.
  const olive = px(8, 8, (x, y) => ((x + y) % 2 ? [0x60, 0x62, 0x28] : [0x5a, 0x6a, 0x2c]));
  assert.equal(new Set(quantizeMajority(olive, 8, 8, 8, 8, pal)).size, 2, 'old: two terrains');
  const oan = analyzeImage(olive, 8, 8);
  const omap = defaultMapping(oan.clusters, pal).map((k) => pal.find((p) => p.key === k).id);
  assert.equal(new Set(imageToMap(cat, olive, 8, 8, { size: [8, 8], palette: pal, analysis: oan, mapping: omap }).terrain).size, 1, 'new: one');
  // The stroke rule: a red line 4 px wide in 10 px tiles covers 40% of the tiles it's in. The most common
  // color loses it; Keep lines keeps it (a thin part counts double).
  const line = px(40, 40, (x) => (x >= 16 && x < 20 ? RED : WHITE));
  const lan = analyzeImage(line, 40, 40);
  const red = lan.clusters.findIndex(isRed);
  const thin = thinMask(edgeDistance(lan.labels, 40, 40), 40, 40, 7);
  assert.equal(thin[20 * 40 + 17], 1, 'the line is thin');
  assert.equal(thin[20 * 40 + 30], 0, 'the field is not');
  assert.ok(!tileLabels(lan, 4, 4, 'majority').includes(red), 'most common: the line is gone');
  assert.deepEqual([...tileLabels(lan, 4, 4, 'lines')].map((l) => +(l === red)).join(''), '0100'.repeat(4), 'keep lines: a column of it');
  // The hole check: an "o" (a red ring with a white counter) on white. Enclosed shapes: the ring and its hole.
  const o = px(40, 40, (x, y) => { const d = Math.max(Math.abs(x - 19.5), Math.abs(y - 19.5)); return d < 10 && d > 4 ? RED : WHITE; });
  const oa = analyzeImage(o, 40, 40);
  assert.equal([...oa.enclosed].reduce((a, b) => a + b, 0), 2, 'ring and counter');
  assert.deepEqual([...enclosedCounts(oa.labels, 40, 40, 2, 1)], [1, 1], 'one white (the counter; the white outside touches the edge), one red');
  const coarse = shapeCheck(oa, tileLabels(oa, 4, 4, 'majority'), 4, 4);
  assert.ok(coarse.lost >= 1, 'at 4 tiles the counter closes up');
  assert.equal(coarse.missing.some((m) => m.label === oa.labels[20 * 40 + 20]), true, 'and the lost shape is the white one');
  const s = suggestSize(oa, 100);
  assert.ok(s && !s.over && s.size >= 5 && s.size <= 40, `a suggestion (${s?.size})`);
  const [sw, sh] = fitSize(40, 40, s.size);
  assert.equal(shapeCheck(oa, tileLabels(oa, sw, sh, 'lines'), sw, sh).lost, 0, 'which keeps the counter');
  assert.equal(suggestSize(analyzeImage(px(4, 4, () => WHITE), 4, 4), 100), null, 'nothing enclosed: no suggestion');
  // Trimming transparent margins.
  const t = trimClear(px(10, 6, (x, y) => (x >= 2 && x < 7 && y >= 1 && y < 4 ? RED : CLEAR)), 10, 6);
  assert.deepEqual([t.w, t.h], [5, 3]);
}

// ---- hints ----
{
  const m = M.newMap(7, 5);
  let h = checkMap(cat, m, { unitTable: units });
  assert.ok(h.some((x) => x.level === 'warn' && /No armies/.test(x.text)));
  const sides = ['os', 'bm'];
  M.paint(cat, m, [[0, 2]], 42, { mode: 'rot180', sides });
  M.paint(cat, m, [[1, 2]], M.buildingId(cat, 'Base', 'os'), { mode: 'rot180', sides });
  h = checkMap(cat, m, { unitTable: units });
  assert.ok(!h.some((x) => x.level === 'warn'), JSON.stringify(h));
  assert.ok(h.some((x) => x.level === 'ok' && /Symmetric/.test(x.text)));
  M.setUnit(m, 2, 0, 'Battleship', 'os');
  h = checkMap(cat, m, { unitTable: units });
  assert.ok(h.some((x) => /Battleship at \(2, 0\) can’t stand on Plain/.test(x.text)));
  assert.ok(h.some((x) => /Not quite symmetric/.test(x.text)));
  // A wall of sea cuts the bases off.
  M.paint(cat, m, [[3, 0], [3, 1], [3, 2], [3, 3], [3, 4]], 28, { join: false });
  m.units = [];
  h = checkMap(cat, m, { unitTable: units });
  assert.ok(h.some((x) => /cut off/.test(x.text)), 'bases cut off by sea');
  M.paint(cat, m, [[2, 0]], M.buildingId(cat, 'Port', 'os'));
  h = checkMap(cat, m, { unitTable: units });
  assert.ok(!h.some((x) => /Port .* no sea/.test(x.text)), 'a port beside the sea');
  M.paint(cat, m, [[0, 0]], M.buildingId(cat, 'Port', 'os'));
  h = checkMap(cat, m, { unitTable: units });
  assert.ok(h.some((x) => /Port at \(0, 0\) has no sea/.test(x.text)));
  M.paint(cat, m, [[0, 4]], 42);
  h = checkMap(cat, m, { unitTable: units });
  assert.ok(h.some((x) => /Orange Star has 2 HQs/.test(x.text)));
  assert.deepEqual(armies(cat, m).map((a) => a.code), ['os', 'bm']);
}

// ---- picture ----
{
  const m = M.newMap(3, 2, 28);
  M.setId(m, 0, 0, 42); M.setUnit(m, 2, 1, 'Infantry', 'bm');
  const p = renderMap(cat, m, { tile: 10, countryColors: COUNTRY_COLOURS });
  assert.equal(p.width, 30); assert.equal(p.height, 20); assert.equal(p.data.length, 30 * 20 * 4);
  const at = (x, y) => [...p.data.slice((y * 30 + x) * 4, (y * 30 + x) * 4 + 3)];
  assert.deepEqual(at(15, 5), [0x23, 0x57, 0xc6], 'sea');
  assert.deepEqual(at(25, 15), [0x3a, 0x6f, 0xe0], 'a Blue Moon unit');
  assert.ok(p.data.every((v, i) => i % 4 !== 3 || v === 255), 'opaque');
}

console.log('map-editor tests passed');
