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

// The seats at the turn's start, in turn order. A seat named for its CO is a bot.
export function seats(doc) {
  const st = doc?.start ?? {}, units = Object.values(st.units ?? {}), props = (st.buildings ?? []).map((b) => b[2]);   // buildings: [x, y, {owner}]
  const n = (list, pid) => list.filter((x) => String(x?.owner) === String(pid)).length;
  return [...(st.players ?? [])].sort((a, b) => a.order - b.order).map((p) => ({
    pid: String(p.id), name: doc.names?.[p.id] ?? String(p.id), co: p.co ?? '', army: doc.countries?.[p.id], out: !!p.eliminated,
    funds: p.funds, units: n(units, p.id), props: n(props, p.id), bot: (doc.names?.[p.id] ?? '') === p.co,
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
