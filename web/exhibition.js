// The exhibition page: a bot game played off AWBW, live (the relay's external game feed). The
// board, sound, settings and cards are lab.js's, shared with the Battleground page; this adds the
// seat panel (compact, by team, following the seat to move), the turn reels (a short commentated
// highlight of each bot turn, in libaw's reel player) and the bots' leaderboard.
import { hooks, ARMY, COS, esc, gold, codeOf, barBtn, RELAY } from './lab.js';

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
hooks.players = (players, stats) => {
  const byTeam = new Map();
  for (const p of [...players].sort((a, b) => (a.order ?? 0) - (b.order ?? 0))) {
    if (!byTeam.has(p.team)) byTeam.set(p.team, []);
    byTeam.get(p.team).push(p);
  }
  const html = [];
  for (const [team, ps] of byTeam) {
    const units = ps.reduce((n, p) => n + p.unitCount, 0), income = ps.reduce((n, p) => n + p.income, 0);
    html.push(`<div class="team"><b>Team ${esc(team)}</b><span>${units} units · ${gold(income)} income</span></div>`);
    for (const p of ps) {
      const on = p.pid === stats?.currentTurnPid;
      const army = ARMY[codeOf(p.pid, X.countries?.[p.pid])] ?? 'var(--muted)';
      html.push(`<div class="seat${on ? ' on' : ''}" style="--army:${army}" title="${esc(p.persona || '')}">` +
        `${barBtn(p.pid, 'sw')}<small class="no">${p.seat}</small>` +
        `<span class="name">${esc(p.username)}</span><span class="tag">${esc(p.engine)}</span><span class="co">${esc(COS[p.coId] ?? '')}</span>` +
        `<span class="stats">${gold(p.funds)} · ${p.unitCount} units · ${gold(p.income)}/day</span></div>`);
    }
  }
  panel.innerHTML = html.join('');
  if (stats?.currentTurnPid !== follow.last) { follow.last = stats?.currentTurnPid; follow.moved = true; }
  keepInView();
};

// Turn reels ---------------------------------------------------------------------------------
// After each bot turn, a short highlight of it (the turn-card service picks its moments and
// captions them), played in libaw's reel player (web/reel.html) in one small board of its own,
// never the live board. A card shows once the live board has played that turn. The newest
// card with something in it plays by itself while the player is on screen; a click replays any.
const R = { cards: [], game: null, on: null, mine: false, ended: true, seen: new Set(), blob: null, want: false };
const shownReel = (c) => String(c.game) === String(R.game)
  && (X.at.game == null || String(X.at.game) !== String(c.game) || c.turn < X.at.turn || (c.turn === X.at.turn && X.at.done === Infinity));
const portraits = new Map();
function portrait(co) {   // AWBW's (aw2/ for AW2's COs, ds/ for Dual Strike's), linked, never copied
  if (!co) return Promise.resolve(null);
  if (portraits.has(co)) return portraits.get(co);
  const file = String(co).toLowerCase().replace(/[^a-z]/g, '');
  const p = new Promise((ok) => {
    const next = (dirs) => { if (!dirs.length) return ok(null); const i = new Image(), src = `https://awbw.amarriner.com/terrain/co-portraits/${dirs[0]}/${file}.png`;
      i.onload = () => ok(src); i.onerror = () => next(dirs.slice(1)); i.src = src; };
    next(['aw2', 'ds']);
  });
  portraits.set(co, p); return p;
}
function drawReels() {
  const list = $('xrl');
  const cards = R.cards.filter(shownReel).sort((a, b) => b.turn - a.turn);
  const sig = JSON.stringify([R.game, R.on, cards.map((c) => [c.turn, c.headline])]);
  if (sig === R.sig) return;
  R.sig = sig;
  list.innerHTML = cards.map((c) => {
    const army = ARMY[codeOf(c.pid, c.country)] ?? 'var(--muted)';
    const quote = c.speaker ? `<q>${esc(c.headline)}</q><small class="by">${esc(c.speaker)}</small>` : esc(c.headline);
    return `<li style="--army:${army}"><button class="rcard${c.turn === R.on ? ' on' : ''}${c.quiet ? ' quiet' : ''}" data-turn="${c.turn}" aria-label="Play day ${c.day}, ${esc(c.name)}'s turn">` +
      `<img class="face" alt="" data-co="${esc(c.co ?? '')}" hidden>` +
      `<span class="who"><b>${esc(c.name)}</b>${c.engine ? `<span class="tag">${esc(c.engine)}</span>` : ''}<small>Day ${c.day}${c.co ? ` · ${esc(c.co)}` : ''}</small></span>` +
      `<span class="said">${quote}</span></button></li>`;
  }).join('') || '<li class="empty">The first turn reel comes when a bot finishes its turn.</li>';
  for (const img of list.querySelectorAll('img.face')) portrait(img.dataset.co).then((src) => { if (src) { img.src = src; img.alt = img.dataset.co; img.hidden = false; } });
  for (const b of list.querySelectorAll('button.rcard')) b.onclick = () => playReel(Number(b.dataset.turn), true);
  // The newest card worth watching plays by itself, unless the viewer picked one that's still playing.
  const next = cards.find((c) => !c.quiet && c.voice !== 'plain');
  if (next && !R.seen.has(next.turn) && (!R.mine || R.ended)) { R.seen.add(next.turn); playReel(next.turn, false); }
}
const reelWin = () => $('xrp').querySelector('iframe')?.contentWindow;
const reelVisible = () => !$('xreels').hidden && !document.hidden && R.inView !== false;
function playReel(turn, mine) {
  R.on = turn; R.mine = mine; R.ended = false;
  for (const b of $('xrl').querySelectorAll('button.rcard')) b.classList.toggle('on', Number(b.dataset.turn) === turn);
  R.sig = null;
  $('xrp').hidden = false;
  if (!reelVisible() && !mine) { R.want = true; return; }   // loaded when it comes on screen
  R.want = false;
  const game = R.game;
  fetch(`${RELAY}/exhibition-reel.json?turn=${turn}`, { cache: 'no-store' }).then((r) => (r.ok ? r.json() : null)).then((doc) => {
    if (!doc || R.on !== turn || R.game !== game) return;
    if (R.blob) URL.revokeObjectURL(R.blob);
    R.blob = URL.createObjectURL(new Blob([JSON.stringify(doc)], { type: 'application/json' }));
    let art = 'awbw';
    try { art = JSON.parse(localStorage.getItem('battle-lab-look') || '{}').art || 'awbw'; } catch {}
    const f = $('xrp').querySelector('iframe');
    f.src = `/libaw/web/reel.html?autoplay=1&fill=1&face=sides&art=${art}&water=/awbw-water.json&sb=` + encodeURIComponent(R.blob);
  }).catch(() => {});
}
addEventListener('message', (e) => {
  if (e.data?.type === 'libaw:reel' && e.data.state === 'end' && e.source === reelWin()) { R.ended = true; drawReels(); }
});
// Light on a phone: the player pauses while it's off screen or the pane or tab is hidden.
function reelWake() {
  const w = reelWin()?.__reel;
  if (!reelVisible()) { w?.pause(); return; }
  if (R.want && R.on != null) playReel(R.on, R.mine);
  else if (w && !R.ended && !w.playing) w.play();
}
new IntersectionObserver((es) => { R.inView = es[0].isIntersecting; reelWake(); }).observe($('xrp'));
document.addEventListener('visibilitychange', reelWake);
function newGame(game) {
  if (String(game) === String(R.game)) return;
  R.game = game; R.cards = []; R.on = null; R.seen = new Set(); R.ended = true;
  $('xrp').hidden = true;
  fetchReels();
}
function fetchReels() {
  fetch(RELAY + '/exhibition-reels.json', { cache: 'no-store' }).then((r) => r.json()).then((d) => {
    if (String(d.game) !== String(R.game)) return;
    const have = new Set(R.cards.map((c) => c.turn));
    // Cards from before the page opened don't play by themselves, but for the newest worth watching.
    const old = (d.cards ?? []).filter((c) => !have.has(c.turn));
    const best = [...old].reverse().find((c) => !c.quiet && c.voice !== 'plain');
    for (const c of old) if (c !== best) R.seen.add(c.turn);
    R.cards.push(...old);
    drawReels();
  }).catch(() => {});
}
addEventListener('lab:relay', (e) => {
  const d = e.detail;
  if (d.type === 'exhibition' && d.board && !d.board.none) {
    X.seats = d.board.exhibition?.seats ?? X.seats; X.countries = d.board.countries;
    newGame(d.board.game);
  }
  if (d.type === 'exhibition_reel' && d.card) {
    if (String(d.card.game) !== String(R.game)) newGame(d.card.game);
    R.cards = R.cards.filter((c) => c.turn !== d.card.turn).concat(d.card);
    drawReels();
  }
});
addEventListener('lab:progress', (e) => {
  const { game, turn, done } = e.detail;
  const was = X.at;
  X.at = { game, turn, done };
  newGame(game);
  if (was.turn !== turn || was.done !== done) drawReels();
});
// The board also arrives by plain GET (lab.js's relayFetch): pick up its seats and game from it.
fetch(RELAY + '/exhibition.json', { cache: 'no-store' }).then((r) => r.json()).then((b) => {
  if (b && !b.none) { X.seats = b.exhibition?.seats ?? {}; X.countries = b.countries; newGame(b.game); }
}).catch(() => {});

// Leaderboard --------------------------------------------------------------------------------
const LBX = { view: 'bots', doc: null };
try { const v = localStorage.getItem('battle-lab-xlb'); if (['bots', 'cos', 'brains'].includes(v)) LBX.view = v; } catch {}
function xpane(which) {
  for (const [t, id] of [['reels', 'xreels'], ['board', 'xboard']]) {
    $('xt-' + t).setAttribute('aria-selected', String(t === which));
    $(id).hidden = t !== which;
  }
  if (which === 'board') lbxFetch();
  reelWake();
  try { localStorage.setItem('battle-lab-xpane', which); } catch {}
}
$('xt-reels').onclick = () => xpane('reels');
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
  const nums = '<th class="num narrow">Games</th><th class="num narrow">Won</th><th class="num">Rating</th>';
  const none = (cols) => `<tr><td colspan="${cols}" class="empty">No finished games yet.</td></tr>`;
  if (LBX.view === 'bots') {
    head.innerHTML = `<tr><th class="rank">#</th><th>Bot</th><th class="brain">Brain</th>${nums}</tr>`;
    body.innerHTML = (d?.bots ?? []).map((b, i) => row([`<td class="rank">${i + 1}</td>`,
      `<td class="who"><b>${esc(b.name)}</b>${fresh(b)}<small class="co">${esc(b.co ?? '')}</small></td>`,
      `<td class="brain"><span class="tag">${esc(b.engine)}</span></td>`, ...tail(b)])).join('') || none(6);
  } else if (LBX.view === 'cos') {
    head.innerHTML = `<tr><th class="rank">#</th><th>CO</th>${nums}</tr>`;
    body.innerHTML = (d?.cos ?? []).map((c, i) => row([`<td class="rank">${i + 1}</td>`, `<td class="who">${esc(c.co)}${fresh(c)}</td>`, ...tail(c)])).join('') || none(5);
  } else {
    head.innerHTML = `<tr><th class="rank">#</th><th>Brain</th>${nums}</tr>`;
    body.innerHTML = (d?.brains ?? []).map((e, i) => row([`<td class="rank">${i + 1}</td>`,
      `<td class="who"><span class="tag">${esc(e.engine)}</span>${fresh(e)}</td>`, ...tail(e)])).join('') || none(5);
  }
}
for (const b of $('xlb-views').children) b.onclick = () => { LBX.view = b.dataset.v; try { localStorage.setItem('battle-lab-xlb', LBX.view); } catch {} lbxDraw(); };
function lbxFetch() {
  fetch(RELAY + '/exhibition-leaderboard.json', { cache: 'no-store' }).then((r) => r.json()).then((d) => { LBX.doc = d; lbxDraw(); }).catch(() => lbxDraw());
}
setInterval(() => { if (!$('xboard').hidden) lbxFetch(); }, 60000);
lbxDraw();
