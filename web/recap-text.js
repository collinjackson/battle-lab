// What a recap says about its game (the Recaps tab, web/recaps.js, and the replay page,
// web/replay.js): its matchup, full roster, result, and the address of its replay.
export const side = (ps, team) => ps.filter((p) => (p.team ?? '') === team).map((p) => `${p.name}${p.co ? ` (${p.co})` : ''}`).join(' & ');
export const teamsOf = (ps) => [...new Set(ps.map((p) => p.team ?? ''))];
// "4 greedy, 2 search": a team's brains, most common first; null if any player has none recorded.
export function brainsOf(ps) {
  if (!ps.length || ps.some((p) => !p.brain)) return null;
  const n = new Map();
  for (const p of ps) n.set(p.brain, (n.get(p.brain) ?? 0) + 1);
  return [...n].sort((a, b) => b[1] - a[1] || (a[0] < b[0] ? -1 : 1)).map(([b, c]) => `${c} ${b}`).join(', ');
}
export const teamName = (t, i) => `Team ${t || String.fromCharCode(65 + i)}`;
export const isTeamGame = (r) => (r.players ?? []).length > 2 && teamsOf(r.players).length > 1;
// A team game's short title: each team by its brains. 1v1s and anything else keep the players' names.
export function matchup(r) {
  const ps = r.players ?? [], teams = teamsOf(ps);
  if (isTeamGame(r)) {
    const parts = teams.map((t, i) => { const mine = ps.filter((p) => (p.team ?? '') === t), b = brainsOf(mine); return b ? `${teamName(t, i)} (${b})` : null; });
    return parts.every(Boolean) ? parts.join(' vs ') : `${teams.map(teamName).join(' vs ')} \u00b7 ${teams.map((t) => ps.filter((p) => (p.team ?? '') === t).length).join('v')}`;
  }
  return teams.length > 1 && teams.length <= 4 ? teams.map((t) => side(ps, t)).join(' vs ') : ps.map((p) => p.name).join(', ');
}
// The full player list, for a tooltip: "Team A: Roadbot (Koal) & ...".
export function roster(r) {
  const ps = r.players ?? [], teams = teamsOf(ps);
  return teams.length > 1 ? teams.map((t, i) => `${teamName(t, i)}: ${side(ps, t)}`).join('\n') : ps.map((p) => `${p.name}${p.co ? ` (${p.co})` : ''}`).join(', ');
}
// "Team B wins · day limit, most properties" from "Towerbot, ... win. (Day limit (15): most properties)".
export function outcome(r) {
  const raw = r.result ?? '';
  if (!raw || !isTeamGame(r)) return raw + (raw && r.reason ? ` (${r.reason})` : '');
  const ps = r.players, teams = teamsOf(ps);
  const names = raw.replace(/\s*\(.*$/s, '').replace(/\s+(wins?|won)\.?$/i, '').split(/,\s*|\s+and\s+/).map((x) => x.trim()).filter(Boolean);
  const hit = new Set(ps.filter((p) => names.includes(p.name)).map((p) => p.team ?? ''));
  const who = hit.size === 1 ? `${teamName([...hit][0], teams.indexOf([...hit][0]))} wins` : /draw/i.test(raw) ? 'Draw' : raw.replace(/\s*\(.*$/s, '');
  const why = (r.reason || (raw.match(/\((.*)\)\s*$/s) ?? [])[1] || '').replace(/^day limit \(\d+\):?\s*/i, 'day limit, ').replace(/^day limit, $/i, 'day limit').toLowerCase();
  return why ? `${who} \u00b7 ${why}` : who;
}
// Battle Lab's replay page for a recap with a replay (web/replay.html).
export const replayHref = (r) => `/replay?id=${encodeURIComponent(r.id)}`;
