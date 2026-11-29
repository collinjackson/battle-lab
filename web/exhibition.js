// The exhibition page: a bot game played off AWBW, live (the relay's external game feed). The
// board, sound, settings and cards are lab.js's, shared with the Battleground page; this adds the
// seat panel (compact, by team, following the seat to move), the live commentary (each bot
// turn's lines, in step with the board) and the bots' leaderboard.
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
      html.push(`<div class="seat${on ? ' on' : ''}" style="--army:${army}">` +
        `${barBtn(p.pid, 'sw')}<small class="no">${p.seat}</small>` +
        `<span class="name">${esc(p.username)}</span><span class="tag">${esc(p.engine)}</span><span class="co">${esc(COS[p.coId] ?? '')}</span>` +
        `<span class="stats">${gold(p.funds)} · ${p.unitCount} units · ${gold(p.income)}/day</span></div>`);
    }
  }
  panel.innerHTML = html.join('');
  if (stats?.currentTurnPid !== follow.last) { follow.last = stats?.currentTurnPid; follow.moved = true; }
  keepInView();
};

// Commentary ---------------------------------------------------------------------------------
// A live broadcast: the feed holds each turn back until its commentary is ready and sends the two
// together, so the lines here go with the turn on the board, not the one before. The turn on the
// board comes up as a lower third (day, player, brain, CO); each line appears as the board reaches
// its moment (the step it was written for: the reel doc's captions are keyed by step), with a brief
// mark on that tile of the live board; the turn's headline closes it. Then the pane fades to black
// until the next turn fades in. The turn-card service still archives every reel doc (videos).
const C = { game: null, cards: new Map(), docs: new Map(), on: null, done: 0, said: new Set(), fading: null, offAt: 0 };
const still = matchMedia('(prefers-reduced-motion: reduce)');
const cast = $('xcast');
const linesOf = (doc) => Object.keys(doc?.captions ?? {}).map(Number).filter((k) => k >= 0).sort((a, b) => a - b)
  .map((k) => ({ at: k, text: doc.captions[k], co: doc.speakers?.[k] ?? null, tile: tileOf(doc.steps?.[k]) }));
function tileOf(st) {
  if (!st) return null;
  const at = st.type === 'fire' ? st.defender?.at : st.type === 'move' ? st.path?.at(-1) : st.at ?? (st.unit ? [st.unit.x, st.unit.y] : null);
  return Array.isArray(at) && at.length === 2 && at.every(Number.isFinite) ? at : null;
}
const armyOfPid = (pid) => ARMY[codeOf(pid, X.countries?.[pid])] ?? 'var(--muted)';
function getDoc(turn) {
  if (C.docs.has(turn)) return;
  C.docs.set(turn, null);
  const game = C.game;
  fetch(`${RELAY}/exhibition-reel.json?turn=${turn}`, { cache: 'no-store' }).then((r) => (r.ok ? r.json() : null)).then((doc) => {
    if (String(game) !== String(C.game)) return;
    if (!doc) { C.docs.delete(turn); return; }
    C.docs.set(turn, { lines: linesOf(doc) });
    if (turn === C.on) draw();
  }).catch(() => C.docs.delete(turn));
}
// The live board's frame (lab.js keeps the newest last): a soft ring on a tile for a moment.
function markTile(at) {
  if (!at || still.matches) return;
  const f = [...document.querySelectorAll('#view-board iframe')].filter((x) => !x.classList.contains('leaving')).at(-1);
  const svg = f?.contentDocument?.querySelector('.screen svg');
  if (!svg) return;
  const T = 40, NS = 'http://www.w3.org/2000/svg', r = f.contentDocument.createElementNS(NS, 'rect');
  for (const [k, v] of Object.entries({ x: at[0] * T + 2, y: at[1] * T + 2, width: T - 4, height: T - 4, rx: 6, fill: 'none', stroke: '#ffd34d', 'stroke-width': 4, 'pointer-events': 'none' })) r.setAttribute(k, v);
  r.animate?.([{ opacity: 0 }, { opacity: 1, offset: 0.15 }, { opacity: 1, offset: 0.7 }, { opacity: 0 }], { duration: 2200, easing: 'ease-out' });
  svg.appendChild(r);
  setTimeout(() => r.remove(), 2300);
}
// A CO's line in the acting army's colour (another side's CO: plain), the commentator's plain.
function lineHtml(l, card, cls = '') {
  const army = l.co && l.co === card.co ? armyOfPid(card.pid) : null;
  return `<li class="${cls}${l.co ? ' co' : ''}"${army ? ` style="--army:${army}"` : ''}>${l.co ? `<span class="who">${esc(l.co)}</span>` : ''}${esc(l.text)}</li>`;
}
// Everything for the turn now on the board, drawn from scratch (cheap: a few lines).
function draw() {
  if (C.swap) return;   // fading out the last turn: the new one is drawn once it's black
  const card = C.cards.get(C.on), doc = C.docs.get(C.on);
  $('xempty').hidden = !!card || C.cards.size > 0;
  if (!card) { cast.hidden = C.cards.size === 0; $('xlt').hidden = true; $('xlines').innerHTML = ''; return; }
  cast.hidden = false;
  const lt = $('xlt');
  lt.hidden = false;
  lt.style.setProperty('--army', armyOfPid(card.pid));
  $('xlt-day').textContent = `Day ${card.day}`;
  $('xlt-who').textContent = card.name ?? '';
  $('xlt-sub').textContent = [card.engine, card.co].filter(Boolean).join(' · ');
  const end = C.done === Infinity, lines = doc?.lines ?? [];
  const html = [], fresh = [];
  for (const l of lines) {
    if (!(end || C.done >= l.at)) break;
    const k = `${C.game}:${C.on}:${l.at}`;
    if (!C.said.has(k)) { C.said.add(k); fresh.push(l); }
    html.push(lineHtml(l, card, fresh.includes(l) ? 'new' : ''));
  }
  // The headline closes the turn, unless it was one of the lines (then that line is the headline).
  if (end && card.headline && !lines.some((l) => l.text === card.headline)) html.push(lineHtml({ text: card.headline, co: card.speaker }, card, 'wrap'));
  const ol = $('xlines');
  ol.innerHTML = html.join('');
  ol.scrollTop = ol.scrollHeight;
  // Only lines reached live get a mark on the board (not a backlog drawn at once on opening).
  if (fresh.length === 1 && !end) markTile(fresh[0].tile);
  lt.setAttribute('aria-label', `Now: Day ${card.day}, ${card.name}${card.engine ? `, ${card.engine}` : ''}${card.co ? `, ${card.co}` : ''}`);
  if (end) offAir();
}
// The turn's end: the commentary stays up a moment, then the pane fades to black.
function offAir() {
  if (C.offAt) return;
  C.offAt = Date.now();
  clearTimeout(C.fading);
  C.fading = setTimeout(() => cast.classList.add('off'), still.matches ? 4000 : 3000);
}
function onTurn(turn) {
  if (turn === C.on) return;
  const first = C.on == null;
  C.on = turn; C.done = 0; C.offAt = 0; C.swap = false;
  clearTimeout(C.fading);
  if (C.cards.has(turn)) getDoc(turn);
  // Fade (or stay) to black, then the new turn fades in with its lower third.
  if (first || still.matches) { cast.classList.remove('off'); draw(); return; }
  cast.classList.add('off');
  C.swap = true;
  C.fading = setTimeout(() => { C.swap = false; draw(); cast.classList.remove('off'); }, 450);
}
function newGame(game) {
  if (String(game) === String(C.game)) return;
  C.game = game; C.cards = new Map(); C.docs = new Map(); C.on = null; C.said = new Set();
  draw();
  fetchReels();
}
function fetchReels() {
  fetch(RELAY + '/exhibition-reels.json', { cache: 'no-store' }).then((r) => r.json()).then((d) => {
    if (String(d.game) !== String(C.game)) return;
    for (const c of d.cards ?? []) if (!C.cards.has(c.turn)) C.cards.set(c.turn, c);
    if (C.cards.has(C.on)) { getDoc(C.on); draw(); }
  }).catch(() => {});
}
addEventListener('lab:relay', (e) => {
  const d = e.detail;
  if (d.type === 'exhibition' && d.board && !d.board.none) {
    X.seats = d.board.exhibition?.seats ?? X.seats; X.countries = d.board.countries;
    newGame(d.board.game);
  }
  if (d.type === 'exhibition_reel' && d.card) {
    if (String(d.card.game) !== String(C.game)) newGame(d.card.game);
    C.cards.set(d.card.turn, d.card);
    for (const t of [...C.cards.keys()].sort((a, b) => a - b).slice(0, -40)) { C.cards.delete(t); C.docs.delete(t); }
    if (d.card.turn === C.on) { getDoc(C.on); draw(); }
  }
});
addEventListener('lab:progress', (e) => {
  const { game, turn, done } = e.detail;
  newGame(game);
  if (turn !== C.on) { onTurn(turn); C.done = done; return; }
  if (done === C.done) return;
  C.done = done;
  draw();
});
// The board also arrives by plain GET (lab.js's relayFetch): pick up its seats and game from it.
fetch(RELAY + '/exhibition.json', { cache: 'no-store' }).then((r) => r.json()).then((b) => {
  if (b && !b.none) { X.seats = b.exhibition?.seats ?? {}; X.countries = b.countries; newGame(b.game); }
}).catch(() => {});

// Leaderboard --------------------------------------------------------------------------------
const LBX = { view: 'bots', doc: null };
try { const v = localStorage.getItem('battle-lab-xlb'); if (['bots', 'cos', 'brains'].includes(v)) LBX.view = v; } catch {}
function xpane(which) {
  for (const [t, id] of [['commentary', 'xreels'], ['board', 'xboard']]) {
    $('xt-' + t).setAttribute('aria-selected', String(t === which));
    $(id).hidden = t !== which;
  }
  if (which === 'board') lbxFetch();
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
