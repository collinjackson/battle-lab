// A playtest's report from its games' storyboards, in this browser: the same numbers as the relay's (server/playtest.py game_stats and
// report), which tests/local-playtest-report.test.mjs compares on the same games. Keep the two in step.
const INCOME = new Set(['HQ', 'City', 'Base', 'Airport', 'Port']), NOT_OWNED = new Set([undefined, 'PipeSeam', 'Missile']);
const KIND_NAMES = { ComTower: 'Com Tower', PipeSeam: 'Pipe Seam' };
const sum = (v) => v.reduce((a, b) => a + b, 0);

/** Python's round(x, n): to the nearest, and an exact half to the even digit. */
export function round(x, n = 0) {
  const s = Math.abs(x).toFixed(Math.min(100, n + 60)), cut = s.length - (Math.min(100, n + 60) - n), up = Number(Math.abs(x).toFixed(n));
  if (!/^50*$/.test(s.slice(cut))) return Math.sign(x) * up || 0;
  const down = n ? s.slice(0, cut) : s.slice(0, s.indexOf('.')), even = Number(down.at(-1)) % 2 === 0;
  return Math.sign(x) * (even ? Number(down) : up) || 0;
}

/** libaw's data/terrain.json and data/units.json, as the functions below take them. */
export const tablesOf = (terrain, units) => ({ kind: Object.fromEntries(Object.entries(terrain).filter(([, t]) => t.building).map(([k, t]) => [k, t.building])),
  cost: Object.fromEntries(Object.entries(units).map(([k, u]) => [k, u?.cost ?? 0])) });

function endReason(last, winners, kind) {
  const msg = last.over?.message ?? '';
  if (!winners.length) return 'day limit';
  if (msg.startsWith('Day limit')) return msg;
  if (/\bresigns?$/.test(msg)) return 'resignation';
  const end = last.steps?.at(-1);
  if (end?.type === 'capture' && end.done) {
    const b = last.start.buildings.find((x) => x[0] === end.at[0] && x[1] === end.at[1]), k = kind[b?.[2].terrain];
    if (k === 'HQ') return 'HQ captured';
    if (k === 'Lab') return 'last Lab captured';
    if (k === 'Megabase') return 'Megabase captured';
  }
  return 'all units destroyed';
}

/** One finished game's numbers. teams: each player's side, on a map of more than two armies. */
export function gameStats(doc, { kind, cost }, teams = null) {
  const side = (pid) => teams[pid - 1], turns = doc.turns, last = turns.at(-1);
  let winners = (last.over?.winners ?? []).map(String);
  if (teams) winners = [...new Set(winners.map(side))].sort();
  const series = {}, own = {}, out = {}, caps = new Map();
  let prev = null;
  for (const { start: s } of turns) {
    const owners = new Map(s.buildings.map(([x, y, b]) => [`${x},${y}`, b]));
    if (prev) for (const [xy, b] of owners) if (b.owner != null && prev.get(xy)?.owner !== b.owner && !NOT_OWNED.has(kind[b.terrain])) caps.set(xy, (caps.get(xy) ?? 0) + 1);
    prev = owners;
    if (!(s.day in series)) {
      const row = Object.fromEntries(s.players.map((p) => {
        const mine = [...owners.values()].filter((b) => b.owner === p.id).map((b) => kind[b.terrain]);
        return [p.id, [mine.filter((k) => !NOT_OWNED.has(k)).length, mine.filter((k) => INCOME.has(k)).length * (s.funds_per_property || 1000),
          sum(Object.values(s.units).filter((u) => u.owner === p.id).map((u) => Math.floor((cost[u.kind] ?? 0) * Math.ceil(u.hp.hi / 10) / 10)))]];
      }));
      if (teams) own[s.day] = row;
      series[s.day] = !teams ? row : Object.fromEntries([...new Set(teams)].map((t) => [t, [0, 1, 2].map((k) => sum(Object.entries(row).filter(([p]) => side(p) === t).map(([, v]) => v[k])))]));
    }
    if (teams) for (const p of s.players) if (p.eliminated) out[p.id] ??= s.day;
  }
  const gone = teams ? turns.flatMap((t) => t.start.players.filter((p) => p.eliminated).map((p) => String(p.id))).filter((p, i, a) => a.indexOf(p) === i) : [];
  const at = (xy) => xy.split(',').map(Number);
  return { winner: winners.length === 1 ? winners[0] : null, day: last.day, reason: last.over ? endReason(last, winners, kind) : null, series,
    ...(teams ? { players: own, out, ...(new Set(teams).size > 2 ? { order: finishOrder(teams, own, gone, winners) } : {}) } : {}),
    captures: [...caps].map(([xy, n]) => [...at(xy), n, prev.get(xy).terrain]).sort((a, b) => a[0] - b[0] || a[1] - b[1]) };
}

/** The sides from first to last: the winner, those still there by properties, then the others, the last one gone first. */
function finishOrder(teams, own, gone, winners) {
  const left = own[Math.max(...Object.keys(own).map(Number))];
  const key = (t) => {
    const ps = teams.flatMap((x, i) => (x === t ? [String(i + 1)] : [])), there = ps.filter((p) => !gone.includes(p));
    return [winners.length === 1 && winners[0] === t ? 0 : 1, there.length ? 0 : 1, -sum(there.map((p) => left[p]?.[0] ?? 0)), -Math.max(0, ...ps.filter((p) => gone.includes(p)).map((p) => gone.indexOf(p)))];
  };
  const keys = new Map([...new Set(teams)].map((t) => [t, key(t)]));
  return [...keys.keys()].sort((a, b) => { const i = keys.get(a).findIndex((v, k) => v !== keys.get(b)[k]); return i < 0 ? 0 : keys.get(a)[i] - keys.get(b)[i]; });
}

function wilson(k, n, z = 1.96) {
  if (!n) return [0, 1];
  const p = k / n, d = 1 + z * z / n, mid = (p + z * z / (2 * n)) / d, half = z * ((p * (1 - p) / n + z * z / (4 * n * n)) ** 0.5) / d;
  return [round(Math.max(0, mid - half), 3), round(Math.min(1, mid + half), 3)];
}
function choose(n, k) { let c = 1; for (let i = 1; i <= k; i++) c = c * (n - k + i) / i; return c; }

function seatsOf(wins, n) {
  const keys = Object.keys(wins).filter((k) => k !== 'draw'), decided = sum(keys.map((k) => wins[k]));
  const out = Object.fromEntries(keys.map((k) => { const [lo, hi] = wilson(wins[k], n); return [k, { wins: wins[k], rate: round(wins[k] / n, 3), lo, hi }]; }));
  if (keys.length > 2) {
    const top = Math.max(...keys.map((k) => wins[k])), p = 1 / keys.length;
    let tail = 0;
    for (let i = top; i <= decided; i++) tail += choose(decided, i) * p ** i * (1 - p) ** (decided - i);
    return { ...out, draws: wins.draw, decided, separates: decided > 0 && tail * keys.length < 0.05 };
  }
  const [lo, hi] = wilson(wins['1'], decided);
  return { ...out, draws: wins.draw, decided, first_share: [lo, hi], separates: decided > 0 && (lo > 0.5 || hi < 0.5) };
}

function seriesOf(done, sides) {
  const rows = done.map((s) => s.stats.series), days = (g) => Object.keys(g).map(Number).sort((a, b) => a - b);
  const common = days(rows[0]).filter((d) => rows.every((g) => g[d])), KEYS = ['properties', 'income', 'army'];
  const each = (f) => Object.fromEntries(sides.map((t) => [t, f(t)]));
  return { days: common, all_days: Math.max(...rows.flatMap(days)),
    ...Object.fromEntries(KEYS.map((name, k) => [name, each((t) => common.map((d) => round(sum(rows.map((g) => g[d][t][k])) / rows.length, k ? 0 : 1)))])),
    ...(done.length <= 8 ? { games: done.map((s, i) => { const ds = days(rows[i]), of = (k) => each((t) => ds.map((d) => rows[i][d][t][k])); return { n: s.n, days: ds, properties: of(0), army: of(2) }; }) } : {}) };
}

const PLAYER_DAYS = [5, 10, 15, 20];
function playersOf(teams, done) {
  const firsts = done.map(({ stats: { out } }) => Object.keys(out).filter((p) => out[p] === Math.min(...Object.values(out))));
  return teams.map((team, i) => {
    const pid = String(i + 1), gone = done.map((s) => s.stats.out[pid]).filter((d) => d != null), places = done.flatMap((s) => (s.stats.order ? [s.stats.order.indexOf(team) + 1] : []));
    const avg = (k) => PLAYER_DAYS.map((d) => { const v = done.map((s) => s.stats.players[d]?.[pid][k]).filter((x) => x != null); return v.length ? round(sum(v) / v.length, k ? 0 : 1) : null; });
    return { player: i + 1, team, ...(places.length ? { place: round(sum(places) / places.length, 1) } : {}), days: PLAYER_DAYS, income: avg(1), properties: avg(0),
      out: gone.length, first_out: firsts.filter((f) => f.includes(pid)).length, out_day: gone.length ? round(sum(gone) / gone.length, 1) : null };
  });
}

/** The set's report from its finished games: slots [{n, state, stats}], lineup [{id, label}, ...], teams as gameStats. null before the first. */
export function report({ slots, lineup, teams }, { kind }) {
  const done = slots.filter((s) => s.state === 'done'), n = done.length;
  if (!n) return null;
  const sides = teams ? [...new Set(teams)].map((_, i) => String(i + 1)) : ['1', '2'], wins = Object.fromEntries([...sides, 'draw'].map((k) => [k, 0])), caps = new Map();
  for (const { stats } of done) {
    wins[stats.winner ?? 'draw']++;
    for (const [x, y, c, tid] of stats.captures) { const k = `${x},${y}`, had = caps.get(k); if (had) had.captures += c; else caps.set(k, { x, y, captures: c, terrain: KIND_NAMES[kind[tid]] ?? kind[tid] }); }
  }
  const captured = [...caps.values()].sort((a, b) => b.captures - a.captures || a.x - b.x || a.y - b.y), days = done.map((s) => s.stats.day);
  let bots = null;
  if (lineup[0].id !== lineup[1].id) {
    const won = { 1: 0, 2: 0, draw: 0 }, as = [0, 1].map(() => ({ 1: { wins: 0, games: 0 }, 2: { wins: 0, games: 0 } }));
    for (const s of done) for (const i of [0, 1]) {
      const seat = String((i ^ s.n % 2) + 1);
      as[i][seat].games++;
      if (s.stats.winner === seat) { as[i][seat].wins++; won[i + 1]++; } else if (!i && s.stats.winner == null) won.draw++;
    }
    const so = seatsOf(won, n), one = (i) => ({ label: lineup[i].label, ...so[i + 1], as: as[i] });
    bots = { A: one(0), B: one(1), draws: so.draws, decided: so.decided, a_share: so.first_share, separates: so.separates };
  }
  return { games: n, wins, first_player_wins: wins['1'], first_player_rate: round(wins['1'] / n, 3), seats: seatsOf(wins, n), ...(bots ? { bots } : {}),
    ...(teams ? { players: playersOf(teams, done) } : {}), avg_day: round(sum(days) / n, 1), days, series: seriesOf(done, sides), contested: captured.slice(0, 8), captured };
}

/** A mix's games by pairing: wins[a][b] = [won, played] by the first player, when bot a was first and bot b second. */
export function pairings({ slots, mix }) {
  const wins = mix.map(() => mix.map(() => [0, 0]));
  for (const { state, stats, pair } of slots) if (state === 'done') { const c = wins[pair[0]][pair[1]]; c[0] += stats.winner === '1'; c[1]++; }
  return { bots: mix.map((b) => b.label), wins };
}
