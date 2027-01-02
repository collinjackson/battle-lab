// The maps of /bots/tutorial that aren't ours (docs/workshop.md): AWBW's, from the relay, and the
// draft in this browser's map editor. No DOM: the tests use it too. An AWBW map is its author's, so none is in this repo.
import { makeCatalog, newMap, setUnit, fromJson, toTurnFile, countriesOf, buildingId, symmetryScore, images, idAt, unitAt, kindOf } from './map-core.js';

const MAX_SIDE = 40, MAX_AREA = 1000;   // as a playtest's (server/playtest.py policy)
const OURS = ['os', 'bm'], SEATS = [101, 102], ID = /(?:maps_id=|^)(\d{1,7})\b/;
/** The map's number in an AWBW map link, or a number by itself; null if it's neither. */
export const mapIdOf = (text) => { const m = ID.exec(String(text).trim()); return m ? Number(m[1]) : null; };

export const catalog = makeCatalog;

/** AWBW's map_info as the map editor's map. Units of an army without a building are left out, as in AWBW's games, unless no army has one. */
export function fromInfo(cat, info, units) {
  const T = info['Terrain Map'] ?? [], m = newMap(T.length, T[0]?.length ?? 0, 1, info.Name ?? ''), kinds = new Map(Object.entries(units).map(([k, u]) => [u.id, k]));
  for (let x = 0; x < m.width; x++) for (let y = 0; y < m.height; y++) {
    const id = Number(T[x][y]);
    if (!cat.has(id)) throw new Error('This map has terrain that can’t be played here.');
    m.terrain[y * m.width + x] = id;
  }
  const owners = new Set(countriesOf(cat, m));
  for (const u of info['Predeployed Units'] ?? []) {
    const kind = kinds.get(Number(u['Unit ID'])), x = Number(u['Unit X']), y = Number(u['Unit Y']);
    if (!kind) throw new Error('This map has a unit that can’t be played here.');
    if (owners.size && !owners.has(u['Country Code'])) continue;
    setUnit(m, x, y, kind, u['Country Code']);
    const hp = Number(u['Unit HP'] ?? 10), at = unitAt(m, x, y);
    if (hp !== 10 && at) at.hp = hp;
  }
  return m;
}
/** The map editor's draft (its localStorage text), or null when there's none or it has no army yet. */
export function fromDraft(cat, text, units) {
  try { const m = fromJson(cat, JSON.parse(text).map, Object.keys(units)).map; return countriesOf(cat, m).length ? m : null; } catch { return null; }
}

/** Why it can't be played here, or null. */
export function problemOf(cat, m) {
  const armies = countriesOf(cat, m), home = (c) => m.terrain.some((id) => { const e = cat.get(id); return e?.country === c && ['HQ', 'Lab'].includes(e.building); });
  if (armies.length !== 2) return `This map has ${armies.length} ${armies.length === 1 ? 'army' : 'armies'}. Pick one for two players.`;
  if (Math.max(m.width, m.height) > MAX_SIDE || m.width * m.height > MAX_AREA) return `This map is ${m.width}×${m.height}. The most is ${MAX_SIDE} a side and ${MAX_AREA} tiles in all.`;
  for (const c of armies) if (!home(c) && !m.units.some((u) => u.country === c)) return `${cat.names[c] ?? c} has no HQ, no Lab and no units.`;
  return null;
}

/** Where a start's extra units go: up to three open tiles near each side's HQ, in matching places when the map is symmetric. */
function spots(cat, m) {
  const tiles = [], open = (x, y) => ['plain', 'road'].includes(kindOf(cat, idAt(m, x, y))) && !unitAt(m, x, y);
  for (let y = 0; y < m.height; y++) for (let x = 0; x < m.width; x++) tiles.push([x, y]);
  const own = (c, b) => tiles.find(([x, y]) => { const e = cat.get(idAt(m, x, y)); return e?.country === c && (!b || e.building === b); });
  const homes = OURS.map((c) => { const u = m.units.find((v) => v.country === c); return own(c, 'HQ') ?? own(c, 'Lab') ?? own(c) ?? [u.x, u.y]; });
  const far = ([x, y], [a, b]) => Math.abs(x - a) + Math.abs(y - b);
  const near = (i) => tiles.filter((t) => open(...t) && far(t, homes[i]) < far(t, homes[1 - i])).sort((a, b) => far(a, homes[i]) - far(b, homes[i]) || a[0] - b[0] || a[1] - b[1]);
  const mode = ['rot180', 'x', 'y'].map((k) => { const s = symmetryScore(cat, m, k, OURS); return { k, fit: s.match / (s.total || 1) }; }).filter((x) => x.fit >= 0.9).sort((a, b) => b.fit - a.fit)[0]?.k;
  if (mode) {
    const pairs = near(0).map((t) => [t, images(m, ...t, mode)[1]]).filter(([, b]) => b && open(b.x, b.y)).slice(0, 3);
    if (pairs.length === 3) return [pairs.map(([t]) => t), pairs.map(([, b]) => [b.x, b.y])];
  }
  const both = [near(0).slice(0, 3), near(1).slice(0, 3)], n = Math.min(both[0].length, both[1].length);
  return both.map((s) => s.slice(0, n));
}

/** The map as the referee and gameSetup (workshop-run.js) take it, as text: the first army in AWBW's order is Orange Star and the
 *  second Blue Moon, as on our own maps, both with Andy. Throws with a sentence when it can't be played. */
export function playable(cat, map, units) {
  const problem = problemOf(cat, map);
  if (problem) throw new Error(problem);
  const armies = countriesOf(cat, map), now = (c) => OURS[armies.indexOf(c)] ?? c, m = { ...map, units: map.units.map((u) => ({ ...u, country: now(u.country) })) };
  m.terrain = map.terrain.map((id) => { const e = cat.get(id); return e?.country ? buildingId(cat, e.building, now(e.country)) ?? id : id; });
  const t = toTurnFile(cat, m, { units, cos: ['Andy', 'Andy'] }), g = t.gameState, seat = (p) => (p ? SEATS[p - 1] : null);
  for (const b of g.buildings.flat()) { b.buildings_players_id = seat(b.buildings_players_id); if (kindOf(cat, b.terrain_id) === 'seam') b.buildings_capture = 99; }
  g.units.forEach((u, i) => { u.units_players_id = seat(u.units_players_id); if (m.units[i].hp) u.units_hit_points = m.units[i].hp; });
  g.players.forEach((p, i) => Object.assign(p, { players_id: SEATS[i], players_team: String(SEATS[i]), players_co_max_power: 270000, players_co_max_spower: 540000,
    players_income: 1000 * m.terrain.filter((id) => { const e = cat.get(id); return e?.country === OURS[i] && ['City', 'Base', 'Airport', 'Port', 'HQ'].includes(e.building); }).length,
    countries_name: cat.names[OURS[i]], users_username: `Player ${i + 1}` }));
  t.players.forEach((p, i) => { p.id = SEATS[i]; });
  g.currentTurnPId = SEATS[0];
  return JSON.stringify({ ...t, libaw: { spots: spots(cat, m), tiles: m.width * m.height, size: `${m.width}×${m.height}`, seams: m.terrain.some((id) => kindOf(cat, id) === 'seam') } });
}
