// Recaps: a tab beside Commentary on both pages listing finished games' recap Shorts (made by the
// relay when a game ends; server/recaps.py), newest first, filtered to Battleground, Arena or all.
// Each plays inline and links to the game (AWBW for Battleground). A play is counted once, the
// first time a video starts on this page view: no cookies, nothing stored about the viewer.
const RELAY = window.BATTLE_LAB_RELAY ?? '';
const $ = (id) => document.getElementById(id);
const page = document.body.dataset.page === 'exhibition' ? 'arena' : 'battleground';
const panes = $('panes') ?? $('xpanes');
const tabs = panes?.querySelector('.tabs');

const css = document.createElement('style');
css.textContent = `
#recaps .rc-list { display: grid; grid-template-columns: repeat(auto-fill, minmax(150px, 1fr)); gap: 12px; margin-top: 4px; }
#recaps .rc { min-width: 0; }
#recaps .rc video { display: block; width: 100%; aspect-ratio: 9 / 16; background: #10141c; border-radius: 8px; object-fit: cover; }
#recaps .rc b { display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 2; line-clamp: 2; overflow: hidden; margin-top: 6px; font-size: 13px; line-height: 1.3; overflow-wrap: anywhere; }
#recaps .rc small { display: block; color: var(--muted); font-size: 12px; line-height: 1.35; }
#recaps .rc .res { display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 2; line-clamp: 2; overflow: hidden; color: var(--ink); font-weight: 600; }
#recaps .rc a { font-size: 12px; }
#recaps .rc .k { display: inline-block; font-size: 11px; font-weight: 700; letter-spacing: .04em; text-transform: uppercase; color: var(--muted); }
#recaps .rc-empty { color: var(--muted); font-size: 13px; }
`;
document.head.append(css);

const tab = document.createElement('button');
tab.setAttribute('role', 'tab'); tab.id = 'rt-recaps'; tab.setAttribute('aria-selected', 'false'); tab.textContent = 'Recaps'; tab.title = 'Recaps'; tab.setAttribute('aria-label', 'Recaps');
const pane = document.createElement('div');
pane.className = 'pane'; pane.id = 'recaps'; pane.hidden = true;
pane.innerHTML = `<div class="seg" role="group" aria-label="Which games">
  <button data-k="" aria-pressed="false">All</button><button data-k="battleground" aria-pressed="false">Battleground</button><button data-k="arena" aria-pressed="false">🤖 Arena</button></div>
  <p class="credit" style="margin:0 0 6px">A Short of each finished game, under a minute, made when it ends.</p>
  <div class="rc-list" id="rc-list"></div><p class="rc-empty" id="rc-empty" hidden></p>`;
if (tabs) { tabs.append(tab); panes.append(pane); }

let kind = page, doc = null, open = false;
const played = new Set();
for (const b of pane.querySelectorAll('.seg button')) {
  b.setAttribute('aria-pressed', String(b.dataset.k === kind));
  b.onclick = () => { kind = b.dataset.k; for (const x of pane.querySelectorAll('.seg button')) x.setAttribute('aria-pressed', String(x === b)); render(); };
}
// Another tab: the page's own code shows its pane; this one steps aside.
tabs?.addEventListener('click', (e) => {
  const t = e.target.closest('[role=tab]');
  if (!t || t === tab) return;
  tab.setAttribute('aria-selected', 'false'); pane.hidden = true; open = false;
  for (const v of pane.querySelectorAll('video')) v.pause();
}, true);
tab.onclick = () => {
  for (const t of tabs.querySelectorAll('[role=tab]')) t.setAttribute('aria-selected', String(t === tab));
  for (const p of panes.querySelectorAll(':scope > .pane')) p.hidden = p !== pane;
  open = true; load();
};

const fmtDay = (iso) => { try { return new Date(iso).toLocaleString([], { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' }); } catch { return ''; } };
const side = (ps, team) => ps.filter((p) => (p.team ?? '') === team).map((p) => `${p.name}${p.co ? ` (${p.co})` : ''}`).join(' & ');
const teamsOf = (ps) => [...new Set(ps.map((p) => p.team ?? ''))];
// "4 greedy, 2 search": a team's brains, most common first; null if any player has none recorded.
function brainsOf(ps) {
  if (!ps.length || ps.some((p) => !p.brain)) return null;
  const n = new Map();
  for (const p of ps) n.set(p.brain, (n.get(p.brain) ?? 0) + 1);
  return [...n].sort((a, b) => b[1] - a[1] || (a[0] < b[0] ? -1 : 1)).map(([b, c]) => `${c} ${b}`).join(', ');
}
const teamName = (t, i) => `Team ${t || String.fromCharCode(65 + i)}`;
const isTeamGame = (r) => (r.players ?? []).length > 2 && teamsOf(r.players).length > 1;
// A team game's short title: each team by its brains. 1v1s and anything else keep the players' names.
function matchup(r) {
  const ps = r.players ?? [], teams = teamsOf(ps);
  if (isTeamGame(r)) {
    const parts = teams.map((t, i) => { const mine = ps.filter((p) => (p.team ?? '') === t), b = brainsOf(mine); return b ? `${teamName(t, i)} (${b})` : null; });
    return parts.every(Boolean) ? parts.join(' vs ') : `${teams.map(teamName).join(' vs ')} \u00b7 ${teams.map((t) => ps.filter((p) => (p.team ?? '') === t).length).join('v')}`;
  }
  return teams.length > 1 && teams.length <= 4 ? teams.map((t) => side(ps, t)).join(' vs ') : ps.map((p) => p.name).join(', ');
}
// The full player list, for a tooltip: "Team A: Roadbot (Koal) & ...".
function roster(r) {
  const ps = r.players ?? [], teams = teamsOf(ps);
  return teams.length > 1 ? teams.map((t, i) => `${teamName(t, i)}: ${side(ps, t)}`).join('\n') : ps.map((p) => `${p.name}${p.co ? ` (${p.co})` : ''}`).join(', ');
}
// "Team B wins · day limit, most properties" from "Towerbot, ... win. (Day limit (15): most properties)".
function outcome(r) {
  const raw = r.result ?? '';
  if (!raw || !isTeamGame(r)) return raw + (raw && r.reason ? ` (${r.reason})` : '');
  const ps = r.players, teams = teamsOf(ps);
  const names = raw.replace(/\s*\(.*$/s, '').replace(/\s+(wins?|won)\.?$/i, '').split(/,\s*|\s+and\s+/).map((x) => x.trim()).filter(Boolean);
  const hit = new Set(ps.filter((p) => names.includes(p.name)).map((p) => p.team ?? ''));
  const who = hit.size === 1 ? `${teamName([...hit][0], teams.indexOf([...hit][0]))} wins` : /draw/i.test(raw) ? 'Draw' : raw.replace(/\s*\(.*$/s, '');
  const why = (r.reason || (raw.match(/\((.*)\)\s*$/s) ?? [])[1] || '').replace(/^day limit \(\d+\):?\s*/i, 'day limit, ').replace(/^day limit, $/i, 'day limit').toLowerCase();
  return why ? `${who} \u00b7 ${why}` : who;
}
function el(tag, props = {}, ...kids) { const e = Object.assign(document.createElement(tag), props); e.append(...kids.filter(Boolean)); return e; }

function render() {
  const list = $('rc-list'), rows = (doc?.recaps ?? []).filter((r) => !kind || r.kind === kind);
  list.replaceChildren();
  $('rc-empty').hidden = rows.length > 0;
  const waiting = (doc?.pending ?? []).filter((p) => !kind || p.kind === kind).length;
  $('rc-empty').textContent = doc ? (waiting ? `A recap is being made (${waiting} waiting). Check back in a few minutes.` : 'No recaps yet: the first comes when the next game ends.') : 'Loading…';
  for (const r of rows) {
    const v = el('video', { controls: true, preload: 'none', playsInline: true, poster: r.poster ?? '', src: r.url });
    v.setAttribute('playsinline', '');
    v.addEventListener('play', () => {
      if (played.has(r.id)) return;
      played.add(r.id);
      fetch(`${RELAY}/recap-play.json?id=${encodeURIComponent(r.id)}`, { method: 'POST', keepalive: true, credentials: 'omit' }).catch(() => {});
    });
    const link = r.kind === 'battleground'
      ? el('a', { href: r.link ?? `https://awbw.amarriner.com/game.php?games_id=${r.game}`, target: '_blank', rel: 'noopener', textContent: 'Game on AWBW ↗' })
      : r.replay ? el('a', { href: `/libaw/web/replay.html?art=awbw&game=${encodeURIComponent(r.replay)}`, target: '_blank', rel: 'noopener', textContent: 'Replay ↗' }) : null;
    const meta = [r.map, r.days ? `day ${r.days}` : '', fmtDay(r.finished)].filter(Boolean).join(' · ');
    list.append(el('article', { className: 'rc' }, v,
      el('span', { className: 'k', textContent: r.kind === 'arena' ? '🤖 Arena' : 'Battleground' }),
      el('b', { textContent: matchup(r), title: roster(r) }),
      r.result ? el('small', { className: 'res', textContent: outcome(r), title: r.result ? r.result + (r.reason ? ` (${r.reason})` : '') : '' }) : null,
      el('small', { textContent: meta }),
      el('small', {}, link, r.plays ? `${link ? ' · ' : ''}▶ ${r.plays}` : '')));
  }
}

async function load() {
  try { doc = await (await fetch(`${RELAY}/recaps.json`, { cache: 'no-store' })).json(); } catch { doc = doc ?? { recaps: [] }; }
  render();
}
setInterval(() => { if (open && !document.hidden) load(); }, 120000);
