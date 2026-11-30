// Battle Lab's pages share this script: the libaw board, sound, settings, theme and the player
// cards. index.html is the Battleground game (Twitch chat, market, leaderboards); exhibition.html
// is a bot game played off AWBW (seats and commentary, js in exhibition.js). <body data-page> says which.
import { Sound, themeURL, stepSounds } from './sound.js';
export const RELAY = (window.BATTLE_LAB_RELAY || '').replace(/\/$/, '');   // the relay (Cloud Run); '' = this server
const $ = (id) => document.getElementById(id);
// What a page adds: hooks.players(players, stats) draws the seat panel itself.
export const hooks = { players: null };
export const PAGE = document.body.dataset.page || 'battleground';
const EXHIB = PAGE === 'exhibition';
const ARENA_SPEED = 1.5;   // the Arena's playback speed (bot games: the runner paces its feed to it)
// The parts both pages draw the same: sound and settings in the header, the board's frame.
const CONTROLS = `      <button id="speaker" class="icon speaker" aria-pressed="false" aria-label="Sound" title="Sound off"><svg width="18" height="18" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M11 5 6 9H2v6h4l5 4V5z" fill="currentColor"/><line x1="23" y1="9" x2="17" y2="15"/><line x1="17" y1="9" x2="23" y2="15"/></svg></button>
      <span class="gear"><button id="gear" class="icon" aria-haspopup="true" aria-expanded="false" aria-label="Settings" title="Settings"><svg width="18" height="18" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z"/></svg></button>
        <div class="menu" id="menu" hidden>
          <div class="mtabs" role="tablist">
            <button role="tab" data-pane="look" aria-selected="true">Board</button>
            <button role="tab" data-pane="moves" aria-selected="false">Input</button>
            <button role="tab" data-pane="sound" aria-selected="false">Sound</button>
          </div>
          <div class="pane" data-pane="look">
          <label class="row">Theme <select id="s-theme"><option value="auto">Auto</option><option value="light">Light</option><option value="dark">Dark</option></select></label>
          <hr style="border:0;border-top:1px solid var(--line);margin:2px 0">
          <label class="row">Tileset <select id="s-art"><option value="awbw">AWBW</option><option value="libaw">libaw</option></select></label>
          <label class="row">Animate <input type="checkbox" id="s-anim"></label>
          <label class="row">Shoals <select id="s-shoals"><option value="custom">Custom</option><option value="classic">Classic</option></select></label>
          <label class="row">HP bars <input type="checkbox" id="s-hp"></label>
          <label class="row">Follow the action <input type="checkbox" id="s-camera"></label>
          <p class="hint">Drawn by <a href="https://github.com/collinjackson/libaw">libaw</a>'s replay viewer; these are its settings.</p>
          </div>
          <div class="pane" data-pane="moves" hidden>
          <label class="row">Ghost Input <input type="checkbox" id="s-ghost"></label>
          <p class="hint">A cursor plays each move as the player made it: the unit's range, the arrow along its path, its menu, and for an attack its targets. Inspired by <a href="https://greasyfork.org/en/scripts/604828-awbw-ghost-input">AWBW Ghost Input</a> by onetrickwolf, which does this live on AWBW.</p>
          <label class="row">Terrain info <input type="checkbox" id="s-tip"></label>
          <p class="hint">Hovering or tapping a tile shows the unit on it and its terrain, with defence stars.</p>
          </div>
          <div class="pane" data-pane="sound" hidden>
          <label class="row">Sound <input type="checkbox" id="s-sound"></label>
          <label class="row">Music volume <input type="range" id="s-music" min="0" max="1" step="0.05"></label>
          <label class="row">Effects volume <input type="range" id="s-sfx" min="0" max="1" step="0.05"></label>
          <label class="row">Music <select id="s-game"><option value="DS">Dual Strike</option><option value="AW2">Advance Wars 2</option><option value="cc0-march">CC0: March</option><option value="cc0-retro">CC0: Retro</option></select></label>
          <label class="row">Effects <select id="s-effects"><option value="game">AWBW Music Player</option><option value="cc0">CC0</option></select></label>
          <p class="hint">Dual Strike, Advance Wars 2 and the Music Player's effects are as in <a href="https://greasyfork.org/en/scripts/518170-improved-awbw-music-player">Improved AWBW Music Player</a> by DeveloperJose and _twiggy; that audio loads from its author's site. The CC0 music (Zane Little, Juhani Junkala, Wolfgang, via OpenGameArt) and effects (<a href="https://kenney.nl">Kenney</a>) are this page's own. Volume at 0 turns either off.</p>
          </div>
        </div></span>
    `;
const VIEW = `<div class="view" id="view-board"><div class="cutin" id="cutin" aria-live="polite"><div class="band"><img alt=""><div class="pw"><small></small><span></span></div></div></div><div class="gameover" id="gameover" hidden><div><small>Game over</small><span></span></div></div><div class="msg" id="boardmsg">Loading the board…</div><div class="unmute" id="unmute" hidden aria-live="polite"><svg width="56" height="56" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M11 5 6 9H2v6h4l5 4V5z" fill="currentColor"/><line x1="23" y1="9" x2="17" y2="15"/><line x1="17" y1="9" x2="23" y2="15"/></svg><span>Click to unmute</span></div></div>`;
if ($('controls') && !$('controls').children.length) $('controls').innerHTML = CONTROLS;
if ($('stage') && !$('view-board')) $('stage').insertAdjacentHTML('beforeend', VIEW);
const CHANNEL = 'awbwbattleground';
const BG = 'https://api.awbwbg.otw.gg';
const host = location.hostname;
export const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
export const gold = (n) => Math.round(n).toLocaleString();
const signed = (n) => `<span class="${n > 0 ? 'up' : n < 0 ? 'down' : ''}">${n > 0 ? '+' : n < 0 ? '−' : ''}${gold(Math.abs(n))}</span>`;

// Twitch: chat beside the board (Twitch's embeds need parent=<this host>); the stream itself is a
// link in the header.
// Theme: Auto (the system's), Light or Dark, per browser. It colours the page around the board,
// the board's margins (white or near black) and Twitch's chat.
const isDark = () => document.documentElement.dataset.theme === 'dark' || (document.documentElement.dataset.theme !== 'light' && matchMedia('(prefers-color-scheme: dark)').matches);
// The board's own shape (libaw sets it on its SVG: the map plus its headroom), so on a phone the
// stage is sized to it instead of a fixed box with blank bands above and below a wide map.
function boardShape(f) {
  const svg = f.contentDocument?.getElementById('board');
  if (!svg) return;
  const set = () => { if (f.classList.contains('leaving')) return; const ar = svg.style.aspectRatio; if (ar) $('stage').style.setProperty('--board-ar', ar); };
  set();
  new MutationObserver(set).observe(svg, { attributes: true, attributeFilter: ['style'] });
}
function boardBackground() {
  const doc = document.querySelector('#view-board iframe:not(.leaving)')?.contentDocument;
  if (doc?.body) for (const e of [doc.documentElement, doc.body, doc.querySelector('.screen')]) if (e) e.style.background = getComputedStyle(document.documentElement).getPropertyValue('--board');
}
// Your own copy (the relay run with GAME=<id>): which game, or null on Battleground's.
let own = window.BATTLE_LAB_GAME ? String(window.BATTLE_LAB_GAME) : null;
// The exhibition page follows the relay's external game feed (bot games played off AWBW, live),
// as for a single followed game (own), without AWBW links.
if (EXHIB) own = 'exhibition';
// Twitch disables chatting for the channel's owner and mods while its chat is out of sight
// ("obscured by another element"), and a hidden pane counts. So the chat is only in the page while
// its pane shows: another pane takes it out, and coming back loads it again (recent lines and all).
function showChat() {
  if (own || !$('chat')) return;   // your own copy: no Battleground chat
  if ($('chat').hidden) { $('chat').replaceChildren(); return; }
  $('chat').innerHTML = `<iframe title="Twitch chat" src="https://www.twitch.tv/embed/${CHANNEL}/chat?parent=${encodeURIComponent(host)}${isDark() ? '&darkpopout' : ''}"></iframe>`;
}
function setTheme(t, first = false) {
  const was = isDark();
  if (t === 'auto') delete document.documentElement.dataset.theme; else document.documentElement.dataset.theme = t;
  $('s-theme').value = t;
  boardBackground();
  if (first || isDark() !== was) showChat();
  // libaw's viewers (the board, the reel) take the same theme for their menus, tips and captions.
  for (const f of document.querySelectorAll('iframe')) if (f.src.includes('/libaw/')) f.contentWindow?.postMessage({ type: 'libaw-theme', theme: t }, location.origin);
}
let theme = 'auto';
try { theme = localStorage.getItem('battle-lab-theme') || 'auto'; } catch {}
setTheme(theme, true);
$('s-theme').onchange = () => { try { localStorage.setItem('battle-lab-theme', $('s-theme').value); } catch {} setTheme($('s-theme').value); };
matchMedia('(prefers-color-scheme: dark)').addEventListener('change', () => { if ($('s-theme').value === 'auto') { boardBackground(); showChat(); } });
// The side panes: one at a time, remembered in this browser.
function pane(which) {
  for (const t of ['commentary', 'chat', 'trades', 'boards']) {
    if (!$('pt-' + t)) continue;
    $('pt-' + t).setAttribute('aria-selected', String(t === which));
    $(t).hidden = t !== which;
  }
  if (which === 'chat' ? !$('chat').firstElementChild : $('chat').firstElementChild) showChat();
  if (which === 'boards') setTimeout(lbFetch);   // after the script has run (the saved pane is restored early)
  try { localStorage.setItem('battle-lab-pane', which); } catch {}
}
if ($('pt-chat')) for (const t of ['commentary', 'chat', 'trades', 'boards']) if ($('pt-' + t)) $('pt-' + t).onclick = () => pane(t);
if ($('pt-chat')) try { let p = localStorage.getItem('battle-lab-pane'); if (p === 'season' || p === 'global') p = 'boards'; if (p && $('pt-' + p)) pane(p); } catch {}

// CO names from libaw's table (coId -> name).
export const COS = {}, COID = {};
const STARS = {};   // coId -> [COP stars, SCOP stars]
fetch('/libaw/data/cos.json').then((r) => r.json()).then((d) => {
  for (const [n, c] of Object.entries(d)) { COS[c.id] = n; COID[n] = c.id; STARS[c.id] = [c.cop?.PowerStars ?? 0, c.scop?.PowerStars ?? 0]; }
  if (own) ownCards();
  render();
}).catch(() => {});
// AWBW's countries by countries_id, as its replays give them (1-10, then 16 Cobalt Ice ... 26 Umber
// Wilds: 11-15 and 18 are unused), and a colour for each army.
const COUNTRY = [null, 'os', 'bm', 'ge', 'yc', 'bh', 'rf', 'gs', 'bd', 'ab', 'js', null, null, null, null, null,
  'ci', 'pc', null, 'tg', 'pl', 'ar', 'wn', 'aa', 'ne', 'sc', 'uw'];
export const ARMY = { os: '#e8582c', bm: '#3a73e0', ge: '#38a84a', yc: '#d9b21c', bh: '#7a5aa6', rf: '#c02f32', gs: '#7f8996', bd: '#a5794a',
  ab: '#f09a3a', js: '#5fbf7a', ci: '#3f93c6', pc: '#e06fb2', tg: '#33b9ad', pl: '#8d52d6', ar: '#9cc93a', wn: '#e4e6ee', aa: '#4b9be6',
  ne: '#4a4a5c', sc: '#aab3bd', uw: '#7d5c3c' };
// Colours picked from a player's colour bar (as AWBW's army override), by player id, win over the
// game's. They last until the game ends: stored with the game's id, and ignored for any other.
export const ARMY_NAMES = { os: 'Orange Star', bm: 'Blue Moon', ge: 'Green Earth', yc: 'Yellow Comet', bh: 'Black Hole', rf: 'Red Fire', gs: 'Grey Sky', bd: 'Brown Desert',
  ab: 'Amber Blossom', js: 'Jade Sun', ci: 'Cobalt Ice', pc: 'Pink Cosmos', tg: 'Teal Galaxy', pl: 'Purple Lightning', ar: 'Acid Rain', wn: 'White Nova',
  aa: 'Azure Asteroid', ne: 'Noir Eclipse', sc: 'Silver Claw', uw: 'Umber Wilds' };
let OV = { game: null, o: {} };
try { const v = JSON.parse(localStorage.getItem('battle-lab-armies') || 'null'); if (v && v.o) OV = v; } catch {}
const ovNow = () => { const g = BOARD.doc?.game; return g != null && String(OV.game) === String(g) ? OV.o : {}; };
const seatArmy = (pid) => ovNow()[String(pid)] || null;
const armiesParam = (doc) => (doc?.start?.players ?? []).map((x) => (String(OV.game) === String(doc.game) ? OV.o[String(x.id)] : '') || '').join(',');
export const armyOverridden = (pid) => !!seatArmy(pid);
function setSeatArmy(pid, code) {
  const g = BOARD.doc?.game;
  if (g == null) return;
  if (String(OV.game) !== String(g)) OV = { game: String(g), o: {} };
  if (code) OV.o[String(pid)] = code; else delete OV.o[String(pid)];
  try { localStorage.setItem('battle-lab-armies', JSON.stringify(OV)); } catch {}
  BOARD.key = ''; BOARD.busy = false; BOARD.fresh = true; if (BOARD.doc) showBoard(BOARD.next ?? BOARD.doc, BOARD.next ? 0 : null);
  try { render(); } catch {}
  try { hooks.recolour?.(); } catch {}
}
// The colour bar of a player's panel: a button that opens the army picker.
export const barBtn = (pid, cls = 'bar') => `<button type="button" class="${cls} cbar" data-pid="${esc(pid)}"${armyOverridden(pid) ? ' data-ov="1"' : ''} title="Change colour" aria-label="Change colour" aria-haspopup="dialog"></button>`;
let pop = null, popPid = null;
function closePop(refocus) {
  if (!pop) return;
  const pid = popPid; pop.remove(); pop = null; popPid = null;
  if (refocus) document.querySelector(`.cbar[data-pid="${CSS.escape(String(pid))}"]`)?.focus();
}
function openPop(btn) {
  const pid = btn.dataset.pid, cur = seatArmy(pid);
  closePop();
  popPid = pid;
  pop = document.createElement('div');
  pop.className = 'armypop'; pop.setAttribute('role', 'dialog'); pop.setAttribute('aria-label', 'Change colour');
  pop.innerHTML = `<button type="button" class="asis${cur ? '' : ' on'}" data-code="">As in the game</button><div class="grid">` +
    Object.entries(ARMY_NAMES).map(([k, n]) => `<button type="button" class="asw${cur === k ? ' on' : ''}" data-code="${k}" title="${esc(n)}" aria-label="${esc(n)}" style="background:${ARMY[k]}"></button>`).join('') +
    '</div><small>Lasts until this game ends.</small>';
  document.body.appendChild(pop);
  const r = btn.getBoundingClientRect(), w = pop.offsetWidth, h = pop.offsetHeight;
  pop.style.left = Math.max(8, Math.min(r.right + 6, innerWidth - w - 8)) + 'px';
  pop.style.top = Math.max(8, Math.min(r.top, innerHeight - h - 8)) + 'px';
  pop.onclick = (e) => { const b = e.target.closest('button[data-code]'); if (!b) return; const pid = popPid; closePop(false); setSeatArmy(pid, b.dataset.code); document.querySelector(`.cbar[data-pid="${CSS.escape(String(pid))}"]`)?.focus(); };
  (pop.querySelector('.on') ?? pop.querySelector('button')).focus();
}
document.addEventListener('click', (e) => { const b = e.target.closest?.('.cbar[data-pid]'); if (b) { e.stopPropagation(); if (pop && popPid === b.dataset.pid) closePop(); else openPop(b); } else if (pop && !pop.contains(e.target)) closePop(); }, true);
document.addEventListener('keydown', (e) => { if (e.key === 'Escape' && pop) { e.stopPropagation(); closePop(true); } }, true);
export const codeOf = (pid, code) => seatArmy(pid) ?? code;
export const armyOf =(p) => ARMY[codeOf(p?.pid, COUNTRY[p?.countriesId])] ?? 'var(--muted)';
// A name chip in an army's colour: white text unless the colour is light, with the colour
// darkened as far as it takes for white to read (WCAG 4.5:1). Black only on light colours.
const lum = (n) => { const lin = (c) => { c /= 255; return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4; };
  return 0.2126 * lin(n >> 16) + 0.7152 * lin((n >> 8) & 255) + 0.0722 * lin(n & 255); };
function chip(hex) {
  const m = /^#([0-9a-f]{6})$/i.exec(hex || ''); if (!m) return { bg: hex, ink: 'inherit' };
  let n = parseInt(m[1], 16);
  if (lum(n) > 0.4) return { bg: hex, ink: '#141821' };
  for (let k = 0; k < 20 && 1.05 / (lum(n) + 0.05) < 4.5; k++)
    n = ((((n >> 16) * 0.92) | 0) << 16) | (((((n >> 8) & 255) * 0.92) | 0) << 8) | (((n & 255) * 0.92) | 0);
  return { bg: '#' + n.toString(16).padStart(6, '0'), ink: '#fff' };
}
const inkOn = (hex) => chip(hex).ink;
// Gold out of a pocket in parentheses, as accountants write it.
// One star, filled to frac (0..1) from the left.
let starN = 0;
function star(size, frac, colour) {
  const id = `st${starN++}`, pts = '12,1.5 15,9 23,9 17,14 19.5,22 12,17.2 4.5,22 7,14 1,9 9,9';
  return `<svg width="${size}" height="${size}" viewBox="0 0 24 24" aria-hidden="true"><defs><clipPath id="${id}"><polygon points="${pts}"/></clipPath></defs>` +
    `<polygon points="${pts}" fill="var(--bar)"/><rect clip-path="url(#${id})" x="0" y="0" width="${(24 * frac).toFixed(1)}" height="24" fill="${colour}"/>` +
    `<polygon points="${pts}" fill="none" stroke="rgba(0,0,0,.35)" stroke-width="1"/></svg>`;
}
// The CO meter as AWBW draws it: small stars up to the CO Power, big stars on to the Super.
function meter(p) {
  const [cop, scop] = STARS[p.coId] ?? [0, 0];
  if (!cop || !p.coMaxPower) return '';
  const per = p.coMaxPower / cop, have = p.coPower ?? 0;
  let html = '';
  for (let i = 0; i < Math.max(scop, cop); i++) {
    const frac = Math.min(1, Math.max(0, (have - i * per) / per));
    html += star(i < cop ? 15 : 20, frac, i < cop ? '#f2b53a' : '#ff8a1f');
  }
  const on = p.coPowerOn === 'Y' ? 'COP active' : p.coPowerOn === 'S' ? 'SCOP active' : null;
  // Only a power in use gets a label: a full meter already shows in the stars.
  const label = on ? `<span class="plabel on">${on}</span>` : '';
  return `<div class="stars" title="${gold(have)} / ${gold(p.coMaxPower)} (COP) / ${gold(p.coMaxSpower)} (SCOP)">${html}</div>${label}`;
}

// Your own copy (the relay run with GAME=<id>): one AWBW game, no Battleground. The page drops the
// market, leaderboard and chat, and makes the player cards from the board itself.
const UNITCOST = {}, NOINCOME = new Set();
Promise.all([fetch('/libaw/data/units.json').then((r) => r.json()), fetch('/libaw/data/terrain.json').then((r) => r.json())]).then(([u, t]) => {
  for (const [n, x] of Object.entries(u)) UNITCOST[n] = x.cost;
  for (const [id, x] of Object.entries(t)) if (/Com Tower|Lab/.test(x.name)) NOINCOME.add(+id);
  if (own) ownCards();
}).catch(() => {});
function enterOwn(game) {
  own = String(game);
  if (EXHIB) return;   // the exhibition page has its own header and side
  $('panes').hidden = true;
  const a = document.querySelector('header .sub');
  a.href = `https://awbw.amarriner.com/game.php?games_id=${encodeURIComponent(own)}`;
  a.textContent = `AWBW game ${own} ↗`;
  document.title = `Battle Lab: game ${own}`;
}
if (own) enterOwn(own);
// The cards as of a board state (the turn's start, then each step as it plays).
function ownCards(gs) {
  const d = BOARD.doc;
  if (!own || !d || d.none) return;
  gs ??= BOARD.ownState ?? d.start;
  if (!gs) return;
  BOARD.ownState = gs;
  const units = Array.isArray(gs.units) ? gs.units.map((x) => (Array.isArray(x) ? x[1] : x)) : Object.values(gs.units ?? {});
  const blds = (gs.buildings ?? []).map((b) => (Array.isArray(b) ? b[2] : b));
  const players = (gs.players ?? []).map((p) => {
    const mine = units.filter((u) => u.owner === p.id);
    return {
      pid: p.id, username: d.names?.[p.id] ?? `Player ${p.id}`, coId: COID[p.co], countriesId: COUNTRY.indexOf(d.countries?.[p.id]),
      funds: p.funds, unitCount: mine.length, order: p.order,
      armyValue: mine.reduce((v, u) => v + ((UNITCOST[u.kind] ?? 0) * Math.ceil((u.hp?.hi ?? 100) / 10)) / 10, 0),
      income: blds.filter((b) => b && b.owner === p.id && !NOINCOME.has(b.terrain)).length * (gs.funds_per_property ?? 1000),
      coPower: p.meter, coMaxPower: p.cop_cost, coMaxSpower: p.scop_cost, coPowerOn: p.power,
      turnClock: CLOCK && String(CLOCK.pid) === String(p.id) ? CLOCK.left ?? null : null,
    };
  });
  const names = Object.values(d.names ?? {}).join(' vs ');
  if (EXHIB) {
    // Teams have no names (Team A, Team B); each seat its bot name, its brain's tag, its seat number.
    const team = Object.fromEntries((gs.players ?? []).map((p) => [p.id, p.team]));
    const sizes = {};
    for (const p of gs.players ?? []) sizes[p.team] = (sizes[p.team] ?? 0) + 1;
    players.forEach((p) => {
      const x = d.exhibition?.seats?.[p.pid] ?? {};
      Object.assign(p, { team: team[p.pid], engine: x.engine ?? '' });
    });
    [...players].sort((a, b) => (a.order ?? 0) - (b.order ?? 0)).forEach((p, i) => { p.seat = i + 1; });
    state = { own: true, exhibition: true, stats: { players, currentTurnPid: gs.current ?? d.player, day: gs.day ?? d.day, weather: gs.weather },
              game: { game_id: d.game, title: `${d.exhibition?.map ?? 'Bot game'}: ${Object.values(sizes).join(' vs ')}`, game_url: null } };
    render();
    return;
  }
  state = { own: true, stats: { players, currentTurnPid: gs.current ?? d.player, day: gs.day ?? d.day, weather: gs.weather },
            game: { game_id: d.game, title: `Game #${d.game}${names ? `: ${names}` : ''}`, game_url: `https://awbw.amarriner.com/game.php?games_id=${d.game}` } };
  render();
}
// The weather, when it isn't clear: the game's own at the turn's start, or a power's since
// ("Snow (Olaf)"). The board shows it too, in its corner.
function weatherLabel(s) {
  const w = BOARD.weather ?? (s?.weather && s.weather !== 'C' ? { code: s.weather } : null);
  const name = { R: 'Rain', S: 'Snow' }[w?.code];
  return name ? `${name}${w.co ? ` (${w.co})` : ''}` : null;
}
// The status by the dot, from three links: the relay (the board, and through it AWBW), AWBW itself
// (as the relay sees it) and Battleground's feed (the market, the stream's game; not in your own
// copy). Green: all up. Yellow: one down, named. Red: none (no network). A blip doesn't count.
const conn = { relay: false, bg: false, relayDownAt: Date.now(), bgDownAt: Date.now(), awbwDownSince: null };
let liveTimer = 0;
const GRACE = 20000;
function paintLive() {
  const now = Date.now(), long = (t) => t != null && now - t >= GRACE;
  const relayOut = !conn.relay && long(conn.relayDownAt), bgOut = !own && !conn.bg && long(conn.bgDownAt);
  const awbwOut = conn.relay && long(conn.awbwDownSince);
  const starting = !conn.relay && !relayOut;   // first connect, or a reconnect still in its grace
  let tone, text, why = '';
  if (!navigator.onLine || (relayOut && (own || bgOut))) { tone = 'bad'; text = 'Offline'; why = "Can't reach Battle Lab's server" + (own ? '' : ' or Battleground') + '. Check your connection.'; }
  else if (awbwOut) { tone = 'warn'; text = 'AWBW is down'; why = "AWBW isn't answering (its nightly maintenance, or an outage). The board carries on when it's back."; }
  else if (relayOut) { tone = 'warn'; text = 'Board offline'; why = "Can't reach Battle Lab's server: the board waits for it."; }
  else if (bgOut) { tone = 'warn'; text = 'Battleground is down'; why = "Battleground's feed isn't answering: the market and chat may be behind."; }
  else if (starting || (!own && !conn.bg)) { tone = ''; text = 'Connecting…'; }
  else { tone = 'on'; text = 'Connected'; }
  $('dot').className = `dot ${tone}`;
  $('live').classList.toggle('warn', tone === 'warn'); $('live').classList.toggle('bad', tone === 'bad');
  $('livetext').textContent = text; $('live').title = why;
  // Look again when a grace period ends.
  clearTimeout(liveTimer);
  const ends = [conn.relayDownAt, conn.bgDownAt, conn.awbwDownSince].filter((t) => t != null && now - t < GRACE).map((t) => t + GRACE - now);
  if (ends.length) liveTimer = setTimeout(paintLive, Math.min(...ends) + 50);
}
function setAwbw(a) { conn.awbwDownSince = a?.down == null ? null : Date.now() - a.down * 1000; paintLive(); }
// A link up, or down since when (kept from the first failure, through the retries).
const setLink = (which, on) => { conn[which] = on; conn[which + 'DownAt'] = on ? null : (conn[which + 'DownAt'] ?? Date.now()); paintLive(); };
const setLive = (on) => setLink('bg', on);   // Battleground's feed
addEventListener('online', paintLive); addEventListener('offline', paintLive);

// Battleground's market, straight from its public feed.
let state = null;
// A sale's profit: what it brought in, less what those shares cost the seller (their average buy
// price). Battleground's feed lists only the latest trades, so the page keeps every trade it has
// seen for the market (in this browser too); a sale of shares bought before that has no profit shown.
const SEEN = new Map(); let seenMarket = null;
function remember(trades, market) {
  if (market == null) return;
  if (market !== seenMarket) {
    SEEN.clear(); seenMarket = market;
    try { for (const t of JSON.parse(localStorage.getItem('battle-lab-trades-' + market) || '[]')) SEEN.set(t.id, t); } catch {}
  }
  const before = SEEN.size;
  for (const t of trades) SEEN.set(t.id, t);
  if (SEEN.size !== before) try {
    for (let i = 0; i < localStorage.length; i++) { const k = localStorage.key(i); if (k?.startsWith('battle-lab-trades-') && k !== 'battle-lab-trades-' + market) localStorage.removeItem(k); }
    localStorage.setItem('battle-lab-trades-' + market, JSON.stringify([...SEEN.values()].slice(-2000)));
  } catch {}
}
function profitOf(sale) {
  let held = 0, cost = 0;
  for (const t of [...SEEN.values()].sort((a, b) => a.id - b.id)) {
    if (t.user_id !== sale.user_id || t.outcome_id !== sale.outcome_id) continue;
    if (t.id === sale.id) {
      const sold = -t.shares;
      return held >= sold - 1e-6 && held > 0 ? -t.cost - cost * (sold / held) : null;
    }
    if (t.shares >= 0) { held += t.shares; cost += t.cost; }
    else { const f = held > 0 ? Math.min(1, -t.shares / held) : 1; cost -= cost * f; held = Math.max(0, held + t.shares); }
  }
  return null;
}
// Turn clocks: Battleground gives each player's time left as of their turn's start; the relay says
// when the turn began, and the player to move counts down here, once a second (no polling).
let CLOCK = null;   // {game, pid, startedAt (ms) | null}
const fmtClock = (sec) => { sec = Math.max(0, Math.floor(sec)); const h = Math.floor(sec / 3600), m = Math.floor(sec / 60) % 60, s2 = sec % 60;
  return h ? `${h}:${String(m).padStart(2, '0')}:${String(s2).padStart(2, '0')}` : `${m}:${String(s2).padStart(2, '0')}`; };
function setClock(c) { CLOCK = c ? { ...c, startedAt: c.elapsed == null ? null : Date.now() - c.elapsed * 1000 } : null; if (own) ownCards(); tickClocks(); }
function tickClocks() {
  for (const el of document.querySelectorAll('#players .clock')) {
    const live = CLOCK && CLOCK.startedAt != null && String(CLOCK.pid) === el.dataset.pid && String(CLOCK.game) === String(state?.game?.game_id);
    el.classList.toggle('live', !!live);
    // AWBW's own clock at the turn's start (from the relay) when there is one, else Battleground's.
    const left = live && CLOCK.left != null ? CLOCK.left : +el.dataset.left;
    el.textContent = fmtClock(left - (live ? (Date.now() - CLOCK.startedAt) / 1000 : 0));
  }
}
setInterval(tickClocks, 1000);
function render() {
  const m = state?.market, s = state?.stats, g = state?.game;
  const players = [...(s?.players || [])].sort((a, b) => (a.order ?? 0) - (b.order ?? 0));
  // Without a game from Battleground (its feed not in yet, or between markets), name the game the
  // board is showing rather than claim there is none.
  const b = !g && BOARD.doc && !BOARD.doc.none && BOARD.doc.game ? BOARD.doc : null;
  const bname = b && b.names ? Object.values(b.names).join(' vs ') : '';
  const title = m?.title ?? (g ? g.title ?? `Game #${g.game_id}` : b ? `Game #${b.game}${bname ? `: ${bname}` : ''}` : state ? 'No game on stream' : 'Loading…');
  const url = g?.game_url ?? (b ? `https://awbw.amarriner.com/game.php?games_id=${encodeURIComponent(b.game)}` : null);
  $('mtitle').innerHTML = url ? `<a href="${esc(url)}" target="_blank" rel="noopener">${esc(title)}</a>` : esc(title);
  $('mmeta').textContent = state?.own ? [state.exhibition ? 'Live bot game, played off AWBW' : null, s?.day ? `Day ${s.day}` : null, weatherLabel(s), BOARD.doc?.over ? 'game over' : null].filter(Boolean).join(' · ')
    : m ? [s?.day ? `Day ${s.day}` : null, s?.fog ? 'fog' : null, m.status === 'open' ? 'betting open' : m.status].filter(Boolean).join(' · ')
    : b ? [b.day ? `Day ${b.day}` : null, b.over ? 'game over' : null].filter(Boolean).join(' · ')
    : state?.last_result ? `Last: ${state.last_result.title} → ${state.last_result.winning_outcome?.name ?? 'cancelled'}` : state ? 'Between games.' : '';
  starN = 0;
  if (hooks.players) { hooks.players(players, s); return; }   // the exhibition page draws its own seats
  $('players').innerHTML = players.map((p) => {
    const clock = p.turnClock != null ? `<span class="clock" data-pid="${esc(p.pid)}" data-left="${+p.turnClock}" title="Turn clock: time left on AWBW">${fmtClock(p.turnClock)}</span>` : '';
    const stats = [`${gold(p.funds)} funds`, `${p.unitCount} units`, `army ${gold(p.armyValue)}`, `${gold(p.income)} income`,
                   p.hqCapture != null && p.hqCapture < 20 ? `HQ ${p.hqCapture}/20` : null].filter(Boolean).join(' · ');
    const turn = p.pid === s?.currentTurnPid ? '<span class="turn" title="To move" aria-label="To move">▶</span>' : '';
    return `<div class="pl" style="--army:${armyOf(p)}">${barBtn(p.pid)}<div class="top">${turn}<span class="name">${esc(p.username)}</span><span class="co">${esc(COS[p.coId] ?? '')}</span>${clock}</div>` +
           `<div class="power">${meter(p)}</div><div class="stats">${esc(stats)}</div></div>`;
  }).join('');
  tickClocks();
  // The odds, a tug of war: each side's share of the rope is its price.
  if (m && m.outcomes.length === 2) {
    const [a, b] = m.outcomes, pa = players.find((x) => x.username === a.name), pb = players.find((x) => x.username === b.name);
    $('tug').innerHTML = `<div class="ends"><span>${esc(a.name)} <b>${(100 * a.price).toFixed(1)}%</b></span><span><b>${(100 * b.price).toFixed(1)}%</b> ${esc(b.name)}</span></div>` +
      `<div class="rope" role="img" aria-label="${esc(a.name)} ${(100 * a.price).toFixed(0)}%, ${esc(b.name)} ${(100 * b.price).toFixed(0)}%">` +
      `<i style="width:${(100 * a.price).toFixed(1)}%;background:${armyOf(pa)}"></i><i style="width:${(100 * b.price).toFixed(1)}%;background:${armyOf(pb)}"></i></div>` +
      `<div class="sub">Battleground's odds (${m.status === 'open' ? 'betting open' : esc(m.status)})</div>`;
  } else if (m) {
    $('tug').innerHTML = m.outcomes.map((o) => `<div class="ends"><span>${esc(o.name)}</span><b>${(100 * o.price).toFixed(1)}%</b></div>`).join('');
  } else $('tug').innerHTML = '<div class="sub">No market open.</div>';
  remember(state?.trades || [], m?.id);
  const mine = (state?.trades || []).filter((t) => !m || m.outcomes.some((o) => o.id === t.outcome_id)).slice(0, 20);
  $('trade-table').tBodies[0].innerHTML = mine.length ? mine.map((t) => {
    const who = esc(t.username), sell = t.shares < 0;
    const c = chip(armyOf(players.find((x) => x.username === t.outcome_name)));
    const pl = sell ? profitOf(t) : null;
    const profit = pl == null ? '' : signed(pl);
    return `<tr title="${esc((t.created_at || '').slice(11, 16))} UTC"><td class="who" title="${who}">${who}</td>` +
           `<td class="cut" title="${sell ? 'Sold' : 'Bought'} ${esc(t.outcome_name)}"><span class="chip" style="background:${c.bg};color:${c.ink}">${esc(t.outcome_name)}</span></td>` +
           `<td class="num${sell ? ' sold' : ''}">${sell ? `−${gold(Math.abs(t.cost))}` : gold(t.cost)}</td><td class="num">${profit}</td><td class="num">${(100 * t.price_at_trade).toFixed(0)}%</td></tr>`;
  }).join('') : '<tr><td colspan="5" class="empty">No trades yet.</td></tr>';
}
// One feed from Battleground at a time: reconnecting (revive, back/forward cache, a dead socket)
// closes the old socket and stops its poll first. Two at once, one still on a Battleground server
// with an earlier game, flipped the page between the two games every few seconds (2026-11-26).
const bg = { ws: null, poll: null, watch: null, game: 0 };
function bgConnect() {
  if (own) return;
  clearInterval(bg.poll); clearInterval(bg.watch); bg.poll = bg.watch = null;
  if (bg.ws) { const old = bg.ws; bg.ws = null; old.onmessage = old.onclose = null; try { old.close(); } catch {} }
  let alive = 0;
  const live = setLive;
  // Game ids only go up: a state from an earlier game than one already seen is stale, never news.
  const onState = (st) => {
    const g = Number(st?.game?.game_id) || 0;
    if (g && g < bg.game) return false;
    if (g) bg.game = g;
    state = st; render(); if (BOARD.doc) showBoard(BOARD.doc); live(true, 'Connected');
    return true;
  };
  const getState = () => fetch(BG + '/v1/state', { cache: 'no-store' }).then((r) => r.json()).then(onState).catch(() => {});
  const startPoll = () => { if (!bg.poll) bg.poll = setInterval(getState, 5000); };
  try {
    const ws = bg.ws = new WebSocket(BG.replace('https', 'wss') + '/v1/stream');
    ws.onmessage = (e) => {
      const d = JSON.parse(e.data);
      if (!(d.state && (d.type === 'hello' || d.type === 'state'))) return;
      alive = Date.now();
      if (!onState(d.state)) { bgLater(5000); return; }   // a socket on a server behind the times: drop it, connect again
      clearInterval(bg.poll); bg.poll = null;
    };
    ws.onclose = () => { if (bg.ws !== ws) return; clearInterval(bg.watch); live(false, 'Reconnecting…'); startPoll(); bgLater(Date.now() - shown < 5000 ? 0 : 5000); };
  } catch { startPoll(); }
  // A socket can die without closing (sleep, network change). Quiet for 2 minutes: check
  // Battleground directly, and connect again.
  alive = Date.now();
  bg.watch = setInterval(() => {
    if (Date.now() - alive < 120000 || bg.poll) return;
    getState();
    alive = Date.now();
    bgLater(0);
  }, 30000);
}
let bgTimer = 0, shown = 0;   // shown: when the page came back from the back/forward cache (a socket closing then reconnects at once)
const bgLater = (ms) => { clearTimeout(bgTimer); bgTimer = setTimeout(bgConnect, ms); };
bgConnect();

// Our relay: the board and the season.
const BOARD = { key: '', raf: 0, t0: 0, doc: null, heard: -1, power: null, timers: [] };
// What has played, by turn and step: a cut-in, sound or power theme plays once, however the board
// is redrawn, extended or re-timed (better to skip ahead than to show something twice).
const PLAYED = new Set();
const once = (id) => {
  if (PLAYED.has(id)) return false;
  PLAYED.add(id);
  if (PLAYED.size > 500) PLAYED.delete(PLAYED.values().next().value);
  return true;
};
// Sound: off until the viewer turns it on (browsers need a click first). Volumes and soundtrack
// are remembered; whether it's on is not, so a reload never starts playing by itself.
const SPK_ON = '<svg width="18" height="18" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M11 5 6 9H2v6h4l5 4V5z" fill="currentColor"/><path d="M15.5 8.5a5 5 0 0 1 0 7"/><path d="M19 5a10 10 0 0 1 0 14"/></svg>';
const SPK_OFF = '<svg width="18" height="18" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M11 5 6 9H2v6h4l5 4V5z" fill="currentColor"/><line x1="23" y1="9" x2="17" y2="15"/><line x1="17" y1="9" x2="23" y2="15"/></svg>';
const SOUND_DEFAULT = { music: 0.35, sfx: 0.5, game: 'DS', effects: 'game' };
let soundPrefs = { ...SOUND_DEFAULT };
try { Object.assign(soundPrefs, JSON.parse(localStorage.getItem('battle-lab-sound') || '{}')); } catch {}
const sound = new Sound(soundPrefs);
window.__sound = sound;   // for checking from the console
const saveSound = () => { try { localStorage.setItem('battle-lab-sound', JSON.stringify({ music: sound.vol.music, sfx: sound.vol.sfx, game: sound.game, effects: sound.effects })); } catch {} };
function setSound(on) {
  if (on) sound.on(); else sound.off();
  $('speaker').setAttribute('aria-pressed', String(on)); $('speaker').title = on ? 'Sound on' : 'Sound off';
  $('speaker').innerHTML = on ? SPK_ON : SPK_OFF;
  $('s-sound').checked = on;
  try { sessionStorage.setItem('battle-lab-sound-on', on ? '1' : ''); } catch {}
  if (on) boardTheme();
}
// Sound on or off is remembered per tab (a reload keeps it). Browsers hold audio back until the
// page is touched, so after a reload it starts with the first click or key.
let wokeAt = 0;
function wakeSound() { if (sound.enabled && $('speaker').classList.contains('blocked')) wokeAt = Date.now(); if (!sound.enabled) return;
  sound.ctx?.resume?.();
  // The theme held back after a reload is already at its old spot: play that one.
  if (sound.track?.paused && sound.track.src) sound.track.play().then(() => sound.onBlocked(false), () => {});
  else boardTheme(true);
}
// Held back (the browser lets a site play sound only after a click, unless it has played a lot there
// before, as Twitch has): as Twitch does, the speaker shows muted and "Click to unmute" shows over
// the board for a few seconds. Any click or key, on the board too, brings the sound in.
let unmuteTimer = 0;
sound.onBlocked = (blocked) => {
  const held = blocked && sound.enabled, was = $('speaker').classList.contains('blocked');
  $('speaker').classList.toggle('blocked', held);
  $('speaker').innerHTML = held || !sound.enabled ? SPK_OFF : SPK_ON;
  $('speaker').title = held ? 'Click to unmute (the browser holds sound back until the page is clicked)' : sound.enabled ? 'Sound on' : 'Sound off';
  const u = $('unmute');
  // The overlay only once it's clearly held (just after a reload Chrome often lets it play a moment later).
  if (held && !was) { clearTimeout(unmuteTimer); unmuteTimer = setTimeout(() => {
    if (!$('speaker').classList.contains('blocked')) return;
    u.hidden = false; requestAnimationFrame(() => u.classList.add('on'));
    unmuteTimer = setTimeout(() => u.classList.remove('on'), 4000);
  }, 1500); }
  if (!held) { clearTimeout(unmuteTimer); u.classList.remove('on'); }
};
const wakeIfHeld = () => { if ($('speaker').classList.contains('blocked')) wakeSound(); };
for (const ev of ['pointerdown', 'keydown']) { addEventListener(ev, wakeSound, { once: true, capture: true }); addEventListener(ev, wakeIfHeld, { capture: true }); }
// The board is its own page (an iframe): listen in it too. A click there counts for this page as well.
function hearBoard(f) {
  f.addEventListener('load', () => { try { for (const ev of ['pointerdown', 'keydown']) f.contentWindow.addEventListener(ev, wakeIfHeld, { capture: true }); } catch {} });
}
try { if (sessionStorage.getItem('battle-lab-sound-on')) queueMicrotask(() => setSound(true)); } catch {}
// Where the theme was, so a reload carries on from there (per tab, like sound on/off).
try { sound.resume = JSON.parse(sessionStorage.getItem('battle-lab-theme-at') || 'null'); } catch {}
addEventListener('pagehide', () => {
  try { sessionStorage.setItem('battle-lab-theme-at', JSON.stringify(sound.track && !sound.track.paused ? { url: sound.trackURL, t: sound.track.currentTime } : null)); } catch {}
});
// A click on the speaker while sound is held back resumes it rather than turning it off.
$('speaker').onclick = (e) => {
  e.stopPropagation();
  if (Date.now() - wokeAt < 1500) return;   // this click was the one that resumed it
  if ($('speaker').classList.contains('blocked')) { sound.onBlocked(false); wakeSound(); return; }
  setSound(!sound.enabled);
};
$('s-sound').onchange = () => setSound($('s-sound').checked);
$('s-music').value = sound.vol.music; $('s-sfx').value = sound.vol.sfx; $('s-game').value = sound.game; $('s-effects').value = sound.effects;
$('s-music').oninput = () => { sound.setVolume('music', +$('s-music').value); saveSound(); };
$('s-sfx').oninput = () => { sound.setVolume('sfx', +$('s-sfx').value); saveSound(); };
$('s-game').onchange = () => { sound.game = $('s-game').value; saveSound(); boardTheme(true); };
$('s-effects').onchange = () => { sound.setEffects($('s-effects').value); saveSound(); };
// The theme of the CO whose turn the board is showing; their power theme once a power is on.
function boardTheme(force = false) {
  const doc = BOARD.doc;
  const p = doc?.start?.players?.find((x) => String(x.id) === String(doc.player));
  if (!p) return;
  const power = BOARD.power ?? (p.power === 'S' ? 'scop' : p.power === 'Y' ? 'cop' : null);
  sound.playTheme(themeURL(p.co, power, sound.game), force);
}
// Effects for the timeline between two times: each step's sounds as its first segment starts.
function stepEffects(r, from, to) {
  for (const seg of r.segments) {
    if (seg.t0 <= from || seg.t0 > to) continue;
    const st = r.steps[seg.step];
    if (!st || seg.phase !== st.type) continue;
    if (!once(`fx ${BOARD.key} ${seg.step}`)) continue;
    if (st.type === 'power') {
      BOARD.power = st.super ? 'scop' : 'cop'; boardTheme();
      // Olaf's snow, Drake's rain: the weather until that player's next turn.
      const w = st.weather ?? (st.co === 'Olaf' ? 'S' : st.co === 'Drake' && st.super ? 'R' : null);
      if (w) { BOARD.weather = { code: w, co: st.co }; render(); }
      continue;
    }
    const kind = st.type === 'move' ? r.stateBefore(seg.step)?.units?.[st.unit_id]?.kind : null;
    for (const fx of stepSounds(st, { kind, seconds: seg.t1 - seg.t0 }))
      BOARD.timers.push(setTimeout(() => sound.play(fx.name, fx.stop), fx.at * 1000));
  }
}
// A CO power plays as a cut-in over the board while its segment runs, and a moment after.
// The portraits are AWBW's (aw2/ for AW2's COs, ds/ for Dual Strike's), linked, never copied.
const AWBW_SITE = 'https://awbw.amarriner.com/';
const portraits = new Map();
function portrait(co) {
  if (portraits.has(co)) return portraits.get(co);
  const file = String(co).toLowerCase().replace(/[^a-z]/g, '');
  const p = new Promise((ok) => {
    const tryDir = (dirs) => { if (!dirs.length) return ok(null); const i = new Image(), src = `${AWBW_SITE}terrain/co-portraits/${dirs[0]}/${file}.png`;
      i.onload = () => ok(src); i.onerror = () => tryDir(dirs.slice(1)); i.src = src; };
    tryDir(['aw2', 'ds']);
  });
  portraits.set(co, p); return p;
}
function cutin(r, at) {
  const box = $('cutin');
  const seg = r.segments.find((g) => g.phase === 'power' && at >= g.t0 && at < g.t1 + 1.2);
  const st = seg && r.steps[seg.step];
  if (!st || st.type !== 'power') { box.classList.remove('on'); box.dataset.step = ''; return; }
  const id = `${BOARD.key} ${seg.step}`;
  if (box.dataset.step === id) return;
  // Shown once already (the turn held at its end, then more moves came in and it played on from
  // just after the power, still inside its window): not again.
  if (!once(`cutin ${id}`)) { box.classList.remove('on'); box.dataset.step = ''; return; }
  box.dataset.step = id;
  const army = ARMY[codeOf(st.player, BOARD.doc?.countries?.[st.player])] ?? '#f2b53a';
  box.style.setProperty('--army', army); box.style.setProperty('--army-ink', inkOn(army));
  const pw = box.querySelector('.pw');
  pw.classList.toggle('super', !!st.super);
  pw.querySelector('small').textContent = st.super ? 'Super CO Power' : 'CO Power';
  pw.querySelector('span').textContent = st.name ?? '';
  // The portrait keeps its square while it loads (no jump when it arrives); dropped if AWBW has none.
  const img = box.querySelector('img'); img.hidden = false; img.style.visibility = 'hidden';
  portrait(st.co).then((src) => {
    if (box.dataset.step !== id) return;
    if (!src) { img.hidden = true; return; }
    img.src = src; img.alt = st.co; img.style.visibility = '';
  });
  requestAnimationFrame(() => { if (box.dataset.step === id) box.classList.add('on'); });
}
// The board's settings (libaw's viewer options), remembered in this browser.
// HP bars are off by default (players preferred AWBW's numbers, 2026-11-26). Settings saved before
// then (v < 2) always had hp: true, so that one is dropped from them.
const LOOK_DEFAULT = { art: 'awbw', anim: true, shoals: 'custom', hp: false, camera: false, ghost: true, tip: true, v: 2 };
let look = { ...LOOK_DEFAULT };
try {
  const saved = JSON.parse(localStorage.getItem('battle-lab-look') || '{}');
  if (!(saved.v >= 2)) delete saved.hp;
  Object.assign(look, saved, { v: 2 });
} catch {}
const ctl = { art: $('s-art'), anim: $('s-anim'), shoals: $('s-shoals'), hp: $('s-hp'), camera: $('s-camera'), ghost: $('s-ghost'), tip: $('s-tip') };
function syncMenu() {
  for (const [k, c] of Object.entries(ctl)) c[c.type === 'checkbox' ? 'checked' : 'value'] = look[k];
  ctl.anim.disabled = ctl.shoals.disabled = look.art !== 'awbw';
}
syncMenu();
for (const [k, c] of Object.entries(ctl)) c.onchange = () => {
  look[k] = c.type === 'checkbox' ? c.checked : c.value;
  try { localStorage.setItem('battle-lab-look', JSON.stringify(look)); } catch {}
  syncMenu();
  BOARD.key = ''; BOARD.busy = false; BOARD.fresh = true; if (BOARD.doc) showBoard(BOARD.next ?? BOARD.doc, BOARD.next ? 0 : null);   // redraw with the new settings
  try { render(); } catch {}   // the player cards' colours
};
$('gear').onclick = (e) => { e.stopPropagation(); const m = $('menu'); m.hidden = !m.hidden; $('gear').setAttribute('aria-expanded', String(!m.hidden)); };
$('menu').onclick = (e) => e.stopPropagation();
// The settings menu's tabs (Board, Input, Sound; Input's pane is still "moves" for saved choices), remembered per browser.
function menuPane(name) {
  for (const b of document.querySelectorAll('.mtabs button')) b.setAttribute('aria-selected', String(b.dataset.pane === name));
  for (const p of document.querySelectorAll('.menu .pane')) p.hidden = p.dataset.pane !== name;
  try { localStorage.setItem('battle-lab-menu', name); } catch {}
}
for (const b of document.querySelectorAll('.mtabs button')) b.onclick = () => menuPane(b.dataset.pane);
try { const m = localStorage.getItem('battle-lab-menu'); if (m && document.querySelector(`.mtabs [data-pane="${m}"]`)) menuPane(m); } catch {}
const closeMenu = () => { $('menu').hidden = true; $('gear').setAttribute('aria-expanded', 'false'); };
// A tap on the page outside the board closes the board's tile tip (libaw's viewer, in the iframe).
addEventListener('pointerdown', (e) => { if (e.pointerType !== 'mouse') try { document.querySelector('.view iframe:last-of-type')?.contentWindow?.__replay?.hideTip?.(); } catch {} }, { capture: true });
document.addEventListener('click', closeMenu);
// Clicks on the board land in its iframe, not this page: listen there too.
window.addEventListener('blur', () => setTimeout(() => { if (document.activeElement?.tagName === 'IFRAME') closeMenu(); }));
const lookParams = (doc = BOARD.doc) => `art=${look.art}&face=sides&pad=even&anim=${look.anim ? 1 : 0}&shoals=${look.shoals}&hp=${look.hp ? 'bars' : ''}&camera=${look.camera ? 1 : ''}&ghost=${look.ghost ? 1 : ''}${look.tip ? '' : '&tip=0'}&armies=${armiesParam(doc)}` +
  `&water=${encodeURIComponent(location.origin + '/awbw-water.json')}`;
// age: seconds since the relay made the board (null if unknown). A page that has just opened
// starts the turn that far in, as if it had been watching, or on its end.
function showBoard(doc, age = doc?.age ?? null) {
  const got = Date.now();
  if (doc?.own && doc.game && !own) enterOwn(doc.game);
  const onStream = state?.game?.game_id;   // a board from an earlier game waits for the new one's
  // (Battleground only: the Arena has no stream game, its newest game is the one to show. Its
  // "game" here is only the board last shown, so this check left a new game "Waiting…" for good.)
  if (!EXHIB && doc && !doc.none && !doc.over && onStream && String(doc.game) !== String(onStream)) doc = null;   // (a game's final turn stays until the next game's first)
  // Never back: a board from an earlier game, or an earlier turn of this one, than the one shown
  // (or waiting to be) is stale (a late reply, a restart catching up) and would replay old moves.
  const ahead = BOARD.next ?? BOARD.doc;
  if (doc && !doc.none && ahead && !ahead.none && doc.game && ahead.game) {
    const g = Number(doc.game), ag = Number(ahead.game);
    if (g < ag || (g === ag && !doc.fog && !ahead.fog && Number(doc.turn) < Number(ahead.turn))) return;
  }
  const key = !doc || doc.none ? 'none' : doc.fog ? `fog-${doc.game}` : `${doc.game}-${doc.turn}`;
  if (key === BOARD.key) {
    // The same turn, further along (followed live): add the new moves to the board in place.
    if (doc && BOARD.doc && (doc.steps?.length ?? 0) > (BOARD.doc.steps?.length ?? 0)) extendBoard(doc);
    else if (doc?.over && !BOARD.doc?.over) { BOARD.doc = doc; if (!BOARD.busy) gameOver(); }
    return;
  }
  // A new turn of the same game waits for the one playing to finish: cutting it off mid-move
  // (when turns come in quickly) made two units' moves look like one. Only the newest waits.
  // Arena: more than a turn behind (a late joiner, a tab left in the background) skips to the
  // newest turn's start rather than rushing through the ones in between.
  if (EXHIB && BOARD.busy && BOARD.next && doc && !doc.none && `${doc.game}-${doc.turn}` !== `${BOARD.next.game}-${BOARD.next.turn}`) {
    BOARD.next = null; BOARD.nextAt = null; BOARD.busy = false;
  } else if (BOARD.busy && doc && !doc.none && !doc.fog && (String(doc.game) === String(BOARD.doc?.game) || BOARD.doc?.over)) {
    BOARD.next = doc; BOARD.nextAt ??= got;
    return;
  }
  BOARD.next = null; BOARD.nextAt = null;
  BOARD.doc = doc;
  if (own) { BOARD.ownState = null; ownCards(); }
  else if (!state?.game) render();
  $('gameover').hidden = true;
  // Warm the cut-in's portraits: every CO in the game, so a power shows its face at once.
  for (const p of doc?.start?.players ?? []) if (p.co) portrait(p.co);
  for (const st of doc?.steps ?? []) if (st.type === 'power') portrait(st.co);
  const view = $('view-board');
  BOARD.key = key; BOARD.loading = 0; BOARD.busy = false;
  (BOARD.changes ||= []).push(Date.now());
  cancelAnimationFrame(BOARD.raf);
  // The board on screen stays up while the next one loads behind it, then the new one fades in
  // over it (no blank frame between turns; acted units ease back to full colour).
  view.querySelectorAll('iframe.leaving').forEach((x) => x.remove());
  const old = view.querySelector('iframe');
  if (old) old.classList.add('leaving');
  if (!doc || doc.none || doc.fog) {
    old?.remove();
    $('boardmsg').hidden = false;
    $('boardmsg').textContent = doc?.fog ? 'Fog of war: the board stays hidden while the game is on. Watch it on the stream (AWBW Battleground, above).' : EXHIB ? 'Waiting for the next bot game…' : (own || state?.game?.game_id) ? `Loading game #${own ?? state.game.game_id}…` : 'Loading the board…';   // the relay follows each move live: this only shows while it loads a game
    return;
  }
  $('boardmsg').hidden = true;
  BOARD.power = null; BOARD.weather = null;
  boardTheme();
  // A viewer already up takes the new board in place (libaw's __replay.update: no reload), any
  // turn or game; its last frame fades out over the new one's first, so acted units ease back
  // to full colour.
  const cur = old?.contentWindow?.__replay;
  const fresh = BOARD.fresh; BOARD.fresh = false;
  if (!fresh && old && cur?.ready && cur.update && BOARD.play) {
    old.classList.remove('leaving');
    BOARD.busy = true;
    const jump = BOARD.jump; BOARD.jump = null;
    cur.update(doc, 0, { fade: 250 }).then(() => {
      if (BOARD.key !== key) return;   // overtaken by another board meanwhile
      BOARD.play(jump != null ? jump + (Date.now() - got) / 1000 : 0);
    }, () => { BOARD.key = ''; showBoard(doc, 0); });
    return;
  }
  const f = document.createElement('iframe');
  hearBoard(f);
  BOARD.pace = 1;
  f.title = 'The stream game';
  if (old) f.style.opacity = '0';
  const reveal = () => {
    if (f.style.opacity !== '0') return;
    f.style.opacity = '1';
    setTimeout(() => old?.remove(), 300);
  };
  // The viewer gets this very board (not a fresh /board.json, which may already be a newer turn).
  if (BOARD.blob) URL.revokeObjectURL(BOARD.blob);
  BOARD.blob = URL.createObjectURL(new Blob([JSON.stringify(doc)], { type: 'application/json' }));
  f.src = `/libaw/web/replay.html?capture=1&theme=${document.documentElement.dataset.theme || 'auto'}&${lookParams(doc)}&sb=` + encodeURIComponent(BOARD.blob);
  BOARD.busy = true;
  view.appendChild(f);
  BOARD.loading = Date.now();
  f.onload = () => {
    const css = f.contentDocument?.createElement('style');
    if (css) { css.textContent = '.screen svg{width:100vw;height:100vh}html,body,.screen{margin:0;overflow:hidden}.fx-power-bar,.fx-power{display:none}'; f.contentDocument.head.appendChild(css); }
    boardBackground();
    boardShape(f);
    f.contentDocument?.addEventListener('pointerdown', closeMenu);
    f.contentDocument?.addEventListener('pointerdown', wakeSound, { once: true });
    // The turn plays once, with its sounds, then the board holds its end until the next turn
    // comes in (looping it made the game look stuck, replaying the same moves).
    // A redraw of the same turn (new settings) picks up where it was, or stays on its end.
    const play = (from = 0) => {
      // Within a turn the board only goes forward: from where it had got to, at the earliest.
      if (BOARD.at?.[0] === BOARD.key && BOARD.at[1] > from) from = BOARD.at[1];
      cancelAnimationFrame(BOARD.raf);
      if (!from) {
        sound.stopAll(); BOARD.timers.forEach(clearTimeout); BOARD.timers = [];
        if (BOARD.power) { BOARD.power = null; boardTheme(); }
        if (BOARD.weather) { BOARD.weather = null; render(); }
        $('cutin').classList.remove('on'); $('cutin').dataset.step = '';
      }
      // pos advances with the clock, 3x as fast while a newer turn waits, so the board catches
      // up with the game without skipping or merging any moves.
      let last = 0, pos = from;
      BOARD.heard = from || -1;
      BOARD.busy = true;
      const tick = (now) => {
        try { step(now); } catch (e) {
          // A board that keeps failing to draw: a fresh viewer once, then a reload (rate-limited).
          const t = Date.now();
          BOARD.errs = (BOARD.errs || []).filter((x) => t - x < 10000); BOARD.errs.push(t);
          console.error('battle-lab: board frame failed', e);
          if (BOARD.errs.length >= 5) {
            BOARD.errs = [];
            if (t - (BOARD.revivedAt || 0) > 60000) { BOARD.revivedAt = t; return revive('repeated drawing errors'); }
            return reloadPage('board keeps failing');
          }
          BOARD.raf = requestAnimationFrame(tick);
        }
      };
      const step = (now) => {
        const r = f.contentWindow?.__replay;
        if (r?.ready && r.duration != null) {   // a turn just begun has no moves yet: duration 0, still a board
          BOARD.loading = 0;
          if (f.style.opacity === '0') requestAnimationFrame(reveal);   // after this first frame is drawn
          // Catching up with a newer turn: drop the ghost's cursor and menus (libaw's ghostPace),
          // as Ghost Input does when it falls behind; back to full when caught up.
          const pace = BOARD.next && !EXHIB ? 0 : 1;
          if (r.ghostPace && pace !== (BOARD.pace ?? 1)) { BOARD.pace = pace; pos = r.ghostPace(pace, pos); }
          // Arena: one steady, slightly brisk speed (the runner releases moves at this pace:
          // awbw-bot exhibit anim_speed), never a rush to catch up.
          if (last) pos += ((now - last) / 1000) * (EXHIB ? ARENA_SPEED : BOARD.next ? 3 : 1);
          last = now;
          const at = Math.min(pos, r.duration);
          r.renderAt(at);
          cutin(r, at);
          // A long gap (the tab was hidden) would fire a pile of effects at once: skip those.
          if (sound.enabled && at - Math.max(BOARD.heard, 0) < 1) stepEffects(r, BOARD.heard, at);
          BOARD.heard = at; BOARD.at = [BOARD.key, at];
          {   // the steps finished so far: the cards (own) and the commentary follow the board
            const done = r.segments.reduce((n, g) => (g.t1 <= at ? Math.max(n, g.step + 1) : n), 0);
            if (`${BOARD.key}:${done}` !== BOARD.prog) {
              BOARD.prog = `${BOARD.key}:${done}`;
              if (own) { BOARD.ownDone = done; const gs = r.stateBefore(done); if (gs) ownCards(gs); }
              // Where the board has got to: a page shows what goes with it (the commentary).
              dispatchEvent(new CustomEvent('lab:progress', { detail: { game: BOARD.doc?.game, turn: BOARD.doc?.turn, done } }));
            }
          }
          if (at >= r.duration) {   // done: hold the end, then play a turn that came in meanwhile
            BOARD.busy = false;
            // The turn's end (a turn still being played live: every step it has so far).
            dispatchEvent(new CustomEvent('lab:progress', { detail: { game: BOARD.doc?.game, turn: BOARD.doc?.turn, done: own || !BOARD.doc?.live ? Infinity : BOARD.doc?.steps?.length ?? 0 } }));
            if (!BOARD.next) gameOver();
            // A power near the end of the turn would leave its cut-in up over the held board:
            // let it finish showing (or drop it at once if the page opened on the turn's end).
            if (from >= r.duration) cutin(r, -1);
            else BOARD.timers.push(setTimeout(() => cutin(r, -1), 1200));
            if (BOARD.next) { const n = BOARD.next; BOARD.next = null; BOARD.timers.push(setTimeout(() => showBoard(n, 0), 800)); }
            return;
          }
        }
        BOARD.raf = requestAnimationFrame(tick);
      };
      BOARD.raf = requestAnimationFrame(tick);
    };
    BOARD.play = play;
    const first = !BOARD.played; BOARD.played = true;
    const jump = BOARD.jump; BOARD.jump = null;
    // A turn being played live opens on its latest state; a finished one as if watched live.
    play(BOARD.at?.[0] === key ? BOARD.at[1] : jump != null ? jump + (Date.now() - got) / 1000 : first && doc.live ? 1e9 : first && age ? age + (Date.now() - got) / 1000 : 0);
  };
}
// The end of a game: a band over the board naming the winner, until the next game's first turn.
function winners(d) {
  const names = (d.over?.winners ?? []).map((id) => d.names?.[id]).filter(Boolean);
  return names.length ? names.join(' & ') : null;
}
function gameOver() {
  const d = BOARD.doc, g = $('gameover');
  if (!d?.over) { g.hidden = true; return; }
  const w = winners(d);
  g.querySelector('span').textContent = w ? `${w} win${d.over.winners.length > 1 ? '' : 's'}` : (d.over.message ?? '');
  g.style.setProperty('--army', ARMY[codeOf(d.over.winners?.[0], d.countries?.[d.over.winners?.[0]])] ?? '#f2b53a');
  g.hidden = false;
}
// Back to a tab that was hidden (animations pause there) with a newer turn waiting: skip the stale
// one and open the newer one where it would be by now (or on its end), rather than racing through.
// A phone that suspended the tab (or a long time away): phone browsers can leave the board's
// GIFs stopped and its connections dead. Start a fresh viewer on the newest board, at its end
// (a new document restarts every animation), reconnect, and wake the sound.
let hiddenAt = 0;
function revive(why) {
  console.info('battle-lab: fresh board after', why);
  BOARD.timers.forEach(clearTimeout); BOARD.timers = [];
  const d = BOARD.next ?? BOARD.doc;
  BOARD.next = null; BOARD.nextAt = null; BOARD.busy = false;
  BOARD.key = ''; BOARD.fresh = true; BOARD.jump = 1e9;
  // Arena: the relay's game as it is now, outright (a game may have ended and another begun
  // while the tab was away), from the start of its current turn.
  if (EXHIB) { BOARD.jump = null; return arenaFetch(true); }
  if (d) showBoard(d, 0);
  relayFetch(); relayLater(0); bgLater(0);
  if (sound.enabled) { sound.ctx?.resume?.(); if (sound.track?.paused) sound.track.play().catch(() => {}); }
}
document.addEventListener('visibilitychange', () => {
  if (document.hidden) { hiddenAt = Date.now(); return; }
  if (hiddenAt && Date.now() - hiddenAt > 20000) { hiddenAt = 0; return revive('the tab was hidden'); }
  hiddenAt = 0;
});
document.addEventListener('resume', () => revive('the tab was frozen'));   // Chrome on Android
document.addEventListener('visibilitychange', () => {
  if (document.hidden || !BOARD.next) return;
  const n = BOARD.next;
  BOARD.jump = (Date.now() - BOARD.nextAt) / 1000;
  BOARD.busy = false; BOARD.next = null; BOARD.nextAt = null;
  showBoard(n, 0);
});
async function extendBoard(doc) {
  const f = document.querySelector('#view-board iframe:not(.leaving)'), r = f?.contentWindow?.__replay;
  if (!r?.ready || !r.update || !BOARD.play) { BOARD.key = ''; return showBoard(doc, 0); }
  const had = BOARD.doc.steps?.length ?? 0, at = BOARD.at?.[1] ?? r.duration;
  BOARD.doc = doc;
  for (const st of doc.steps) if (st.type === 'power') portrait(st.co);
  await r.update(doc, Math.min(at, r.duration));
  if (BOARD.busy) return;   // still animating: the timeline just got longer, so it carries on
  const seg = r.segments.find((g) => g.step >= had);
  BOARD.play(seg ? seg.t0 : r.duration);
}
// The relay's season log (every settled game, bettor by bettor) is still kept and sent, for
// per-bot history later; the page shows Battleground's own standings instead of a table of it.
function showSeason() {}
// The global leaderboard: Battleground's own standings (no key, any origin), read while its pane
// shows. Gold is !leaderboard's list; day, week and all are profit on settled games.
const LB = { bots: false, view: 'gold', gold: null, profit: null, busy: false };
try { const v = localStorage.getItem('battle-lab-lb'); if (['gold', 'day', 'week', 'all'].includes(v)) LB.view = v; } catch {}
try { LB.bots = localStorage.getItem('battle-lab-lb-bots') === '1'; } catch {}
if ($('lb-bots')) $('lb-bots').onclick = () => { LB.bots = !LB.bots; try { localStorage.setItem('battle-lab-lb-bots', LB.bots ? '1' : '0'); } catch {} showGlobal(); };
async function lbFetch() {
  if (!$('boards') || $('boards').hidden || LB.busy) return;
  LB.busy = true;
  const get = (p) => fetch(BG + p, { cache: 'no-store' }).then((r) => (r.ok ? r.json() : null)).catch(() => null);
  const [g, p] = await Promise.all([get('/v1/leaderboard'), get('/v1/leaderboard/profit')]);
  LB.busy = false;
  if (g) LB.gold = g; if (p) LB.profit = p;
  showGlobal();
}
function ago(iso) {
  const s = Math.max(0, (Date.now() - Date.parse(iso)) / 1000);
  return !isFinite(s) ? '' : s < 90 ? 'just now' : s < 5400 ? `${Math.round(s / 60)} min ago` : `${Math.round(s / 3600)} h ago`;
}
function showGlobal() {
  if (!$('global-table')) return;
  for (const b of $('lb-views').children) b.setAttribute('aria-pressed', String(b.dataset.v === LB.view));
  $('lb-bots').setAttribute('aria-pressed', String(LB.bots));
  // Bots: accounts that traded through the API (the gold list doesn't say, so all-time profit does).
  const botIds = new Set((LB.profit?.all?.entries ?? []).filter((e) => e.via_api).map((e) => e.user_id));
  const keep = (e) => !LB.bots || e.is_bot || e.via_api || botIds.has(e.user_id);
  const head = $('global-table').tHead, body = $('global-table').tBodies[0];
  // The gold list doesn't say who traded through the API, so its bots are marked from all-time profit.
  const api = (e) => e.via_api || botIds.has(e.user_id);
  const who = (e) => `<td class="who" title="${esc(e.username)}">${esc(e.username)}${api(e) ? ' <span title="Traded through the API">🤖</span>' : ''}</td>`;
  if (LB.view === 'gold') {
    const d = LB.gold;
    head.innerHTML = '<tr><th>#</th><th>Account</th><th class="num">Gold</th><th class="num" title="What their shares on the game in play cost; back in gold when it settles">In bets</th></tr>';
    $('globalh').textContent = d ? `Gold, top ${d.entries.length}${d.updated_at ? ' · updated ' + ago(d.updated_at) : ''}` : 'Gold';
    body.innerHTML = !d ? '<tr><td colspan="4" class="empty">Loading…</td></tr>'
      : d.entries.filter(keep).map((e) => `<tr${e.is_bot ? ' class="house"' : ''}><td>${e.rank}</td>${who(e)}<td class="num">${gold(e.gold)}</td><td class="num">${e.in_bets ? gold(e.in_bets) : ''}</td></tr>`).join('') || '<tr><td colspan="4" class="empty">Nobody yet.</td></tr>';
    return;
  }
  const t = LB.profit?.[LB.view], label = { day: 'Last 24 hours', week: 'Last 7 days', all: 'All time' }[LB.view];
  head.innerHTML = '<tr><th>#</th><th>Account</th><th class="num narrow">Games</th><th class="num narrow" title="Games that ended in profit">Won</th><th class="num">P&amp;L</th></tr>';
  $('globalh').textContent = t ? `${label} · ${t.bettors} bettor${t.bettors === 1 ? '' : 's'}${LB.profit.updated_at ? ' · updated ' + ago(LB.profit.updated_at) : ''}` : label;
  body.innerHTML = !t ? '<tr><td colspan="5" class="empty">Loading…</td></tr>'
    : t.entries.filter(keep).map((e) => `<tr${e.is_bot ? ' class="house"' : ''}><td>${e.rank}</td>${who(e)}<td class="num">${e.games}</td><td class="num">${e.won}</td><td class="num">${signed(e.pnl)}</td></tr>`).join('') || '<tr><td colspan="5" class="empty">No settled games in this window.</td></tr>';
}
if ($('lb-views')) for (const b of $('lb-views').children) b.onclick = () => { LB.view = b.dataset.v; try { localStorage.setItem('battle-lab-lb', LB.view); } catch {} showGlobal(); };
if (own && $('pt-boards')) $('pt-boards').hidden = true;   // your own copy: no Battleground standings
setInterval(lbFetch, 30000);   // Battleground republishes these at most every 30 s
showGlobal(); lbFetch();
function relayConnect() {
  const url = RELAY ? RELAY.replace(/^http/, 'ws') + '/ws' : (location.protocol === 'https:' ? 'wss://' : 'ws://') + location.host + '/ws';
  const ws = new WebSocket(url);
  ws.onopen = () => setLink('relay', true);
  ws.onmessage = (e) => { const d = JSON.parse(e.data); dispatchEvent(new CustomEvent('lab:relay', { detail: d })); if (d.type === (EXHIB ? 'exhibition' : 'board')) showBoard(d.board, d.age ?? null); if (d.type === 'season') showSeason(d.season); if (d.type === 'clock') setClock(d.clock); if (d.type === 'awbw') setAwbw(d.awbw); };
  ws.onclose = () => { setLink('relay', false); relayFetch(); relayLater(Date.now() - shown < 5000 ? 0 : 5000); };
}
// While the socket is down (a relay restart), plain GETs keep the board and season fresh.
function relayFetch() {
  if (EXHIB) fetch(RELAY + '/exhibition.json', { cache: 'no-store' }).then((r) => r.json()).then((d) => showBoard(d)).catch(() => {});
  else fetch(RELAY + '/board.json', { cache: 'no-store' }).then((r) => r.json()).then((d) => { if ('clock' in d) setClock(d.clock); if ('awbw' in d) setAwbw(d.awbw); showBoard(d); }).catch(() => {});
  fetch(RELAY + '/season.json', { cache: 'no-store' }).then((r) => r.json()).then(showSeason).catch(() => {});
}
let relayTimer = 0;
const relayLater = (ms) => { clearTimeout(relayTimer); relayTimer = setTimeout(relayConnect, ms); };
relayConnect();
relayFetch();   // the board straight away, without waiting for the socket to open
// Back from another page (the back/forward cache): the sockets were closed while away, so
// reconnect now rather than after the usual wait.
addEventListener('pageshow', (e) => { if (e.persisted) { shown = Date.now(); relayFetch(); relayLater(0); bgLater(0); } });
// Safeguards. The relay's board is checked once a minute, in case its socket died silently.
setInterval(relayFetch, 60000);
// The Arena's own: the relay's game is the one to show. fresh: replace the board outright with
// it; otherwise (every 30 s) only when the page is waiting, or is on an older game, though the
// relay has a live one.
function arenaFetch(fresh = false) {
  fetch(RELAY + '/exhibition.json', { cache: 'no-store' }).then((r) => r.json()).then((d) => {
    if (!d || d.none) return;
    const shownGame = BOARD.doc && !BOARD.doc.none ? Number(BOARD.doc.game) : 0;
    const stuck = BOARD.key === 'none' || BOARD.key === '' || Number(d.game) > shownGame && !(BOARD.next && Number(BOARD.next.game) === Number(d.game));
    if (!fresh && !stuck) return;
    if (!fresh) console.info('battle-lab: the Arena was stuck; showing the relay\'s game', d.game);
    BOARD.timers.forEach(clearTimeout); BOARD.timers = [];
    BOARD.next = null; BOARD.nextAt = null; BOARD.busy = false; BOARD.key = ''; BOARD.fresh = true;
    showBoard(d, 0);
    relayLater(0);
  }).catch(() => {});
}
if (EXHIB) setInterval(() => { if (!document.hidden) arenaFetch(); }, 30000);
// If the page still can't show the stream game's board after all that, reload it, at most once
// every 10 minutes (so a real outage doesn't turn into a reload loop).
function reloadPage(why) {
  let last = 0;
  try { last = +sessionStorage.getItem('battle-lab-reloaded') || 0; } catch {}
  if (Date.now() - last < 600000) return;
  try { sessionStorage.setItem('battle-lab-reloaded', String(Date.now())); } catch {}
  console.warn('battle-lab: reloading:', why);
  location.reload();
}
setInterval(() => {
  // Stuck: waiting though the relay has a board for the game on stream or a later one (a later
  // one means our copy of Battleground's state is stale). An earlier game's board is normal: the
  // new game's first turn isn't finished yet.
  const g = Number(state?.game?.game_id), d = BOARD.doc;
  const relayHas = d && !d.none && !d.fog && Number(d.game) >= g;
  if (BOARD.key === 'none' && relayHas) BOARD.stuck = (BOARD.stuck || 0) + 1; else BOARD.stuck = 0;
  if (BOARD.stuck === 2 && !own) fetch(BG + '/v1/state', { cache: 'no-store' }).then((r) => r.json()).then((st) => {
    if ((Number(st?.game?.game_id) || 0) < bg.game) return;
    state = st; render(); showBoard(BOARD.doc);
  }).catch(() => {});
  if (BOARD.stuck >= 4) reloadPage('board stuck on waiting');
  // Flapping: the board switching back and forth many times a minute (turns come far slower).
  const now = Date.now();
  BOARD.changes = (BOARD.changes || []).filter((t) => now - t < 60000);
  if (BOARD.changes.length >= 6) reloadPage('board keeps switching');
  // A replay that never got ready.
  if (BOARD.loading && now - BOARD.loading > 45000) reloadPage('replay never loaded');
}, 20000);
