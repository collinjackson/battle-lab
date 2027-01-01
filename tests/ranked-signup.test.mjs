// "Get verified" on /bots (web/bots.js), the public block on a bot's league page (web/league.js) and the operator's card
// (server/submitted_bots.js). The page tests need a browser (playtest-browser.mjs); the relay is stubbed and everything is made up.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import test from 'node:test';
import { PHONE, WEB, shot, site, skip } from './playtest-browser.mjs';

const T = 1798545600, WIDE = { viewport: { width: 1280, height: 900 } }, hx = (c) => `sha256:${c.repeat(64)}`;
const OPERATOR = 'arena-workload@our-arena-1.iam.gserviceaccount.com';
const sub = (version, state, more = {}) => ({ version, state, at: T, since: T, reason: null, verified: { sealed: true, commitment: hx('a'), ciphertext: hx('b'), loader: hx('c'), since: '2026-12-28' },
  launch: { bundle: `gs://ann-bots-1-weekend-bot-v${version}/bundle`, kms_key: `projects/ann-bots-1/locations/us-central1/keyRings/sealed/cryptoKeys/weekend-bot-v${version}`, wip: `//iam.googleapis.com/projects/123456789/locations/global/workloadIdentityPools/weekend-bot-v${version}/providers/weekend-bot-v${version}` }, ...more });
const R = { id: 'weekend-bot', off: false, blocked: false, held: false, waits: null, page: false, in: null, next: null, withdrawn: null };
const mine = (ranked, more = {}, signup = { operator: OPERATOR, per_day: 3 }) => ({ user: { login: 'saturday' }, open: true, max: 3, max_games: 4, modules: false, licenses: [], ladder: null, practice: null, league: false, signup,
  bots: [{ name: 'weekend-bot', hidden: false, enabled: true, held: false, state: 'up', key: { hint: 'x7Qa', issued: T }, source: null, contact: null, games: 1, renamed: null, test: null, ladder: null, practice: null, ranked, ...more }] });

async function open(browser, at, view, first, answer, byHand) {
  const c = await browser.newContext(view), p = await c.newPage(), w = { p, bad: [], posts: [], now: first };
  // The page's 20-second timer, run by hand.
  if (byHand) await p.addInitScript(() => { const real = setInterval; window.setInterval = (f, ms, ...a) => (ms === 20000 ? (window.tick = f, 0) : real(f, ms, ...a)); });
  p.on('pageerror', (e) => w.bad.push(e.message));
  p.on('dialog', (d) => { w.said = d.message(); d.accept(); });
  await p.route((u) => u.pathname === '/bots', (r) => r.fulfill({ body: readFileSync(join(WEB, 'bots.html'), 'utf8'), contentType: 'text/html' }));
  await p.route('**/playtest/api/**', (r) => {
    if (r.request().method() !== 'POST') return r.fulfill({ json: w.now });
    w.posts.push(r.request().postDataJSON());
    const e = answer?.(w);
    return e ? r.fulfill({ status: 400, json: { error: e } }) : r.fulfill({ json: w.now });
  });
  await p.goto(`${at}/bots`);
  await p.locator('.card').first().waitFor();
  w.box = p.locator('.ranked');
  return w;
}
const fits = async (p) => assert.ok(await p.evaluate(() => document.documentElement.scrollWidth <= innerWidth), 'the page is wider than the screen');

test('entering a bot', { skip }, () => site(async (browser, at) => {
  for (const [size, view] of [['phone', PHONE], ['wide', WIDE]]) {
    const w = await open(browser, at, view, mine(R), (w) => { if (w.posts.length === 1) return 'The second block isn’t <b>whole</b>.'; w.now = mine({ ...R, next: sub(1, 'received') }); });
    await w.box.getByRole('button', { name: 'Seal it' }).click();
    const form = w.p.locator('form.edit');
    assert.deepEqual(await form.locator('pre').allInnerTexts(), ['git clone https://github.com/collinjackson/libaw-arena\nlibaw-arena/sealed/author check my-folder --start "node bot.js"',
      `libaw-arena/sealed/author seal weekend-bot my-folder --start "node bot.js" --project PROJECT --operator ${OPERATOR}`]);
    assert.match(await form.locator('li').first().innerText(), /your own with billing on\. Sealing costs about 6 cents a month for each version\. The public record of every ranked game shows the project’s ID and where your sealed bot is/);
    await fits(w.p); await shot(w.p, `ranked-form-${size}`);
    const box = form.getByLabel('The two blocks');
    await box.fill('{"name": "weekend-bot"}');
    await form.getByRole('button', { name: 'Enter' }).click();
    await form.getByText('isn’t <b>whole</b>').waitFor();
    assert.equal(await box.inputValue(), '{"name": "weekend-bot"}', 'what was pasted stays');
    await box.fill('{"verified": {}}\n{"launch": {}}');
    await form.getByRole('button', { name: 'Enter' }).click();
    await w.box.getByText('Version 1: received. Its test starts when a machine is free.').waitFor();
    assert.deepEqual(w.posts[1], { do: 'enter', name: 'weekend-bot', blocks: '{"verified": {}}\n{"launch": {}}' });
    assert.deepEqual(w.bad, []);
  }
}));

test('a refresh leaves what didn’t change alone', { skip }, () => site(async (browser, at) => {
  const two = (state) => { const d = mine({ ...R, in: sub(1, 'entered') }); d.bots.push({ ...d.bots[0], name: 'other-bot', ranked: { ...R, id: 'other-bot', next: sub(1, state) } }); return d; };
  const w = await open(browser, at, WIDE, two('received'), null, true), card = (n) => w.p.locator('.card').nth(n);
  const mark = () => w.p.evaluate(() => { [...document.querySelectorAll('#app .card')].forEach((c, i) => { c.was = i; }); });
  const marks = () => w.p.evaluate(() => [...document.querySelectorAll('#app .card')].map((c) => c.was ?? 'new'));
  const again = async () => { const got = w.p.waitForResponse('**/playtest/api/**'); await w.p.evaluate(() => window.tick()); await got; };
  await mark();
  await again();
  assert.deepEqual(await marks(), [0, 1, 2], 'the same answer: nothing is replaced');
  w.now = two('testing');
  await again();
  await card(1).getByText('playing its test game').waitFor();
  assert.deepEqual(await marks(), [0, 'new', 2], 'only the bot that changed');
  await card(1).getByRole('button', { name: 'Withdraw' }).waitFor();
  // Text being selected stays selected: the page waits.
  await mark();
  await w.p.evaluate(() => getSelection().selectAllChildren(document.querySelectorAll('#app .card')[1]));
  w.now = two('received');
  await w.p.evaluate(() => window.tick());
  assert.deepEqual(await marks(), [0, 1, 2]);
  await w.p.evaluate(() => getSelection().removeAllRanges());
  await again();
  await card(1).getByText('Its test starts when a machine is free').waitFor();
  // A bot added in another tab: the whole list.
  w.now = mine(R);
  await again();
  await w.p.waitForFunction(() => document.querySelectorAll('#app .card').length === 2);
  assert.deepEqual(w.bad, []);
}));

test('how it stands', { skip }, () => site(async (browser, at) => {
  const at_ = async (ranked, more, signup) => { const w = await open(browser, at, PHONE, mine(ranked, more, signup)); return [w, await w.box.count() ? await w.box.innerText() : null, await w.box.getByRole('button').allInnerTexts()]; };
  assert.deepEqual((await at_(R, {}, null)).slice(1), [null, []], 'signup is closed: nothing about it');
  assert.deepEqual((await at_(R, { hidden: true }))[2], []);
  let [, text, buttons] = await at_({ ...R, next: sub(1, 'testing') });
  assert.match(text, /playing its test game/); assert.deepEqual(buttons, ['Withdraw']);
  [, text] = await at_({ ...R, next: sub(1, 'received') });
  assert.match(text, /Version 1: received\. Its test starts when a machine is free\./);
  for (const [waits, says] of [
    [{ why: 'line', ahead: 1, from: '2027-01-02' }, 'received. 1 test is ahead of it. A test usually takes about 5 minutes, and over an hour for a slow bot.'],
    [{ why: 'tests', ahead: 2, from: '2027-01-02' }, 'received. Today’s tests are all taken. 2 tests are ahead of it. Its test can start from 00:00 UTC on January 2.'],
    [{ why: 'owner', ahead: 0, from: '2027-01-02' }, 'received. Your tests for today are used up. Its test can start from 00:00 UTC on January 2.'],
    [{ why: 'budget', ahead: 0, from: '2027-02-01' }, 'received. Today’s budget for these tests is used up. Its test can start from 00:00 UTC on February 1.'],
    [{ why: 'budget', ahead: 0, from: null }, 'received. Today’s budget for these tests is used up. Its test starts once we raise the limit.'],
  ]) { [, text] = await at_({ ...R, waits, next: sub(1, 'received') }); assert.ok(text.includes(`Version 1: ${says}`), text); }
  [, text, buttons] = await at_({ ...R, next: sub(1, 'failed', { reason: 'Your bot ran out of time.', launch: null }) });
  assert.match(text, /Version 1 failed\. Your bot ran out of time\./); assert.deepEqual(buttons, ['Enter a version', 'Withdraw']);
  [, text, buttons] = await at_({ ...R, withdrawn: 1 });
  assert.match(text, /Version 1: withdrawn\. Seal a new version to come back\./); assert.deepEqual(buttons, ['Enter a version']);
  [, text, buttons] = await at_({ ...R, blocked: true, in: sub(1, 'entered') });
  assert.match(text, /took it out of the league/); assert.ok(!buttons.includes('Enter a version'));
  const [w, on, all] = await at_({ ...R, page: true, in: sub(1, 'entered'), next: sub(2, 'checking') });
  assert.match(on, /Version 1: entered\.[^]*league page[^]*Version 2: being checked/); assert.deepEqual(all, ['Pause', 'Withdraw']);
  await w.box.getByText('Where version 1 is').click();
  await w.box.getByText('gs://ann-bots-1-weekend-bot-v1/bundle').waitFor();
  await fits(w.p); await shot(w.p, 'ranked-entered');
  await w.box.getByRole('button', { name: 'Withdraw' }).click();
  await w.p.waitForFunction(() => !document.querySelector('.ranked button[disabled]'));
  assert.match(w.said, /it needs a new version/); assert.deepEqual(w.posts, [{ do: 'withdraw', name: 'weekend-bot' }]);
}));

test('the operator’s card', { skip }, () => site(async (browser, at) => {
  const server = (f) => readFileSync(join(WEB, '../server', f), 'utf8'), AT = '/playtest/api/admin/bots', posts = [];
  const c = await browser.newContext(PHONE), p = await c.newPage(), bad = [];
  p.on('pageerror', (e) => bad.push(e.message));
  const doc = (blocked) => ({ now: T, since: T, bots: [{ id: 'bot-1', name: 'weekend-bot', was: [], owner: 'saturday', account: true, module: false, source: null, contact: null, created: T, seen: null, state: 'down', today: 0, played: 0, enabled: true, held: false, hidden: false, blocked: false, deleted: null, key: true, versions: [], playtests: [],
    ranked: { id: 'weekend-bot', bot: 'bot-1', title: 'weekend-bot', owner: 'saturday', off: false, blocked, held: false, plays: !blocked, in: sub(1, 'entered'), next: sub(2, 'failed', { code: 'slow', detail: '<b>90 s</b>', reason: 'Slow.', launch: null }) } }] });
  await p.route((u) => u.pathname.startsWith(AT), (r) => {
    const q = r.request(), path = new URL(q.url()).pathname;
    if (path === AT) return r.fulfill({ body: server('submitted_bots.html'), contentType: 'text/html' });
    if (path.endsWith('.js')) return r.fulfill({ body: server('submitted_bots.js'), contentType: 'text/javascript' });
    if (q.method() === 'POST') { posts.push(q.postDataJSON()); return r.fulfill({ json: doc(true) }); }
    return r.fulfill({ json: doc(false) });
  });
  await p.goto(at + AT);
  await p.getByRole('button', { name: 'Ranked play 1' }).tap();
  await p.getByText('slow: <b>90 s</b>').waitFor();
  await p.getByText('gs://ann-bots-1-weekend-bot-v1/bundle').waitFor();
  await fits(p); await shot(p, 'ranked-operator');
  await p.getByRole('button', { name: 'Block from ranked play: weekend-bot' }).tap();
  await p.getByRole('button', { name: 'Block from ranked play', exact: true }).tap();
  await p.getByRole('button', { name: 'Allow ranked play: weekend-bot' }).waitFor();
  assert.deepEqual(posts, [{ do: 'rank-block', id: 'bot-1' }]);
  assert.deepEqual(bad, []);
}));

test('one click lets a bot into the league, and one takes it out', { skip }, () => site(async (browser, at) => {
  const server = (f) => readFileSync(join(WEB, '../server', f), 'utf8'), AT = '/playtest/api/admin/bots', posts = [];
  const p = await (await browser.newContext(PHONE)).newPage();
  const doc = (held) => ({ now: T, since: T, bots: [{ id: 'bot-1', name: 'secret-kettle', was: [], owner: 'Someone', account: false, module: false, source: null, contact: null, created: T, seen: null, state: 'down', today: 0, played: 0, enabled: true, held: false, hidden: true, blocked: false, deleted: null, key: true, versions: [], playtests: [],
    ranked: { id: 'secret-kettle', bot: 'bot-1', title: 'secret-kettle', owner: 'Someone', off: false, blocked: false, held, ask: 'Someone', plays: !held, in: sub(1, 'entered'), next: null } }] });
  await p.route((u) => u.pathname.startsWith(AT), (r) => {
    const q = r.request(), path = new URL(q.url()).pathname;
    if (path === AT) return r.fulfill({ body: server('submitted_bots.html'), contentType: 'text/html' });
    if (path.endsWith('.js')) return r.fulfill({ body: server('submitted_bots.js'), contentType: 'text/javascript' });
    if (q.method() !== 'POST') return r.fulfill({ json: doc(true) });
    posts.push(q.postDataJSON());
    return posts.length === 1 ? r.fulfill({ status: 503, json: { error: 'That didn’t work.' } }) : r.fulfill({ json: doc(posts.at(-1).do !== 'league-on') });
  });
  await p.goto(at + AT);
  const on = p.getByRole('button', { name: 'Let into the league: secret-kettle' }), off = p.getByRole('button', { name: 'Hold out of the league: secret-kettle' });
  const agree = p.getByText('Someone must agree before you let it into the league.');
  await agree.waitFor();
  assert.deepEqual([await on.isEnabled(), await off.isEnabled()], [true, false]);
  const where = await on.boundingBox();
  await on.tap();
  await p.getByText('That didn’t work.').waitFor();
  assert.ok(await on.isEnabled(), 'refused: nothing changed');
  await on.tap();
  await p.waitForFunction(() => document.querySelector('[data-key="league-off bot-1"]')?.disabled === false);
  assert.ok(await on.isDisabled() && !await agree.count());
  assert.deepEqual(await on.boundingBox().then((x) => x.x), where.x, 'a second tap hits the same button, which does nothing');
  assert.ok(await p.evaluate(() => document.documentElement.scrollWidth <= innerWidth)); await shot(p, 'league-switch');
  await off.tap();
  await agree.waitFor();
  assert.deepEqual(posts, [{ do: 'league-on', id: 'bot-1' }, { do: 'league-on', id: 'bot-1' }, { do: 'league-off', id: 'bot-1' }]);
}));

test('a new bot with private code: offered to who can seal, and it leads to sealing', { skip }, () => site(async (browser, at) => {
  const list = (signup) => ({ ...mine(R, {}, signup), modules: true, practice: { per_day: 6 } });
  const shut = await open(browser, at, WIDE, list(null)), soon = shut.p.locator('form.add [value=sealed]');
  assert.equal(await soon.isDisabled(), true);
  await shut.p.getByText('On Battle Lab: private code (coming soon)').waitFor();
  assert.deepEqual(shut.bad, []);
  for (const [size, view] of [['phone', PHONE], ['wide', WIDE]]) {
    const w = await open(browser, at, view, list(), (w) => {
      if (w.posts.length === 1) return 'That name is taken.';
      w.now = list(); w.now.bots = [...w.now.bots, { ...w.now.bots[0], name: 'secret-bot', private: true, key: null, state: 'down', ranked: { ...R, id: 'secret-bot' } }];
    });
    const add = w.p.locator('form.add');
    await add.getByLabel(/^Name/).fill('taken-bot');
    await add.getByLabel(/private code, sealed so that we can’t read it/).check();
    assert.equal(await add.getByText('Hidden: only you can pick it').isVisible(), false);
    assert.equal(await add.getByText('Is your bot open source?').isVisible(), false);
    await fits(w.p); await shot(w.p, `sealed-new-${size}`);
    await add.getByRole('button', { name: 'Add and seal it' }).click();
    await add.getByText('That name is taken.').waitFor();
    assert.equal(await add.locator('[value=sealed]').isChecked(), true, 'the choice stays');
    await add.getByLabel(/^Name/).fill('secret-bot');
    await add.getByRole('button', { name: 'Add and seal it' }).click();
    const form = w.p.locator('form.edit');
    await form.getByLabel('The two blocks').waitFor();
    assert.match(await form.innerText(), /author seal secret-bot my-folder/);
    assert.equal(await w.p.locator('.key').count(), 0);
    assert.deepEqual(w.posts[1], { do: 'add', name: 'secret-bot', hidden: false, contact: '', private: true });
    const card = w.p.locator('.card', { has: w.p.getByRole('heading', { name: 'secret-bot' }) });
    assert.match(await card.innerText(), /Not playing yet[\s\S]*Private code: it plays rated games only/);
    assert.equal(await card.getByText(/Test connection|Offline|key ending|Games at once|runs on your computer/).count(), 0);
    await card.getByRole('button', { name: 'Get a key for playtests' }).waitFor();
    await shot(w.p, `sealed-next-${size}`);
    assert.deepEqual(w.bad, []);
  }
}));
