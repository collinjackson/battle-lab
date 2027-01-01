// A side tab that a page hides (Bet, in a game with no market) must really be gone: the rule that lays the tabs out sets
// display, which beats the browser's own [hidden] rule.   node --test tests/hidden-tab.test.mjs
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

test('a hidden side tab is not shown', () => {
  const css = readFileSync(new URL('../web/lab.css', import.meta.url), 'utf8');
  for (const box of ['#panes', '#xpanes']) assert.match(css, new RegExp(`${box} \\.tabs \\[role=tab\\]\\[hidden\\][^{]*\\{ display: none; \\}`));
});
