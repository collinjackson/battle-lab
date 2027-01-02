// The exhibition page: a bot game played off AWBW, live (the relay's external game feed). The
// board, sound, settings and cards are lab.js's, shared with the Battleground page; this adds the
// seat panel (compact, by team, following the seat to move), the live commentary (each bot
// turn's lines, in step with the board) and the bots' leaderboard.
import { hooks, rated, ARMY, COS, esc, gold, codeOf, barBtn, RELAY, portrait } from './lab.js';
import { pickResult } from './rated-core.js';
import { portraitCache } from './seat-card.js';
import { isDark } from './controls.js';
import { commentary, linesFrom } from './commentary.js';
import { brainTeamNames, brainTag, brainInfo, brainLabel, brainRegistry } from './recap-text.js';
import { loadRegistry, regTag, regBadge, regInfo, regButton, regVersion } from './registry.js';
import { seasonFetch } from './season.js';
import { pictureBox } from './bot-picture.js';

const $ = (id) => document.getElementById(id);
const X = { seats: {}, at: { game: null, turn: 0, done: 0 } };
// libaw-arena's registry (web/registry.js): a seat or leaderboard row naming a registry bot shows its
// entry, with "Verified" (sealed, sandboxed, approved loader) or "unranked" (hosted). Redrawn once read.
let REG = new Map();
loadRegistry().then((m) => { REG = m; if (lastPlayers) hooks.players(...lastPlayers); lbxDraw(); });
// A registry seat or row is named for its entry's title; a brain that's also a registry entry (the
// search AI) has no badge on its seats: the house plays it, not the sandbox.
const regOf = (x) => (x?.registry ? REG.get(x.registry) ?? null : null);
const regName = (x) => regOf(x)?.title ?? x.registry;
const brainCell = (x, cls = '') => (x.registry ? regTag(regOf(x), regName(x), cls) + regVersion(x) + regBadge(regOf(x), { transcripts: false, row: x }) : brainTag(x.engine, cls));
// A seat's brain tag, unless it repeats the seat's name: a named bot (an idle playtest's
// "JuggerMaster_BOT" seat, engine "JuggerMaster_BOT by Eurgg", or "FlakBot") keeps only its credit.
const seatBrain = (p) => {
  const name = String(p.username ?? '').trim(), eng = String(p.engine ?? '').trim();
  if (p.rated) return `<span class="tag" title="Rating">${p.rated.rating == null ? 'no rating yet' : `${esc(p.rated.rating)}${p.rated.pm ? ` ±${esc(p.rated.pm)}` : ''}`}</span>`;
  if (p.registry) return regTag(regOf(p), regName(p), 'tag');
  if (!name || !eng.startsWith(name)) return brainTag(p.engine, 'tag');
  const by = /^\s+(by\s+.+)$/.exec(eng.slice(name.length));
  return by ? `<span class="sby">${esc(by[1])}</span>` : '';
};
const aboutBrain = (p) => (p.registry && regInfo(regOf(p))) || brainInfo(p.brain ?? p.engine) || '';
// The button that opens what a bot is: its Verified badge if it has one, else a small "?".
const aboutBtn = (p, key, open, label) => (p?.registry && regButton(regOf(p), key, open)) ||
  ` <button class="binfo" data-k="${esc(key)}" aria-expanded="${open}" aria-label="About ${esc(label)}" title="About ${esc(label)}">?</button>`;

// Seats --------------------------------------------------------------------------------------
// A fixed-height scroll area that keeps the seat to move in view; scrolling it by hand pauses
// that for 10 s, or until the next seat's turn.
const panel = $('players');
const follow = { pausedUntil: 0, pausedFor: null, last: null };
for (const ev of ['wheel', 'touchmove', 'pointerdown', 'keydown'])
  panel.addEventListener(ev, () => { follow.pausedUntil = Date.now() + 10000; follow.pausedFor = follow.last; }, { passive: true });
function keepInView() {
  const row = panel.querySelector('.seat.on');
  if (!row) return;
  if (Date.now() < follow.pausedUntil && follow.pausedFor === follow.last) return;
  const top = row.offsetTop - panel.offsetTop, want = top - (panel.clientHeight - row.offsetHeight) / 2;
  if (top < panel.scrollTop || top + row.offsetHeight > panel.scrollTop + panel.clientHeight || follow.moved)
    panel.scrollTo({ top: Math.max(0, want), behavior: 'smooth' });
  follow.moved = false;
}
const infoOpen = new Set();
// A rated bot's picture (bot-picture.js), one element a bot: the seats are drawn again at each step.
const faces = new Map();
const faceOf = (p) => { const k = `${p.username} ${JSON.stringify(p.rated.picture)}`; if (!faces.has(k)) faces.set(k, pictureBox(p.rated.picture, p.username, 32)); return faces.get(k); };
const pageOf = (page) => page.split('/').map(encodeURIComponent).join('/');
let lastPlayers = null;
// CO portraits (AWBW's, linked at view time) in place of the CO's name, as on the stream.
const coPic = portraitCache(portrait, () => { if (lastPlayers) hooks.players(...lastPlayers); });
const coCell = (co) => { if (!co) return ''; const src = coPic(co); return src ? `<img class="copic" src="${esc(src)}" alt="${esc(co)}" title="${esc(co)}">` : esc(co); };
panel.addEventListener('click', (e) => {
  const b = e.target.closest('button[data-k]'); if (!b) return;
  const k = b.dataset.k; if (infoOpen.has(k)) infoOpen.delete(k); else infoOpen.add(k);
  if (lastPlayers) hooks.players(...lastPlayers);
});
hooks.players = (seats, stats) => {
  lastPlayers = [seats, stats];
  // A registry seat goes by its entry's title (brain keeps its engine tag, for the ⓘ fallback).
  const players = seats.map((p) => (p.registry ? { ...p, brain: p.engine, engine: regName(p) } : p));
  const byTeam = new Map();
  for (const p of [...players].sort((a, b) => (a.order ?? 0) - (b.order ?? 0))) {
    if (!byTeam.has(p.team)) byTeam.set(p.team, []);
    byTeam.get(p.team).push(p);
  }
  const html = [];
  const named = brainTeamNames(players, [...byTeam.keys()], 'engine');
  const labels = new Map([...byTeam.keys()].map((t, i) => [t, named ? named[i] : `Team ${t}`]));
  // Eliminated seats (libaw's flag) go last in their team, and a team with every seat out goes last.
  for (const ps of byTeam.values()) ps.sort((a, b) => !!a.eliminated - !!b.eliminated);
  const teamOut = (ps) => ps.every((p) => p.eliminated);
  const order = [...byTeam].sort((a, b) => teamOut(a[1]) - teamOut(b[1]));
  byTeam.clear();
  for (const [t, ps] of order) byTeam.set(t, ps);
  for (const [team, ps] of byTeam) {
    // One player on the side: one card with everything on it. A side of several gets a header with its
    // totals, named for its brain when every side has its own; then its seats don't repeat the brain.
    const solo = ps.length === 1, label = labels.get(team);
    const units = ps.reduce((n, p) => n + p.unitCount, 0), income = ps.reduce((n, p) => n + p.income, 0), armyV = ps.reduce((n, p) => n + (p.armyValue ?? 0), 0);
    const about = new Map();
    if (named || solo) for (const p of ps) if (!about.has(p.engine)) { const t = aboutBrain(p); if (t) about.set(p.engine, t); }
    const kinds = [...about.keys()];
    const key = `t:${team}`, open = infoOpen.has(key);   // kept open across updates
    const btn = kinds.length ? aboutBtn(kinds.length === 1 ? ps[0] : null, key, open, solo ? ps[0].username : label) : '';
    const info = open && kinds.length ? `<div class="binfo-text">${kinds.map((k) => (kinds.length > 1 ? `<b>${esc(brainLabel(k))}</b>: ` : '') + about.get(k)).join('<br>')}</div>` : '';
    // The explanation sits inside the (sticky) team header, so it stays in view while the seats scroll.
    if (!solo) html.push(`<div class="team${teamOut(ps) ? ' out' : ''}"><b>${esc(label)}${btn}</b><span>${teamOut(ps) ? '' : `army ${gold(armyV)} · ${gold(income)} income · ${units} units`}</span>${info}</div>`);
    const oneBrain = named && new Set(ps.map((p) => p.engine)).size === 1;
    for (const p of ps) {
      const on = p.pid === stats?.currentTurnPid;
      const army = ARMY[codeOf(p.pid, X.countries?.[p.pid])] ?? 'var(--muted)';
      html.push(`<div class="seat${on ? ' on' : ''}${p.eliminated ? ' out' : ''}${seats.length > 2 ? '' : ' nono'}${solo ? ' solo' : ''}" style="--army:${army}">` +
        `${barBtn(p.pid, 'sw')}${seats.length > 2 ? `<small class="no">${p.seat}</small>` : ''}` +
        `<span class="who">${p.rated ? `<span class="face" data-pid="${esc(p.pid)}"></span>` : ''}<span class="name">${p.rated?.page ? `<a href="${esc(pageOf(p.rated.page))}">${esc(p.username)}</a>` : esc(p.username)}</span><span class="sbrain">${oneBrain && !solo ? '' : seatBrain(p)}</span>${solo ? btn : ''}</span><span class="co">${coCell(COS[p.coId])}</span>` +
        `<span class="stats${solo ? ' one' : ''}">${p.eliminated ? 'eliminated' : `army ${gold(p.armyValue ?? 0)} · funds ${gold(p.funds)} · ${gold(p.income)}/day${solo ? `<span class="su">&nbsp;· ${units} unit${units === 1 ? "" : "s"}</span>` : ''}`}</span>${solo ? info : ''}</div>`);
    }
  }
  panel.innerHTML = html.join('');
  for (const s of panel.querySelectorAll('.face')) { const p = players.find((x) => String(x.pid) === s.dataset.pid); s.replaceWith(faceOf(p)); }
  // Each bot's army colour by name, for the stream overlay's odds and desk cards (arena-market.js).
  const armies = {};
  for (const [, ps] of byTeam) for (const p of ps) armies[p.username] = ARMY[codeOf(p.pid, X.countries?.[p.pid])];
  window.arenaArmies = armies;
  // The seats as the board shows them (each step as it plays), for the stream overlay's seat panel.
  window.arenaSeats = { map: X.map ?? null, mapsId: X.mapsId ?? null, mapCredit: X.mapCredit ?? null, playtest: X.playtest ?? null, current: stats?.currentTurnPid ?? null, day: stats?.day ?? null, maxDays: X.maxDays ?? null,
    teams: [...byTeam].map(([team, ps]) => ({ team, players: ps.map((p) => ({ ...p, army: ARMY[codeOf(p.pid, X.countries?.[p.pid])] ?? null })) })) };
  dispatchEvent(new CustomEvent('arena:seats'));
  if (stats?.currentTurnPid !== follow.last) { follow.last = stats?.currentTurnPid; follow.moved = true; }
  keepInView();
};

// Commentary ---------------------------------------------------------------------------------
// A live broadcast (commentary.js): the feed holds each turn back until its commentary is ready and
// sends the two together, so the lines here go with the turn on the board. A turn's lines are in its
// reel doc (captions keyed by step), fetched once its card is in.
const armyOfPid = (pid) => ARMY[codeOf(pid, X.countries?.[pid])] ?? 'var(--muted)';
const docs = new Map();
function linesOf(card) {
  const turn = card.turn, game = cast.game;
  if (docs.has(turn)) return docs.get(turn);
  docs.set(turn, null);
  fetch(`${RELAY}/exhibition-reel.json?turn=${turn}`, { cache: 'no-store' }).then((r) => (r.ok ? r.json() : null)).then((doc) => {
    if (String(game) !== String(cast.game)) return;
    if (!doc) { docs.delete(turn); return; }
    docs.set(turn, linesFrom(doc.captions, doc.speakers, doc.steps));
    cast.redraw(turn);
  }).catch(() => docs.delete(turn));
  return null;
}
// The reel: a turn's reel doc as the turn-card service made it (picked moments, captions), kept once fetched.
const reelDocs = new Map();
const reelDoc = (card) => {
  const k = `${card.game}:${card.turn}`;
  if (!reelDocs.has(k)) {
    reelDocs.set(k, fetch(`${RELAY}/exhibition-reel.json?turn=${card.turn}`, { cache: 'no-store' }).then((r) => (r.ok ? r.json() : null))
      .then((d) => (d && String(d.game) === String(card.game) ? d : null)).catch(() => null));
    for (const old of [...reelDocs.keys()].slice(0, -16)) reelDocs.delete(old);
  }
  return reelDocs.get(k).then((d) => { if (!d) reelDocs.delete(k); return d; });
};
const cast = commentary({ prefix: 'x', lines: linesOf, armyOfPid,
  reel: { doc: reelDoc, worth: (c) => !c.quiet && c.voice !== 'plain' } });
function newGame(game) {
  if (!cast.newGame(game)) return;
  docs.clear();
  if (window.arenaRated) return;
  fetch(RELAY + '/exhibition-reels.json', { cache: 'no-store' }).then((r) => r.json()).then((d) => {
    if (String(d.game) !== String(cast.game)) return;
    for (const c of d.cards ?? []) if (!cast.has(c.turn)) cast.card(c);
  }).catch(() => {});
}
addEventListener('lab:relay', (e) => {
  const d = e.detail;
  if (window.arenaRated && !d.board?.rated) return;   // the Arena's own game, behind a rated one
  if (d.type === 'exhibition' && d.board && !d.board.none) {
    if (d.board.rated || X.rated) X.mapsId = X.mapCredit = null;   // never one game's map or credit on another
    X.rated = !!d.board.rated;
    X.seats = d.board.exhibition?.seats ?? X.seats; X.countries = d.board.countries; X.map = d.board.exhibition?.map ?? X.map; X.mapsId = d.board.exhibition?.maps_id ?? X.mapsId; X.mapCredit = d.board.exhibition?.map_credit ?? X.mapCredit; X.playtest = d.board.exhibition?.playtest ?? null; X.maxDays = d.board.exhibition?.max_days ?? null;
    newGame(d.board.game);
  }
  if (d.type === 'exhibition_reel' && d.card) {
    if (String(d.card.game) !== String(cast.game)) newGame(d.card.game);
    docs.delete(d.card.turn);
    cast.card(d.card);
  }
});
addEventListener('lab:progress', (e) => { newGame(e.detail.game); cast.progress(e.detail); });
// The board also arrives by plain GET (lab.js's relayFetch): pick up its seats and game from it.
fetch(RELAY + '/exhibition.json', { cache: 'no-store' }).then((r) => r.json()).then((b) => {
  if (b && !b.none && !window.arenaRated) { X.seats = b.exhibition?.seats ?? {}; X.countries = b.countries; X.map = b.exhibition?.map ?? null; X.mapsId = b.exhibition?.maps_id ?? null; X.mapCredit = b.exhibition?.map_credit ?? null; X.playtest = b.exhibition?.playtest ?? null; X.maxDays = b.exhibition?.max_days ?? null; newGame(b.game); }
}).catch(() => {});

// Leaderboard --------------------------------------------------------------------------------
const LBX = { view: 'bots', doc: null, sort: 'rating', dir: 1 };
// Sortable columns: a click sorts by it (numbers high first, names A to Z), a second click flips it.
// 'rank' is the ladder's own order (rating, new entries after).
const SORTS = { name: (x) => String(x.name ?? x.co ?? x.engine ?? '').toLowerCase(), brain: (x) => String(x.engine ?? '').toLowerCase(),
  games: (x) => x.games, won: (x) => (x.games ? x.wins / x.games : -1), rating: (x) => x.rating };
// A brain with a verified row is listed by that row alone (its unverified games still count for its opponents).
const unsealed = (list, e) => !e.registry && list.some((x) => x.registry && x.registry === brainRegistry(e.engine));
function sorted(list) {
  const rows = (list ?? []).map((x, i) => ({ ...x, rank: i + 1, place: x.provisional ? '–' : i + 1 }));   // new ones come last, without a place
  if (LBX.sort === 'rank') return LBX.dir > 0 ? rows : rows.reverse();
  const f = SORTS[LBX.sort], num = LBX.sort !== 'name' && LBX.sort !== 'brain';
  return rows.sort((a, b) => { const x = f(a), y = f(b); const c = x < y ? -1 : x > y ? 1 : 0; return (num ? -c : c) * LBX.dir || a.rank - b.rank; });
}
const th = (key, label, cls = '') => {
  const on = LBX.sort === key, arrow = on ? (LBX.dir > 0 ? ' ▾' : ' ▴') : '';
  return `<th class="${cls} sortable"${on ? ` aria-sort="${(LBX.dir > 0) === (key === 'name' || key === 'brain' || key === 'rank') ? 'ascending' : 'descending'}"` : ''}><button type="button" data-sort="${key}">${label}${arrow}</button></th>`;
};
try { const v = localStorage.getItem('battle-lab-xlb'); if (['bots', 'cos', 'brains'].includes(v)) LBX.view = v; } catch {}
// The Arena stream's Twitch chat. As on Battleground, the embed is only in the page while its pane
// shows (Twitch turns chatting off for a chat that's out of sight), and it follows the theme.
const STREAM_CHANNEL = 'battlelabtv';
function xchat() {
  if ($('xchat').hidden) { $('xchat').replaceChildren(); return; }
  $('xchat').innerHTML = `<iframe title="Twitch chat" src="https://www.twitch.tv/embed/${STREAM_CHANNEL}/chat?parent=${encodeURIComponent(location.hostname)}${isDark() ? '&darkpopout' : ''}"></iframe>`;
}
new MutationObserver(() => { if (!$('xchat').hidden) xchat(); }).observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme'] });
function xpane(which, auto = false) {
  for (const [t, id] of [['league', 'xleague'], ['bet', 'xbet'], ['commentary', 'xreels'], ['chat', 'xchat'], ['board', 'xboard'], ['season', 'xseason']]) {
    $('xt-' + t).setAttribute('aria-selected', String(t === which));
    $(id).hidden = t !== which;
  }
  if (which === 'chat' ? !$('xchat').firstElementChild : $('xchat').firstElementChild) xchat();
  if (which === 'board') lbxFetch();
  if (which === 'season') seasonFetch(RELAY);
  cast.wake();
  if (auto) return;
  betAway = false; before = null;   // the visitor's own pick: kept, and not undone when a market comes back
  if (which === 'league') return;   // only there beside a rated game
  try { localStorage.setItem('battle-lab-xpane', which); } catch {}
}
$('xt-league').onclick = () => xpane('league');
$('xt-bet').onclick = () => xpane('bet');
$('xt-commentary').onclick = () => xpane('commentary');
$('xt-chat').onclick = () => xpane('chat');
$('xt-board').onclick = () => xpane('board');
$('xt-season').onclick = () => xpane('season');
// A game with no market (arena-market.js's arena:nomarket): no Bet tab. Its pane gives way to Commentary
// (not saved as the visitor's pick) and comes back with the next game that has a market.
let betAway = false;
// Beside a rated game: the League's ratings with the two players marked, in place of Commentary (it has none) and of the market of another game. Who holds a bet there, or
// picked the Bet tab in this tab of the browser, keeps it. before: the pane to go back to.
let before = null, beside = null;
const choseBet = () => { try { return window.arenaHolds || /[?&]code=/.test(location.search) || sessionStorage.getItem('battle-lab-agent-code') || sessionStorage.getItem('battle-lab-tab:' + location.pathname) === 'xt-bet'; } catch { return false; } };
/** The AI models' picks on the rated game, or nothing. */
function picksHtml() {
  const color = (n) => (window.arenaSeats?.teams ?? []).flatMap((t) => t.players).find((p) => p.username === n)?.army ?? 'var(--line)';
  return !rated.picks.length ? '' : `<section class="xpicks" aria-label="AI models’ picks"><p class="meta">AI models’ picks, in play gold</p>${rated.picks.map((p) => `<div style="border-color:${esc(color(p.name))}"><p><b>${esc(p.label)}</b> <small>${esc(p.id)}</small>: ${p.gold} on <b>${esc(p.name)}</b>${p.at ? ` at ${p.at}%` : ''}` +
    `${p.result ? ` <b class="${p.result === 'right' ? 'up' : p.result === 'wrong' ? 'down' : ''}">${esc(pickResult(p))}</b>` : ''}</p>${p.reason ? `<p>${esc(p.reason)}</p>` : ''}</div>`).join('')}</section>`;
}
/** The AI models' standing, as this game began. */
const modelsHtml = () => !rated.models.length ? '' : `<table class="xleague xmodels" aria-label="AI models’ standing"><thead><tr><th>#</th><th>AI model</th><th class="num">Right</th><th class="num">Gold</th></tr></thead><tbody>${rated.models.map((m, i) =>
  `<tr><td>${i + 1}</td><td class="who">${esc(m.label)} <small>${esc(m.id)}</small></td><td class="num">${m.right} of ${m.games}</td><td class="num">${m.gold < 0 ? '−' : '+'}${Math.abs(m.gold).toLocaleString('en-US')}</td></tr>`).join('')}</tbody></table>`;
function leagueDraw() {
  const rows = rated.standings?.(25) ?? [], html = `${picksHtml()}${modelsHtml()}<table class="xleague"><thead><tr><th>#</th><th>Bot</th><th class="num">Rating</th></tr></thead><tbody>${rows.map((r) => `<tr${r.on ? ' class="on"' : ''}><td>${r.place ?? ''}</td>` +
    `<td class="who">${r.page ? `<a href="${esc(pageOf(r.page))}">${esc(r.name)}</a>` : esc(r.name)}${r.on ? ' <small>playing</small>' : ''}</td><td class="num">${esc(r.rating ?? '–')}${r.pm ? ` <small>±${esc(r.pm)}</small>` : ''}</td></tr>`).join('')}</tbody></table><p class="credit"><a href="/league">League</a></p>`;
  if (leagueDraw.had !== html) { leagueDraw.had = html; $('xleague').innerHTML = html; }
}
addEventListener('arena:rated', () => {
  const on = !!window.arenaRated;
  if (on) leagueDraw();
  if (on === beside) return;
  beside = on;
  $('xt-league').hidden = !on; $('xt-commentary').hidden = on;
  if (on && (!$('xreels').hidden || (!$('xbet').hidden && !choseBet()))) { const was = $('xbet').hidden ? 'commentary' : 'bet'; xpane('league', true); before = was; }
  else if (!on && !$('xleague').hidden) { const to = before ?? 'bet'; before = null; xpane(to, true); }
});
addEventListener('arena:nomarket', (e) => {
  const off = !!e.detail;
  $('xt-bet').hidden = off;
  if (off && !$('xbet').hidden) { xpane('commentary', true); betAway = true; }
  else if (!off && betAway && !window.arenaRated) { betAway = false; xpane('bet', true); }
});
// The Arena Market's Bet pane (web/arena-market.js) is the first one a visitor sees, and where a
// Twitch sign-in comes back to; a pane picked before stays picked.
try {
  const v = localStorage.getItem('battle-lab-xpane');
  xpane(/market_/.test(location.hash) || /[?&]code=/.test(location.search) ? 'bet' : ['bet', 'commentary', 'chat'].includes(v) ? v : 'bet');
} catch { xpane('bet'); }
const pct = (w, g) => (g ? `${Math.round((100 * w) / g)}%` : '');
function lbxDraw() {
  for (const b of $('xlb-views').children) b.setAttribute('aria-pressed', String(b.dataset.v === LBX.view));
  const d = LBX.doc, head = $('xlb').tHead, body = $('xlb').tBodies[0];
  $('xlbh').textContent = d ? `${d.games} game${d.games === 1 ? '' : 's'} played` : 'Leaderboard';
  const row = (cells) => `<tr>${cells.join('')}</tr>`;
  // Every view is one ladder, ranked by rating (mu - 3 sigma); fewer than 10 games is "new" and
  // listed after the rest (tools/exhibition_board.py). Bots are a name and a brain together.
  const fresh = (x) => (x.provisional ? ' <small class="new" title="Fewer than 10 games">new</small>' : '');
  const tail = (x) => [`<td class="num">${x.games}</td>`, `<td class="num" title="${x.wins} won">${pct(x.wins, x.games)}</td>`,
    `<td class="num">${x.rating.toFixed(1)}</td>`];
  const nums = th('games', 'Games', 'num narrow') + th('won', 'Won', 'num narrow') + th('rating', 'Rating', 'num');
  const none = (cols) => `<tr><td colspan="${cols}" class="empty">No finished games yet.</td></tr>`;
  if (LBX.view === 'bots') {
    head.innerHTML = `<tr>${th('rank', '#', 'rank')}${th('name', 'Bot')}${th('brain', 'Brain', 'brain')}${nums}</tr>`;
    body.innerHTML = sorted(d?.bots).map((b) => row([`<td class="rank">${b.place}</td>`,
      `<td class="who"><b>${esc(b.name)}</b><small class="co">${esc(b.co ?? '')}</small></td>`,
      `<td class="brain">${brainCell(b)}</td>`, ...tail(b)])).join('') || none(6);
  } else if (LBX.view === 'cos') {
    head.innerHTML = `<tr>${th('rank', '#', 'rank')}${th('name', 'CO')}${nums}</tr>`;
    body.innerHTML = sorted(d?.cos).map((c) => row([`<td class="rank">${c.place}</td>`, `<td class="who">${esc(c.co)}${fresh(c)}</td>`, ...tail(c)])).join('') || none(5);
  } else {
    head.innerHTML = `<tr>${th('rank', '#', 'rank')}${th('brain', 'Brain')}${nums}</tr>`;
    const all = d?.brains ?? [], cut = all.filter((e) => unsealed(all, e));
    if (cut.length) $('xlbh').textContent += ` · ${[...new Set(cut.map((e) => brainLabel(e.engine)))].join(', ')}: verified games only`;
    body.innerHTML = sorted(all.filter((e) => !cut.includes(e))).map((e) => row([`<td class="rank">${e.place}</td>`,
      `<td class="who">${brainCell(e)}${fresh(e)}</td>`, ...tail(e)])).join('') || none(5);
  }
  unrankedDraw(d);
  // The verified bots on the board, each linked to its signed transcripts.
  const shown = [...new Set([...(d?.bots ?? []), ...(d?.brains ?? []), ...(d?.unranked?.bots ?? [])].map((x) => x.registry).filter(Boolean))]
    .map((n) => REG.get(n)).filter((e) => e?.verified);
  $('xlbv').hidden = !shown.length;
  $('xlbv').innerHTML = shown.length ? `<b class="verified">Verified</b>: private code that the Arena runs without being able to read it. Anyone can check these bots' signed transcripts: ` +
    shown.map((e) => `<a href="${esc(e.verified.transcripts)}" target="_blank" rel="noopener">${esc(e.title)}</a>`).join(', ') + '.' +
    ' Each ranked game\'s referee record is published too, so you can <a href="https://github.com/collinjackson/libaw-arena/blob/main/docs/verified-bots.md#rerunning-a-game" target="_blank" rel="noopener">verify it yourself</a>.' : '';
}
// Hosted bots' games (on their owners' servers, so nothing shows the moves are the bot's own): only
// counted, never rated, in their own table under the ladder (tools/exhibition_board.py's "unranked").
function unrankedDraw(d) {
  const u = d?.unranked, list = u?.bots ?? [];
  $('xlbu').hidden = LBX.view !== 'bots' || !list.length;
  if ($('xlbu').hidden) return;
  $('xlbuh').textContent = `Unranked: ${u.games} game${u.games === 1 ? '' : 's'} with a hosted bot`;
  $('xlbut').tHead.innerHTML = '<tr><th>Bot</th><th class="brain">Brain</th><th class="num narrow">Games</th><th class="num narrow">Won</th></tr>';
  $('xlbut').tBodies[0].innerHTML = list.map((b) => `<tr><td class="who"><b>${esc(b.name)}</b><small class="co">${esc(b.co ?? '')}</small></td>` +
    `<td class="brain">${brainCell(b)}</td><td class="num">${b.games}</td><td class="num" title="${b.wins} won">${pct(b.wins, b.games)}</td></tr>`).join('');
}
$('xlb').tHead.addEventListener('click', (e) => {
  const k = e.target.closest('button[data-sort]')?.dataset.sort; if (!k) return;
  if (LBX.sort === k) LBX.dir = -LBX.dir; else { LBX.sort = k; LBX.dir = 1; }
  lbxDraw();
});
for (const b of $('xlb-views').children) b.onclick = () => { LBX.view = b.dataset.v; try { localStorage.setItem('battle-lab-xlb', LBX.view); } catch {} lbxDraw(); };
function lbxFetch() {
  fetch(RELAY + '/exhibition-leaderboard.json', { cache: 'no-store' }).then((r) => r.json()).then((d) => { LBX.doc = d; lbxDraw(); }).catch(() => lbxDraw());
}
setInterval(() => { if (!$('xboard').hidden) lbxFetch(); if (!$('xseason').hidden) seasonFetch(RELAY); }, 60000);
lbxDraw();
