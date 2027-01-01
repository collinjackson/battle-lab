// Private code on a bot's page (web/bots.js), the public block on a bot's league page (web/league.js) and the operator's card
// (server/submitted_bots.js). The page tests need a browser (playtest-browser.mjs); the relay is stubbed and everything is made up.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import test from 'node:test';
import { PHONE, WEB, botPages, shot, site, skip } from './playtest-browser.mjs';

const T = 1798545600, WIDE = { viewport: { width: 1280, height: 900 } }, hx = (c) => `sha256:${c.repeat(64)}`;
const OPERATOR = 'arena-workload@our-arena-1.iam.gserviceaccount.com';
const sub = (version, state, more = {}) => ({ version, state, at: T, since: T, reason: null, verified: { sealed: true, commitment: hx('a'), ciphertext: hx('b'), loader: hx('c'), since: '2026-12-28' },
  launch: { bundle: `gs://ann-bots-1-weekend-bot-v${version}/bundle`, kms_key: `projects/ann-bots-1/locations/us-central1/keyRings/sealed/cryptoKeys/weekend-bot-v${version}`, wip: `//iam.googleapis.com/projects/123456789/locations/global/workloadIdentityPools/weekend-bot-v${version}/providers/weekend-bot-v${version}` }, ...more });
const R = { id: 'weekend-bot', off: false, blocked: false, held: false, waits: null, page: false, in: null, next: null, withdrawn: null };
const mine = (ranked, more = {}, signup = { operator: OPERATOR, per_day: 3 }) => ({ user: { login: 'saturday' }, open: true, max: 3, max_games: 4, modules: false, licenses: [], ladder: null, practice: null, league: false, signup,
  bots: [{ name: 'weekend-bot', hidden: false, enabled: true, held: false, state: 'up', key: { hint: 'x7Qa', issued: T }, source: null, contact: null, games: 1, renamed: null, test: null, ladder: null, practice: null, ranked, ...more }] });

async function open(browser, at, view, first, answer, byHand, path = '/bots/weekend-bot#ranked') {
  const c = await browser.newContext(view), p = await c.newPage(), w = { p, bad: [], posts: [], now: first };
  // The page's 20-second timer, run by hand.
  if (byHand) await p.addInitScript(() => { const real = setInterval; window.setInterval = (f, ms, ...a) => (ms === 20000 ? (window.tick = f, 0) : real(f, ms, ...a)); });
  p.on('pageerror', (e) => w.bad.push(e.message));
  p.on('dialog', (d) => { w.said = d.message(); d.accept(); });
  await p.route('**/playtest/api/**', (r) => {
    if (r.request().method() !== 'POST') return r.fulfill({ json: w.now });
    w.posts.push(r.request().postDataJSON());
    const e = answer?.(w);
    return e ? r.fulfill({ status: 400, json: { error: e } }) : r.fulfill({ json: w.now });
  });
  await botPages(p);
  await p.goto(at + path);
  await p.locator('.own, .bot-list, .verify').first().waitFor();
  w.box = p.locator('.way.ranked');
  return w;
}
const fits = async (p) => assert.ok(await p.evaluate(() => document.documentElement.scrollWidth <= innerWidth), 'the page is wider than the screen');

test('entering a bot', { skip }, () => site(async (browser, at) => {
  for (const [size, view] of [['phone', PHONE], ['wide', WIDE]]) {
    const w = await open(browser, at, view, mine(R), (w) => { if (w.posts.length === 1) return 'The second block isn’t <b>whole</b>.'; w.now = mine({ ...R, next: sub(1, 'received') }); });
    await w.p.getByText('Get verified (optional)').click();
    await w.p.getByRole('button', { name: 'Choose Private: weekend-bot' }).click();
    const form = w.p.locator('form.edit');
    assert.deepEqual(await form.locator('pre').allInnerTexts(), ['git clone https://github.com/collinjackson/libaw-arena\nlibaw-arena/sealed/author check my-folder --start "node bot.js"',
      `libaw-arena/sealed/author seal weekend-bot my-folder --start "node bot.js" --project PROJECT --operator ${OPERATOR}`]);
    assert.match(await form.locator('li').first().innerText(), /your own with billing on\. It costs about 6 cents a month for each version\. The public record of every ranked game shows the project’s ID and where your encrypted bot is/);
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

test('a refresh waits for the author', { skip }, () => site(async (browser, at) => {
  const w = await open(browser, at, WIDE, mine({ ...R, next: sub(1, 'received') }), null, true);
  const again = async () => { const got = w.p.waitForResponse('**/playtest/api/my-bots'); await w.p.evaluate(() => window.tick()); await got; };
  await w.p.evaluate(() => { document.querySelector('.ranked').was = true; });
  await again(); await w.p.waitForTimeout(100);
  assert.ok(await w.p.evaluate(() => document.querySelector('.ranked').was), 'the same answer: nothing is replaced');
  // Text being selected stays selected.
  await w.p.evaluate(() => getSelection().selectAllChildren(document.querySelector('.ranked')));
  w.now = mine({ ...R, next: sub(1, 'testing') });
  await w.p.evaluate(() => window.tick()); await w.p.waitForTimeout(100);
  assert.ok(await w.p.evaluate(() => document.querySelector('.ranked').was));
  await w.p.evaluate(() => getSelection().removeAllRanges());
  await again();
  await w.box.getByText('playing its test game').waitFor();
  assert.deepEqual(w.bad, []);
}));

test('how it stands', { skip }, () => site(async (browser, at) => {
  const at_ = async (ranked, more, signup) => { const w = await open(browser, at, PHONE, mine(ranked, more, signup)); return [w, await w.box.count() ? await w.box.innerText() : null, await w.box.getByRole('button').allInnerTexts()]; };
  assert.deepEqual((await at_(R, {}, null)).slice(1), [null, []], 'signup is closed: nothing about it');
  assert.deepEqual((await at_(R, { hidden: true })).slice(1), [null, []]);        // the way is there, and says to list it first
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
  assert.match(text, /Version 1: withdrawn\. Enter a new version to come back\./); assert.deepEqual(buttons, ['Enter a version']);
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

test('a new bot with private code: offered to who can enter one, and it leads to the next step', { skip }, () => site(async (browser, at) => {
  const list = (signup) => ({ ...mine(R, {}, signup), modules: true, practice: { per_day: 6 } });
  const shut = await open(browser, at, WIDE, list(null), null, false, '/bots/new#private');
  await shut.p.locator('#private').getByText('Coming soon.').waitFor(); assert.equal(await shut.p.locator('#private form').count(), 0);
  assert.deepEqual(shut.bad, []);
  for (const [size, view] of [['phone', PHONE], ['wide', WIDE]]) {
    const w = await open(browser, at, view, list(), (w) => {
      if (w.posts.length === 1) return 'That name is taken.';
      w.now = list(); w.now.bots = [...w.now.bots, { ...w.now.bots[0], name: 'secret-bot', private: true, key: null, state: 'down', ranked: { ...R, id: 'secret-bot' } }];
    }, false, '/bots/new#private');
    const add = w.p.locator('#private form');
    await add.getByLabel(/^Name/).fill('taken-bot');
    assert.equal(await add.getByText('Hidden: only you can pick it').isVisible(), false);
    assert.equal(await add.getByText('Is your bot open source?').isVisible(), false);
    await fits(w.p); await shot(w.p, `sealed-new-${size}`);
    await add.getByRole('button', { name: 'Add it' }).click();
    await add.getByText('That name is taken.').waitFor();
    await add.getByLabel(/^Name/).fill('secret-bot');
    await add.getByRole('button', { name: 'Add it' }).click();
    const form = w.p.locator('form.edit');
    await form.getByLabel('The two blocks').waitFor();
    assert.match(await form.innerText(), /author seal secret-bot my-folder/);
    assert.equal(await w.p.locator('.key').count(), 0);
    assert.deepEqual(w.posts[1], { do: 'add', name: 'secret-bot', hidden: false, contact: '', private: true });
    await w.p.getByText('Not playing yet').waitFor();
    await w.p.getByRole('link', { name: 'Settings', exact: true }).click();
    const card = w.p.locator('.own');
    await card.getByText('Listing').waitFor();
    assert.match(await card.innerText(), /Private code: it plays rated games only/);
    assert.equal(await card.getByText(/Test connection|Offline|key ending|Games at once|runs on your computer/).count(), 0);
    await card.getByRole('button', { name: 'Get a key for playtests' }).waitFor();
    await shot(w.p, `sealed-next-${size}`);
    assert.deepEqual(w.bad, []);
  }
}));
