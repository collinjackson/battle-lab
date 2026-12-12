// arena-game.js: the Arena game's turns as they come in, and the viewer's address (node tests/arena-game.test.mjs).
import assert from 'node:assert/strict';
import { withTurn, viewerParams } from '../web/arena-game.js';

const turn = (n, steps = 1, game = 7) => ({ game, turn: n, steps: Array(steps).fill({}) });
const doc = { meta: { game: 7 }, turns: [turn(0), turn(1)] };

assert.equal(withTurn(doc, turn(2)).turns.length, 3, 'a newer turn is added');
assert.equal(withTurn(doc, turn(1, 5)).turns[1].steps.length, 5, 'the same turn, further along, takes its place');
assert.equal(withTurn(doc, turn(2)).turns.length, 3);
assert.equal(doc.turns.length, 2, 'the game passed in is left as it was');
assert.equal(withTurn(doc, turn(3, 1, 8)), null, 'another game');
assert.equal(withTurn(doc, { none: true }), null);
assert.equal(withTurn({ meta: { game: 7 }, turns: [turn(4)] }, turn(2)), null, 'an older turn not kept');

// The viewer in its embed mode: only the board, filling the frame, on the page's board colour.
globalThis.document = { documentElement: { dataset: {} } };
globalThis.location = { origin: 'https://example.test' };
const p = viewerParams({ art: 'awbw', anim: true, shoals: 'custom', tip: true }, 'G', '#0b0d11');
assert.equal(p.get('embed'), '1');
assert.equal(p.get('power'), '0');
assert.equal(p.get('bg'), '#0b0d11');
assert.equal(viewerParams({ art: 'awbw', anim: true, shoals: 'custom', tip: true }, 'G').get('bg'), null);
console.log('arena-game ok');
