// node tests/featured-stream.test.mjs: the featured game's page (made-up players).
import assert from 'assert/strict';
import { enqueue, stale, waited, seats, alliances, replayable, shares, waiting, readMs, WAIT_MAX } from '../web/featured-core.js';
import { featuredUrl } from '../web/stream-rotation.js';
const d = (turn, n = 0, x = {}) => ({ game: 7, turn, steps: Array(n).fill({}), live: true, ...x });
let q = [];
for (const x of [d(1), d(2), d(2, 3), d(3)]) q = enqueue(q, x);
assert.deepEqual(q.map((x) => [x.turn, x.steps.length]), [[1, 0], [2, 3], [3, 0]]);
assert.deepEqual(enqueue(q, d(4)).map((x) => x.turn), [2, 3, 4]);
assert.equal(stale(d(3, 5), d(2, 9)), true);
assert.equal(stale(d(3, 5), d(3, 4)), true);
assert.equal(stale(d(3, 5), d(3, 5, { over: {}, live: false })), false);
assert.equal(stale(null, d(1)), false);
assert.equal(waited(30e3), 'less than a minute'); assert.equal(waited(125 * 60e3), '2 h 5 min');
const s = seats({ names: { 1: 'alpha', 2: 'Nell' }, countries: { 1: 'os', 2: 'bm' }, start: { players: [{ id: 2, order: 2, co: 'Nell', team: '2', funds: 5 }, { id: 1, order: 1, co: 'Max', team: 'A' }, { id: 3, order: 3, team: 'A' }], units: { 9: { owner: 2 } }, buildings: [[0, 1, { owner: 1 }], [0, 2, { owner: null }]] } });
assert.deepEqual(s.map((p) => [p.pid, p.bot, p.team, p.units, p.props]), [['1', false, 'A', 0, 1], ['2', true, null, 1, 0], ['3', false, 'A', 0, 0]]);
assert.deepEqual(alliances([{ event: 'pacts', pid: 1, pacts: [{ pid: 2 }] }, { event: 'message', pid: 1 }, { event: 'pacts', pid: 1, pacts: [] }, { event: 'pacts', pid: 2, pacts: [{ pid: 1 }] }]), { 1: [], 2: ['1'] });
assert.equal(replayable([d(1), d(2, 1)]).length, 1);
assert.equal(featuredUrl('?stream=1&seg=4'), '/featured-stream?stream=1');
const doc = { start: { players: [{ id: 1, team: 'A', order: 1 }, { id: 2, team: 'A', order: 2, eliminated: true }, { id: 3, team: '3', order: 3, power: 'N', meter: 5 }],
  units: { 1: { owner: 1, kind: 'Tank', hp: { hi: 100 } }, 2: { owner: 3, kind: 'Tank', hp: { hi: 50 } } }, buildings: [[0, 0, { owner: 1, terrain: 1 }], [0, 1, { owner: 3, terrain: 1 }], [0, 2, { owner: 3, terrain: 9 }], [0, 3, { owner: null, terrain: 1 }]] },
  steps: [{ type: 'power', player: 3, super: true }] };
assert.deepEqual(shares(doc, { Tank: 7000 }, (t) => t !== 9), { army: 2 / 3, income: 0.5 });
assert.deepEqual(seats(doc).map((p) => [p.pid, p.out, p.power.coPowerOn]), [['1', false, undefined], ['3', false, 'S'], ['2', true, undefined]]);
const w = waiting([{ event: 'pacts', n: 0 }], Array.from({ length: WAIT_MAX }, (_, n) => ({ event: 'message', n: n + 1 })));
assert.deepEqual(w.map((e) => e.n), [1, 2, 3, 4, 5, 6]);
assert.ok(readMs('x'.repeat(170)) > 11000 && readMs('x'.repeat(999)) === 20000);
console.log('featured-stream: ok');
