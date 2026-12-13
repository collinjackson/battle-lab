// The leaderboard's page flow in a headless browser (phone and desktop): a won run's record
// (RECORD, a libaw::runcheck JSON from a scripted win) offered on the end card, the nickname
// submitted, the relay's replay verifying it, the board shown with the player's row, and the
// same board at /campaign/leaderboard. Needs a running relay (BASE, default http://127.0.0.1:8791,
// with AWBW_REPLAY_BIN set) and playwright (PLAYWRIGHT=<path to index.mjs>); skips without them.
//   RECORD=win.json node tests/board-client.mjs
import { readFileSync } from 'node:fs';
import { pathToFileURL } from 'node:url';
import assert from 'node:assert/strict';

let chromium;
try { ({ chromium } = await import(process.env.PLAYWRIGHT ? pathToFileURL(process.env.PLAYWRIGHT).href : 'playwright')); }
catch { console.log('board-client: skipped (no playwright)'); process.exit(0); }
const base = process.env.BASE ?? 'http://127.0.0.1:8791';
const base_record = JSON.parse(readFileSync(process.env.RECORD ?? 'win.json', 'utf8'));
let n = Date.now() % 100000;   // a first action's seed is no luck: another record, the same game, so each run is new to the board
const day = Number(process.env.DAY ?? 13);
const browser = await chromium.launch({ headless: true });
const NICK = `Tester${Date.now() % 1000}`;
for (const [label, ctxOpts] of [['desktop', { viewport: { width: 1300, height: 900 } }], ['phone', { viewport: { width: 400, height: 860 }, hasTouch: true, isMobile: true }]]) {
  const ctx = await browser.newContext(ctxOpts);
  const page = await ctx.newPage();
  const record = { ...base_record, log: base_record.log.map((e, i) => (i === 0 ? [e[0], n++] : e)) };
  const errors = [];
  page.on('pageerror', (e) => errors.push(e.message));
  await page.goto(`${base}/campaign`);
  const frame = page.frameLocator('iframe');
  await frame.locator('#board').waitFor({ state: 'visible', timeout: 30000 });
  // The frame reports the win as it does at the game's end.
  const inner = page.frames().find((f) => f.url().includes('/libaw/web/practice.html'));
  await inner.evaluate(({ record, day }) => {
    document.getElementById('p-over').hidden = false;
    parent.postMessage({ type: 'libaw-play', game: 1, event: 'over', won: true, day, run: record }, location.origin);
  }, { record, day });
  const nick = frame.locator('#lb-panel input[name=nick]');
  await nick.waitFor({ timeout: 5000 });
  const name = label === 'phone' ? 'fuck' : NICK;   // a filtered name goes up as anonymous
  await nick.fill(name);
  await frame.locator('#lb-panel button[type=submit]').click();
  await frame.locator('#lb-panel .lb tr.you').waitFor({ timeout: 20000 }).catch(async (e) => { console.log(await frame.locator('#lb-panel').innerText()); throw e; });
  const mine = await frame.locator('#lb-panel .lb tr.you').innerText();
  assert.match(mine, label === 'phone' ? /anonymous/ : new RegExp(NICK), `${label}: own row ${mine}`);
  assert.match(await frame.locator('#lb-panel .lb-note').first().innerText(), /Verified: day \d+, rank \d+/);
  // A second submit of the same run is refused by the relay (shown by the page only through its note).
  const r = await page.evaluate(async ({ record, day, base }) => (await fetch(`${base}/campaign/run`, { method: 'POST', body: JSON.stringify({ run: record, day }) })).json(), { record, day, base });
  assert.equal(r.ok, false);
  assert.deepEqual(errors, [], `${label}: page errors`);
  await ctx.close();
}
const ctx = await browser.newContext({ viewport: { width: 400, height: 860 } });
const page = await ctx.newPage();
await page.goto(`${base}/campaign/leaderboard`);
await page.locator('table.lb tbody tr').first().waitFor({ timeout: 10000 });
const text = await page.locator('table.lb').innerText();
assert.match(text, /day \d+/);
await browser.close();
console.log('board-client ok: submit, verify, board on the end card and the leaderboard page (desktop and phone)');
