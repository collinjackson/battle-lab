// Your bots (web/bots.js): the list (/bots), the form (/bots/new), and a bot's own page as its owner sees it (/bots/NAME). The relay is stubbed and the bots are made up.
import assert from 'node:assert/strict';
import test from 'node:test';
import { PHONE, botPages, shot, site, skip } from './playtest-browser.mjs';

const T = 1798545600, DARK = { colorScheme: 'dark' }, WIDE = { viewport: { width: 1280, height: 900 } }, hx = (c) => c.repeat(64), soon = Math.floor(Date.now() / 1000) + 86400;
const P0 = { on: false, rated: false, rating: null, verified: null, commitment: null, proofs: false, today: 0, waits: null, games: 0, version: null };
const ON = { ...P0, on: true, rated: true, rating: { rating: 1612, pm: 74, games: 51, placement: null, provisional: false } }, RK = { id: 'weekend-bot', off: false, blocked: false, held: false, waits: null, page: false, in: null, next: null, withdrawn: null };
const MODULE = { repo: 'https://github.com/example/tank-rush', tag: 'v1', file: 'tank-rush.wasm', license: 'MIT', commit: 'a'.repeat(40), sha256: hx('f'), status: 'passed', why: null };
const bot = (name, more) => ({ name, hidden: false, enabled: true, held: false, state: 'up', key: { hint: 'x7Qa', issued: T }, source: null, repo: null, contact: null, description: null, picture: null, games: 1, renamed: null, test: null, ladder: null, practice: P0, ranked: { ...RK, id: name }, proof: { in: null, next: null }, owed: [], notes: [], ...more });
const mine = (bots, out) => ({ user: { login: 'saturday' }, open: true, max: 5, max_games: 4, max_description: 280, max_note: 300, max_title: 30, unwritten: false, modules: true, finds_license: true, licenses: ['MIT'], ladder: null, practice: { per_day: 12 }, rated_modules: true, league: false,
  signup: { operator: 'run@example.iam', per_day: 3 }, proofs: true, proof_games: true, bots, ...out });
const OUT = mine([], { user: null, signup: null, proofs: false });
const profile = (name, more) => ({ ours: false, hidden: false, mine: true, own: true, submitted: false, name, author: 'saturday', about: null, picture: null, source: null, state: 'up', playing: true, verified: null, pick: name, badges: ['committed'], version: null, commitment: null, rating: null, versions: [], parts: [], playtests: [], ...more });

/** now: what my-bots answers, or a function of a change. */
async function open(browser, at, path, now, { profiles = {}, view = PHONE, rows = [] } = {}) {
  const c = await browser.newContext({ ...view, ...DARK }), p = await c.newPage(), w = { p, now, bad: [], posts: [], asked: [] };
  p.on('pageerror', (e) => w.bad.push(e.message)); p.on('dialog', (d) => d.accept());
  await p.route('**/playtest/api/**', (r) => {
    const q = r.request(), u = new URL(q.url()).pathname;
    if (u.endsWith('/ratings.json')) return r.fulfill({ json: { rows } });
    w.asked.push(u);
    if (q.method() !== 'POST') return r.fulfill({ json: w.now });
    w.posts.push(q.postDataJSON());
    const d = w.answer(w.posts.at(-1));
    if (!d.error) { const { key, notice, ...rest } = d; w.now = rest; }
    return r.fulfill({ status: d.error ? 400 : 200, json: d });
  });
  await botPages(p, profiles);
  await p.goto(at + path);
  return w;
}
const fits = async (p) => assert.ok(await p.evaluate(() => document.documentElement.scrollWidth <= innerWidth), 'the page is wider than the screen');
const path = (p) => p.evaluate(() => location.pathname + location.hash);
const tabs = (p) => p.locator('.bot-tabs a').allInnerTexts();

test('the list', { skip }, () => site(async (browser, at) => {
  const bots = [bot('weekend-bot', { practice: ON }), bot('tank-rush', { key: null, module: { playing: MODULE, last: { ...MODULE, tag: 'v2', sha256: hx('e'), status: 'failed', why: 'Too slow.' } } }), bot('night-owl', { state: 'down', hidden: true, practice: { ...ON, rating: { rating: null, pm: null, placement: [3, 6] } } }),
    bot('prover', { proof: { in: { commitment: hx('a'), at: T }, next: null }, owed: [{ game: 'g', turn: 3, asked: false, due: soon }] }), bot('secret', { private: true, key: null, ranked: { ...RK, id: 'secret', next: { version: 1, state: 'failed', reason: 'Out of time.' } } })];
  const rows = [{ name: 'weekend-bot', page: '/bots/weekend-bot', badges: ['committed'], rating: 1650, pm: 70 }, { name: 'tank-rush', page: '/bots/tank-rush', badges: ['hosted', 'web'], rating: 1498, pm: 91 }];
  for (const [size, view] of [['phone', PHONE], ['wide', WIDE]]) {
    const { p, bad } = await open(browser, at, '/bots', mine(bots, { max: 9 }), { view, rows, profiles: { 'weekend-bot': profile('weekend-bot') } }), li = p.locator('.bot-list li');
    await li.first().waitFor();
    const text = (await li.allInnerTexts()).map((t) => t.replace(/\s+/g, ' '));
    assert.match(text[0], /^W weekend-bot Online 1650 ±70$/); assert.match(text[1], /tank-rush Online Version v2 failed its checks\. 1498 ±91$/);
    assert.match(text[2], /night-owl Offline Hidden It’s offline, so it gets no rated games\. 3 of 6 games$/); assert.match(text[3], /prover Online A turn to prove by /); assert.match(text[4], /secret Not playing yet Version 1 failed its test\.$/);
    assert.equal(await li.nth(1).getByRole('button', { name: /^WebAssembly/ }).count(), 1);
    assert.equal(await p.locator('form').count(), 0); assert.equal(await p.getByText('null').count(), 0);
    assert.equal(await p.getByRole('link', { name: 'Create bot' }).getAttribute('href'), '/bots/new');
    const name = p.getByRole('link', { name: 'weekend-bot', exact: true }), line = () => name.evaluate((e) => getComputedStyle(e).textDecorationLine);
    assert.equal(await line(), 'none'); await name.hover(); if (size === 'wide') assert.equal(await line(), 'underline');
    await fits(p); await shot(p, `your-bots-${size}`);
    assert.equal(await p.getByRole('link', { name: 'Version v2 failed its checks.' }).getAttribute('href'), '/bots/tank-rush#versions');
    // The whole row opens it, Back returns, and a reload stays.
    const box = await li.first().boundingBox(); await p.mouse.click(box.x + box.width - 20, box.y + box.height / 2);
    await p.waitForURL(`${at}/bots/weekend-bot`); await p.getByRole('link', { name: 'Settings', exact: true }).click(); await p.getByText('Ends in x7Qa').waitFor();
    await p.reload(); await p.getByText('Ends in x7Qa').waitFor();
    await p.goBack(); await p.goBack(); await li.first().waitFor(); assert.equal(await path(p), '/bots');
    assert.deepEqual(bad, []);
  }
  const one = await open(browser, at, '/bots', mine([bot('weekend-bot')]));
  await one.p.locator('.bot-list li').waitFor(); assert.equal(await path(one.p), '/bots');
}));

test('no bots, or signed out: the form, and Back still works', { skip }, () => site(async (browser, at) => {
  for (const now of [mine([]), OUT]) {
    const { p, bad } = await open(browser, at, '/league.html', now);
    await p.evaluate(() => { location.href = '/bots?signin=failed#sealed-bots'; });
    await p.waitForURL(`${at}/bots/new?signin=failed#sealed-bots`);
    await p.getByText('Twitch sign-in didn’t go through. Try again.').waitFor();
    assert.ok(await p.locator('#private').evaluate((e) => e.open && e.parentElement.open));
    await p.goBack(); assert.equal(await path(p), '/league.html'); assert.deepEqual(bad.filter((x) => !/league/.test(x)), []);
  }
  const { p } = await open(browser, at, '/bots/new', OUT);
  await p.context().grantPermissions(['clipboard-read', 'clipboard-write']);
  const ask = 'Read https://battlelab.tv/llms.txt and help me get my bot playing on Battle Lab.';
  assert.equal(await p.locator('.prompt code').innerText(), ask); await p.getByRole('button', { name: 'Copy the prompt' }).click(); await p.getByRole('status').filter({ hasText: 'Copied' }).waitFor({ state: 'attached' });
  assert.equal(await p.evaluate(() => navigator.clipboard.readText()), ask); await fits(p);
  const to = (name) => p.getByRole('link', { name }).getAttribute('href');
  assert.equal(await to('Sign in to your bots'), '/auth/twitch/start?back=%2Fbots'); assert.equal(await to('Sign in with Twitch to add a bot'), '/auth/twitch/start?back=%2Fbots%2Fnew');
  assert.equal(await p.locator('form').count(), 0); await fits(p); await shot(p, 'bots-new-signed-out');
}));

test('adding one: the shortest path first', { skip }, () => site(async (browser, at) => {
  const w = await open(browser, at, '/bots/new', mine([])), { p } = w;
  await p.getByRole('button', { name: 'Add and get its key' }).waitFor();
  assert.equal(await p.locator('form:visible').count(), 1); assert.equal(await p.getByText('WebAssembly', { exact: true }).isVisible(), false);
  w.answer = () => ({ error: 'Another bot has that name.' });
  await p.getByLabel(/^Name/).fill('New-Bot'); await p.getByLabel(/open source/).fill('https://github.com/you/new-bot');
  await p.getByRole('button', { name: 'Add and get its key' }).click(); await p.getByText('Another bot has that name.').waitFor();
  assert.equal(await p.getByLabel(/open source/).inputValue(), 'https://github.com/you/new-bot');
  w.answer = (b) => ({ ...mine([bot(b.name)]), key: 'KEY-1' });
  await p.getByRole('button', { name: 'Add and get its key' }).click(); await p.getByText('KEY-1').waitFor(); await fits(p); await shot(p, 'bots-new-key');
  await p.getByRole('button', { name: 'Done' }).click(); await p.waitForURL(`${at}/bots/New-Bot#settings`);
  await p.getByRole('button', { name: 'Test connection: New-Bot' }).waitFor(); assert.equal(await p.getByText('KEY-1').count(), 0); assert.deepEqual(w.bad, []);

  // Private code: what was typed above comes along, and the next step is its form, on its own page.
  const s = await open(browser, at, '/bots/new', mine([]));
  await s.p.getByLabel(/^Name/).fill('secret'); await s.p.getByText('Get verified (optional)').click(); assert.equal(await s.p.locator('form:visible').count(), 1);
  await s.p.locator('#private summary').click(); const box = s.p.locator('#private form'); assert.equal(await box.getByLabel(/^Name/).inputValue(), 'secret');
  s.answer = (b) => ({ ...mine([bot(b.name, { private: true, key: null, ranked: { ...RK, id: b.name } })]), key: 'KEY-2' });
  await box.getByRole('button', { name: 'Add it' }).click(); await s.p.waitForURL(`${at}/bots/secret#private`); await s.p.getByLabel('The two blocks').waitFor();
  assert.deepEqual(s.posts, [{ do: 'add', name: 'secret', hidden: false, contact: '', private: true }]); assert.equal(await s.p.getByText('KEY-2').count(), 0); await fits(s.p); assert.deepEqual(s.bad, []);

  // Added, but its module wasn't taken: what was typed stays, to send again.
  const m = await open(browser, at, '/bots/new#open-source-bots-that-run-here', mine([])), f = m.p.locator('#webassembly form');
  for (const [l, t] of [['Name (letters', 'tank-rush'], ['Public GitHub', 'https://github.com/example/tank-rush'], ['Release tag', 'v9'], ['The .wasm', 'tank-rush.wasm']]) await f.getByLabel(l).fill(t);
  const empty = bot('tank-rush', { key: null, module: { playing: null, last: null } });
  m.answer = (b) => (b.do === 'add' ? { ...mine([empty]), notice: 'There is no release v9.' } : mine([{ ...empty, module: { playing: null, last: { ...MODULE, status: 'queued', ahead: 0 } } }]));
  await f.getByRole('button', { name: 'Submit for checks' }).click(); await m.p.getByText('There is no release v9.').waitFor();
  assert.equal(await m.p.getByLabel('Release tag').inputValue(), 'v9'); await m.p.getByLabel('Release tag').fill('v1'); await m.p.getByRole('button', { name: 'Submit version' }).click();
  await m.p.waitForURL(`${at}/bots/tank-rush#versions`); await m.p.getByText(/waiting for its checks/).first().waitFor(); assert.deepEqual(m.bad, []);

  // Full, or closed: no form.
  const full = await open(browser, at, '/bots/new', mine([bot('a1'), bot('a2')], { max: 2 })); await full.p.getByText('You have 2 bots, the most').waitFor(); assert.equal(await full.p.locator('form').count(), 0);
}));

test('a bot’s page, for its owner and for everyone else', { skip }, () => site(async (browser, at) => {
  const b = bot('weekend-bot', { contact: 'saturday on Discord', practice: ON }), d = profile('weekend-bot');
  const w = await open(browser, at, '/bots/weekend-bot', mine([b, bot('other')]), { profiles: { 'weekend-bot': d } }), { p } = w;
  await p.getByText('No games yet.').waitFor(); assert.deepEqual(await tabs(p), ['Results', 'Versions', 'Ranked', 'Settings']);
  assert.equal(await p.getByRole('link', { name: '← Your bots' }).getAttribute('href'), '/bots');
  await p.getByRole('link', { name: 'Edit profile' }).click(); await p.getByText('We can reach you at: saturday on Discord (private)').waitFor();
  w.answer = (x) => (x.to === 'bad' ? { error: 'Pick another name.' } : mine([{ ...b, name: 'Best-Bot' }, bot('other')]));
  await p.getByRole('button', { name: 'Rename: weekend-bot' }).click(); await p.getByLabel(/^New name/).fill('bad'); await p.getByRole('button', { name: 'Rename', exact: true }).click(); await p.getByText('Pick another name.').waitFor();
  await p.getByLabel(/^New name/).fill('Best-Bot'); await p.getByRole('button', { name: 'Rename', exact: true }).click(); await p.getByRole('heading', { name: 'Best-Bot' }).waitFor(); assert.equal(await path(p), '/bots/Best-Bot#settings');
  w.answer = () => ({ ...w.now, key: 'KEY-3' }); await p.getByRole('button', { name: 'Replace key: Best-Bot' }).click(); await p.getByText('KEY-3').waitFor(); await p.getByRole('button', { name: 'Done' }).click(); assert.equal(await p.getByText('KEY-3').count(), 0);
  w.answer = () => mine([bot('other')]); await p.getByRole('button', { name: 'Delete: Best-Bot' }).click(); await p.waitForURL(`${at}/bots`); await p.locator('.bot-list li').waitFor(); assert.deepEqual(w.bad, []);

  // Somebody else: nothing of the owner's, and the relay isn't asked for it.
  const other = await open(browser, at, '/bots/weekend-bot#settings', mine([b]), { profiles: { 'weekend-bot': { ...d, mine: false } } });
  await other.p.getByRole('heading', { name: 'weekend-bot' }).waitFor(); assert.equal(await other.p.locator('.bot-tabs, .own').count(), 0); assert.equal(await other.p.getByText(/Discord|x7Qa|Edit/).count(), 0);
  assert.deepEqual(other.asked, []); assert.deepEqual(other.bad, []);
  // One that Battle Lab turned off has no public page; its owner still gets theirs.
  const held = await open(browser, at, '/bots/weekend-bot', mine([{ ...b, held: true }])); await held.p.getByText('Turned off by Battle Lab').waitFor(); await held.p.getByRole('link', { name: 'Settings', exact: true }).click(); await held.p.getByRole('button', { name: 'Delete: weekend-bot' }).waitFor();
  const none = await open(browser, at, '/bots/nobody', mine([b])); await none.p.getByText('There is no public bot by that name.').waitFor(); assert.equal(await none.p.getByRole('link', { name: 'Sign in' }).count(), 0);
  const out = await open(browser, at, '/bots/weekend-bot', OUT); assert.equal(await out.p.getByRole('link', { name: 'Sign in' }).getAttribute('href'), '/auth/twitch/start?back=%2Fbots');
}));

test('verification: one line, its ways, and what is under way', { skip }, () => site(async (browser, at) => {
  const profiles = { 'weekend-bot': profile('weekend-bot') }, go = (hash, more) => open(browser, at, `/bots/weekend-bot${hash}`, mine([bot('weekend-bot', { practice: ON, ...more })]), { profiles });
  const { p, bad } = await go('#ranked'), line = p.locator('details.verify > summary');
  assert.match(await line.innerText(), /^Get verified \(optional\)/); assert.equal(await line.getByRole('button', { name: /^Committed/ }).count(), 1);
  for (const t of ['WebAssembly', 'Private', 'Proofs']) assert.equal(await p.getByText(t, { exact: true }).isVisible(), false);
  await p.getByText('Get verified (optional)').click();
  for (const t of ['WebAssembly', 'Private', 'Proofs']) assert.equal(await p.getByText(t, { exact: true }).isVisible(), true);
  assert.equal(await p.locator('.verify form').count(), 0); assert.equal(await p.getByRole('link', { name: 'Add it as a new bot' }).getAttribute('href'), '/bots/new#webassembly');
  await p.getByRole('button', { name: 'Choose Private: weekend-bot' }).click(); await p.getByLabel('The two blocks').waitFor(); assert.equal(await p.locator('.verify form').count(), 1); await fits(p); await shot(p, 'verify-private');
  assert.deepEqual(bad, []);
  for (const [hash, label] of [['#sealed-bots', 'The two blocks'], ['#private-bots', 'The two blocks'], ['#private', 'The two blocks'], ['#prove-your-bots-turns', 'Commitment']]) { const x = await go(hash); await x.p.locator('.verify').getByLabel(label, { exact: true }).waitFor(); assert.deepEqual(x.bad, []); }
  // Under way, due or failed: in full, outside the closed part, and said on the other tabs.
  for (const [more, says, full] of [[{ ranked: { ...RK, next: { version: 2, state: 'failed', reason: 'It ran out of time.', launch: null } } }, 'Version 2 failed its test.', 'Version 2 failed. It ran out of time.'],
    [{ ranked: { ...RK, next: { version: 2, state: 'testing', launch: null } } }, 'Version 2 is playing its test game.', /^Version 2: playing its test game/], [{ proof: { in: null, next: { commitment: hx('a'), expires: soon, over: false, why: null } } }, /^Proof due by /, /^Proof due by .*for commitment/]]) {
    const x = await go('', more); await x.p.locator('.need').getByText(says).click(); await x.p.locator('.way').getByText(full).waitFor();
    assert.equal(await x.p.locator('details.verify').evaluate((e) => e.open), false); assert.equal(await x.p.locator('.need').count(), 0); assert.deepEqual(x.bad, []);
  }
  // No visitor reads of sealing, and no word of it while it's closed.
  for (const x of [await go('#verified'), await go('#private'), await open(browser, at, '/bots/new#private', mine([]))]) { await x.p.locator('.verify[open]').waitFor(); assert.doesNotMatch((await x.p.locator('main').innerText()).replace(/libaw-arena\/sealed\S*( seal)?/g, ''), /seal/i); }
}));

test('the order of a bot’s COs, for one that runs here', { skip }, () => site(async (browser, at) => {
  const co_tiers = [{ tier: 2, cos: ['Kindle', 'Max'] }, { tier: 3, cos: ['Andy', 'Von Bolt'] }, { tier: 4, cos: ['Adder'] }], b = bot('tank-rush', { key: null, module: { playing: MODULE, last: MODULE }, cos: [] });
  const w = await open(browser, at, '/bots/tank-rush#settings', mine([b], { co_tiers }), { profiles: { 'tank-rush': profile('tank-rush') } }), { p } = w, form = p.locator('form.edit'), picked = async () => (await form.locator('ol li span').allInnerTexts()).map((t) => t.replace(/\s+/g, ' '));
  await p.getByText('No order set.').waitFor();
  await p.getByRole('button', { name: 'Edit COs: tank-rush' }).click();
  for (const co of ['Andy', 'Von Bolt', 'Max']) await form.getByRole('button', { name: `Add ${co}` }).click();
  await form.getByRole('button', { name: 'Move Max up' }).click(); await form.getByRole('button', { name: 'Move Max up' }).click(); await form.getByRole('button', { name: 'Remove Von Bolt' }).click();
  assert.deepEqual(await picked(), ['Max Tier 2', 'Andy Tier 3']); assert.equal(await form.getByRole('button', { name: 'Add Von Bolt' }).count(), 1); assert.equal(await form.getByRole('button', { name: 'Move Max up' }).isDisabled(), true);
  await fits(p); await shot(p, 'bot-cos');
  w.answer = () => ({ error: 'Too many changes.' }); await form.getByRole('button', { name: 'Save' }).click(); await p.getByText('Too many changes.').waitFor(); assert.deepEqual(await picked(), ['Max Tier 2', 'Andy Tier 3']);
  w.answer = (x) => mine([{ ...b, cos: x.cos }], { co_tiers }); await form.getByRole('button', { name: 'Save' }).click(); await p.getByText('Max, Andy. Only you see this order.').waitFor();
  assert.deepEqual(w.posts.at(-1), { do: 'cos', name: 'tank-rush', cos: ['Max', 'Andy'] }); assert.deepEqual(w.bad, []);
  // Not for a bot that is asked before each game, nor while the relay draws the COs.
  for (const [x, more] of [[bot('weekend-bot'), { co_tiers }], [{ ...b, name: 'weekend-bot' }, {}]]) { const n = await open(browser, at, '/bots/weekend-bot#settings', mine([x], more), { profiles: { 'weekend-bot': profile('weekend-bot') } }); await n.p.getByRole('heading', { name: 'Profile' }).waitFor(); assert.equal(await n.p.getByText('COs in rated games').count(), 0); assert.deepEqual(n.bad, []); }
}));

test('who can playtest it', { skip }, () => site(async (browser, at) => {
  const S = { map_sides: [25, 40], playtest_choice: true }, b = bot('weekend-bot', { largest: 40, playtests: 'anyone' }), here = bot('tank-rush', { key: null, games: 0, largest: 40, playtests: 'anyone', module: { playing: MODULE, last: null } });
  const profiles = Object.fromEntries(['weekend-bot', 'tank-rush'].map((n) => [n, profile(n)])), sect = (p) => p.locator('h3', { hasText: /^Playtests$/ }).locator('xpath=following-sibling::*[1]');
  for (const [view, tag] of [[PHONE, 'phone'], [WIDE, 'wide']]) {
    const w = await open(browser, at, '/bots/weekend-bot#settings', mine([b], S), { profiles, view }), { p } = w, edit = p.getByRole('button', { name: 'Edit playtests: weekend-bot' }), x = p.getByLabel(/^Who can playtest it/);
    w.answer = (q) => { profiles['weekend-bot'].pick = null; return mine([{ ...b, playtests: q.playtests }], S); }; profiles['weekend-bot'].pick = 'weekend-bot';
    await edit.waitFor(); assert.equal(await sect(p).innerText(), 'Anyone'); await p.getByText('Listed: anyone can pick it').waitFor();
    await edit.click(); assert.equal(await x.inputValue(), 'anyone'); assert.equal(await p.getByText('anyone can download it').count(), 0); await fits(p); await x.scrollIntoViewIfNeeded(); await shot(p, `playtests-form-${tag}`);
    await x.selectOption({ label: 'Only me' }); await p.getByRole('button', { name: 'Save', exact: true }).click(); await edit.waitFor(); assert.equal(await sect(p).innerText(), 'Only me');
    await p.getByText('Listed', { exact: true }).waitFor(); await p.locator('#bot').getByRole('link', { name: 'Playtest', exact: true }).waitFor({ state: 'detached' }); await fits(p); await shot(p, `playtests-set-${tag}`);
    await edit.click(); assert.equal(await x.inputValue(), 'owner'); await p.getByRole('button', { name: 'Cancel' }).click();
    assert.deepEqual(w.posts, [{ do: 'playtests', name: 'weekend-bot', playtests: 'owner' }]); assert.deepEqual(w.bad, []);
    // Where one is added.
    const a = await open(browser, at, '/bots/new', mine([], S), { view }); a.answer = (q) => ({ ...mine([bot(q.name, { largest: 40, playtests: q.playtests })], S), key: 'KEY-9' });
    await a.p.getByLabel(/^Name/).fill('abc'); await a.p.getByLabel(/^Who can playtest it/).selectOption('owner'); await a.p.getByRole('button', { name: 'Add and get its key' }).scrollIntoViewIfNeeded(); await fits(a.p); await shot(a.p, `playtests-new-${tag}`);
    await a.p.getByRole('button', { name: 'Add and get its key' }).click(); await a.p.getByText('KEY-9').waitFor(); assert.equal(a.posts[0].playtests, 'owner'); assert.deepEqual(a.bad, []);
  }
  // A file that runs here can be downloaded all the same, and the form says so.
  const m = await open(browser, at, '/bots/tank-rush#settings', mine([here], S), { profiles }); await m.p.getByRole('button', { name: 'Edit playtests: tank-rush' }).click(); await m.p.getByText('So does its file: anyone can download it.').waitFor(); await shot(m.p, 'playtests-form-module');
  // Hidden; private code; and a relay that doesn't know of the choice.
  const hid = await open(browser, at, '/bots/weekend-bot#settings', mine([{ ...b, hidden: true }], S), { profiles }); await hid.p.getByText('Only me, while it’s hidden').waitFor();
  const key = await open(browser, at, '/bots/weekend-bot#settings', mine([{ ...b, private: true }], S), { profiles }); await key.p.getByRole('button', { name: 'Edit playtests: weekend-bot' }).waitFor();      // it has a key for playtests
  for (const now of [mine([{ ...b, private: true, key: null }], S), mine([bot('weekend-bot')])]) { const q = await open(browser, at, '/bots/weekend-bot#settings', now, { profiles }); await q.p.getByRole('button', { name: 'Hide: weekend-bot' }).waitFor(); assert.equal(await q.p.getByText(/playtest it|^Playtests$/).count(), 0); assert.deepEqual(q.bad, []); }
}));
test('the largest map it plays', { skip }, () => site(async (browser, at) => {
  const S = { map_sides: [25, 40] }, b = bot('weekend-bot', { largest: 40 }), profiles = { 'weekend-bot': profile('weekend-bot') };
  const w = await open(browser, at, '/bots/weekend-bot#settings', mine([b], S), { profiles }), { p } = w, x = p.getByLabel(/^Largest map/);
  w.answer = (q) => mine([{ ...b, largest: q.largest ?? 40 }], S);
  const save = p.getByRole('button', { name: 'Save', exact: true }), edit = p.getByRole('button', { name: 'Edit largest map: weekend-bot' });
  await p.getByText('Up to 40 tiles a side').waitFor(); await edit.click(); assert.equal(await x.inputValue(), '');
  await p.getByText('25 to 40. Ranked maps have up to 25 tiles a side.').waitFor(); await fits(p); await shot(p, 'largest-map-form');
  for (const no of ['24', '41', '28.5']) { await x.fill(no); await save.click(); assert.equal(await x.evaluate((e) => e.validity.valid), false); }
  assert.deepEqual(w.posts, []);
  await x.fill('28'); await save.click(); await p.getByText('Up to 28 tiles a side').waitFor(); await shot(p, 'largest-map');
  await edit.click(); assert.equal(await x.inputValue(), '28'); await x.fill(''); await save.click(); await p.getByText('Up to 40 tiles a side').waitFor();
  assert.deepEqual(w.posts, [28, null].map((largest) => ({ do: 'largest', name: 'weekend-bot', largest }))); assert.deepEqual(w.bad, []);
  // Adding one: with a number, or none.
  for (const [n, largest] of [['28', 28], ['', null]]) {
    const a = await open(browser, at, '/bots/new', mine([], S)); a.answer = (q) => ({ ...mine([bot(q.name)], S), key: 'KEY-9' });
    await a.p.getByLabel(/^Name/).fill('abc'); await a.p.getByLabel(/^Largest map/).fill(n); await fits(a.p); if (n) await shot(a.p, 'bots-new-largest');
    await a.p.getByRole('button', { name: 'Add and get its key' }).click(); await a.p.getByText('KEY-9').waitFor(); assert.strictEqual(a.posts[0].largest, largest); assert.deepEqual(a.bad, []);
  }
  // Every ranked map is too big for it: said where the other reasons are.
  const none = await open(browser, at, '/bots/weekend-bot#ranked', mine([bot('weekend-bot', { largest: 25, practice: { ...ON, waits: { why: 'maps', from: null } } })], S), { profiles });
  await none.p.getByText('Every ranked map is larger than the largest map you set.').waitFor();
  // A relay that doesn't have the setting yet.
  const old = await open(browser, at, '/bots/weekend-bot#settings', mine([bot('weekend-bot')]), { profiles }); await old.p.getByText('Ends in x7Qa').waitFor(); assert.equal(await old.p.getByText(/largest map/i).count(), 0);
}));

test('a portrait that we picked, and the ones that other bots have', { skip }, () => site(async (browser, at) => {
  const SAMI = { kind: 'co', name: 'Sami', label: 'Sami' }, drawn = bot('weekend-bot', { picture: SAMI, picture_drawn: true });
  const pictures = { co: ['Andy', 'Jess', 'Sami', 'Sonja'], two: ['Sami'], unit: ['Tank'], building: ['HQ'], terrain: ['Plain'], armies: { os: 'Orange Star' }, used: { Sami: ['weekend-bot'], 'Sami/ds': ['tank-rush', 'weekend-bot'], Sonja: ['Counterpoint'] } };
  const profiles = { 'weekend-bot': profile('weekend-bot', { picture: SAMI }) }, LINE = 'We picked this portrait for you.';
  for (const [view, tag] of [[PHONE, 'phone'], [WIDE, 'wide']]) {
    const w = await open(browser, at, '/bots/weekend-bot', mine([drawn]), { profiles, view }), { p } = w;
    await p.route('**/co-portraits/**', (r) => r.abort());
    let C = pictures;
    await p.route('**/playtest/api/pictures', (r) => r.fulfill({ json: C }));
    w.answer = (q) => mine([{ ...drawn, description: q.description || null, ...('picture' in q ? { picture: q.picture && { ...q.picture, label: q.picture.name }, picture_drawn: false } : {}) }]);
    await p.getByText(LINE).waitFor(); await fits(p); await shot(p, `portrait-line-${tag}`);
    await p.getByRole('link', { name: 'Change it' }).click();
    const pic = (name) => p.locator('.pic-grid').getByRole('button', { name, exact: true }), words = () => p.locator('.pic-now .muted').innerText();
    await pic('Sonja. Used by Counterpoint').waitFor(); assert.equal(await path(p), '/bots/weekend-bot#settings');
    assert.equal(await words(), 'Sami'); assert.equal(await pic('Sami').getAttribute('aria-pressed'), 'true');       // one's own bot isn't another
    assert.deepEqual(await p.locator('.pic-grid .used').evaluateAll((l) => l.map((b) => b.title)), ['Sami, Dual Strike portrait. Used by tank-rush', 'Sonja. Used by Counterpoint']);
    await p.getByText('Used by another bot', { exact: true }).waitFor(); await fits(p); await p.waitForTimeout(150); await shot(p, `portrait-picker-${tag}`);
    // Words alone leave the picture ours.
    await p.getByLabel('Description').fill('Hello.'); await p.getByRole('button', { name: 'Save', exact: true }).click(); await p.getByText('Hello.').waitFor();
    assert.deepEqual(w.posts, [{ do: 'profile', name: 'weekend-bot', description: 'Hello.' }]); await p.getByText(LINE).waitFor();
    // From the settings too, twice; and a portrait that another bot has can be picked.
    await p.getByRole('link', { name: 'Change it' }).click(); await pic('Sonja. Used by Counterpoint').click(); assert.equal(await words(), 'Sonja. Used by Counterpoint');
    await p.getByRole('button', { name: 'Save', exact: true }).click(); await p.getByText(LINE).waitFor({ state: 'detached' });
    assert.deepEqual(w.posts[1].picture, { kind: 'co', name: 'Sonja' });
    // A relay from before the marks.
    const { used, ...old } = pictures; C = old;
    await p.reload(); await p.getByRole('button', { name: 'Edit profile: weekend-bot' }).click(); await p.getByRole('button', { name: 'Choose a picture' }).click(); await pic('Jess').waitFor();
    assert.equal(await p.locator('.pic-grid .used, .pic-used').count(), 0); assert.deepEqual(w.bad, []);
  }
  // Without the link where the picture can't be changed, and nothing for a visitor.
  const off = await open(browser, at, '/bots/weekend-bot', mine([drawn], { unwritten: true }), { profiles });
  await off.p.getByText(LINE).waitFor(); assert.equal(await off.p.getByRole('link', { name: 'Change it' }).count(), 0);
  const out = await open(browser, at, '/bots/weekend-bot', OUT, { profiles: { 'weekend-bot': profile('weekend-bot', { mine: false, own: false, picture: SAMI }) } });
  await out.p.getByRole('heading', { name: 'weekend-bot' }).first().waitFor(); await out.p.waitForTimeout(300); assert.equal(await out.p.getByText(LINE).count(), 0);
}));
