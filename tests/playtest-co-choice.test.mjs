// "Bot's choice" on the playtest page (web/co-choice.js): which tiers offer what, when a side may have it, and what the page asks for.
import assert from 'node:assert/strict';
import test from 'node:test';
import { readFileSync } from 'node:fs';
import { choiceOf, listFor, offered, openSides, tierOf } from '../web/co-choice.js';
import { PHONE, shot, site, skip } from './playtest-browser.mjs';

// Made up. CO_TIERS (a file made by server/co_pick.py) shows the real lists in the pictures.
const made = (a) => Object.fromEntries(a.map((cos, i) => [i, cos]));
const LISTS = process.env.CO_TIERS ? JSON.parse(readFileSync(process.env.CO_TIERS, 'utf8')) : { high_funds_min: 2000, lists: {
  Standard: made([['Grit'], ['Max'], ['Sami'], ['Andy'], ['Jess']]), 'High Funds': made([['Max'], ['Grit'], ['Andy'], ['Jess'], ['Sami']]),
  'Fog of War': made([['Sami'], ['Max'], ['Grit'], ['Andy'], ['Jess']]), 'High Funds Fog': made([['Jess'], ['Max'], ['Grit'], ['Andy'], ['Sami']]) } };
const COS = Object.values(LISTS.lists.Standard).flat();

test('a tier offers its own COs and every weaker one', () => {
  const std = { funds: 1000, fog: false }, all = LISTS.lists.Standard;
  assert.deepEqual(offered(LISTS, 2, std).map((r) => r.tier), [2, 3, 4]);
  assert.deepEqual(offered(LISTS, 0, std).flatMap((r) => r.cos), COS);
  assert.deepEqual(offered(LISTS, 3, std, [all[4]]), [{ tier: 4, cos: all[4] }]);
  assert.equal(listFor(LISTS, { funds: 2000, fog: false }), 'High Funds');
  assert.equal(listFor(LISTS, { funds: 1500, fog: true }), 'Fog of War');
  assert.deepEqual([choiceOf(2), 'Andy', undefined, "Bot's choice: Tier 9"].map(tierOf), [2, null, null, null]);
});

test('one side only, unless both bots use the bot API', () => {
  assert.deepEqual(openSides(2, [choiceOf(1), choiceOf(1)]), [true, true]);
  assert.deepEqual(openSides(1, ['Andy', 'Andy']), [true, true]);
  assert.deepEqual(openSides(1, [choiceOf(1), 'Andy']), [true, false]);
  assert.deepEqual(openSides(0, ['Andy', 'Andy']), [false, false]);
});

const bot = (name, more) => ({ kind: 'outside', name, label: name, author: 'someone', up: true, note: 'By someone.', link: null, caps: { at_once: 1 }, rules: { max_side: 40, max_area: 1000, funds: [1000, 1500, 2000], fog: false, cos: null }, ...more });

test('the menu, what it shows and what it asks for', { skip }, () => site(async (browser, at) => {
  for (const phone of [true, false]) {
    const ctx = await browser.newContext({ ...(phone ? PHONE : { viewport: { width: 1200, height: 1000 } }), colorScheme: 'light' });
    const p = await ctx.newPage(), asked = [];
    if (!process.env.SHOTS) await p.route((u) => u.origin !== at, (r) => r.abort());
    await p.route('**/playtest/api/**', (r) => {
      const api = new URL(r.request().url()).pathname.replace('/playtest/api/', '');
      if (api === 'new') { asked.push(r.request().postDataJSON()); return r.fulfill({ status: 429, json: { error: 'stubbed' } }); }
      if (api === 'me') return r.fulfill({ json: { signin_ready: true, user: { login: 'someone' }, left_today: 8, daily: 8, waiting: 0, cap: 60, cos: COS, games: [2, 4, 6, 8], funds: [1000, 1500, 2000], units: [], default_bans: [], default_lab: [], two_outside: true, game_minutes: 1, lanes: 4, co_tiers: LISTS } });
      if (api === 'bots') return r.fulfill({ json: { bots: [bot('example-bot', { picks_co: true, session: true }), bot('second-bot', { picks_co: true, license: 'MIT' }), bot('mine-on', { hidden: true }), bot('mine-off', { hidden: true, up: false }), bot('mine-only', { playtests: 'owner' }), bot('theirs-off', { up: false })] } });
      return r.fulfill({ json: {} });
    });
    await p.goto(`${at}/maps/playtest`);
    const co = (i) => p.locator(`select[name=co${i}]`), groups = () => p.locator('#players select[name^=co] optgroup').count();
    await p.locator('#players select[name=bot]').waitFor();
    const names = (await p.locator('select[name=bot] option').allInnerTexts()).join('; ');      // its owner's hidden bot is there while it can play
    assert.match(names, /mine-on \(hidden\)/); assert.match(names, /mine-only \(only you\)/); assert.match(names, /theirs-off/); assert.doesNotMatch(names, /mine-off/);
    // The bots by who runs them: anyone, as their code is open; Battle Lab; their authors.
    assert.deepEqual(await p.locator('select[name=bot] optgroup').evaluateAll((l) => l.map((g) => [g.label, [...g.children].map((o) => o.value).filter((v) => /^(example|second)-bot$|^flakbot$/.test(v))])), [['Open source', ['second-bot']], ['Run by Battle Lab', ['flakbot']], ['Run by their authors', ['example-bot']]]);
    assert.equal(await groups(), 0);                                    // our bots only: no such choice
    await p.locator('select[name=bot2]').selectOption('flakbot');
    await p.locator('select[name=bot]').selectOption('example-bot');
    assert.equal(await groups(), 2);
    await co(1).selectOption(choiceOf(2));
    const box = p.locator('#co-choice');
    assert.match(await box.innerText(), /Player 1 picks from[\s\S]*Tier 2[\s\S]*Tier 4[\s\S]*AWBW’s Standard tier list/);
    assert.ok(!(await box.innerText()).includes('Tier 1'));
    assert.equal(await p.locator('select[name=co2] optgroup').count(), 0);      // one side only, and it says so
    assert.match(await p.locator('#swap-note').innerText(), /^The bots swap sides every other game, and FlakBot 53 then plays the CO example-bot picked\. So only one side/);
    assert.equal(await p.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true);
    await p.locator('#players').scrollIntoViewIfNeeded();
    if (process.env.SHOTS) { await p.waitForTimeout(1500); await shot(p, `co-choice-${phone ? 'phone' : 'desktop'}`); }
    await p.locator('select[name=funds]').selectOption('2000');
    assert.match(await box.innerText(), /High Funds tier list/);
    await p.locator('input[name=map]').fill('191030');
    await p.waitForTimeout(900);
    await p.locator('#go').click();
    await p.waitForFunction(() => document.getElementById('formerr').textContent === 'stubbed');
    assert.deepEqual(asked[0].cos, [choiceOf(2), 'Andy']);
    await p.locator('select[name=bot]').selectOption('flakbot');        // no bot API bot any more
    assert.equal(await groups(), 0);
    assert.equal(await co(1).inputValue(), 'Andy');
    assert.equal(await box.innerText(), '');
    await ctx.close();
  }
}));

test('a playtest shows the COs that were played', { skip }, () => site(async (browser, at) => {
  const p = await (await browser.newContext(PHONE)).newPage();
  await p.route((u) => u.origin !== at, (r) => r.abort());
  const slot = (n, cos) => ({ n, state: 'claimed', by: 'cloudrun', swap: n % 2 === 1, live_day: 3, ...(cos ? { cos } : {}) });
  await p.route('**/playtest/api/**', (r) => r.fulfill({ json: r.request().url().includes('/p/') ? { id: 'aa11', created: 1, status: 'running', games: 2, cos: [choiceOf(2), 'Max'], visibility: 'unlisted', rules: { funds: 1000, fog: false, banned: [], lab_units: [] },
    map: { id: '1', name: 'A map', width: 10, height: 10, armies: [{ code: 'os', country: 'Orange Star' }, { code: 'bm', country: 'Blue Moon' }] }, lineup: [{ kind: 'outside', name: 'example-bot', label: 'example-bot' }, { kind: 'house', id: 'greedy', label: 'Greedy' }], slots: [slot(0, ['Sami', 'Max']), slot(1)] } : {} }));
  await p.goto(`${at}/maps/playtest?id=aa11`);
  await p.locator('table.games').waitFor();
  assert.match(await p.locator('table.games').innerText(), /Sami – Max/);
  assert.match(await p.locator('table.games th.on-side').first().innerText(), /bot’s choice/i);
  assert.match(await p.locator('.players-head').innerText(), /Bot's choice: Tier 2/);
  await shot(p, 'co-played');
}));

test('a link from a bot’s page picks it', { skip }, () => site(async (browser, at) => {
  const ctx = await browser.newContext(PHONE), p = await ctx.newPage();
  let user = null;
  await p.route((u) => u.origin !== at, (r) => r.abort());
  await p.route('**/playtest/api/**', (r) => {
    const api = new URL(r.request().url()).pathname.replace('/playtest/api/', '');
    if (api === 'me') return r.fulfill({ json: { signin_ready: true, user, left_today: 8, daily: 8, waiting: 0, cap: 60, cos: COS, games: [2], funds: [1000], units: [], default_bans: [], default_lab: [], two_outside: true } });
    return r.fulfill({ json: api === 'bots' ? { bots: [bot('example-bot'), bot('second-bot')] } : {} });
  });
  const picked = p.locator('#players select[name=bot]');
  const at_ = async (path) => { await p.goto(`${at}/maps/playtest${path}`); await p.waitForTimeout(300); };
  await at_('?bot=second-bot');       // signed out: kept until they're back from Twitch
  user = { login: 'someone' };
  await at_(''); assert.equal(await picked.inputValue(), 'second-bot');
  await at_(''); assert.equal(await picked.inputValue(), 'flakbot');      // once
  await at_('?bot=example-bot'); assert.equal(await picked.inputValue(), 'example-bot');
  await at_('?bot=nobody'); assert.equal(await picked.inputValue(), 'flakbot');
}));

test('a home bot: under "Run by Battle Lab", with Battle Lab alone, and only what it plays', { skip }, () => site(async (browser, at) => {
  const ctx = await browser.newContext({ viewport: { width: 1200, height: 1000 } }), p = await ctx.newPage();
  await p.route((u) => u.origin !== at, (r) => r.abort());
  const rules = { max_side: 40, max_area: 1000, funds: true, fog: false, units: false, teams: false, ffa: false, ghosts: false };
  const house = [{ id: 'flakbot', label: 'FlakBot 53', rules: { ...rules, fog: true, units: true, teams: true, ghosts: true } }, { id: 'tinker', label: 'Tinker', author: 'claudepicks', note: 'Plays.', max_games: 8, rules }];
  await p.route('**/playtest/api/**', (r) => {
    const api = new URL(r.request().url()).pathname.replace('/playtest/api/', '');
    return r.fulfill({ json: api === 'me' ? { signin_ready: true, user: { login: 'someone' }, left_today: 8, daily: 8, waiting: 0, cap: 60, cos: COS, games: [2, 4, 6, 8], big_games: [10, 20], credits: 100, funds: [1000, 1500, 2000], units: [], default_bans: [], default_lab: [], bots: house } : {} });
  });
  await p.goto(`${at}/maps/playtest?bot=tinker`);
  const sel = p.locator('select[name=bot]'), option = () => sel.locator('option[value=tinker]');
  await sel.waitFor();
  assert.equal(await option().evaluate((o) => o.parentElement.label), 'Run by Battle Lab');
  assert.equal(await option().isDisabled(), false);
  assert.match(await p.locator('body').textContent(), /By claudepicks/);
  await p.locator('select[name=games]').selectOption('10');
  assert.match(await option().innerText(), /up to 8 games/); assert.ok(await option().isDisabled());
}));
