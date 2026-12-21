// The stream's tournament mode (/tourney-stream?stream=1): a tournament's live AWBW games, live (no delay),
// on the 24/7 stream while stream-config.json names the tournament (server/tournament_stream.py). The relay's
// /tournament-stream.json says which games are live and which to show; each live game is followed through
// the relay's /awbw-live/<id> socket (one shared AWBW connection per game, closed when nobody watches; fog
// games refused), so the relay also has every live game's board for its odds. Back to the Arena when no game
// is live or the switch is off. A finished game's result shows once, never looped as if live.
// The model desk's picks (POST /stream-picks) show beside the board. Nothing here touches Battleground.
import { chooseGame, tourneyLive, arenaUrl } from './stream-rotation.js';

const RELAY = (window.BATTLE_LAB_RELAY || '').replace(/\/$/, '');
const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const ARMY = { os: '#e8582c', bm: '#3a73e0', ge: '#38a84a', yc: '#d9b21c', bh: '#7a5aa6', rf: '#c02f32', gs: '#7f8996', bd: '#a5794a',
  ab: '#f09a3a', js: '#5fbf7a', ci: '#3f93c6', pc: '#e06fb2', tg: '#33b9ad', pl: '#8d52d6', ar: '#9cc93a', wn: '#e4e6ee', aa: '#4b9be6',
  ne: '#4a4a5c', sc: '#aab3bd', uw: '#7d5c3c' };   // lab.js's
const T = { doc: null, cur: null, shownOver: new Set(), socks: new Map(), turns: new Map(), picks: [], left: false };
try { for (const g of JSON.parse(sessionStorage.getItem('battle-lab-tourney-shown') || '[]')) T.shownOver.add(String(g)); } catch {}
const k = (n) => (n >= 1000 ? `${(n / 1000).toFixed(n >= 10000 ? 0 : 1)}k` : String(n ?? 0));

// ---------- the live games' sockets ----------
function follow(gid) {
  if (T.socks.has(gid)) return;
  const url = (RELAY ? RELAY.replace(/^http/, 'ws') : (location.protocol === 'https:' ? 'wss://' : 'ws://') + location.host) + '/awbw-live/' + gid;
  let ws;
  try { ws = new WebSocket(url); } catch { return; }
  const s = { ws, status: 'Connecting to AWBW…', ended: false };
  T.socks.set(gid, s);
  ws.onmessage = (e) => {
    let d; try { d = JSON.parse(e.data); } catch { return; }
    if (d.type === 'game') { T.turns.set(gid, d.game.turns || []); s.meta = d.game.meta; }
    else if (d.type === 'turns') { const t = T.turns.get(gid) || []; t.splice(d.from, t.length - d.from, ...d.turns); T.turns.set(gid, t); }
    else if (d.type === 'status') s.status = d.message;
    else if (d.type === 'over') { s.ended = true; s.over = d.over; }
    else if (d.type === 'not_live' || d.type === 'error' || d.type === 'finished') { s.ended = true; s.status = d.message || 'This game has ended.'; }
    if (String(gid) === String(T.cur?.game)) show();
  };
  ws.onclose = () => { if (T.socks.get(gid) === s) { T.socks.delete(gid); if (!s.ended) setTimeout(() => wanted(gid) && follow(gid), 10000); } };
}
const wanted = (gid) => (T.doc?.games || []).some((g) => String(g.awbw) === String(gid) && !g.over);
function unfollow(gid) { const s = T.socks.get(gid); T.socks.delete(gid); try { s?.ws.close(); } catch {} }

// ---------- the board ----------
const B = { key: '', frame: null, pos: 0, raf: 0, blob: null };
function boardDoc(gid) { const t = T.turns.get(String(gid)); return t?.length ? t[t.length - 1] : null; }
function show() {
  const gid = T.cur?.game;
  const doc = gid != null && boardDoc(gid);
  if (!doc) {
    $('msg').hidden = false;
    $('msg').textContent = T.socks.get(String(gid))?.status || (gid ? 'Loading the game from AWBW…' : 'Waiting for a live game…');
    B.frame?.remove(); B.frame = null; B.key = '';
    return;
  }
  $('msg').hidden = true;
  const key = `${doc.game}-${doc.turn}`;
  if (B.blob) URL.revokeObjectURL(B.blob);
  B.blob = URL.createObjectURL(new Blob([JSON.stringify(doc)], { type: 'application/json' }));
  const r = B.frame?.contentWindow?.__replay;
  const same = key === B.key;
  B.key = key;
  if (r?.ready && r.update) {   // in place: a new turn from its start, the same turn from where it was
    const from = same ? B.pos : 0;
    r.update(doc, from, { fade: 250 }).then(() => play(from), () => fresh(doc));
  } else fresh(doc);
  draw();
}
function fresh(doc) {
  const old = B.frame;
  const f = document.createElement('iframe');
  f.title = 'Tournament game';
  f.src = `/libaw/web/replay.html?capture=1&embed=1&power=0&face=sides&pad=even&anim=1&hp=bars&theme=dark&bg=${encodeURIComponent('#0b0e13')}&art=awbw&shoals=custom&ghost=1&water=${encodeURIComponent(location.origin + '/awbw-water.json')}&sb=` + encodeURIComponent(B.blob);
  if (old) f.style.opacity = '0';
  f.onload = () => { f.style.opacity = '1'; setTimeout(() => old?.remove(), 300); play(doc.live ? 1e9 : 0); };
  $('board').insertBefore(f, $('result'));
  B.frame = f; B.pos = 0;
}
// The turn plays once at its own pace (a turn being played live opens on its latest state), then holds.
function play(from) {
  cancelAnimationFrame(B.raf);
  let last = 0; B.pos = from;
  const step = (now) => {
    const r = B.frame?.contentWindow?.__replay;
    if (r?.ready && r.duration != null) {
      if (last) B.pos += (now - last) / 1000;
      last = now;
      B.pos = Math.min(B.pos, r.duration);
      try { r.renderAt(B.pos); } catch {}
      if (B.pos >= r.duration) return;
    }
    B.raf = requestAnimationFrame(step);
  };
  B.raf = requestAnimationFrame(step);
}

// Text on a colored bar: dark on light army colors (White Nile, Yellow Comet...), white on dark ones.
const ink = (hex) => { const n = parseInt(String(hex).replace('#', ''), 16); if (Number.isNaN(n)) return '#fff';
  const [r, g, b] = [n >> 16 & 255, n >> 8 & 255, n & 255].map((c) => { c /= 255; return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4; });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b > 0.3 ? '#111' : '#fff'; };
// ---------- the overlay ----------
function draw() {
  const d = T.doc, g = (d?.games || []).find((x) => String(x.awbw) === String(T.cur?.game));
  $('tname').textContent = d?.name || 'Tournament';
  const doc = g && boardDoc(g.awbw);
  const color = (name) => { if (!doc) return null; const pid = Object.keys(doc.names || {}).find((p) => String(doc.names[p]).toLowerCase() === String(name).toLowerCase()); return ARMY[doc.countries?.[pid]] || null; };
  const toMove = doc ? String(doc.names?.[doc.player] ?? '').toLowerCase() : '';
  $('match').textContent = g ? g.players.map((p) => `${p.name}${p.co ? ` (${p.co})` : ''}`).join(' vs ') : '';
  $('meta').textContent = g ? [g.day ? `Day ${g.day}` : null, g.tier, g.map].filter(Boolean).join(' · ') : '';
  const low = (o) => Object.fromEntries(Object.entries(o || {}).map(([n, v]) => [n.toLowerCase(), v]));
  const board = low(g?.board), odds = low(g?.odds);
  $('seats').innerHTML = g ? g.players.map((p) => {
    const b = board[p.name.toLowerCase()];
    return `<div class="seat${toMove === p.name.toLowerCase() ? ' on' : ''}" style="--c:${color(p.name) || 'var(--muted)'}"><b>${esc(p.name)}</b><span class="co">${esc(p.co || b?.co || '')}</span>` +
      (b ? `<div class="nums"><span><small>Funds</small>${k(b.funds)}</span><span><small>Army</small>${k(b.army)}</span><span><small>Units</small>${b.units}</span><span><small>Props</small>${b.props}</span></div>` +
        `<div class="pw">${esc(b.power || '')}</div>` : '') + '</div>';
  }).join('') : '';
  $('odds').innerHTML = g && Object.keys(odds).length ? `<p class="h">Chance to win · Battle Lab's board model</p><div class="bar">` + g.players.map((p) => {
    const v = odds[p.name.toLowerCase()] ?? 0;
    const bg = color(p.name) || '#555';
    return `<i style="width:${(100 * v).toFixed(1)}%;background:${bg};color:${ink(bg)}">${v >= 0.12 ? Math.round(100 * v) + '%' : ''}</i>`;
  }).join('') + '</div>' : '';
  const picks = T.picks.filter((x) => x.game === String(g?.awbw)).flatMap((x) => x.picks);
  $('picks').innerHTML = picks.length ? `<p class="h">The AI desk's picks</p>` + picks.map((x) =>
    `<div class="pick" style="border-left:4px solid ${color(x.side) || 'var(--line)'}"><b>${esc(x.label)}</b>: ${esc(x.side)}${x.reason ? `<div class="note">“${esc(x.reason)}”</div>` : ''}</div>`).join('') : '';
  const others = (d?.games || []).filter((x) => String(x.awbw) !== String(g?.awbw) && !x.over);
  $('others').innerHTML = others.length ? `<p class="h">Also live</p>` + others.map((x) => `<div>${esc(x.players.map((p) => p.name).join(' vs '))}${x.day ? ` · day ${x.day}` : ''}</div>`).join('') : '';
  const res = $('result');
  if (g?.over) {
    res.hidden = false;
    res.innerHTML = g.winner ? `${esc(g.winner)} wins<small>${esc(g.players.map((p) => p.name).join(' vs '))}${g.day ? ` · day ${g.day}` : ''}</small>` : 'Game over';
  } else res.hidden = true;
}

// ---------- what to show ----------
function leave(why) {
  if (T.left) return;
  T.left = true;
  console.info('battle-lab: tournament stream: back to the Arena:', why);
  for (const gid of [...T.socks.keys()]) unfollow(gid);
  setTimeout(() => location.replace(arenaUrl(location.search)), 300);
}
async function tick() {
  let d;
  try { d = await (await fetch(RELAY + '/tournament-stream.json', { cache: 'no-store' })).json(); } catch { return; }
  T.doc = d;
  const now = Date.now();
  if (!d.on || d.fog) return leave(d.on ? 'fog tournament' : 'switched off');
  for (const g of d.games || []) if (!g.over) follow(String(g.awbw));
  for (const gid of [...T.socks.keys()]) if (!wanted(gid) && String(gid) !== String(T.cur?.game)) unfollow(gid);
  const cg = (d.games || []).find((g) => String(g.awbw) === String(T.cur?.game));
  if (cg?.over && T.cur.overAt == null) T.cur.overAt = now;
  const next = chooseGame(d, T.cur, now, T.shownOver);
  if (T.cur && cg?.over && String(next) !== String(T.cur.game)) {   // its result has had the screen: never again
    T.shownOver.add(String(T.cur.game));
    try { sessionStorage.setItem('battle-lab-tourney-shown', JSON.stringify([...T.shownOver].slice(-50))); } catch {}
    unfollow(String(T.cur.game));
  }
  if (next == null) {
    T.idleSince ??= now;
    if (!tourneyLive(d) || now - T.idleSince > 120000) return leave('no live game');
  } else T.idleSince = null;
  if (next == null) { /* waiting */ }
  else if (String(next) !== String(T.cur?.game)) { T.cur = { game: String(next), since: now, overAt: null }; B.key = ''; loadPicks(); show(); }
  draw();
}
function loadPicks() {
  const gid = T.cur?.game;
  if (!gid) return;
  fetch(RELAY + '/stream-picks.json?game=' + encodeURIComponent(gid), { cache: 'no-store' }).then((r) => r.json())
    .then((d) => { T.picks = [{ game: gid, picks: d.picks || [] }]; draw(); }).catch(() => {});
}
setInterval(() => { const d = new Date(); $('clock').textContent = d.toUTCString().slice(17, 22) + ' UTC'; }, 1000);
tick(); setInterval(tick, 10000);
setInterval(loadPicks, 20000);
