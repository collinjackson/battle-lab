// The Arena Market on the Arena page (server/market.py, docs/market.md): play-money bets on the
// game on the board. The odds, your gold and positions, buy and sell, recent trades, the last
// result, the leaderboards and your API key. Signing in goes through Twitch on the relay, which
// sends you back here with a session in the address's #fragment; the page keeps it in this browser.
import { esc, gold, RELAY } from './lab.js';

const $ = (id) => document.getElementById(id);
const API = RELAY + '/market/v1';
const KEY = 'battle-lab-market-session';
const M = { state: null, me: null, session: null, view: 'bet', lb: 'gold', amount: 50, busy: false, msg: '', ws: null, key: null };

// A session handed back by the sign-in (or its error), then out of the address bar.
{
  const h = new URLSearchParams(location.hash.slice(1));
  if (h.get('market_session')) { try { localStorage.setItem(KEY, h.get('market_session')); } catch {} M.view = 'bet'; }
  if (h.get('market_error')) M.msg = 'Signing in didn’t work. Try again.';
  if (h.get('market_session') || h.get('market_error')) history.replaceState(null, '', location.pathname + location.search);
  try { M.session = localStorage.getItem(KEY); } catch {}
}

const pct = (p) => `${(100 * p).toFixed(1)}%`;
const signed = (n) => (n >= 0 ? '+' : '−') + gold(Math.abs(n));
const authed = (opts = {}) => ({ ...opts, headers: { ...(opts.headers || {}), Authorization: `Bearer ${M.session}`, 'Content-Type': 'application/json' } });

async function getMe() {
  if (!M.session) { M.me = null; return; }
  try {
    const r = await fetch(API + '/me', authed({ cache: 'no-store' }));
    if (r.status === 401) { signOut(false); return; }
    M.me = r.ok ? await r.json() : M.me;
  } catch {}
}

function signOut(tell = true) {
  if (tell && M.session) fetch(API + '/logout', authed({ method: 'POST' })).catch(() => {});
  try { localStorage.removeItem(KEY); } catch {}
  M.session = null; M.me = null; M.key = null;
  connect(); draw();
}

async function order(body) {
  if (M.busy) return;
  M.busy = true; M.msg = ''; draw();
  try {
    const r = await fetch(API + '/orders', authed({ method: 'POST', body: JSON.stringify({ ...body, market_id: M.state?.market?.id }) }));
    const o = await r.json();
    if (o.status === 'filled') {
      const t = o.result.trade;
      M.msg = t.shares > 0 ? `Bought ${gold(t.shares)} shares for ${gold(t.cost)} gold.` : `Sold ${gold(-t.shares)} shares for ${gold(-t.cost)} gold.`;
    } else M.msg = `Not done: ${o.error || 'try again'}.`;
  } catch { M.msg = 'Not done: the market didn’t answer.'; }
  M.busy = false;
  await getMe(); draw();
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

function oddsHtml(m, mine) {
  const open = m.status === 'open';
  return m.outcomes.map((o) => {
    const held = mine.get(o.id);
    return `<div class="mk-out">
      <div class="mk-row"><span class="mk-name" title="${esc(o.name)}">${esc(o.name)}</span><b class="mk-p">${pct(o.price)}</b></div>
      <div class="mk-bar" role="img" aria-label="${esc(o.name)} ${pct(o.price)}"><i style="width:${(100 * o.price).toFixed(1)}%"></i></div>
      ${held ? `<div class="mk-held">You hold ${gold(held.shares)} shares, worth ${gold(held.current_value)} now (${signed(held.pnl)}).` +
        (open && M.session ? ` <button class="mk-link" data-sell="${o.id}">Sell all</button>` : '') + `</div>` : ''}
      ${open && M.session ? `<button class="mk-buy" data-buy="${o.id}" ${M.busy ? 'disabled' : ''}>Bet ${M.amount === 'all' ? 'all' : gold(M.amount)} on ${esc(o.name)}</button>` : ''}
    </div>`;
  }).join('');
}

function tradesHtml(trades) {
  if (!trades?.length) return '<p class="credit">No bets yet in this game.</p>';
  return `<table class="mk-trades"><thead><tr><th>Who</th><th>On</th><th class="num">Gold</th><th class="num">Odds</th></tr></thead><tbody>` +
    trades.slice(0, 12).map((t) => `<tr><td class="who" title="${esc(t.username)}">${esc(t.username)}${t.source === 'api' ? ' <span title="Through the API">\u{1F916}</span>' : ''}</td>` +
      `<td class="cut" title="${esc(t.outcome_name)}">${esc(t.outcome_name)}</td><td class="num${t.shares < 0 ? ' sold' : ''}">${t.shares < 0 ? '−' : ''}${gold(Math.abs(t.cost))}</td>` +
      `<td class="num">${(100 * t.price_at_trade).toFixed(0)}%</td></tr>`).join('') + '</tbody></table>';
}

function lastHtml(r) {
  if (!r) return '';
  const head = r.status === 'cancelled' ? 'Last game: a draw, every bet refunded.' : `Last game: ${esc(r.winning_outcome?.name ?? '?')} won.`;
  const best = (r.results || []).filter((x) => !x.is_bot).slice(0, 3).map((x) => `${esc(x.username)} ${signed(x.pnl)}`).join(', ');
  return `<p class="credit">${head}${best ? ` ${best}.` : ''}</p>`;
}

function boardHtml() {
  const rows = M.boards?.[M.lb];
  const seg = `<div class="seg" role="group" aria-label="Leaderboard">${[['gold', 'Gold'], ['day', '24 h'], ['week', '7 days'], ['all', 'All time']]
    .map(([v, l]) => `<button data-lb="${v}" aria-pressed="${M.lb === v}">${l}</button>`).join('')}</div>`;
  if (!rows) return seg + '<p class="credit">Loading…</p>';
  if (!rows.length) return seg + '<p class="credit">Nobody yet.</p>';
  const gold_ = M.lb === 'gold';
  return seg + `<table class="mk-lb"><thead><tr><th class="num">#</th><th>Who</th><th class="num">${gold_ ? 'Gold' : 'Profit'}</th>${gold_ ? '<th class="num" title="What their bets on this game cost">In bets</th>' : '<th class="num">Games</th>'}</tr></thead><tbody>` +
    rows.slice(0, 25).map((e, i) => `<tr><td class="num">${e.rank ?? i + 1}</td><td class="who" title="${esc(e.username)}">${esc(e.username)}${e.is_bot ? ' <span title="The House">\u{1F3E6}</span>' : e.via_api ? ' <span title="Trades through the API">\u{1F916}</span>' : ''}</td>` +
      `<td class="num">${gold_ ? gold(e.gold) : signed(e.pnl)}</td><td class="num">${gold_ ? gold(e.in_bets) : e.games}</td></tr>`).join('') + '</tbody></table>';
}

function draw() {
  const box = $('xbet');
  if (!box) return;
  const st = M.state, m = st?.market, a = M.me?.account;
  const mine = new Map((a?.positions || []).map((p) => [p.outcome_id, p]));
  const tabs = `<div class="seg" role="group" aria-label="Market">${[['bet', 'Bet'], ['boards', 'Leaderboard'], ['api', 'API']]
    .map(([v, l]) => `<button data-view="${v}" aria-pressed="${M.view === v}">${l}</button>`).join('')}</div>`;
  let body = '';
  if (M.view === 'bet') {
    const who = a ? `<p class="meta mk-me"><span>${esc(a.username)}: <b>${gold(a.betting_power)}</b> gold to bet</span><button class="mk-link" id="mk-out">Sign out</button></p>`
                  : `<p class="mk-signin"><a class="mk-buy" href="${esc(RELAY)}/market/auth/twitch">Sign in with Twitch to bet</a><span class="credit">Play money: you start with 1,000 gold and never drop below 100.</span></p>`;
    const amounts = a && m?.status === 'open' ? `<div class="seg mk-amt" role="group" aria-label="How much">${[10, 50, 100, 250, 'all']
      .map((v) => `<button data-amt="${v}" aria-pressed="${M.amount === v}">${v === 'all' ? 'All in' : gold(v)}</button>`).join('')}</div>` : '';
    const head = m ? `<p class="meta">${m.status === 'open' ? 'Who wins this game? Betting is open until it ends.' : m.status === 'resolved' ? 'This game is over.' : 'This game was cancelled: bets refunded.'}</p>`
                   : '<p class="meta">No market right now: betting opens when the next game starts.</p>';
    body = who + head + (m ? amounts + oddsHtml(m, mine) : '') + (M.msg ? `<p class="mk-msg" role="status">${esc(M.msg)}</p>` : '') +
      '<p class="meta mk-sub">Recent bets</p>' + tradesHtml(st?.trades) + lastHtml(st?.last_result) +
      '<p class="credit">A share pays 1 gold if its side wins. The House reprices the odds at each turn’s start from a public model of the board; between turns, only bets move them. Gold is play money: it can’t be bought, sold or cashed out.</p>';
  } else if (M.view === 'boards') {
    body = boardHtml();
  } else {
    const k = M.me?.key;
    body = `<p class="meta">Trade from a bot</p><p class="credit">The market speaks AWBW Battleground’s trading API: the same routes and fields, at <code>${esc((RELAY || location.origin) + '/market')}</code>. A bot written for Battleground trades here by changing its base URL and key. <a href="https://github.com/collinjackson/battle-lab/blob/main/docs/market.md" target="_blank" rel="noopener">The API</a>.</p>` +
      (a ? `<p class="credit">${k ? `Your key was made ${esc(k.created_at.slice(0, 10))}${k.last_used_at ? `, last used ${esc(k.last_used_at.slice(0, 16).replace('T', ' '))} UTC` : ''}.` : 'You have no key yet.'}</p>` +
        (M.key ? `<p class="mk-key"><code>${esc(M.key)}</code></p><p class="credit">Shown once: copy it now. Send it as <code>Authorization: Bearer …</code>.</p>` : '') +
        `<button class="mk-buy" id="mk-key">${k ? 'Make a new key (the old one stops working)' : 'Make a key'}</button>`
        : '<p class="credit">Sign in with Twitch (on Bet) to make a key.</p>');
  }
  box.innerHTML = tabs + body;
}

$('xbet')?.addEventListener('click', (e) => {
  const t = e.target.closest('button'); if (!t) return;
  if (t.dataset.view) { M.view = t.dataset.view; if (M.view === 'boards') boards(); draw(); return; }
  if (t.dataset.lb) { M.lb = t.dataset.lb; draw(); return; }
  if (t.dataset.amt) { M.amount = t.dataset.amt === 'all' ? 'all' : +t.dataset.amt; draw(); return; }
  if (t.dataset.buy) { const id = +t.dataset.buy; order(M.amount === 'all' ? { side: 'buy', outcome_id: id, all: true } : { side: 'buy', outcome_id: id, amount: M.amount }); return; }
  if (t.dataset.sell) { order({ side: 'sell', outcome_id: +t.dataset.sell, all: true }); return; }
  if (t.id === 'mk-out') { signOut(); return; }
  if (t.id === 'mk-key') { newKey(); return; }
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
      if (M.session && (d.state.market?.id !== before || d.state.market?.status !== was || d.type === 'hello')) getMe().then(draw);
      else if (M.session) getMe().then(draw);
      draw();
    }
  };
  ws.onclose = () => { if (M.ws === ws) setTimeout(connect, 5000); };
}
connect();
getMe().then(draw);
draw();
setInterval(() => { if (M.view === 'boards' && !$('xbet')?.closest('.pane')?.hidden) boards(); }, 30000);
