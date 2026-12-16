// A whole pre-match cycle on the Arena page in headless browsers at 360, 390 and 1300 px: the runner
// announces a game (a board with "prematch"), the page shows what's up next with a countdown over the
// board and on Bet, a signed-in viewer taps a simple bet that fills, and when the first move comes the
// simple bets close (Trade stays), while the win model's odds stay up, labeled.
// Needs a relay that will announce a game (BASE, default http://127.0.0.1:8841; PAGE, the page's origin,
// default BASE; WAIT, seconds to wait for an announcement, default 1200), QA_TOKEN (the test sign-in
// token: HMAC of MARKET_SECRET, see server/market.py) and playwright (PLAYWRIGHT=<its index.mjs>);
// skips without them.   QA_TOKEN=... node tests/market-prematch.test.mjs
import { pathToFileURL } from 'node:url';
import assert from 'node:assert/strict';

let chromium;
try { ({ chromium } = await import(process.env.PLAYWRIGHT ? pathToFileURL(process.env.PLAYWRIGHT).href : 'playwright')); }
catch { console.log('market-prematch: skipped (no playwright)'); process.exit(0); }
if (!process.env.QA_TOKEN) { console.log('market-prematch: skipped (no QA_TOKEN)'); process.exit(0); }
const base = process.env.BASE ?? 'http://127.0.0.1:8841';
const pageBase = process.env.PAGE ?? base;
const API = base + '/market/v1';
const tag = Date.now() % 100000;
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const state = async () => (await fetch(API + '/state', { cache: 'no-store' })).json();
const log = (...a) => console.log(new Date().toISOString().slice(11, 19), ...a);

// An announced game, with at least 40 s of its window left (time to load three pages and bet).
let st;
for (const until = Date.now() + 1000 * Number(process.env.WAIT ?? 1200); ; await sleep(3000)) {
  st = await state();
  if (st.phase === 'prematch' && st.starts_at && st.starts_at - Date.now() / 1000 > 40) break;
  assert.ok(Date.now() < until, 'no announced game in time');
}
const game = st.market.id;
log(`market ${game} announced: ${st.market.title}; first move in about ${Math.round(st.starts_at - Date.now() / 1000)} s`);
assert.ok(st.model?.length === st.market.outcomes.length, 'the model\'s odds');

const browser = await chromium.launch({ headless: true });
const views = [['phone', { viewport: { width: 360, height: 800 }, hasTouch: true, isMobile: true }],
  ['phone390', { viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true }],
  ['desktop', { viewport: { width: 1300, height: 900 } }]];
const pages = [];
for (const [label, opts] of views) {
  const r = await fetch(`${base}/market/auth/test?name=pm${label}${tag}`, { method: 'POST', headers: { Authorization: `Bearer ${process.env.QA_TOKEN}` } });
  assert.equal(r.status, 200, 'test sign-in');
  const sess = (await r.json()).session;
  const ctx = await browser.newContext(opts);
  const page = await ctx.newPage();
  const errors = [];
  page.on('pageerror', (e) => errors.push(e.message));
  const press = (loc) => (label.startsWith('phone') ? loc.tap() : loc.click());
  await page.goto(`${pageBase}/arena`);
  await page.evaluate((s) => localStorage.setItem('battle-lab-market-session', s), sess);
  await page.goto(`${pageBase}/arena`);
  // Up next: over the board and on Bet, with the countdown; the model's odds, labeled.
  await page.locator('#stage .mk-band', { hasText: 'Up next' }).waitFor({ timeout: 20000 });
  assert.match(await page.locator('#stage .mk-band span').innerText(), /First move in about \d+:\d\d|any moment/);
  await page.locator('#xbet .mk-next', { hasText: 'Up next' }).waitFor();
  assert.match(await page.locator('#xbet .mk-model').first().innerText(), /^Win model: \d+% to win$/);
  // A simple bet: 10 gold on the first side.
  await press(page.locator('#xbet button[data-amt="10"]'));
  await press(page.locator('#xbet button[data-buy]').first());
  await page.locator('#xbet .mk-msg', { hasText: 'Bought' }).waitFor({ timeout: 10000 });
  const side = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  assert.ok(side <= 0, `${label}: the page scrolls sideways by ${side}px`);
  await page.screenshot({ path: `${process.env.SHOTS ?? '/tmp'}/prematch-${label}.png` });
  const me = await (await fetch(API + '/me', { headers: { Authorization: `Bearer ${sess}` } })).json();
  assert.ok(me.account.positions.length === 1 && me.account.positions[0].shares > 0, `${label}: the bet is held`);
  pages.push({ label, page, errors, ctx });
  log(`${label}: bet placed in the window`);
}
// The first move: the simple bets close on every page; Trade and the model's odds stay.
for (const until = Date.now() + 15 * 60 * 1000; ; await sleep(2000)) {
  st = await state();
  if (st.market?.id !== game || st.phase !== 'prematch') break;
  assert.ok(Date.now() < until, 'the first move never came');
}
assert.equal(st.market.id, game);
assert.equal(st.phase, 'live');
log(`market ${game}: first move; pre-match closed`);
for (const { label, page, errors, ctx } of pages) {
  await page.locator('#xbet .meta', { hasText: 'Pre-match betting closed at the first move' }).waitFor({ timeout: 20000 });
  assert.equal(await page.locator('#xbet button[data-buy]').count(), 0, `${label}: no simple bets after the first move`);
  assert.equal(await page.locator('#stage .mk-band').count(), 0, `${label}: no countdown after the first move`);
  assert.ok(await page.locator('#xbet .mk-model').count() > 0, `${label}: the model's odds stay`);
  assert.equal(await page.locator('#xbet .seg button[data-view="trade"]').count(), 1, `${label}: Trade stays`);
  const side = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  assert.ok(side <= 0, `${label}: the page scrolls sideways by ${side}px`);
  await page.screenshot({ path: `${process.env.SHOTS ?? '/tmp'}/live-${label}.png` });
  assert.deepEqual(errors, []);
  await ctx.close();
  log(`${label}: closed at the first move`);
}
await browser.close();
console.log('market-prematch ok');
