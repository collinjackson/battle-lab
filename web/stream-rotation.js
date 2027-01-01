// The 24/7 stream's rotation (?stream=1): after each Arena game ends, if Battleground's stream game is
// live, the stream shows it for one segment, then goes back to the Arena. A segment ends when that game
// ends, after SEGMENT_MIN minutes, or after IDLE_MIN minutes with no new turn, whichever comes first.
// With no live Battleground game (between games, an outage, a fog game still being played) the stream stays on
// the Arena. Nobody can spectate a fog game while it's played; Battleground shows fog games as replays once
// they're over, and so may the stream, whole, but only when the relay itself has AWBW's word that the game is
// over (its board says "fog_replay"). (The Arena's own bot games, fog or not, aren't affected.)
// The Arena page (arena-market.js) starts a segment and the Battleground page (bg-stream.js) ends it,
// each by going to the other page's ?stream=1 address. Pure functions here (tests/stream-rotation.test.mjs).
//
// Test hooks, in the address: segmin=N and idlemin=N (minutes, decimals allowed) shorten the segment;
// rotate=now goes to Battleground as soon as the Arena page finds it live, without waiting for a game to end;
// bgtest=1 turns Battleground segments on in this browser while the relay's switch is off.
//
// The switch: Battleground segments run only when the relay's stream-config.json (in its store) says
// {"battleground": true}; it's off when absent. Its "skip" list names AWBW players whose games are never shown.
export const SEGMENT_MIN = 30;
export const IDLE_MIN = 10;
export const RESULT_MS = 27000;   // after an Arena game's end: its result card has the screen for 25 s
export const OVER_MS = 20000;     // after a Battleground game's end: its game-over card, then back
// The live view runs this far behind (minutes; ?delay=N, 0 to 10): Battleground's own Twitch stream lags
// AWBW by minutes, and ours mustn't show a move before theirs does. The relay keeps 10 minutes of boards.
export const DELAY_MIN = 5;
const KEPT = ['segmin', 'idlemin', 'fast', 'delay', 'bgtest', 'layout', 'rated'];   // layout=vertical: the phone view stays vertical   // carried between the two pages (rotate=now isn't: it would loop)

export function params(search) {
  const q = new URLSearchParams(search);
  const min = (k, d) => { const v = Number(q.get(k)); return v > 0 ? v : d; };
  return { segMs: min('segmin', SEGMENT_MIN) * 60000, idleMs: min('idlemin', IDLE_MIN) * 60000,
    rotateNow: q.get('rotate') === 'now', test: q.get('bgtest') === '1', start: Number(q.get('seg')) || null, after: q.get('after'),
    delayS: Math.round(Math.min(10, q.has('delay') && Number(q.get('delay')) >= 0 ? Number(q.get('delay')) : DELAY_MIN) * 60) };
}

function carry(search, extra) {
  const q = new URLSearchParams(search), out = new URLSearchParams({ stream: '1' });
  for (const k of KEPT) if (q.has(k)) out.set(k, q.get(k));
  for (const [k, v] of Object.entries(extra)) out.set(k, String(v));
  return out.toString();
}
export const bgUrl = (search, now, after) => '/battleground?' + carry(search, { seg: now, ...(after != null ? { after } : {}) });
export const arenaUrl = (search) => '/arena?' + carry(search, {});

// Whether a Battleground game is a fog game, by anything that says so: Battleground's feed (stats, market),
// or the relay's board ({"fog": true}, a fogged spectator board, or a start with fog).
export const bgFog = (state, ...boards) => !!(state?.stats?.fog || state?.market?.metadata?.fog
  || boards.some((b) => b && (b.fog || b.fogged || b.start?.fog)));

// Whether Battleground's stream game is live: Battleground's feed names a game with
// its market open, the relay's board is that game (not fog, not over), and it moved in the last idle window.
// late: the relay's board as it was the stream's delay ago (null without a delay): it must be this game too.
export function bgLive(state, board, idleMs = IDLE_MIN * 60000, late = null) {
  const g = state?.game?.game_id;
  if (!g) return { live: false, why: 'no game featured' };
  if (state.market?.status !== 'open') return { live: false, why: 'no open market' };
  // A fog game: only a finished one, by the relay's own check (fog_replay on its boards, live and delayed).
  const replay = !!(board?.fog_replay && (!late || late.fog_replay));
  if (bgFog(state, board, late) && !replay) return { live: false, why: 'fog game' };
  if (!board || board.none || String(board.game) !== String(g)) return { live: false, why: 'no board for the game yet' };
  if (board.over) return { live: false, why: 'game over' };
  if (board.age != null && board.age * 1000 > idleMs) return { live: false, why: 'no move lately' };
  if (late && (late.none || String(late.game) !== String(g) || late.over)) return { live: false, why: 'the delayed view is not on this game yet' };
  return { live: true, game: String(g), market: state.market.id, ...(replay ? { fogReplay: true } : {}) };
}

// Battleground's state with a fog game's board figures cut to what a spectator sees (the relay does the
// same in /bg-state.json): no funds, income, unit count, army value or properties. Other games as they are.
const FOG_STATS = ['gameId', 'day', 'fog', 'currentTurnPid', 'historyTurns', 'maxDays', 'captureLimit'];
const FOG_PLAYER = ['pid', 'username', 'order', 'team', 'coId', 'countriesId', 'eliminated', 'coPower', 'coMaxPower', 'coMaxSpower', 'coPowerOn', 'turnClock'];
const pick = (o, keys) => Object.fromEntries(keys.filter((k) => o && k in o).map((k) => [k, o[k]]));
export function fogSafe(st) {
  if (!st?.stats?.fog || st.fog_replay) return st;   // fog_replay: the relay has AWBW's word the game is over
  return { ...st, stats: { ...pick(st.stats, FOG_STATS), players: (st.stats.players || []).map((p) => pick(p, FOG_PLAYER)) } };
}

// Whether the relay's switch (GET /stream-config.json) lets the stream show Battleground's game now: null
// if so, else why not. test: this browser's bgtest=1.
// Segments are rare: only a game with a featured player in it (the relay's "notable" list, or a rating
// threshold) or busy betting on Battleground's market (8+ bets or 3,000+ gold from people in 10 min, or
// a 25-point swing; the relay's "why"), and only while a full segment still fits under 10% of the last
// 24 h ("room").
// test (bgtest=1) skips the switch and the featured-player rule, never the skip list or the cap.
export function switchedOff(cfg, test = false) {
  if (!cfg) return 'no stream config';
  if (cfg.skip) return 'a player the stream never features';
  if (!cfg.battleground && !test) return 'switched off';
  if (cfg.room === false) return `Battleground's share of the last 24 h is at its cap (${Math.round(100 * (cfg.share ?? 0))}%)`;
  if (!cfg.notable && !test) return 'no featured player, and betting is quiet';
  return null;
}
// Once a segment runs, only the switch and the skip list end it early.
export const segmentStopped = (cfg, test = false) => (!cfg ? null : cfg.skip ? 'a player the stream never features' : !cfg.battleground && !test ? 'switched off' : null);

// Why the Battleground segment should end now, or null to stay. s: {start, lastTurnAt, game (the
// segment's), boardGame, over, overAt, fog (a fog game: Battleground's feed or the relay says so),
// featured (the game Battleground features now),
// lostAt (when the page last lost both feeds, null while connected)}.
export function segmentEnd(s, now, segMs = SEGMENT_MIN * 60000, idleMs = IDLE_MIN * 60000) {
  if (s.fog) return 'fog game';   // a Battleground fog game is never shown: straight back to the Arena
  if (now - s.start >= segMs) return 'segment time';
  if (s.over && now - (s.overAt ?? now) >= OVER_MS) return 'game over';
  if (!s.over && now - (s.lastTurnAt ?? s.start) >= idleMs) return 'no new turn';
  if (s.game && s.featured && String(s.featured) !== String(s.game)) return 'another game featured';
  if (s.lostAt != null && now - s.lostAt >= 120000) return 'feed lost';
  return null;
}

// ---------- The tournament mode (web/tourney-stream.js, server/tournament_stream.py) ----------
// When the relay's stream-config.json names a tournament ({"tournament": slug}), the stream shows that
// tournament's live games (/tourney-stream?stream=1) instead of the Arena while any is being played, live
// (no delay: friends' games, public on AWBW anyway). Removing the key ends it within a minute. Battleground's
// segments, share and markets are separate and unchanged: the tournament page never beacons /stream-mode.
export const HOLD_MS = 4 * 60000;      // a game stays on screen at least this long, unless it ends
export const RESULT_HOLD_MS = 25000;   // a finished game's result card, once
// The featured game (web/featured-stream.js, server/featured.py): while stream-config.json's "feature" names one live
// AWBW game, the stream shows that instead of the Arena, for as long as it runs.
export const featuredUrl = (search) => '/featured-stream?' + carry(search, {});
export const tourneyUrl = (search) => '/tourney-stream?' + carry(search, {});
// Whether the stream should be on the tournament page: the relay's /tournament-stream.json doc.
export const tourneyLive = (doc) => !!(doc?.on && !doc.fog && (doc.games || []).some((g) => !g.over));
// The game to show now. cur: {game, since, overAt} of the one on screen (or null); shownOver: ids whose
// result was already shown (never looped as if live). Returns an AWBW id, or null (back to the Arena).
export function chooseGame(doc, cur, now, shownOver = new Set()) {
  if (!doc?.on || doc.fog) return null;
  const games = (doc.games || []).filter((g) => !shownOver.has(String(g.awbw)));
  const byId = (id) => games.find((g) => String(g.awbw) === String(id));
  const here = cur && byId(cur.game);
  if (here && here.over && (cur.overAt == null || now - cur.overAt < RESULT_HOLD_MS)) return here.awbw;   // its result, once
  const live = games.filter((g) => !g.over);
  if (here && !here.over && now - cur.since < HOLD_MS) return here.awbw;
  const f = byId(doc.featured);
  if (f && (!f.over || f.ended_ago == null || f.ended_ago * 1000 < RESULT_HOLD_MS)) return f.awbw;
  if (here && !here.over) return here.awbw;
  return live[0]?.awbw ?? null;
}
