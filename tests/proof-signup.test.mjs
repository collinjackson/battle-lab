// "Enter with proofs" on /bots (web/bots.js). It needs a browser (playtest-browser.mjs); the relay is stubbed.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import test from 'node:test';
import { PHONE, WEB, shot, site, skip } from './playtest-browser.mjs';

const C = 'a'.repeat(64), T = 1798545600, soon = Math.floor(Date.now() / 1000) + 86400;
const mine = (proof, on = true) => ({ user: { login: 'saturday' }, open: true, max: 3, max_games: 4, modules: false, licenses: [], ladder: null, practice: null, league: false, signup: null, proofs: on,
  bots: [{ name: 'weekend-bot', hidden: false, enabled: true, held: false, state: 'up', key: { hint: 'x7Qa', issued: T }, source: null, contact: null, games: 1, renamed: null, test: null, ladder: null, practice: null, ranked: null, proof }] });
const due = (more = {}) => ({ in: null, next: { commitment: C, expires: soon, over: false, why: null, ...more } });

test('registering, proving, entered', { skip }, () => site(async (browser, at) => {
  const c = await browser.newContext(PHONE), p = await c.newPage(), bad = [], got = [];
  p.on('pageerror', (e) => bad.push(e.message));
  let now = mine({ in: null, next: null }), sent = 0;
  await p.route((u) => u.pathname === '/bots', (r) => r.fulfill({ body: readFileSync(join(WEB, 'bots.html'), 'utf8'), contentType: 'text/html' }));
  await p.route('**/playtest/api/**', (r) => {
    const q = r.request(), path = new URL(q.url()).pathname;
    if (path.endsWith('/proof')) { got.push([q.headers()['content-type'], q.postDataBuffer().length]); now = ++sent === 1 ? mine(due({ why: 'That proof doesn’t hold.' })) : mine({ in: { commitment: C, at: T }, next: null }); }
    else if (q.method() === 'POST') { got.push(q.postDataJSON()); now = mine(due()); }
    return r.fulfill({ json: now });
  });
  const fits = async () => assert.ok(await p.evaluate(() => document.documentElement.scrollWidth <= innerWidth), 'the page is wider than the screen');
  await p.goto(`${at}/bots`);
  const box = p.locator('.proof');
  await box.getByRole('button', { name: 'Enter with proofs' }).tap();
  await p.getByText('To prove a turn you need Linux and an NVIDIA GPU with 24 GB').waitFor();
  await p.getByText('releases/latest/download/zk-bot-linux').waitFor();
  await fits(); await shot(p, 'proof-form');
  await p.getByLabel('Commitment', { exact: true }).fill(C);
  await p.getByRole('button', { name: 'Get a turn to prove' }).tap();
  await box.getByText('Proof due by').waitFor();
  assert.equal(await box.getByRole('link', { name: 'Download the turn' }).getAttribute('href'), '/playtest/api/my-bots/turn?name=weekend-bot');
  await fits(); await shot(p, 'proof-due');
  const up = box.getByLabel('Upload turn.proof');
  await up.setInputFiles({ name: 'big', mimeType: 'application/octet-stream', buffer: Buffer.alloc(600 * 1024) });
  await p.getByText('That file is over 512 KB').waitFor();
  await up.setInputFiles({ name: 'turn.proof', mimeType: 'application/octet-stream', buffer: Buffer.from('nope') });
  await box.getByText('That proof doesn’t hold.').waitFor();
  await up.setInputFiles({ name: 'turn.proof', mimeType: 'application/octet-stream', buffer: Buffer.from('proof') });
  await box.getByText('Entered. Commitment').waitFor();
  await box.getByText('Rated games for bots with proofs aren’t open yet.').waitFor();
  assert.doesNotMatch(await box.innerText(), /verified|ranked/i);
  assert.deepEqual(got, [{ do: 'prove', name: 'weekend-bot', commitment: C }, ['application/octet-stream', 4], ['application/octet-stream', 5]]);
  await fits(); await shot(p, 'proof-entered');
  assert.deepEqual(bad, []);
}));

test('rated games are open, and turns to prove', { skip }, () => site(async (browser, at) => {
  const p = await (await browser.newContext(PHONE)).newPage(), d = mine({ in: { commitment: C, at: T }, next: null }), bad = [];
  p.on('pageerror', (e) => bad.push(e.message));
  Object.assign(d, { proof_games: true });
  d.bots[0].owed = [{ game: 'proof-0a1b2c3d4e5f', turn: 18, asked: false, due: soon }, { game: 'proof-ffff00001111', turn: 3, asked: true, due: soon + 3600 }];
  await p.route((u) => u.pathname === '/bots', (r) => r.fulfill({ body: readFileSync(join(WEB, 'bots.html'), 'utf8'), contentType: 'text/html' }));
  await p.route('**/playtest/api/**', (r) => r.fulfill({ json: d }));
  await p.goto(`${at}/bots`);
  await p.getByText('Turns to prove').waitFor();
  const text = await p.locator('.verify').innerText();
  assert.match(text, /Turn 18 of proof-0a1b2c3d4e5f, by [^\n(]*\n[^]*Turn 3 of proof-ffff00001111, by .*\(Battle Lab asked for it\)[^]*\.\/zk-bot prove BOT\.wasm[^]*\.\/zk-bot play BOT\.wasm/);
  assert.doesNotMatch(text, /target\/release/);
  assert.doesNotMatch(text, /aren’t open yet/);
  assert.ok(await p.evaluate(() => document.documentElement.scrollWidth <= innerWidth), 'the page is wider than the screen');
  await shot(p, 'proof-owed');
  assert.deepEqual(bad, []);
}));

test('nothing about it while it is closed', { skip }, () => site(async (browser, at) => {
  const p = await (await browser.newContext(PHONE)).newPage();
  await p.route((u) => u.pathname === '/bots', (r) => r.fulfill({ body: readFileSync(join(WEB, 'bots.html'), 'utf8'), contentType: 'text/html' }));
  await p.route('**/playtest/api/**', (r) => r.fulfill({ json: mine({ in: null, next: null }, false) }));
  await p.goto(`${at}/bots`);
  await p.getByText('Test connection').waitFor();
  assert.equal(await p.getByText(/proof/i).count(), 0);
}));
