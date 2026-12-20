// The Battleground page in the 24/7 stream's kiosk view (/battleground?stream=1, deploy/stream/): one
// segment of the stream's rotation (stream-rotation.js). The board as on the page, and beside it the
// game's overlay: "Battleground: live on AWBW", the players (CO, funds, power meter, turn clock), the
// market's odds and the API bettors' newest picks. When the segment ends it goes back to the Arena.
// While it shows, it tells the relay (POST /stream-mode) so the model desk posts Battleground bets
// in the stream's chat only then. Nothing here runs outside ?stream=1.
import { esc, gold, RELAY, COS, meter, portrait, armyOf } from './lab.js';
import { params, segmentEnd, arenaUrl, segmentStopped, fogSafe, bgFog } from './stream-rotation.js';
import { layoutOf } from './stream-layout.js';

const STREAM = document.documentElement.classList.contains('stream');
// The phone view (layout=vertical) follows the 1280x720 page: it never tells the relay the stream's mode.
const FOLLOWER = layoutOf(location.search) === 'vertical';
const $ = (id) => document.getElementById(id);
const P = params(location.search);
const T = { start: P.start ?? Date.now(), lastTurnAt: Date.now(), turnKey: '', game: null, market: null, over: false, overAt: null,
  featured: null, lostAt: null, state: null, board: null, left: false };
const PICS = new Map();
const pic = (co) => {
  if (!co) return '';
  if (!PICS.has(co)) { PICS.set(co, ''); portrait(co).then((src) => { if (src) { PICS.set(co, src); draw(); } }); }
  return PICS.get(co);
};
const kGold = (n) => (Math.abs(n) >= 100000 ? `${Math.round(n / 1000)}k` : Math.abs(n) >= 10000 ? `${(n / 1000).toFixed(1).replace(/\.0$/, '')}k` : gold(n));
const clock = (sec) => { sec = Math.max(0, Math.floor(sec)); const h = Math.floor(sec / 3600), m = Math.floor(sec / 60) % 60, s = sec % 60;
  return h ? `${h}:${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}` : `${m}:${String(s).padStart(2, '0')}`; };
const pct = (p) => `${Math.round(100 * p)}%`;

function onBoard(b) {
  if (!b || b.none) return;
  T.board = b;
  if (bgFog(null, b) && !b.fog_replay) { T.fog = true; if (!T.left) leave('fog game'); return; }   // still being played
  if (T.game == null && !b.fog) T.game = String(b.game);
  if (String(b.game) !== String(T.game)) return;
  const key = `${b.game}-${b.turn}`;
  if (key !== T.turnKey) { T.turnKey = key; T.lastTurnAt = Date.now(); }
  if (b.over && !T.over) { T.over = true; T.overAt = Date.now(); }
  draw();
}

function onState(st) {
  if (st?.skip && !T.left) return leave('a player the stream never features');
  if (bgFog(st) && !st.fog_replay && !T.left) { T.fog = true; return leave('fog game'); }
  T.state = fogSafe(st);
  T.featured = st?.game?.game_id ?? null;
  if (T.game == null && T.featured) T.game = String(T.featured);
  if (st?.market && String(st.market.metadata?.game_id ?? '') === String(T.game)) T.market = st.market.id;
  draw();
}

// The players, one row each, in turn order (Battleground's stats).
function seats(st) {
  const s = st?.stats, m = st?.market;
  const players = [...(s?.players || [])].sort((a, b) => (a.order ?? 0) - (b.order ?? 0));
  if (!players.length) return '';
  const price = (name) => m?.outcomes?.find((o) => o.name === name)?.price;
  return players.map((p) => {
    const on = String(p.pid) === String(s.currentTurnPid), src = pic(COS[p.coId]), q = price(p.username), army = armyOf(p);
    // A fog game's figures are cut to what a spectator sees (fogSafe): only those it has.
    const stats = [p.income != null ? `+${kGold(p.income)}/day` : null, p.unitCount != null ? `${p.unitCount} unit${p.unitCount === 1 ? '' : 's'}` : null,
      p.armyValue != null ? `army ${kGold(p.armyValue)}` : null, p.properties != null ? `${p.properties} props` : null].filter(Boolean).join(' · ');
    return `<div class="sx-seat${on ? ' on' : ''}" style="--army:${army}">` +
      `<span class="sx-pic">${src ? `<img src="${esc(src)}" alt="">` : ''}</span>` +
      `<span class="sx-pn">${on ? '<i class="sx-to" aria-label="To move">▶</i>' : ''}<b>${esc(p.username)}</b><small>${esc(COS[p.coId] ?? '')}</small>` +
      (p.turnClock != null ? `<small class="sx-clock" data-pid="${esc(p.pid)}" data-left="${+p.turnClock}">${clock(p.turnClock)}</small>` : '') + '</span>' +
      (p.funds != null ? `<span class="sx-funds">${gold(p.funds)}<small> G</small></span>` : '<span class="sx-funds sx-muted">?</span>') +
      `<span class="sx-meter">${meter(p) || '<span class="sx-muted">No CO powers</span>'}</span>` +
      (q != null ? `<b class="sx-pct" style="color:${army}" title="Battleground's market">${pct(q)}</b>` : '') +
      `<span class="sx-st">${stats}</span></div>`;
  }).join('');
}

// The API bettors' newest pick each in this market (Battleground's trade list), up to four, newest first.
function bettors(st) {
  const m = st?.market;
  if (!m) return '';
  const ids = new Set(m.outcomes.map((o) => o.id)), last = new Map();
  for (const t of st.trades || []) {
    if (!ids.has(t.outcome_id) || t.source !== 'api' || t.username === 'The House') continue;
    const had = last.get(t.username);
    if (!had || t.id > had.id) last.set(t.username, t);
  }
  const players = st.stats?.players || [];
  return [...last.values()].sort((a, b) => b.id - a.id).slice(0, 4).map((t) => {
    const army = armyOf(players.find((p) => p.username === t.outcome_name));
    const sold = t.shares < 0;
    const at = t.shares ? Math.abs(t.cost / t.shares) : t.price_at_trade;
    return `<div class="sx-card" style="border-color:${army}"><div class="sx-who"><b>${esc(t.username)}</b><small>API</small></div>` +
      `<div class="sx-pick"><b>${esc(t.outcome_name)}</b> · ${sold ? 'sold ' : ''}${gold(Math.abs(t.cost))} gold at ${pct(at)}</div></div>`;
  }).join('');
}

// The model desk's picks on this game (no market: Battle Lab opens none on Battleground games), from the
// board as the stream shows it. Each seat once, with its reason.
let PICKS = [];
function loadPicks() {
  if (!T.game) return;
  fetch(RELAY + '/stream-picks.json?game=' + encodeURIComponent(T.game), { cache: 'no-store' }).then((r) => r.json())
    .then((d) => { PICKS = d.picks || []; draw(); }).catch(() => {});
}
function deskCards(st) {
  const players = st?.stats?.players || [];
  return PICKS.map((k) => `<div class="sx-card" style="border-color:${armyOf(players.find((p) => p.username === k.side))}"><div class="sx-who"><b>${esc(k.label)}</b><small>${esc(k.username)}</small></div>` +
    `<div class="sx-pick"><b>${esc(k.side)}</b> · picked at ${pct(k.price)}</div>${k.reason ? `<div class="sx-note">“${esc(k.reason)}”</div>` : ''}</div>`).join('');
}

function draw() {
  if (!STREAM) return;
  const st = T.state, m = st?.market, s = st?.stats;
  const title = m ? m.title.replace(/^Game #\d+: /, '') : T.board?.names ? Object.values(T.board.names).join(' vs ') : 'Battleground';
  $('sx-title').textContent = title;
  $('sx-fog').hidden = !T.board?.fog_replay;   // a finished fog game, shown whole
  const meta = m?.metadata || {};
  $('sx-day').textContent = [s?.day ? `Day ${s.day}` : null, meta.map_name].filter(Boolean).join(' · ');
  const seatHtml = seats(st);
  $('sx-seats').hidden = !seatHtml;
  $('sx-seats').innerHTML = seatHtml;
  if (m?.outcomes?.length) {
    const players = s?.players || [];
    $('sx-odds').innerHTML = `<div class="sx-bar"><small>Odds</small><div class="sx-track">` + m.outcomes.map((o) =>
      `<i style="width:${(100 * o.price).toFixed(1)}%;background:${armyOf(players.find((p) => p.username === o.name))}">${o.price >= 0.12 ? pct(o.price) : ''}</i>`).join('') +
      `</div></div><p class="sx-muted sx-src">Battleground's market${m.status === 'open' ? '' : ` (${esc(m.status)})`} · bet in its Twitch chat</p>`;
  } else $('sx-odds').innerHTML = '<p class="sx-muted">No market open.</p>';
  const picks = deskCards(st), desk = bettors(st);
  $('sx-desk').hidden = !picks && !desk;
  $('sx-desk').innerHTML = (picks ? `<p class="sx-h">The desk's picks · no market here, just their reads</p>${picks}` : '') +
    (desk ? `<p class="sx-h sx-api">Betting on Battleground's market</p>${desk}` : '');
  const left = Math.max(0, P.segMs - (Date.now() - T.start));
  $('sx-next').textContent = T.over ? 'Game over · back to the Arena shortly' : `Back to the Arena in ${Math.ceil(left / 60000)} min, or when this game ends`;
  fit();
}

// Too tall: the odds' source line, then the API bettors, then the desk's reasons to 2 lines, to none, cards on one line.
const FITS = ['bfit1', 'bfit2', 'bfit3', 'fit5', 'fit6'];
function fit() {
  const sx = $('sx');
  sx.classList.remove(...FITS);
  for (const c of FITS) { if (sx.scrollHeight <= sx.clientHeight + 1) break; sx.classList.add(c); }
}

function tick() {
  for (const el of document.querySelectorAll('#sx .sx-clock')) {
    const live = String(T.state?.stats?.currentTurnPid) === el.dataset.pid;
    if (!live) continue;
    el.dataset.left = String(Math.max(0, +el.dataset.left - 1));
    el.textContent = clock(+el.dataset.left);
  }
  if (!T.left) {
    const why = segmentEnd(T, Date.now(), P.segMs, P.idleMs);
    if (why) leave(why);
  }
}

function leave(why) {
  T.left = true;
  try { sessionStorage.setItem('battle-lab-bg-back', String(Date.now())); } catch {}
  console.info('battle-lab: stream: back to the Arena:', why);
  if (!FOLLOWER) fetch(RELAY + '/stream-mode', { method: 'POST', body: JSON.stringify({ mode: 'arena' }), keepalive: true }).catch(() => {});
  setTimeout(() => location.replace(arenaUrl(location.search)), 300);
}

function beacon() {
  if (T.left || !T.game || FOLLOWER) return;
  fetch(RELAY + '/stream-mode', { method: 'POST', body: JSON.stringify({ mode: 'battleground', game: T.game, market: T.market, delay: P.delayS }) }).catch(() => {});
}

if (STREAM) {
  for (const id of ['sx', 'sx-foot']) $(id).hidden = false;
  addEventListener('lab:bgstate', (e) => onState(e.detail));
  addEventListener('lab:relay', (e) => { if (e.detail?.type === 'board') onBoard(e.detail.board); });
  // A feed out (the header's live dot, which lab.js keeps: the relay, Battleground or AWBW) for 2 minutes:
  // an outage, so back to the Arena.
  setInterval(() => {
    const dot = $('dot')?.classList, down = dot?.contains('bad') || dot?.contains('warn');
    T.lostAt = down ? (T.lostAt ?? Date.now()) : null;
  }, 5000);
  setInterval(tick, 1000);
  addEventListener('stream:refit', () => fit());   // the phone view's commentary line (stream-layout.js)
  setInterval(draw, 30000);
  setInterval(beacon, 30000);
  setInterval(loadPicks, 20000); setTimeout(loadPicks, 4000);
  // The relay's switch (stream-config.json): turned off, or a skipped player's game, ends the segment.
  const config = () => fetch(RELAY + '/stream-config.json', { cache: 'no-store' }).then((r) => r.json()).then((cfg) => {
    if (cfg?.why?.length && !$('sx-why').textContent) $('sx-why').textContent = cfg.why.join(' · ');   // why it's on now
    const off = segmentStopped(cfg, P.test);
    if (off && !T.left) leave(off);
  }).catch(() => {});
  config(); setInterval(config, 30000);
  setTimeout(beacon, 3000);
  // Whatever happens on this page, the stream never stays here past the segment and a minute.
  setTimeout(() => { if (!T.left) leave('failsafe'); }, P.segMs - (Date.now() - T.start) + 60000);
  $('sx-lag').textContent = P.delayS ? `Shown ${Math.round(P.delayS / 60 * 10) / 10} min behind, like Battleground's own stream` : '';
  draw();
}
