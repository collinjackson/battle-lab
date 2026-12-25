// The featured game's page (featured-stream.js): its pure parts. Tested in tests/featured-stream.test.mjs.

// Playback: the turns come in as storyboards, the newest one growing while it's played. One turn plays to its
// end before the next starts; the same turn again replaces the copy waiting. Too far behind, the oldest waiting
// are skipped.
export const QUEUE_MAX = 3;
export const keyOf = (d) => `${d.game}-${d.turn}`;
export function enqueue(queue, doc) {
  const i = queue.findIndex((q) => keyOf(q) === keyOf(doc));
  const out = i >= 0 ? queue.map((q, j) => (j === i ? doc : q)) : [...queue, doc];
  return out.slice(-QUEUE_MAX);
}
// Whether doc is older than cur: a late reply, never shown.
export const stale = (cur, doc) => !!cur && String(cur.game) === String(doc.game) && (doc.turn < cur.turn || (doc.turn === cur.turn && !doc.over && (doc.steps?.length ?? 0) < (cur.steps?.length ?? 0) && !!doc.live));

export const waited = (ms) => {
  const m = Math.max(0, Math.floor(ms / 60000));
  return m < 1 ? 'less than a minute' : m < 60 ? `${m} min` : `${Math.floor(m / 60)} h ${m % 60} min`;
};

// The seats at the turn's start, in turn order, those out last. A seat named for its CO is a bot. A power used this turn counts.
export function seats(doc) {
  const st = doc?.start ?? {}, units = Object.values(st.units ?? {}), props = (st.buildings ?? []).map((b) => b[2]);   // buildings: [x, y, {owner}]
  const n = (list, pid) => list.filter((x) => String(x?.owner) === String(pid)).length;
  const used = Object.fromEntries((doc?.steps ?? []).filter((s) => s.type === 'power').map((s) => [String(s.player), s]));
  const on = (p) => (used[String(p.id)] ? (used[String(p.id)].super ? 'S' : 'Y') : p.power);
  return [...(st.players ?? [])].sort((a, b) => !!a.eliminated - !!b.eliminated || a.order - b.order).map((p) => ({
    pid: String(p.id), name: doc.names?.[p.id] ?? String(p.id), co: p.co ?? '', army: doc.countries?.[p.id], out: !!p.eliminated,
    funds: p.funds, power: { coPower: p.meter, coMaxPower: p.cop_cost, coMaxSpower: p.scop_cost, coPowerOn: on(p) }, units: n(units, p.id), props: n(props, p.id), bot: (doc.names?.[p.id] ?? '') === p.co,
    team: st.players.filter((q) => q.team === p.team).length > 1 ? p.team : null }));
}

// Who each seat has a pact with now, by the newest word from each: pid -> [pid].
export function alliances(entries) {
  const by = {};
  for (const e of entries) if (e.event === 'pacts' && e.pid != null) by[String(e.pid)] = (e.pacts ?? []).map((p) => String(p.pid));
  return by;
}

// The last round's turns worth replaying: those with something to see.
export const replayable = (turns) => (turns ?? []).filter((t) => (t.steps ?? []).length);

// Team A's part of all army value and of all daily income (0..1), from the turn's start; null when unknown.
// cost: unit name -> price; earns: whether a property's terrain id pays funds.
export function shares(doc, cost, earns) {
  const st = doc?.start ?? {}, team = new Set((st.players ?? []).filter((p) => (st.players.filter((q) => q.team === p.team).length > 1)).map((p) => String(p.id)));
  if (!team.size) return null;
  const part = (list) => { let a = 0, all = 0; for (const [pid, v] of list) { all += v; if (team.has(String(pid))) a += v; } return all ? a / all : null; };
  return { army: part(Object.values(st.units ?? {}).map((u) => [u.owner, (cost[u.kind] ?? 0) * Math.min(100, u.hp?.hi ?? 100) / 100])),
    income: part((st.buildings ?? []).filter((b) => b[2]?.owner && earns(b[2].terrain)).map((b) => [b[2].owner, 1])) };
}

// What the strip under the board shows next. Messages wait their turn; far behind, pact lines go first, then the oldest.
export const WAIT_MAX = 6;
export function waiting(list, news) {
  const out = [...list, ...news.filter((e) => e.event !== 'result')];
  while (out.length > WAIT_MAX) { const i = out.findIndex((e) => e.event === 'pacts'); out.splice(Math.max(i, 0), 1); }
  return out;
}
export const readMs = (text) => Math.min(20000, 4000 + 65 * String(text ?? '').length);   // about 15 characters a second, and time to look
