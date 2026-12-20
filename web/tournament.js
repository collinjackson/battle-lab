// A tournament's page (/t/SLUG, unlisted): its rules, tiers and maps, standings, the schedule grid and
// every game (played on AWBW), from the relay's GET /tournament/SLUG.json (server/tournament.py). The operator (with the
// key, from #key=... once) sees each game's password and sets its AWBW id, creator and, for a forfeit, winner.
import { lookup } from './map-credit.js';

const RELAY = (window.BATTLE_LAB_RELAY || '').replace(/\/$/, '');
const KEY_STORE = 'battle-lab-tournament-key';
const slug = (location.pathname.match(/^\/t\/([a-z0-9-]+)/) || [])[1] || new URLSearchParams(location.search).get('id') || '';
const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? '').replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' })[c]);
const num = (n) => Number(n).toLocaleString('en-US');
const ext = (href, text) => `<a href="${esc(href)}" target="_blank" rel="noopener">${text}</a>`;

const m = location.hash.match(/key=([^&]+)/);
if (m) { localStorage.setItem(KEY_STORE, decodeURIComponent(m[1])); history.replaceState(null, '', location.pathname + location.search); }
let operator = false;
let doc = null;
let passwords = {};   // the operator's view only (GET /tournament/SLUG/secrets.json)

// A map's own unit rules: Lab-only units (rules.lab_units_by_map) and bans (rules.banned_by_map), each {map id: [units]}.
const labOnly = (d, mid) => [...((d.rules.lab_units_by_map || {})[String(mid)] || [])];   // rules.lab_units (every game) is in the rules line
const bannedOn = (d, mid) => [...((d.rules.banned_by_map || {})[String(mid)] || [])];    // rules.banned_by_map {map id: [units]}
const tierRule = (d, g) => [(d.tier_rules || {})[g.tier], ...bannedOn(d, g.map && g.map.id).map((u) => `${u} banned`),
  ...labOnly(d, g.map && g.map.id).map((u) => `${u}: Lab only`)].filter(Boolean);
const tierNo = (t) => Number(String(t).replace(/\D/g, '')) || 0;

function rulesChips(r) {
  const out = [];
  if (r.funds) out.push(`High Funds: ${num(r.funds)} per property`);
  if (r.fog === false) out.push('Fog off'); else if (r.fog) out.push('Fog on');
  if (r.powers === false) out.push('CO powers off'); else out.push('CO powers on');
  if (r.weather) out.push(`Weather: ${r.weather}`);
  const banned = r.banned || [];
  if (banned.length) out.push(`Banned: ${banned.join(', ')}`);
  const lab = Array.isArray(r.lab_units) ? r.lab_units.join(', ') : r.lab_units;
  if (lab) out.push(`Lab only: ${lab}`);
  const c = r.clock;
  if (c) out.push(`Clock: ${c.initial_minutes} min + ${c.increment_minutes} min a turn, at most ${c.max_days_per_turn} days a turn`);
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

function allowed(cot, tier) {
  // A Tn game: COs of tier n and weaker (higher numbers); T0 never.
  const n = tierNo(tier);
  return Object.keys(cot).filter((t) => tierNo(t) >= Math.max(1, n)).flatMap((t) => cot[t]);
}

function header(d) {
  const chips = rulesChips(d.rules).map((c) => `<span class="chip">${esc(c)}</span>`).join('');
  const people = d.players.map((p) => `<span class="who-row">${esc(p.name)}${p.tbd ? `<span class="tag">${esc(p.label || 'name to come')}</span>` : ''}${p.maybe ? '<span class="tag">maybe</span>' : ''}${p.dropped ? '<span class="tag">dropped out</span>' : ''}</span>`).join(', ');
  const full = d.players.length <= d.max_games + 1;
  const need = d.tiers.filter((t) => !t.fill).map((t) => t.tier), fill = d.tiers.filter((t) => t.fill).map((t) => t.tier);
  const fmt = `${d.players.length} players, ${d.games.length} games: ${full ? 'everyone plays everyone once' : `one game per pairing, ${d.max_games} each`}. `
    + `Each player gets at least one ${need.join(', ')} game${fill.length ? `; ${fill.join(', ')} fills the rest` : ''}. Pick either seat.`;
  return `<h2>${esc(d.name)}</h2>
    <div class="rules">${chips}</div>
    <p class="muted">${esc(fmt)}</p>
    <p class="muted">Players: ${people}${d.out.length ? ` · Sitting out: ${d.out.map((p) => esc(p.name)).join(', ')}` : ''}</p>`;
}

function tiersCard(d) {
  const byTier = Object.fromEntries(d.tiers.map((t) => [t.tier, t]));
  const cot = d.co_tiers || Object.fromEntries(d.tiers.map((t) => [t.tier, null]));
  const rows = Object.keys(cot).map((t) => {
    const g = byTier[t];
    const mp = g && g.map && g.map.id ? `${ext(g.map.url, esc(g.map.name || `Map ${g.map.id}`))}<span class="author" data-mid="${g.map.id}"></span>${g.map.labs ? `<div class="muted">Labs: ${esc(g.map.labs)}</div>` : ''}` : '';
    const tr = g ? tierRule(d, g).join(' · ') : '';
    return `<tr><td><span class="tier${g && g.fill ? ' fill' : ''}">${esc(t)}</span></td><td class="cos">${tr ? `<div class="trule">${esc(tr)}</div>` : ''}${!cot[t] ? '<span class="muted">List to come</span>' : t === 'T0' ? `<span class="off">${esc(cot[t].join(', '))}</span> (never)` : esc(cot[t].join(', '))}</td><td>${mp}</td></tr>`;
  }).join('');
  const alts = d.alternates.length ? `<p class="muted">Alternate maps: ${d.alternates.map((a) => ext(a.url, esc(a.name || a.id)) + `<span class="author" data-mid="${a.id}"></span>`).join(', ')}</p>` : '';
  return `<section class="card"><h3>Tiers and maps</h3>
    <p class="muted">${d.tier_list === 'hf' ? 'AWBW High Funds tiers' : 'AWBW Standard tiers'}. A Tn game allows COs of tier n or weaker (T1 game: T1 through T4).${d.co_tiers ? '' : ' The CO list for each tier is to come.'}${d.tiers.some((t) => t.fill) ? ' Dashed: fills a player’s schedule.' : ''}</p>
    <div class="scroll"><table class="t tiers"><tr><th>Tier</th><th>COs</th><th>Map</th></tr>${rows}</table></div>${alts}</section>`;
}

function standingsCard(d) {
  const rows = d.standings.map((r) => `<tr><td class="n">${r.rank}</td><td>${esc(r.name)}</td><td class="n">${r.wins}</td><td class="n">${r.losses}</td>${d.standings.some((x) => x.draws) ? `<td class="n">${r.draws}</td>` : ''}<td class="n">${r.left}</td></tr>`).join('');
  return `<section class="card"><h3>Standings</h3>
    <div class="scroll"><table class="t"><tr><th class="n">#</th><th>Player</th><th class="n">W</th><th class="n">L</th>${d.standings.some((x) => x.draws) ? '<th class="n">D</th>' : ''}<th class="n">Left</th></tr>${rows}</table></div>
    <p class="muted">${esc(d.tiebreak)}</p></section>`;
}

function gridCard(d) {
  const names = d.players.map((p) => p.name);
  const at = {};
  for (const g of d.games) { at[g.players[0] + '\u0000' + g.players[1]] = g; at[g.players[1] + '\u0000' + g.players[0]] = g; }
  const head = `<tr><th></th>${names.map((n) => `<th class="col" scope="col">${esc(n)}</th>`).join('')}</tr>`;
  const body = names.map((r) => `<tr><th class="row" scope="row">${esc(r)}</th>${names.map((c) => {
    if (r === c) return '<td class="self" aria-hidden="true"></td>';
    const g = at[r + '\u0000' + c];
    if (!g) return '<td class="none" title="They don’t meet"></td>';
    let cls = '', res = '';
    if (g.winner) { cls = g.winner === r ? 'won' : 'lost'; res = g.winner === r ? 'won' : 'lost'; }
    else if (g.status === 'in_progress') { cls = 'live'; res = `day ${g.day || 1}`; }
    else if (g.status === 'draw') res = 'draw';
    else if (g.status === 'cancelled') { cls = 'cancelled'; res = 'cancelled'; }
    return `<td class="${cls}"><a href="#g-${esc(g.key)}" title="${esc(`${g.tier}: ${r} vs ${c}`)}"><span class="tier${g.fill ? ' fill' : ''}">${esc(g.tier)}</span><span class="res">${res}</span></a></td>`;
  }).join('')}</tr>`).join('');
  return `<section class="card"><h3>Schedule</h3>
    <div class="scroll"><table class="grid">${head}${body}</table></div>
    <div class="legend"><span>Read across: the row player’s game.</span><span><i style="background:color-mix(in srgb, var(--up) 22%, transparent)"></i>won</span><span><i style="background:color-mix(in srgb, var(--down) 18%, transparent)"></i>lost</span><span><i style="border-style:dotted"></i>don’t meet</span></div></section>`;
}

function createHelp(d, g) {
  const [a, b] = g.players, r = d.rules;
  const cos = d.co_tiers ? allowed(d.co_tiers, g.tier) : null;
  const items = [
    g.map.id ? `Map: ${ext(g.map.url, esc(g.map.name || g.map.id))} (create the game from its page)${g.map.labs ? `; Labs: ${esc(g.map.labs)}` : ''}` : '',
    `Game name: <code>${esc(`${d.awbw_prefix} ${g.tier}: ${a} vs ${b}`)}</code>`,
    tierRule(d, g).length ? `This map: ${esc(tierRule(d, g).join(' · '))}` : '',
    r.funds ? `Funds: ${num(r.funds)}` : '',
    `Fog of war: ${r.fog ? 'on' : 'off'}`,
    r.weather ? `Weather: ${esc(r.weather)}` : '',
    r.clock ? `Clock: ${r.clock.initial_minutes} min to start, +${r.clock.increment_minutes} min a turn, at most ${r.clock.max_days_per_turn} days a turn` : '',
    `CO powers: ${r.powers === false ? 'off' : 'on'}`,
    (r.banned || []).length ? `Banned units: ${esc(r.banned.join(', '))}` : '',
    'Everything else: AWBW’s default',
    cos ? `COs (${esc(g.tier)} or weaker): ${esc(cos.join(', '))}` : `COs: ${esc(g.tier)} or weaker on ${d.tier_list === 'hf' ? 'AWBW’s High Funds tiers' : 'AWBW’s Standard tiers'}`,
    `${esc(g.creator)} creates the game; either seat. Send its link to the organizer so it shows here.`,
  ].filter(Boolean);
  return `<details class="create"><summary>Create on AWBW</summary><ul>${items.map((i) => `<li>${i}</li>`).join('')}</ul></details>`;
}

function opForm(g) {
  const [a, b] = g.players;
  const sel = (v) => (g.winner === v && g.status === 'finished' ? ' selected' : '');
  const csel = (v) => (g.creator === v ? ' selected' : '');
  return `<form class="op" data-a="${esc(a)}" data-b="${esc(b)}">
    <input name="awbw" inputmode="numeric" placeholder="AWBW game id" value="${g.awbw || ''}" aria-label="AWBW game id">
    <select name="creator" aria-label="Creator"><option${csel(a)} value="${esc(a)}">${esc(a)} creates</option><option${csel(b)} value="${esc(b)}">${esc(b)} creates</option></select>
    <select name="winner" aria-label="Winner (forfeit)"><option value="">Winner from AWBW</option><option${sel(a)}>${esc(a)}</option><option${sel(b)}>${esc(b)}</option></select>
    <label><input type="checkbox" name="cancelled"${g.status === 'cancelled' ? ' checked' : ''}> Cancelled</label>
    <button class="btn">Save</button><span class="err" role="status"></span></form>`;
}

function gamesCard(d) {
  const list = d.games.map((g) => {
    const st = status(g), [a, b] = [...g.players].sort((x, y) => x.toLowerCase().localeCompare(y.toLowerCase()));
    const who = esc;
    const links = g.awbw ? `<a class="btn" href="${esc(g.replay_url)}">Watch on Battle Lab</a>${ext(g.awbw_url, 'AWBW game')}` : '';
    return `<article class="game${g.status === 'cancelled' ? ' cancelled' : ''}" id="g-${esc(g.key)}">
      <div class="top"><span class="tier${g.fill ? ' fill' : ''}">${esc(g.tier)}</span><span class="who">${who(a)} vs ${who(b)}</span><span class="st ${st.cls}">${esc(st.text)}</span></div>
      <div class="line muted">${g.map.id ? `${ext(g.map.url, esc(g.map.name || g.map.id))}<span class="author" data-mid="${g.map.id}"></span> · ` : ''}${esc(g.creator)} creates it on AWBW</div>
      ${tierRule(d, g).length && g.status !== 'cancelled' ? `<div class="line trule">${esc(tierRule(d, g).join(' · '))}</div>` : ''}
      ${links ? `<div class="acts">${links}</div>` : ''}
      ${g.awbw || g.status === 'cancelled' ? '' : createHelp(d, g)}
      ${operator ? opForm(g) : ''}
    </article>`;
  }).join('');
  return `<section class="card"><h3>Games</h3><div class="games">${list}</div></section>`;
}

async function authors() {
  for (const el of document.querySelectorAll('.author[data-mid]')) {
    const c = await lookup(RELAY, { id: el.dataset.mid });
    if (c && c.author) el.textContent = ` by ${c.author}`;
  }
}

function render() {
  const d = doc;
  document.title = `Battle Lab · ${d.name}`;
  $('out').innerHTML = header(d) + standingsCard(d) + gridCard(d) + tiersCard(d) + gamesCard(d);
  authors();
  if (location.hash.startsWith('#g-')) document.getElementById(location.hash.slice(1))?.scrollIntoView();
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
setInterval(() => { if (document.visibilityState === 'visible') load(); }, 60_000);
