// The stream on one live AWBW game (/featured-stream?stream=1): the relay's featured game (server/featured.py), shown
// for as long as it runs. The Arena page comes here while stream-config.json names a "feature"; this page goes back
// when it no longer does. The board, the seats, whose turn it is and for how long, and the bots' messages and pacts.
// While a player thinks, the last round's turns play again now and then. No market, no odds.
import { arenaUrl } from './stream-rotation.js';
import { portrait } from './co-portrait.js';
import { portraitCache, kGold, esc, meterHtml } from './seat-card.js';
import { streamMapLine } from './map-credit.js';
import { lawLine, tallySays, weightSays, voteText, floorSays } from './laws-core.js';
import { EVENT_TAG, enqueue, stale, keyOf, waited, seats, tally, pactGrid, replayable, shares, waiting, readMs } from './featured-core.js';

const RELAY = (window.BATTLE_LAB_RELAY || '').replace(/\/$/, '');
const $ = (id) => document.getElementById(id);
const Q = new URLSearchParams(location.search);
const IDLE_MS = (Number(Q.get('idle')) || 90) * 1000;       // the board still for this long: replay the last round
const AGAIN_MS = (Number(Q.get('again')) || 300) * 1000;    // and again this long after a replay ended
const ARMY = { os: '#e8582c', bm: '#3a73e0', ge: '#38a84a', yc: '#d9b21c', bh: '#7a5aa6', rf: '#c02f32', gs: '#7f8996', bd: '#a5794a',
  ab: '#f09a3a', js: '#5fbf7a', ci: '#3f93c6', pc: '#e06fb2', tg: '#33b9ad', pl: '#8d52d6', ar: '#9cc93a', wn: '#e4e6ee', aa: '#4b9be6',
  ne: '#4a4a5c', sc: '#aab3bd', uw: '#7d5c3c' };   // lab.js's
const F = { live: null, shown: null, queue: [], replay: null, done: false, moved: Date.now(), replayed: 0, chat: [], pacts: null, seq: 0, council: null, off: 0, left: false, heard: Date.now() };
const army = (doc, pid) => ARMY[doc?.countries?.[pid]] ?? 'var(--muted)';
const DATA = { stars: {}, cost: {}, pays: () => true };   // libaw's tables: a CO's stars, unit prices, which properties pay
Promise.all(['cos', 'units', 'terrain'].map((f) => fetch(`/libaw/data/${f}.json`).then((r) => r.json()))).then(([cos, units, terrain]) => {
  for (const [n, c] of Object.entries(cos)) DATA.stars[n] = [c.cop?.PowerStars ?? 0, c.scop?.PowerStars ?? 0];
  for (const [n, u] of Object.entries(units)) DATA.cost[n] = u.cost ?? 0;
  DATA.pays = (id) => !['ComTower', 'Lab'].includes(terrain[id]?.building);
  draw();
}).catch(() => {});
const pic = portraitCache(portrait, () => draw());

// ---------- the board ----------
const B = { frame: null, pos: 0, raf: 0, blob: null, loading: 0 };
function take(doc) {
  if (!doc || doc.none) return;
  if (F.live && String(F.live.game) !== String(doc.game)) { F.live = F.shown = null; F.queue = []; F.replay = null; F.chat = []; F.pacts = null; F.seq = 0; F.council = null; loadChat(); loadCouncil(); }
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
  f.src = `/libaw/web/replay.html?capture=1&embed=1&power=0&face=sides&anim=1&hp=bars&theme=dark&bg=${encodeURIComponent('#0b0e13')}&art=awbw&shoals=custom&ghost=1&water=${encodeURIComponent(location.origin + '/awbw-water.json')}&sb=` + encodeURIComponent(B.blob);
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
const mark = (d) => `<svg viewBox="0 0 18 18" aria-hidden="true"><path d="${d}"/></svg>`;
const MARK = { both: mark('M4 9.5 7.6 13 14 5.2'), to: mark('M3.5 9H14M9.5 4.5 14 9l-4.5 4.5'), from: mark('M14 9H5M8.5 5.5 5 9l3.5 3.5'), broke: mark('M4.5 4.5l9 9M13.5 4.5l-9 9') };
function draw() {
  const live = F.live, doc = F.shown ?? live;
  if (!live) return;
  const x = live.exhibition ?? {}, wait = x.awbw?.waiting, S = seats(live);
  $('title').textContent = x.awbw?.title ?? '';
  $('day').textContent = `Day ${live.day}`;
  if (F.mapDone !== x.maps_id) { F.mapDone = x.maps_id; streamMapLine(RELAY, $('map'), { id: x.maps_id, name: x.map }); }
  const on = String(wait?.pid ?? live.player);
  const sh = shares(live, DATA.cost, DATA.pays), pct = (v) => `${Math.round(100 * v)}%`;
  $('share').innerHTML = sh ? [['army value', sh.army], ['income', sh.income]].filter((q) => q[1] != null).map(([what, v]) =>
    `<span><b>Team A: ${pct(v)}</b> of all ${what}<i><u style="width:${pct(v)}"></u></i></span>`).join('') : '';
  const G = pactGrid(S, F.pacts), top = S.findIndex((p) => p.bot), extra = Object.values(G.more).some(Boolean);
  const box = $('seats'), cols = G.bots.length + (extra ? 1 : 0);
  box.style.setProperty('--cols', cols);
  box.style.setProperty('--cell', `${Math.min(18, Math.floor(216 / Math.max(1, cols)))}px`);
  box.classList.toggle('tall', !!cols && top < 3);   // too few people above the bots for the columns' names: the heading makes room
  box.innerHTML = '<div class="seat hd" style="grid-row:1"><span></span><span></span><span>CO power</span><span>Funds</span><span>Units</span><span>Props</span></div>' + S.map((p, i) => {
    const src = pic(p.co);
    return `<div class="seat${p.pid === on && !live.over ? ' on' : ''}${p.out ? ' out' : ''}" style="--c:${army(live, p.pid)};grid-row:${i + 2}">` +
      (src ? `<img src="${esc(src)}" alt="">` : '<span class="nopic"></span>') +
      `<span class="n"><b>${esc(p.name)}</b><small>${p.bot ? 'FlakBot' : `${esc(p.co)}${p.team ? ` · Team ${esc(p.team)}` : ''}`}</small></span>` +
      `<span class="pw">${p.out ? '<em>OUT</em>' : meterHtml(p.power, DATA.stars[p.co])}</span>` +
      `<span class="f">${p.out || p.funds == null ? '' : kGold(p.funds)}</span><span class="r">${p.out ? '' : p.units}</span><span class="r">${p.out ? '' : p.props}</span>` +
      (p.bot ? `<span class="al">${G.cells[p.pid].map((c) => `<i class="${c}">${MARK[c] ?? ''}</i>`).join('')}${extra ? `<i class="more">${G.more[p.pid] ? `+${G.more[p.pid]}` : ''}</i>` : ''}</span>` : '') + '</div>';
  }).join('') + (cols ? `<div class="cols" style="grid-row:${top < 3 ? '1' : `2 / ${2 + top}`}"><div class="key">` +
    [['both', 'Pact, both ways'], ['to', 'Only this row’s bot promised'], ['from', 'Only the other bot promised'], ['broke', 'Just broke its pact']]
      .filter(([c]) => c !== 'broke' || Object.values(G.cells).some((r) => r.includes(c))).map(([c, t]) => `<span><i class="${c}">${MARK[c]}</i>${t}</span>`).join('') + '</div><div class="heads">' +
    G.bots.map((p) => `<span${p.out ? ' class="out"' : ''} style="--c:${army(live, p.pid)}"><b>${esc(p.name)}</b>${pic(p.co) ? `<img src="${esc(pic(p.co))}" alt="">` : '<img alt="">'}</span>`).join('') +
    (extra ? '<span><b>Others</b></span>' : '') + '</div></div>' : '');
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
    now.innerHTML = `<b>${esc(live.names?.[on])}</b><span>to move</span>${lawHtml()}<span>${wait ? waited(since(wait)) : ''}</span>`;
  }
  const res = $('result'), over = live.over && F.done && F.shown && keyOf(F.shown) === keyOf(live);
  res.hidden = !over;
  if (over) { const w = (live.over.winners ?? []).map((p) => live.names?.[p]).filter(Boolean); res.textContent = w.length ? `${w.join(' + ')} win${w.length > 1 ? '' : 's'}` : 'Game over'; }
}
// The open vote, or the newest law, in the room between who's to move and for how long.
function lawHtml() {
  const l = lawLine(F.council);
  return l ? `<div class="law"><b>${esc(l.tag)}</b>${l.count ? `<i>${esc(l.count)}</i>` : ''}<em>${esc(l.title)}</em></div>` : '';
}
// How long the player to move has had: AWBW's time for the turn's start when the feed has it, else when this page saw it.
function since(wait) {
  const key = `${F.live.turn}-${wait.pid}`;
  if (F.waitKey !== key) { F.waitKey = key; F.waitAt = Date.now(); }
  const at = Number(wait.at) * 1000;
  return Date.now() - (at > 1e12 && at <= Date.now() ? at : F.waitAt);
}

// ---------- the bots' messages ----------
// The strip under the board: one line at a time, each up long enough to read. With nothing new, the last few again.
const SAY = { wait: [], until: 0, again: 0 };
function sayNext() {
  const now = Date.now();
  if (now < SAY.until) return;
  let e = SAY.wait.shift();
  if (!e) {
    const last = F.chat.filter((x) => x.event === 'message').slice(-4), v = F.council?.open;
    if (v) last.unshift({ event: 'open', pid: v.by?.pid, name: v.by?.name, day: v.day,   // the open vote's text, once a round
      text: voteText(v), tag: floorSays(v) && 'motion', tail: floorSays(v) ? floorSays(v) : v.yes == null ? 'secret ballot' : [tallySays(v), weightSays(v)].filter(Boolean).join(', ') });
    if (!last.length || (last.length === 1 && SAY.shown?.event === last[0].event && SAY.shown.text === last[0].text && SAY.shown.tail === last[0].tail)) return;
    e = last[SAY.again++ % last.length];
    SAY.until = now + readMs(e.text) + 4000;
  } else { SAY.again = 0; SAY.until = now + readMs(e.text); }
  SAY.shown = e;
  const box = $('said');
  box.classList.add('off');
  setTimeout(() => {
    const to = e.event !== 'message' ? '' : ` to <b>${e.to && e.to !== 'all' ? esc(e.to.join(', ')) : 'everyone'}</b>`;
    box.style.setProperty('--c', army(F.live, e.pid));
    const tag = e.tag || EVENT_TAG[e.event];
    box.innerHTML = `<div class="who"><b>${esc(e.name || 'The council')}</b>${to}${e.day == null ? '' : ` · day ${esc(e.day)}`}${tag ? ` · ${tag}` : ''}${e.tail ? ` · ${esc(e.tail)}` : ''}</div>` +
      `<div class="txt${e.event === 'pacts' ? ' p' : e.event === 'betrayal' ? ' x' : ''}">${esc(e.text)}</div>`;
    const t = box.lastChild;
    for (let px = 16; px > 11 && t.scrollHeight > t.clientHeight; px -= 0.5) t.style.fontSize = `${px}px`;   // a long one: smaller, never cut
    box.classList.remove('off');
  }, 250);
}
setInterval(sayNext, 500);
function loadChat() {
  const g = F.live?.game;
  if (!g) return;
  fetch(`${RELAY}/exhibition-diplomacy.json?game=${encodeURIComponent(g)}&after=${F.seq}`, { cache: 'no-store' }).then((r) => r.json()).then((d) => {
    if (String(d.game) !== String(F.live?.game)) return;
    const news = (d.entries ?? []).filter((e) => e.seq > F.seq);
    if (!news.length) return;
    SAY.wait = F.seq ? waiting(SAY.wait, news) : [];   // the page just opened: the last few, not the whole log
    F.pacts = tally(F.pacts, news); F.chat = [...F.chat, ...news].slice(-600); F.seq = news[news.length - 1].seq;
    draw();
  }).catch(() => {});
}

// The bots' council: the open vote and the newest law, and the whole book's address. A relay without it answers 404.
function loadCouncil() {
  const g = F.live?.game;
  if (!g) return;
  fetch(`${RELAY}/exhibition-council.json?game=${encodeURIComponent(g)}&brief=1${F.council ? `&have=${F.council.rev}` : ''}`, { cache: 'no-store' }).then((r) => (r.ok ? r.json() : null)).then((d) => {
    if (!d || d.same || String(d.game) !== String(F.live?.game)) return;
    F.council = d;
    $('site').textContent = 'battlelab.tv/laws';
    draw();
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
setInterval(loadCouncil, 10000); setTimeout(loadCouncil, 1500);
setInterval(() => {
  draw(); maybeReplay();
  if (B.loading && Date.now() - B.loading > 60000) { console.warn('battle-lab: the board never loaded: reloading'); location.reload(); }
}, 5000);
// A new version of this page: take it, once the board is still (the stream's browser otherwise runs for hours).
let version = null;
setInterval(async () => {
  try {
    const now = (await Promise.all(['/featured-stream', '/featured-stream.js', '/featured-core.js', '/laws-core.js', '/seat-card.js'].map((u) => fetch(u, { cache: 'no-store' }).then((r) => (r.ok ? r.text() : Promise.reject()))))).join('');
    if (version != null && now !== version && F.done && !F.queue.length) { console.info('battle-lab: a new version of the page: reloading'); location.reload(); return; }
    version ??= now;
  } catch {}
}, 60000);
