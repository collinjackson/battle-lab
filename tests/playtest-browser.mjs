// A headless browser on the site's own files (web/), for the playtest pages' tests, when PLAYWRIGHT names a playwright (or
// playwright-core) folder. CHANNEL (default "chrome") picks the browser. The tests stub the API: nothing is ever requested.
//   PLAYWRIGHT=/path/to/node_modules/playwright-core node --test tests/playtest-form.test.mjs tests/playtest-cancel.test.mjs
import { createServer } from 'node:http';
import { existsSync, readFileSync } from 'node:fs';
import { join, resolve } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

export const WEB = resolve(fileURLToPath(import.meta.url), '../../web');
const PW = process.env.PLAYWRIGHT;
export const skip = !PW && 'set PLAYWRIGHT';
export const PHONE = { viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true };
const TYPES = { html: 'text/html', js: 'text/javascript', css: 'text/css', svg: 'image/svg+xml' };

/** Runs test(browser, at): at is the site's address. */
export async function site(test) {
  const server = createServer((q, r) => {
    const path = new URL(q.url, 'http://x').pathname, file = path === '/maps/playtest' ? 'map-playtest.html' : path.slice(1);
    const body = file === 'config.js' ? 'window.BATTLE_LAB_RELAY = location.origin;' : !file.includes('..') && existsSync(join(WEB, file)) ? readFileSync(join(WEB, file)) : null;
    r.writeHead(body == null ? 404 : 200, { 'content-type': TYPES[file.split('.').pop()] ?? 'text/plain' }).end(body);
  });
  await new Promise((ok) => server.listen(0, '127.0.0.1', ok));
  const m = await import(pathToFileURL(join(PW, 'index.js')).href);
  // The headless shell if it's installed (`playwright-core install chromium-headless-shell`): Chrome itself flashes its icon in a Mac's Dock at every start.
  const pw = m.chromium ?? m.default.chromium, start = (channel) => pw.launch({ headless: true, channel });
  const browser = process.env.CHANNEL ? await start(process.env.CHANNEL) : await start('chromium-headless-shell').catch(() => start('chrome'));
  try { await test(browser, `http://127.0.0.1:${server.address().port}`); } finally { await browser.close(); server.close(); }
}
/** The pages under /bots, as the site serves them: the list and the form (bots.html), and each bot's own page. profiles: what the relay says of a bot to everyone, by its page's name; none is a 404. */
export async function botPages(p, profiles = {}) {
  await p.route((u) => /^\/bots(\/[^.]*)?$/.test(u.pathname), (r) => r.fulfill({ body: readFileSync(join(WEB, /^\/bots(\/new)?$/.test(new URL(r.request().url()).pathname) ? 'bots.html' : 'bot.html'), 'utf8'), contentType: 'text/html' }));
  await p.route('**/playtest/api/profile/**', (r) => { const d = profiles[/([^/]+)\.json$/.exec(new URL(r.request().url()).pathname)[1]]; return d ? r.fulfill({ json: d }) : r.fulfill({ status: 404, json: {} }); });
}
/** A picture of the page in SHOTS, when that is set. */
export const shot = (page, name) => process.env.SHOTS && page.screenshot({ path: join(process.env.SHOTS, `${name}.png`) });
