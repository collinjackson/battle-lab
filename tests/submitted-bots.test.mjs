// The page of submitted bots (server/submitted_bots.html and .js), in a real browser with the relay stubbed (playtest-browser.mjs)
// and the relay's own headers. The bots are made up.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import test from 'node:test';
import { PHONE, botPages, WEB, shot, site, skip } from './playtest-browser.mjs';

const server = (f) => readFileSync(join(WEB, '../server', f), 'utf8');
const AT = '/playtest/api/admin/bots', CSP = /"Content-Security-Policy": "([^"]+)"/.exec(server('submitted_bots.py'))[1];
const NOW = 1798545600, H = 3600, D = 24 * H;
const bot = (id, name, more = {}) => ({ id, name, was: [], owner: 'pixelpusher', account: true, module: false, source: null, contact: null, created: NOW - 9 * D, seen: null, state: 'down', today: 0, played: 0,
  enabled: true, held: false, hidden: false, blocked: false, deleted: null, key: true, versions: [], playtests: [], ...more });
const version = (id, tag, status, more = {}) => ({ id, repo: 'https://github.com/example/tank-rush', tag, file: 'tank-rush.wasm', license: 'MIT', found: 'MIT', commit: 'ab12cd34'.repeat(5), sha256: 'f'.repeat(64), size: 412000,
  at: NOW - 2 * H, status, why: null, playing: false, retired: false, approved: null, ...more });
const BOTS = [
  bot('b1', 'Sami-Rush', { was: ['robo-98'], source: 'https://github.com/example/sami-rush', contact: 'pixel#1234 on Discord', created: NOW - 3 * H, seen: NOW - 60, state: 'up', today: 6, played: 41, playtests: [{ id: '0123456789', map: 'Caustic Finale', created: 1 }, { id: '0123456788', map: 'Amber Valley', created: 1 }] }),
  bot('b2', 'tank-rush', { module: true, key: false, owner: 'nellfan', state: 'up', created: NOW - 2 * D, today: 2, played: 12, versions: [version('m2', 'v2', 'error', { why: 'The checker isn’t answering. We’ll look into it.' }), version('m1', 'v1', 'passed', { playing: true, at: NOW - 2 * D })] }),
  bot('b3', 'slow-poke', { hidden: true, seen: NOW - 5 * H }),
  bot('b4', 'spam-bot', { owner: 'spammer', enabled: false, held: true, blocked: true, state: 'off' }),
  bot('b5', 'house-pet', { account: false, owner: 'A friend' })];

async function open(browser, at, view, bots, answer = (w) => ({ json: w.now })) {
  const c = await browser.newContext(view), p = await c.newPage();
  const w = { p, now: { now: NOW, since: NOW - D, bots }, posts: [], bad: [] };
  p.on('dialog', (d) => { w.bad.push('dialog'); d.dismiss(); });
  p.on('pageerror', (e) => w.bad.push(e.message));
  p.on('console', (m) => m.type() === 'error' && w.bad.push(m.text()));
  p.on('request', (q) => new URL(q.url()).origin !== at && w.bad.push(q.url()));
  await p.route((u) => u.pathname.startsWith(AT), (r) => {
    const q = r.request(), path = new URL(q.url()).pathname, headers = { 'content-security-policy': CSP };
    if (path === AT) return r.fulfill({ body: server('submitted_bots.html'), contentType: 'text/html', headers });
    if (path === `${AT}/page.js`) return r.fulfill({ body: server('submitted_bots.js'), contentType: 'text/javascript', headers });
    if (q.method() !== 'POST') return r.fulfill({ json: w.now });
    w.posts.push(q.postDataJSON());
    return r.fulfill(answer(w));
  });
  w.card = (name) => p.locator('.bot', { has: p.getByRole('heading', { name, exact: true }) });
  w.go = async () => { await p.goto(at + AT); await p.locator('.chips').waitFor(); };
  await w.go();
  return w;
}
const visit = (w, before) => w.p.evaluate((v) => localStorage.setItem('battle-lab-submitted-bots', JSON.stringify(v)), { before, at: before });

test('what it shows, on a phone and a desktop', { skip }, () => site(async (browser, at) => {
  for (const [name, view] of [['phone', PHONE], ['desktop', { viewport: { width: 1280, height: 900 } }]]) {
    const w = await open(browser, at, view, BOTS);
    assert.equal(await w.p.locator('.tag.new').count(), 0, 'a first visit has nothing to compare with');
    await visit(w, NOW - D);
    await w.go();
    assert.equal(await w.p.locator('.chips').innerText().then((t) => t.replace(/\s+/g, ' ')), 'All 5 New 2 Source link 2 WebAssembly 1 Ranked play 0');
    assert.match(await w.card('Sami-Rush').innerText(), /Online[^]*Source: github.com\/example\/sami-rush[^]*Contact: pixel#1234[^]*Earlier names: robo-98[^]*last seen 1 min ago · 6 games today, 41 in all[^]*Caustic Finale, Amber Valley/);
    assert.match(await w.card('tank-rush').innerText(), /Couldn’t be tested[^]*isn’t answering[^]*Passed its test/);
    assert.equal(await w.card('spam-bot').getByRole('button').allInnerTexts().then(String), 'Hide it,Stop descriptions and pictures,Rename,Unblock account');
    assert.equal(await w.card('house-pet').getByRole('button').allInnerTexts().then(String), 'Turn off,Hide it,Rename');
    for (const a of await w.p.locator('.bot a[href^="https:"]').all()) assert.equal(await a.getAttribute('rel'), 'noopener noreferrer nofollow');
    assert.ok(await w.p.evaluate(() => document.documentElement.scrollWidth <= innerWidth), 'nothing sticks out');
    if (process.env.SHOTS) await w.p.screenshot({ path: join(process.env.SHOTS, `submitted-${name}.png`), fullPage: true });
    await w.p.getByRole('button', { name: 'New 2' }).click();
    assert.equal(await w.p.locator('.bot').count(), 2);
    await w.go();
    assert.equal(await w.p.locator('.tag.new').count(), 2, 'a reload is the same visit');
    assert.deepEqual(w.bad, []);
  }
}));

test('every action asks first, in the page', { skip }, () => site(async (browser, at) => {
  const w = await open(browser, at, PHONE, BOTS, (w) => {
    if (w.posts.length === 2) return { status: 400, json: { error: 'No <b>luck</b>.' } };
    w.now = { ...w.now, bots: w.now.bots.map((b) => (b.id === 'b1' ? { ...b, enabled: false, held: true } : b)) };
    return { json: w.now };
  });
  const card = w.card('Sami-Rush'), btn = (name) => card.getByRole('button', { name });
  await btn('Turn off: Sami-Rush').tap();
  assert.equal(await w.p.evaluate(() => document.activeElement.textContent), 'Cancel');
  await shot(w.p, 'submitted-confirm');
  await btn('Cancel').tap();
  assert.equal(await w.p.evaluate(() => document.activeElement.textContent), 'Turn off');
  assert.equal(w.posts.length, 0);
  await btn('Turn off: Sami-Rush').tap();
  await btn('Turn off').tap();
  await card.getByText('Turned off by Battle Lab').waitFor();
  await btn('Block account: Sami-Rush').tap();
  await card.getByText('Unblocking shows the links again.').waitFor();
  await btn('Block account').tap();
  await w.p.getByText('No <b>luck</b>.').waitFor();
  await w.card('tank-rush').getByRole('button', { name: 'Withdraw: tank-rush v1' }).tap();
  await w.card('tank-rush').getByRole('button', { name: 'Withdraw', exact: true }).tap();
  await w.p.locator('.ask').waitFor({ state: 'detached' });
  assert.deepEqual(w.posts, [{ do: 'off', id: 'b1' }, { do: 'block', id: 'b1' }, { do: 'withdraw', id: 'm1' }]);
  assert.equal(await w.p.getByRole('button', { name: /approve/i }).count(), 0);
}));

test('asking for a proof of a stored turn', { skip }, () => site(async (browser, at) => {
  const game = (more) => ({ game: 'proof-0a1b2c3d4e5f', at: NOW - 5 * H, opponent: 'greedy', result: 'win', turns: [1, 3, 5, 7], drawn: [3, 7], proven: [3, 7], asked: {}, missed: false, state: 'done', commitment: 'c'.repeat(64), ...more });
  const w = await open(browser, at, PHONE, [bot('b1', 'Sami-Rush', { proofs: [game(), game({ game: 'proof-ffff00001111', state: 'due', proven: [] }), game({ game: 'proof-222233334444', missed: true, asked: { 1: { state: 'missed', due: NOW - H } } })] })], (w) => {
    w.now = { ...w.now, bots: [bot('b1', 'Sami-Rush', { proofs: [game({ asked: { 5: { state: 'due', due: NOW + 72 * H } } })] })] };
    return { json: w.now };
  });
  const card = w.card('Sami-Rush');
  assert.match(await card.innerText(), /proof-0a1b2c3d4e5f win against greedy[^]*2 of 4 turns proven · drawn: 3, 7[^]*Missed[^]*turn 1 asked for and not proven/);
  assert.equal(await card.getByRole('button', { name: /Ask for a proof/ }).count(), 2, 'not while its drawn turns are due');
  await card.getByRole('button', { name: 'Ask for a proof: Sami-Rush, proof-0a1b2c3d4e5f' }).tap();
  assert.match(await card.locator('.ask').innerText(), /Its turns: 1, 5\./);
  await card.getByLabel('Turn', { exact: true }).fill('5');
  await shot(w.p, 'submitted-ask-proof');
  await card.locator('.ask .go').tap();
  await card.getByText(/turn 5 asked for, due/).waitFor();
  assert.deepEqual(w.posts, [{ do: 'ask-proof', id: 'proof-0a1b2c3d4e5f', to: '5' }]);
  assert.ok(await w.p.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
  assert.deepEqual(w.bad, []);
}));

test('hostile text in every field is only text', { skip }, () => site(async (browser, at) => {
  const x = '"><img src=x onerror="document.title=\'owned\'"><script>document.title="owned"</script>', js = 'javascript:document.title="owned"';
  const w = await open(browser, at, PHONE, [
    bot('b1"]', x, { was: [x], owner: x, source: js, contact: x, playtests: [{ id: `x&y=${x}`, map: x, created: 1 }], versions: [version('m1"]', x, x, { repo: js, file: x, license: x, found: x, commit: x, why: x })] }),
    bot('b2', 'b2', { account: false, owner: x, source: 'data:text/html,<script>1</script>' }), bot('b3', 'b3', { source: 'http://example.com/a' })]);
  await w.p.locator('button', { hasText: 'Turn off' }).first().tap();
  await w.p.locator('.ask .no').tap();
  assert.equal(await w.p.title(), 'Battle Lab · Submitted bots');
  assert.equal(await w.p.locator('#app img, #app script, #app [onerror]').count(), 0);
  for (const h of await w.p.locator('#app a').evaluateAll((all) => all.map((a) => a.href))) assert.ok(h.startsWith('https://www.twitch.tv/') || h.startsWith(`${at}/maps/playtest?id=`), h);
  assert.ok((await w.p.locator('.bot').first().innerText()).includes(x), 'shown as written');
  assert.ok(await w.p.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
  assert.deepEqual(w.bad, []);
}));

test('renaming a bot', { skip }, () => site(async (browser, at) => {
  const why = 'Sami-Rush has a game being played or waiting. Rename it when its playtests are done.';
  const w = await open(browser, at, PHONE, BOTS, (w) => {
    if (w.posts.length === 1) return { status: 400, json: { error: why } };
    w.now = { ...w.now, bots: w.now.bots.map((b) => (b.id === 'b1' ? { ...b, name: 'Sami-Fast', was: ['sami-rush', ...b.was] } : b)) };
    return { json: w.now };
  });
  await w.p.getByRole('button', { name: 'Rename: Sami-Rush' }).tap();
  const name = w.p.getByLabel('New name');
  assert.equal(await name.inputValue(), 'Sami-Rush');
  await name.fill('Sami-Fast');
  await name.press('Enter');
  assert.equal(w.posts.length, 0, 'only the button renames');
  await shot(w.p, 'submitted-rename');
  await w.p.locator('.ask').getByRole('button', { name: 'Rename' }).tap();
  await w.p.locator('.ask').getByText(why).waitFor();
  assert.equal(await name.inputValue(), 'Sami-Fast', 'what was typed stays');
  await w.p.locator('.ask').getByRole('button', { name: 'Rename' }).tap();
  await w.card('Sami-Fast').getByText('Earlier names: sami-rush, robo-98').waitFor();
  assert.deepEqual(w.posts, [1, 2].map(() => ({ do: 'rename', id: 'b1', to: 'Sami-Fast' })));
}));

test('the owner sees that Battle Lab renamed their bot', { skip }, () => site(async (browser, at) => {
  const p = await (await browser.newContext(PHONE)).newPage();
  const b = { name: 'Tank-Rush', hidden: false, enabled: true, held: false, state: 'down', key: { hint: 'abcd', issued: NOW }, test: null, games: 1, source: null, contact: null, created: NOW };
  await p.route((u) => u.origin !== at, (r) => r.abort());
  await p.route('**/playtest/api/my-bots', (r) => r.fulfill({ json: { user: { login: 'ann' }, open: true, max: 3, max_games: 4, modules: false, licenses: [], bots: [{ ...b, renamed: { from: 'robodevj-098', at: NOW } }, { ...b, name: 'other', renamed: null }] } }));
  await botPages(p);
  await p.goto(`${at}/bots/Tank-Rush`);
  await p.getByText(/^Battle Lab renamed it from robodevj-098 on Dec \d+, 2026\.$/).waitFor();
  assert.equal(await p.getByText('Battle Lab renamed it').count(), 1);
}));

test('a version’s note can be cleared', { skip }, () => site(async (browser, at) => {
  const X = '<img src=x onerror=alert(1)>', w = await open(browser, at, PHONE, [bot('b1', 'Sami-Rush', { notes: [{ version: 'v2|abc', name: 'Thrifty', label: 'v2', note: X }, { version: '|', name: null, label: null, note: 'Old.' }] })]);
  await w.p.getByText(`v2, called Thrifty: ${X}`).waitFor(); assert.equal(await w.p.locator('img[src=x]').count(), 0);
  await w.p.getByRole('button', { name: 'Clear note: Sami-Rush v2' }).click();
  await w.p.locator('.ask').getByRole('button', { name: 'Clear note' }).click();
  await w.p.locator('.ask').waitFor({ state: 'detached' });
  assert.deepEqual(w.posts.at(-1), { do: 'clear-note', id: 'b1', to: 'v2|abc' }); assert.deepEqual(w.bad, []);
}));
