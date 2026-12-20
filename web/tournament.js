// A tournament's page (/t/SLUG, unlisted): its rules, one table of standings and who plays whom, the
// tier list with each tier's map, and every game (played on AWBW), from the relay's GET
// /tournament/SLUG.json (server/tournament.py). A game opens in a dialog (?game=KEY links straight to
// it). The operator (with the key, from #key=... once) sees each game's password in its dialog and sets
// its AWBW id, creator, a forfeit's winner, or cancels it.
import { lookup } from './map-credit.js';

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
  if ((r.banned || []).length) out.push(`Banned: ${r.banned.join(', ')}`);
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
    case 'not_started': return { text: 'Waiting for players on AWBW', cls: '' };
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

function header(d) {
  const chips = rulesChips(d.rules).map((c) => `<span class="chip">${esc(c)}</span>`).join('');
  const full = d.players.length <= d.max_games + 1;
  const need = d.tiers.filter((t) => !t.fill).map((t) => t.tier), fill = d.tiers.filter((t) => t.fill).map((t) => t.tier);
  const fmt = `${d.players.length} players, ${d.games.length} games: ${full ? 'everyone plays everyone once' : `one game per pairing, ${d.max_games} each`}. `
    + `Each player gets at least one ${need.join(', ')} game${fill.length ? `; ${fill.join(', ')} fills the rest` : ''}. Pick either seat.`;
  const tags = (p) => (p.tbd ? `<span class="tag">${esc(p.label || 'name to come')}</span>` : '') + (p.maybe ? '<span class="tag">maybe</span>' : '') + (p.dropped ? '<span class="tag">dropped out</span>' : '');
  const marked = d.players.filter((p) => p.tbd || p.maybe || p.dropped);
  return `<h2>${esc(d.name)}</h2>
    <div class="rules">${chips}<span class="chip wrap">${coRule(d)}</span></div>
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
    return `<td class="${cls}"><button type="button" class="cell" data-game="${esc(g.key)}" aria-label="${esc(`${g.tier}: ${r.name} vs ${c}${res ? `, ${res}` : ''}`)}"><span class="tier${g.fill ? ' fill' : ''}">${esc(g.tier)}</span><span class="res">${esc(res)}</span></button></td>`;
  }).join('')}<td class="n">${r.wins}–${r.losses}${draws ? `–${r.draws}` : ''}</td><td class="n">${r.left}</td></tr>`).join('');
  return `<section class="card"><h3>Standings</h3>
    <div class="scroll"><table class="grid">${head}${body}</table></div>
    <p class="muted">Read across: the row player’s game against each column. ${esc(d.tiebreak)}</p></section>`;
}

function tiersCard(d) {
  const rows = d.tiers.map((g) => {
    const t = g.tier;
    const mp = g && g.map && g.map.id ? `${ext(g.map.url, esc(g.map.name || `Map ${g.map.id}`))}<span class="author" data-mid="${g.map.id}"></span>${g.map.labs ? `<div class="muted">Labs: ${esc(g.map.labs)}</div>` : ''}` : '';
    const tr = g ? mapRules(d, g).join(' · ') : '';
    return `<tr><td><span class="tier${g.fill ? ' fill' : ''}">${esc(t)}</span></td><td>${mp}</td><td class="trule-cell">${tr ? `<span class="trule">${esc(tr)}</span>` : ''}</td></tr>`;
  }).join('');
  const alts = d.alternates.length ? `<p class="muted">Alternate maps: ${d.alternates.map((a) => ext(a.url, esc(a.name || a.id)) + `<span class="author" data-mid="${a.id}"></span>`).join(', ')}</p>` : '';
  return `<section class="card"><h3>Maps</h3>
    ${d.tiers.some((t) => t.fill) ? '<p class="muted">Dashed: fills a player\u2019s schedule.</p>' : ''}
    <div class="scroll"><table class="t tiers"><tr><th>Tier</th><th>Map</th><th>Map rules</th></tr>${rows}</table></div>${alts}</section>`;
}

function gamesCard(d) {
  const list = d.games.map((g) => {
    const st = status(g), [a, b] = pair(g);
    return `<li><button type="button" class="game${g.status === 'cancelled' ? ' cancelled' : ''}" data-game="${esc(g.key)}">
      <span class="tier${g.fill ? ' fill' : ''}">${esc(g.tier)}</span><span class="who">${esc(a)} vs ${esc(b)}</span>
      <span class="map muted">${esc(g.map.name || '')}</span>${mapRules(d, g).length ? `<span class="trule">${esc(mapRules(d, g).join(' · '))}</span>` : ''}<span class="st ${st.cls}">${esc(st.text)}</span></button></li>`;
  }).join('');
  return `<section class="card"><h3>Games</h3><ul class="games">${list}</ul></section>`;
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

function dialogHtml(d, g) {
  const st = status(g), [a, b] = pair(g), cos = allowed(d, g), rules = mapRules(d, g);
  const links = g.awbw ? `<div class="acts">${ext(g.awbw_url, 'Open on AWBW')}<a class="btn" href="${esc(g.replay_url)}">Watch on Battle Lab</a></div>` : '';
  return `<div class="dhead"><span class="tier${g.fill ? ' fill' : ''}">${esc(g.tier)}</span><h3 id="gd-title">${esc(a)} vs ${esc(b)}</h3>
      <button type="button" class="x" data-close aria-label="Close">×</button></div>
    <p class="st ${st.cls}">${esc(st.text)}</p>
    ${links}
    <dl>
      <dt>Map</dt><dd>${g.map.id ? `${ext(g.map.url, esc(g.map.name || g.map.id))}<span class="author" data-mid="${g.map.id}"></span>${g.map.labs ? ` · Labs: ${esc(g.map.labs)}` : ''}` : '–'}</dd>
      ${rules.length ? `<dt>This map</dt><dd class="trule">${esc(rules.join(' · '))}</dd>` : ''}
      <dt>COs</dt><dd>${cos ? esc(cos.join(', ')) : `${esc(g.tier)} or lower on ${ext(TIERS_PAGE, esc(tierListName(d)))}`}</dd>
      <dt>Rules</dt><dd>${esc(rulesChips(d.rules).join(' · '))}</dd>
      <dt>Creates it</dt><dd>${esc(g.creator)}</dd>
    </dl>
    ${g.awbw || g.status === 'cancelled' ? '' : `<details class="create" open><summary>Create on AWBW</summary>${createList(d, g)}</details>`}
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
  $('out').innerHTML = header(d) + tableCard(d) + gamesCard(d) + tiersCard(d);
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
