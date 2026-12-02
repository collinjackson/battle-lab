// The exhibition page: a bot game played off AWBW, live (the relay's external game feed). The
// board, sound, settings and cards are lab.js's, shared with the Battleground page; this adds the
// seat panel (compact, by team, following the seat to move), the live commentary (each bot
// turn's lines, in step with the board) and the bots' leaderboard.
import { hooks, ARMY, COS, esc, gold, codeOf, barBtn, RELAY } from './lab.js';
import { commentary, linesFrom } from './commentary.js';
import { brainTeamNames, brainTag, brainInfo, brainLabel } from './recap-text.js';

const $ = (id) => document.getElementById(id);
const X = { seats: {}, at: { game: null, turn: 0, done: 0 } };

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
let lastPlayers = null;
panel.addEventListener('click', (e) => {
  const b = e.target.closest('.binfo'); if (!b) return;
  const k = b.dataset.k; if (infoOpen.has(k)) infoOpen.delete(k); else infoOpen.add(k);
  if (lastPlayers) hooks.players(...lastPlayers);
});
hooks.players = (players, stats) => {
  lastPlayers = [players, stats];
  const byTeam = new Map();
  for (const p of [...players].sort((a, b) => (a.order ?? 0) - (b.order ?? 0))) {
    if (!byTeam.has(p.team)) byTeam.set(p.team, []);
    byTeam.get(p.team).push(p);
  }
  const html = [];
  const named = brainTeamNames(players, [...byTeam.keys()], 'engine');
  let ti = 0;
  for (const [team, ps] of byTeam) {
    const label = named ? named[ti] : `Team ${team}`; ti++;
    const units = ps.reduce((n, p) => n + p.unitCount, 0), income = ps.reduce((n, p) => n + p.income, 0), armyV = ps.reduce((n, p) => n + (p.armyValue ?? 0), 0);
    // Named for its brain: a small ⓘ opens what that brain is (kept open across updates).
    const kinds = named ? [...new Set(ps.map((p) => p.engine))].filter((k) => brainInfo(k)) : [];
    const key = `t:${team}`, open = infoOpen.has(key);
    const btn = kinds.length ? ` <button class="binfo" data-k="${esc(key)}" aria-expanded="${open}" aria-label="About ${esc(label)}" title="About ${esc(label)}">?</button>` : '';
    // The explanation sits inside the (sticky) team header, so it stays in view while the seats scroll.
    const info = open && kinds.length ? `<div class="binfo-text">${kinds.map((k) => (kinds.length > 1 ? `<b>${esc(brainLabel(k))}</b>: ` : '') + brainInfo(k)).join('<br>')}</div>` : '';
    html.push(`<div class="team"><b>${esc(label)}${btn}</b><span>army ${gold(armyV)} · ${gold(income)} income · ${units} units</span>${info}</div>`);
    for (const p of ps) {
      const on = p.pid === stats?.currentTurnPid;
      const army = ARMY[codeOf(p.pid, X.countries?.[p.pid])] ?? 'var(--muted)';
      html.push(`<div class="seat${on ? ' on' : ''}" style="--army:${army}">` +
        `${barBtn(p.pid, 'sw')}<small class="no">${p.seat}</small>` +
        `<span class="name">${esc(p.username)}</span>${brainTag(p.engine)}<span class="co">${esc(COS[p.coId] ?? '')}</span>` +
        `<span class="stats">army ${gold(p.armyValue ?? 0)} · funds ${gold(p.funds)} · ${gold(p.income)}/day</span></div>`);
    }
  }
  panel.innerHTML = html.join('');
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
  fetch(RELAY + '/exhibition-reels.json', { cache: 'no-store' }).then((r) => r.json()).then((d) => {
    if (String(d.game) !== String(cast.game)) return;
    for (const c of d.cards ?? []) if (!cast.has(c.turn)) cast.card(c);
  }).catch(() => {});
}
addEventListener('lab:relay', (e) => {
  const d = e.detail;
  if (d.type === 'exhibition' && d.board && !d.board.none) {
    X.seats = d.board.exhibition?.seats ?? X.seats; X.countries = d.board.countries;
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
  if (b && !b.none) { X.seats = b.exhibition?.seats ?? {}; X.countries = b.countries; newGame(b.game); }
}).catch(() => {});

// Leaderboard --------------------------------------------------------------------------------
const LBX = { view: 'bots', doc: null, sort: 'rating', dir: 1 };
// Sortable columns: a click sorts by it (numbers high first, names A to Z), a second click flips it.
// 'rank' is the ladder's own order (rating, new entries after).
const SORTS = { name: (x) => String(x.name ?? x.co ?? x.engine ?? '').toLowerCase(), brain: (x) => String(x.engine ?? '').toLowerCase(),
  games: (x) => x.games, won: (x) => (x.games ? x.wins / x.games : -1), rating: (x) => x.rating };
function sorted(list) {
  const rows = (list ?? []).map((x, i) => ({ ...x, rank: i + 1 }));
  if (LBX.sort === 'rank') return LBX.dir > 0 ? rows : rows.reverse();
  const f = SORTS[LBX.sort], num = LBX.sort !== 'name' && LBX.sort !== 'brain';
  return rows.sort((a, b) => { const x = f(a), y = f(b); const c = x < y ? -1 : x > y ? 1 : 0; return (num ? -c : c) * LBX.dir || a.rank - b.rank; });
}
const th = (key, label, cls = '') => {
  const on = LBX.sort === key, arrow = on ? (LBX.dir > 0 ? ' ▾' : ' ▴') : '';
  return `<th class="${cls} sortable"${on ? ` aria-sort="${(LBX.dir > 0) === (key === 'name' || key === 'brain' || key === 'rank') ? 'ascending' : 'descending'}"` : ''}><button type="button" data-sort="${key}">${label}${arrow}</button></th>`;
};
try { const v = localStorage.getItem('battle-lab-xlb'); if (['bots', 'cos', 'brains'].includes(v)) LBX.view = v; } catch {}
function xpane(which) {
  for (const [t, id] of [['commentary', 'xreels'], ['board', 'xboard']]) {
    $('xt-' + t).setAttribute('aria-selected', String(t === which));
    $(id).hidden = t !== which;
  }
  if (which === 'board') lbxFetch();
  cast.wake();
  try { localStorage.setItem('battle-lab-xpane', which); } catch {}
}
$('xt-commentary').onclick = () => xpane('commentary');
$('xt-board').onclick = () => xpane('board');
try { if (localStorage.getItem('battle-lab-xpane') === 'board') xpane('board'); } catch {}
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
    body.innerHTML = sorted(d?.bots).map((b) => row([`<td class="rank">${b.rank}</td>`,
      `<td class="who"><b>${esc(b.name)}</b><small class="co">${esc(b.co ?? '')}</small></td>`,
      `<td class="brain">${brainTag(b.engine, '')}</td>`, ...tail(b)])).join('') || none(6);
  } else if (LBX.view === 'cos') {
    head.innerHTML = `<tr>${th('rank', '#', 'rank')}${th('name', 'CO')}${nums}</tr>`;
    body.innerHTML = sorted(d?.cos).map((c) => row([`<td class="rank">${c.rank}</td>`, `<td class="who">${esc(c.co)}${fresh(c)}</td>`, ...tail(c)])).join('') || none(5);
  } else {
    head.innerHTML = `<tr>${th('rank', '#', 'rank')}${th('brain', 'Brain')}${nums}</tr>`;
    body.innerHTML = sorted(d?.brains).map((e) => row([`<td class="rank">${e.rank}</td>`,
      `<td class="who">${brainTag(e.engine, '')}${fresh(e)}</td>`, ...tail(e)])).join('') || none(5);
  }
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
setInterval(() => { if (!$('xboard').hidden) lbxFetch(); }, 60000);
lbxDraw();
