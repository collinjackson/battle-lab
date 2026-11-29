// node tests/recap-text.test.mjs: "resign:X" in a game's name makes team X filler, left out of the framing.
import assert from 'assert/strict';
import { matchup, roster, outcome, isTeamGame, fillerTeams } from '../web/recap-text.js';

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
console.log('recap-text ok');
