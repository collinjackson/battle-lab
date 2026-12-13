// node --test tests/board.test.mjs: the leaderboard table's HTML (web/board.js): names escaped, the player's row marked.
import test from 'node:test';
import assert from 'node:assert/strict';
import { boardHTML } from '../web/board.js';

test('names are escaped and the player’s row marked', () => {
  const html = boardHTML([{ rank: 1, name: '<img src=x onerror=alert(1)>', day: 12, id: 'a' }, { rank: 2, name: "O'Neil", day: 13, id: 'b' }], { you: 'b' });
  assert.ok(!html.includes('<img'));
  assert.match(html, /&lt;img src=x onerror=alert\(1\)&gt;/);
  assert.match(html, /<tr class="you"><td class="rk">2<\/td><td class="nm">O&#39;Neil<\/td><td class="dy">day 13<\/td>/);
});

test('an empty board invites the first win', () => {
  assert.match(boardHTML([]), /Be the first/);
  // Rank and day are escaped too, whatever the relay sends.
  const odd = boardHTML([{ rank: '<i>', name: 'x', day: '<b>', id: 'c' }]);
  assert.ok(!/<i>|<b>/.test(odd));
});
