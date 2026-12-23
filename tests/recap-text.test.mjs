// node tests/recap-text.test.mjs: "resign:X" in a game's name makes team X filler, left out of the framing.
import assert from 'assert/strict';
import { matchup, roster, outcome, isTeamGame, fillerTeams, overWhy, storyOver, overResult } from '../web/recap-text.js';

const P = (name, team) => ({ name, team, co: 'Sami' });
const ps = [P('a', 'A'), P('b', 'A'), P('c', 'B'), P('d', 'B'), P('x', 'F'), P('y', 'F')];
const r = { title: '6v6 resign:F', players: ps, result: 'a, b win.' };
assert.deepEqual([...fillerTeams('RESIGN:f resign:G resign:None')], ['F', 'G']);
assert.equal(fillerTeams('resign:None').size, 0);
assert.equal(matchup(r), 'Team A vs Team B · 2v2');
assert.ok(!/x|Team F/.test(roster(r)));
assert.equal(outcome(r), 'Team A wins');
assert.equal(matchup({ ...r, title: 'no tag' }), 'Team A vs Team B vs Team F · 2v2v2');
// Filler leaves a 1v1: framed as one.
assert.equal(isTeamGame({ title: 'resign:F', players: [P('a', 'A'), P('c', 'B'), P('x', 'F')] }), false);
assert.equal(matchup({ title: 'resign:F', players: [P('a', 'A'), P('c', 'B'), P('x', 'F')] }), 'a (Sami) vs c (Sami)');
// A playtest storyboard (meta.over, no meta.result): the game-over card's result from its last turn.
const won = { meta: { over: true, live: false }, turns: [{ day: 15 }, { day: 15, over: { winners: ['1'], losers: ['2'], message: 'Commander Wars AI (B) wins' } }] };
const o = storyOver(won);
assert.deepEqual(o, { winners: ['1'], message: 'Commander Wars AI (B) wins' });
assert.deepEqual(overResult(o, (id) => ({ 1: 'Red Fire', 2: 'Azure Asteroid' })[id]).text, 'Red Fire wins');
assert.deepEqual(overResult(o).ids, ['1']);
assert.equal(storyOver({ ...won, meta: { over: true, live: true } }), null);   // still being followed
assert.equal(storyOver({ ...won, meta: { over: false } }), null);
const draw = storyOver({ meta: { over: true }, turns: [{ over: { winners: [], losers: ['1', '2'], message: 'Day limit (30): a draw' } }] });
assert.equal(overResult(draw).text, 'Draw');
assert.equal(overWhy(draw.message), 'day limit');
// End reasons: the specific ones pass through; a message that only names the winner says nothing.
assert.equal(overWhy('Commander Wars AI (B) wins'), '');
assert.equal(overWhy('last Lab captured'), 'last Lab captured');
assert.equal(overWhy('HQ captured'), 'HQ captured');
assert.equal(overWhy('eliminated by capture'), 'HQ captured');
assert.equal(overWhy('all units destroyed'), 'all units destroyed');
assert.equal(overWhy('rout'), 'all units destroyed');
console.log('recap-text ok');
