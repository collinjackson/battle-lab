// The exhibition page: a bot game played off AWBW, live (the relay's external game feed). The
// board, sound, settings and cards are lab.js's, shared with the Battleground page; this adds the
// seat panel (compact, by team, following the seat to move), the bots' team chat (both teams,
// each line shown when the board reaches the moves it talks about) and the bots' leaderboard.
import { hooks, ARMY, COS, esc, gold, codeOf, RELAY } from './lab.js';

const $ = (id) => document.getElementById(id);
const X = { seats: {}, game: null, lines: [], at: { game: null, turn: 0, done: 0 }, team: '' };
try { X.team = localStorage.getItem('battle-lab-xteam') || ''; } catch {}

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
        `<span class="sw"></span><small class="no">${p.seat}</small>` +
        `<span class="name">${esc(p.username)}</span><span class="tag">${esc(p.engine)}</span><span class="co">${esc(COS[p.coId] ?? '')}</span>` +
        `<span class="stats">${gold(p.funds)} · ${p.unitCount} units · ${gold(p.income)}/day</span></div>`);
    }
  }
  panel.innerHTML = html.join('');
  if (stats?.currentTurnPid !== follow.last) { follow.last = stats?.currentTurnPid; follow.moved = true; }
  keepInView();
};

// Team chat ----------------------------------------------------------------------------------
const showable = (l) => String(l.game) === String(X.at.game)
  && (l.turn < X.at.turn || (l.turn === X.at.turn && l.step <= X.at.done));
function drawChat() {
  const log = $('xlog');
  const near = log.scrollHeight - log.scrollTop - log.clientHeight < 40;
  const lines = X.lines.filter((l) => showable(l) && (!X.team || l.team === X.team));
  log.innerHTML = lines.slice(-200).map((l) => {
    const army = ARMY[codeOf(l.pid, l.country)] ?? 'var(--muted)';
    const tag = X.seats[l.pid]?.engine ?? '';
    return `<li style="--army:${army}"><span class="who"><i class="sw"></i><b>${esc(l.name)}</b>` +
      `${tag ? `<span class="tag">${esc(tag)}</span>` : ''}<small>Team ${esc(l.team)} · day ${l.day}</small></span>` +
      `<span class="said">${esc(l.text)}</span></li>`;
  }).join('') || '<li class="empty">No team chat yet.</li>';
  if (near) log.scrollTop = log.scrollHeight;
}
for (const b of $('xteams').children) {
  b.setAttribute('aria-pressed', String(b.dataset.t === X.team));
  b.onclick = () => {
    X.team = b.dataset.t;
    for (const c of $('xteams').children) c.setAttribute('aria-pressed', String(c === b));
    try { localStorage.setItem('battle-lab-xteam', X.team); } catch {}
    drawChat();
  };
}
function newGame(game) {
  if (String(game) === String(X.game)) return;
  X.game = game; X.lines = [];
  fetchChat();
}
function fetchChat() {
  fetch(RELAY + '/exhibition-chat.json', { cache: 'no-store' }).then((r) => r.json()).then((d) => {
    if (String(d.game) !== String(X.game)) return;
    const have = new Set(X.lines.map((l) => `${l.turn}:${l.step}:${l.pid}:${l.text}`));
    for (const l of d.lines ?? []) if (!have.has(`${l.turn}:${l.step}:${l.pid}:${l.text}`)) X.lines.push(l);
    X.lines.sort((a, b) => a.turn - b.turn || a.step - b.step);
    drawChat();
  }).catch(() => {});
}
addEventListener('lab:relay', (e) => {
  const d = e.detail;
  if (d.type === 'exhibition' && d.board && !d.board.none) {
    X.seats = d.board.exhibition?.seats ?? X.seats; X.countries = d.board.countries;
    newGame(d.board.game);
  }
  if (d.type === 'exhibition_chat' && d.line) {
    if (String(d.line.game) !== String(X.game)) newGame(d.line.game);
    X.lines.push(d.line);
    drawChat();
  }
});
addEventListener('lab:progress', (e) => {
  const { game, turn, done } = e.detail;
  X.at = { game, turn, done };
  newGame(game);
  drawChat();
});
// The board also arrives by plain GET (lab.js's relayFetch): pick up its seats and game from it.
fetch(RELAY + '/exhibition.json', { cache: 'no-store' }).then((r) => r.json()).then((b) => {
  if (b && !b.none) { X.seats = b.exhibition?.seats ?? {}; X.countries = b.countries; newGame(b.game); }
}).catch(() => {});

// Leaderboard --------------------------------------------------------------------------------
const LBX = { view: 'bots', doc: null };
try { const v = localStorage.getItem('battle-lab-xlb'); if (['bots', 'cos', 'engines'].includes(v)) LBX.view = v; } catch {}
function xpane(which) {
  for (const [t, id] of [['chat', 'xchat'], ['board', 'xboard']]) {
    $('xt-' + t).setAttribute('aria-selected', String(t === which));
    $(id).hidden = t !== which;
  }
  if (which === 'board') lbxFetch();
  try { localStorage.setItem('battle-lab-xpane', which); } catch {}
}
$('xt-chat').onclick = () => xpane('chat');
$('xt-board').onclick = () => xpane('board');
try { if (localStorage.getItem('battle-lab-xpane') === 'board') xpane('board'); } catch {}
const pct = (w, g) => (g ? `${Math.round((100 * w) / g)}%` : '');
function lbxDraw() {
  for (const b of $('xlb-views').children) b.setAttribute('aria-pressed', String(b.dataset.v === LBX.view));
  const d = LBX.doc, head = $('xlb').tHead, body = $('xlb').tBodies[0];
  $('xlbh').textContent = d ? `${d.games} game${d.games === 1 ? '' : 's'} played` : 'Leaderboard';
  const row = (cells) => `<tr>${cells.join('')}</tr>`;
  if (LBX.view === 'bots') {
    head.innerHTML = '<tr><th>#</th><th>Bot</th><th class="brain">Brain</th><th class="num narrow">Games</th><th class="num narrow">Won</th><th class="num">Rating</th></tr>';
    body.innerHTML = (d?.bots ?? []).map((b, i) => row([`<td>${i + 1}</td>`,
      `<td class="who"><b>${esc(b.name)}</b>${b.provisional ? ' <small class="new" title="Fewer than 10 games">new</small>' : ''}<small class="co">${esc(b.co)}</small></td>`,
      `<td class="brain"><span class="tag">${esc(b.engine)}</span></td>`, `<td class="num">${b.games}</td>`,
      `<td class="num" title="${b.wins} won">${pct(b.wins, b.games)}</td>`, `<td class="num">${b.rating.toFixed(1)}</td>`])).join('')
      || '<tr><td colspan="6" class="empty">No finished games yet.</td></tr>';
  } else if (LBX.view === 'cos') {
    head.innerHTML = '<tr><th>CO</th><th class="num narrow">Bots</th><th class="num narrow">Games</th><th class="num narrow">Won</th><th class="num">Avg rating</th></tr>';
    body.innerHTML = (d?.cos ?? []).map((c) => row([`<td>${esc(c.co)}</td>`, `<td class="num">${c.bots}</td>`, `<td class="num">${c.games}</td>`,
      `<td class="num" title="${c.wins} won">${pct(c.wins, c.games)}</td>`, `<td class="num">${c.rating.toFixed(1)}</td>`])).join('')
      || '<tr><td colspan="5" class="empty">No finished games yet.</td></tr>';
  } else {
    head.innerHTML = '<tr><th>Bot</th><th class="brain">Brain</th><th class="num narrow">Games</th><th class="num narrow">Won</th></tr>';
    body.innerHTML = (d?.engines ?? []).map((e) => row([`<td class="who">${esc(e.name)}</td>`, `<td class="brain"><span class="tag">${esc(e.engine)}</span></td>`,
      `<td class="num">${e.games}</td>`, `<td class="num" title="${e.wins} won">${pct(e.wins, e.games)}</td>`])).join('')
      || '<tr><td colspan="4" class="empty">Not enough games yet.</td></tr>';
  }
}
for (const b of $('xlb-views').children) b.onclick = () => { LBX.view = b.dataset.v; try { localStorage.setItem('battle-lab-xlb', LBX.view); } catch {} lbxDraw(); };
function lbxFetch() {
  fetch(RELAY + '/exhibition-leaderboard.json', { cache: 'no-store' }).then((r) => r.json()).then((d) => { LBX.doc = d; lbxDraw(); }).catch(() => lbxDraw());
}
setInterval(() => { if (!$('xboard').hidden) lbxFetch(); }, 60000);
lbxDraw();
