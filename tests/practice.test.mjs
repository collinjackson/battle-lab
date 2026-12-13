// node --test tests/practice.test.mjs: the Practice page's frame address (web/practice-frame.js):
// libaw's practice page with Battle Lab's theme scheme and tileset, and only CO names passed on.
import test from 'node:test';
import assert from 'node:assert/strict';
import { practiceSrc, PRACTICE_PAGE } from '../web/practice-frame.js';

const params = (src) => { assert.ok(src.startsWith(`${PRACTICE_PAGE}?`)); return new URL(src, 'https://x').searchParams; };

test('host mode, theme scheme and tileset', () => {
  const p = params(practiceSrc());
  assert.equal(p.get('host'), '1');
  assert.equal(p.get('theme'), 'auto');
  assert.equal(p.get('art'), 'awbw');
  assert.equal(params(practiceSrc({ theme: 'bm', art: 'libaw' })).get('theme'), 'dark');
  assert.equal(params(practiceSrc({ theme: 'yc' })).get('theme'), 'light');
  assert.equal(params(practiceSrc({ theme: 'army' })).get('theme'), 'auto');
  assert.equal(params(practiceSrc({ art: 'evil' })).get('art'), 'awbw');
});

test('CO names from the page address, nothing else', () => {
  const p = params(practiceSrc({ search: '?practice=1&co=Max&target_co=No%20CO&embed=1&x=<script>' }));
  assert.equal(p.get('co'), 'Max');
  assert.equal(p.get('target_co'), 'No CO');
  assert.equal(p.get('embed'), null);
  assert.equal(p.get('x'), null);
  assert.equal(params(practiceSrc({ search: '?co=%3Cimg%3E' })).get('co'), null);
});

test('the editor map and the animation setting reach the frame', async () => {
  const { practiceSrc } = await import('../web/practice-frame.js');
  const u = new URL(practiceSrc({ search: '?practice=1&map=editor', anim: false }), 'https://x');
  assert.equal(u.searchParams.get('map'), 'editor');
  assert.equal(u.searchParams.get('anim'), '0');
});
