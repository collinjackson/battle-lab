// "Play this map": the editor's turn file (map-core.js toTurnFile) starts a game in libaw's engine
// (its WebAssembly build, web/pkg: wasm start_with), with the map's buildings and units, and the
// first army can act (node tests/map-engine.test.mjs; skipped without a wasm build).
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import * as M from '../web/map-core.js';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const LIBAW = [process.env.LIBAW, path.join(HERE, '../../libaw'), path.join(HERE, '../vendor/libaw')].find((d) => d && fs.existsSync(path.join(d, 'data/terrain.json')));
const pkg = path.join(LIBAW, 'web/pkg');
if (!fs.existsSync(path.join(pkg, 'libaw_wasm_bg.wasm'))) { console.log('map-engine: no libaw wasm build, skipped'); process.exit(0); }
const read = (p) => JSON.parse(fs.readFileSync(path.join(LIBAW, p), 'utf8'));
const { AWBW_COUNTRIES } = await import(path.join(LIBAW, 'web/js/art.js'));
const W = await import(path.join(pkg, 'libaw_wasm.js'));
W.initSync({ module: fs.readFileSync(path.join(pkg, 'libaw_wasm_bg.wasm')) });
const cat = M.makeCatalog(read('data/terrain.json'), read('web/assets/terrain-map.json'), AWBW_COUNTRIES);
const units = read('data/units.json');

const m = M.newMap(8, 6, 1, 'Engine check');
const sides = ['os', 'bm'];
M.paint(cat, m, [[0, 0]], M.buildingId(cat, 'HQ', 'os'), { mode: 'rot180', sides });
M.paint(cat, m, [[1, 1]], M.buildingId(cat, 'Base', 'os'), { mode: 'rot180', sides });
M.paint(cat, m, [[0, 2], [1, 2], [2, 2]], 15, { mode: 'rot180', sides });
M.paint(cat, m, [[3, 0]], 2, { mode: 'rot180', sides });
M.placeUnits(m, [[2, 1]], 'Tank', 'os', { mode: 'rot180', sides });
const tf = M.toTurnFile(cat, m, { units, funds: 0 });
assert.deepEqual(tf.gameState.players.map((p) => p.players_funds), [2000, 0], 'day 1: the first army has its HQ and Base income (1000 each); the second gets its own when its turn begins');
const out = JSON.parse(W.start_with(JSON.stringify(tf), JSON.stringify({ cos: ['Andy', 'Max'], powers: false })));
assert.ok(!out.error, out.error);
const s = out.state ?? out;
assert.equal(s.width, 8); assert.equal(s.height, 6);
assert.equal(Object.keys(s.units).length, 2, 'both tanks');
const legal = JSON.parse(W.legal(JSON.stringify(s)));
const acts = legal.actions.map((a) => a.action);
assert.ok(acts.some((a) => a.type === 'move'), 'the first army’s tank can move');
assert.ok(acts.some((a) => a.type === 'build'), 'and its base can build (day 1 income)');
// The second army's day 1 income comes in when its turn begins.
{
  const r = JSON.parse(W.act(JSON.stringify(s), JSON.stringify({ type: 'end_turn' }), 1));
  const s2 = r.state ?? r;
  assert.ok(!r.error, r.error);
  assert.deepEqual(Object.values(s2.players).map((p) => p.funds), [2000, 2000], 'the second army has its income on its day 1');
}
console.log('map-engine tests passed');
