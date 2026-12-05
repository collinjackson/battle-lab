// arena-game.js: the Arena game's turns as they come in, and the viewer's CSS (node tests/arena-game.test.mjs).
import assert from 'node:assert/strict';
import { withTurn, viewerCss } from '../web/arena-game.js';

const turn = (n, steps = 1, game = 7) => ({ game, turn: n, steps: Array(steps).fill({}) });
const doc = { meta: { game: 7 }, turns: [turn(0), turn(1)] };

assert.equal(withTurn(doc, turn(2)).turns.length, 3, 'a newer turn is added');
assert.equal(withTurn(doc, turn(1, 5)).turns[1].steps.length, 5, 'the same turn, further along, takes its place');
assert.equal(withTurn(doc, turn(2)).turns.length, 3);
assert.equal(doc.turns.length, 2, 'the game passed in is left as it was');
assert.equal(withTurn(doc, turn(3, 1, 8)), null, 'another game');
assert.equal(withTurn(doc, { none: true }), null);
assert.equal(withTurn({ meta: { game: 7 }, turns: [turn(4)] }, turn(2)), null, 'an older turn not kept');

// The board fills its frame edge to edge: no body padding or border (libaw's .game card style once
// pushed it 9px right, clipping the right edge of a zoomed board).
const css = viewerCss('#000');
assert.match(css, /\.screen svg\{width:100vw;height:100vh\}/);
assert.match(css, /body\{[^}]*padding:0!important/);
assert.match(css, /body\{[^}]*border:0!important/);
console.log('arena-game ok');
