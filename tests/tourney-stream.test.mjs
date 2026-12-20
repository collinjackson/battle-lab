// node tests/tourney-stream.test.mjs: the stream's tournament mode picks which game to show (made-up players).
import assert from 'assert/strict';
import { chooseGame, tourneyLive, tourneyUrl, arenaUrl, HOLD_MS, RESULT_HOLD_MS } from '../web/stream-rotation.js';

const g = (awbw, extra = {}) => ({ awbw, players: [{ name: 'Alpha' }, { name: 'Bravo' }], over: false, ...extra });
const doc = (games, featured) => ({ on: true, name: 'Test Cup', games, featured });

assert.equal(tourneyUrl('?stream=1&layout=vertical&seg=5'), '/tourney-stream?stream=1&layout=vertical');
assert.equal(arenaUrl('?stream=1'), '/arena?stream=1');
assert.equal(tourneyLive({ on: false }), false);
assert.equal(tourneyLive({ on: true, fog: true, games: [g(1)] }), false);
assert.equal(tourneyLive(doc([g(1, { over: true })])), false);
assert.equal(tourneyLive(doc([g(1)])), true);

// Off, fog or nothing live: null (back to the Arena).
assert.equal(chooseGame({ on: false }, null, 0), null);
assert.equal(chooseGame(doc([], null), null, 0), null);
// The featured game first.
assert.equal(chooseGame(doc([g(1), g(2)], 2), null, 0), 2);
// A game on screen stays for HOLD_MS, then gives way to the featured one.
const cur = { game: '1', since: 0, overAt: null };
assert.equal(chooseGame(doc([g(1), g(2)], 2), cur, HOLD_MS - 1), 1);
assert.equal(chooseGame(doc([g(1), g(2)], 2), cur, HOLD_MS + 1), 2);
// A game that ends on screen keeps it for its result, then never again (shownOver).
const over = doc([g(1, { over: true, winner: 'Bravo', ended_ago: 5 }), g(2)], 1);
assert.equal(chooseGame(over, { ...cur, overAt: 1000 }, 1000 + RESULT_HOLD_MS - 1), 1);
assert.equal(chooseGame({ ...over, featured: 2 }, { ...cur, overAt: 1000 }, 1000 + RESULT_HOLD_MS + 1), 2);
assert.equal(chooseGame(over, { ...cur, overAt: 1000 }, 1000 + RESULT_HOLD_MS + 1, new Set(['1'])), 2);
// Only finished games left, all shown: null.
assert.equal(chooseGame(doc([g(1, { over: true, ended_ago: 500 })], null), null, 0, new Set(['1'])), null);
console.log('tourney-stream: ok');
