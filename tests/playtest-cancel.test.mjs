// Cancel playtest on a playtest's page (web/map-playtest.js), in a real browser with the API stubbed (playtest-browser.mjs).
import assert from 'node:assert/strict';
import test from 'node:test';
import { PHONE, shot, site, skip } from './playtest-browser.mjs';

const slot = (n, state, more = {}) => ({ n, state, by: null, swap: n % 2 === 1, ...more });
const base = { id: '0123456789', created: 1798000000, games: 4, status: 'running', visibility: 'unlisted', by: 'tester', cos: ['Andy', 'Andy'], rules: { funds: 1000, fog: false }, caveat: '',
  map: { id: 1, name: 'Test Map', width: 20, height: 20, armies: [{ code: 'os', country: 'Orange Star' }, { code: 'bm', country: 'Blue Moon' }] }, feature: { state: 'off' }, report: null,
  slots: [slot(0, 'done', { winner: '1', day: 9 }), slot(1, 'claimed', { live_day: 4 }), slot(2, 'pending'), slot(3, 'pending')] };

async function open(browser, at, start, answer) {
  const p = await (await browser.newContext(PHONE)).newPage();
  const w = { p, now: start, posts: [], dialogs: 0 };
  p.on('dialog', (d) => { w.dialogs++; d.dismiss(); });
  await p.route((u) => u.origin !== at, (r) => r.abort());
  await p.route('**/playtest/api/**', async (r) => {
    const q = r.request();
    if (q.method() !== 'POST') return r.fulfill({ json: w.now });
    w.posts.push([new URL(q.url()).pathname, q.headers()['content-type'], q.headers().origin]);
    return r.fulfill(await answer(w));
  });
  await p.clock.install();
  await p.goto(`${at}/maps/playtest?id=${base.id}`);
  await p.getByRole('heading', { name: 'Test Map playtest' }).waitFor();
  w.button = (name) => p.getByRole('button', { name, exact: true });
  return w;
}

test('asked first, then cancelled', { skip }, () => site(async (browser, at) => {
  const w = await open(browser, at, { ...base, can_cancel: true }, (w) => {
    w.now = { ...base, status: 'cancelled', slots: base.slots.map((s) => (s.state === 'done' ? s : slot(s.n, 'cancelled'))) };
    return { json: { ok: true } };
  });
  await shot(w.p, 'cancel-1');
  await w.button('Cancel playtest').tap();
  await w.p.getByText('Cancel this playtest? The game being played won’t count.').waitFor();
  assert.equal(await w.p.evaluate(() => document.activeElement.textContent), 'Keep it');
  await shot(w.p, 'cancel-2');
  await w.button('Keep it').tap();
  assert.equal(w.posts.length, 0);
  await w.button('Cancel playtest').press('Enter');
  await w.button('Yes, cancel it').focus();
  // The page is drawn again meanwhile: the question stays, and so does the keyboard's place.
  w.now = { ...w.now, slots: base.slots.map((s) => (s.n === 1 ? { ...s, live_day: 5 } : s)) };
  await w.p.clock.runFor(16000);
  await w.p.locator('td.day', { hasText: /^5$/ }).waitFor();
  assert.equal(await w.p.evaluate(() => document.activeElement.textContent), 'Yes, cancel it');
  await w.p.keyboard.press('Enter');
  await w.p.locator('.status-stat', { hasText: 'Canceled' }).waitFor();
  assert.deepEqual(w.posts, [[`/playtest/api/p/${base.id}/cancel`, 'application/json', at]]);
  assert.equal(await w.p.locator('.cancel button').count(), 0);
  assert.equal(await w.p.getByRole('link', { name: 'Replay' }).count(), 1, 'the finished game keeps its replay');
  assert.equal(w.dialogs, 0);
  await shot(w.p, 'cancel-3');
}));

test('only for the requester, and what the relay says is shown', { skip }, () => site(async (browser, at) => {
  const other = await open(browser, at, base, () => ({ json: {} }));
  assert.equal(await other.button('Cancel playtest').count(), 0, 'nor before the relay knows of it');

  const queued = { ...base, status: 'queued', queue_place: 1, can_cancel: true, slots: base.slots.map((s) => slot(s.n, 'pending')) };
  let fail = true;
  const w = await open(browser, at, queued, (w) => {
    if (fail) { fail = false; return { status: 503, json: { error: 'Battle Lab is restarting. Try again in a minute.' } }; }
    w.now = { ...base, status: 'done', slots: base.slots.map((s) => slot(s.n, 'done', { winner: '1', day: 9 })) };
    return { json: { ok: true, message: 'This playtest has already finished.' } };
  });
  await w.button('Cancel playtest').tap();
  assert.equal(await w.p.locator('.cancel span').first().textContent(), 'Cancel this playtest?');
  await w.button('Yes, cancel it').tap();
  await w.p.getByText('Battle Lab is restarting. Try again in a minute.').waitFor();
  await w.button('Yes, cancel it').tap();
  await w.p.getByText('This playtest has already finished.').waitFor();
  await w.p.locator('.status-stat', { hasText: 'Finished' }).waitFor();
  assert.equal(await w.p.locator('.cancel button').count(), 0);
}));
