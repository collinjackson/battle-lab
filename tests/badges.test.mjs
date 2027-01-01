// The badges' texts and art (web/badges.js), and that they are the ones the relay names (server/badges.py).
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import { BADGES, art, badgeTexts, isVerified } from '../web/badges.js';

test('the same badges, in the same order, as the relay', () => {
  const py = readFileSync(new URL('../server/badges.py', import.meta.url), 'utf8').match(/^ORDER = \((.*)\)$/m)[1];
  assert.deepEqual(Object.keys(BADGES), JSON.parse(`[${py}]`));
  assert.deepEqual(badgeTexts(['open', 'hosted', 'unknown']).map(([k]) => k), ['hosted', 'open']);
  assert.deepEqual([undefined, [], ['committed', 'open'], ['hosted'], ['proofs', 'open']].map(isVerified), [false, false, false, true, true]);
  assert.match(badgeTexts(['proofs'], { proven: 6, asked: 7 })[0][2], / 6 of 7 random turns proven\.$/);
});
test('the art', () => {
  for (const [k, b] of Object.entries(BADGES)) {
    assert.ok(b.glyph.length === 11 && b.glyph.every((x) => /^[.#o]{11}$/.test(x)), k);
    assert.equal(Object.values(art(k)).join('').match(/M/g).length, 15 * 15 - 4, k);
  }
});
