// What a recap says about its game (the Recaps tab, web/recaps.js, and the replay page,
// web/replay.js): its matchup, full roster, result, and the address of its replay.
export const side = (ps, team) => ps.filter((p) => (p.team ?? '') === team).map((p) => `${p.name}${p.co ? ` (${p.co})` : ''}`).join(' & ');
export const teamsOf = (ps) => [...new Set(ps.map((p) => p.team ?? ''))];
// "resign:F" in a game's name (r.title, as AWBW has it): team F's seats are filler that resign at
// once, so they're left out of the matchup, the roster and the result. Case-insensitive, several
// allowed; "resign:None" leaves everyone in.
export const fillerTeams = (title) => new Set([...String(title ?? '').matchAll(/(?:^|[^a-z0-9])resign:([a-z])(?=[^a-z0-9]|$)/gi)].map((m) => m[1].toUpperCase()));
const playing = (r) => { const f = fillerTeams(r.title); return (r.players ?? []).filter((p) => !f.has(String(p.team ?? '').toUpperCase())); };
// "4 greedy, 2 search": a team's brains, most common first; null if any player has none recorded.
export function brainsOf(ps) {
  if (!ps.length || ps.some((p) => !p.brain)) return null;
  const n = new Map();
  for (const p of ps) n.set(p.brain, (n.get(p.brain) ?? 0) + 1);
  return [...n].sort((a, b) => b[1] - a[1] || (a[0] < b[0] ? -1 : 1)).map(([b, c]) => `${c} ${b}`).join(', ');
}
// A game's sides for its title: "1 vs 1", "2 vs 2"; past 4 sides, teams and the free-for-all players
// counted ("team of 4 vs 12 free-for-all", "16-player free-for-all").
export const sidesLabel = (v) => {
  if (v.length <= 4) return v.join(' vs ');
  const solo = v.filter((n) => n === 1).length, teams = v.filter((n) => n > 1);
  if (!teams.length) return `${solo}-player free-for-all`;
  return [...teams.map((n) => `team of ${n}`), ...(solo ? [`${solo} free-for-all`] : [])].join(' vs ');
};
export const teamName = (t, i) => `Team ${t || String.fromCharCode(65 + i)}`;
// A bot team named for its brain: "FlakBot", "Greedy", or "Greedy + FlakBot" for a mixed
// team (most common first). Each team's name must differ from the others', else every team falls
// back to its letter. null when any player has no brain (human games).
// Open bots' authors, credited wherever their brain is named: the label links to the bot's repo.
export const BRAIN_CREDITS = {
  'greedy AI': { by: 'hevol-awbw', url: 'https://github.com/hevol-awbw/awbw-sim-greedy' },
  'Commander Wars AI': { by: 'Robosturm', url: 'https://github.com/Robosturm/Commander_Wars' },
  'JakeMan · DefendPeace port': { by: 'ThislsAUsername, ported by collinjackson', url: 'https://github.com/collinjackson/defendpeace-rs' },
  'Commander Wars AI · port': { by: 'Robosturm and TheMasterCreed, ported by collinjackson', url: 'https://github.com/collinjackson/commanderwars-rs' },
  'Counterpoint · CW port': { by: 'Robosturm and TheMasterCreed, ported by collinjackson', url: 'https://github.com/collinjackson/commanderwars-rs' },
  // The house bot's entry in the libaw-arena registry (its hosted list).
  'search AI': { by: 'collinjackson', url: 'https://github.com/collinjackson/libaw-arena/blob/main/bots.json' },
};
const credit = (b) => BRAIN_CREDITS[String(b).trim()] ?? BRAIN_CREDITS[String(b).trim().toLowerCase()];
const escH = (x) => String(x).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
// What each brain is, for the Arena's ⓘ next to a team named for it. HTML; keys as the feed names them.
export const BRAIN_INFO = {
  'greedy AI': 'Scores every legal action by the position right after it and plays the best one. Open source: <a href="https://github.com/hevol-awbw/awbw-sim-greedy" target="_blank" rel="noopener">awbw-sim-greedy</a> by hevol-awbw.',
  'search AI': 'Plans each whole turn ahead with a search over move sequences on the libaw engine, then plays it. Closed source; a hosted bot in the <a href="https://github.com/collinjackson/libaw-arena/blob/main/bots.json" target="_blank" rel="noopener">libaw-arena registry</a>.',
  'Commander Wars AI': 'The built-in AI of Commander Wars, an open-source Advance Wars clone: <a href="https://github.com/Robosturm/Commander_Wars" target="_blank" rel="noopener">Commander Wars</a> by Robosturm (LGPL-3.0). Normal AI with Counterpoint builds. Battle Lab runs it on its own network-jailed machine.',
  'JakeMan · DefendPeace port': 'JakeMan, an AI from DefendPeace (an open-source Advance Wars clone) by ThislsAUsername, designed by Lost&Found, ported to Rust as an open libaw-arena bot: <a href="https://github.com/collinjackson/defendpeace-rs" target="_blank" rel="noopener">defendpeace-rs</a> (MIT). Heuristics, no search. Its games are unranked for now.',
  'Commander Wars AI · port': 'The Normal AI from Commander Wars (an open-source, moddable Advance Wars clone) by Robosturm, with fixes by TheMasterCreed, ported to Rust as an open libaw-arena bot: <a href="https://github.com/collinjackson/commanderwars-rs" target="_blank" rel="noopener">commanderwars-rs</a> (LGPL-3.0). Heuristics, no search. Its games are unranked for now.',
  'Counterpoint · CW port': 'The Normal AI from Commander Wars (an open-source, moddable Advance Wars clone) by Robosturm, building with the Counterpoint production planner by TheMasterCreed, which buys counters to the enemy army\'s mix. Ported to Rust as an open libaw-arena bot: <a href="https://github.com/collinjackson/commanderwars-rs" target="_blank" rel="noopener">commanderwars-rs</a> (LGPL-3.0). Heuristics, no search. Its games are unranked for now.',
  'learned AI': 'A neural network trained on bot self-play and human AWBW games. It plans each turn with a short search guided by the network. Closed source.',
  // A third-party bot reached by URL. The house's own API seats are the search AI. A seat naming its
  // registry entry gets that entry's own info instead (web/registry.js).
  'hosted': 'A third-party bot reached over an HTTP API on its owner\'s server: the Arena sees only its moves, so its games are unranked.',
  'verified': 'A bot whose code is private: the Arena runs it in a sandbox (no network, only the referee) and can\'t read it. Anyone can check its games\' signed transcripts.',
};
// Brains that are also a hosted entry in the libaw-arena registry: their ⓘ shows the entry's badge.
export const BRAIN_REGISTRY = { 'search AI': 'search-ai' };
export const brainRegistry = (b) => BRAIN_REGISTRY[String(b).trim()] ?? null;
export const brainInfo = (b) => BRAIN_INFO[String(b).trim()] ?? BRAIN_INFO[String(b).trim().toLowerCase()] ?? null;
// A brain's tag as HTML: "Greedy" linked to its repo, titled "Greedy by hevol-awbw".
export function brainTag(b, cls = 'tag') {
  const label = brainLabel(b), c = credit(b);
  const k = cls ? ` class="${cls}"` : '';
  return c ? `<a${k} href="${escH(c.url)}" target="_blank" rel="noopener" title="${escH(`${label} by ${c.by}`)}">${escH(label)}</a>`
    : (cls ? `<span class="${cls}">${escH(label)}</span>` : escH(label));
}
// A generic engine kind ("search", "greedy") reads "FlakBot", "Greedy"; a named bot ("FlakBot", "JuggerMaster_BOT by Eurgg") stays as named.
const BRAIN_NAMES = { 'flakbot 53': 'FlakBot', 'search ai': 'FlakBot', search: 'FlakBot', 'learned ai': 'FlakBot 13', learned: 'FlakBot 13', 'greedy ai': 'Greedy', greedy: 'Greedy',
  'jakeman · defendpeace port': 'JakeMan', 'counterpoint · cw port': 'Counterpoint', 'commander wars ai · port': 'CW Normal' };   // names shown for the feed's names
// The names may have changed since this file was made: the relay knows (GET /playtest/api/our-names.json). Asked once a page; what was drawn before the answer has them next time.
const KEPT = 'battle-lab-our-names';
const take = (d) => { for (const [k, v] of Object.entries(d ?? {})) if (typeof v === 'string' && v.length <= 30) BRAIN_NAMES[k] = v; };
export async function askNames(get = globalThis.fetch, kept) {
  try { kept ??= globalThis.localStorage; take(JSON.parse(kept?.getItem(KEPT) ?? '{}')); } catch { /* as in this file; where storage is blocked, even reading localStorage throws */ }
  try {
    const r = await get('/playtest/api/our-names.json');
    if (!r.ok) return;
    const d = await r.json();
    take(d); kept?.setItem(KEPT, JSON.stringify(d));
  } catch { /* the relay is away */ }
}
if (globalThis.document && globalThis.location?.protocol.startsWith('http')) askNames();
export const brainLabel = (b) => { const s = String(b).trim(); if (Object.hasOwn(BRAIN_NAMES, s.toLowerCase())) return BRAIN_NAMES[s.toLowerCase()]; const c = s.charAt(0).toUpperCase() + s.slice(1); return /\bAI$/i.test(c) || s !== s.toLowerCase() ? c : `${c} AI`; };
export function brainTeamNames(ps, teams, key = 'brain') {
  const names = teams.map((t) => {
    const mine = ps.filter((p) => (p.team ?? '') === t);
    if (!mine.length || mine.some((p) => !p[key])) return null;
    const n = new Map();
    for (const p of mine) n.set(p[key], (n.get(p[key]) ?? 0) + 1);
    return [...n].sort((x, y) => y[1] - x[1] || (x[0] < y[0] ? -1 : 1)).map(([k]) => brainLabel(k)).join(' + ');
  });
  return names.every(Boolean) && new Set(names).size === names.length ? names : null;
}
const nameOf = (ps, teams) => { const n = brainTeamNames(ps, teams); return (t, i) => (n ? n[i] : teamName(t, i)); };
export const isTeamGame = (r) => playing(r).length > 2 && teamsOf(playing(r)).length > 1;
// A team game's short title: each team by its brains. 1v1s and anything else keep the players' names.
export function matchup(r) {
  const ps = playing(r), teams = teamsOf(ps);
  if (isTeamGame(r)) {
    if (teams.length > 4) { const t = sidesLabel(teams.map((t) => ps.filter((p) => (p.team ?? '') === t).length)); return t[0].toUpperCase() + t.slice(1); }
    const named = brainTeamNames(ps, teams);
    if (named) return named.join(' vs ');
    const parts = teams.map((t, i) => { const mine = ps.filter((p) => (p.team ?? '') === t), b = brainsOf(mine); return b ? `${teamName(t, i)} (${b})` : null; });
    return parts.every(Boolean) ? parts.join(' vs ') : `${teams.map(teamName).join(' vs ')} \u00b7 ${teams.map((t) => ps.filter((p) => (p.team ?? '') === t).length).join('v')}`;
  }
  return teams.length > 1 && teams.length <= 4 ? teams.map((t) => side(ps, t)).join(' vs ') : ps.map((p) => p.name).join(', ');
}
// The full player list, for a tooltip: "Team A: Roadbot (Koal) & ...".
export function roster(r) {
  const ps = playing(r), teams = teamsOf(ps);
  const nm = nameOf(ps, teams);
  if (teams.length > 4) {   // the free-for-all players on one line, not a team each
    const n = (t) => ps.filter((p) => (p.team ?? '') === t).length, solo = teams.filter((t) => n(t) === 1);
    return [...teams.map((t, i) => (n(t) > 1 ? `${nm(t, i)}: ${side(ps, t)}` : '')), solo.length ? `Free-for-all: ${solo.map((t) => side(ps, t)).join(', ')}` : ''].filter(Boolean).join('\n');
  }
  return teams.length > 1 ? teams.map((t, i) => `${nm(t, i)}: ${side(ps, t)}`).join('\n') : ps.map((p) => `${p.name}${p.co ? ` (${p.co})` : ''}`).join(', ');
}
// "Team B wins · day limit, most properties" from "Towerbot, ... win. (Day limit (15): most properties)".
export function outcome(r) {
  const raw = r.result ?? '';
  if (!raw || !isTeamGame(r)) return raw + (raw && r.reason ? ` (${r.reason})` : '');
  const ps = playing(r), teams = teamsOf(ps);
  const names = raw.replace(/\s*\(.*$/s, '').replace(/\s+(wins?|won)\.?$/i, '').split(/,\s*|\s+and\s+/).map((x) => x.trim()).filter(Boolean);
  const hit = new Set(ps.filter((p) => names.includes(p.name)).map((p) => p.team ?? ''));
  const nm = nameOf(ps, teams);
  const who = hit.size === 1 ? `${nm([...hit][0], teams.indexOf([...hit][0]))} wins` : /draw/i.test(raw) ? 'Draw' : raw.replace(/\s*\(.*$/s, '');
  const why = (r.reason || (raw.match(/\((.*)\)\s*$/s) ?? [])[1] || '').replace(/^day limit \(\d+\):?\s*/i, 'day limit, ').replace(/^day limit, $/i, 'day limit').toLowerCase();
  return why ? `${who} \u00b7 ${why}` : who;
}
// Battle Lab's replay page for a recap with a replay (web/replay.html).
export const replayHref = (r) => `/replay?id=${encodeURIComponent(r.id)}`;

// How a game ended, short, from a recap's reason or a playtest slot's ("last Lab captured"): AWBW's
// "eliminated by capture" is an HQ capture; a message that only names the winner says nothing.
export function overWhy(t) {
  const x = String(t ?? '').trim().toLowerCase();
  if (!x || /\bwins?$|\((a|b)\)/.test(x)) return '';
  if (/^day limit/.test(x)) return 'day limit';
  if (/hq capture|eliminated by capture/.test(x)) return 'HQ captured';
  if (/capture/.test(x)) return x.replace(/\blab\b/, 'Lab').replace(/\bhq\b/, 'HQ');
  if (/rout|all units/.test(x)) return 'all units destroyed';
  if (/resign/.test(x)) return 'resigned';
  return x.replace(/^eliminated\b/, 'elimination');
}

// A finished libaw storyboard's result (meta.over, not live): its last turn's "over", winners as
// player ids. Null for a game still being played or one without a result.
export function storyOver(doc) {
  const m = doc?.meta;
  if (!m?.over || m.live) return null;
  const o = (doc.turns ?? []).findLast((t) => t?.over)?.over;
  return o ? { winners: (o.winners ?? []).map(String), message: String(o.message ?? '') } : null;
}

// The replay's result from a storyboard's over: ids (the winners), its text ("Red Fire wins", "Draw").
// nameOf(id): the seat's name (a playtest's army), else "Player N".
export function overResult(over, nameOf = () => null) {
  const ids = over.winners, who = ids.map((id) => nameOf(id) || `Player ${id}`);
  return { ids, names: [], text: ids.length ? `${who.join(' and ')} win${ids.length === 1 ? 's' : ''}` : 'Draw', title: over.message };
}
