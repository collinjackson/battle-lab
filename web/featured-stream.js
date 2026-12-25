// The stream on one live AWBW game (/featured-stream?stream=1): the relay's featured game (server/featured.py), shown
// for as long as it runs. The Arena page comes here while stream-config.json names a "feature"; this page goes back
// when it no longer does. The board, the seats, whose turn it is and for how long, and the bots' messages and pacts.
// While a player thinks, the last round's turns play again now and then. No market, no odds.
import { arenaUrl } from './stream-rotation.js';
import { portrait } from './co-portrait.js';
import { portraitCache, kGold, esc } from './seat-card.js';
import { streamMapLine } from './map-credit.js';
import { enqueue, stale, keyOf, waited, seats, alliances, replayable } from './featured-core.js';

const RELAY = (window.BATTLE_LAB_RELAY || '').replace(/\/$/, '');
const $ = (id) => document.getElementById(id);
const Q = new URLSearchParams(location.search);
const IDLE_MS = (Number(Q.get('idle')) || 90) * 1000;       // the board still for this long: replay the last round
const AGAIN_MS = (Number(Q.get('again')) || 300) * 1000;    // and again this long after a replay ended
const ARMY = { os: '#e8582c', bm: '#3a73e0', ge: '#38a84a', yc: '#d9b21c', bh: '#7a5aa6', rf: '#c02f32', gs: '#7f8996', bd: '#a5794a',
  ab: '#f09a3a', js: '#5fbf7a', ci: '#3f93c6', pc: '#e06fb2', tg: '#33b9ad', pl: '#8d52d6', ar: '#9cc93a', wn: '#e4e6ee', aa: '#4b9be6',
  ne: '#4a4a5c', sc: '#aab3bd', uw: '#7d5c3c' };   // lab.js's
const F = { live: null, shown: null, queue: [], replay: null, done: false, moved: Date.now(), replayed: 0, chat: [], seq: 0, off: 0, left: false, heard: Date.now() };
const army = (doc, pid) => ARMY[doc?.countries?.[pid]] ?? 'var(--muted)';
const pic = portraitCache(portrait, () => draw());

// ---------- the board ----------
const B = { frame: null, pos: 0, raf: 0, blob: null, loading: 0 };
function take(doc) {
  if (!doc || doc.none) return;
  if (F.live && String(F.live.game) !== String(doc.game)) { F.live = F.shown = null; F.queue = []; F.replay = null; F.chat = []; F.seq = 0; loadChat(); }
  if (stale(F.live, doc)) return;
  const grew = !F.live || keyOf(F.live) !== keyOf(doc) || (doc.steps?.length ?? 0) !== (F.live.steps?.length ?? 0) || (!!doc.over && !F.live.over);
  F.live = doc;
  if (grew) {
    F.moved = Date.now();
    if (F.replay) { F.replay = null; F.queue = []; show(doc, 0); }
    else if (F.shown && keyOf(F.shown) === keyOf(doc)) show(doc, B.pos);
    else if (!F.shown) show(doc, 1e9);
    else if (F.done) show(doc, 0);
    else F.queue = enqueue(F.queue, doc);
  }
  draw();
}
function show(doc, from) {
  F.shown = doc; F.done = false;
  $('msg').hidden = true;
  const r = B.frame?.contentWindow?.__replay;
  if (r?.ready && r.update) r.update(doc, from, { fade: 250 }).then(() => { if (F.shown === doc) play(from); }, () => fresh(doc, from));
  else fresh(doc, from);
  draw();
}
function fresh(doc, from) {
  const old = B.frame, f = document.createElement('iframe');
  if (B.blob) URL.revokeObjectURL(B.blob);
  B.blob = URL.createObjectURL(new Blob([JSON.stringify(doc)], { type: 'application/json' }));
  f.title = 'The game';
  f.src = `/libaw/web/replay.html?capture=1&embed=1&power=0&face=sides&pad=even&anim=1&hp=bars&theme=dark&bg=${encodeURIComponent('#0b0e13')}&art=awbw&shoals=custom&ghost=1&water=${encodeURIComponent(location.origin + '/awbw-water.json')}&sb=` + encodeURIComponent(B.blob);
  if (old) f.style.opacity = '0';
  f.onload = () => { f.style.opacity = '1'; setTimeout(() => old?.remove(), 300); if (B.frame === f) play(from); };
  $('board').insertBefore(f, $('result'));
  B.frame = f; B.pos = 0; B.loading = Date.now();
}
function play(from) {
  cancelAnimationFrame(B.raf);
  let last = 0; B.pos = from;
  const step = (now) => {
    const r = B.frame?.contentWindow?.__replay;
    if (r?.ready && r.duration != null) {
      B.loading = 0;
      const speed = (Number(F.shown?.exhibition?.anim_speed) || 1.5) * (F.queue.length ? 2.5 : 1);
      if (last) B.pos += (now - last) / 1000 * speed;
      last = now;
      B.pos = Math.min(B.pos, r.duration);
      try { r.renderAt(B.pos); } catch {}
      if (B.pos >= r.duration) { ended(); return; }
    }
    B.raf = requestAnimationFrame(step);
  };
  B.raf = requestAnimationFrame(step);
}
function ended() {
  F.done = true;
  if (F.replay) {
    const turns = F.replay;
    setTimeout(() => {
      if (F.replay !== turns) return;
      const next = turns.shift();
      if (next) show(next, 0);
      else { F.replay = null; F.replayed = Date.now(); show(F.live, 1e9); }
    }, 700);
  } else if (F.queue.length) {
    const next = F.queue.shift();
    setTimeout(() => show(F.queue.find((q) => keyOf(q) === keyOf(next)) ?? next, 0), 400);
  }
  draw();
}
// The last round again, while nothing happens.
async function maybeReplay() {
  const now = Date.now();
  if (F.replay || !F.done || !F.live || F.live.over || F.queue.length || now - F.moved < IDLE_MS || now - F.replayed < AGAIN_MS) return;
  F.replayed = now;
  try {
    const d = await (await fetch(RELAY + '/featured-turns.json', { cache: 'no-store' })).json();
    const turns = replayable(d.turns);
    if (!turns.length || !F.done || F.queue.length || Date.now() - F.moved < IDLE_MS) return;
    F.replay = turns;
    show(turns.shift(), 0);
  } catch {}
}

// ---------- the panels ----------
function draw() {
  const live = F.live, doc = F.shown ?? live;
  if (!live) return;
  const x = live.exhibition ?? {}, wait = x.awbw?.waiting, S = seats(live);
  $('title').textContent = x.awbw?.title ?? '';
  $('day').textContent = `Day ${live.day}`;
  if (F.mapDone !== x.maps_id) { F.mapDone = x.maps_id; streamMapLine(RELAY, $('map'), { id: x.maps_id, name: x.map }); }
  const al = alliances(F.chat);
  const on = String(wait?.pid ?? live.player);
  $('seats').innerHTML = '<div class="seat hd"><span></span><span></span><span class="r">Pacts</span><span class="r">Funds</span><span class="r">Units</span><span class="r">Props</span></div>' + S.map((p) => {
    const src = pic(p.co);
    return `<div class="seat${p.pid === on && !live.over ? ' on' : ''}${p.out ? ' out' : ''}" style="--c:${army(live, p.pid)}">` +
      (src ? `<img src="${esc(src)}" alt="">` : '<span class="nopic"></span>') +
      `<span class="n"><b>${esc(p.name)}</b><small>${p.bot ? 'FlakBot' : `${esc(p.co)}${p.team ? ` · Team ${esc(p.team)}` : ''}`}</small></span>` +
      `<span class="al">${p.out ? '' : (al[p.pid] ?? []).map((q) => `<i style="background:${army(live, q)}"></i>`).join('')}</span>` +
      `<span class="f">${p.out || p.funds == null ? '' : kGold(p.funds)}</span><span class="r">${p.out ? '' : p.units}</span><span class="r">${p.out ? '' : p.props}</span></div>`;
  }).join('');
  const now = $('now');
  if (F.replay) {
    now.style.setProperty('--c', army(doc, doc.player));
    now.innerHTML = `<span>Replay, day ${esc(doc.day)}:</span><b>${esc(doc.names?.[doc.player])}</b>` + (wait ? `<span>${esc(live.names?.[wait.pid])} to move, ${waited(since(wait))}</span>` : '');
  } else if (live.over) now.innerHTML = '<b>Game over</b>';
  else if (!F.done && doc !== live) {
    now.style.setProperty('--c', army(doc, doc.player));
    now.innerHTML = `<b>${esc(doc.names?.[doc.player])}</b>`;
  } else {
    now.style.setProperty('--c', army(live, on));
    now.innerHTML = `<b>${esc(live.names?.[on])}</b><span>to move</span><span>${wait ? waited(since(wait)) : ''}</span>`;
  }
  const res = $('result'), over = live.over && F.done && F.shown && keyOf(F.shown) === keyOf(live);
  res.hidden = !over;
  if (over) { const w = (live.over.winners ?? []).map((p) => live.names?.[p]).filter(Boolean); res.textContent = w.length ? `${w.join(' + ')} win${w.length > 1 ? '' : 's'}` : 'Game over'; }
}
// How long the player to move has had: AWBW's time for the turn's start when the feed has it, else when this page saw it.
function since(wait) {
  const key = `${F.live.turn}-${wait.pid}`;
  if (F.waitKey !== key) { F.waitKey = key; F.waitAt = Date.now(); }
  const at = Number(wait.at) * 1000;
  return Date.now() - (at > 1e12 && at <= Date.now() ? at : F.waitAt);
}

// ---------- the bots' messages ----------
function drawChat() {
  const colour = (pid) => army(F.live, pid);
  $('chat').innerHTML = F.chat.slice(-14).reverse().filter((e) => e.event !== 'result').map((e) => {
    const to = e.to && e.to !== 'all' ? ` to <b>${esc(e.to.join(', '))}</b>` : '';
    return e.event === 'message' ? `<div class="m" style="--c:${colour(e.pid)}"><small><b>${esc(e.name)}</b>${to} · day ${esc(e.day)}</small>${esc(e.text)}</div>`
      : `<div class="m ${e.event === 'betrayal' ? 'x' : 'p'}" style="--c:${colour(e.pid)}">${esc(e.text)}</div>`;
  }).join('');
}
function loadChat() {
  const g = F.live?.game;
  if (!g) return;
  fetch(`${RELAY}/exhibition-diplomacy.json?game=${encodeURIComponent(g)}&after=${F.seq}`, { cache: 'no-store' }).then((r) => r.json()).then((d) => {
    if (String(d.game) !== String(F.live?.game)) return;
    const news = (d.entries ?? []).filter((e) => e.seq > F.seq);
    if (!news.length) return;
    F.chat = [...F.chat, ...news].slice(-600); F.seq = news[news.length - 1].seq;
    drawChat(); draw();
  }).catch(() => {});
}

// ---------- the feed, and leaving ----------
let ws = null;
function connect() {
  try { ws = new WebSocket((RELAY ? RELAY.replace(/^http/, 'ws') : (location.protocol === 'https:' ? 'wss://' : 'ws://') + location.host) + '/ws?feature=1'); } catch { setTimeout(connect, 5000); return; }
  const s = ws;
  s.onmessage = (e) => { let d; try { d = JSON.parse(e.data); } catch { return; } F.heard = Date.now(); if (d.type === 'featured') take(d.board); };
  s.onclose = () => { if (ws === s) setTimeout(connect, 5000); };
}
// The relay's switch: off (or no such game) at two checks in a row, back to the Arena. A relay that doesn't
// answer changes nothing. This poll also covers a socket that has gone quiet (after a relay deploy).
async function check() {
  let cfg;
  try { const r = await fetch(RELAY + '/stream-config.json', { cache: 'no-store' }); if (!r.ok) return; cfg = await r.json(); } catch { return; }
  F.off = cfg.feature ? 0 : F.off + 1;
  if (F.off >= 2 && !F.left) { F.left = true; console.info('battle-lab: featured game: off, back to the Arena'); location.replace(arenaUrl(location.search)); return; }
  if (!cfg.feature) return;
  try {
    const d = await (await fetch(RELAY + '/featured.json', { cache: 'no-store' })).json();
    const had = F.live;
    take(d);
    if (had && F.live !== had && Date.now() - F.heard > 60000) ws?.close();   // the socket missed it
  } catch {}
}
connect(); check();
setInterval(check, 20000);
setInterval(loadChat, 10000); setTimeout(loadChat, 1500);
setInterval(() => {
  draw(); maybeReplay();
  if (B.loading && Date.now() - B.loading > 60000) { console.warn('battle-lab: the board never loaded: reloading'); location.reload(); }
}, 5000);
