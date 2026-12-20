// Render each chart of the /stats page alone at 1600x900 (?card=<chart>) to PNG, headless, for the
// dataset card. Serves web/ locally with the given stats.json; nothing leaves the machine.
//   node tools/stats_png.mjs [stats.json] [outdir]     (PLAYWRIGHT=/path/to/playwright/index.mjs if not installed)
import { createServer } from 'node:http';
import { readFileSync, mkdirSync, existsSync } from 'node:fs';
import { join, extname, dirname, resolve } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const WEB = join(dirname(fileURLToPath(import.meta.url)), '..', 'web');
const statsPath = resolve(process.argv[2] ?? join(WEB, 'stats.json'));
const out = resolve(process.argv[3] ?? 'stats-png');
const CHARTS = ['first', 'monthly', 'cos', 'co_tiers', 'strength', 'matchups', 'days', 'maps', 'formats', 'tiers', 'validity'];
const TYPES = { '.html': 'text/html', '.js': 'text/javascript', '.css': 'text/css', '.json': 'application/json', '.svg': 'image/svg+xml' };

const { chromium } = await import(process.env.PLAYWRIGHT ? pathToFileURL(process.env.PLAYWRIGHT).href : 'playwright');
const server = createServer((req, res) => {
  const p = new URL(req.url, 'http://x').pathname;
  const file = p === '/stats.json' ? statsPath : join(WEB, p === '/stats' ? 'stats.html' : p);
  if (!file.startsWith(WEB) && file !== statsPath || !existsSync(file)) { res.writeHead(404); return res.end(); }
  res.writeHead(200, { 'content-type': TYPES[extname(file)] ?? 'application/octet-stream' });
  res.end(readFileSync(file));
}).listen(0, '127.0.0.1');
await new Promise(r => server.once('listening', r));
const base = `http://127.0.0.1:${server.address().port}`;
mkdirSync(out, { recursive: true });
const browser = await chromium.launch({ headless: true });
const page = await browser.newPage({ viewport: { width: 1600, height: 900 }, colorScheme: 'light' });
page.on('pageerror', e => console.error('page error:', e.message));
for (const id of CHARTS) {
  await page.goto(`${base}/stats?card=${id}`);
  try { await page.waitForSelector('body[data-ready]', { timeout: 15000 }); } catch { console.error(`${id}: did not render`); continue; }
  if (await page.getAttribute('body', 'data-ready') !== '1') { console.log(`${id}: no data, skipped`); continue; }
  await page.screenshot({ path: join(out, `${id}.png`) });
  console.log(`${id}.png`);
}
await browser.close();
server.close();
