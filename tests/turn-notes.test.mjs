// node tests/turn-notes.test.mjs: what a bot's turn left undone (web/turn-notes.js), on made-up turns.
import assert from 'assert/strict';
import { idleUnits, turnNotes, botOf } from '../web/turn-notes.js';
const U = (id, x, y, more = {}) => ({ id, owner: 1, x, y, carried_by: null, stunned: false, ...more });
const turn = (steps, units = [U(1, 0, 0), U(2, 1, 0), U(3, 2, 0), U(4, 3, 0)], more = {}) => ({ player: 1, start: { units: Object.fromEntries(units.map((u) => [u.id, u])) }, steps: [...steps, { type: 'end' }], ...more });
const idle = (...a) => { const n = idleUnits(turn(...a)); return [n.idle, n.total]; };
assert.deepEqual(idle([]), [4, 4]);
assert.deepEqual(idle([{ type: 'build', unit: U(9, 5, 5) }, { type: 'power', player: 1 }]), [4, 4]);                       // a new unit can't move
assert.deepEqual(idle([{ type: 'capture', at: [0, 0] }, { type: 'fire', attacker: { unit_id: 2 }, defender: { unit_id: 3 } }]), [2, 4]);   // in place
assert.deepEqual(idle([{ type: 'move', unit_id: 1, path: [[0, 0], [0, 1]] }, { type: 'move', unit_id: 2, path: [[1, 0], [0, 0]] }, { type: 'capture', at: [0, 0] }]), [2, 4]);   // the tile is unit 2's by then
assert.deepEqual(idle([{ type: 'move', unit_id: 1, path: [[0, 0], [1, 0]] }, { type: 'join', from: 1, into: 2 }]), [2, 4]);
assert.deepEqual(idle([{ type: 'move', unit_id: 1, path: [[0, 0], [1, 0]] }, { type: 'load', unit_id: 1, transport_id: 2 }]), [3, 4]);
assert.deepEqual(idle([{ type: 'unload', transport_id: 1, unit_id: 5 }], [U(1, 0, 0), U(5, 0, 0, { carried_by: 1 }), U(6, 4, 4, { stunned: true }), U(7, 5, 5, { owner: 2 })]), [0, 1]);
assert.deepEqual(idle([{ type: 'supply', supplied: [2] }, { type: 'move', unit_id: 3, path: [[2, 0], [2, 1]] }, { type: 'other', action: 'AttackSeam' }]), [2, 4]);   // the first by a unit that isn't named
assert.equal(idleUnits({ ...turn([]), steps: [] }), null); assert.equal(idleUnits(null), null);                              // not ended

const turnNote = (...a) => turnNotes(...a).at(-1) ?? null;
const six = [1, 2, 3, 4, 5, 6].map((k) => U(k, k, 0)), cut = { kind: 'illegal', why: 'tried to unload a unit at sea, which isn\'t allowed', step: 3 }, move = (id) => ({ type: 'move', unit_id: id, path: [[id, 0], [id, 1]] });
assert.deepEqual(turnNote(turn([], six), 'A Bot'), { kind: 'idle', loud: true, at: null, text: 'Ended its turn: 6 of 6 units didn’t act.' });
assert.equal(turnNote(turn([move(1), move(2)], six), 'A Bot').loud, false);
assert.equal(turnNote(turn([], six.slice(0, 2)), 'A Bot').loud, false);                                                     // two units: too few to say so
assert.equal(turnNote(turn(six.map((u) => move(u.id)), six), 'A Bot'), null);
assert.equal(turnNote(turn(six.slice(1).map((u) => move(u.id)), six, { cut }), 'A Bot').text, 'Turn ended early: A Bot tried to unload a unit at sea, which isn\'t allowed. 1 unit didn’t act.');
assert.equal(turnNote(turn([], six, { cut }), 'A Bot', true).text, 'Turn ended early: A Bot tried to unload a unit at sea, which isn\'t allowed.');   // fog, live: no units
assert.equal(turnNote(turn([], six), 'A Bot', true), null);
const swaps = [{ why: 'tried a capture that isn\'t allowed', did: 'waited', at: 2 }, { why: 'tried to use a CO power that wasn\'t ready', did: 'ignored', at: null }];
assert.deepEqual(turnNotes(turn(six.map((u) => move(u.id)), six, { swaps }), 'A Bot'), [
  { kind: 'swap', loud: true, at: 2, text: 'A Bot tried a capture that isn\'t allowed. The unit waited instead.' },
  { kind: 'swap', loud: true, at: null, text: 'A Bot tried to use a CO power that wasn\'t ready. It was skipped.' }]);
assert.deepEqual(turnNotes(turn(six.map((u) => move(u.id)), six, { swaps: [swaps[1], swaps[1], swaps[1], swaps[0]] }), 'A Bot').map((n) => n.text), ['A Bot tried to use a CO power that wasn\'t ready. It was skipped (3 times).', 'A Bot tried a capture that isn\'t allowed. The unit waited instead.']);
assert.deepEqual(turnNotes(turn([], six, { swaps, cut }), 'A Bot').map((n) => n.kind), ['swap', 'swap', 'cut']);
assert.equal(turnNotes(turn([], six, { swaps, cut }), 'A Bot').at(-1).text, 'Turn ended early: A Bot sent 3 actions that aren\'t allowed. 6 units didn’t act.');
assert.deepEqual(idle([], undefined, { swaps: [{ ...swaps[0], unit: 2 }] }), [3, 4]);                                         // told to wait where it stood
assert.deepEqual(['Some_BOT (A)', 'Some_BOT (B2)', 'Some Bot', null].map(botOf), ['Some_BOT', 'Some_BOT', 'Some Bot', '']);
console.log('turn-notes: ok');
