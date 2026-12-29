// What a bot's turn left undone, for a playtest's replay (tests/turn-notes.test.mjs). A turn cut short carries the
// relay's note, turn.cut = {kind, why, step}, and moves replaced are turn.swaps (server/turn_notes.py); idle units are counted from the turn itself.

/** {idle, total}: of the units its player could order at the turn's start (on the board, not carried, not stunned),
 *  those that did nothing. null unless the turn was ended. A unit told to wait where it stood leaves no trace in a
 *  storyboard, so it counts as idle: say "didn't act", not "got no order". */
export function idleUnits(turn) {
  const steps = turn?.steps ?? [];
  if (steps.at(-1)?.type !== 'end') return null;
  const mine = Object.values(turn.start?.units ?? {}).map((u) => (Array.isArray(u) ? u[1] : u)).filter((u) => u && u.owner === turn.player && u.carried_by == null && !u.stunned);
  const at = new Map(mine.map((u) => [`${u.x},${u.y}`, u.id])), acted = new Set();
  let unknown = 0;   // attacks and supplies with no unit named, by a unit that hadn't just moved
  steps.forEach((s, i) => {
    const act = (id) => { if (id != null) acted.add(Number(id)); }, there = (p) => act(p && at.get(`${p[0]},${p[1]}`));
    if (s.type === 'move') { act(s.unit_id); for (const [k, id] of at) if (id === Number(s.unit_id)) at.delete(k); const end = s.path?.at(-1); if (end) at.set(`${end[0]},${end[1]}`, Number(s.unit_id)); }
    else if (s.type === 'fire') act(s.attacker?.unit_id);
    else if (s.type === 'capture') there(s.at);
    else if (s.type === 'launch') there(s.silo);
    else if (s.type === 'join') { act(s.from); act(s.into); }
    else if (s.type === 'unload') act(s.transport_id);
    else if (s.type === 'supply' || s.type === 'other') { if (steps[i - 1]?.type !== 'move') unknown++; }
    else if (s.type !== 'build' && s.type !== 'power') act(s.unit_id);   // load, repair, hide, unhide, delete
  });
  for (const s of turn.swaps ?? []) if (s.unit != null) acted.add(Number(s.unit));   // told to wait after a move it couldn't make
  return { idle: Math.max(0, mine.filter((u) => !acted.has(Number(u.id))).length - unknown), total: mine.length };
}

const count = (n) => `${n} unit${n === 1 ? '' : 's'}`;
const DID = { waited: 'The unit waited instead.', ignored: 'It was skipped.' };
/** A turn's notes: [{kind, loud, at, text}]. kind: 'cut' (it ended early, and why), 'swap' (a move it couldn't make, and
 *  what was done instead) or 'idle' (units that didn't act). loud: worth pointing out; an idle turn is when its player
 *  did nearly nothing. at: the turn's steps by then; null at its end. hidden: a fog game still being played, so no word
 *  of units that didn't act. */
export function turnNotes(turn, name, hidden = false) {
  const n = hidden ? null : idleUnits(turn);
  const swaps = turn?.swaps ?? [], out = [];
  for (const s of swaps) {
    const said = `${name} ${s.why}. ${DID[s.did] ?? ''}`.trim(), at = s.at ?? null, same = out.find((n) => n.said === said && n.at === at);
    if (same) same.times += 1;
    else out.push({ kind: 'swap', loud: true, at, said, times: 1 });
  }
  out.forEach((n, i) => { out[i] = { kind: n.kind, loud: true, at: n.at, text: n.times > 1 ? `${n.said.replace(/\.$/, '')} (${n.times} times).` : n.said }; });
  const why = turn?.cut && (turn.cut.kind === 'illegal' && swaps.length ? `${name} sent ${swaps.length + 1} actions that aren't allowed` : `${name} ${turn.cut.why}`);
  if (turn?.cut) out.push({ kind: 'cut', loud: true, at: null, text: `Turn ended early: ${why}.${n?.idle ? ` ${count(n.idle)} didn’t act.` : ''}` });
  else if (n?.idle) out.push({ kind: 'idle', loud: n.total >= 3 && n.total - n.idle <= n.total * 0.15, at: null, text: `Ended its turn: ${n.idle} of ${count(n.total)} didn’t act.` });
  return out;
}
/** A seat's bot, without the seat's letter: "Name (A)" is "Name". */
export const botOf = (name) => String(name ?? '').replace(/ \([AB]?\d*\)$/, '');
