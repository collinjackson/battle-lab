// The map editor's model (web/editor.js): a map, the terrain catalog it's painted from, joining
// roads, rivers and pipes to their neighbors, symmetry, resizing, and AWBW's map text format in
// and out. Pure: no DOM, so node tests/map-core.test.mjs runs it.
//
// Terrain ids are AWBW's own: libaw's data/terrain.json is keyed by them (its replay converters
// read AWBW's records with the same ids), and libaw's web/assets/terrain-map.json says which way
// each road, river and pipe id runs ("arms"). The catalog is built from those two files, so no id
// is typed out here except the few plain ones named below.
//
// A map: {name, width, height, terrain: number[] (row-major AWBW ids), units: [{x, y, kind, country}]}.
// Buildings are terrain: a building's id names its type and its country (or neutral).

export const MAP_FORMAT = 'battle-lab-map';
export const MAX_SIDE = 100;          // what the editor allows; AWBW's own designer may allow less
export const AWBW_SIDE = 50;          // past this, a hint says to check AWBW's limit before uploading

// The few ids the editor names (AWBW's): everything else comes from the tables.
export const ID = { plain: 1, mountain: 2, wood: 3, sea: 28, reef: 33, teleport: 195 };

const SIDES = ['n', 'e', 's', 'w'];
const STEP = { n: [0, -1], e: [1, 0], s: [0, 1], w: [-1, 0] };
const OPP = { n: 's', s: 'n', e: 'w', w: 'e' };
const armsKey = (arms) => [...arms].sort().join('');

/** The catalog: every AWBW terrain id the editor can paint, with what it is.
 *  terrain: libaw data/terrain.json; tmap: libaw web/assets/terrain-map.json; countries: libaw
 *  art.js AWBW_COUNTRIES ({code: 'orangestar', ...}, in AWBW's order). */
export function makeCatalog(terrain, tmap, countries) {
  const squash = (s) => s.toLowerCase().replace(/[^a-z]/g, '');
  const codeOf = new Map(Object.entries(countries).map(([code, nm]) => [nm, code]));
  const byId = new Map();
  const names = {};   // country code -> its name as the tables spell it ("Orange Star")
  const lines = { road: new Map(), river: new Map(), pipe: new Map() };   // kind -> arms -> id
  const building = {};   // type -> country code ('' neutral) -> id
  for (const [k, t] of Object.entries(terrain)) {
    const id = Number(k);
    if (id >= 1000) continue;   // the Replay Player's joined seas and shoals: not AWBW map ids
    const m = tmap[k] ?? {};
    // A pipe end is named for its capped side ("NPipe End", 107, has its cap to the north); the pipe
    // runs off the opposite side. Checked against 1,120 AWBW maps: 107 joins a pipe to its south,
    // 108 west, 109 north, 110 east. libaw's table gives the capped side, so it's turned around here.
    const arms = m.kind === 'pipe' && m.arms?.length === 1 ? OPP[m.arms] : m.arms;
    const e = { id, name: t.name, kind: 'plain', building: null, country: null, arms: arms ?? null, move: t.move ?? {} };
    if (t.building && !['Missile', 'PipeSeam'].includes(t.building)) {
      e.kind = 'building';
      e.building = t.building;
      const label = { City: 'City', Base: 'Base', Airport: 'Airport', Port: 'Port', HQ: 'HQ', ComTower: 'Com Tower', Lab: 'Lab' }[t.building] ?? t.building;
      const cname = t.name.endsWith(label) ? t.name.slice(0, -label.length).trim() : t.name;
      const code = cname === 'Neutral' ? '' : codeOf.get(squash(cname));
      if (code == null) continue;   // a country the art doesn't know
      e.country = code || null;
      if (code) names[code] = cname;
      (building[t.building] ??= {})[code] = id;
    } else if (m.kind) {
      e.kind = m.kind;   // road, river, pipe
      lines[m.kind].set(armsKey(arms ?? ''), id);
    } else {
      e.kind = { plain: 'plain', mountain: 'mountain', wood: 'wood', sea: 'sea', reef: 'reef', shoal: 'shoal', 'bridge-h': 'bridge', 'bridge-v': 'bridge',
        seam: 'seam', rubble: 'rubble', silo: 'silo', 'silo-empty': 'silo-empty' }[m.base] ?? 'plain';
      if (id === ID.teleport) e.kind = 'teleport';
      if (e.kind === 'bridge') e.axis = m.base === 'bridge-h' ? 'h' : 'v';
      if (e.kind === 'seam' || e.kind === 'rubble') e.axis = /^H|^h/.test(t.name) || (e.kind === 'seam' && id === 113) ? 'h' : 'v';
    }
    byId.set(id, e);
  }
  // Pipe seams share a name; AWBW's images say 113 runs east-west and 114 north-south (art.js).
  const axisIds = (kind) => {
    const r = {};
    for (const e of byId.values()) if (e.kind === kind) r[e.axis] ??= e.id;
    return r;
  };
  const shoals = [...byId.values()].filter((e) => e.kind === 'shoal').map((e) => e.id).sort((a, b) => a - b);
  // Shoal-N, -S, -E, -W by name: the side the land is on.
  const shoalBySide = {};
  for (const id of shoals) { const s = /Shoal-([NSEW])/.exec(byId.get(id).name)?.[1]; if (s) shoalBySide[s.toLowerCase()] = id; }
  const order = Object.keys(countries).filter((c) => names[c]);
  return {
    byId, names, order, lines, building, shoalBySide,
    bridge: axisIds('bridge'), seam: axisIds('seam'), rubble: axisIds('rubble'),
    get: (id) => byId.get(id) ?? null,
    has: (id) => byId.has(id),
  };
}

/** The tile kind at id ('plain', 'road', 'building', ...), or null for an unknown id. */
export const kindOf = (cat, id) => cat.byId.get(id)?.kind ?? null;

/** The kinds whose id depends on their neighbors (joined to them by autotile). */
export const JOINED = new Set(['road', 'river', 'pipe', 'shoal', 'bridge', 'seam', 'rubble']);

/** What a palette swatch paints: the first id of a joined kind stands for the kind. */
export function kindRep(cat, kind) {
  if (kind === 'road' || kind === 'river' || kind === 'pipe') return cat.lines[kind].get('ew');
  if (kind === 'shoal') return cat.shoalBySide.n;
  if (kind === 'bridge' || kind === 'seam' || kind === 'rubble') return cat[kind].h;
  return null;
}

/** The building id of type for country ('' or null: neutral), or null when there's none (no neutral HQ). */
export const buildingId = (cat, type, country) => cat.building[type]?.[country || ''] ?? null;

// ---------------------------------------------------------------------------------------------
// Maps

export function newMap(width, height, fill = ID.plain, name = '') {
  return { name, width, height, terrain: new Array(width * height).fill(fill), units: [] };
}
export const cloneMap = (m) => ({ ...m, terrain: m.terrain.slice(), units: m.units.map((u) => ({ ...u })) });
export const inMap = (m, x, y) => x >= 0 && y >= 0 && x < m.width && y < m.height;
export const idAt = (m, x, y) => (inMap(m, x, y) ? m.terrain[y * m.width + x] : undefined);
export const unitAt = (m, x, y) => m.units.find((u) => u.x === x && u.y === y) ?? null;

/** Sets the tile at x, y (no joining; see paint). */
export function setId(m, x, y, id) { if (inMap(m, x, y)) m.terrain[y * m.width + x] = id; }

/** Puts a unit on x, y (replacing any there), or removes it with kind null. */
export function setUnit(m, x, y, kind, country) {
  if (!inMap(m, x, y)) return;
  m.units = m.units.filter((u) => u.x !== x || u.y !== y);
  if (kind) m.units.push({ x, y, kind, country });
}

/** The armies on a map: country codes owning a building or a unit, in AWBW's country order. */
export function countriesOf(cat, m) {
  const seen = new Set(m.units.map((u) => u.country));
  for (const id of m.terrain) { const c = cat.byId.get(id)?.country; if (c) seen.add(c); }
  return cat.order.filter((c) => seen.has(c));
}

// ---------------------------------------------------------------------------------------------
// Joining: a road, river or pipe takes the id whose arms reach its neighbors of the same kind; a
// shoal faces its land; a bridge, pipe seam or rubble lies across the water or along the pipe.

const isWater = (k) => k === 'sea' || k === 'reef' || k === 'shoal';

/** The id the tile at x, y should have given its neighbors, or its own id when it isn't joined. */
export function joinedId(cat, m, x, y) {
  const id = idAt(m, x, y), e = cat.byId.get(id);
  if (!e || !JOINED.has(e.kind)) return id;
  const nk = (s) => { const [dx, dy] = STEP[s]; const n = cat.byId.get(idAt(m, x + dx, y + dy)); return n ?? null; };
  const along = (n, s) => n?.axis === (s === 'e' || s === 'w' ? 'h' : 'v');   // a bridge/seam lying that way
  if (e.kind === 'bridge' || e.kind === 'seam' || e.kind === 'rubble') {
    let h = 0, v = 0;
    for (const s of SIDES) {
      const n = nk(s), horiz = s === 'e' || s === 'w';
      if (!n) continue;
      if (e.kind === 'bridge') {
        if (n.kind === 'road' || (n.kind === 'bridge')) horiz ? h += 2 : v += 2;
        if (isWater(n.kind) || n.kind === 'river') horiz ? v++ : h++;   // water beside it: it spans the other way
      } else if (n.kind === 'pipe' || n.kind === 'seam' || n.kind === 'rubble') {
        if (n.kind === 'pipe' || along(n, s)) horiz ? h += 2 : v += 2;
      }
    }
    return cat[e.kind][v > h ? 'v' : 'h'] ?? id;
  }
  if (e.kind === 'shoal') {
    // Shoal-N has its land to the north (by its name); the side with land, else the first.
    for (const s of SIDES) { const n = nk(s); if (n && !isWater(n.kind) && n.kind !== 'river' && n.kind !== 'bridge' && n.kind !== 'teleport') return cat.shoalBySide[s] ?? id; }
    return id;
  }
  // road, river, pipe
  const arms = [];
  for (const s of SIDES) {
    const n = nk(s);
    if (!n) continue;
    if (n.kind === e.kind) arms.push(s);
    else if (e.kind === 'road' && n.kind === 'bridge' && along(n, s)) arms.push(s);
    else if (e.kind === 'river' && n.kind === 'bridge' && !along(n, s)) arms.push(s);
    else if (e.kind === 'pipe' && (n.kind === 'seam' || n.kind === 'rubble') && along(n, s)) arms.push(s);
  }
  if (e.kind === 'river' && arms.length <= 1) {
    // A river runs into the sea: straight on if it can, else toward the first water beside it.
    const wet = SIDES.filter((s) => isWater(nk(s)?.kind));
    const on = arms.length ? OPP[arms[0]] : null;
    if (on && wet.includes(on)) arms.push(on);
    else if (wet.length) arms.push(wet[0]);
  }
  return lineId(cat, e.kind, arms) ?? id;
}

/** The id of kind (road, river, pipe) with these arms, or the nearest one there is. */
export function lineId(cat, kind, arms) {
  const t = cat.lines[kind];
  const k = armsKey(arms);
  if (t.has(k)) return t.get(k);
  if (arms.length === 0) return t.get('ew');
  if (arms.length === 1) return t.get(k) ?? t.get(arms[0] === 'n' || arms[0] === 's' ? 'ns' : 'ew');
  // Pipes have no three- or four-way piece: keep a straight run if there is one.
  if (arms.includes('n') && arms.includes('s') && t.has('ns') && !(arms.includes('e') && arms.includes('w') && arms.length === 2)) return t.get('ns');
  if (arms.includes('e') && arms.includes('w') && t.has('ew')) return t.get('ew');
  for (let i = 0; i < arms.length; i++) for (let j = i + 1; j < arms.length; j++) { const p = armsKey([arms[i], arms[j]]); if (t.has(p)) return t.get(p); }
  return t.get('ew');
}

/** Which joining families a tile kind belongs to (null: it joins to nothing). A bridge is in two: it
 *  carries a road across water. */
const FAMILY = { road: ['road'], bridge: ['road', 'water'], river: ['water'], sea: ['water'], reef: ['water'], shoal: ['water'],
  pipe: ['pipe'], seam: ['pipe'], rubble: ['pipe'] };
const familyOf = (kind) => FAMILY[kind] ?? null;

/** Joins the tiles at cells ([[x, y]]) and their neighbors to what's around them, in place.
 *  Bridges, seams and rubble first (roads and pipes join to the way they lie), then the rest. */
export function autotile(cat, m, cells = null) {
  const todo = new Set();
  const add = (x, y) => { if (inMap(m, x, y)) todo.add(y * m.width + x); };
  // A cell is [x, y] or [x, y, kindBefore]. Its neighbors are re-joined only when they're related to
  // the tile placed (or the one it replaced): a road laid by hand stays as it is beside new plains.
  if (cells) for (const [x, y, before] of cells) {
    add(x, y);
    const fams = [kindOf(cat, idAt(m, x, y)), before].map(familyOf).filter(Boolean);
    if (!fams.length) continue;
    for (const s of SIDES) {
      const nx = x + STEP[s][0], ny = y + STEP[s][1], nf = familyOf(kindOf(cat, idAt(m, nx, ny)));
      if (nf && fams.some((f) => f.some((g) => nf.includes(g)))) add(nx, ny);
    }
  }
  else for (let i = 0; i < m.terrain.length; i++) todo.add(i);
  const list = [...todo];
  for (const pass of [['bridge', 'seam', 'rubble'], ['road', 'river', 'pipe', 'shoal']])
    for (const i of list) {
      const x = i % m.width, y = (i / m.width) | 0;
      if (pass.includes(kindOf(cat, m.terrain[i]))) m.terrain[i] = joinedId(cat, m, x, y);
    }
  return m;
}

// ---------------------------------------------------------------------------------------------
// Symmetry: each mode's images of a tile (the tile itself first), with how each turns the map
// (for arms) and which army it hands the tile to (k: the k-th side after the painter's own).

export const SYMMETRY = {
  none: 'None',
  x: 'Mirror left–right',
  y: 'Mirror top–bottom',
  rot180: 'Rotate 180°',
  xy: 'Mirror both ways (4)',
  rot90: 'Rotate 90° (4, square maps)',
};

/** [{x, y, t, k}] for the tile x, y under mode: t names the turn ('id', 'x', 'y', 'r180', 'r90',
 *  'r270'), k the army it goes to (0: the painter's). Duplicates (the middle row) are dropped. */
export function images(m, x, y, mode) {
  const W = m.width - 1, H = m.height - 1;
  const out = [{ x, y, t: 'id', k: 0 }];
  const add = (a, b, t, k) => { if (!out.some((o) => o.x === a && o.y === b)) out.push({ x: a, y: b, t, k }); };
  if (mode === 'rot90' && m.width !== m.height) mode = 'rot180';
  if (mode === 'x') add(W - x, y, 'x', 1);
  else if (mode === 'y') add(x, H - y, 'y', 1);
  else if (mode === 'rot180') add(W - x, H - y, 'r180', 1);
  else if (mode === 'xy') { add(W - x, y, 'x', 1); add(W - x, H - y, 'r180', 2); add(x, H - y, 'y', 3); }
  else if (mode === 'rot90') { add(W - y, x, 'r90', 1); add(W - x, H - y, 'r180', 2); add(y, H - x, 'r270', 3); }
  return out;
}

const TURN_SIDE = {
  id: { n: 'n', e: 'e', s: 's', w: 'w' },
  x: { n: 'n', e: 'w', s: 's', w: 'e' },
  y: { n: 's', e: 'e', s: 'n', w: 'w' },
  r180: { n: 's', e: 'w', s: 'n', w: 'e' },
  r90: { n: 'e', e: 's', s: 'w', w: 'n' },     // clockwise
  r270: { n: 'w', e: 'n', s: 'e', w: 's' },
};

/** The army a tile's country becomes in image k: the k-th after it among sides (the armies the
 *  map is for, e.g. ['os', 'bm']); a country not among them keeps its own. */
export function sideCountry(country, sides, k) {
  if (!country || !k || !sides?.length) return country;
  const i = sides.indexOf(country);
  return i < 0 ? country : sides[(i + k) % sides.length];
}

/** id as it looks after turn t, handed to army k of sides. */
export function turnId(cat, id, t, k = 0, sides = []) {
  const e = cat.byId.get(id);
  if (!e) return id;
  const turn = TURN_SIDE[t] ?? TURN_SIDE.id;
  if (e.arms && cat.lines[e.kind]) return lineId(cat, e.kind, [...e.arms].map((s) => turn[s]));
  if (e.kind === 'shoal') { const s = Object.entries(cat.shoalBySide).find(([, v]) => v === id)?.[0]; return s ? cat.shoalBySide[turn[s]] ?? id : id; }
  if (e.axis && (t === 'r90' || t === 'r270')) return cat[e.kind][e.axis === 'h' ? 'v' : 'h'] ?? id;
  if (e.kind === 'building') {
    const c = sideCountry(e.country, sides, k);
    return c === e.country ? id : buildingId(cat, e.building, c) ?? buildingId(cat, 'City', c) ?? id;
  }
  return id;
}

/** How symmetric the map is under mode: {match, total, off: [[x, y]] (tiles whose image differs)}.
 *  Tiles compare by kind and building type (a road's way and a building's army don't count; the
 *  armies are compared apart, by sides), units by kind, and by army through sides. */
export function symmetryScore(cat, m, mode, sides = []) {
  const off = [];
  let total = 0;
  const sig = (id) => { const e = cat.byId.get(id); return e ? (e.kind === 'building' ? `b:${e.building}` : e.kind) : String(id); };
  for (let y = 0; y < m.height; y++)
    for (let x = 0; x < m.width; x++) {
      const imgs = images(m, x, y, mode).slice(1);
      if (!imgs.length) continue;
      total++;
      const id = idAt(m, x, y), e = cat.byId.get(id), u = unitAt(m, x, y);
      let ok = true;
      for (const im of imgs) {
        const jd = idAt(m, im.x, im.y), f = cat.byId.get(jd);
        if (sig(id) !== sig(jd)) ok = false;
        else if (e?.kind === 'building' && sides.length && sideCountry(e.country, sides, im.k) !== f?.country) ok = false;
        const v = unitAt(m, im.x, im.y);
        if (!!u !== !!v || (u && (u.kind !== v.kind || (sides.length && sideCountry(u.country, sides, im.k) !== v.country)))) ok = false;
      }
      if (!ok) off.push([x, y]);
    }
  return { match: total - off.length, total, off };
}

// ---------------------------------------------------------------------------------------------
// Editing operations: each changes m in place and returns the tiles it touched (for joining).

/** The tiles a square brush of size covers around x, y (size 2 covers x..x+1). */
export function brushCells(m, x, y, size = 1) {
  const out = [], lo = -Math.floor((size - 1) / 2);
  for (let dy = lo; dy < lo + size; dy++) for (let dx = lo; dx < lo + size; dx++) if (inMap(m, x + dx, y + dy)) out.push([x + dx, y + dy]);
  return out;
}

/** Paints id on cells and their symmetric images; joins the result when join is on. */
export function paint(cat, m, cells, id, { mode = 'none', sides = [], join = true } = {}) {
  const touched = [];
  for (const [x, y] of cells)
    for (const im of images(m, x, y, mode)) {
      const before = kindOf(cat, idAt(m, im.x, im.y));
      setId(m, im.x, im.y, turnId(cat, id, im.t, im.k, sides));
      touched.push([im.x, im.y, before]);
    }
  if (join) autotile(cat, m, touched);
  return touched;
}

/** Places (or with kind null removes) a unit on cells and their images, each for its image's army. */
export function placeUnits(m, cells, kind, country, { mode = 'none', sides = [] } = {}) {
  const touched = [];
  for (const [x, y] of cells)
    for (const im of images(m, x, y, mode)) { setUnit(m, im.x, im.y, kind, sideCountry(country, sides, im.k)); touched.push([im.x, im.y]); }
  return touched;
}

/** The class a fill spreads through: joined kinds as a whole (every road), else the exact id. */
const fillClass = (cat, id) => { const k = kindOf(cat, id); return k && JOINED.has(k) ? `k:${k}` : `i:${id}`; };

/** The tiles a fill from x, y spreads to (4-connected, same class). */
export function fillCells(cat, m, x, y) {
  if (!inMap(m, x, y)) return [];
  const want = fillClass(cat, idAt(m, x, y)), seen = new Uint8Array(m.width * m.height), out = [], stack = [[x, y]];
  while (stack.length) {
    const [cx, cy] = stack.pop();
    if (!inMap(m, cx, cy) || seen[cy * m.width + cx] || fillClass(cat, idAt(m, cx, cy)) !== want) continue;
    seen[cy * m.width + cx] = 1;
    out.push([cx, cy]);
    for (const s of SIDES) stack.push([cx + STEP[s][0], cy + STEP[s][1]]);
  }
  return out;
}

/** The tiles in the rectangle with corners a and b. */
export function rectCells(m, [ax, ay], [bx, by]) {
  const out = [];
  for (let y = Math.max(0, Math.min(ay, by)); y <= Math.min(m.height - 1, Math.max(ay, by)); y++)
    for (let x = Math.max(0, Math.min(ax, bx)); x <= Math.min(m.width - 1, Math.max(ax, bx)); x++) out.push([x, y]);
  return out;
}

/** A new map of width x height holding m's tiles moved by dx, dy (negative crops the left/top);
 *  new tiles are fill, units that fall off are dropped. Joined again along the new edges. */
export function resize(cat, m, width, height, { dx = 0, dy = 0, fill = ID.plain } = {}) {
  width = clampSide(width); height = clampSide(height);
  const r = newMap(width, height, fill, m.name);
  for (let y = 0; y < m.height; y++) for (let x = 0; x < m.width; x++) if (inMap(r, x + dx, y + dy)) setId(r, x + dx, y + dy, idAt(m, x, y));
  r.units = m.units.map((u) => ({ ...u, x: u.x + dx, y: u.y + dy })).filter((u) => inMap(r, u.x, u.y));
  return autotile(cat, r);
}

/** Where to put the old map in a resize, by anchor ('nw', 'n', 'ne', 'w', 'c', ...): dx, dy. */
export function anchorOffset(anchor, from, to) {
  const ax = anchor.includes('w') ? 0 : anchor.includes('e') ? 1 : 0.5;
  const ay = anchor.includes('n') ? 0 : anchor.includes('s') ? 1 : 0.5;
  return { dx: Math.round((to.width - from.width) * ax), dy: Math.round((to.height - from.height) * ay) };
}

export const clampSide = (n) => Math.max(1, Math.min(MAX_SIDE, Math.round(Number(n)) || 1));

// ---------------------------------------------------------------------------------------------
// AWBW's map text format: one line per row, top to bottom, each line the row's terrain ids left
// to right separated by commas (AWBW's map designer imports this; its maps download as it too).
// No units: AWBW's import takes terrain only.

export function toCsv(m) {
  const rows = [];
  for (let y = 0; y < m.height; y++) rows.push(m.terrain.slice(y * m.width, (y + 1) * m.width).join(','));
  return rows.join('\n') + '\n';
}

/** Reads AWBW's map text format, leniently: commas, semicolons, tabs or spaces between ids;
 *  blank lines skipped; short rows padded with plains; ids AWBW maps don't use are made plains
 *  (the Replay Player's joined seas and shoals, 1000 and up, become sea and shoal). Returns
 *  {map, warnings}, or throws when there's no grid at all. */
export function fromCsv(cat, text, name = '') {
  const warnings = [];
  const rows = String(text).replace(/^﻿/, '').split(/\r?\n/).map((l) => l.trim()).filter((l) => l && !/^#/.test(l))
    .map((l) => l.split(/[\s,;]+/).filter(Boolean));
  if (!rows.length) throw new Error('No map in that text: expected rows of terrain ids separated by commas.');
  if (rows.some((r) => r.some((c) => !/^-?\d+$/.test(c)))) throw new Error('That isn’t AWBW’s map text: every value should be a terrain id (a number).');
  const width = Math.max(...rows.map((r) => r.length)), height = rows.length;
  if (width > MAX_SIDE || height > MAX_SIDE) throw new Error(`That map is ${width}×${height}; the editor takes up to ${MAX_SIDE}×${MAX_SIDE}.`);
  if (rows.some((r) => r.length !== width)) warnings.push(`Rows had different lengths; short ones were padded with plains to ${width} wide.`);
  const m = newMap(width, height, ID.plain, name);
  const unknown = new Set();
  let joined = false;
  rows.forEach((r, y) => r.forEach((c, x) => {
    let id = Number(c);
    if (id >= 1000 && id <= 1045) { id = ID.sea; joined = true; } else if (id >= 1046 && id <= 1122) { id = cat.shoalBySide.n; joined = true; }
    if (!cat.has(id)) { unknown.add(id); id = ID.plain; }
    setId(m, x, y, id);
  }));
  if (unknown.size) warnings.push(`Unknown terrain ids made plains: ${[...unknown].slice(0, 8).join(', ')}${unknown.size > 8 ? ', …' : ''}.`);
  if (joined) { autotile(cat, m); warnings.push('Joined sea and shoal ids (1000 and up) were read as plain sea and shoal.'); }
  return { map: m, warnings };
}

// ---------------------------------------------------------------------------------------------
// The units list (AWBW's import doesn't take units, so they're placed by hand from this).
// "Orange Star Infantry at (3, 7)": x then y, counted from 0 at the top left.

export function unitsText(cat, m) {
  const by = new Map();
  for (const u of [...m.units].sort((a, b) => a.y - b.y || a.x - b.x)) {
    if (!by.has(u.country)) by.set(u.country, []);
    by.get(u.country).push(u);
  }
  const lines = [];
  for (const c of [...cat.order, ...[...by.keys()].filter((k) => !cat.order.includes(k))]) {
    const list = by.get(c);
    if (!list) continue;
    const n = cat.names[c] ?? c;
    lines.push(`# ${n}: ${list.length} unit${list.length === 1 ? '' : 's'}`);
    for (const u of list) lines.push(`${n} ${u.kind} at (${u.x}, ${u.y})`);
    lines.push('');
  }
  return lines.length ? lines.join('\n') : '# No units\n';
}

/** Reads unitsText back: [{x, y, kind, country}]; lines it can't read are skipped. kinds: the
 *  unit names allowed (libaw data/units.json's keys). */
export function parseUnitsText(cat, text, kinds) {
  const byName = new Map(Object.entries(cat.names).map(([c, n]) => [n.toLowerCase(), c]));
  const kindBy = new Map(kinds.map((k) => [k.toLowerCase(), k]));
  const out = [];
  for (const line of String(text).split(/\r?\n/)) {
    const mm = /^\s*(.+?)\s+at\s*\(\s*(\d+)\s*,\s*(\d+)\s*\)\s*$/i.exec(line);
    if (!mm) continue;
    const words = mm[1];
    for (const [cn, code] of byName) {
      if (!words.toLowerCase().startsWith(cn + ' ')) continue;
      const kind = kindBy.get(words.slice(cn.length + 1).trim().toLowerCase());
      if (kind) out.push({ x: Number(mm[2]), y: Number(mm[3]), kind, country: code });
      break;
    }
  }
  return out;
}

// ---------------------------------------------------------------------------------------------
// JSON: everything (name, size, terrain rows, units), for keeping a map and reading it back.

export function toJson(m) {
  const rows = [];
  for (let y = 0; y < m.height; y++) rows.push(m.terrain.slice(y * m.width, (y + 1) * m.width));
  return { format: MAP_FORMAT, version: 1, name: m.name || '', width: m.width, height: m.height, terrain: rows,
    units: m.units.map(({ x, y, kind, country }) => ({ x, y, country, kind })) };
}

/** Reads toJson's format, or a libaw storyboard / game (its start: an AWBW game Battle Lab
 *  loaded, at day 1). countryOf: {playerId: code} for a storyboard ({format: 'libaw-game'} docs
 *  carry it per turn as `countries`). kinds: unit names allowed. */
export function fromJson(cat, doc, kinds = null) {
  const warnings = [];
  if (typeof doc === 'string') doc = JSON.parse(doc);
  if (doc?.format === 'libaw-game' || Array.isArray(doc?.turns)) doc = doc.turns?.[0];
  if (doc?.start && Array.isArray(doc.start.terrain)) return fromState(cat, doc.start, doc.countries ?? {}, doc.meta?.map ?? doc.map ?? '');
  if (doc?.format !== MAP_FORMAT) throw new Error('That JSON isn’t a Battle Lab map (format "battle-lab-map") or a libaw game.');
  const rows = doc.terrain;
  const height = rows?.length | 0, width = height ? Math.max(...rows.map((r) => r.length)) : 0;
  if (!width || !height) throw new Error('That map has no terrain.');
  if (width > MAX_SIDE || height > MAX_SIDE) throw new Error(`That map is ${width}×${height}; the editor takes up to ${MAX_SIDE}×${MAX_SIDE}.`);
  const m = newMap(width, height, ID.plain, String(doc.name ?? ''));
  let bad = 0;
  rows.forEach((r, y) => r.forEach((id, x) => { if (cat.has(Number(id))) setId(m, x, y, Number(id)); else bad++; }));
  if (bad) warnings.push(`${bad} unknown terrain id${bad === 1 ? '' : 's'} made plains.`);
  const kindSet = kinds ? new Set(kinds) : null;
  for (const u of doc.units ?? []) {
    if (!inMap(m, u.x, u.y) || (kindSet && !kindSet.has(u.kind)) || !cat.names[u.country]) { warnings.push(`Skipped a unit: ${JSON.stringify(u)}`); continue; }
    setUnit(m, u.x, u.y, u.kind, u.country);
  }
  return { map: m, warnings };
}

/** A map from a libaw state (a storyboard's start): its terrain (a building's own id where the
 *  state lists one) and units, each unit given its player's country. */
export function fromState(cat, s, countryOf = {}, name = '') {
  const warnings = [];
  const m = newMap(s.width, s.height, ID.plain, name);
  for (let i = 0; i < s.width * s.height; i++) { const id = s.terrain[i]; m.terrain[i] = cat.has(id) ? id : ID.plain; }
  for (const [x, y, b] of s.buildings ?? []) if (b?.terrain != null && cat.has(b.terrain)) setId(m, x, y, b.terrain);
  for (const u of Object.values(s.units ?? {})) {
    if (u.carried_by != null) continue;
    const c = countryOf[u.owner] ?? countryOf[String(u.owner)];
    if (c && cat.names[c]) setUnit(m, u.x, u.y, u.kind, c);
    else warnings.push(`A ${u.kind} at (${u.x}, ${u.y}) has no country; left out.`);
  }
  if (m.terrain.some((id) => id >= 1000)) autotile(cat, m);
  return { map: m, warnings };
}

// ---------------------------------------------------------------------------------------------
// The board's state for libaw's Board (web/js/board.js): terrain, buildings (owner: country code,
// so the art draws each in its army's colors) and units.

export function boardState(cat, m) {
  const buildings = [];
  for (let y = 0; y < m.height; y++)
    for (let x = 0; x < m.width; x++) {
      const id = m.terrain[y * m.width + x], e = cat.byId.get(id);
      if (e && (e.kind === 'building' || e.kind === 'silo' || e.kind === 'seam')) buildings.push([x, y, { terrain: id, owner: e.country ?? null, capture: 20 }]);
    }
  const units = {};
  m.units.forEach((u, i) => { units[i + 1] = { id: i + 1, kind: u.kind, owner: u.country, x: u.x, y: u.y }; });
  return { width: m.width, height: m.height, terrain: m.terrain, buildings, units, weather: 'C', players: [] };
}

// ---------------------------------------------------------------------------------------------
// An AWBW turn file of the map at day 1 (the format libaw's engine starts a game from: wasm
// start / start_with, awbw::state_from), for "Play this map". One player per army, in AWBW's
// country order, players_id 1, 2, ...; funds as given. As in an AWBW game, each player's day 1 starts
// with income from the properties they own (perProperty each, 1000 by default): the engine pays
// every later turn's income itself when the turn begins, so the file credits the first player's.

/** Building types that pay income (libaw rules.rs is_income_property): not Com Towers or Labs. */
const INCOME = new Set(['City', 'Base', 'Airport', 'Port', 'HQ']);

export function toTurnFile(cat, m, { units: unitTable = {}, funds = 0, cos = [], perProperty = 1000 } = {}) {
  const armies = countriesOf(cat, m);
  const pid = new Map(armies.map((c, i) => [c, i + 1]));
  const terrain = [], buildings = [];
  for (let x = 0; x < m.width; x++) {
    const col = [], bcol = [];
    for (let y = 0; y < m.height; y++) {
      const id = idAt(m, x, y), e = cat.byId.get(id);
      col.push({ tiles_x: x, tiles_y: y, terrain_id: id });
      if (e && (e.kind === 'building' || e.kind === 'silo' || e.kind === 'seam'))
        bcol.push({ buildings_x: x, buildings_y: y, terrain_id: id, buildings_players_id: e.country ? pid.get(e.country) : null, buildings_capture: 20 });
    }
    terrain.push(col); buildings.push(bcol);
  }
  const units = m.units.map((u, i) => {
    const t = unitTable[u.kind] ?? {};
    return { units_id: i + 1, units_players_id: pid.get(u.country), units_name: u.kind, units_x: u.x, units_y: u.y, units_hit_points: 10,
      units_fuel: t.fuel ?? 99, units_ammo: t.ammo ?? 0, units_moved: 0, units_cargo1_units_id: 0, units_cargo2_units_id: 0, units_sub_dive: 'N', countries_code: u.country };
  });
  const props = (c) => m.terrain.filter((id) => { const e = cat.byId.get(id); return e?.country === c && INCOME.has(e.building); }).length;
  const day1 = armies.map((c, i) => funds + (i === 0 ? props(c) * perProperty : 0));
  const players = armies.map((c, i) => ({ players_id: i + 1, players_team: String(i + 1), co_name: cos[i] ?? 'No CO', players_funds: day1[i], players_order: i + 1,
    players_eliminated: 'N', players_co_power: 0, players_co_max_power: 0, players_co_max_spower: 0, players_co_power_on: 'N', players_income: 0, countries_code: c }));
  return {
    day: 1,
    players: players.map((p, i) => ({ id: p.players_id, funds: day1[i], order: p.players_order })),
    gameState: { terrain, buildings, units, players, currentTurnPId: players[0]?.players_id ?? 1, gameWeather: { code: 'C' }, name: m.name || 'Battle Lab map' },
  };
}
