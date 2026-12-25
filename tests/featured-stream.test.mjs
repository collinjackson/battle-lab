// node tests/featured-stream.test.mjs: the featured game's page (made-up players).
import assert from 'assert/strict';
import { enqueue, stale, waited, seats, tally, pactGrid, BROKE_S, replayable, shares, waiting, readMs, WAIT_MAX } from '../web/featured-core.js';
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
// Pacts: the newest entry is a bot's whole list, and no pact is lost however many messages follow.
const pa = (pid, ...to) => ({ event: 'pacts', pid, pacts: to.map((p) => ({ pid: p })) });
let T = tally(null, [pa(1, 2, 3), { event: 'message', pid: 1 }, pa(1, 3), pa(2, 1), pa(3, 1, 99)]);
assert.deepEqual(T.pacts, { 1: ['3'], 2: ['1'], 3: ['1', '99'] });
for (let i = 0; i < 700; i++) T = tally(T, [{ event: 'message', pid: 2 }]);
assert.deepEqual(T.pacts['1'], ['3']);
const bot = (pid, out = false) => ({ pid: String(pid), bot: true, out }), list = [{ pid: '9', bot: false }, bot(1), bot(2), bot(3), bot(4, true)];
let g = pactGrid(list, tally(T, [pa(4, 1), pa(1, 3, 4)]));
assert.deepEqual(g.bots.map((p) => p.pid), ['1', '2', '3', '4']);
assert.deepEqual(g.cells, { 1: ['self', 'from', 'both', 'out'], 2: ['to', 'self', '', 'out'], 3: ['both', '', 'self', 'out'], 4: ['out', 'out', 'out', 'self'] });
assert.deepEqual(g.more, { 1: 0, 2: 0, 3: 1, 4: 0 });   // 99 has no column
// A break: gone at once and marked for a while; what's still (or again) promised shows as promised.
T = tally(T, [pa(3), { event: 'betrayal', pid: 3, at: 1000, victims: [{ pid: 1 }] }]);
assert.deepEqual([pactGrid(list, T, 1000 + BROKE_S - 1).cells[3][0], pactGrid(list, T, 1000 + BROKE_S).cells[3][0], pactGrid(list, T, 1001).cells[1][2]], ['broke', 'from', 'to']);
assert.equal(pactGrid(list, tally(T, [pa(3, 1)]), 1001).cells[3][0], 'both');
const all = Array.from({ length: 12 }, (_, i) => bot(i + 1));
g = pactGrid(all, tally(null, all.map((p) => pa(p.pid, ...all.filter((q) => q !== p).map((q) => q.pid)))));
assert.ok(Object.values(g.cells).every((r) => r.filter((c) => c === 'both').length === 11));
assert.ok(Object.values(pactGrid(all, null).cells).flat().every((c) => c === 'self' || c === ''));
assert.equal(replayable([d(1), d(2, 1)]).length, 1);
assert.equal(featuredUrl('?stream=1&seg=4'), '/featured-stream?stream=1');
const doc = { start: { players: [{ id: 1, team: 'A', order: 1 }, { id: 2, team: 'A', order: 2, eliminated: true }, { id: 3, team: '3', order: 3, power: 'N', meter: 5 }],
  units: { 1: { owner: 1, kind: 'Tank', hp: { hi: 100 } }, 2: { owner: 3, kind: 'Tank', hp: { hi: 50 } } }, buildings: [[0, 0, { owner: 1, terrain: 1 }], [0, 1, { owner: 3, terrain: 1 }], [0, 2, { owner: 3, terrain: 9 }], [0, 3, { owner: null, terrain: 1 }]] },
  steps: [{ type: 'power', player: 3, super: true }] };
assert.deepEqual(shares(doc, { Tank: 7000 }, (t) => t !== 9), { army: 2 / 3, income: 0.5 });
assert.deepEqual(seats(doc).map((p) => [p.pid, p.out, p.power.coPowerOn]), [['1', false, undefined], ['2', true, undefined], ['3', false, 'S']]);
const w = waiting([{ event: 'pacts', n: 0 }], Array.from({ length: WAIT_MAX }, (_, n) => ({ event: 'message', n: n + 1 })));
assert.deepEqual(w.map((e) => e.n), [1, 2, 3, 4, 5, 6]);
assert.ok(readMs('x'.repeat(170)) > 11000 && readMs('x'.repeat(999)) === 20000);
console.log('featured-stream: ok');
