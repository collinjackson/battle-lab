// The playtest form (web/map-playtest.html): only the Start playtest button starts a playtest, never Enter in a field.
// In a real browser too (playtest-browser.mjs).
import assert from 'node:assert/strict';
import test from 'node:test';
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { PHONE, shot, site, skip, WEB } from './playtest-browser.mjs';

const page = readFileSync(join(WEB, 'map-playtest.html'), 'utf8');

test('no button submits the form', () => {
  const form = page.slice(page.indexOf('<form'), page.indexOf('</form>'));
  for (const b of form.match(/<button[^>]*>/g)) assert.match(b, /type="button"/);
  assert.doesNotMatch(form, /type="(submit|image)"/);
  assert.match(form, /<input name="map"[^>]*enterkeyhint="done"/);
});

test('Enter, Done, the button and its keys, on a phone and a desktop', { skip }, () => site(async (browser, at) => {
  for (const phone of [true, false]) {
    const ctx = await browser.newContext(phone ? PHONE : {});
    const p = await ctx.newPage(), asked = [], looked = [];
    await p.route((u) => u.origin !== at, (r) => r.abort());
    await p.route('**/playtest/api/**', (r) => {
      const u = new URL(r.request().url()), api = u.pathname.replace('/playtest/api/', '');
      if (api === 'new') { asked.push(r.request().postDataJSON()); return r.fulfill({ status: 429, json: { error: 'stubbed' } }); }
      if (api === 'map') looked.push(u.searchParams.get('m'));
      return r.fulfill({ json: { me: { signin_ready: true, user: { login: 'tester' }, left_today: 9, daily: 10, waiting: 0, cap: 12, cos: ['Andy', 'Max'], units: ['Infantry', 'Stealth', 'Black Bomb'],
        bots: [{ id: 'flakbot', label: 'FlakBot 53', default: true, rules: { fog: true, funds: true, units: true } }] },
      map: { id: 12345, name: 'Test Map', width: 20, height: 20, armies: [{ code: 'os', country: 'Orange Star' }, { code: 'bm', country: 'Blue Moon' }] },
      bots: { bots: [] } }[api] ?? { playtests: [] } });
    });
    await p.goto(`${at}/maps/playtest`);
    await p.waitForFunction(() => document.querySelector('#go').onclick);
    const map = p.locator('input[name=map]'), focused = () => p.evaluate(() => document.activeElement?.name || document.activeElement?.id || document.activeElement?.tagName);

    // Enter in the map field: looked up at once, the keyboard closed, nothing sent.
    await map.fill('12345');
    await map.press('Enter');
    assert.equal(await focused(), 'BODY');
    await p.getByRole('link', { name: 'Test Map' }).waitFor();
    await p.waitForTimeout(600);
    assert.deepEqual(looked, ['12345'], 'looked up once');
    // The seeds, and the radio buttons and checkboxes, where Enter submits a form too.
    await p.locator('#seeds summary').click();
    const seed = p.getByLabel('Game 1 luck seed');
    assert.equal(await seed.getAttribute('enterkeyhint'), 'done');
    await seed.fill('7'); await seed.press('Enter');
    assert.equal(await focused(), 'BODY');
    await p.locator('input[name=visibility][value=unlisted]').check();
    await p.locator('input[name=visibility][value=unlisted]').press('Enter');
    await p.locator('details.units summary').first().click();
    await p.locator('input[name=ban]').first().press('Enter');
    // A keyboard that submits the form itself, with no Enter key.
    await p.evaluate(() => document.querySelector('#form').requestSubmit());
    await p.waitForTimeout(200);
    assert.equal(asked.length, 0, 'Enter never starts a playtest');
    assert.equal(p.url(), `${at}/maps/playtest`);

    // The button: a tap or click, Enter and Space. No map: the browser asks for one.
    const go = p.locator('#go');
    for (const press of [() => (phone ? go.tap() : go.click()), () => go.press('Enter'), () => go.press('Space')]) {
      const n = asked.length;
      await press();
      await p.getByText('stubbed').waitFor();
      await p.waitForFunction(() => document.querySelector('#go').textContent === 'Start playtest');
      assert.equal(asked.length, n + 1);
    }
    assert.equal(asked[0].map, '12345');
    assert.equal(asked[0].visibility, 'unlisted');
    assert.equal(asked[0].seeds[0][0], 7);
    await map.fill('');
    await go.click();
    await p.waitForTimeout(200);
    assert.equal(asked.length, 3);
    assert.equal(await focused(), 'map');
    await shot(p, `form-${phone ? 'phone' : 'desktop'}`);
    await ctx.close();
  }
}));

test('a map larger than a bot plays: off in the list, with why, and said of a bot picked before', { skip }, () => site(async (browser, at) => {
  const p = await (await browser.newContext(PHONE)).newPage(), outside = (name, max_side) => ({ name, label: name, author: 'someone', up: true, note: 'By someone.', link: null, caps: { at_once: 1 }, rules: { max_side, max_area: 1000, funds: [1000], fog: false, cos: null } });
  await p.route((u) => u.origin !== at, (r) => r.abort());
  await p.route('**/playtest/api/**', (r) => {
    const u = new URL(r.request().url()), api = u.pathname.replace('/playtest/api/', ''), width = Number(u.searchParams.get('m'));
    return r.fulfill({ json: { me: { signin_ready: true, user: { login: 'tester' }, left_today: 9, daily: 10, waiting: 0, cap: 12, cos: ['Andy', 'Max'], units: [], two_outside: true, bots: [{ id: 'flakbot', label: 'FlakBot 53', default: true, rules: { fog: true, funds: true, units: true } }] },
      map: { id: width, name: `Wide ${width}`, width, height: 20, armies: [{ code: 'os', country: 'Orange Star' }, { code: 'bm', country: 'Blue Moon' }] }, bots: { bots: [outside('small-bot', 28), outside('any-bot', 40)] } }[api] ?? { playtests: [] } });
  });
  await p.goto(`${at}/maps/playtest`);
  const pick = p.locator('select[name=bot]'), option = (name) => pick.locator(`option[value=${name}]`), map = async (n) => { await p.locator('input[name=map]').fill(String(n)); await p.getByRole('link', { name: `Wide ${n}` }).waitFor(); };
  await pick.waitFor(); await map(28); await pick.selectOption('small-bot');
  await map(29);
  assert.equal(await option('small-bot').evaluate((o) => o.disabled), true); assert.equal(await option('any-bot').evaluate((o) => o.disabled), false);
  assert.equal(await option('small-bot').textContent(), 'small-bot (maps up to 28 a side and 1,000 tiles)');
  await p.getByText('small-bot can’t play this: maps up to 28 a side and 1,000 tiles.').waitFor(); await shot(p, 'playtest-too-big');
  await map(28); assert.equal(await option('small-bot').evaluate((o) => o.disabled), false);
}));
