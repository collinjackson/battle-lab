// The replay page (web/replay.html?id=RECAP_ID): a finished game's every turn on libaw's board
// (its replay viewer in game mode, in an iframe, with its own controls hidden), driven from Battle
// Lab's timeline and buttons through the viewer's window.__game, and its zoom through __replay.
// The game is the recap's "replay": the recap service's game storyboard (Arena) or the relay's own
// (Battleground, /replay.json on the relay; server/replays.py). &game=URL plays any game storyboard.
// ?awbw=GAMES_ID plays any finished AWBW game: the relay fetches it once and keeps its storyboard
// (/awbw-replay/ID.json; server/awbw_games.py), answering 202 while it fetches. A game still being
// played (or one the mirror doesn't have yet) is followed live instead: the relay's /awbw-live/ID
// websocket sends the game so far, then its turns as they grow (server/live_games.py), and the
// board takes them in place (libaw's __game.update). Never a fog game while it's played. A game
// that just ended and isn't on the mirror yet comes from the relay's own copy (the turns it kept
// following it, or loaded once from AWBW: the socket says "finished" and the page asks again).
import { matchup, roster, outcome, teamName, brainTeamNames, brainTag, replayHref, overWhy, storyOver, overResult } from './recap-text.js';
import { mountControls, initTheme, setTheme, initSound, initLook, initMenu, followArmy } from './controls.js';
import { themeURL, stepSounds } from './sound.js';
import { hydrateMaps } from './map-credit.js';
import { fetchArenaGame, withTurn, viewerParams, viewChoices } from './arena-game.js';
import { seatCard, meterHtml, statsLine, kGold, esc, portraitCache } from './seat-card.js';
import { portrait } from './co-portrait.js';
import { turnNotes, botOf } from './turn-notes.js';
import { AWBW_COUNTRY_NAMES, HIGH_CONTRAST, parseArmies, armiesFor, armiesParam } from '/libaw/web/js/art.js';

const RELAY = (window.BATTLE_LAB_RELAY || '').replace(/\/$/, '');
const q = new URLSearchParams(location.search);
let ARMIES = q.get('armies') ?? '';   // Settings' Armies (armyMenu), as libaw's &armies=
if (!q.get('id') && !q.get('game') && !q.get('arena')) document.getElementById('nav-spectate')?.setAttribute('aria-current', 'page');   // the Spectate page (?awbw= or nothing)
const $ = (id) => document.getElementById(id);
// The Load AWBW game box is the Spectate page's (/spectate, and /custom that redirects there); a
// /replay link already names its game.
if (/^\/(spectate|custom)(\.html)?$/.test(location.pathname)) document.getElementById('rload').hidden = false;
const el = (tag, props = {}, ...kids) => { const e = Object.assign(document.createElement(tag), props); e.append(...kids.filter((k) => k != null && k !== '')); return e; };
// A word Battle Lab never shows. One CO has it for a name: exactly that name is the CO and is shown.
const BARRED = new RegExp('\\bfl' + 'ak', 'i');
const CO_OK = 'Fl' + 'ak';
const coName = (c) => (c && (c === CO_OK || !BARRED.test(String(c))) ? c : null);
const fmtDay = (iso) => { try {
  if (/^\d{4}-\d\d-\d\d$/.test(iso ?? '')) return new Date(`${iso}T12:00:00Z`).toLocaleDateString([], { month: 'short', day: 'numeric', year: 'numeric', timeZone: 'UTC' });
  return iso ? new Date(iso).toLocaleString([], { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' }) : ''; } catch { return ''; } };
const sleep = (ms) => new Promise((ok) => setTimeout(ok, ms));
// libaw's tables: each CO's power stars (the meter) and each unit's cost (army value).
const STARS = {}, COST = {};
const TABLES = Promise.all([fetch('/libaw/data/cos.json').then((x) => x.json()), fetch('/libaw/data/units.json').then((x) => x.json())])
  .then(([cos, units]) => {
    for (const [n, c] of Object.entries(cos)) STARS[n] = [c.cop?.PowerStars ?? 0, c.scop?.PowerStars ?? 0];
    for (const [n, u] of Object.entries(units)) COST[n] = u.cost;
  }).catch(() => {});

const EARLY = { want: null };   // the slider before the board is ready (earlySlider)
const boardBg = () => getComputedStyle(document.documentElement).getPropertyValue('--board').trim() || '#0b0d11';

// The header's speaker and Settings, as on Battleground and the Arena (controls.js: the same
// settings, kept in this browser under the same keys). A change applies to the board at once, at
// the moment it shows.
let FRAME = null;   // the board (libaw's viewer, in game mode)
let SRC = null;     // {r, game}: what start() loaded
let onResize = () => {}, onLookRedraw = () => {}, themeT = 0;
const FX = { key: null, t: null, timers: [], index: null };   // the effects playing (fxTick)
const gw = () => FRAME?.contentWindow;
mountControls();
initTheme(() => { if (FRAME) paint(FRAME); });
const { sound, wakeSound, hearBoard } = initSound({ boardTheme: (force) => replayTheme(force) });
const LIVE_LOOK = ['art', 'anim', 'shoals', 'hp', 'camera'];   // the viewer's own controls take these in place; ghost and tip load it again
const look = initLook((k) => {
  const w = gw(), d = FRAME?.contentDocument;
  if (!w?.__game) return;
  if (LIVE_LOOK.includes(k)) {
    for (const id of LIVE_LOOK) { const c = d.getElementById(id); if (c) c[c.type === 'checkbox' ? 'checked' : 'value'] = look[id]; }
    d.getElementById(k)?.dispatchEvent(new Event('change'));   // libaw's setup(): the same place, drawn again
    onLookRedraw();
  } else reloadBoard();
});
const closeMenu = initMenu();


// Shows or hides a section by sliding it open or shut (height and fade), so content below moves
// smoothly instead of jumping. Instant with reduced motion.
function slide(node, show) {
  if (show === !node.hidden) return;
  const calm = matchMedia('(prefers-reduced-motion: reduce)').matches;
  if (show) node.hidden = false;
  if (calm) { node.hidden = !show; return; }
  // Measured as laid out (border box; the section is flow-root, so its children's margins can't
  // collapse through it), so the slide ends on its real height with no jump.
  const h = node.getBoundingClientRect().height, open = [{ height: '0px', opacity: 0, transform: 'translateY(-8px)' }, { height: `${h}px`, opacity: 1, transform: 'none' }];
  node.style.overflow = 'hidden'; node.style.boxSizing = 'border-box';
  const a = node.animate(show ? open : open.slice().reverse(), { duration: show ? 450 : 300, easing: 'cubic-bezier(.2,.7,.2,1)' });
  a.onfinish = () => { node.style.overflow = ''; node.style.boxSizing = ''; if (!show) node.hidden = true; };
}

// The controls bar takes its space as soon as a game is on its way (disabled until the board is
// ready), so the board doesn't shrink when it appears; a failed load gives the space back.
function bar(ready) {
  $('rbar').hidden = false;
  if (ready) $('r-scrub').parentElement.classList.remove('pending');
  for (const c of $('rbar').querySelectorAll('button, select, input')) c.disabled = !ready;
}
function fail(text) { $('rmsg').hidden = false; $('rmsg').textContent = text; $('rbar').hidden = true; }
function loading(text, sub) {
  bar(false);
  // Where the handle goes isn't known until the board is ready: hidden until then (then it fades in).
  if ($('r-scrub').max === '0') $('r-scrub').parentElement.classList.add('pending');
  $('rmsg').hidden = false;
  $('rmsg').replaceChildren(...[el('span', { className: 'spin', ariaHidden: 'true' }), text, sub ? el('span', { className: 'sub', textContent: sub }) : null].filter(Boolean));
}

// An AWBW game from what was typed: its id, or a link with one (game.php?games_id=, a replay zip).
export function awbwId(text) {
  const t = String(text ?? '').trim();
  if (/^\d{1,9}$/.test(t)) return String(Number(t));
  const m = t.match(/games_id=(\d{1,9})/) ?? t.match(/\/replay\/(\d{1,9})\.zip\b/) ?? t.match(/(?:^|\/)(\d{1,9})\.zip\b/) ?? t.match(/[?&](?:awbw|game|id)=(\d{1,9})\b/);
  return m ? String(Number(m[1])) : null;
}
$('r-load-form').addEventListener('submit', (e) => {
  e.preventDefault();
  const id = awbwId($('r-awbw').value);
  if (!id) { $('r-load-err').hidden = false; $('r-load-err').textContent = 'Type a game number, or paste the game’s AWBW link.'; return; }
  location.assign(`${location.pathname}?awbw=${id}`);
});
$('r-awbw').addEventListener('input', () => { $('r-load-err').hidden = true; });

// Why an AWBW game can't be shown, in words.
function why(status, body) {
  if (status === 404) return 'That game isn’t available yet: Battle Lab gets replays from the awbw.mooo.com mirror, and it doesn’t have this one. Check the number, or try again later.';
  if (status === 503) return 'Battle Lab is busy fetching other games. Try again in a minute or two.';
  if (status === 400) return 'That isn’t an AWBW game number.';
  return body?.message || 'Battle Lab couldn’t load that game. Try again later.';
}

async function awbw(id, again = false) {
  $('r-awbw').value = id;
  $('r-kind').textContent = 'AWBW';
  document.title = `AWBW game ${id} · Battle Lab`;
  $('r-links').replaceChildren(el('a', { href: `https://awbw.amarriner.com/game.php?games_id=${id}`, target: '_blank', rel: 'noopener', textContent: 'Game on AWBW ↗' }));
  loading(`Loading AWBW game ${id}…`);
  const t0 = Date.now();
  for (;;) {
    let res;
    // The browser's cache follows the relay's headers: a finished game's replay is kept (a day for the
    // mirror's copy, 5 min for the relay's own), while 202s and errors are never cached.
    try { res = await fetch(`${RELAY}/awbw-replay/${id}.json`); }
    catch { fail('Couldn’t reach Battle Lab’s server. Check your connection and try again.'); return null; }
    if (res.status === 200) {
      const text = await res.text();
      performance.mark('bl:fetched');
      // The page needs only the game's card (meta); the board's frame reads the whole game. The
      // relay puts {"game", "source", "meta"} first, so a long game isn't parsed twice here.
      let doc;
      const cut = text.indexOf(',"format":');
      try { doc = cut > 0 && text.startsWith('{"game"') ? JSON.parse(text.slice(0, cut) + '}') : JSON.parse(text); }
      catch { try { doc = JSON.parse(text); } catch { fail('Battle Lab sent a broken replay. Try again later.'); return null; } }
      performance.mark('bl:parsed');
      const m = doc.meta ?? {};
      return { ...m, kind: 'awbw', game: Number(id), players: (m.players ?? []).map((p) => ({ ...p, co: coName(p.co), tag: coName(p.tag) })),
               replay: URL.createObjectURL(new Blob([text], { type: 'application/json' })) };
    }
    const body = await res.json().catch(() => ({}));
    if ((res.status === 404 || res.status === 409) && !again) {
      // Not on the mirror: followed live if it's being played; a game that just ended is loaded
      // once and kept, and then its replay is here (the socket says "finished").
      const got = await live(id);
      return got === 'finished' ? awbw(id, true) : got;
    }
    if (res.status === 404 || res.status === 409) {
      const text = 'This game just ended. Its replay will be here once the replay mirror (awbw.mooo.com) has it, soon. Try again later.';
      fail(text); $('r-load-err').hidden = false; $('r-load-err').textContent = text;
      return null;
    }
    if (res.status !== 202) {
      fail(why(res.status, body));
      $('r-load-err').hidden = false; $('r-load-err').textContent = why(res.status, body);
      return null;
    }
    if (Date.now() - t0 > 20 * 60e3) { fail('This is taking too long. Try again later.'); return null; }
    loading(body.message || 'Fetching the game…',
      body.position > 1 ? `${body.position - 1} game${body.position === 2 ? '' : 's'} ahead of it. Battle Lab asks slowly, to be kind to AWBW.`
        : 'The first time a game is loaded it’s fetched from the awbw.mooo.com mirror, slowly on purpose. After that it’s instant.');
    await sleep(2500);
  }
}

// A game in progress, live: resolves with the game once the relay has it, 'finished' if the game
// is over and its replay is ready, or null if it can't be shown (the relay always says why);
// later turns go to the board as they come.
const LIVE = { G: null, doc: null, ended: false, ws: null };
function live(id) {
  loading('Checking whether the game is being played…', 'Games in progress are followed live from AWBW: one connection for everyone watching.');
  const base = (RELAY || location.origin).replace(/^http/, 'ws');
  return new Promise((done) => {
    let got = false, said = false, again = false;
    const stop = (text) => { if (!got && !said) { said = true; fail(text); $('r-load-err').hidden = false; $('r-load-err').textContent = text; done(null); } };
    // A relay being replaced by a newer one says 'reconnect' and closes: open a new socket, which
    // reaches the current relay (its first 'game' message brings the board up to date).
    const open = () => {
    const ws = LIVE.ws = new WebSocket(`${base}/awbw-live/${id}?history=1`);
    ws.onmessage = (e) => {
      let m; try { m = JSON.parse(e.data); } catch { return; }
      if (m.type === 'reconnect') again = true;
      else if (m.type === 'status') { if (!got) loading(m.message, 'Games in progress are followed live from AWBW: one connection for everyone watching.'); }
      else if (m.type === 'finished') { LIVE.ended = true; if (got) liveState('over', null, true); else if (!said) { said = true; done('finished'); } }
      else if (m.type === 'error' || m.type === 'not_live') { LIVE.ended = true; if (got) liveState(m.reason === 'over' ? 'over' : 'lost', m.message); else stop(m.message); }
      else if (m.type === 'over') { LIVE.ended = true; liveState('over', null, !!m.replay); }
      else if (m.type === 'game') {
        LIVE.doc = m.game;
        if (got) { liveApply(); return; }
        got = true;
        const meta = m.game.meta ?? {};
        done({ ...meta, kind: 'awbw', live: true, game: Number(id), players: (meta.players ?? []).map((p) => ({ ...p, co: coName(p.co), tag: coName(p.tag) })),
               replay: URL.createObjectURL(new Blob([JSON.stringify(m.game)], { type: 'application/json' })) });
      } else if (m.type === 'turns' && LIVE.doc) {
        LIVE.doc = { ...LIVE.doc, turns: LIVE.doc.turns.slice(0, m.from).concat(m.turns) };
        LIVE.dirty = true;
        liveApply();
      } else if (m.type === 'fill' && LIVE.doc) {   // earlier turns, into their place
        const was = LIVE.doc.turns, { gap, ...next } = was[m.at] ?? {};
        LIVE.doc = { ...LIVE.doc, turns: [...was.slice(0, m.at), ...m.turns, ...(was[m.at] ? [{ ...next, ...(m.gap ? { gap: m.gap } : {}) }] : []), ...was.slice(m.at + 1)] };
        LIVE.dirty = true;
        liveApply();
      }
    };
    ws.onclose = () => {
      if (again && !LIVE.ended) { again = false; setTimeout(open, 500 + Math.random() * 1500); return; }
      if (!got) stop('Battle Lab lost its connection to its server. Try again later.');
      else if (!LIVE.ended) liveState('lost');
    };
    };
    open();
  });
}
// The game for the board to take, once its place counts the earlier turns that just came in (a turn's
// "index" is its number in the game). While the board is moving they wait: only what's new at the end goes on.
let pastT = 0;
async function keepPlace(G, doc) {
  const was = G.game.turns;
  if (was.some((t) => t.index == null) || doc.turns.some((t) => t.index == null)) return doc;
  const have = new Set(was.map((t) => t.index)), top = Math.max(...have);
  if (!doc.turns.some((t) => t.index < top && !have.has(t.index))) return doc;
  const spot = () => JSON.stringify([G.at, G.mid, G.playing, G.pumping, G.queue.length]);
  const at = spot();
  await sleep(250);
  if (G.playing || G.pumping || G.queue.length || spot() !== at) {
    clearTimeout(pastT); pastT = setTimeout(liveApply, 1000);
    return { ...doc, turns: doc.turns.filter((t) => t.index > top || have.has(t.index)) };
  }
  const shown = was[G.at.turn], to = doc.turns.findIndex((t) => t.index === shown.index);
  if (to < 0) return doc;
  const turns = doc.turns.slice(), bare = ({ gap, ...t }) => JSON.stringify(t);
  turns[to] = shown;
  G.game.update(turns);
  G.at = { ...G.at, turn: to };
  if (bare(shown) !== bare(doc.turns[to])) return doc;
  shown.gap = doc.turns[to].gap;   // the same turn: the board stays as it is
  return { ...doc, turns };
}
// The board takes the game as it is now; a reader at the newest moment is carried along.
let applying = Promise.resolve();
function liveApply() {
  const G = LIVE.G;
  if (!G) return;
  applying = applying.then(async () => {
    const i = G.info(), shown = G.game.turns[G.at.turn], { k } = G.at;
    const doc = await keepPlace(G, LIVE.doc);
    const atEnd = i.index >= i.total - 1 && !i.playing && G.game.turns[G.at.turn] === shown && G.at.k === k;
    await G.update(doc);
    if (atEnd && G.info().index < G.game.total - 1) G.play();
  }).catch((e) => console.warn('live update', e));
}
// The badge and note: Live, the game over, or the connection lost (a snapshot).
function liveState(state, why, ready) {
  const b = $('r-live'), n = $('r-livenote');
  b.hidden = false; n.hidden = state === 'live';
  b.dataset.state = state;
  b.textContent = { live: 'Live', over: 'Game over', lost: 'Snapshot' }[state];
  if (state === 'over' && ready) n.replaceChildren('The game just ended, so Battle Lab stopped following it. Its whole replay is saved: ', el('a', { href: location.href, textContent: 'reload to watch it from the start' }), '.');
  else if (state === 'over') n.textContent = why || 'The game just ended, so Battle Lab stopped following it. Its full replay will be here once the awbw.mooo.com mirror has it.';
  if (state === 'lost') { n.replaceChildren(`${why ? `${why} ` : 'The live connection was lost. '}This is a snapshot: `, el('a', { href: location.href, textContent: 'reload for the latest' }), '.'); }
}

// ?arena=live: the Arena's game being played, every turn so far (the relay's /exhibition-game.json),
// then followed on the relay's socket as the Arena page follows it: each board takes its turn's place.
async function arena() {
  $('r-kind').textContent = '🤖 Arena';
  loading('Loading the Arena game…');
  let doc;
  try { doc = await fetchArenaGame(RELAY); }
  catch { fail('Couldn’t reach Battle Lab’s server. Check your connection and try again.'); return null; }
  if (!doc?.turns?.length) { fail('No Arena game is being played right now: the next one starts soon, on the Arena page.'); return null; }
  LIVE.doc = doc;
  const m = doc.meta ?? {};
  if (!m.over) arenaFollow(m.game);
  // A map playtest's game on the stream (the relay's exhibition.playtest on its boards): labeled so.
  const tag = doc.turns.findLast((t) => t?.exhibition?.playtest)?.exhibition?.playtest ?? null;
  if (tag) $('r-kind').textContent = 'Playtest';
  return { ...m, kind: 'arena', live: !m.over, days: m.day, players: (m.players ?? []).map((p) => ({ ...p, co: coName(p.co) })),
           ...(tag ? { playtest: tag.id, ...(tag.map_credit ? { map_credit: tag.map_credit } : {}) } : {}),
           replay: URL.createObjectURL(new Blob([JSON.stringify(doc)], { type: 'application/json' })) };
}
function arenaFollow(game) {
  const url = (RELAY || location.origin).replace(/^http/, 'ws') + '/ws';
  const take = (b) => {
    if (!b || b.none || !Array.isArray(b.steps)) return;
    if (String(b.game) !== String(game)) {
      if (Number(b.game) > Number(game)) { LIVE.ended = true; LIVE.ws?.close(); liveState('over', 'This game is over, and the Arena has moved on to the next one: reload for it, or watch it on the Arena page.'); }
      return;
    }
    const doc = withTurn(LIVE.doc, b);
    if (!doc) return;
    LIVE.doc = doc; LIVE.dirty = true;
    liveApply();
    if (b.over) { LIVE.ended = true; LIVE.ws?.close(); liveState('over', 'The game is over: every turn is here.'); }
  };
  // After a dropped connection, the turns missed meanwhile come from the relay's copy.
  const resync = () => fetchArenaGame(RELAY).then((d) => {
    if (String(d?.meta?.game) !== String(game)) return take(d?.turns?.at(-1));
    LIVE.doc = { ...LIVE.doc, turns: d.turns }; LIVE.dirty = true; liveApply();
    if (d.meta.over) { LIVE.ended = true; LIVE.ws?.close(); liveState('over', 'The game is over: every turn is here.'); }
  }).catch(() => {});
  let tries = 0;
  const connect = () => {
    const ws = LIVE.ws = new WebSocket(url);
    ws.onopen = () => { if (tries) resync(); tries = 0; };
    ws.onmessage = (e) => { let d; try { d = JSON.parse(e.data); } catch { return; } if (d.type === 'exhibition') take(d.board); };
    ws.onclose = () => { if (LIVE.ended) return; tries++; setTimeout(() => { if (!LIVE.ended) connect(); }, Math.min(30000, 2000 * tries)); };
  };
  connect();
}

// A live game storyboard (&game=URL with meta.live): asked for again every POLL_MS while the page is
// open and visible, until it says it's over.
const POLL_MS = 10000;
function pollGame(url) {
  const tick = async () => {
    if (LIVE.ended) return;
    if (!document.hidden) {
      try {
        const x = await fetch(url, { cache: 'no-store' });
        if (x.status === 410) { LIVE.ended = true; liveState('over', 'This game was canceled.'); return; }   // its playtest was
        if (x.status === 404) { LIVE.ended = true; liveState('over', 'This game can’t be watched any more.'); return; }
        if (!x.ok) throw new Error(x.status);
        const d = await x.json();
        if ((d.turns?.length ?? 0) >= (LIVE.doc?.turns?.length ?? 0)) { LIVE.doc = d; LIVE.dirty = true; liveApply(); }
        if (d.meta?.day && SRC) { SRC.r.days = d.meta.day; }
        if (!d.meta?.live) { LIVE.ended = true; liveState('over', 'The game is over: every turn is here.'); return; }
      } catch {}
    }
    setTimeout(tick, POLL_MS);
  };
  setTimeout(tick, POLL_MS);
}

async function recap() {
  const id = q.get('id');
  if (!id) {
    if (!q.get('game')) return null;
    const r = { id: null, kind: q.get('kind') || 'arena', replay: q.get('game'), players: [] };
    // A season game's storyboard names its seats and map in its meta (libaw-arena docs/seasons.md).
    try {
      const here = /^local:([0-9a-f]{10}\/\d+)$/.exec(r.replay)?.[1];   // a playtest's game played in this browser, and kept only there
      const local = here && await import('/local-playtest.js'), url = here ? r.replay : new URL(r.replay, location.href).href;
      const doc = here ? await local.gameOf(here) : await fetch(url, { cache: 'no-store' }).then((x) => x.json());
      if (here) { if (!doc) return null; r.replay = URL.createObjectURL(new Blob([JSON.stringify(doc)], { type: 'application/json' })); r.local = true; }
      const m = doc.meta;
      if (m) Object.assign(r, { players: (m.players ?? []).map((p) => ({ name: p.name, co: p.co, team: p.team ?? String(p.id ?? '') })), map: m.map, days: m.day, playtest: m.playtest ?? null });
      // A playtest's seats are named by country (as on its report), the bot in small text.
      // A finished storyboard (a playtest's, say) carries its result in its last turn's "over".
      const over = storyOver(doc);
      if (over) r.over = over;
      if (m?.playtest) await (here ? local.load(here.split('/')[0]).then(local.shown) : fetch(`${RELAY}/playtest/api/p/${encodeURIComponent(m.playtest)}.json`).then((x) => x.json()))
        .then((pt) => {
          (pt.map?.armies ?? []).forEach((a, k) => { if (a?.country) COUNTRY.set(k + 1, a.country); });
          if (pt.map?.credit?.text) r.map_credit = pt.map.credit;   // a generated map: who made it
          // How the game ended, as the report says it ("HQ captured"): the storyboard's message only names the winner.
          const sl = (pt.slots ?? []).find((x) => x.n === m.playtest_game);
          if (sl?.reason) r.reason = sl.reason;
        }).catch(() => {});
      // A game still being played (a map playtest's, "live": true): the board follows it as it grows.
      if (m?.live) {
        LIVE.doc = doc; r.live = true;
        r.replay = URL.createObjectURL(new Blob([JSON.stringify(doc)], { type: 'application/json' }));
        pollGame(url);
      }
    } catch {}
    return r;
  }
  const doc = await fetch(`${RELAY}/recaps.json`, { cache: 'no-store' }).then((r) => r.json());
  return (doc.recaps ?? []).find((r) => r.id === id) ?? null;
}

// The game's card: where it's from, the map, its size and day, and links to its Short and its AWBW
// page. The players are their own cards (seats), drawn at each moment shown.
let RESULT = null;
const COUNTRY = new Map();   // a playtest's player id -> country ("Orange Star")
// A playtest's seat by its bot: the card's color is its army already. The army's name too only where one bot plays several seats.
function seatName(p, all) {
  const plain = (x) => String(x.name ?? '').replace(/ \([AB]?\d*\)$/, ''), country = COUNTRY.get(all.indexOf(p) + 1), bot = plain(p);
  return !country ? p.name : !bot ? country : all.filter((o) => plain(o) === bot).length > 1 ? `${bot} (${country})` : bot;
}
const BRAIN = new Map();   // player name -> brain (Arena bots), shown on their card
function card(r) {
  const arena = r.kind === 'arena', aw = r.kind === 'awbw', league = /^\/league\//.test(r.replay ?? '');
  ((league && $('nav-league')) || $(aw ? 'nav-spectate' : arena ? 'nav-arena' : 'nav-bg')).setAttribute('aria-current', 'page');
  $('r-kind').textContent = aw ? `AWBW${r.fog ? ' · fog of war' : ''}` : r.local ? 'Playtest in this browser' : r.playtest ? 'Playtest' : league ? 'League' : arena ? '🤖 Arena' : 'Battleground';
  const title = r.players?.length ? matchup(r) : arena ? 'Arena game' : `AWBW game ${r.game}`;
  document.title = `${title} · Battle Lab`;
  // The result is shown only once the board reaches the game's end (no spoiler for a caster).
  RESULT = r.result ? { text: outcome(r), title: r.result + (r.reason ? ` (${r.reason})` : ''),
    // The winners by name ("Fixbot wins.", "A and B win."): at the end the panel names them, not the seat that moved last.
    names: /draw/i.test(r.result) ? [] : r.result.replace(/\s*\(.*$/s, '').replace(/\s+(wins?|won)\.?$/i, '').split(/,\s*|\s+and\s+|\s*&\s*/).map((x) => x.trim()).filter(Boolean) } : null;
  // A storyboard's own result (the last turn's "over": player ids): the winners by id.
  if (!RESULT && r.over) RESULT = overResult(r.over, (id) => { const p = r.players?.find((x) => String(x.id ?? x.team) === id); return p ? seatName(p, r.players) : COUNTRY.get(Number(id)); });
  $('r-result').textContent = ''; $('r-result').hidden = true;
  for (const p of r.players ?? []) if (p.brain) BRAIN.set(p.name, p.brain);
  meta(r);
  const links = [];
  if (r.url) links.push(el('a', { href: r.url, target: '_blank', rel: 'noopener', textContent: 'Recap Short ↗' }));
  if (!arena && r.game) links.push(el('a', { href: r.link ?? `https://awbw.amarriner.com/game.php?games_id=${r.game}`, target: '_blank', rel: 'noopener', textContent: 'Game on AWBW ↗', title: aw && r.title ? r.title : '' }));
  const put = () => $('r-links').replaceChildren(...links.flatMap((a, i) => (i ? [' · ', a] : [a])));
  put();
  if (aw && r.game) lawBook(r.game).then((has) => { if (has) { links.push(el('a', { href: `/laws/${r.game}`, textContent: 'Law book', title: 'The laws the bots in this game vote on' })); put(); } });
}
// Whether the game's bots keep a law book (web/laws.html): asked once a game.
const LAWS = {};
const lawBook = (g) => (LAWS[g] ??= fetch(`${RELAY}/exhibition-council.json?game=${encodeURIComponent(g)}&brief=1`).then((x) => (x.ok ? x.json() : null)).then((d) => !!d && !d.none, () => false));
const mapSpan = (name, credit, id) => {
  const s = document.createElement('span'); s.dataset.map = name; s.textContent = name;
  if (id) s.dataset.mapId = id;
  if (credit?.text && credit.url) s.dataset.credit = JSON.stringify(credit);   // a generated map (map-credit.js)
  return s;
};
// The game's line: map (linked to AWBW when it's an AWBW map) · size · Day N of M · when it ended.
// DAY: {now, last} once the board is ready; before that, the game's length.
let size = '', DAY = null, metaKey = '';
function meta(r) {
  const day = DAY ? (DAY.last > DAY.now ? `Day ${DAY.now} of ${DAY.last}` : `Day ${DAY.now}`) : r.days ? (r.live ? `Day ${r.days}` : `${r.days} day${r.days === 1 ? '' : 's'}`) : '';
  const rest = [size, day].filter(Boolean).join(' · '), when = fmtDay(r.finished);
  const key = `${r.map}|${rest}|${when}`;
  if (key === metaKey) return;
  metaKey = key;
  const line = $('r-meta');
  // The map's name stays one node (its AWBW link comes once: hydrateMaps), the rest is text after it.
  let ms = line.querySelector('[data-map]');
  if (!r.map) ms = null;
  else if (!ms || ms.dataset.map !== r.map) ms = mapSpan(r.map, r.map_credit, r.maps_id);
  const tail = el('span', { className: 'rest', textContent: (ms && rest ? ' · ' : '') + rest });
  line.replaceChildren(...[ms, tail, when ? el('span', { className: 'when', textContent: `${ms || rest ? ' · ' : ''}${when}` }) : null].filter(Boolean));
  hydrateMaps(RELAY, line);
}

if (q.has('awbw')) {
  const id = awbwId(q.get('awbw'));
  const R = id ? await awbw(id) : null;
  if (!id) fail('That isn’t an AWBW game number.');
  else if (R) start(R);
} else if (q.get('arena')) {
  const R = await arena();
  if (R) start(R);
} else if (!q.get('id') && !q.get('game')) {
  landing();
} else {
  const R = await recap().catch(() => null);
  if (!R) fail(q.get('game')?.startsWith('local:') ? 'This game isn’t kept in this browser. Games played in a browser open only there.' : q.get('id') ? 'That game isn’t in the recaps list (it may be too old).' : 'Open a game from Recaps (Replay ↗), or load any finished AWBW game by its number.');
  else if (!R.replay) { card(R); fail('This game has no replay: the relay didn’t keep its turns.'); }
  else start(R);
}

// No game asked for (the Spectate page on its own): no board, a big box to paste a game into and
// every recap below it, newest first. No results shown: the list stays spoiler-free.
function landing() {
  $('stage').closest('main').classList.add('nogame');
  $('landing').hidden = false;
  document.title = 'Watch AWBW games live · Battle Lab';
  const input = $('l-awbw'), err = $('l-err');
  const go = (text, quiet) => {
    const id = awbwId(text);
    if (id) { location.assign(`${location.pathname}?awbw=${id}`); return true; }
    if (!quiet) { err.hidden = false; err.textContent = 'That isn’t an AWBW game. Paste its number, or its link from AWBW or awbw.mooo.com.'; }
    return false;
  };
  $('l-form').addEventListener('submit', (e) => { e.preventDefault(); go(input.value); });
  input.addEventListener('paste', (e) => { const t = e.clipboardData?.getData('text'); if (t && go(t, true)) e.preventDefault(); });
  input.addEventListener('input', () => { err.hidden = true; });
  if (matchMedia('(hover: hover) and (pointer: fine)').matches) input.focus();   // desktop only: no keyboard popping up on a phone

  const PAGE = 20;
  let all = [], kind = '', shown = PAGE;
  const segs = [...$('landing').querySelectorAll('.seg button')];
  for (const b of segs) b.onclick = () => { kind = b.dataset.k; shown = PAGE; for (const x of segs) x.setAttribute('aria-pressed', String(x === b)); render(); };
  $('l-more').onclick = () => { shown += PAGE; render(); };
  // The map as the game started (day 1, so no spoilers): a box of colored tiles, as AWBW's own game
  // lists show a map, drawn by the relay as a small PNG (server/previews.py) for the games whose
  // replay it keeps, and for Arena games from their game file. An <img> matched a canvas and beat SVG or tiles per preview (tools/preview_bench.mjs).
  function mapPreview(r) {
    const rid = /^\/replay\.json\?id=(battleground-\d+)$/.exec(r.replay ?? '')?.[1]
      ?? (r.kind === 'arena' && /^arena-\d+$/.test(r.id ?? '') ? r.id : null);   // Arena: from its game file
    if (!rid) return el('span', { className: 'map none', ariaHidden: 'true' });
    const im = el('img', { className: 'map', src: `${RELAY}/recap-preview/${rid}.png`, loading: 'lazy', decoding: 'async', width: 64, height: 64,
      alt: `Map${r.map ? ` of ${r.map}` : ''} at the start of the game` });
    im.onerror = () => im.replaceWith(el('span', { className: 'map none', ariaHidden: 'true' }));
    return im;
  }
  function row(r) {
    const arena = r.kind === 'arena', title = matchup(r) || (arena ? 'Arena game' : `AWBW game ${r.game}`);
    const href = r.replay ? replayHref(r) : null;
    const links = [];
    if (href) links.push(el('a', { className: 'play', href, textContent: 'Replay', title: 'Every turn of the game: scrub to any moment' }));
    if (r.url) links.push(el('a', { href: r.url, target: '_blank', rel: 'noopener', textContent: 'Short ↗', title: 'The recap Short' }));
    return el('li', { className: 'pv' },
      mapPreview(r),
      el('span', { className: 'k', textContent: r.playtest ? 'Playtest' : arena ? '🤖 Arena' : 'Battleground' }),
      el('div', { className: 'who' },
        el('b', { title: roster(r) }, href ? el('a', { className: 'm', href, textContent: title }) : title),
        el('small', {}, ...(r.map ? [mapSpan(r.map, r.map_credit), ' · '] : []),
          [r.days ? `${r.days} day${r.days === 1 ? '' : 's'}` : '', fmtDay(r.finished)].filter(Boolean).join(' · '))),
      el('div', { className: 'go' }, ...links));
  }
  function render(msg) {
    const rows = all.filter((r) => !kind || r.kind === kind);
    $('l-list').replaceChildren(...rows.slice(0, shown).map(row));
    hydrateMaps(RELAY, $('l-list'));
    $('l-list').hidden = !rows.length;
    $('l-empty').hidden = !!rows.length;
    $('l-empty').textContent = msg || 'No recaps yet: the first comes when the next game ends.';
    $('l-more').hidden = rows.length <= shown;
    $('l-more').textContent = `Load more (${rows.length - shown} left)`;
  }
  // Live now: the stream game (humans), the Arena game (bots), then AWBW's own current standard and
  // high-funds games (the relay asks AWBW only while someone is looking: server/lobby.py). Never fog.
  const LIVE_SHOWN = 6;
  let liveAll = [], liveMore = false;
  function liveCard(g) {
    const arena = g.kind === 'arena', bg = g.kind === 'battleground';
    const r = { players: g.players ?? [], kind: g.kind };
    const names = r.players.map((p) => p.name);
    // The matchup names each player's CO; an Arena team game names its bots here instead.
    const pairs = !arena ? '' : names.length > 6 ? `${names.slice(0, 6).join(', ')} +${names.length - 6} more` : names.join(', ');
    const label = bg ? 'Battleground · on stream' : arena ? '🤖 Arena · bots' : [g.type, g.league].filter(Boolean).join(' · ');
    return el('a', { className: `lcard${bg ? ' bg' : ''}`, href: g.href, title: roster(r) },
      el('span', { className: 'k', textContent: label }),
      el('b', { textContent: matchup(r) || (arena ? 'Arena game' : `AWBW game ${g.game}`) }),
      pairs ? el('span', { className: 'cos', textContent: pairs }) : null,
      el('small', { textContent: [g.map, g.size, g.day ? `Day ${g.day}` : ''].filter(Boolean).join(' · ') }),
      el('span', { className: 'cta', textContent: arena ? 'Watch on the Arena page →' : 'Watch live →' }));
  }
  function liveRender() {
    const top = liveAll.filter((g) => g.kind !== 'awbw'), rest = liveAll.filter((g) => g.kind === 'awbw');
    const shown = liveMore ? rest : rest.slice(0, LIVE_SHOWN);
    $('l-cards').replaceChildren(...[...top, ...shown].map(liveCard));
    slide($('l-live'), !!liveAll.length);
    $('l-live-more').hidden = liveMore || rest.length <= LIVE_SHOWN;
    $('l-live-more').textContent = `Show ${rest.length - LIVE_SHOWN} more`;
  }
  $('l-live-more').onclick = () => { liveMore = true; liveRender(); };
  const liveNow = () => fetch(`${RELAY}/live-suggestions.json`, { cache: 'no-store' }).then((r) => r.json())
    .then((d) => { liveAll = d.games ?? []; liveRender(); })
    .catch(() => {});
  liveNow();
  setInterval(() => { if (!document.hidden) liveNow(); }, 90000);   // the relay refreshes AWBW's list at most every 3 min, for everyone

  fetch(`${RELAY}/recaps.json`, { cache: 'no-store' }).then((r) => r.json())
    .then((doc) => { all = (doc.recaps ?? []).slice().sort((a, b) => String(b.finished ?? '').localeCompare(String(a.finished ?? ''))); render(); })
    .catch(() => render('Couldn’t reach Battle Lab’s server for the recaps. Try again later.'));
}

// The viewer's address: the game, the board's settings, and where to open (at: {turn, k, view, speed}).
function boardSrc(at) {
  const { r, game } = SRC;
  const p = viewerParams(look, game, boardBg());
  // A finished game's All view: a cloud over what the player to move can't see in a fog game, every
  // unit still drawn (libaw's &cloud=1; nothing in a game without fog or in a player's view). Not
  // while a game is played: its All view isn't offered then.
  if (!r.live) p.set('cloud', '1');
  if (ARMIES) p.set('armies', ARMIES);   // Settings' Armies (armyMenu)
  if (at) {
    p.set('turn', String(at.turn + 1)); p.set('step', String(at.k));
    if (at.view) p.set('view', at.view);
    if (at.speed && at.speed !== 1) p.set('speed', String(at.speed));
  } else {
    for (const k of ['turn', 'step', 'view']) if (q.get(k)) p.set(k, q.get(k));
    // A live game opens at its newest moment, and a finished one opened by its address at its end, as on AWBW: who links to it says who won. Spectate's lists
    // don't, so their games open at the start.
    if ((r.live || q.get('game') && !q.get('id')) && !q.get('turn')) { p.set('turn', '99999'); p.set('step', '99999'); }
  }
  return `/libaw/web/replay.html?${p}`;
}
// Waits for the viewer to be ready, then drives it (again after a reload).
function whenReady(f, r) {
  const t0 = Date.now();
  let early = false;
  EARLY.want = null;
  const wait = setInterval(() => {
    const w = f.contentWindow;
    try { if (!early && w?.__gameInfo && !w.__replay?.ready) { early = true; earlySlider(w.__gameInfo); } } catch {}
    // The loading message goes once the first board is painted (libaw marks libaw:first-paint): the units
    // and sprites still arriving show that it's loading, and the text over terrain is hard to read.
    try { if (!$('rmsg').hidden && w?.performance?.getEntriesByName('libaw:first-paint').length) $('rmsg').hidden = true; } catch {}
    if (w?.__game?.info && w.__replay?.ready) { clearInterval(wait); hook(f, w, r); }
    else if (Date.now() - t0 > 30000) { clearInterval(wait); fail(f.contentDocument?.getElementById('meta')?.textContent || 'The game didn’t load.'); }
  }, 100);
}
// A setting the viewer only reads as it loads (Ghost Input, Terrain info): load it again at the
// same moment (turn, action, view, speed).
function reloadBoard() {
  const G = gw()?.__game;
  if (!G || !SRC) return;
  const at = { ...G.at, view: G.viewer?.pid == null ? null : G.viewer.id, speed: G.speed };
  if (SRC.r.live) LIVE.dirty = true;   // the turns that came in since it opened go back on
  stopFx();
  FRAME.src = boardSrc(at);
  whenReady(FRAME, SRC.r);
}

function start(r) {
  card(r);
  bar(false);
  SRC = { r, game: new URL(r.replay.startsWith('/') ? RELAY + r.replay : r.replay, location.href).href };
  if (r.live) liveState('live');
  const f = FRAME = el('iframe', { title: 'The game', src: boardSrc(null) });
  f.style.cssText = 'position:absolute;inset:0;width:100%;height:100%;border:0';
  hearBoard(f);
  $('rview').prepend(f);
  f.addEventListener('load', () => {
    const d = f.contentDocument;
    if (!d) return;
    // Taps on the board close the page's menus; keys pressed there still drive the page.
    d.addEventListener('keydown', (e) => keys(e, f.contentWindow));
    d.addEventListener('pointerdown', closeMenu);
    d.addEventListener('pointerdown', wakeSound, { once: true });
  });
  whenReady(f, r);
  addEventListener('keydown', (e) => keys(e, f.contentWindow));
  addEventListener('resize', () => onResize());
  matchMedia('(prefers-color-scheme: dark)').addEventListener('change', () => paint(f));
  // The theme changed on another Battle Lab page (their Settings): this page and libaw's viewer follow.
  addEventListener('storage', (e) => {
    if (e.key !== 'battle-lab-theme') return;
    setTheme(e.newValue || 'auto');
  });
  requestAnimationFrame(fxTick);
}

// Sound, as on the live board: the CO's theme (their power theme once a power is on) for the turn
// shown, and each action's effects as it plays (Play or a single step; never while scrubbing).
function replayTheme(force = false) {
  const G = gw()?.__game;
  if (!G?.info) return;
  const i = G.info(), p = i.players.find((x) => x.now);
  if (p) followArmy(G.game.turns[i.turn]?.countries?.[p.id]);   // Theme: Auto (army to move)
  if (!p?.co) return;
  const pw = G.game.stateAt({ turn: i.turn, k: i.k })?.players?.find((x) => String(x.id) === String(i.player))?.power;
  sound.playTheme(themeURL(p.co, pw === 'S' ? 'scop' : pw === 'Y' ? 'cop' : null, sound.game), force);
}
function stopFx() { FX.timers.forEach(clearTimeout); FX.timers = []; FX.t = null; sound.stopAll(); }
// Each frame while an action plays (G.mid: where on the turn's timeline): the steps whose main
// segment starts between the last frame and this one sound, timed to the playback speed.
function fxTick() {
  requestAnimationFrame(fxTick);
  const G = gw()?.__game, RP = gw()?.__replay;
  const t = G?.mid?.t;
  if (!sound.enabled || !RP?.ready || t == null) { FX.t = null; return; }
  const key = `${G.at.turn}`;
  let from = FX.t;
  if (from == null || FX.key !== key || t < from || t - from > 1) {   // an action starts: from the segment it's in
    const seg = RP.segments.find((g) => g.t0 <= t && t < g.t1);
    from = seg ? seg.t0 - 1e-6 : t;
  }
  FX.key = key;
  const speed = G.rate || G.speed || 1;   // the rate it plays at now: a queue of fast clicks plays faster
  for (const seg of RP.segments) {
    if (seg.t0 <= from || seg.t0 > t) continue;
    const st = RP.steps[seg.step];
    if (!st || seg.phase !== st.type) continue;
    if (st.type === 'power') { sound.playTheme(themeURL(st.co, st.super ? 'scop' : 'cop', sound.game)); continue; }
    const kind = st.type === 'move' ? RP.stateBefore(seg.step)?.units?.[st.unit_id]?.kind : null;
    for (const fx of stepSounds(st, { kind, seconds: (seg.t1 - seg.t0) / speed }))
      FX.timers.push(setTimeout(() => sound.play(fx.name, fx.stop), (fx.at * 1000) / speed));
  }
  if (FX.timers.length > 64) FX.timers = FX.timers.slice(-32);
  FX.t = t;
}
// The board moved: a jump (scrubbed, back, to a turn) cuts the sounds still going; the theme
// follows whose turn it is (after a moment, so a fast scrub doesn't start every theme on the way).
function heardMove(G) {
  const i = G.info();
  if (FX.index != null && !G.playing && !G.mid && i.index !== FX.index + 1 && i.index !== FX.index) stopFx();
  FX.index = i.index;
  clearTimeout(themeT);
  themeT = setTimeout(() => replayTheme(), G.playing ? 0 : 250);
}

// The board's frame on the page's board colour (viewerParams sets it as the viewer loads; a theme
// change sends the new one).
function paint(f) {
  f.contentWindow?.postMessage({ type: 'libaw-bg', bg: boardBg() }, '*');
}

// The timeline (turns: the viewer's G.timeline(), total: its G.game.total): a segment per turn in
// its player's colour, as long as its actions; days marked; the slider's range.
function drawTimeline(turns, totalActions) {
  const total = turns.reduce((a, t) => a + t.size, 0);
  let at = 0, day = null, lastF = -1, n = 0;
  const gap = 26 / Math.max(200, $('r-days').clientWidth || 600);
  const segs = [], labels = [];
  turns.forEach((t, i) => {
    const d = el('div', { title: `Day ${t.day}: ${t.name}${t.gap ? ` (${t.gap} turn${t.gap === 1 ? '' : 's'} missing before it)` : ''}` });
    d.style.flex = `${t.size} 1 0`; d.style.background = t.colour;
    if (t.gap) d.classList.add('gap');
    if (t.day !== day) {
      if (i) d.classList.add('day');
      day = t.day;
      const fr = at / total;
      if (!((i && fr - lastF < (n === 1 ? gap * 2.2 : gap)) || (i && fr > 1 - gap / 2))) {
        lastF = fr; n++;
        const e = el('span', { textContent: i ? t.day : `Day ${t.day}` });
        e.style.left = `${Math.max(1.5, fr * 100)}%`;
        if (!i) e.style.transform = 'none';
        labels.push(e);
      }
    }
    at += t.size;
    segs.push(d);
  });
  $('r-turns').replaceChildren(...segs);
  $('r-days').replaceChildren(...labels);
  $('r-scrub').max = String(totalActions - 1);
}

// The slider before the board is ready: the viewer's __gameInfo (the game processed, before its
// sprites and engine load) draws the timeline and places the handle where it'll be; a drag meanwhile
// is kept (EARLY.want) and gone to once the board is ready.
function earlySlider(gi) {
  drawTimeline(gi.timeline(), gi.total);
  // The turn the handle is in: each turn's place on the slider is its actions and its start.
  let turn = 0;
  for (let at = 0, sizes = gi.timeline().map((t) => t.size); turn < sizes.length - 1 && at + sizes[turn] <= gi.index; turn++) at += sizes[turn];
  [...$('r-turns').children].forEach((d, k) => d.classList.toggle('on', k === turn));
  $('r-scrub').value = String(gi.index);
  $('r-scrub').disabled = false;
  $('r-scrub').oninput = () => { EARLY.want = Number($('r-scrub').value); };
  $('r-scrub').parentElement.classList.remove('pending');
}

// Armies (Settings > Board, on this page): a player drawn as another army, for contrast (libaw's
// &armies=, both tilesets; the cards and timeline follow). Kept in this page's address, so a link
// shares it; High contrast gives a 1v1 Orange Star against Blue Moon.
function armyMenu(G, w) {
  const players = G.game.turns[0]?.start?.players ?? [];
  let box = $('s-armies');
  if (!box) {
    box = el('div', { id: 's-armies', className: 'armies-set' });
    $('s-render')?.closest('.row')?.after(box);
  }
  const names = Object.fromEntries((G.info().players ?? []).map((p) => [p.id, p.name]));
  const over = armiesFor(players, parseArmies(ARMIES));
  const set = (text) => {
    ARMIES = text;
    const u = new URL(location.href);
    if (ARMIES) u.searchParams.set('armies', ARMIES); else u.searchParams.delete('armies');
    history.replaceState(null, '', u);
    const RP = gw()?.__replay;
    if (RP?.setArmies) { RP.setArmies(ARMIES); onLookRedraw(); } else reloadBoard();
    armyMenu(gw()?.__game ?? G, gw() ?? w);
  };
  const rows = players.map((p) => {
    const sel = el('select', { title: `${names[p.id] ?? p.id}'s army` },
      el('option', { value: '', textContent: "Game's own" }), ...Object.entries(AWBW_COUNTRY_NAMES).map(([k, n]) => el('option', { value: k, textContent: n })));
    sel.value = over[p.id] ?? '';
    sel.onchange = () => { const o = { ...over }; if (sel.value) o[p.id] = sel.value; else delete o[p.id]; set(armiesParam(players, o)); };
    return el('label', { className: 'row' }, String(names[p.id] ?? p.id), sel);
  });
  const two = players.length === 2;
  const contrast = two ? el('button', { type: 'button', className: 'chipbtn', id: 's-contrast', textContent: 'High contrast',
    title: `${AWBW_COUNTRY_NAMES[HIGH_CONTRAST[0]]} against ${AWBW_COUNTRY_NAMES[HIGH_CONTRAST[1]]}` }) : null;
  if (contrast) contrast.onclick = () => set(HIGH_CONTRAST.join(','));
  const reset = Object.keys(over).length ? el('button', { type: 'button', className: 'chipbtn', textContent: "Game's own" }) : null;
  if (reset) reset.onclick = () => set('');
  box.replaceChildren(el('div', { className: 'row' }, el('span', { textContent: 'Armies' }), el('span', {}, contrast, reset ? ' ' : '', reset)), ...rows);
}

function hook(f, w, r) {
  const G = w.__game, RP = w.__replay;
  armyMenu(G, w);
  $('rmsg').hidden = true;
  if (r.live) { LIVE.G = G; if (LIVE.dirty) liveApply(); }
  bar(true);
  $('r-seats').hidden = $('r-keys').hidden = $('zoom').hidden = false;
  // On a phone the board's frame takes the board's own shape (libaw sets it on its SVG).
  const svg = f.contentDocument.getElementById('board');
  const shape = () => { const ar = svg?.style.aspectRatio; if (ar) $('stage').style.setProperty('--board-ar', ar); };
  shape();
  if (svg) new MutationObserver(shape).observe(svg, { attributes: true, attributeFilter: ['style'] });
  const s0 = G.game.turns[0]?.start;
  if (s0) { size = `${s0.width}×${s0.height}`; meta(r); }

  // Whose view (viewChoices): a fog game being played offers only each player's; a finished one
  // also All units, the default with no &view=.
  const views = viewChoices(G.viewers, { fog: !!G.info().fog, arena: r.kind === 'arena', live: !!r.live });
  $('r-view').replaceChildren(...views.map((v) => el('option', { value: v.id, textContent: v.label })));
  $('r-view').value = views.some((v) => v.id === G.viewer.id) ? G.viewer.id : views[0]?.id;
  if ($('r-view').value !== G.viewer.id) G.setView($('r-view').value);
  $('r-view').onchange = () => G.setView($('r-view').value);
  // A live AWBW game is only ever the spectator's view (AWBW sends nothing more), so no choice to offer.
  $('r-view').closest('label').hidden = views.length < 2 || (!!r.live && r.kind !== 'arena');
  $('r-speed').value = String(G.speed);
  $('r-speed').onchange = () => { const s = f.contentDocument.getElementById('g-speed'); s.value = $('r-speed').value; s.dispatchEvent(new Event('change')); };

  // The timeline: a segment per turn in its player's colour, as long as its actions; days marked.
  let built = '';
  function timeline() {
    const key = `${$('r-days').clientWidth}|${G.game.total}|${G.game.turns.length}|${G.game.turns.reduce((n, t) => n + (t.cut ? 1 : 0) + (t.swaps?.length ?? 0), 0)}|${hidden()}`;
    if (built === key) return;
    built = key;
    drawTimeline(G.timeline(), G.game.total);
    if (r.playtest) drawNotes();
  }

  // A playtest's turns that ended early, moves that were replaced, and turns that did nearly nothing (turn-notes.js):
  // marked on the timeline, the early ones listed on the card, and each said at its moment (k: the turn's actions by then).
  const hidden = () => !!r.live && !LIVE.ended && !!G.info().fog;
  const notesOf = (turn) => {
    const t = G.game.turns[turn], size = t ? G.game.size(turn) : 0;
    const place = (at) => { let k = 0; while (at != null && k < size && G.game.stepIndex(turn, k) < at) k++; return at == null ? size : k; };
    return t && r.playtest ? turnNotes(t, botOf(t.names?.[t.player] ?? `Player ${t.player}`), hidden()).map((n) => ({ ...n, k: place(n.at) })) : [];
  };
  const show = (turn, k) => () => { G.go({ turn, k }); setTimeout(ui, 0); };
  function drawNotes() {
    const line = G.timeline(), total = line.reduce((a, t) => a + t.size, 0), marks = [], cuts = [];
    let at = 0;
    line.forEach((t, turn) => {
      for (const n of notesOf(turn)) {
        if (!n.loud) continue;
        const text = `Day ${t.day}, ${t.name}: ${n.text}`, b = el('button', { type: 'button', className: n.kind, title: text, ariaLabel: text, onclick: show(turn, n.k) });
        b.style.left = `${((at + (n.k >= G.game.size(turn) ? t.size : n.k)) / total) * 100}%`;
        marks.push(b);
        if (n.kind === 'cut') cuts.push(el('button', { type: 'button', textContent: `day ${t.day}`, title: text, onclick: show(turn, n.k) }));
      }
      at += t.size;
    });
    $('r-marks').replaceChildren(...marks);
    $('r-cuts').hidden = !cuts.length;
    $('r-cuts').replaceChildren(`${cuts.length} turn${cuts.length === 1 ? '' : 's'} ended early: `, ...cuts.flatMap((b, k) => [k ? ', ' : '', b]));
  }
  // Loud notes go under the board, and stay a few seconds more when playback goes on; a quiet one goes on the card.
  let held = null;
  function showNote(i) {
    const here = notesOf(i.turn).filter((n) => n.k === i.k), loud = here.filter((n) => n.loud), quiet = here.find((n) => !n.loud), box = $('r-note');
    $('r-turnnote').hidden = !quiet;
    $('r-turnnote').textContent = quiet?.text ?? '';
    if (loud.length) {
      if (held?.index !== i.index) { held = { index: i.index, turn: i.turn, until: Date.now() + 4000 }; setTimeout(ui, 4050); }
      Object.assign(held, { cut: loud.some((n) => n.kind === 'cut'), text: loud.map((n) => n.text).join(' ') });
    } else if (held && !(i.playing && i.index > held.index && Date.now() < held.until)) held = null;
    box.hidden = !$('r-marks').childElementCount;
    box.classList.toggle('cut', !!held?.cut);
    const who = held && i.players.find((p) => p.id === G.game.turns[held.turn].player);
    const key = held ? `${held.index}|${who?.colour}|${held.text}` : '';
    if (box.dataset.key !== key) { box.dataset.key = key; box.replaceChildren(...(held ? [el('i', { style: `background:${who?.colour ?? 'transparent'}` }), held.text] : [])); }
  }
  onResize = () => { clearTimeout(timeline.t); timeline.t = setTimeout(timeline, 150); };
  // New board settings (the art colours the timeline): drawn again.
  onLookRedraw = () => { built = ''; setTimeout(ui, 0); };

  // Scrubbing: one move a frame, to wherever the thumb is by then (fast on long games).
  let want = null;
  $('r-scrub').oninput = () => {
    if (want == null) requestAnimationFrame(() => { const v = want; want = null; G.go(G.game.at(v)); });
    want = Number($('r-scrub').value);
  };
  // A drag before the board was ready: go there now.
  if (EARLY.want != null) { const v = EARLY.want; EARLY.want = null; G.go(G.game.at(v)); }
  const go = (fn) => () => { fn(); setTimeout(ui, 0); };
  $('r-start').onclick = go(() => G.go(G.game.first()));
  $('r-end').onclick = go(() => G.go(G.game.last()));
  $('r-prevturn').onclick = go(() => G.go(G.game.prevTurn(G.at)));
  $('r-nextturn').onclick = go(() => nextTurn(G));
  $('r-prev').onclick = go(() => G.prev());
  $('r-next').onclick = go(() => G.next());
  // Play at the end of a finished game plays it from the start (a game opened by its address starts there).
  const atEnd = () => { const i = G.info(); return !r.live && !i.playing && i.turn === i.turns - 1 && i.k >= i.actions; };
  const play = async () => { if (atEnd()) await G.go(G.game.first()); G.play(); };
  $('r-play').onclick = go(play);

  // Zoom: −, + and Fit here; the wheel, a pinch and a drag on the board itself.
  $('z-in').onclick = () => RP.zoomBy(1.5);
  $('z-out').onclick = () => RP.zoomBy(1 / 1.5);
  $('z-fit').onclick = () => RP.fit();
  const zoomUi = () => { const z = RP.zoom > 1; $('z-out').disabled = $('z-fit').disabled = !z; };
  w.addEventListener('libaw-zoom', zoomUi);
  zoomUi();

  // The game-over card (display only): shown for a finished game (RESULT comes from the record, never
  // a live follow) at its last moment, and hidden as soon as playback steps back.
  function gameOver(end, won, i) {
    if (!end) { $('r-over').hidden = true; return; }
    const draw = !won.length;
    const whoOf = (p) => {
      const playtest = COUNTRY.has(i.players.indexOf(p) + 1), small = coName(p.co);
      return el('span', {}, el('i', { style: `background:${p.colour}` }), playtest ? `${seatName(p, i.players)} wins` : p.name, small ? el('small', { textContent: small }) : null);
    };
    $('r-over-who').replaceChildren(...(draw ? [RESULT.text.replace(/\s*\(.*$/s, '').replace(/\.$/, '') || 'Draw'] : won.map(whoOf)));
    const why = overWhy(r.reason || (String(r.result ?? '').match(/\((.*)\)\s*$/s) ?? [])[1]);
    // Said of the loser: the winner's name is right above.
    const lost = i.players.filter((p) => !won.includes(p)), bot = lost.length === 1 && seatName(lost[0], i.players);
    $('r-over-how').textContent = [why === 'resigned' && !draw ? `${bot || 'the other side'} resigned` : why, `day ${DAY?.last ?? i.day}`].filter(Boolean).join(' · ').replace(/^./, (c) => c.toUpperCase());
    $('r-over').hidden = false;
  }

  // The moment shown: the day, the turn and action, and a card per player (to move, funds, meter,
  // income, units, army value, properties) as the board is then.
  let raf = 0, urlT = 0, seatsKey = '';
  const pic = portraitCache(portrait, () => { if (!raf) raf = requestAnimationFrame(ui); });
  TABLES.then(() => { if (!raf) raf = requestAnimationFrame(ui); });
  function ui() {
    raf = 0;
    timeline();
    const i = G.info();
    [...$('r-turns').children].forEach((d, k) => d.classList.toggle('on', k === i.turn));
    if (want == null) $('r-scrub').value = String(i.index);
    $('r-play').textContent = i.playing ? 'Pause' : 'Play';
    const end = !!RESULT && i.turn === i.turns - 1 && i.k >= i.actions;
    // At the game's end, the winners are lit rather than whoever made the last move.
    const won = end ? i.players.filter((p) => RESULT.names.includes(p.name) || RESULT.ids?.includes(String(p.id))) : [];
    DAY = { now: i.day, last: G.game.turns.at(-1)?.day ?? i.day };
    meta(r);
    const ts = G.game.turns, no = (t) => (r.live ? ts[t]?.index : null) ?? t;   // live, earlier turns may still be on their way
    $('r-where').textContent = [`Turn ${no(i.turn) + 1} of ${no(i.turns - 1) + 1}`, `action ${i.k} of ${i.actions}`, i.weather].filter(Boolean).join(' · ');
    $('r-result').hidden = !end;
    $('r-result').textContent = end ? RESULT.text : '';
    $('r-result').title = end ? RESULT.title : '';
    gameOver(end && !r.live, won, i);
    showNote(i);
    $('r-gap').hidden = !i.gap;
    $('r-gap').textContent = !i.gap ? '' : r.live && r.kind === 'awbw' ? `${i.gap} turn${i.gap === 1 ? '' : 's'} before this one ${i.gap === 1 ? 'is' : 'are'} still to load, newest first.` : `${i.gap} turn${i.gap === 1 ? '' : 's'} before this one ${i.gap === 1 ? 'is' : 'are'} missing from the relay’s record (it was restarting): the board picks up here.`;
    // Drawn again only when something on the cards changed (the stars' clip ids are new each time).
    const seats = seatsHtml(i, won, G.game.stateAt({ turn: i.turn, k: i.k }), pic), key = seats.replace(/\bst\d+/g, '');
    if (key !== seatsKey) { seatsKey = key; $('r-seats').innerHTML = seats; }
    clearTimeout(urlT);
    if (!r.live) urlT = setTimeout(() => {
      const u = new URL(location.href);
      u.searchParams.set('turn', i.turn + 1); u.searchParams.set('step', i.k);
      if (G.viewer.pid == null) u.searchParams.delete('view'); else u.searchParams.set('view', G.viewer.id);
      history.replaceState(null, '', u);
    }, 300);
  }
  w.addEventListener('libaw-game', () => { if (!raf) raf = requestAnimationFrame(ui); heardMove(G); });
  ui();
  FX.index = null; heardMove(G);
}

// The players' cards at a moment (i: the viewer's G.info(); state: the board then), as the stream
// draws its seats (seat-card.js): funds and income from the viewer (null where fog hides them), the
// CO meter, units, army value and properties from the board. Fog hides units and army value too.
// Team games: each team's line first (its army value, units and properties), then its players.
export function seatStats(state, pid, cost = COST) {
  const units = Array.isArray(state?.units) ? state.units.map((x) => (Array.isArray(x) ? x[1] : x)) : Object.values(state?.units ?? {});
  const mine = units.filter((u) => u && u.owner === pid);
  const blds = (state?.buildings ?? []).map((b) => (Array.isArray(b) ? b[2] : b));
  const sp = (state?.players ?? []).find((x) => x.id === pid);
  return {
    unitCount: state?.units ? mine.length : null,
    armyValue: state?.units && Object.keys(cost).length ? mine.reduce((v, u) => v + ((cost[u.kind] ?? 0) * Math.ceil((u.hp?.hi ?? 100) / 10)) / 10, 0) : null,
    properties: state?.buildings ? blds.filter((b) => b && b.owner === pid).length : null,
    coPower: sp?.meter, coMaxPower: sp?.cop_cost, coMaxSpower: sp?.scop_cost, coPowerOn: sp?.power,
  };
}
const withCoTitle = (html, co) => (co ? html.replace('<span class="sx-pic">', `<span class="sx-pic" title="${esc(co)}">`) : html);
function seatsHtml(i, won, state, pic) {
  const row = (p) => {
    const st = seatStats(state, p.id), hidden = p.funds == null;
    const x = { ...st, funds: p.funds, income: p.income, unitCount: hidden ? null : st.unitCount, armyValue: hidden ? null : st.armyValue };
    const on = won.length ? won.includes(p) : p.now, co = coName(p.co), brain = BRAIN.get(p.name);
    // The CO shows as the portrait (its name on hover), leaving the line to the seat's name.
    return withCoTitle(seatCard({ army: p.colour, on, toMove: on && !won.length, won: won.includes(p), out: p.out, pic: co ? pic(co) : '', name: seatName(p, i.players), co: '',
      after: brain ? `<small>${brainTag(brain, '')}</small>` : '', armyValue: x.armyValue, unitCount: x.unitCount, meter: co && !p.out ? meterHtml(x, STARS[co]) : '', stats: statsLine(x) }), co);
  };
  const teams = [...new Set(i.players.map((p) => p.team ?? ''))];
  const teamGame = i.players.some((p) => p.team && i.players.filter((o) => o.team === p.team).length > 1);
  if (!teamGame) return i.players.map(row).join('');
  const named = brainTeamNames(i.players.map((p) => ({ ...p, brain: BRAIN.get(p.name) })), teams);
  // AWBW gives a player on no team their own id as a team: those come last, under one line, without a team's name.
  const solo = (t) => /^\d+$/.test(t) && i.players.filter((p) => String(p.team ?? '') === t).length === 1, alone = i.players.filter((p) => solo(String(p.team ?? '')));
  return teams.map((t, ti) => {
    if (solo(String(t))) return '';
    const ps = i.players.filter((p) => (p.team ?? '') === t);
    const all = ps.map((p) => ({ ...seatStats(state, p.id), hidden: p.funds == null }));
    const sum = (k) => all.reduce((n, s) => n + (s[k] ?? 0), 0);
    const seen = all.every((s) => !s.hidden && s.unitCount != null);
    const line = [seen && all.every((s) => s.armyValue != null) ? `army ${kGold(sum('armyValue'))}` : null, seen ? `${sum('unitCount')} units` : null].filter(Boolean).join(' · ');
    return `<div class="sx-team"><span>${ps.map((p) => `<i style="background:${esc(p.colour)}"></i>`).join('')}<b>${esc(named ? named[ti] : teamName(t, ti))}</b>` +
      `<small>${esc(line)}</small></span></div>` + ps.map(row).join('');
  }).join('') + (alone.length ? `<div class="sx-team"><span><b>No team</b><small>${alone.length} player${alone.length === 1 ? '' : 's'}</small></span></div>` + alone.map(row).join('') : '');
}


// The next turn: the rest of this one played quickly (libaw's G.nextTurn), or a cut on an older viewer.
const nextTurn = (G) => (G.nextTurn ? G.nextTurn() : G.go(G.game.nextTurn(G.at)));

// The viewer's keys, on this page too: ← → an action, Shift for a turn, Home/End, Space, + − 0 zoom.
function keys(e, w) {
  const G = w?.__game, RP = w?.__replay;
  if (!G || e.metaKey || e.ctrlKey || e.altKey || e.defaultPrevented) return;
  const t = e.target, tag = t?.tagName;
  if (tag === 'SELECT' || tag === 'TEXTAREA' || (tag === 'INPUT' && t.type !== 'range')) return;
  const k = e.key;
  if (!RP?.ready) {   // no board yet: Home and End wait for it, as the slider does
    if (k !== 'Home' && k !== 'End') return;
    EARLY.want = k === 'Home' ? 0 : w.__gameInfo.total - 1;
    $('r-scrub').value = EARLY.want;
    return e.preventDefault();
  }
  if (k === 'ArrowRight') e.shiftKey ? nextTurn(G) : G.next();
  else if (k === 'ArrowLeft') e.shiftKey ? G.go(G.game.prevTurn(G.at)) : G.prev();
  else if (k === 'Home') G.go(G.game.first());
  else if (k === 'End') G.go(G.game.last());
  else if (k === ' ' && tag !== 'BUTTON') document.getElementById('r-play').click();
  else if (k === '+' || k === '=') RP.zoomBy(1.5);
  else if (k === '-' || k === '_') RP.zoomBy(1 / 1.5);
  else if (k === '0') RP.fit();
  else return;
  e.preventDefault();
}
