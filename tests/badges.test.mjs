// The badges' texts and art (web/badges.js), and that they are the ones the relay names (server/badges.py).
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import { author, people, BADGES, art, badgeTexts, isVerified } from '../web/badges.js';

test('the badges of what the relay says: a bot that we run is a WebAssembly module or private, and a repository is no badge', () => {
  const py = readFileSync(new URL('../server/badges.py', import.meta.url), 'utf8').match(/^ORDER = \((.*)\)$/m)[1];
  const keys = (...list) => badgeTexts(list).map(([k]) => k);
  assert.deepEqual(JSON.parse(`[${py}]`), ['hosted', 'proofs', 'committed', 'open', 'web']);
  assert.deepEqual(keys('web', 'open', 'hosted', 'unknown'), ['wasm']);
  assert.deepEqual(keys('hosted', 'committed'), ['private', 'committed']);
  assert.deepEqual(keys('proofs', 'web'), ['proofs']);        // it runs on its author's computer
  assert.deepEqual([undefined, [], ['committed', 'open'], ['hosted'], ['proofs', 'open']].map(isVerified), [false, false, false, true, true]);
  assert.match(badgeTexts(['proofs'], { proven: 6, asked: 7 })[0][2], / 6 of 7 random turns proven\.$/);
});
test('the art', () => {
  for (const [k, b] of Object.entries(BADGES)) {
    assert.ok(b.glyph.length === 11 && b.glyph.every((x) => /^[.#k]{11}$/.test(x)), k);
    assert.equal(Object.values(art(k)).join('').match(/M/g).length, 15 * 15 - 4, k);
  }
});
test('GitHub’s mark is its own file, unchanged', () => {
  const sum = (c) => createHash('sha256').update(readFileSync(new URL(`../web/github-mark-${c}.svg`, import.meta.url))).digest('hex');
  assert.deepEqual(['black', 'white'].map(sum), ['693d7abe6f899646cc2e96856723b45e95f71885a54910b2749f6decdf7e1ee1', 'ccd84c89b1056345608fc3489357f8acc7397e49a3cdc2d418b6c8016911d47b']);
  const sh = readFileSync(new URL('../deploy/web.sh', import.meta.url), 'utf8');
  for (const c of ['black', 'white']) assert.ok(sh.includes(`$HERE/web/github-mark-${c}.svg`));
});

test('whoever submitted a bot isn’t taken for its author', () => {
  const repo = 'https://github.com/NellFan/tank-rush';
  assert.deepEqual([author({ author: 'ann' }), author({}), author({ author: 'ann', submitted: true, repo }), author({ author: 'nellfan', submitted: true, repo }), author({ author: 'ann', submitted: true, repo: 'javascript:x' })],
    ['ann', '', 'NellFan, submitted by ann', 'NellFan', 'submitted by ann']);
});

test('an author is linked by Twitch name, or by GitHub name for a credit of ours', () => {
  const urls = (author, more = {}) => people({ author, ...more }).map(([, u]) => u.replace('https://', '')), repo = 'https://github.com/ann/bot';
  assert.deepEqual(urls('developerj', { own: true }), ['www.twitch.tv/developerj']);
  assert.deepEqual(urls('flakintelligence'), ['www.twitch.tv/flakintelligence']);
  assert.deepEqual(urls('claudepicks'), ['www.twitch.tv/claudepicks']);
  assert.deepEqual(urls('Robosturm and TheMasterCreed (Commander Wars), ported by x'), ['github.com/Robosturm', 'github.com/TheMasterCreed']);
  assert.deepEqual(urls('hevol-awbw'), ['github.com/hevol-awbw']);
  assert.deepEqual(urls('cat', { own: true, submitted: true, repo }), ['github.com/ann', 'www.twitch.tv/cat']);
  assert.deepEqual(urls('Ann', { own: true, submitted: true, repo }), ['www.twitch.tv/Ann']);
  assert.deepEqual(urls('Robosturm', { own: true }), ['www.twitch.tv/Robosturm']);      // a name is no claim to somebody else's GitHub page
  for (const bad of ['a/../b', 'not a login', undefined]) assert.deepEqual(urls(bad, { own: true }), []);
  assert.deepEqual(urls('Somebody Else'), []);
});
