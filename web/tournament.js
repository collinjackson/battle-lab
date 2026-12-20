// A tournament's page (/t/SLUG, unlisted): its rules and one table of standings and who plays whom
// (each game's tier and map; games are played on AWBW), from the relay's GET
// /tournament/SLUG.json (server/tournament.py). A game opens in a dialog (?game=KEY links straight to
// it). The operator (with the key, from #key=... once) sees each game's password in its dialog and sets
// its AWBW id, creator, a forfeit's winner, or cancels it.
import { lookup } from './map-credit.js';
import { portrait } from './co-portrait.js';

const RELAY = (window.BATTLE_LAB_RELAY || '').replace(/\/$/, '');
const KEY_STORE = 'battle-lab-tournament-key';
const NAME_MAX = 40;   // AWBW's longest game name
const slug = (location.pathname.match(/^\/t\/([a-z0-9-]+)/) || [])[1] || new URLSearchParams(location.search).get('id') || '';
const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? '').replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' })[c]);
const num = (n) => Number(n).toLocaleString('en-US');
const ext = (href, text) => `<a href="${esc(href)}" target="_blank" rel="noopener">${text}</a>`;
const alpha = (a, b) => a.toLowerCase().localeCompare(b.toLowerCase());

const m = location.hash.match(/key=([^&]+)/);
if (m) { localStorage.setItem(KEY_STORE, decodeURIComponent(m[1])); history.replaceState(null, '', location.pathname + location.search); }
let operator = false;
let doc = null;
let passwords = {};   // the operator's view only (GET /tournament/SLUG/secrets.json)
let openKey = null;   // the game in the dialog
let opener = null;    // what opened it (focus goes back there)

// A map's own unit rules, each {map id: [units]}: bans (rules.unit_bans_by_map, or banned_by_map) and Lab-only units.
const byMap = (o, mid) => [...((o || {})[String(mid)] || [])];
const mapRules = (d, g) => {
  const mid = g.map && g.map.id, r = d.rules;
  return [(d.tier_rules || {})[g.tier], ...byMap(r.unit_bans_by_map || r.banned_by_map, mid).map((u) => `${u} banned`),
    ...byMap(r.lab_units_by_map, mid).map((u) => `${u}: Lab only`), ...byMap(r.co_bans_by_map, mid).map((c) => `${c} banned`)].filter(Boolean);
};
const tierNo = (t) => Number(String(t).replace(/\D/g, '')) || 0;
const tierListName = (d) => (d.tier_list === 'hf' ? 'AWBW High Funds tiers' : 'AWBW Standard tiers');
const clockText = (c) => `${c.initial_minutes} min to start, +${c.increment_minutes} min a turn, at most ${c.max_days_per_turn} days a turn`;

function rulesChips(r) {
  const out = [];
  if (r.funds) out.push(`High Funds: ${num(r.funds)} per property`);
  if (r.fog === false) out.push('Fog off'); else if (r.fog) out.push('Fog on');
  out.push(r.powers === false ? 'CO powers off' : 'CO powers on');
  if (r.weather) out.push(`Weather: ${r.weather}`);
  const lab = Array.isArray(r.lab_units) ? r.lab_units.join(', ') : r.lab_units;
  if (lab) out.push(`Lab only: ${lab}`);
  if (r.clock) out.push(`Clock: ${r.clock.initial_minutes} min + ${r.clock.increment_minutes} min a turn, at most ${r.clock.max_days_per_turn} days a turn`);
  return out;
}

function status(g) {
  switch (g.status) {
    case 'finished': return { text: `${g.winner} won${g.days ? ` on day ${g.days}` : ''}`, cls: 'done' };
    case 'draw': return { text: 'Draw', cls: 'done' };
    case 'cancelled': return { text: 'Cancelled', cls: 'off' };
    case 'in_progress': return { text: `In progress, day ${g.day || 1}`, cls: 'live' };
    case 'not_started': return { text: 'Waiting for players', cls: '' };
    case 'pending': return { text: 'Checking AWBW', cls: '' };
    case 'not_found': return { text: 'Not found on AWBW', cls: '' };
    case 'finished_unknown': return { text: 'Over on AWBW; winner not in this pairing', cls: '' };
    default: return { text: 'Not started', cls: '' };
  }
}

// The COs a game allows: its tier and weaker (higher numbers), T0 never, less the map's CO bans
// (rules.co_bans_by_map {map id: [COs]}). Null without a CO list in the definition.
function allowed(d, g) {
  if (!d.co_tiers) return null;
  const n = tierNo(g.tier), out = byMap(d.rules.co_bans_by_map, g.map && g.map.id);
  return Object.keys(d.co_tiers).filter((t) => tierNo(t) >= Math.max(1, n)).flatMap((t) => d.co_tiers[t]).filter((c) => !out.includes(c));
}
const TIERS_PAGE = 'https://awbw.amarriner.com/co_tiers.php';
const coRule = (d) => `Tn: COs of tier n or lower on ${ext(TIERS_PAGE, d.tier_list === 'hf' ? 'AWBW\u2019s High Funds tier list' : 'AWBW\u2019s Standard tier list')} (T0 banned)`;

const pair = (g) => [...g.players].sort(alpha);
const gameName = (d, g) => { const [a, b] = pair(g); return `${d.awbw_prefix} ${g.tier}: ${a} vs ${b}`.slice(0, NAME_MAX); };

// Each map's exceptions as one short note, maps with the same ones together: "Malachite Trail, Data Downer: no Javier".
function mapNotes(d) {
  const r = d.rules, groups = new Map();
  for (const t of d.tiers) {
    const mid = t.map && t.map.id;
    if (!mid) continue;
    const no = [...byMap(r.unit_bans_by_map || r.banned_by_map, mid), ...byMap(r.co_bans_by_map, mid)];
    const lab = byMap(r.lab_units_by_map, mid);
    const text = [no.length ? `no ${no.join(', ')}` : '', lab.length ? `${lab.join(', ')} Lab only` : ''].filter(Boolean).join('; ');
    if (text) groups.set(text, [...(groups.get(text) || []), t.map.name || `Map ${mid}`]);
  }
  return [...groups].map(([text, maps]) => `${maps.join(', ')}: ${text}`);
}

function header(d) {
  const chips = rulesChips(d.rules).map((c) => `<span class="chip">${esc(c)}</span>`).join('');
  const full = d.players.length <= d.max_games + 1;
  const need = d.tiers.filter((t) => !t.fill).map((t) => t.tier), fill = d.tiers.filter((t) => t.fill).map((t) => t.tier);
  const fmt = `${d.players.length} players, ${d.games.length} games: ${full ? 'everyone plays everyone once' : `one game per pairing, ${d.max_games} each`}. `
    + `Each player gets at least one ${need.join(', ')} game${fill.length ? `; ${fill.join(', ')} fills the rest` : ''}. Pick either seat.`;
  const tags = (p) => (p.tbd ? `<span class="tag">${esc(p.label || 'name to come')}</span>` : '') + (p.maybe ? '<span class="tag">maybe</span>' : '') + (p.dropped ? '<span class="tag">dropped out</span>' : '');
  const marked = d.players.filter((p) => p.tbd || p.maybe || p.dropped);
  return `<h2>${esc(d.name)}</h2>
    <div class="rules">${chips}<span class="chip wrap">${coRule(d)}</span>${mapNotes(d).map((n) => `<span class="chip wrap">${esc(n)}</span>`).join('')}</div>
    <p class="muted">${esc(fmt)}</p>
    ${marked.length || d.out.length ? `<p class="muted">${marked.map((p) => `${esc(p.name)}${tags(p)}`).join(', ')}${d.out.length ? `${marked.length ? ' · ' : ''}Sitting out: ${d.out.map((p) => esc(p.name)).join(', ')}` : ''}</p>` : ''}`;
}

// One table: players by standing, the game against each opponent, then W-L and games left.
function tableCard(d) {
  const rows = d.standings, names = rows.map((r) => r.name);
  const at = {};
  for (const g of d.games) { at[g.players[0] + '\u0000' + g.players[1]] = g; at[g.players[1] + '\u0000' + g.players[0]] = g; }
  const draws = rows.some((r) => r.draws);
  const head = `<tr><th class="who" scope="col">Player</th>${names.map((n) => `<th class="col" scope="col"><span>${esc(n)}</span></th>`).join('')}<th class="n" scope="col">W–L${draws ? '–D' : ''}</th><th class="n" scope="col">Left</th></tr>`;
  const body = rows.map((r) => `<tr><th class="who" scope="row"><span class="rank">${r.rank}</span>${esc(r.name)}</th>${names.map((c) => {
    if (r.name === c) return '<td class="self" aria-hidden="true"></td>';
    const g = at[r.name + '\u0000' + c];
    if (!g) return '<td class="none" title="They don’t meet"></td>';
    let cls = '', res = '';
    if (g.status === 'cancelled') { cls = 'cancelled'; res = 'off'; }
    else if (g.winner) { cls = g.winner === r.name ? 'won' : 'lost'; res = g.winner === r.name ? 'W' : 'L'; }
    else if (g.status === 'in_progress') { cls = 'live'; res = `day ${g.day || 1}`; }
    else if (g.status === 'draw') res = 'D';
    else if (g.status === 'not_started') res = 'open';
    return `<td class="${cls}"><button type="button" class="cell" data-game="${esc(g.key)}" aria-label="${esc(`${g.tier}, ${g.map.name || ''}: ${r.name} vs ${c}${res ? `, ${res}` : ''}`)}" title="${esc(`${g.tier} · ${g.map.name || ''}`)}"><span class="tier${g.fill ? ' fill' : ''}">${esc(g.tier)}</span><span class="mapn">${esc(g.map.name || '')}</span><span class="res">${esc(res)}</span></button></td>`;
  }).join('')}<td class="n">${r.wins}–${r.losses}${draws ? `–${r.draws}` : ''}</td><td class="n">${r.left}</td></tr>`).join('');
  return `<section class="card"><h3>Standings</h3>
    <div class="scroll"><table class="grid">${head}${body}</table></div></section>`;
}

// The game dialog ---------------------------------------------------------------------------------
function createList(d, g) {
  const r = d.rules, cos = allowed(d, g);
  const items = [
    g.map.id ? `Map: ${ext(g.map.url, esc(g.map.name || g.map.id))} (create the game from its page)` : '',
    `Game name: <code>${esc(gameName(d, g))}</code>`,
    operator && passwords[g.key] ? `Password: <code>${esc(passwords[g.key])}</code>` : 'Password: sent to both players by DM',
    r.funds ? `Funds: ${num(r.funds)}` : '',
    `Fog of war: ${r.fog ? 'on' : 'off'}`,
    r.weather ? `Weather: ${esc(r.weather)}` : '',
    `CO powers: ${r.powers === false ? 'off' : 'on'}`,
    r.clock ? `Clock: ${esc(clockText(r.clock))}` : '',
    (() => { const u = [...(r.banned || []), ...byMap(r.unit_bans_by_map || r.banned_by_map, g.map.id)]; return u.length ? `Banned units: ${esc(u.join(', '))}` : ''; })(),
    byMap(r.co_bans_by_map, g.map.id).length ? `Banned COs (besides T0): ${esc(byMap(r.co_bans_by_map, g.map.id).join(', '))}` : '',
    byMap(r.lab_units_by_map, g.map.id).length ? `Lab only: ${esc(byMap(r.lab_units_by_map, g.map.id).join(', '))}` : '',
    'Everything else: AWBW’s default',
    `${esc(g.creator)} creates the game; either seat. Send its link to the organizer so it shows here.`,
  ].filter(Boolean);
  return `<ul>${items.map((i) => `<li>${i}</li>`).join('')}</ul>`;
}

function opForm(g) {
  const [a, b] = pair(g);
  const sel = (v) => (g.winner === v && g.status === 'finished' ? ' selected' : '');
  const csel = (v) => (g.creator === v ? ' selected' : '');
  return `<form class="op" data-a="${esc(a)}" data-b="${esc(b)}">
    <input name="awbw" inputmode="numeric" placeholder="AWBW game id" value="${g.awbw || ''}" aria-label="AWBW game id">
    <select name="creator" aria-label="Creator"><option${csel(a)} value="${esc(a)}">${esc(a)} creates</option><option${csel(b)} value="${esc(b)}">${esc(b)} creates</option></select>
    <select name="winner" aria-label="Winner (forfeit)"><option value="">Winner from AWBW</option><option${sel(a)}>${esc(a)}</option><option${sel(b)}>${esc(b)}</option></select>
    <label><input type="checkbox" name="cancelled"${g.status === 'cancelled' ? ' checked' : ''}> Cancelled</label>
    <button class="btn">Save</button><span class="err" role="status"></span></form>`;
}

const bannedUnits = (d, g) => [...(d.rules.banned || []), ...byMap(d.rules.unit_bans_by_map || d.rules.banned_by_map, g.map && g.map.id)];

// The dialog's map picture: the map's terrain (the relay's copy of AWBW's map_info) drawn by libaw's board
// with AWBW's art (loaded from AWBW when shown), as the editor and the playtest heatmap draw it.
let mapKit = null;
function kit() {
  mapKit ??= (async () => {
    const [M, boardMod, art, terrainT, tmap, sprites, water] = await Promise.all([
      import('/map-core.js'), import('/libaw/web/js/board.js'), import('/libaw/web/js/art.js'),
      fetch('/libaw/data/terrain.json').then((r) => r.json()), fetch('/libaw/web/assets/terrain-map.json').then((r) => r.json()),
      fetch('/libaw/web/assets/sprites.svg').then((r) => r.text()), fetch('/awbw-water.json').then((r) => (r.ok ? r.json() : null)).catch(() => null)]);
    if (!document.getElementById('libaw-sprites')) document.body.append(Object.assign(document.createElement('div'), { id: 'libaw-sprites', hidden: true, innerHTML: sprites }));
    return { terrainT, M, Board: boardMod.Board, art, cat: M.makeCatalog(terrainT, tmap, art.AWBW_COUNTRIES), tmap, water };
  })();
  mapKit.catch(() => { mapKit = null; });
  return mapKit;
}

// Every capturable property on the map, totals only, with AWBW's neutral icons (loaded from AWBW when shown).
const PROPS = [['HQ', 'HQ', 'orangestarhq'], ['City', 'Cities', 'neutralcity'], ['Base', 'Bases', 'neutralbase'],
  ['Airport', 'Airports', 'neutralairport'], ['Port', 'Ports', 'neutralport'], ['ComTower', 'Com Towers', 'neutralcomtower'], ['Lab', 'Labs', 'neutrallab']];
function propCounts(el, terrainT, rows) {
  if (!el) return;
  const n = {};
  for (const r of rows) for (const id of r) { const b = terrainT[String(id)]?.building; if (b) n[b] = (n[b] || 0) + 1; }
  el.replaceChildren(...PROPS.filter(([b]) => n[b]).map(([b, label, icon]) => {
    const s = document.createElement('span'); s.className = 'prop'; s.title = `${label}: ${n[b]}`;
    s.innerHTML = `<img alt="${label}" src="https://awbw.amarriner.com/terrain/aw2/${icon}.gif" width="16" height="16">${n[b]}`;
    return s;
  }));
}
const mapDocs = new Map();
async function drawMap(host) {
  const mid = host.dataset.map;
  try {
    if (!mapDocs.has(mid)) mapDocs.set(mid, fetch(`${RELAY}/tournament/${encodeURIComponent(slug)}/map/${mid}.json`, { credentials: 'omit' }).then((r) => (r.ok ? r.json() : Promise.reject(new Error('no map')))));
    const [k, m] = await Promise.all([kit(), mapDocs.get(mid)]);
    const { map } = k.M.fromCsv(k.cat, m.rows.map((r) => r.join(',')).join('\n'), m.name || '');
    const countries = Object.fromEntries(k.cat.order.map((c) => [c, c]));
    const sheet = k.water ? { url: k.water.sheet, width: k.water.width, height: k.water.height, weathers: k.water.tiles ?? {} } : null;
    const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
    svg.setAttribute('role', 'img'); svg.setAttribute('aria-label', `${m.name || 'The map'}, as AWBW draws it`);
    const b = new k.Board(svg, k.tmap, { art: k.art.awbwArt(countries, { base: k.art.AWBW_STILL_BASE, ...(sheet ? { sheet } : {}) }), capCounts: false, weatherBadge: false, weatherMotion: false });
    b.draw(k.M.boardState(k.cat, map), { order: k.M.countriesOf(k.cat, map).slice(0, 8) });
    b.destroy();
    if (host.isConnected) host.replaceChildren(svg);
    propCounts(host.closest('dialog, body')?.querySelector(`.props[data-props="${mid}"]`), k.terrainT, m.rows);
  } catch { if (host.isConnected) host.replaceChildren(Object.assign(document.createElement('span'), { className: 'muted', textContent: 'View the map on AWBW' })); }
}
function dressDialog(root) {
  for (const img of root.querySelectorAll('img.face[data-co]')) portrait(img.dataset.co).then((src) => { if (src) img.src = src; else img.replaceWith(document.createTextNode('')); });
  const host = root.querySelector('.mapimg[data-map]');
  if (host) drawMap(host);
}

function dialogHtml(d, g) {
  const st = status(g), [a, b] = pair(g), cos = allowed(d, g), rules = mapRules(d, g);
  const join = g.awbw && g.status === 'not_started' ? ext(g.invite_url || `https://awbw.amarriner.com/gameswait.php?games_id=${g.awbw}`, 'Game invite') : '';
  const links = g.awbw ? `<div class="acts">${join || ext(g.awbw_url, 'Open on AWBW')}${g.status === 'not_started' ? '' : `<a class="btn" href="${esc(g.replay_url)}">Watch on Battle Lab</a>`}</div>` : '';
  return `<div class="dhead"><span class="tier${g.fill ? ' fill' : ''}">${esc(g.tier)}</span><h3 id="gd-title">${esc(a)} vs ${esc(b)}</h3>
      <button type="button" class="x" data-close aria-label="Close">×</button></div>
    ${!g.status || ['not_started', 'pending'].includes(g.status) ? '' : `<p class="st ${st.cls}">${esc(st.text)}</p>`}
    ${g.tier_warning ? `<p class="st">Made on AWBW as a ${esc(g.tier_warning.created_as)} game, with ${esc(g.tier_warning.created_as)}'s bans; the schedule now has it at ${esc(g.tier)}.</p>` : ''}
    ${links}
    ${g.map.id ? `<a class="mapimg" href="${esc(g.map.url)}" target="_blank" rel="noopener" title="${esc(g.map.name || '')} on AWBW" data-map="${g.map.id}"><span class="muted">Loading the map\u2026</span></a>` : ''}
    <dl>
      <dt>Map</dt><dd>${g.map.id ? `${ext(g.map.url, esc(g.map.name || g.map.id))}<span class="author" data-mid="${g.map.id}"></span><div class="props" data-props="${g.map.id}"></div>` : '–'}</dd>
      ${rules.length ? `<dt>This map</dt><dd class="trule">${esc(rules.join(' · '))}</dd>` : ''}
      <dt>COs</dt><dd>${cos ? `<div class="faces">${cos.map((c) => `<img class="face" data-co="${esc(c)}" alt="${esc(c)}" title="${esc(c)}" width="32" height="32">`).join('')}${byMap(d.rules.co_bans_by_map, g.map.id).map((c) => `<img class="face banned" data-co="${esc(c)}" alt="${esc(c)} (banned)" title="${esc(c)}: banned on this map" width="32" height="32">`).join('')}</div>` : `${esc(g.tier)} or lower on ${ext(TIERS_PAGE, esc(tierListName(d)))}`}</dd>
      ${bannedUnits(d, g).length ? `<dt>Banned units</dt><dd class="units">${bannedUnits(d, g).map((u) => `<span class="unit" title="${esc(u)}: banned"><img alt="${esc(u)}" src="https://awbw.amarriner.com/terrain/aw2/os${esc(u.toLowerCase().replace(/\s+/g, ''))}.gif" width="24" height="24"><span class="ban" aria-hidden="true"></span></span>`).join('')}</dd>` : ''}
      <dt>Rules</dt><dd>${esc(rulesChips(d.rules).join(' · '))}</dd>
    </dl>
    ${g.awbw || g.status === 'cancelled' ? '' : `<p class="muted">Not created on AWBW yet.</p>`}
    ${operator ? opForm(g) : ''}`;
}

function setGameParam(key) {
  const u = new URL(location.href);
  if (key) u.searchParams.set('game', key); else u.searchParams.delete('game');
  history.replaceState(null, '', u.pathname + u.search);
}

function openGame(key, from) {
  const g = doc && doc.games.find((x) => x.key === key);
  const dlg = $('game-dialog');
  if (!g || !dlg) return;
  openKey = key;
  if (from) opener = from;
  dlg.innerHTML = dialogHtml(doc, g);
  if (!dlg.open) dlg.showModal();
  setGameParam(key);
  authors(dlg);
  dressDialog(dlg);
}

function closeGame() {
  const dlg = $('game-dialog');
  if (dlg.open) dlg.close();
}

async function authors(root = document) {
  for (const el of root.querySelectorAll('.author[data-mid]')) {
    const c = await lookup(RELAY, { id: el.dataset.mid });
    if (c && c.author) el.textContent = ` by ${c.author}`;
  }
}

function render() {
  const d = doc;
  document.title = `Battle Lab · ${d.name}`;
  $('out').innerHTML = header(d) + tableCard(d);
  authors();
  if (openKey && $('game-dialog').open && !document.activeElement?.closest?.('form.op')) openGame(openKey);
}

async function load() {
  if (!slug) { $('out').textContent = 'No tournament named in the address.'; return; }
  let res;
  try { res = await fetch(`${RELAY}/tournament/${encodeURIComponent(slug)}.json`, { credentials: 'omit' }); }
  catch { if (!doc) $('out').textContent = 'The relay is unreachable.'; return; }
  if (res.status === 404) { $('out').textContent = 'No such tournament.'; return; }
  if (!res.ok) { if (!doc) $('out').textContent = `Not available (HTTP ${res.status}).`; return; }
  doc = await res.json();
  if (!document.activeElement?.closest?.('form.op')) render();
}

async function checkKey() {
  const key = localStorage.getItem(KEY_STORE);
  if (!key) return;
  try {
    const r = await fetch(`${RELAY}/tournament/key-check`, { headers: { Authorization: `Bearer ${key}` } });
    operator = r.ok;
    if (r.status === 401) localStorage.removeItem(KEY_STORE);
    if (operator) {
      const s = await fetch(`${RELAY}/tournament/${encodeURIComponent(slug)}/secrets.json`, { headers: { Authorization: `Bearer ${key}` } });
      if (s.ok) passwords = (await s.json()).passwords || {};
    }
  } catch {}
}

document.addEventListener('click', (e) => {
  const b = e.target.closest('[data-game]');
  if (b) { openGame(b.dataset.game, b); return; }
  if (e.target.closest('[data-close]')) closeGame();
});
const dlg = $('game-dialog');
dlg.addEventListener('click', (e) => { if (e.target === dlg) closeGame(); });   // the backdrop
dlg.addEventListener('close', () => {
  openKey = null;
  setGameParam(null);
  // Focus back on what opened it (the cell or row re-rendered meanwhile: find it by its game).
  const key = opener && opener.dataset && opener.dataset.game;
  const back = opener && opener.isConnected ? opener : key ? document.querySelector(`${opener.tagName.toLowerCase()}[data-game="${CSS.escape(key)}"]`) : null;
  back && back.focus();
});

document.addEventListener('submit', async (e) => {
  const f = e.target.closest('form.op');
  if (!f) return;
  e.preventDefault();
  const out = f.querySelector('.err');
  const body = { players: [f.dataset.a, f.dataset.b], awbw: f.awbw.value.trim() || null, winner: f.winner.value || null, creator: f.creator.value, cancelled: f.cancelled.checked };
  try {
    const r = await fetch(`${RELAY}/tournament/${encodeURIComponent(slug)}/game`, {
      method: 'POST', headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${localStorage.getItem(KEY_STORE)}` }, body: JSON.stringify(body) });
    const j = await r.json().catch(() => ({}));
    if (!r.ok) { out.textContent = j.error || `HTTP ${r.status}`; return; }
    out.textContent = 'Saved';
    f.querySelector('input').blur();
    setTimeout(load, 400);
  } catch { out.textContent = 'The relay is unreachable.'; }
});

await checkKey();
await load();
const want = new URLSearchParams(location.search).get('game');
if (want && doc) openGame(want);
setInterval(() => { if (document.visibilityState === 'visible') load(); }, 60_000);
