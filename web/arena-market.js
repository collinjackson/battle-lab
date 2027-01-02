// The Arena Market on the Arena page (server/market.py, docs/market.md): play-money bets on the
// game on the board. The odds, your gold and positions, buy and sell, recent trades, the last
// result, the leaderboards and your API key. Signing in goes through Twitch on the relay, which
// sends you back here with a session in the address's #fragment; the page keeps it in this browser.
// Bet (the main view): the announced game, a countdown, and simple pre-match bets that close at its
// first move; the win model's odds all game. Trade (secondary): limit orders on a price ladder
// (docs/market-orderbook.md). Prices in cents. (?market=preview, the old preview's address, is this.)
// Agents: an agent signing in by code (docs/market.md "Agents") sends its person here with ?code=;
// the code is kept across the Twitch sign-in, and Bet asks them to check it and approve. API lists
// the agents approved, to revoke. Trades show "via <agent>" and the bettor's note, as text.
import { esc, gold, RELAY, COS, meter, portrait } from './lab.js';
import { seatCard, statsLine, kGold, portraitCache } from './seat-card.js';
import { streamMapLine } from './map-credit.js';
import { sources, standing } from './bot-picture.js';
import { rated } from './lab.js';
import { pickResult } from './rated-core.js';
import { params as rotation, bgLive, bgUrl, switchedOff, RESULT_MS, tourneyLive, tourneyUrl, featuredUrl } from './stream-rotation.js';

// The stream's kiosk view (?stream=1). Declared first: the polling below reads it at load.
const STREAM = document.documentElement.classList.contains('stream');
const $ = (id) => document.getElementById(id);
const API = RELAY + '/market/v1';
const KEY = 'battle-lab-market-session';
const CODE = 'battle-lab-agent-code';
const BACK = 'battle-lab-market-back';   // the tab a sign-in began on, to come back to
const M = { state: null, me: null, session: null, view: 'bet', lb: 'gold', amount: 50, busy: false, msg: '', ws: null, key: null,
  out: null, side: 'buy', price: '', shares: 100, agent: null, grants: null };

// A session handed back by the sign-in (or its error), then out of the address bar.
{
  const h = new URLSearchParams(location.hash.slice(1));
  if (h.get('market_session')) { try { localStorage.setItem(KEY, h.get('market_session')); } catch {} }
  if (h.get('market_error')) M.msg = 'Signing in didn’t work. Try again.';
  if (h.get('market_session') || h.get('market_error')) {
    history.replaceState(null, '', location.pathname + location.search);
    try { const v = sessionStorage.getItem(BACK); if (['bet', 'trade', 'api'].includes(v)) M.view = v; sessionStorage.removeItem(BACK); } catch {}
  }
  try { M.session = localStorage.getItem(KEY); } catch {}
}

// An agent's sign-in code (?code=ABCD-1234), kept in this tab until it's approved or denied, so it
// survives the trip through Twitch's sign-in.
{
  const q = new URLSearchParams(location.search);
  const c = q.get('code');
  if (c) {
    try { sessionStorage.setItem(CODE, c); } catch {}
    q.delete('code');
    history.replaceState(null, '', location.pathname + (q.toString() ? '?' + q : '') + location.hash);
  }
  let code = c;
  try { code = sessionStorage.getItem(CODE) || c; } catch {}
  if (code) M.agent = { code, req: null, err: '', done: '' };
}

function dropCode() { try { sessionStorage.removeItem(CODE); } catch {} }

async function agentLoad() {
  const g = M.agent;
  if (!g || !M.session || g.req || g.done) return;
  try {
    const r = await fetch(RELAY + '/market/agent/request?code=' + encodeURIComponent(g.code), authed({ cache: 'no-store' }));
    const d = await r.json();
    if (r.ok) g.req = d; else { g.err = d.error || 'That code didn’t work.'; dropCode(); }
  } catch { g.err = 'The market didn’t answer. Reload to try again.'; }
  draw(true);
  document.querySelector('.mk-agent')?.scrollIntoView({ block: 'center' });   // on a phone it's below the board
}

async function agentDecide(approve) {
  const g = M.agent;
  if (!g?.req || M.busy) return;
  M.busy = true; draw(true);
  try {
    const r = await fetch(RELAY + '/market/agent/approve', authed({ method: 'POST', body: JSON.stringify({ code: g.req.user_code, approve }) }));
    const d = await r.json();
    if (r.ok) { g.done = approve ? `Approved: ${g.req.name} can bet for you now. Revoke it any time under API.` : `Denied: ${g.req.name} can’t bet for you.`; dropCode(); M.grants = null; }
    else { g.err = d.error || 'Not done. Try again.'; if (r.status === 404) dropCode(); }
  } catch { g.err = 'The market didn’t answer. Try again.'; }
  M.busy = false; draw(true);
}

function agentHtml() {
  const g = M.agent;
  if (!g) return '';
  let inner;
  if (!M.session) inner = `<p><b>An agent wants to bet for you.</b> Sign in to see which one and approve it.</p>`;
  else if (g.done) inner = `<p>${esc(g.done)}</p><button class="mk-link" data-agent-close>OK</button>`;
  else if (g.err) inner = `<p>Agent sign-in: ${esc(g.err)}</p><button class="mk-link" data-agent-close>OK</button>`;
  else if (!g.req) inner = '<p class="credit">Loading the agent’s request…</p>';
  else inner = `<p><b>${esc(g.req.name)}</b> wants to bet for you.</p>` +
    `<p class="mk-code">${esc(g.req.user_code)}</p>` +
    '<p class="credit">Check that this code matches the one your agent shows. Approve only an agent you started: it will bet your gold until you revoke it (under API).</p>' +
    `<div class="mk-agent-do"><button class="mk-buy" data-agent="approve" ${M.busy ? 'disabled' : ''}>Approve</button> <button class="mk-link" data-agent="deny" ${M.busy ? 'disabled' : ''}>Deny</button></div>`;
  return `<div class="mk-agent" role="region" aria-label="Agent sign-in">${inner}</div>`;
}

async function getGrants() {
  if (!M.session) { M.grants = null; return; }
  try {
    const r = await fetch(API + '/grants', authed({ cache: 'no-store' }));
    if (r.ok) M.grants = (await r.json()).grants;
  } catch {}
  draw();
}

async function revokeGrant(id) {
  try {
    const r = await fetch(API + '/grants/' + encodeURIComponent(id), authed({ method: 'DELETE' }));
    M.msg = r.ok ? 'Revoked: that agent’s key stopped working.' : 'Not revoked. Try again.';
  } catch { M.msg = 'Not revoked: the market didn’t answer.'; }
  await getGrants();
}

function grantsHtml() {
  const gs = M.grants;
  if (!gs) return '<p class="credit">Loading your agents…</p>';
  const when = (t) => esc(t.slice(0, 16).replace('T', ' '));
  const list = gs.length ? `<table class="mk-trades mk-grants"><thead><tr><th>Agent</th><th>Approved</th><th>Last used</th><th></th></tr></thead><tbody>` +
    gs.map((g) => `<tr><td class="who" title="${esc(g.name)}">${esc(g.name)}</td><td>${when(g.created_at)}</td><td>${g.last_used_at ? when(g.last_used_at) : 'never'}</td>` +
      `<td class="num"><button class="mk-link" data-revoke="${esc(g.id)}">Revoke</button></td></tr>`).join('') + '</tbody></table>'
    : '<p class="credit">No agents yet.</p>';
  return '<p class="meta mk-sub">Agents that can bet for you</p>' + list +
    '<p class="credit">An agent signs in with a code: it calls <code>POST /market/agent/start</code>, shows you a code and a link to this page, and you approve it here. Each agent gets its own key, separate from yours; times are UTC.</p>';
}

const HOUSE = 1;   // the House's account (server/market.py HOUSE_ID)
const pct = (p) => `${(100 * p).toFixed(0)}¢`;
const clock = (s) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, '0')}`;
const prematch = () => M.state?.market?.status === 'open' && M.state?.phase === 'prematch';
const signed = (n) => (n >= 0 ? '+' : '−') + gold(Math.abs(n));
const authed = (opts = {}) => ({ ...opts, headers: { ...(opts.headers || {}), Authorization: `Bearer ${M.session}`, 'Content-Type': 'application/json' } });

// Whether the viewer has a bet on the Arena's own game: rated.js leaves them on it.
const holds = () => { window.arenaHolds = M.state?.market?.status === 'open' && !!M.me?.account && ((M.me.account.positions ?? []).some((p) => p.shares > 0) || !!M.me.account.open_orders?.length); };
async function getMe() {
  if (!M.session) { M.me = null; holds(); return; }
  try {
    const r = await fetch(API + '/me', authed({ cache: 'no-store' }));
    if (r.status === 401) { signOut(false); return; }
    M.me = r.ok ? await r.json() : M.me;
  } catch {}
  holds();
}

function signOut(tell = true) {
  if (tell && M.session) fetch(API + '/logout', authed({ method: 'POST' })).catch(() => {});
  try { localStorage.removeItem(KEY); } catch {}
  M.session = null; M.me = null; M.key = null; M.grants = null;
  connect(); draw();
}

async function order(body) {
  if (M.busy) return;
  M.busy = true; M.msg = ''; draw();
  try {
    const r = await fetch(API + '/orders', authed({ method: 'POST', body: JSON.stringify({ ...body, market_id: M.state?.market?.id }) }));
    const o = await r.json();
    if (o.type === 'limit' && o.status !== 'rejected') {
      M.msg = o.status === 'filled' ? `Filled: ${gold(o.filled)} shares at ${o.avg_price.toFixed(1)}¢ on average.`
        : o.filled > 0 ? `Partly filled: ${gold(o.filled)} shares now; ${gold(o.remaining)} wait in the book at ${o.price}¢.`
        : `Your order waits in the book: ${gold(o.remaining)} shares at ${o.price}¢.`;
    } else if (o.status === 'filled') {
      const t = o.result.trade;
      M.msg = t.shares > 0 ? `Bought ${gold(t.shares)} shares for ${gold(t.cost)} gold.` : `Sold ${gold(-t.shares)} shares for ${gold(-t.cost)} gold.`;
      if (t.shares) M.msg += ` Average ${(100 * Math.abs(t.cost / t.shares)).toFixed(1)}¢ a share.`;
    } else M.msg = `Not done: ${o.error || 'try again'}.`;
  } catch { M.msg = 'Not done: the market didn’t answer.'; }
  M.busy = false;
  await getMe(); draw(true);
}

async function cancelOrder(id) {
  try {
    const r = await fetch(API + '/orders/' + encodeURIComponent(id), authed({ method: 'DELETE' }));
    const d = await r.json();
    M.msg = r.ok ? `Cancelled: ${gold(d.remaining)} shares at ${d.price}¢.` : `Not cancelled: ${d.error || 'try again'}.`;
  } catch { M.msg = 'Not cancelled: the market didn’t answer.'; }
  await getMe(); draw(true);
}

async function newKey() {
  try {
    const r = await fetch(API + '/key', authed({ method: 'POST' }));
    const d = await r.json();
    M.key = d.key || null;
    await getMe();
  } catch {}
  draw();
}

async function boards() {
  try {
    const [g, p] = await Promise.all([fetch(API + '/leaderboard', { cache: 'no-store' }).then((r) => r.json()),
                                      fetch(API + '/leaderboard/profit', { cache: 'no-store' }).then((r) => r.json())]);
    M.boards = { gold: g.entries, day: p.day.entries, week: p.week.entries, all: p.all.entries };
  } catch {}
  draw();
}

// The House prices to the win model, so the two usually match: show the model only when some side's
// price is at least 5 points away from it (bettors moved the market, or the model just changed).
const MODEL_SHOWN_AT = 0.05;
function modelDiffers(outs, model) {
  return outs.some((o) => model.has(o.id) && Math.abs(model.get(o.id) - o.price) >= MODEL_SHOWN_AT);
}
// What set the game's opening price, when not the win model (the market's "opened", e.g. the
// model desk's average estimate): "Opening odds by Claude, GPT and Gemini: Fixbot 58%".
function openedText(m) {
  const op = m?.opened;
  if (!op?.p || op.by !== 'desks') return '';
  const outs = m.outcomes.filter((o) => op.p[o.id] != null);
  const shown = outs.length === 2 ? [outs.reduce((a, b) => (op.p[b.id] > op.p[a.id] ? b : a))] : outs;
  return "Opening odds by Claude, GPT and Gemini: " + shown.map((o) => `${o.name} ${Math.round(100 * op.p[o.id])}%`).join(', ');
}
function oddsHtml(m, mine) {
  const open = m.status === 'open';
  const model0 = new Map((M.state?.model || []).map((x) => [x.outcome_id, x.p]));
  const model = modelDiffers(m.outcomes, model0) ? model0 : new Map();
  return m.outcomes.map((o) => {
    const held = mine.get(o.id);
    const mp = model.get(o.id);
    return `<div class="mk-out">
      <div class="mk-row"><span class="mk-name" title="${esc(o.name)}">${esc(o.name)}</span><b class="mk-p" title="The market's price: a share costs this and pays 100¢ if this side wins">${pct(o.price)}</b></div>
      ${mp != null ? `<div class="mk-model" title="The House's win model (a public model of the board), not a market price">Win model: ${(100 * mp).toFixed(0)}% to win</div>` : ''}
      <div class="mk-bar" role="img" aria-label="${esc(o.name)} ${pct(o.price)}"><i style="width:${(100 * o.price).toFixed(1)}%"></i></div>
      ${held ? `<div class="mk-held">You hold ${gold(held.shares)} shares, worth ${gold(held.current_value)} now (${signed(held.pnl)}).` +
        (open && M.session ? ` <button class="mk-link" data-sell="${o.id}">Sell all</button>` : '') + `</div>` : ''}
      ${open && M.session && prematch() ? `<button class="mk-buy" data-buy="${o.id}" ${M.busy ? 'disabled' : ''}>Bet ${M.amount === 'all' ? 'all' : gold(M.amount)} on ${esc(o.name)}</button>` : ''}
    </div>`;
  }).join('') + (openedText(m) ? `<p class="mk-model">${esc(openedText(m))}</p>` : '');
}

// An account's name: a labeled account (a desk bot: label "Sonnet 5.5", username "Claude") shows its
// label as the title and its username small under it; any other, its username.
const whoHtml = (x) => (x.label ? `<span class="mk-who2"><b>${esc(x.label)}</b><small>${esc(x.username)}</small></span>` : esc(x.username));
function tradesHtml(trades) {
  if (!trades?.length) return '<p class="credit">No bets yet in this game.</p>';
  return `<table class="mk-trades"><thead><tr><th>Who</th><th>On</th><th class="num">Gold</th><th class="num">Odds</th></tr></thead><tbody>` +
    trades.slice(0, 12).map((t) => `<tr><td class="who" title="${esc(t.label ? `${t.label} (${t.username})` : t.username)}">${whoHtml(t)}` +
      `${t.via_agent ? ` <span class="mk-via">via ${esc(t.via_agent)}</span>` : t.source === 'api' ? ' <span title="Through the API">\u{1F916}</span>' : ''}</td>` +
      `<td class="cut" title="${esc(t.outcome_name)}">${esc(t.outcome_name)}</td><td class="num${t.shares < 0 ? ' sold' : ''}">${t.shares < 0 ? '−' : ''}${gold(Math.abs(t.cost))}</td>` +
      `<td class="num">${(100 * t.price_at_trade).toFixed(0)}%</td></tr>` +
      (t.note ? `<tr class="mk-note"><td colspan="4">“${esc(t.note)}”</td></tr>` : '')).join('') + '</tbody></table>';
}

// The game a result settled, and whether the board here has played it to its end yet: the market
// settles when the runner's board says over, while this page's board is still playing that turn's
// moves. lab.js says which game's end it has shown (window.arenaShownOver) and which game it's on.
const resultGame = (r) => String(r?.title ?? '').match(/#(\d+)/)?.[1] ?? null;
function resultShown(r) {
  const g = resultGame(r), on = window.arenaBoardGame;
  if (window.arenaRated) return true;   // the board isn't on that game
  if (!g || window.arenaShownOver?.game === g) return true;
  if (on && Number(on) > Number(g)) return true;   // the board has moved on to a later game
  // No board yet, or one that never gets there (stuck, a tab in the background): not held for good.
  return !on || Date.now() - Date.parse(r.resolved_at) > 180000;
}
// Why the game ended, from the result's reason (the board's over.message) and, for a properties
// ending, its score (outcome name -> properties): {why: 'Day 20 limit', how: 'on properties, 29–20'}.
function resultWhy(r) {
  const reason = String(r?.reason ?? ''), day = reason.match(/^day limit \((\d+)\)/i)?.[1];
  const sc = r?.score && typeof r.score === 'object' ? Object.entries(r.score).filter(([, n]) => Number.isFinite(n)) : [];
  const w = r?.winning_outcome?.name;
  sc.sort((a, b) => (b[0] === w) - (a[0] === w) || b[1] - a[1]);
  return { why: day ? `Day ${day} limit` : reason, how: sc.length >= 2 ? `on properties, ${sc.map(([, n]) => n).join('–')}` : '' };
}
function lastHtml(r) {
  if (!r) return '';
  const { why, how } = resultWhy(r);
  const head = r.status === 'cancelled' ? (r.cancelled && r.cancelled !== 'a draw' ? 'Last game: stopped before the end, every bet refunded.' : `Last game: a draw${how ? ` ${how}` : ''}, every bet refunded.`) : `Last game: ${esc(r.winning_outcome?.name ?? '?')} won${how ? ` ${how}` : ''}${why ? ` (${esc(why)})` : ''}.`;
  const best = (r.results || []).filter((x) => x.user_id !== HOUSE).slice(0, 3).map((x) => `<span class="mk-res">${whoHtml(x)} <span class="${x.pnl >= 0 ? 'up' : 'down'}">${signed(x.pnl)}</span></span>`).join('');
  return `<p class="credit">${head}</p>${best ? `<div class="mk-results">${best}</div>` : ''}`;
}

function boardHtml() {
  const rows = M.boards?.[M.lb];
  const seg = `<div class="seg" role="group" aria-label="Leaderboard">${[['gold', 'Gold'], ['day', '24 h'], ['week', '7 days'], ['all', 'All time']]
    .map(([v, l]) => `<button data-lb="${v}" aria-pressed="${M.lb === v}">${l}</button>`).join('')}</div>`;
  if (!rows) return seg + '<p class="credit">Loading…</p>';
  if (!rows.length) return seg + '<p class="credit">Nobody yet.</p>';
  const gold_ = M.lb === 'gold';
  return seg + `<table class="mk-lb"><thead><tr><th class="num">#</th><th>Who</th><th class="num">${gold_ ? 'Gold' : 'Profit'}</th>${gold_ ? '<th class="num" title="What their bets on this game cost">In bets</th>' : '<th class="num">Games</th>'}</tr></thead><tbody>` +
    rows.slice(0, 25).map((e, i) => `<tr><td class="num">${e.rank ?? i + 1}</td><td class="who" title="${esc(e.label ? `${e.label} (${e.username})` : e.username)}">${whoHtml(e)}${e.user_id === HOUSE ? ' <span title="The House">\u{1F3E6}</span>' : e.is_bot ? ` <span title="A bot">\u{1F916}</span>` : e.via_api ? ' <span title="Trades through the API">\u{1F916}</span>' : ''}</td>` +
      `<td class="num">${gold_ ? gold(e.gold) : signed(e.pnl)}</td><td class="num">${gold_ ? gold(e.in_bets) : e.games}</td></tr>`).join('') + '</tbody></table>';
}

// ---------- the order book (Trade) ----------

const VIA = { book: 'book', curve: 'market maker', 'book+curve': 'book + market maker' };

function ladderHtml(ob) {
  if (!ob) return '<p class="credit">No book right now.</p>';
  const asks = ob.asks.slice(0, 8).reverse(), bids = ob.bids.slice(0, 8);
  const most = Math.max(1, ...asks.map((x) => x.shares), ...bids.map((x) => x.shares));
  const row = (x, cls) => `<tr class="${cls}" data-px="${x.price}" title="Use ${x.price}¢"><td class="num">${x.price}¢</td><td class="num">${gold(x.shares)}</td>` +
    `<td class="mk-depth"><i style="width:${(100 * x.shares / most).toFixed(0)}%"></i></td><td class="mk-tag">${x.house ? 'House' : x.orders > 1 ? `${x.orders} orders` : ''}</td></tr>`;
  return `<table class="mk-ladder"><thead><tr><th class="num">Price</th><th class="num">Shares</th><th></th><th></th></tr></thead><tbody>` +
    (asks.length ? asks.map((x) => row(x, 'ask')).join('') : '<tr class="ask"><td colspan="4" class="credit">No one selling yet</td></tr>') +
    `<tr class="mid"><td class="num">${ob.curve.toFixed(1)}¢</td><td colspan="3">market maker’s price (always trades)</td></tr>` +
    (bids.length ? bids.map((x) => row(x, 'bid')).join('') : '<tr class="bid"><td colspan="4" class="credit">No one buying yet</td></tr>') + '</tbody></table>';
}

function costLine() {
  const px = +M.price, n = +M.shares;
  if (!(px >= 1 && px <= 99 && n >= 1)) return 'Price: whole cents, 1 to 99. Shares: at least 1.';
  return M.side === 'buy' ? `Costs at most ${gold(px * n / 100)} gold (less if it fills at a better price); pays ${gold(n)} gold if this side wins.`
    : `Gets at least ${gold(px * n / 100)} gold for ${gold(n)} of your shares.`;
}

function tradeParts() {
  const st = M.state, m = st?.market, a = M.me?.account;
  const books = st?.book?.outcomes || [];
  if (!books.find((o) => o.id === M.out)) M.out = books[0]?.id ?? null;
  const ob = books.find((o) => o.id === M.out);
  const names = new Map((m?.outcomes || []).map((o) => [o.id, o.name]));
  const outs = `<div class="seg mk-outs" role="group" aria-label="Side">${books.map((o) =>
    `<button data-out="${o.id}" aria-pressed="${o.id === M.out}" title="${esc(o.name)}"><span>${esc(o.name)}</span> <b>${o.curve.toFixed(0)}¢</b></button>`).join('')}</div>`;
  const open = a?.open_orders || [];
  const mine = !a ? '' : open.length ? `<table class="mk-trades mk-open"><thead><tr><th>Order</th><th class="num">Price</th><th class="num">Filled</th><th></th></tr></thead><tbody>` +
    open.map((o) => `<tr><td class="cut" title="${esc(names.get(o.outcome_id))}">${o.side === 'buy' ? 'Buy' : 'Sell'} ${esc(names.get(o.outcome_id) ?? '')}</td><td class="num">${o.price}¢</td>` +
      `<td class="num">${gold(o.filled)}/${gold(o.shares)}</td><td class="num"><button class="mk-link" data-cancel="${esc(o.id)}">Cancel</button></td></tr>`).join('') + '</tbody></table>'
    : '<p class="credit">No open orders.</p>';
  const tape = (st?.trades || []).filter((t) => t.outcome_id === M.out).slice(0, 10);
  const tapeHtml = tape.length ? `<table class="mk-trades"><thead><tr><th>Who</th><th class="num">Shares</th><th class="num">Price</th><th>With</th></tr></thead><tbody>` +
    tape.map((t) => `<tr><td class="who" title="${esc(t.username)}">${esc(t.username)}</td><td class="num${t.shares < 0 ? ' sold' : ''}">${t.shares < 0 ? '−' : '+'}${gold(Math.abs(t.shares))}</td>` +
      `<td class="num">${t.shares ? (100 * Math.abs(t.cost / t.shares)).toFixed(1) : '–'}¢</td><td class="cut">${esc(VIA[t.via] || 'market maker')}</td></tr>`).join('') + '</tbody></table>'
    : '<p class="credit">No trades on this side yet.</p>';
  return { outs, ladder: ladderHtml(ob), mine, tape: tapeHtml, ob, live: m?.status === 'open' };
}

function tradeHtml() {
  const a = M.me?.account, p = tradeParts();
  if (!p.live) return '<p class="meta">No market right now: trading opens when the next game starts.</p>';
  const form = a ? `<form id="mk-form" class="mk-form" autocomplete="off">
      <div class="seg" role="group" aria-label="Buy or sell"><button type="button" data-side="buy" aria-pressed="${M.side === 'buy'}">Buy</button><button type="button" data-side="sell" aria-pressed="${M.side === 'sell'}">Sell</button></div>
      <label>Price <input name="price" type="number" inputmode="numeric" min="1" max="99" step="1" value="${esc(M.price)}" placeholder="¢"> ¢</label>
      <label>Shares <input name="shares" type="number" inputmode="numeric" min="1" max="10000" step="1" value="${esc(M.shares)}"></label>
      <button type="submit" class="mk-buy" ${M.busy ? 'disabled' : ''}>Place order</button>
      <p class="credit" id="mk-cost">${costLine()}</p></form>`
    : `<p class="mk-signin"><a class="mk-buy" href="${esc(RELAY)}/market/auth/twitch">Sign in with Twitch to trade</a></p>`;
  return `<div id="mk-outs">${p.outs}</div><div id="mk-ladder">${p.ladder}</div>${form}` +
    (M.msg ? `<p class="mk-msg" role="status">${esc(M.msg)}</p>` : '') +
    (a ? `<p class="meta mk-sub">Your open orders</p><div id="mk-mine">${p.mine}</div>` : '') +
    `<p class="meta mk-sub">Last trades on this side</p><div id="mk-tape">${p.tape}</div>` +
    '<p class="credit">A limit order fills at your price or better, from other people’s orders and the market maker, whichever is cheaper; what’s left waits in the book until it fills, you cancel it, or the game ends. Rows marked House are the House’s quotes, a few cents either side of its model’s odds. Tap a price to use it.</p>';
}

// A state push while you type: refresh the ladder, orders and trades, not the form.
function drawTradeParts() {
  const p = tradeParts();
  if (!p.live || !$('mk-ladder')) return false;
  $('mk-outs').innerHTML = p.outs; $('mk-ladder').innerHTML = p.ladder;
  if ($('mk-mine')) $('mk-mine').innerHTML = p.mine;
  $('mk-tape').innerHTML = p.tape;
  return true;
}

// The board shown is a game with no market (lab.js's arenaNoMarket, from the runner's exhibition.no_market),
// and the market here isn't a newer game's (one opened for the game up next): the market stands down. The
// state then still holds the game before's market (resolved, or left open), which isn't this game's.
function marketOff() {
  if (window.arenaRated) return STREAM;   // a rated game has no bets; the page keeps the market of the Arena's own game in its tab
  const m = M.state?.market, on = window.arenaBoardGame;
  return !!window.arenaNoMarket && !(m?.status === 'open' && on && Number(m.external_id) > Number(on));
}
let wasOff = null;
function tellOff() {
  const off = marketOff();
  if (off !== wasOff) { wasOff = off; dispatchEvent(new CustomEvent('arena:nomarket', { detail: off })); }
  return off;
}
addEventListener('arena:board', () => { if (tellOff() !== M.drawnOff) draw(); if (STREAM) streamDraw(); });

function draw(full = false) {
  const box = $('xbet');
  M.drawnOff = tellOff();
  if (!box) return;
  if (M.drawnOff) { box.replaceChildren(); drawStageBand(); return; }   // exhibition.js hides the tab
  if (M.view === 'trade' && !full && box.contains(document.activeElement) && document.activeElement.tagName === 'INPUT' && drawTradeParts()) return;
  const st = M.state, m = st?.market, a = M.me?.account;
  const mine = new Map((a?.positions || []).map((p) => [p.outcome_id, p]));
  const tabs = `<div class="seg" role="group" aria-label="Market">${[['bet', 'Bet'], ['trade', 'Trade'], ['boards', 'Leaderboard'], ['api', 'API']]
    .map(([v, l]) => `<button data-view="${v}" aria-pressed="${M.view === v}">${l}</button>`).join('')}</div>`;
  let body = '';
  if (M.view === 'bet') {
    const who = a ? `<p class="meta mk-me"><span>${esc(a.username)}: <b>${gold(a.betting_power)}</b> gold to bet</span><button class="mk-link" id="mk-out">Sign out</button></p>`
                  : `<p class="mk-signin"><a class="mk-buy" href="${esc(RELAY)}/market/auth/twitch">Sign in with Twitch to bet</a><span class="credit">Play money: you start with 1,000 gold and never drop below 100.</span></p>`;
    const amounts = a && prematch() ? `<div class="seg mk-amt" role="group" aria-label="How much">${[10, 50, 100, 250, 'all']
      .map((v) => `<button data-amt="${v}" aria-pressed="${M.amount === v}">${v === 'all' ? 'All in' : gold(v)}</button>`).join('')}</div>` : '';
    const pre = m?.status === 'open' ? (st.phase === 'prematch'
      ? `<p class="mk-next"><b>Up next:</b> ${esc(m.title.replace(/^Arena game #\d+: /, ''))}<br>` +
        `<span id="mk-count">${countText()}</span></p><p class="meta">Pick a side before the first move: bets close when the game starts.</p>`
      : '<p class="meta">Pre-match betting closed at the first move. You can still trade on the <button class="mk-link" data-view="trade">Trade</button> tab until the game ends.</p>') : '';
    const held = m && m.status !== 'open' && st?.last_result?.market_id === m?.id && !resultShown(st.last_result);
    const head = pre ? pre : m ? `<p class="meta">${m.status === 'open' ? 'Who wins this game? Betting is open until it ends.' : held ? 'The game is over: the board is playing its last moves.' : m.status === 'resolved' ? 'This game is over.' : 'This game was cancelled: bets refunded.'}</p>`
                   : '<p class="meta">No market right now: betting opens when the next game starts.</p>';
    body = agentHtml() + who + head + (m ? amounts + oddsHtml(m, mine) : '') + (M.msg ? `<p class="mk-msg" role="status">${esc(M.msg)}</p>` : '') +
      '<p class="meta mk-sub">Recent bets</p>' + tradesHtml(st?.trades) + lastHtml(resultShown(st?.last_result) ? st?.last_result : null) +
      '<p class="credit">Prices are in cents: a share at 62¢ costs 0.62 gold and pays 100¢ (1 gold) if its side wins. “Win model” is the House’s public model of the board (it reads each turn’s start), not a price. The House trades the market toward it each turn; between turns, only bets move prices. Gold is play money: it can’t be bought, sold or cashed out.</p>';
  } else if (M.view === 'trade') {
    body = tradeHtml();
  } else if (M.view === 'boards') {
    body = boardHtml();
  } else {
    const k = M.me?.key;
    body = `<p class="meta">Trade from a bot</p><p class="credit">The market speaks AWBW Battleground’s trading API: the same routes and fields, at <code>${esc((RELAY || location.origin) + '/market')}</code>. A bot written for Battleground trades here by changing its base URL and key. <a href="https://github.com/collinjackson/battle-lab/blob/main/docs/market.md" target="_blank" rel="noopener">The API</a>.</p>` +
      (a ? `<p class="credit">${k ? `Your key was made ${esc(k.created_at.slice(0, 10))}${k.last_used_at ? `, last used ${esc(k.last_used_at.slice(0, 16).replace('T', ' '))} UTC` : ''}.` : 'You have no key yet.'}</p>` +
        (M.key ? `<p class="mk-key"><code>${esc(M.key)}</code></p><p class="credit">Shown once: copy it now. Send it as <code>Authorization: Bearer …</code>.</p>` : '') +
        `<button class="mk-buy" id="mk-key">${k ? 'Make a new key (the old one stops working)' : 'Make a key'}</button>` +
        (M.msg ? `<p class="mk-msg" role="status">${esc(M.msg)}</p>` : '') + grantsHtml()
        : `<p class="mk-signin"><a class="mk-buy" href="${esc(RELAY)}/market/auth/twitch">Sign in with Twitch to make a key</a></p>` + (M.msg ? `<p class="mk-msg" role="status">${esc(M.msg)}</p>` : ''));
  }
  box.innerHTML = (window.arenaRated ? '<p class="meta mk-own">This market is on the Arena’s own game, not the one on the board. <button class="mk-link" data-own-game>Show that game</button></p>' : '') + tabs + body;
  drawStageBand();
}

// The countdown to the first move (the runner's "about": the first move comes once its turn is shown).
function countText() {
  const at = M.state?.starts_at;
  if (!at) return 'Starting soon.';
  const left = at - Date.now() / 1000;
  return left > 0 ? `First move in about ${clock(left)}.` : 'First move any moment now.';
}

// Over the board, during the window: what's up next and the countdown (the board shows the start).
function drawStageBand() {
  const stage = $('stage');
  if (!stage) return;
  let band = $('mk-band');
  if (!prematch() || window.arenaRated) { band?.remove(); return; }
  if (!band) {
    band = document.createElement('div');
    band.id = 'mk-band'; band.className = 'mk-band'; band.setAttribute('role', 'status');
    stage.appendChild(band);
  }
  band.innerHTML = `<b>Up next</b> <span>${countText()}</span> <button class="mk-link" data-go-bet>Bet before it starts</button>`;
}
document.addEventListener('click', (e) => {
  if (!e.target.closest('[data-go-bet]')) return;
  document.getElementById('xt-bet')?.click();
  M.view = 'bet'; draw(true);
  // The Bet tab is usually open already, so show where to bet: bring the bet buttons (or, signed
  // out, the sign-in) into view and flash them.
  const els = document.querySelectorAll('.mk-buy');   // the bet buttons, or the sign-in link
  if (!els.length) return;
  els[0].scrollIntoView({ behavior: 'smooth', block: 'center' });
  els.forEach((el) => { el.classList.remove('mk-flash'); void el.offsetWidth; el.classList.add('mk-flash'); });
  els[0].focus({ preventScroll: true });
});
setInterval(() => {
  if (!prematch()) return;
  const c = $('mk-count'); if (c) c.textContent = countText();
  const b = $('mk-band')?.querySelector('span'); if (b) b.textContent = countText();
}, 1000);

$('xbet')?.addEventListener('click', (e) => {
  const px = e.target.closest('tr[data-px]');
  if (px) { M.price = px.dataset.px; M.side = px.classList.contains('ask') ? 'buy' : 'sell'; draw(true); return; }
  if (e.target.closest('.mk-signin a')) { try { sessionStorage.setItem(BACK, M.view); } catch {} return; }
  const t = e.target.closest('button'); if (!t) return;
  if (t.dataset.view) { M.view = t.dataset.view; M.msg = ''; if (M.view === 'boards') boards(); if (M.view === 'api') getGrants(); draw(true); return; }
  if (t.dataset.agent) { agentDecide(t.dataset.agent === 'approve'); return; }
  if (t.hasAttribute('data-agent-close')) { M.agent = null; dropCode(); draw(true); return; }
  if (t.dataset.revoke) { revokeGrant(t.dataset.revoke); return; }
  if (t.dataset.out) { M.out = +t.dataset.out; draw(true); return; }
  if (t.dataset.side) { M.side = t.dataset.side; draw(true); return; }
  if (t.dataset.cancel) { cancelOrder(t.dataset.cancel); return; }
  if (t.dataset.lb) { M.lb = t.dataset.lb; draw(); return; }
  if (t.dataset.amt) { M.amount = t.dataset.amt === 'all' ? 'all' : +t.dataset.amt; draw(); return; }
  if (t.dataset.buy) { const id = +t.dataset.buy; order(M.amount === 'all' ? { side: 'buy', outcome_id: id, all: true } : { side: 'buy', outcome_id: id, amount: M.amount }); return; }
  if (t.dataset.sell) { order({ side: 'sell', outcome_id: +t.dataset.sell, all: true }); return; }
  if (t.id === 'mk-out') { signOut(); return; }
  if (t.id === 'mk-key') { newKey(); return; }
});
$('xbet')?.addEventListener('input', (e) => {
  if (e.target.name === 'price') M.price = e.target.value;
  else if (e.target.name === 'shares') M.shares = e.target.value;
  else return;
  if ($('mk-cost')) $('mk-cost').textContent = costLine();
});
$('xbet')?.addEventListener('submit', (e) => {
  if (e.target.id !== 'mk-form') return;
  e.preventDefault();
  const price = Number(M.price), shares = Number(M.shares);
  if (!(Number.isInteger(price) && price >= 1 && price <= 99 && shares >= 1)) { M.msg = 'Price: whole cents, 1 to 99. Shares: at least 1.'; draw(true); return; }
  order({ type: 'limit', side: M.side, outcome_id: M.out, price, shares });
});

// Live: the market's own socket (state on every trade and turn; with a session, our orders too).
function connect() {
  if (M.ws) { const o = M.ws; M.ws = null; o.onclose = null; try { o.close(); } catch {} }
  const base = RELAY ? RELAY.replace(/^http/, 'ws') : (location.protocol === 'https:' ? 'wss://' : 'ws://') + location.host;
  let ws;
  try { ws = M.ws = new WebSocket(base + '/market/v1/stream' + (M.session ? '?key=' + encodeURIComponent(M.session) : '')); } catch { return; }
  ws.onmessage = (e) => {
    let d; try { d = JSON.parse(e.data); } catch { return; }
    if ((d.type === 'hello' || d.type === 'state') && d.state) {
      const before = M.state?.market?.id, was = M.state?.market?.status;
      M.state = d.state;
      if (STREAM) streamState();
      if (M.session && (d.state.market?.id !== before || d.state.market?.status !== was || d.type === 'hello')) getMe().then(draw);
      else if (M.session) getMe().then(draw);
      draw();
    }
  };
  ws.onclose = () => { if (M.ws === ws) setTimeout(connect, 5000); };
}
connect();
// A socket can outlive its server: after a relay deploy, the old instance keeps the connection open
// but no longer hears the game. Check the state over HTTP now and then; if it's newer than what the
// socket gave, take it and reconnect.
setInterval(async () => {
  try {
    const r = await fetch(`${RELAY}/market/v1/state`, { cache: 'no-store' });
    if (!r.ok) return;
    const st = await r.json();
    const old = M.state;
    if (!old || st.market?.id !== old.market?.id || (Date.parse(st.updated_at) - Date.parse(old.updated_at) > 20000)) {
      M.state = st;
      if (STREAM) streamState();
      draw();
      connect();
    }
  } catch {}
}, document.documentElement.classList.contains('stream') ? 15000 : 45000);
window.arenaMe = Promise.all([getMe(), M.session && fetch(API + '/state', { cache: 'no-store' }).then((r) => r.json()).then((st) => { M.state ??= st; }).catch(() => {})]).then(holds);
window.arenaMe.then(() => { draw(); agentLoad(); if (M.view === 'api') getGrants(); });
// An agent's code waiting: open Bet, after any tab the page remembers (web/tab-memory.js) has opened.
if (M.agent) { M.view = 'bet'; document.getElementById('xt-bet')?.click(); addEventListener('load', () => setTimeout(() => document.getElementById('xt-bet')?.click(), 200)); }
draw();
setInterval(() => { if (M.view === 'boards' && !$('xbet')?.closest('.pane')?.hidden) boards(); }, 30000);

// ---------- ?stream=1: the 24/7 stream's overlay (deploy/stream/) ----------
// A 1280x720 kiosk view: the board, the odds (win model and market), a "betting open" banner with a
// QR code before the first move, the model desk's cards and standings, and a result card between
// games. Desk seats are labeled bot accounts (not the House); each card is that account's newest trade
// in this market, kept here because the state's trade list only holds the last 50.
const S = { seats: new Map(), last: new Map(), market: null, gold: null, profit: null, qr: null };
const SITE = 'https://battlelab.tv/arena';
const isSeat = (x) => x && x.is_bot && x.label && x.user_id !== HOUSE;
const cents = (p) => `${Math.round(100 * p)}¢`;
const SIDE = ['#4f8cff', '#ff7a45', '#3fbf6a', '#d9b21c', '#a66bff', '#33b9ad'];
// An outcome's colour: its first bot's army (exhibition.js publishes them), else a fixed palette.
const sideColor = (o, i) => window.arenaArmies?.[String(o?.name ?? '').split(' + ')[0]] ?? SIDE[i % SIDE.length];
// A team's colours, one per bot ("A + B" → both armies), for stripes; one colour for a 1v1 side.
function sideColors(o, i) {
  const cs = String(o?.name ?? '').split(' + ').map((n) => window.arenaArmies?.[n]).filter(Boolean);
  return cs.length ? [...new Set(cs)] : [SIDE[i % SIDE.length]];
}
// Equal stripes of a team's colours, for a background or border-image.
function sideStripes(o, i) {
  const cs = sideColors(o, i);
  if (cs.length === 1) return cs[0];
  return `linear-gradient(to bottom, ${cs.map((c, k) => `${c} ${(100 * k / cs.length).toFixed(1)}% ${(100 * (k + 1) / cs.length).toFixed(1)}%`).join(', ')})`;
}

// A desk seat's name: the leaderboards' (the account as it is now) win over a past result's or trade's,
// which keep the label the account had then (the desk bots were relabeled).
function seatSeen(x, now = false) {
  if (!isSeat(x) || (!now && S.seats.get(x.user_id)?.now)) return;
  S.seats.set(x.user_id, { username: x.username, label: x.label, now });
}

function streamState() {
  const st = M.state, m = st?.market;
  if (m && m.id !== S.market) { S.market = m.id; S.last.clear(); }
  for (const t of [...(m?.desk || []), ...(st?.trades || [])]) {   // market.desk: each bot's newest pick, kept past the trades list
    seatSeen(t);
    if (!isSeat(t)) continue;
    const had = S.last.get(t.user_id);
    if (!had || t.id > had.id) S.last.set(t.user_id, t);
  }
  for (const r of st?.last_result?.results || []) seatSeen(r);
  streamDraw();
}

async function streamBoards() {
  try {
    const [g, p] = await Promise.all([fetch(API + '/leaderboard', { cache: 'no-store' }).then((r) => r.json()),
      fetch(API + '/leaderboard/profit', { cache: 'no-store' }).then((r) => r.json())]);
    S.gold = g.entries || []; S.profit = p;
    for (const e of S.gold) seatSeen(e, true);
    for (const w of ['day', 'week', 'all']) for (const e of p?.[w]?.entries || []) seatSeen(e, true);
  } catch {}
  streamDraw();
}

function qrSvg() {
  if (S.qr) return S.qr;
  if (typeof window.qrcode !== 'function') return '';
  const q = window.qrcode(0, 'M'); q.addData(SITE); q.make();
  return (S.qr = q.createSvgTag(4, 2));
}

function oddsBar(label, outs, get) {
  const total = outs.reduce((n, o) => n + (get(o) ?? 0), 0) || 1;
  return `<div class="sx-bar"><small>${label}</small><div class="sx-track">` +
    outs.map((o, i) => { const v = (get(o) ?? 0) / total; return `<i style="width:${(100 * v).toFixed(1)}%;background:${sideStripes(o, i)}">${v >= 0.12 ? cents(v) : ''}</i>`; }).join('') +
    '</div></div>';
}

// The seats, as the board shows them (exhibition.js's window.arenaSeats, each step as it plays): one
// row per bot with its army colour, CO portrait and meter, funds, income, units and army value, under
// its team's line (team games) with the team's odds, the seat to move lit up.
const pic = portraitCache(portrait, () => streamSeats());   // CO -> portrait URL ('' while loading or none)
// A rated bot's own picture, once one of its addresses has loaded: {pic} or {unit}, for seatCard(). A unit is drawn at twice its size, in a box of 40 or 30 pixels.
const faces = new Map();
function face(p) {
  if (!p.rated?.picture) return null;
  const k = JSON.stringify(p.rated.picture);
  if (!faces.has(k)) {
    faces.set(k, null);
    const from = sources(p.rated.picture), img = new Image();
    img.onload = () => { faces.set(k, p.rated.picture.kind === 'unit' ? { unit: `${standing(p.rated.picture, img.naturalWidth, img.naturalHeight, 2)} color-mix(in srgb, var(--army) 35%, transparent)` } : { pic: img.src }); streamSeats(); };
    img.onerror = () => { if (from.length) img.src = from.shift(); };
    img.src = from.shift();
  }
  return faces.get(k);
}
function teamOdds(ps) {
  const r = ps.length === 1 && ps[0].rated;
  if (r) return r.rating == null ? null : { text: String(r.rating), color: 'inherit', title: 'Rating' };
  const st = M.state, m = st?.market;
  if (!m?.outcomes?.length || m.status !== 'open') return null;
  const names = new Set(ps.map((p) => p.username));
  const i = m.outcomes.findIndex((o) => String(o.name).split(' + ').some((n) => names.has(n)));
  if (i < 0) return null;
  const o = m.outcomes[i], model = (st.model || []).find((x) => x.outcome_id === o.id);
  const differs = modelDiffers(m.outcomes, new Map((st.model || []).map((x) => [x.outcome_id, x.p])));
  return { text: model ? `${Math.round(100 * model.p)}%` : cents(o.price), market: model && differs ? cents(o.price) : '', color: sideColor(o, i) };
}
function streamSeats() {
  const box = $('sx-seats'), A = window.arenaSeats;
  if (!STREAM || !box) return false;
  const teams = A?.teams?.filter((t) => t.players?.length) ?? [];
  box.hidden = !teams.length;
  if (!teams.length) return false;
  const teamGame = teams.some((t) => t.players.length > 1);
  // Once the board has played the game to its end, the winners are lit, not the seat that moved last.
  const over = window.arenaShownOver && window.arenaShownOver.game === window.arenaBoardGame ? window.arenaShownOver : null;
  const row = (p, odds) => {
    const won = over?.winners?.map(String).includes(String(p.pid));
    const on = over ? won : String(p.pid) === String(A.current);
    return seatCard({ army: p.army, on, toMove: on && !over, won, out: !!p.eliminated, ...(face(p) ?? { pic: pic(COS[p.coId]) }), name: p.username, co: COS[p.coId] ?? '', funds: p.funds ?? 0,
      meter: meter(p), noPowers: 'No CO powers', stats: statsLine({ ...p, armyValue: p.armyValue ?? 0 }), short: `+${kGold(p.income)}/day · ${p.unitCount} units`,
      pct: odds ? `<b class="sx-pct" style="color:${odds.color}" title="${odds.title ?? 'Win model'}">${odds.text}${odds.market ? `<small class="sx-mkt"> · ${odds.market}</small>` : ''}</b>` : '' });
  };
  box.innerHTML = teams.map((t, ti) => {
    const odds = teamOdds(t.players);
    if (!teamGame) return row(t.players[0], odds);
    const sum = (f) => t.players.reduce((n, p) => n + (f(p) ?? 0), 0);
    const props = t.players.every((p) => p.properties != null) ? ` · ${sum((p) => p.properties)} props` : '';
    const out = t.players.every((p) => p.eliminated);   // exhibition.js lists these teams (and seats) last
    return `<div class="sx-team${out ? ' out' : ''}"><span>${t.players.map((p) => `<i style="background:${p.army ?? 'var(--muted)'}"></i>`).join('')}<b>Team ${esc(t.team ?? ti + 1)}</b>` +
      `<small>${out ? '' : `${kGold(sum((p) => p.armyValue))} army · ${sum((p) => p.unitCount)} units${props}`}</small></span>` +
      (odds && !out ? `<b class="sx-pct" style="color:${odds.color}">${odds.text}${odds.market ? `<small class="sx-mkt"> · ${odds.market}</small>` : ''}</b>` : '') + '</div>' + t.players.map((p) => row(p, null)).join('');
  }).join('');
  return true;
}
// Shrink to fit 720 px (team games are tall), in this order: seat rows on two lines (each seat's army
// value and properties are in its team's line), standings without the 7-day column and header, notes to
// one line, the odds bars folded into the seat panel (model % and market price by each side), then no notes, desk cards on one line, and last no standings. Desk cards and standings stay as long as they can.
// A number trims the desk's reasons to that many lines, one card at a time (the tallest first), so a little overflow
// costs one card a line, not every card, and the free space under the standings goes to the reasons.
const FITS = [3, 2, 'fit1', 'fit2', 1, 'fit3', 'fit5', 'fit6', 'fit7'];
function streamFit() {
  const sx = $('sx'); if (!sx) return;
  const fits = () => sx.scrollHeight <= sx.clientHeight + 1;
  const notes = [...sx.querySelectorAll('.sx-note')];
  sx.classList.remove(...FITS.filter((c) => typeof c === 'string'));
  for (const n of notes) n.style.webkitLineClamp = '';
  for (const c of FITS) {
    if (fits()) break;
    if (typeof c === 'string') { sx.classList.add(c); continue; }
    for (const n of notes.sort((a, b) => b.clientHeight - a.clientHeight)) { if (fits()) break; n.style.webkitLineClamp = String(c); }
  }
  // The later steps may have freed more than they had to: give trimmed reasons their lines back while they still fit.
  if (!fits()) return;
  for (const n of notes) {
    while (n.style.webkitLineClamp && n.scrollHeight > n.clientHeight) {
      const was = n.style.webkitLineClamp, more = +was + 1;
      n.style.webkitLineClamp = more >= 4 ? '' : String(more);
      if (!fits()) { n.style.webkitLineClamp = was; break; }
    }
  }
}

// League ratings, where the desk's standings are for the Arena's own games: the top, and the two playing (lit).
function ratingsTable() {
  const rows = rated.standings?.(rated.picks.length ? 4 : 8) ?? [];      // fewer beside the models' picks
  $('sx-stand').hidden = !rows.length;
  $('sx-stand').innerHTML = `<table><thead><tr><th>#</th><th>League</th><th class="num">Rating</th></tr></thead><tbody>${rows.map((r) => `<tr${r.on ? ' class="on"' : ''}><td>${r.place ?? ''}</td><td class="who">${esc(r.name)}</td><td class="num">${esc(r.rating ?? '–')}${r.pm ? ` <small>±${esc(r.pm)}</small>` : ''}</td></tr>`).join('')}</tbody></table>`;
}

// On a rated game, which has no market: the AI models' picks (web/rated.js), or nothing.
function ratedPicks() {
  const color = (n) => (window.arenaSeats?.teams ?? []).flatMap((t) => t.players).find((p) => p.username === n)?.army;
  $('sx-desk').hidden = !rated.picks.length;
  $('sx').classList.toggle('picks', !!rated.picks.length);
  $('sx-desk').innerHTML = !rated.picks.length ? '' : '<p class="sx-h">AI models’ picks, in play gold</p>' + rated.picks.map((p) => `<div class="sx-card" style="border-color:${esc(color(p.name) ?? 'var(--line)')}"><div class="sx-who"><b>${esc(p.label)}</b><small>${esc(p.id)}${p.record ? ` · ${esc(p.record)} right` : ''}</small></div>` +
    `<div class="sx-pick">${p.gold} on <b>${esc(p.name)}</b>${p.at ? ` at ${p.at}%` : ''}${p.result ? ` · <b class="${p.result === 'right' ? 'up' : p.result === 'wrong' ? 'down' : ''}">${esc(pickResult(p))}</b>` : ''}</div>${p.reason ? `<div class="sx-note">“${esc(p.reason)}”</div>` : ''}</div>`).join('');
}

function streamDraw() {
  if (!STREAM) return;
  const st = M.state, stats = st?.stats;
  // A board with no market of its own (an operator's spotlight on a map playtest's game, which comes
  // after the market's game): the game before's odds and desk picks don't belong next to it.
  const on = window.arenaBoardGame, mg = st?.market?.external_id;
  const off = tellOff();   // a game with no market at all (the runner's no_market): no odds, desk or standings
  const m = off || (on && mg && Number(on) > Number(mg) && st.market.status !== 'open') ? null : st?.market;
  const open = m?.status === 'open';
  const seated = streamSeats();
  $('sx-title').hidden = seated;
  $('sx-title').textContent = m ? m.title.replace(/^Arena game #\d+: /, '') : 'Waiting for the next bot game…';
  // The day: the board's (exhibition.js's seats, each step as it plays), so every game has it, a market or not;
  // the market's stats while the board has none yet. "Up next" before a market game's first move.
  const A0 = window.arenaSeats, bd = A0?.day && A0.teams?.length ? { day: A0.day, maxDays: A0.maxDays ?? (window.arenaRated ? null : stats?.maxDays) } : stats;
  const day = open && st.phase === 'prematch' ? 'Up next' : bd?.day && (seated || open) ? `Day ${bd.day}${bd.maxDays ? ` of ${bd.maxDays}` : ''}` : open ? 'Up next' : '';
  $('sx-day').textContent = day;
  // The map, on its own line under the link and day: "NAME by AUTHOR", or a generated map's name and who made
  // it (exhibition.map_credit). With the seat panel up (else the title names the game), or a generated map's credit.
  const mc = open || (st?.market && !m) ? window.arenaSeats?.mapCredit : null;   // (or a spotlight's board, above)
  const A = window.arenaSeats;
  streamMapLine(RELAY, $('sx-map'), seated || mc ? { id: A?.mapsId, name: A?.map, credit: mc } : null);
  // A map playtest's game (the relay's exhibition.playtest): labeled, with the bots credited.
  const pt = window.arenaSeats?.playtest, ptEl = $('sx-pt');
  if (ptEl) {
    ptEl.hidden = !pt && !A?.teams?.length;
    ptEl.innerHTML = window.arenaRated ? `<b>Rated</b> · ${esc([rated.label, rated.wait].filter(Boolean).join(' · '))}` : pt ? `<b>${esc(pt.label || 'Map playtest')}</b>${pt.credits?.length ? ` · ${esc(pt.credits.join(' vs '))}` : ''}` : 'Bot game, not rated';
  }
  // Odds: each side's name, then the win model's odds and the market's price as two stacked bars.
  if (m?.outcomes?.length) {
    const model = new Map((st.model || []).map((x) => [x.outcome_id, x.p]));
    const outs = m.outcomes;
    $('sx-odds').innerHTML = (seated ? '' : `<div class="sx-names">${outs.map((o, i) => `<span style="--c:${sideColor(o, i)}"><i></i>${esc(o.name)}` +
      `<b>${model.has(o.id) ? Math.round(100 * model.get(o.id)) + '%' : cents(o.price)}</b></span>`).join('')}</div>`) +
      (model.size && modelDiffers(outs, model) ? oddsBar('Win model', outs, (o) => model.get(o.id)) + oddsBar('Market', outs, (o) => o.price)
        : oddsBar('Odds', outs, (o) => o.price)) +
      (openedText(m) ? `<p class="sx-muted sx-opened">${esc(openedText(m))}</p>` : '');
  } else $('sx-odds').innerHTML = '<p class="sx-muted">Odds open with the next game.</p>';
  $('sx-odds').hidden = off;
  // Desk cards: one per seat, its newest trade in this market.
  const seats = off ? [] : [...S.seats.entries()], desk = m || !st?.market ? seats : [];
  $('sx-desk').hidden = !desk.length;
  $('sx-desk').innerHTML = desk.map(([id, s]) => {
    const t = S.last.get(id);
    const what = !t ? '<span class="sx-muted">No pick yet</span>'
      : `<b>${esc(t.outcome_name)}</b> · ${t.shares < 0 ? 'sold ' : ''}${gold(Math.abs(t.cost))} gold at ${t.shares ? Math.round(100 * Math.abs(t.cost / t.shares)) : Math.round(100 * t.price_at_trade)}¢`;
    const side = t ? (M.state?.market?.outcomes || []).findIndex((o) => o.id === t.outcome_id) : -1;
    const o = side >= 0 ? M.state.market.outcomes[side] : null;   // a team's pick shows every bot's colour
    const edge = !o ? '' : sideColors(o, side).length > 1 ? `border-image:${sideStripes(o, side)} 1` : `border-color:${sideColor(o, side)}`;
    return `<div class="sx-card${t ? '' : ' none'}"${edge ? ` style="${edge}"` : ''}><div class="sx-who"><b>${esc(s.label)}</b><small>${esc(s.username)}</small></div><div class="sx-pick">${what}</div>` +
      (t?.note ? `<div class="sx-note">“${esc(t.note)}”</div>` : '') + '</div>';
  }).join('');
  // Standings: gold and rank, profit over 24 h and 7 days.
  $('sx-stand').hidden = !seats.length;
  if (window.arenaRated) { ratedPicks(); ratingsTable(); }
  if (seats.length) {
    const g = new Map((S.gold || []).map((e) => [e.user_id, e]));
    const pnl = (w, id) => S.profit?.[w]?.entries?.find((e) => e.user_id === id)?.pnl;
    const sp = (n) => (n == null ? '–' : `<span class="${n >= 0 ? 'up' : 'down'}">${signed(n)}</span>`);
    const rows = seats.map(([id, s]) => ({ s, e: g.get(id), d: pnl('day', id), w: pnl('week', id) }))
      .sort((a, b) => (a.e?.rank ?? 1e9) - (b.e?.rank ?? 1e9));
    $('sx-stand').innerHTML = '<table><thead><tr><th>#</th><th>Desk</th><th class="num">Gold</th><th class="num">24 h</th><th class="num wk">7 days</th></tr></thead><tbody>' +
      rows.map((r) => `<tr><td>${r.e?.rank ?? '–'}</td><td class="who">${esc(r.s.label)}</td><td class="num">${r.e ? gold(r.e.gold) : '–'}</td><td class="num">${sp(r.d)}</td><td class="num wk">${sp(r.w)}</td></tr>`).join('') +
      '</tbody></table>';
  }
  streamStage();
  streamFit();
}

// Over the board: the "betting open" banner (prematch) and the result card (just after a game).
function streamStage() {
  const stage = $('stage'); if (!stage) return;
  const st = M.state, r = st?.last_result;
  let ban = $('sx-open');
  if (prematch() && !window.arenaRated) {
    if (!ban) { ban = document.createElement('div'); ban.id = 'sx-open'; ban.className = 'sx-open'; stage.appendChild(ban); }
    const at = st.starts_at, left = at ? Math.max(0, at - Date.now() / 1000) : null;
    const qr = qrSvg();
    const up = (st.market?.title || '').replace(/^Arena game #\d+: /, '');
    ban.innerHTML = `<div class="sx-qr">${qr}</div><div><small>Up next${up ? ` · ${esc(up)}` : ''} · betting open</small><b>${left != null && left > 0 ? `Closes in ${clock(left)}` : 'Closes at the first move'}</b>` +
      `<span>Bet play gold at <b>battlelab.tv/arena</b></span></div>`;
  } else ban?.remove();
  // Once the board has played the game to its end, for 25 s (then the next game's banner has the screen), and never once the next game's first move is made.
  const nextLive = st?.market?.status === 'open' && st.market.id !== r?.market_id && !prematch();
  const since = window.arenaShownOver?.game === resultGame(r) ? Math.max(window.arenaShownOver.at, Date.parse(r?.resolved_at)) : Date.parse(r?.resolved_at);
  // Back from a rated game: how the Arena's own game ended meanwhile, for as long.
  if (window.arenaRated) S.away ??= Date.now();
  else if (S.away) { if (Date.parse(r?.resolved_at) > S.away) S.late = { id: r.market_id, at: Date.now() }; S.away = null; }
  const late = S.late && S.late.id === r?.market_id && Date.now() - S.late.at < 25000;
  const fresh = !window.arenaRated && (late || r?.resolved_at && resultShown(r) && Date.now() - since < 25000 && !nextLive);
  let card = $('sx-result');
  if (fresh) {
    if (!card) { card = document.createElement('div'); card.id = 'sx-result'; card.className = 'sx-result'; stage.appendChild(card); }
    const desk = (r.results || []).filter(isSeat);
    const next = !late && st.market?.status === 'open' && st.market.id !== r.market_id ? st.market.title.replace(/^Arena game #\d+: /, '') : '';
    const { why, how } = resultWhy(r);
    card.innerHTML = `<small>${late ? 'The Arena’s last game' : 'Result'}${why ? ` · ${esc(why)}` : ''}</small><b>${r.status === 'cancelled' ? (r.cancelled && r.cancelled !== 'a draw' ? 'Game stopped early' : `A draw${how ? ` ${how}` : ''}`) : `${esc(r.winning_outcome?.name ?? '?')} win${/ \+ /.test(r.winning_outcome?.name ?? '') ? '' : 's'}${how ? ` ${how}` : ''}`}</b>` +
      (r.status === 'cancelled' ? '<p>Every bet refunded</p>' : '') +
      (desk.length ? `<div class="sx-pnl">${desk.map((x) => `<span>${esc(S.seats.get(x.user_id)?.label ?? x.label)} <span class="${x.pnl >= 0 ? 'up' : 'down'}">${signed(x.pnl)}</span></span>`).join('')}</div>` : '') +
      (next ? `<p>Up next: ${esc(next)}</p>` : '');
  } else card?.remove();
  stage.classList.toggle('sx-has-result', !!fresh);
}

addEventListener('arena:rated', () => { if (M.rated !== window.arenaRated) { M.rated = window.arenaRated; draw(true); } if (STREAM) streamDraw(); });
addEventListener('lab:shownover', () => draw());   // the last result waits for the board's end
if (STREAM) {
  for (const id of ['sx', 'sx-foot']) $(id).hidden = false;
  const s = document.createElement('script');
  s.src = 'https://cdnjs.cloudflare.com/ajax/libs/qrcode-generator/1.4.4/qrcode.min.js';   // MIT, Kazuhiko Arase
  s.integrity = 'sha384-mZT2gIty7ZDdOGkxfP6joZcYdMW1Jvj9dRlfpTmaJAKKXTqzygtB22k7FLe+KZC1'; s.crossOrigin = 'anonymous';
  s.onload = () => streamDraw();
  document.head.appendChild(s);
  streamBoards();
  setInterval(streamBoards, 60000);
  let seatsRaf = 0;   // the seats change with each step: redraw them (and refit) once a frame at most
  addEventListener('arena:seats', () => { if (!seatsRaf) seatsRaf = requestAnimationFrame(() => { seatsRaf = 0; streamDraw(); }); });
  addEventListener('lab:shownover', () => streamDraw());
  addEventListener('stream:refit', () => streamFit());   // the phone view's commentary line (stream-layout.js)
  setInterval(streamStage, 1000);
  streamDraw();
  rotate();
}

// The rotation (stream-rotation.js): after an Arena game this page saw being played ends, and its result
// card has had the screen, the stream goes to Battleground's game for a segment if it is live. Once per
// Arena game (a game already over when the page loads, as when a segment hands back, doesn't count).
function rotate() {
  const R = rotation(location.search), seen = new Set(), loaded = Date.now();
  let back = false;
  try { back = Date.now() - (+sessionStorage.getItem('battle-lab-bg-back') || 0) < 60000; } catch {}
  const check = (after) => fetch(RELAY + '/stream-config.json', { cache: 'no-store' }).then((r) => r.json()).catch(() => null).then((cfg) => {
    const off = switchedOff(cfg, R.test);
    if (off) { console.info('battle-lab: stream: Battleground not shown:', off); return false; }
    return live(after);
  });
  const live = (after) => Promise.all([
    fetch('https://api.awbwbg.otw.gg/v1/state', { cache: 'no-store' }).then((r) => r.json()),
    fetch(RELAY + '/board.json', { cache: 'no-store' }).then((r) => r.json()),
    R.delayS ? fetch(RELAY + '/board.json?delay=' + R.delayS, { cache: 'no-store' }).then((r) => r.json()) : null,
  ]).then(([st, board, late]) => {
    const v = bgLive(st, board, R.idleMs, late);
    console.info('battle-lab: stream: Battleground', v.live ? `live (game ${v.game})` : `not shown: ${v.why}`);
    if (!v.live) return false;
    try { sessionStorage.setItem('battle-lab-bg-after', String(after)); } catch {}
    location.replace(bgUrl(location.search, Date.now(), after));
    return true;
  }).catch(() => false);
  setInterval(() => {
    const g = window.arenaBoardGame;
    if (g && window.arenaShownOver?.game !== String(g)) seen.add(String(g));
  }, 1000);
  addEventListener('lab:shownover', (e) => {
    const g = e.detail?.game;
    let done = null;
    try { done = sessionStorage.getItem('battle-lab-bg-after'); } catch {}
    if (!g || !seen.has(g) || done === g) return;
    if (back && Date.now() - loaded < 180000) return;   // just back from a segment: the end of a game that finished meanwhile
    setTimeout(() => check(g), RESULT_MS);
  });
  // The tournament mode: while stream-config.json names a tournament with a game being played, the stream
  // shows it (web/tourney-stream.js) instead of the Arena, straight away. Battleground's rotation is separate.
  const tourney = () => fetch(RELAY + '/stream-config.json', { cache: 'no-store' }).then((r) => r.json()).then((cfg) => cfg?.feature ? { feature: cfg.feature } : !cfg?.tournament ? null :
    fetch(RELAY + '/tournament-stream.json', { cache: 'no-store' }).then((r) => r.json())).then((d) => {
    if (d?.feature) { console.info('battle-lab: stream: the featured game', d.feature); location.replace(featuredUrl(location.search)); return; }
    if (d && tourneyLive(d)) { console.info('battle-lab: stream: tournament game live'); location.replace(tourneyUrl(location.search)); }
  }).catch(() => {});
  if (!/[?&]layout=vertical(&|$)/.test(location.search)) { setTimeout(tourney, 5000); setInterval(tourney, 30000); }   // the phone view stays on the Arena (the tournament page is 1280x720 only)
  if (R.rotateNow) {   // test hook: go as soon as Battleground is live
    const t = setInterval(() => check('now').then((went) => { if (went) clearInterval(t); }), 15000);
    check('now').then((went) => { if (went) clearInterval(t); });
  }
}
