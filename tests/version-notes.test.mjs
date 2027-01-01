// "What changed?" on a bot's page (server/version_notes.py), with the relay stubbed. The bots are made up.
import assert from 'node:assert/strict';
import test from 'node:test';
import { address, blocks, inline } from '../web/markdown.js';
import { PHONE, botPages, shot, site, skip } from './playtest-browser.mjs';

const WHY = 'Another version of weekend-bot is called v2.', T = 1798545600, X = '<img src=x onerror=alert(1)> says [hi](javascript:alert(1))';
const V = (name, note = null, more) => ({ version: `${name}|`, name, label: name, id: null, at: T, current: false, note, ...more });
const MODULE = { repo: 'https://github.com/example/tank-rush', tag: 'v1', file: 'tank-rush.wasm', license: 'MIT', commit: 'a'.repeat(40), sha256: 'f'.repeat(64), status: 'passed', why: null };
const bot = (name, more) => ({ name, hidden: false, enabled: true, held: false, state: 'up', key: { hint: 'x7Qa', issued: T }, source: null, contact: null, description: null, picture: null, games: 2, renamed: null, test: null, ladder: null, practice: null, notes: [], ...more });
const mine = (bots, out) => ({ user: { login: 'saturday' }, open: true, max: 3, max_games: 4, max_description: 280, max_note: 300, max_title: 30, unwritten: false, modules: true, rated_modules: false, licenses: ['MIT'], ladder: null,
  practice: { per_day: 12, ratings: true }, signup: { operator: 'run@example.iam', per_day: 3 }, bots, ...out });
const PRACTICE = { on: true, rated: true, rating: null, verified: null, commitment: null, proofs: false, today: 0, waits: null, games: 2, version: 'v2' };

for (const [size, view] of [['phone', { ...PHONE, colorScheme: 'light' }], ['wide', { viewport: { width: 1280, height: 900 }, colorScheme: 'dark' }]])
  test(`the box on a bot’s page, ${size}`, { skip }, () => site(async (browser, at) => {
    const c = await browser.newContext(view), p = await c.newPage(), bad = [], posts = [];
    let refuse = false, now = mine([bot('weekend-bot', { practice: PRACTICE, notes: [V('v2', null, { current: true, id: 'c'.repeat(64) }), V('v1', X)], ranked: { id: 'weekend-bot', off: false, blocked: false, in: null, next: null, page: false, held: false, withdrawn: null } }),
      bot('tank-rush', { key: null, module: { playing: MODULE, last: MODULE }, notes: [V('v1', 'Its first one.')] })]);
    p.on('pageerror', (e) => bad.push(e.message)); p.on('dialog', (d) => d.accept());
    await p.route('**/playtest/api/my-bots', (r) => { if (r.request().method() === 'POST') { posts.push(r.request().postDataJSON()); if (refuse) return r.fulfill({ status: 400, json: { error: WHY } }); } return r.fulfill({ json: now }); });
    await botPages(p);
    await p.goto(`${at}/bots/weekend-bot#versions`);
    const tab = (name) => p.getByRole('link', { name, exact: true }).click();
    const press = (name) => p.getByRole('button', { name, exact: true }).click(), box = p.getByLabel('What changed?'), fits = async () => assert.ok(await p.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    // A version whose headers had no note: its card asks, and another version can be picked.
    await press('Edit version names and notes: weekend-bot');
    assert.equal(await box.inputValue(), '');
    await p.locator('select[name=version]').selectOption('v1|'); assert.equal(await box.inputValue(), X);
    const title = p.getByLabel('Name (optional, public)'); assert.equal(await title.inputValue(), 'v1'); await title.fill('v2');
    await box.fill('x'.repeat(301)); await p.getByText('Markdown works. 301 of 300 characters').waitFor(); await press('Save'); assert.equal(posts.length, 0);
    refuse = true; await box.fill('Buys less.'); await press('Save'); await p.getByText(WHY).waitFor();
    assert.equal(await box.inputValue(), 'Buys less.'); assert.equal(await p.locator('select[name=version]').inputValue(), 'v1|');
    assert.equal(await title.inputValue(), 'v2'); await fits(); await shot(p, `notes-form-${size}`);
    refuse = false; await title.fill('Thrifty'); await press('Save');
    await p.getByRole('button', { name: 'Edit version names and notes: weekend-bot' }).waitFor();
    assert.deepEqual(posts.at(-1), { do: 'note', name: 'weekend-bot', version: 'v1|', note: 'Buys less.', title: 'Thrifty' });
    // Where a version starts. It's never needed.
    await tab('Ranked'); await press('Commit to this version: weekend-bot'); await p.getByLabel('Commitment').fill('a'.repeat(64)); await box.fill('New opening.'); await press('Commit');
    await p.getByRole('button', { name: 'Commit to this version: weekend-bot' }).waitFor();
    assert.deepEqual(posts.at(-1), { do: 'commit', name: 'weekend-bot', commitment: 'a'.repeat(64), note: 'New opening.' });
    await p.getByText('Get verified (optional)').click(); await press('Choose Private: weekend-bot'); await p.getByLabel('The two blocks').fill('{}'); await press('Enter');
    await p.getByRole('button', { name: 'Choose Private: weekend-bot' }).waitFor(); assert.deepEqual(posts.at(-1), { do: 'enter', name: 'weekend-bot', blocks: '{}' });
    refuse = true; await p.goto(`${at}/bots/tank-rush#versions`); await press('New version: tank-rush'); await box.fill('Captures more.'); await press('Submit version'); await p.getByText(WHY).waitFor();
    assert.equal(await box.inputValue(), 'Captures more.'); assert.equal(posts.at(-1).note, 'Captures more.'); assert.equal(posts.at(-1).module.note, undefined);
    await press('Cancel'); await p.getByText('What changed in v1:').waitFor(); await p.getByText('Its first one.').waitFor(); await shot(p, `notes-version-${size}`);
    // What an author wrote is only ever text.
    now = mine([bot('weekend-bot', { notes: [V('v1', X)] })]); await p.goto(`${at}/bots/weekend-bot#versions`); await p.getByText(X).waitFor(); assert.equal(await p.locator('#bot img, #bot .note a').count(), 0);
    now = mine([bot('weekend-bot', { notes: [V(null)] })]); await p.reload(); await p.getByRole('button', { name: 'Edit version names and notes: weekend-bot' }).waitFor();
    now = mine([bot('weekend-bot', { notes: [V('v1')] })], { unwritten: true }); await p.reload(); await p.getByText('weekend-bot').first().waitFor(); assert.equal(await p.getByRole('button', { name: /version names|What changed/ }).count(), 0);
    assert.deepEqual(bad, []);
  }));

const say = (t) => inline(t), b = (...kids) => ({ is: 'strong', kids }), i = (...kids) => ({ is: 'em', kids }), a = (href, ...kids) => ({ is: 'a', href, kids }), code = (text) => ({ is: 'code', text });
test('the markdown of a note', () => {
  assert.deepEqual(say('**Bold**, *one* and _two_, `a**b**`, [the *notes*](https://example.com/a_(b)).'), [b('Bold'), ', ', i('one'), ' and ', i('two'), ', ', code('a**b**'), ', ', a('https://example.com/a_(b)', 'the ', i('notes')), '.']);
  assert.deepEqual([say('***both***'), say('**a *b* c**'), say('\\*not\\*')], [[b(i('both'))], [b('a ', i('b'), ' c')], ['*not*']]);
  for (const t of ['**open', '*open', '`open', '[open](https://example.com', '[a]', '2 * 3 * 4', 'snake_case_name', '****', '**', '[](https://example.com)', '# No heading', '<b>x</b><img src=x onerror=alert(1)>', 'https://example.com']) assert.deepEqual(say(t), [t], t);
  for (const u of ['javascript:alert(1)', 'JavaScript:alert(1)', 'data:text/html,x', 'http://example.com', '//example.com', '/bots', 'https:example.com', 'https://', 'https://battlelab.tv@example.com', 'https://a:b@example.com', ' https://example.com']) {
    assert.equal(address(u), '', u); assert.deepEqual(say(`[x](${u})`), [`[x](${u})`], u);
  }
  assert.deepEqual(say('![pic](https://example.com/x.png)'), ['!', a('https://example.com/x.png', 'pic')]);
  assert.deepEqual(say('[a [b](https://example.com/b)](https://example.com/a)'), ['[a ', a('https://example.com/b', 'b'), '](https://example.com/a)']);       // no link in a link
  assert.equal(say('[**<i>x</i>** `y`](https://example.com)')[0].kids[0].kids[0], '<i>x</i>');
  assert.deepEqual(blocks('One\ntwo\n\n- a\n- **b**\n* c\nend\n\n\n').map((x) => [x.is, x.lines.length]), [['p', 2], ['ul', 3], ['p', 1]]);
  for (const t of ['*', '_', '**', '`', '[', '[a](', '\\', '*a', '**a *', '](https://', '- '].map((x) => x.repeat(300 / x.length))) { const from = performance.now(); blocks(t); assert.ok(performance.now() - from < 200, t.slice(0, 9)); }
});
