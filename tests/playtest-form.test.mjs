// The playtest form (web/map-playtest.html): only the Start playtest button starts a playtest, never Enter in a field.
// In a real browser too when PLAYWRIGHT names a playwright (or playwright-core) folder; its API is stubbed, so nothing
// is ever requested. CHANNEL (default "chrome") picks the browser; it always runs headless.
//   PLAYWRIGHT=/path/to/node_modules/playwright-core node --test tests/playtest-form.test.mjs
import assert from 'node:assert/strict';
import test from 'node:test';
import { createServer } from 'node:http';
import { existsSync, readFileSync } from 'node:fs';
import { join, resolve } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const WEB = resolve(fileURLToPath(import.meta.url), '../../web');
const page = readFileSync(join(WEB, 'map-playtest.html'), 'utf8');

test('no button submits the form', () => {
  const form = page.slice(page.indexOf('<form'), page.indexOf('</form>'));
  for (const b of form.match(/<button[^>]*>/g)) assert.match(b, /type="button"/);
  assert.doesNotMatch(form, /type="(submit|image)"/);
  assert.match(form, /<input name="map"[^>]*enterkeyhint="done"/);
});

const PW = process.env.PLAYWRIGHT;
test('Enter, Done, the button and its keys, on a phone and a desktop', { skip: !PW && 'set PLAYWRIGHT' }, async () => {
  const TYPES = { html: 'text/html', js: 'text/javascript', css: 'text/css', svg: 'image/svg+xml' };
  const server = createServer((q, r) => {
    const path = new URL(q.url, 'http://x').pathname, file = path === '/maps/playtest' ? 'map-playtest.html' : path.slice(1);
    const body = file === 'config.js' ? 'window.BATTLE_LAB_RELAY = location.origin;' : !file.includes('..') && existsSync(join(WEB, file)) ? readFileSync(join(WEB, file)) : null;
    r.writeHead(body == null ? 404 : 200, { 'content-type': TYPES[file.split('.').pop()] ?? 'text/plain' }).end(body);
  });
  await new Promise((ok) => server.listen(0, '127.0.0.1', ok));
  const at = `http://127.0.0.1:${server.address().port}`;
  const m = await import(pathToFileURL(join(PW, 'index.js')).href);
  const browser = await (m.chromium ?? m.default.chromium).launch({ headless: true, channel: process.env.CHANNEL ?? 'chrome' });
  try {
    for (const phone of [true, false]) {
      const ctx = await browser.newContext(phone ? { viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true } : {});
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
      if (process.env.SHOTS) await p.screenshot({ path: join(process.env.SHOTS, `form-${phone ? 'phone' : 'desktop'}.png`) });
      await ctx.close();
    }
  } finally { await browser.close(); server.close(); }
});
