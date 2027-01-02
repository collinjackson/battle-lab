// The Arena page's Ratings tab: the Arena rated pilot's standings (internally libaw-arena season 0;
// publicly never a bare season number, since Battleground numbers its own seasons) (libaw-arena docs/seasons.md),
// from the relay's copy of the season runner's files (/arena-season/SEASON/standings.json). Each bot's
// Bradley-Terry rating with its uncertainty, games and record; a Verified badge for sealed seats
// (private code, sandboxed by the arena, signed transcripts). Under it, every game with its
// replay and, for sealed seats, its signed transcript. The pilot season is labeled as one.
import { loadRegistry, regBadge } from './registry.js';
import { hydrateMaps } from './map-credit.js';
import { brainLabel } from './recap-text.js';

export const SEASON = '0';
const REPO = 'https://github.com/collinjackson/libaw-arena';
const BARRED = new RegExp('\\bfl' + 'ak', 'i');   // never shown
const safe = (s) => (BARRED.test(String(s ?? '')) ? '' : String(s ?? ''));
// A bot's title: the house bots' own names are public, exactly as written.
const safeBot = (s) => { const n = brainLabel(s ?? ''); return /^FlakBot( 13)?$/.test(n) ? n : safe(s); };
// One CO has the word for a name: a seat's CO that is exactly that name is shown.
const safeCo = (s) => (s === 'Fl' + 'ak' ? s : safe(s));
const esc = (x) => String(x ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const https = (u) => (/^https:\/\/[^\s"'<>]+$/.test(String(u ?? '')) ? String(u) : null);

/** The standings table's rows as HTML (pure: tests call it). titles: bot name -> title. */
export function standingsRows(doc, reg = new Map()) {
  const rows = doc?.rows ?? [];
  if (!rows.length) return '<tr><td colspan="6" class="empty">No games yet.</td></tr>';
  return rows.map((r) => {
    const e = reg.get(r.name);
    const badge = r.kind === 'verified' ? (e?.verified ? regBadge(e, { transcripts: false }) : ' <span class="verified" title="Its code is private, and the Arena runs it without being able to read it. Anyone can check its signed transcripts">Verified</span>') : '';
    const rec = `${r.wins}-${r.draws}-${r.losses}`;
    return `<tr><td class="rank">${r.rank}</td><td class="who"><b>${esc(safeBot(brainLabel(r.title)))}</b>${badge}</td>` +
      `<td class="num" title="Bradley-Terry rating, Elo scale; ± two standard errors">${r.rating}<small class="pm"> ±${r.pm}</small></td>` +
      `<td class="num">${r.games}</td><td class="num" title="won-drawn-lost${r.forfeits ? `; ${r.forfeits} by forfeit` : ''}">${rec}</td></tr>`;
  }).join('');
}

/** One game's line: map, seats with COs, result, replay and transcript links (pure). */
export function gameLine(g, titles) {
  const name = (k) => esc(safeBot(titles[g.seats?.[k]?.bot] ?? g.seats?.[k]?.bot));
  const co = (k) => (safeCo(g.seats?.[k]?.co) ? ` <small class="co">${esc(safeCo(g.seats[k].co))}</small>` : '');
  let res;
  if (g.status === 'void') res = `<span class="void" title="${esc(g.reason ?? '')}">void</span>`;
  else if (!g.winner) res = 'draw';
  else res = `${name(g.winner)} won${g.status === 'forfeit' ? ' (forfeit)' : ''}`;
  const extra = [g.days ? `day ${g.days}` : '', g.status !== 'void' && !g.ranked ? 'unranked' : ''].filter(Boolean).join(', ');
  const links = [];
  if (https(g.replay)) links.push(`<a href="${esc(g.replay)}" target="_blank" rel="noopener">replay</a>`);
  for (const [seat, u] of Object.entries(g.transcripts ?? {})) {
    if (https(u)) links.push(`<a href="${esc(u)}" target="_blank" rel="noopener" title="Seat ${esc(seat)}'s signed transcript: check it with libaw-arena's sealed/verify">transcript</a>`);
  }
  return `<li><span class="gmap"${safe(g.map) ? ` data-map="${esc(safe(g.map))}"` : ''}>${esc(safe(g.map))}</span> ${name('1')}${co('1')} <span class="vs">vs</span> ${name('2')}${co('2')}: ` +
    `${res}${extra ? ` <small class="meta">(${esc(extra)})</small>` : ''}${links.length ? ` · ${links.join(' · ')}` : ''}</li>`;
}

let REG = new Map(), DOC = null, RELAY_AT = '';
const $ = (id) => document.getElementById(id);

function draw() {
  if (!$('xseason')) return;
  const d = DOC;
  const titles = Object.fromEntries((d?.rows ?? []).map((r) => [r.name, brainLabel(r.title)]));
  $('xsh').innerHTML = `Arena ratings <span class="pilot" title="The Arena rated pilot: the rules and caveats are in libaw-arena docs/seasons.md">pilot</span>`;
  $('xsmeta').textContent = d ? `${d.played ?? d.counted} of ${d.scheduled} scheduled games played${d.void ? `, ${d.void} void` : ''}` : 'Loading…';
  $('xst').tHead.innerHTML = '<tr><th class="rank">#</th><th>Bot</th><th class="num">Rating</th><th class="num narrow">Games</th><th class="num">W-D-L</th></tr>';
  $('xst').tBodies[0].innerHTML = d ? standingsRows(d, REG) : '<tr><td colspan="5" class="empty">Loading…</td></tr>';
  const games = (d?.games ?? []).slice().reverse();
  $('xsgames').innerHTML = games.map((g) => gameLine(g, titles)).join('') || '<li class="empty">No games yet.</li>';
  hydrateMaps(RELAY_AT, $('xsgames'));
  $('xsgn').textContent = `Games (${games.length})`;
}

let regAsked = false;
export function seasonFetch(relay) {
  RELAY_AT = relay;
  if (!regAsked) { regAsked = true; loadRegistry().then((m) => { REG = m; draw(); }); }
  return fetch(`${relay}/arena-season/${SEASON}/standings.json`, { cache: 'no-store' })
    .then((r) => (r.ok ? r.json() : null)).then((d) => { if (d) DOC = d; draw(); }).catch(() => draw());
}

export { REPO };
