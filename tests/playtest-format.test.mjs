// The playtest form's rules (web/playtest-format.js): formats by map, the request's sides, bot names.
import assert from 'node:assert/strict';
import { botName, formatNote, formatOf, formatsFor, lineupName, sidesAndBots, startTeams } from '../web/playtest-format.js';

// Which formats a map can play, and the one shown.
assert.deepEqual(formatsFor(null), ['1v1', 'teams', 'ffa']);
assert.deepEqual(formatsFor(2), ['1v1']);
for (const n of [3, 4, 8]) assert.deepEqual(formatsFor(n), ['teams', 'ffa']);
assert.equal(formatOf(null, null), '1v1');
assert.equal(formatOf(null, 'teams'), 'teams', 'a format may be picked before the map');
assert.equal(formatOf(2, 'teams'), '1v1', 'a 2-player map plays 1v1 whatever was picked');
assert.equal(formatOf(3, null), 'ffa');
assert.equal(formatOf(3, 'teams'), 'teams');
for (const n of [4, 5, 6]) assert.equal(formatOf(n, '1v1'), 'teams');
assert.equal(formatOf(4, 'ffa'), 'ffa');
assert.equal(formatNote(null), '');
assert.match(formatNote(2), /2 players.*3 or more/);
assert.match(formatNote(4), /4 players.*1v1/);

// The sides to start from: the relay's two teams, else alternating.
assert.deepEqual(startTeams(4, ['1', '1', '2', '2']), ['1', '1', '2', '2']);
assert.deepEqual(startTeams(3, ['1', '2', '3']), ['1', '2', '1']);
assert.deepEqual(startTeams(4, undefined), ['1', '2', '1', '2']);

// The request: no sides in 1v1; the relay's team 1 is player 1's and has the first bot.
assert.deepEqual(sidesAndBots('1v1', ['1', '2'], ['a', 'b']), { bots: ['a', 'b'] });
assert.deepEqual(sidesAndBots('teams', ['1', '2', '2', '1'], ['a', 'b']), { teams: ['1', '2', '2', '1'], bots: ['a', 'b'] });
assert.deepEqual(sidesAndBots('teams', ['2', '1', '2', '1'], ['a', 'b']), { teams: ['1', '2', '1', '2'], bots: ['b', 'a'] });
assert.deepEqual(sidesAndBots('ffa', ['1', '2', '1'], ['a', 'b']), { teams: ['1', '2', '3'], bots: ['a', 'a'] });

// The lists name bots as the form does.
const house = [{ id: 'flakbot', label: 'FlakBot 53', awbw: 'FlakBot' }, { id: 'greedy', label: 'Greedy' }, { id: 'commanderwars-counterpoint', label: 'Counterpoint' }, { id: 'commanderwars-normal', label: 'Commander Wars Normal' }];
const outside = [{ name: 'juggermaster', awbw: 'JuggerMaster_BOT' }, { name: 'commanderwars', label: 'Commander Wars AI' }, { name: 'other', label: 'Other Bot' }];
for (const [raw, name] of [['juggermaster', 'JuggerMaster_BOT'], ['commanderwars', 'Commander Wars Counterpoint'], ['Counterpoint', 'Commander Wars Counterpoint'],
  ['Commander Wars Normal', 'Commander Wars Normal'], ['FlakBot 53', 'FlakBot 53'], ['flakbot', 'FlakBot 53'], ['FlakBot', 'FlakBot'], ['Greedy', 'Greedy'], ['other', 'Other Bot'], ['gone', 'gone']]) assert.equal(botName(raw, house, outside), name);
assert.equal(botName('juggermaster'), 'JuggerMaster_BOT', 'without the bots list');
assert.equal(botName('commanderwars'), 'Commander Wars Counterpoint');
assert.equal(lineupName({ lineup: ['juggermaster', 'juggermaster'] }, house, outside), 'JuggerMaster_BOT');
assert.equal(lineupName({ lineup: ['FlakBot 53', 'juggermaster'] }, house, outside), 'FlakBot 53 vs JuggerMaster_BOT');
assert.equal(lineupName({ bot: 'juggermaster' }, house, outside), 'JuggerMaster_BOT');
console.log('playtest-format: ok');
