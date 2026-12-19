// node tests/stream-rotation.test.mjs: when the stream goes to Battleground's game and when it comes back.
import assert from 'assert/strict';
import { params, bgLive, segmentEnd, bgUrl, arenaUrl, SEGMENT_MIN, IDLE_MIN, OVER_MS } from '../web/stream-rotation.js';

const MIN = 60000;
// Addresses: the test hooks ride along between the two pages; rotate=now doesn't (it would loop).
assert.equal(params('?stream=1').segMs, SEGMENT_MIN * MIN);
assert.equal(params('?stream=1&segmin=0.5&idlemin=0.25').segMs, 30000);
assert.equal(params('?stream=1&segmin=0.5&idlemin=0.25').idleMs, 15000);
assert.equal(params('?stream=1&segmin=-3').segMs, SEGMENT_MIN * MIN);
assert.equal(bgUrl('?stream=1&segmin=2&rotate=now', 1000, '17'), '/battleground?stream=1&segmin=2&seg=1000&after=17');
assert.equal(arenaUrl('?stream=1&segmin=2&seg=1000&after=17'), '/arena?stream=1&segmin=2');
assert.equal(params('?stream=1&seg=1000').start, 1000);

// Live: a featured game with its market open and the relay's board on it, not fog, not over, moved lately.
const st = { game: { game_id: '1781971' }, market: { id: 15400, status: 'open' }, stats: { fog: false } };
const board = { game: 1781971, turn: 18, age: 5 };
assert.deepEqual(bgLive(st, board), { live: true, game: '1781971', market: 15400 });
assert.equal(bgLive({}, board).live, false);                                       // an outage: no game
assert.equal(bgLive({ ...st, market: { id: 1, status: 'resolved' } }, board).live, false);
assert.equal(bgLive({ ...st, stats: { fog: true } }, board).live, false);
assert.equal(bgLive(st, { game: 1781971, fog: true }).live, false);
assert.equal(bgLive(st, { none: true }).live, false);
assert.equal(bgLive(st, { ...board, game: 1781000 }).live, false);                 // the relay still on the last game
assert.equal(bgLive(st, { ...board, over: { winners: [1] } }).live, false);
assert.equal(bgLive(st, { ...board, age: IDLE_MIN * 60 + 1 }).live, false);       // nobody has moved in 10 minutes

// A segment ends at whichever comes first: the game's end, the segment's time, or no new turn.
const t0 = 1e12, seg = { start: t0, lastTurnAt: t0, game: '1781971', featured: '1781971', over: false, lostAt: null };
assert.equal(segmentEnd(seg, t0 + 5 * MIN), null);
assert.equal(segmentEnd(seg, t0 + SEGMENT_MIN * MIN), 'segment time');
assert.equal(segmentEnd({ ...seg, lastTurnAt: t0 + 29 * MIN }, t0 + 30 * MIN), 'segment time');
assert.equal(segmentEnd(seg, t0 + IDLE_MIN * MIN), 'no new turn');
assert.equal(segmentEnd({ ...seg, lastTurnAt: t0 + 8 * MIN }, t0 + 12 * MIN), null);
assert.equal(segmentEnd({ ...seg, over: true, overAt: t0 + MIN }, t0 + MIN + 1000), null);   // the game-over card first
assert.equal(segmentEnd({ ...seg, over: true, overAt: t0 + MIN }, t0 + MIN + OVER_MS), 'game over');
assert.equal(segmentEnd({ ...seg, featured: '1781999' }, t0 + MIN), 'another game featured');
assert.equal(segmentEnd({ ...seg, lostAt: t0 + MIN }, t0 + 2 * MIN), null);
assert.equal(segmentEnd({ ...seg, lostAt: t0 + MIN }, t0 + 3 * MIN), 'feed lost');
// Short test segments (segmin, idlemin).
assert.equal(segmentEnd(seg, t0 + 31000, 30000, 15000), 'segment time');
assert.equal(segmentEnd({ ...seg, lastTurnAt: t0 + 10000 }, t0 + 26000, 30000, 15000), 'no new turn');
console.log('stream-rotation: ok');
// With a display delay, the relay's delayed board must already be on the game (and not over).
assert.equal(bgLive(st, board, IDLE_MIN * MIN, { none: true }).live, false);
assert.equal(bgLive(st, board, IDLE_MIN * MIN, { game: 1781000, turn: 40 }).live, false);
assert.equal(bgLive(st, board, IDLE_MIN * MIN, { game: 1781971, turn: 16 }).live, true);
assert.equal(params('?stream=1').delayS, 300);
assert.equal(params('?stream=1&delay=0').delayS, 0);
assert.equal(params('?stream=1&delay=2.5').delayS, 150);
assert.equal(params('?stream=1&delay=30').delayS, 600);
assert.equal(arenaUrl('?stream=1&delay=3'), '/arena?stream=1&delay=3');
console.log('stream-rotation (delay): ok');
import { switchedOff } from '../web/stream-rotation.js';
assert.equal(switchedOff({ battleground: false, skip: false }), 'switched off');
assert.equal(switchedOff({ battleground: false, skip: false }, true), null);       // bgtest=1
assert.equal(switchedOff({ battleground: true, skip: true }, true), 'a player the stream never features');
assert.equal(switchedOff({ battleground: true, skip: false, exciting: true }), null);
assert.equal(switchedOff(null), 'no stream config');
assert.equal(params('?stream=1&bgtest=1').test, true);
assert.equal(arenaUrl('?stream=1&bgtest=1&seg=5'), '/arena?stream=1&bgtest=1');
console.log('stream-rotation (switch): ok');
import { segmentStopped } from '../web/stream-rotation.js';
const on = { battleground: true, skip: false, exciting: true, why: ['close odds'], share: 0.03, room: true };
assert.equal(switchedOff(on), null);
assert.equal(switchedOff({ ...on, exciting: false }), 'nothing exciting in the game right now');
assert.equal(switchedOff({ ...on, exciting: false }, true), null);
assert.match(switchedOff({ ...on, room: false, share: 0.09 }, true), /cap \(9%\)/);   // bgtest never skips the cap
assert.equal(segmentStopped({ ...on, exciting: false, room: false }), null);          // a running segment isn't cut for those
assert.equal(segmentStopped({ ...on, battleground: false }), 'switched off');
console.log('stream-rotation (rare): ok');
