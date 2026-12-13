// The map editor's hints (web/editor.js): what a map maker usually wants to know before uploading
// to AWBW. Warnings, never blockers. Pure: node tests/map-check.test.mjs.
import { countriesOf, idAt, inMap, symmetryScore, SYMMETRY, AWBW_SIDE } from './map-core.js';

const SIDES = [[0, -1], [1, 0], [0, 1], [-1, 0]];
const INCOME = new Set(['City', 'Base', 'Airport', 'Port', 'HQ']);
export const UNIT_LIMIT = 50;   // AWBW's usual unit limit per army

/** Tiles reachable from x, y by move type mt (terrain.move has a cost for it), 4-connected. */
export function reachable(cat, m, x, y, mt) {
  const seen = new Uint8Array(m.width * m.height), stack = [[x, y]];
  const ok = (cx, cy) => cat.byId.get(idAt(m, cx, cy))?.move?.[mt] != null;
  while (stack.length) {
    const [cx, cy] = stack.pop();
    if (!inMap(m, cx, cy) || seen[cy * m.width + cx]) continue;
    if (!(cx === x && cy === y) && !ok(cx, cy)) continue;
    seen[cy * m.width + cx] = 1;
    for (const [dx, dy] of SIDES) stack.push([cx + dx, cy + dy]);
  }
  return seen;
}

/** Each army's buildings and units: [{code, name, hq, props: {City: n, ...}, income, units}]. */
export function armies(cat, m) {
  return countriesOf(cat, m).map((code) => {
    const props = {};
    let income = 0;
    for (const id of m.terrain) {
      const e = cat.byId.get(id);
      if (e?.country !== code) continue;
      props[e.building] = (props[e.building] ?? 0) + 1;
      if (INCOME.has(e.building)) income++;
    }
    return { code, name: cat.names[code] ?? code, hq: props.HQ ?? 0, props, income, units: m.units.filter((u) => u.country === code).length };
  });
}

/** Hints: [{level: 'warn' | 'info' | 'ok', text, cells: [[x, y]]}]. unitTable: libaw data/units.json. */
export function checkMap(cat, m, { unitTable = {} } = {}) {
  const out = [];
  const A = armies(cat, m);
  const at = (x, y) => `(${x}, ${y})`;
  if (A.length < 2) out.push({ level: 'warn', text: A.length ? `Only one army (${A[0].name}): a map needs at least two. Give another army an HQ.` : 'No armies yet: give each army an HQ (Buildings, pick a country).', cells: [] });
  for (const a of A) {
    const hqs = [];
    m.terrain.forEach((id, i) => { const e = cat.byId.get(id); if (e?.country === a.code && e.building === 'HQ') hqs.push([i % m.width, (i / m.width) | 0]); });
    if (a.hq === 0) out.push({ level: 'warn', text: `${a.name} has no HQ${a.props.Lab ? ' (fine if it plays for its Lab)' : ''}.`, cells: [] });
    if (a.hq > 1) out.push({ level: 'warn', text: `${a.name} has ${a.hq} HQs; AWBW maps have one per army.`, cells: hqs });
    if (a.units > UNIT_LIMIT) out.push({ level: 'info', text: `${a.name} starts with ${a.units} units, more than AWBW’s usual limit of ${UNIT_LIMIT}.`, cells: [] });
  }
  // Income: armies starting with different numbers of income properties.
  if (A.length >= 2 && new Set(A.map((a) => a.income)).size > 1)
    out.push({ level: 'info', text: `Starting properties differ: ${A.map((a) => `${a.name} ${a.income}`).join(', ')}.`, cells: [] });
  if (A.length >= 2 && new Set(A.map((a) => a.units)).size > 1)
    out.push({ level: 'info', text: `Starting units differ: ${A.map((a) => `${a.name} ${a.units}`).join(', ')}.`, cells: [] });
  // Units standing where they can't (a ship on land, a tank at sea).
  for (const u of m.units) {
    const mt = unitTable[u.kind]?.move_type, e = cat.byId.get(idAt(m, u.x, u.y));
    if (mt && e && e.move?.[mt] == null) out.push({ level: 'warn', text: `${cat.names[u.country] ?? u.country} ${u.kind} at ${at(u.x, u.y)} can’t stand on ${e.name}.`, cells: [[u.x, u.y]] });
  }
  // Factories: a base cut off from every other army by land, a port with no sea beside it.
  if (A.length >= 2) {
    const targets = [];
    m.terrain.forEach((id, i) => { const e = cat.byId.get(id); if (e?.country) targets.push([i % m.width, (i / m.width) | 0, e.country]); });
    for (let y = 0; y < m.height; y++)
      for (let x = 0; x < m.width; x++) {
        const e = cat.byId.get(idAt(m, x, y));
        if (e?.building === 'Base') {
          const r = reachable(cat, m, x, y, 'F');
          const foes = targets.filter(([tx, ty, c]) => c !== e.country && r[ty * m.width + tx]);
          if (!foes.length) out.push({ level: 'warn', text: `${e.name} at ${at(x, y)} is cut off: infantry from it can’t reach any ${e.country ? 'other ' : ''}army’s buildings by land.`, cells: [[x, y]] });
        }
        if (e?.building === 'Port') {
          const wet = SIDES.some(([dx, dy]) => cat.byId.get(idAt(m, x + dx, y + dy))?.move?.S != null);
          if (!wet) out.push({ level: 'warn', text: `${e.name} at ${at(x, y)} has no sea beside it: its ships can’t leave.`, cells: [[x, y]] });
        }
      }
  }
  // Symmetry, for two armies: the closest mode.
  if (A.length === 2) {
    const sides = A.map((a) => a.code);
    let best = null;
    for (const mode of ['rot180', 'x', 'y']) {
      const s = symmetryScore(cat, m, mode, sides);
      if (!best || s.match / (s.total || 1) > best.s.match / (best.s.total || 1)) best = { mode, s };
    }
    const pct = Math.floor((100 * best.s.match) / (best.s.total || 1));
    if (!best.s.off.length) out.push({ level: 'ok', text: `Symmetric: ${SYMMETRY[best.mode]}, armies swapped.`, cells: [] });
    else out.push({ level: 'info', text: `Not quite symmetric: closest is ${SYMMETRY[best.mode]} (${pct}%; ${best.s.off.length} tile${best.s.off.length === 1 ? '' : 's'} differ).`, cells: best.s.off });
  }
  if (m.width > AWBW_SIDE || m.height > AWBW_SIDE) out.push({ level: 'info', text: `${m.width}×${m.height} is bigger than ${AWBW_SIDE}×${AWBW_SIDE}: check AWBW’s size limit before uploading.`, cells: [] });
  if (!out.some((h) => h.level === 'warn')) out.unshift({ level: 'ok', text: 'No problems found.', cells: [] });
  return out;
}
