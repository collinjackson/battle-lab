// "What changed?" on /bots (server/version_notes.py), with the relay stubbed. The bots are made up.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import test from 'node:test';
import { PHONE, WEB, shot, site, skip } from './playtest-browser.mjs';

const T = 1798545600, X = '<img src=x onerror=alert(1)> says hi';
const V = (label, note = null) => ({ version: `${label}|`, label, note });
const MODULE = { repo: 'https://github.com/example/tank-rush', tag: 'v1', file: 'tank-rush.wasm', license: 'MIT', commit: 'a'.repeat(40), sha256: 'f'.repeat(64), status: 'passed', why: null };
const bot = (name, more) => ({ name, hidden: false, enabled: true, held: false, state: 'up', key: { hint: 'x7Qa', issued: T }, source: null, contact: null, description: null, picture: null, games: 2, renamed: null, test: null, ladder: null, practice: null, notes: [], ...more });
const mine = (bots, out) => ({ user: { login: 'saturday' }, open: true, max: 3, max_games: 4, max_description: 280, max_note: 300, unwritten: false, modules: true, rated_modules: false, licenses: ['MIT'], ladder: null,
  practice: { per_day: 12, ratings: true }, signup: { operator: 'run@example.iam', per_day: 3 }, bots, ...out });
const PRACTICE = { on: true, rated: true, rating: null, verified: null, commitment: null, proofs: false, today: 0, waits: null, games: 2, version: 'v2' };

for (const [size, view] of [['phone', { ...PHONE, colorScheme: 'light' }], ['wide', { viewport: { width: 1280, height: 900 }, colorScheme: 'dark' }]])
  test(`the box on /bots, ${size}`, { skip }, () => site(async (browser, at) => {
    const c = await browser.newContext(view), p = await c.newPage(), bad = [], posts = [];
    let refuse = false, now = mine([bot('weekend-bot', { practice: PRACTICE, notes: [V('v2'), V('v1', X)], ranked: { id: 'weekend-bot', off: false, blocked: false, in: null, next: null, page: false, held: false, withdrawn: null } }),
      bot('tank-rush', { key: null, module: { playing: MODULE, last: MODULE }, notes: [V('v1', 'Its first one.')] })]);
    p.on('pageerror', (e) => bad.push(e.message)); p.on('dialog', (d) => d.accept());
    await p.route('**/playtest/api/my-bots', (r) => { if (r.request().method() === 'POST') { posts.push(r.request().postDataJSON()); if (refuse) return r.fulfill({ status: 400, json: { error: 'Not that.' } }); } return r.fulfill({ json: now }); });
    await p.route((u) => u.pathname === '/bots', (r) => r.fulfill({ body: readFileSync(join(WEB, 'bots.html'), 'utf8'), contentType: 'text/html' }));
    await p.goto(`${at}/bots`);
    const press = (name) => p.getByRole('button', { name, exact: true }).click(), box = p.getByLabel('What changed?'), fits = async () => assert.ok(await p.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    // A version whose headers had no note: its card asks, and another version can be picked.
    await press('Edit version notes: weekend-bot');
    assert.equal(await box.inputValue(), '');
    await p.locator('select[name=version]').selectOption('v1|'); assert.equal(await box.inputValue(), X);
    await box.fill('x'.repeat(301)); await p.getByText('301 of 300 characters').waitFor(); await press('Save'); assert.equal(posts.length, 0);
    refuse = true; await box.fill('Buys less.'); await press('Save'); await p.getByText('Not that.').waitFor();
    assert.equal(await box.inputValue(), 'Buys less.'); assert.equal(await p.locator('select[name=version]').inputValue(), 'v1|');
    await fits(); await shot(p, `notes-form-${size}`);
    refuse = false; await press('Save');
    await p.getByRole('button', { name: 'Edit version notes: weekend-bot' }).waitFor();
    assert.deepEqual(posts.at(-1), { do: 'note', name: 'weekend-bot', version: 'v1|', note: 'Buys less.' });
    // Where a version starts. It's never needed.
    await press('Commit to this version: weekend-bot'); await p.getByLabel('Commitment').fill('a'.repeat(64)); await box.fill('New opening.'); await press('Commit');
    await p.getByRole('button', { name: 'Commit to this version: weekend-bot' }).waitFor();
    assert.deepEqual(posts.at(-1), { do: 'commit', name: 'weekend-bot', commitment: 'a'.repeat(64), note: 'New opening.' });
    await press('Seal it: weekend-bot'); await p.getByLabel('The two blocks').fill('{}'); await press('Enter');
    await p.getByRole('button', { name: 'Seal it: weekend-bot' }).waitFor(); assert.deepEqual(posts.at(-1), { do: 'enter', name: 'weekend-bot', blocks: '{}' });
    refuse = true; await press('New version: tank-rush'); await box.fill('Captures more.'); await press('Submit version'); await p.getByText('Not that.').waitFor();
    assert.equal(await box.inputValue(), 'Captures more.'); assert.equal(posts.at(-1).note, 'Captures more.'); assert.equal(posts.at(-1).module.note, undefined);
    await p.getByText('What changed in v1: “Its first one.”').waitFor(); await shot(p, `notes-version-${size}`);
    // What an author wrote is only ever text.
    now = mine([bot('weekend-bot', { notes: [V('v1', X)] })]); await p.reload(); await p.getByText(X).waitFor(); assert.equal(await p.locator('#app img').count(), 0);
    now = mine([bot('weekend-bot', { notes: [V(null)] })]); await p.reload(); await p.getByRole('button', { name: 'What changed in this version?: weekend-bot' }).waitFor();
    now = mine([bot('weekend-bot', { notes: [V('v1')] })], { unwritten: true }); await p.reload(); await p.getByText('weekend-bot').first().waitFor(); assert.equal(await p.getByRole('button', { name: /version notes|What changed/ }).count(), 0);
    assert.deepEqual(bad, []);
  }));
