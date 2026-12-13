// node --test tests/plan.test.mjs: Plan this turn's handoff (web/plan-core.js): the viewer's place
// becomes the turn's start and the steps already played; fog games are refused; the frame address.
import test from 'node:test';
import assert from 'node:assert/strict';
import { planAt, planSrc, PLAN_PAGE } from '../web/plan-core.js';

const sb = (day, fog = false) => ({ day, player: 7, names: { 7: 'a' }, countries: { 7: 'os' }, start: { fog, day, players: [] },
  steps: [{ type: 'move' }, { type: 'fire' }, { type: 'build' }, { type: 'end', next: 8 }] });
const viewer = (turns, at) => ({ at, game: { turns, clamp: (p) => p, stepIndex: (t, k) => [0, 2, 3, 4][k] } });

test("the turn's start and the steps up to the place shown", () => {
  const p = planAt(viewer([sb(1), sb(2)], { turn: 1, k: 1 }), { title: 'A vs B', game: '123', live: true });
  assert.equal(p.day, 2);
  assert.deepEqual(p.steps.map((s) => s.type), ['move', 'fire']);
  assert.equal(p.turn, 2);
  assert.equal(p.step, 1);
  assert.equal(p.live, true);
  assert.deepEqual(p.countries, { 7: 'os' });
  // At the turn's end: every action, never the end itself.
  assert.deepEqual(planAt(viewer([sb(1)], { turn: 0, k: 3 })).steps.map((s) => s.type), ['move', 'fire', 'build']);
  assert.deepEqual(planAt(viewer([sb(1)], { turn: 0, k: 0 })).steps, []);
});

test('fog games are refused', () => {
  assert.throws(() => planAt(viewer([sb(1, true)], { turn: 0, k: 0 })), /Fog/);
});

test('frame address', () => {
  const u = new URL(planSrc({ theme: 'bm', art: 'libaw' }), 'https://x');
  assert.equal(u.pathname, PLAN_PAGE);
  assert.equal(u.searchParams.get('plan'), '1');
  assert.equal(u.searchParams.get('theme'), 'dark');
  assert.equal(u.searchParams.get('art'), 'libaw');
});
