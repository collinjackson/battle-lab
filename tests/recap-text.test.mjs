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
// More than 4 sides: teams and free-for-all players counted, not a name each.
const ffa = { players: [...'abcd'].map((n) => ({ ...P(n, 'A'), brain: 'search AI' })).concat([...'efghi'].map((n, i) => ({ ...P(n, 'BCDEF'[i]), brain: 'learned AI' }))),
  result: 'a, b, c and d win.', reason: 'Day limit (30): most properties' };
assert.equal(matchup(ffa), 'Team of 4 vs 5 free-for-all');
assert.equal(roster(ffa), 'Team A: a (Sami) & b (Sami) & c (Sami) & d (Sami)\nFree-for-all: e (Sami), f (Sami), g (Sami), h (Sami), i (Sami)');
assert.equal(outcome(ffa), 'Team A wins \u00b7 day limit, most properties');
console.log('recap-text ok');

// The house bots go by their names.
{
  const { brainLabel } = await import('../web/recap-text.js');
  assert.deepEqual(['search AI', 'learned AI', 'greedy AI', 'FlakBot', 'hosted'].map(brainLabel), ['FlakBot', 'FlakBot 13', 'Greedy', 'FlakBot', 'Hosted AI']);
}
// The open ports go by short names; who made them is in the link and its tooltip.
{ const R = await import('../web/recap-text.js');
  for (const [raw, name, by] of [['JakeMan · DefendPeace port', 'JakeMan', 'ThislsAUsername'], ['Counterpoint · CW port', 'Counterpoint', 'TheMasterCreed'], ['Commander Wars AI · port', 'CW Normal', 'Robosturm']]) {
    assert.equal(R.brainLabel(raw), name); const tag = R.brainTag(raw);
    assert.ok(tag.includes(`>${name}</a>`) && tag.includes('href="https://github.com/collinjackson/') && tag.includes(by) && R.brainInfo(raw)); } }
// FlakBot was FlakBot 53 until January 2027; FlakBot 13 is another bot.
{ const { brainLabel } = await import('../web/recap-text.js');
  assert.deepEqual(['FlakBot 53', 'flakbot 53', 'FlakBot', 'FlakBot 13', 'FlakBot 530'].map(brainLabel), ['FlakBot', 'FlakBot', 'FlakBot', 'FlakBot 13', 'FlakBot 530']); }
// A name that changed after the page was made comes from the relay, and is kept for the next page.
{
  const { brainLabel, askNames } = await import('../web/recap-text.js?names');
  const kept = new Map(), store = { getItem: (k) => kept.get(k) ?? null, setItem: (k, v) => kept.set(k, v) };
  await askNames(async () => { throw new Error('away'); }, store);
  assert.equal(brainLabel('search AI'), 'FlakBot');
  await askNames(async () => ({ ok: true, json: async () => ({ search: 'Boom', 'search ai': 'Boom', flakbot: 'Boom', bad: { a: 1 } }) }), store);
  assert.deepEqual(['search AI', 'FlakBot', 'FlakBot 13'].map(brainLabel), ['Boom', 'Boom', 'FlakBot 13']);
  const next = await import('../web/recap-text.js?next');
  await next.askNames(async () => ({ ok: false }), store);
  assert.equal(next.brainLabel('search'), 'Boom');
}
// Where storage is blocked, even reading localStorage throws: the names are asked for all the same.
{
  const { brainLabel, askNames } = await import('../web/recap-text.js?blocked');
  const was = Object.getOwnPropertyDescriptor(globalThis, 'localStorage');
  Object.defineProperty(globalThis, 'localStorage', { configurable: true, get() { throw new Error('SecurityError'); } });
  try {
    await askNames(async () => ({ ok: true, json: async () => ({ search: 'Boom' }) }));
  } finally { if (was) Object.defineProperty(globalThis, 'localStorage', was); else delete globalThis.localStorage; }
  assert.equal(brainLabel('search'), 'Boom');
}
