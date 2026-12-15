// The order-book preview's page flow in a headless browser (phone and desktop): /arena?market=preview
// shows the Trade tab's ladder (the House labeled); another account offers 15 shares through the API;
// a limit buy placed from the page's form takes the market maker up to that price, then the
// 15 (book to book), and the rest waits in the book (a partial fill); it's cancelled from the page. The plain /arena page has no Trade tab and shows percentages, as before.
// Needs a relay with an open Arena market (BASE, default http://127.0.0.1:8841; PAGE, the page's
// origin, default BASE), QA_TOKEN (the preview's test sign-in token: HMAC of MARKET_SECRET, see
// server/market.py) and playwright (PLAYWRIGHT=<path to playwright's index.mjs>); skips without them.
//   QA_TOKEN=... node tests/market-book.test.mjs
import { pathToFileURL } from 'node:url';
import assert from 'node:assert/strict';

let chromium;
try { ({ chromium } = await import(process.env.PLAYWRIGHT ? pathToFileURL(process.env.PLAYWRIGHT).href : 'playwright')); }
catch { console.log('market-book: skipped (no playwright)'); process.exit(0); }
if (!process.env.QA_TOKEN) { console.log('market-book: skipped (no QA_TOKEN)'); process.exit(0); }
const base = process.env.BASE ?? 'http://127.0.0.1:8841';
const pageBase = process.env.PAGE ?? base;
const API = base + '/market/preview/v1';
const tag = Date.now() % 100000;

async function signIn(name) {
  const r = await fetch(`${base}/market/preview/auth/test?name=${name}`, { method: 'POST', headers: { Authorization: `Bearer ${process.env.QA_TOKEN}` } });
  assert.equal(r.status, 200, 'test sign-in');
  return (await r.json()).session;
}
const call = async (sess, path, opts = {}) => (await fetch(API + path, { ...opts, headers: { Authorization: `Bearer ${sess}`, 'Content-Type': 'application/json' } })).json();

const state = await (await fetch(API + '/state')).json();
assert.ok(state.market?.status === 'open', 'an open market');
assert.ok(state.book && ['prematch', 'live'].includes(state.phase));

const browser = await chromium.launch({ headless: true });
for (const [label, ctxOpts] of [['desktop', { viewport: { width: 1300, height: 900 } }], ['phone', { viewport: { width: 360, height: 800 }, hasTouch: true, isMobile: true }]]) {
  const buyer = await signIn(`pb${label}${tag}`), seller = await signIn(`ps${label}${tag}`);
  const ctx = await browser.newContext(ctxOpts);
  const page = await ctx.newPage();
  const errors = [];
  // On a phone, /arena's header overflows 360 px (an older layout issue), the page is zoomed out to fit,
  // and Playwright's tap point can land off the button below the fold; there the click is sent directly.
  const press = async (loc) => {
    if (label !== 'phone') return loc.click();
    await loc.evaluate((e) => e.scrollIntoView({ block: 'center' }));
    return loc.dispatchEvent('click');
  };
  page.on('pageerror', (e) => errors.push(e.message));
  // The plain page first: unchanged (no Trade tab, odds in %).
  await page.goto(`${pageBase}/arena`);
  await page.locator('#xbet .seg button[data-view="bet"]').waitFor({ timeout: 20000 });
  assert.equal(await page.locator('#xbet button[data-view="trade"]').count(), 0, 'no Trade tab on /arena');
  await page.locator('#xbet .mk-p').first().waitFor({ timeout: 20000 });
  assert.match(await page.locator('#xbet .mk-p').first().innerText(), /%$/);
  // The preview, signed in as the buyer.
  await page.evaluate((s) => localStorage.setItem('battle-lab-market-preview-session', s), buyer);
  await page.goto(`${pageBase}/arena?market=preview`);
  await page.locator('#xbet .mk-preview').waitFor({ timeout: 20000 });
  await page.locator('#xbet .mk-p').first().waitFor({ timeout: 20000 });
  assert.match(await page.locator('#xbet .mk-p').first().innerText(), /¢$/, 'cents on the preview');
  await press(page.locator('#xbet button[data-view="trade"]'));
  await page.locator('#mk-ladder .mk-ladder').waitFor();
  assert.ok(await page.locator('#mk-ladder td.mk-tag', { hasText: 'House' }).count() >= 1, 'the House is labeled');
  // The seller buys a little of the first side and offers 15 shares just above the market maker.
  const st = await (await fetch(API + '/book')).json();
  const out = [...st.outcomes].sort((a, b) => Math.round(Math.abs(a.curve - 50)) - Math.round(Math.abs(b.curve - 50)) || a.curve - b.curve)[0];   // nearest 50¢ (the cheaper on a tie)
  if (out.id !== (await page.locator('#mk-outs button[aria-pressed="true"]').getAttribute('data-out')) * 1) await press(page.locator(`#mk-outs button[data-out="${out.id}"]`));
  const b1 = await call(seller, '/orders', { method: 'POST', body: JSON.stringify({ side: 'buy', outcome_id: out.id, amount: Math.ceil(16 * Math.min(0.99, out.curve / 100 + 0.02)) }) });
  assert.equal(b1.status, 'filled');
  const now = (await (await fetch(API + '/book')).json()).outcomes.find((o) => o.id === out.id);
  const px = Math.ceil(now.curve + 0.01);
  assert.ok(px <= 99 && px < (now.asks[0]?.price ?? 100), `room between the curve (${now.curve}) and the best ask (${now.asks[0]?.price})`);
  const ask = await call(seller, '/orders', { method: 'POST', body: JSON.stringify({ type: 'limit', side: 'sell', outcome_id: out.id, price: px, shares: 15 }) });
  assert.equal(ask.status, 'open', JSON.stringify(ask));
  await page.locator(`#mk-ladder tr.ask[data-px="${px}"]`).waitFor({ timeout: 10000 });
  await press(page.locator(`#mk-ladder tr.ask[data-px="${px}"] td`).first());          // a tap fills in the price (and Buy)
  assert.equal(await page.locator('#mk-form input[name=price]').inputValue(), String(px));
  // Enough to take the market maker up to px (b = 2000), the 15, and 100 more that wait.
  const logit = (c) => Math.log(c / (100 - c));
  const size = Math.ceil(2000 * (logit(px) - logit(now.curve)) + 15 + 100);
  assert.ok(size * px / 100 < 900, `affordable (${size} at ${px}¢)`);
  await page.locator('#mk-form input[name=shares]').fill(String(size));
  assert.match(await page.locator('#mk-cost').innerText(), /Costs at most/);
  await press(page.locator('#mk-form button[type=submit]'));
  await page.locator('#xbet .mk-msg', { hasText: 'Partly filled' }).waitFor({ timeout: 10000 })
    .catch(async (e) => { console.log('message:', await page.locator('#xbet .mk-msg').innerText().catch(() => '(none)'), 'ask:', JSON.stringify(await call(seller, '/orders/' + ask.id))); throw e; });
  const sold = (await call(seller, '/orders/' + ask.id));
  assert.equal(sold.status, 'filled', 'the ask filled, book to book');
  assert.ok(Math.abs(sold.avg_price - px) < 1e-6, 'at its own price');
  const me = await call(buyer, '/me');
  const mine = me.account.open_orders.find((o) => o.price === px && o.outcome_id === out.id);
  assert.ok(mine && mine.filled >= 15 && mine.status === 'partial', JSON.stringify(me.account.open_orders));
  await page.locator('#mk-mine tr', { hasText: `${px}¢` }).waitFor({ timeout: 10000 });
  // Nothing in the Bet pane sticks out of it, on a phone too. (The page's header overflows at 360 px
  // on /arena already; that's not this pane's.)
  const wide = await page.evaluate(() => { const box = document.getElementById('xbet').getBoundingClientRect();
    return [...document.querySelectorAll('#xbet *')].map((e) => e.getBoundingClientRect().right - box.right).reduce((a, b) => Math.max(a, b), 0); });
  assert.ok(wide <= 1, `the Bet pane overflows by ${wide}px`);
  await page.screenshot({ path: `${process.env.SHOTS ?? '/tmp'}/market-book-${label}.png`, fullPage: false });
  // Cancel from the page.
  const cancel = page.locator(`#mk-mine button[data-cancel="${mine.id}"]`);
  await cancel.evaluate((e) => e.scrollIntoView({ block: 'center' }));
  await press(cancel);
  await page.locator('#xbet .mk-msg', { hasText: 'Cancelled' }).waitFor({ timeout: 10000 });
  const after = await call(buyer, '/me');
  assert.equal(after.account.open_orders.length, 0);
  assert.equal(after.account.locked, 0);
  // Pre-match / live: the simple buttons follow the phase.
  await press(page.locator('#xbet button[data-view="bet"]'));
  const phase = (await (await fetch(API + '/state')).json()).phase;
  assert.equal(await page.locator('#xbet button[data-buy]').count() > 0, phase === 'prematch', `buttons in phase ${phase}`);
  // Leave little behind: both sell what they hold.
  for (const who of [seller, buyer]) await call(who, '/orders', { method: 'POST', body: JSON.stringify({ side: 'sell', outcome_id: out.id, all: true }) });
  assert.deepEqual(errors, []);
  await ctx.close();
  console.log(`market-book ${label} ok (phase ${phase}, ${px}¢: ${mine.filled.toFixed(1)} of ${size} filled, then cancelled)`);
}
await browser.close();
