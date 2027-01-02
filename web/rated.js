// The Arena shows one rated League game at a time, each finished turn at watching speed, and its own game when there is none (docs/pages.md, "Rated games on the Arena").
// The game comes from the public League feed and its public replay; lab.js draws it. The Arena's own game and its market go on underneath.
// ?game=KEY: that game while it's being played, then its replay. ?rated=0: only the Arena's own games.
import { RELAY, rated, showRated } from './lab.js';
import { boardOf, finished, listed, liveText, modelPicks, modelStandings, oddsKey, pick, pickNumber, replayLink, replayOf, speedFor, standings, startAt } from './rated-core.js';

const FEED = '/league/api/live.json', FEED_MS = 10000, GAME_MS = 8000, GAP_MS = 900, STALL_MS = 360000, STUCK_MS = 180000;
const STREAM = document.documentElement.classList.contains('stream');
const PICKS_MS = 15000, HOLD_MS = STREAM ? 32000 : 20000;     // a result stays up this long. On the stream, past the time it goes to Battleground (stream-rotation.js, RESULT_MS)
const KEPT = 'battle-lab-rated', Q = new URLSearchParams(location.search), $ = (id) => document.getElementById(id);
// g: the game in the feed; turns: its finished ones; at: the one on the board; came: when each came; own: the visitor chose the Arena's own game
const R = { feed: null, g: null, turns: [], at: -1, came: [], idle: true, over: false, ending: false, moved: 0, news: 0, gone: 0, own: false, skip: new Set(), busy: false, timer: 0 };
let want = Q.get('game'), link = STREAM ? null : want;   // link: the address's own game, until the first look
if (!want) try { want = sessionStorage.getItem(KEPT); } catch {}

// Never the visitor's own view of the League (a tester sees more): no cookies.
const get = async (url) => { const r = await fetch(url, { cache: 'no-store', credentials: 'omit' }); return r.ok ? r.json() : r.status; };
const rows = () => new Map(R.feed.rows.map((r) => [r.key, r]));
const waiting = () => R.turns.length - 1 - R.at;
const title = (g) => g.seats.map((s) => s.name).join(' vs ');
const keep = (key) => { try { if (key) sessionStorage.setItem(KEPT, key); else sessionStorage.removeItem(KEPT); } catch {} };

/** Takes a game's replay. True when it has a turn to show. */
function take(doc) {
  const t = finished(doc), now = Date.now();
  if (t.length > R.turns.length) { R.news = now; while (R.came.length < t.length) R.came.push(now); R.turns = t; }
  R.over = !doc.meta?.live;
  return R.turns.length > 0;
}

// The AI models' picks (desk/rated_desk.py): there may be none, and nothing waits for them. Their records are as the game began: this game's result isn't told before the board is there.
const P = { key: null, picks: [], odds: null, records: null, asked: 0 };
async function askPicks() {
  const g = R.g, now = Date.now();
  if (!g) return;
  if (P.key !== g.key) Object.assign(P, { key: g.key, picks: [], odds: null, records: null, asked: 0 });
  if (P.picks.length > 2 && P.records?.length || R.over && !waiting() || now - P.asked < PICKS_MS) return;
  P.asked = now;
  const of = async (key) => { try { const d = await get(`${RELAY}/stream-picks.json?game=${pickNumber(key)}`); return Array.isArray(d?.picks) ? d.picks : null; } catch { return null; } };
  const [picks, records] = await Promise.all([of(g.key), P.records?.length ? P.records : of('record')]);
  const odds = picks?.length ? await of(oddsKey(g.key)) : null;      // after the picks: it is there before them
  if (P.key !== g.key) return;
  P.odds = odds ?? P.odds; P.picks = picks ?? P.picks; P.records = records;
  label();
}
/** Who won, once the board is at the end: 1, 2 or null (a draw). undefined before, or while it isn't known. */
function winner() {
  if (!R.over || waiting() || !R.idle) return undefined;
  const done = R.feed?.games.find((x) => x.key === R.g.key), t = R.turns.at(-1), won = t?.over?.winners;
  if (done) return done.winner ?? null;
  return won?.length === 1 ? Object.keys(t.names).sort((a, b) => a - b).indexOf(String(won[0])) + 1 || undefined : undefined;
}

function label() {
  if (!R.g) return;
  rated.picks = P.key === R.g.key ? modelPicks(P.picks, P.records, R.g, winner(), P.odds) : [];
  rated.models = P.key === R.g.key ? modelStandings(P.records) : [];
  const n = waiting(), next = R.turns[R.at] && Object.keys(R.turns[R.at].names).sort((a, b) => a - b).findIndex((id) => id !== String(R.turns[R.at].player));
  rated.label = R.over && !n ? 'Game over' : liveText(n, Date.now() - (R.came[R.at] ?? 0));
  rated.wait = !R.over && !n && R.idle && Date.now() - R.moved > 15000 ? `waiting for ${R.g.seats[next]?.name}` : '';
  dispatchEvent(new CustomEvent('arena:rated'));
}

function give(i) {
  clearTimeout(R.timer);
  rated.standings = (top) => standings(R.feed?.rows ?? [], R.g?.seats.map((s) => s.name) ?? [], top);
  const r = rows(), b = boardOf(R.turns[i], R.g, r, speedFor(R.turns.length - 1 - i));
  R.at = i; R.idle = false; R.moved = Date.now();
  rated.soFar = () => ({ format: 'libaw-game', meta: { game: R.g.key, map: R.g.map }, turns: R.turns.slice(0, R.at + 1).map((t) => boardOf(t, R.g, r)) });
  label();
  showRated(b);
}

/** The next turn, once the board has played the one before. */
function next() {
  if (!R.g || !R.idle || R.ending) return;
  clearTimeout(R.timer);
  if (waiting() > 0) R.timer = setTimeout(() => R.g && waiting() > 0 && give(R.at + 1), GAP_MS);
  else if (R.over) { R.ending = true; R.timer = setTimeout(() => leave(true), HOLD_MS); }
}

async function start(g) {
  const url = replayOf(g), doc = url && await get(url);
  if (!doc || typeof doc === 'number') return false;
  Object.assign(R, { g, url, turns: [], came: [], at: -1, over: false, ending: false, gone: 0, idle: true });
  if (!take(doc) || R.over) { R.g = null; return false; }
  keep(g.key);
  give(startAt(R.turns.length));
  void askPicks();
  return true;
}

/** Ends this game here: the next one, or the Arena's own. */
async function leave(done) {
  if (!R.g) return;
  clearTimeout(R.timer);
  if (done) R.skip.add(R.g.key);
  R.g = null; keep(null); want = null;
  try { const d = await get(FEED); R.feed = typeof d === 'object' ? d : null; } catch { R.feed = null; }
  if (!R.feed || !await choose()) showRated(null);
  say();
}

/** Starts the game to show, if there is one and the visitor may be moved to it. */
async function choose() {
  if (R.own || window.arenaHolds) return false;
  const g = R.feed.playing.find((x) => x.key === want && x.href && !R.skip.has(x.key)) ?? pick(R.feed, R.skip);
  return !!g && start(g);
}

async function look() {
  let d;
  try { d = await get(FEED); } catch { return; }        // no network: what is on the board stays
  if (typeof d === 'number') { if (d < 500) { R.feed = null; await leave(false); } return say(); }
  R.feed = d;
  const over = replayLink(d, link); link = null;
  if (over) return location.replace(over);
  if (!R.g) await choose();
  else if (listed(d, R.g.key)) R.gone = 0;
  else {        // it has just ended, and its result is a few seconds away; or it isn't everyone's to see any more
    if (!R.over) try { const doc = await get(R.url); if (typeof doc === 'object') take(doc); } catch { /* the next look may work */ }
    if (++R.gone > (R.over ? 6 : 1)) await leave(true);
  }
  say();
}

async function follow() {
  if (!R.g) return;
  if (!R.over) {
    const g = R.g;
    try { const doc = await get(R.url); if (R.g === g && typeof doc === 'object') take(doc); } catch { /* the next look may work */ }
    if (R.g !== g) return;
  }
  const quiet = Date.now() - Math.max(R.news, R.moved);
  if (!waiting() && !R.over && quiet > STALL_MS) { const key = R.g.key; await leave(true); setTimeout(() => R.skip.delete(key), STALL_MS); return; }
  if (!R.idle && !document.hidden && quiet > STUCK_MS) return STREAM ? location.reload() : void leave(true);        // a board that stopped drawing
  label(); next();
  void askPicks();
}

const once = (f) => async () => { if (R.busy || (document.hidden && !STREAM)) return; R.busy = true; try { await f(); } catch (e) { console.warn('rated game', e); } finally { R.busy = false; } };

// The line in the card, beside the Arena's own game: the rated one, and the way to it. The way back is in the Bet tab (arena-market.js).
function say() {
  const line = $('rated-line');
  if (!line) return;
  const g = !R.g && R.feed && (R.feed.playing.find((x) => x.key === want && x.href) ?? pick(R.feed, R.skip));
  line.hidden = !g;
  if (!g) return;
  const text = `Rated game now: ${title(g)}.`;
  if (line.dataset.text === text) return;
  line.dataset.text = text;
  const b = Object.assign(document.createElement('button'), { type: 'button', className: 'mk-link', textContent: 'Watch it' });
  b.onclick = back;
  line.replaceChildren(text + ' ', b);
}
function own() { want = R.g?.key ?? want; R.own = true; clearTimeout(R.timer); R.g = null; keep(null); showRated(null); say(); }
async function back() {
  while (R.busy) await new Promise((ok) => setTimeout(ok, 50));
  R.busy = true; R.own = false;
  try { await watch(); } catch (e) { console.warn('rated game', e); } finally { R.busy = false; }
}
async function watch() {
  const g = R.feed?.playing.find((x) => x.key === want && x.href) ?? pick(R.feed, R.skip);
  if (g && !await start(g)) showRated(null);
  say();
}
document.addEventListener('click', (e) => { if (e.target.closest('[data-own-game]') && R.g) own(); });

addEventListener('lab:progress', (e) => {
  const d = e.detail;
  if (!R.g || d.game !== R.g.key || d.turn !== R.turns[R.at]?.turn) return;
  R.moved = Date.now();
  if (d.done === Infinity && !R.idle) { R.idle = true; label(); next(); }
});
// Back after a while in a hidden tab: the newest turn.
addEventListener('arena:revive', async () => {
  if (!R.g) return;
  const g = R.g;
  try { const doc = await get(R.url); if (R.g === g && typeof doc === 'object') take(doc); } catch { /* as it was */ }
  if (R.g === g) give(R.turns.length - 1);
});

if (Q.get('rated') !== '0') {
  const first = once(look);
  // Who holds a bet on the Arena's own game stays on it: the market says so first (arena-market.js).
  Promise.race([window.arenaMe, new Promise((ok) => setTimeout(ok, 3000))]).then(first);
  setInterval(first, FEED_MS);
  setInterval(once(follow), GAME_MS);
  setInterval(label, 5000);
}
