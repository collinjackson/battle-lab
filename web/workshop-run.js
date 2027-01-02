// Plays a game between two WebAssembly bots in this page: libaw's rules and the arena's referee
// (workshop/referee, as WebAssembly) and the bots in the browser's own engine, metered so that they
// run out of fuel where the arena's would. No DOM: web/workshop-play.js (a worker) and the tests use it.
export const FUEL = 2_000_000_000;              // per decision (libaw-arena docs/bot-abi.md)
export const GAME_FUEL = 1_000_000_000_000;     // per league game
export const SEATS = [101, 102];
const utf8 = new TextDecoder(), bytes = new TextEncoder();

/** The referee from its compiled module. */
export async function referee(module) {
  const w = (await WebAssembly.instantiate(module, {})).exports;
  const read = (r) => {
    const v = BigInt.asUintN(64, r);
    return new Uint8Array(w.memory.buffer, Number(v >> 32n), Number(v & 0xffffffffn));
  };
  const put = (b) => { const p = w.alloc(b.length); new Uint8Array(w.memory.buffer, p, b.length).set(b); return [p, b.length]; };
  return {
    w, read,
    /** The module with its fuel meter; throws with what's wrong. */
    meter(wasm, fuel = FUEL) {
      const r = read(w.meter_module(...put(wasm), BigInt(fuel)));
      if (r[0]) throw new Error(utf8.decode(r.subarray(1)));
      return r.slice(1);
    },
    start(map, seed, story) { if (w.start(...put(bytes.encode(map)), BigInt(seed), story ? 1 : 0)) throw new Error('The map can’t be read.'); },
    json: (r) => { const b = read(r); return b.length ? JSON.parse(utf8.decode(b)) : null; },
    story: (names) => read(w.story(...put(bytes.encode(JSON.stringify(names))))).slice(),
  };
}

/** A bot ready to play: its metered module. `name` shows in the replay. fuel: its limit for a decision. */
export async function loadBot(ref, name, wasm, fuel = FUEL) {
  const metered = ref.meter(wasm, fuel), module = await WebAssembly.compile(metered);
  const has = new Map(WebAssembly.Module.exports(module).map((e) => [e.name, e.kind]));
  for (const [n, k] of [['memory', 'memory'], ['arena_alloc', 'function'], ['arena_pick', 'function']])
    if (has.get(n) !== k) throw new Error(`The module has no ${n}.`);
  // Its one memory (meter.rs): wiped before each decision, so that every decision starts as new.
  const [first] = WebAssembly.Module.customSections(module, 'pages'), pages = new DataView(first).getUint32(0, true);
  return { name, wasm, module, limit: fuel, memory: new WebAssembly.Memory({ initial: pages, maximum: 1024 }), used: 0 };
}

/** An AssemblyScript string in the bot's memory. */
function text(mem, p) {
  const d = new DataView(mem.buffer);
  if (!p || p < 4 || p > mem.buffer.byteLength) return '';
  const n = Math.min(d.getUint32(p - 4, true), 2000, mem.buffer.byteLength - p);
  return new TextDecoder('utf-16le').decode(new Uint8Array(mem.buffer, p, n & ~1));
}

/** One decision for the seat to move: {pick, fault (0 none, 1 out of fuel, 2 crashed), fuel, ...}. */
export function decide(ref, bot, seat) {
  let x = null;
  const ask = (kind, arg) => {
    const a = ref.w.answer(kind, arg), b = ref.read(a), len = b.length;
    const cost = ref.w.answer_cost(kind, len);
    if (!x) throw new Error('units(), buildings() and the other questions about the board only work inside score(), not at the top of the file.');
    if (-x.__fuel.value < cost) { x.__fuel.value = 0n; throw new Error('out of fuel'); }
    x.__fuel.value += cost;
    const at = x.arena_alloc(len) >>> 0;
    new Uint8Array(x.memory.buffer, at, len).set(ref.read(a));
    return BigInt.asIntN(64, (BigInt(at) << 32n) | BigInt(len));
  };
  const out = { pick: -1, fault: 0, fuel: 0, log: '', error: null };
  new Uint8Array(bot.memory.buffer, 0, bot.used).fill(0);
  bot.used = bot.memory.buffer.byteLength;
  try {
    x = new WebAssembly.Instance(bot.module, { libaw: { ask, memory: bot.memory } }).exports;
    out.pick = x.arena_pick(seat);
  } catch (e) {
    out.fault = x && x.__fuel.value >= 0n ? 1 : 2;
    out.error = e;
  }
  const left = x ? -x.__fuel.value : BigInt(bot.limit);
  out.fuel = Number(BigInt(bot.limit) - (left > 0n ? left : 0n));
  // What the page's own library keeps for it (workshop/lib/main.ts); other modules have neither. Not on the bot's fuel.
  const tell = (f) => { try { if (!x?.[f]) return ''; x.__fuel.value = -1_000_000n; return text(x.memory, x[f]()); } catch { return ''; } };
  if (out.fault === 2) out.message = tell('arena_error');
  out.log = tell('arena_log');
  if (x) bot.used = x.__pages.value * 65536;
  return out;
}

/** A whole game. bots: one per seat in turn order. Calls `step({day, seat, moves})` now and then; stopAt: 'fuel' or 'strike' ends the game at the
 *  watched seat's first. Returns {result, strikes: [{seat, day, kind, error, message}], logs, fuel, most, record?, story?}. */
export function playGame(ref, map, bots, seed, { story = false, record = false, watch = -1, step = null, stopAt = null } = {}) {
  ref.start(map, seed, story);
  const strikes = [], logs = [], fuel = [0, 0], most = [0, 0], moves = [0, 0];
  let stopped = false;
  for (let n = 0, seat; !stopped && (seat = ref.w.seat()); n++) {
    const i = SEATS.indexOf(seat), day = ref.w.day();
    const d = decide(ref, bots[i], seat);
    fuel[i] += d.fuel; most[i] = Math.max(most[i], d.fuel); if (d.pick !== -1) moves[i]++;
    const kind = ref.w.play(d.pick, d.fault, BigInt(d.fuel));
    if (kind) strikes.push({ seat: i, day, kind, pick: d.pick, error: d.error, message: d.message });
    // Running out of fuel can take seconds each time: a page stops the game there.
    if (i === watch && ((stopAt === 'fuel' && kind === 1) || (stopAt === 'strike' && kind))) stopped = true;
    if (d.log && i === watch && logs.length < 200) logs.push({ day, text: d.log });
    if (step && n % 50 === 0) step({ day, n });
  }
  return { result: ref.json(ref.w.result()), strikes, stopped, logs, fuel, most, moves,
    record: record ? ref.json(ref.w.record()) : null,
    story: story ? ref.story({ [SEATS[0]]: bots[0].name, [SEATS[1]]: bots[1].name }) : null };
}

// The test's games: every start is played from both seats. Start 1 is the map as it is; the others give
// both sides the same extra units in matching places, so that the games differ (a bot answers the same
// position the same way every time, and luck alone changes little).
export const GAMES = 20;
const EXTRA = ['Infantry', 'Mech', 'Recon', 'Tank', 'Artillery', 'Anti-Air', 'B-Copter'];

/** The extra units of a start: one, two or three, never the same as an earlier start's. */
function extras(start) {
  const seen = new Set(), got = [[]];
  let r = 2654435761;
  const draw = (k) => { r ^= r << 13; r >>>= 0; r ^= r >>> 17; r ^= r << 5; r >>>= 0; return r % k; };
  while (got.length <= start) {
    const e = Array.from({ length: 1 + draw(3) }, () => EXTRA[draw(EXTRA.length)]), k = [...e].sort().join();
    if (!seen.has(k)) { seen.add(k); got.push(e); }
  }
  return got[start];
}

/** Game n (from 0): {map, seat (0 moves first), seed, extra (the units each side starts with)}. */
export function gameSetup(mapText, units, n) {
  const map = JSON.parse(mapText), extra = extras(n >> 1), g = map.gameState, W = g.terrain.length, H = g.terrain[0].length;
  // The open tiles nearest each side's HQ: kept with an AWBW map (workshop-maps.js), and on our own maps, which are rotations, worked out here.
  const at = map.libaw?.spots ?? (() => {
    const hq = g.buildings.flat().find((b) => b.terrain_id === 42);
    const near = g.terrain.flat().filter((t) => t.terrain_id === 1 || (t.terrain_id >= 15 && t.terrain_id <= 25)).map((t) => [t.tiles_x, t.tiles_y, Math.abs(t.tiles_x - hq.buildings_x) + Math.abs(t.tiles_y - hq.buildings_y)])
      .sort((a, b) => a[2] - b[2] || a[0] - b[0] || a[1] - b[1]).slice(0, 3);
    return [near, near.map(([x, y]) => [W - 1 - x, H - 1 - y])];
  })();
  extra.length = Math.min(extra.length, at[0].length);
  const put = (kind, side, [x, y]) => g.units.push({
    units_id: g.units.length + 1, units_players_id: SEATS[side], units_name: kind, units_x: x, units_y: y,
    units_hit_points: 10, units_fuel: units[kind].fuel, units_ammo: units[kind].ammo, units_moved: 0, units_cargo1_units_id: 0, units_cargo2_units_id: 0,
    units_sub_dive: 'N', countries_code: side ? 'bm' : 'os' });
  for (const side of [0, 1]) extra.forEach((k, i) => put(k, side, at[side][i]));
  // Moving first is an edge. On maps where it's a big one, the other side has one more Infantry, on its Base (workshop/maps/make.mjs).
  const base = g.buildings.flat().find((b) => b.terrain_id === 44)   /* the second side's */, even = map.libaw?.even === true;
  if (even) put('Infantry', 1, [base.buildings_x, base.buildings_y]);
  return { map: JSON.stringify(map), seat: n & 1, seed: 1000 + n, extra, even };
}

/** The line of bot.ts an error came from (1-based), or null: the browser's stack, through the meter
 *  (ref.w.place) and AssemblyScript's source map, to the first frame in the bot's own file. */
export function lineOf(ref, error, sourceMap) {
  if (!sourceMap) return null;
  for (const m of String(error?.stack ?? '').matchAll(/wasm-function\[\d+\]:0x([0-9a-f]+)/g)) {
    const at = ref.w.place(parseInt(m[1], 16)), p = at < 0 ? null : sourceMap.find(at);
    if (p && p.source === 'bot.ts') return p.line + 1;
  }
  return null;
}

/** A WebAssembly source map: one line, whose columns are byte offsets. */
export function readMap(text) {
  const map = JSON.parse(text), B = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/', segs = [];
  let at = 0, src = 0, line = 0;
  for (const s of map.mappings.split(';').join(',').split(',')) {
    if (!s) continue;
    const v = []; let n = 0, shift = 0;
    for (const c of s) { const d = B.indexOf(c); n += (d & 31) * 2 ** shift; if (d & 32) shift += 5; else { v.push(n % 2 ? -(n - 1) / 2 : n / 2); n = 0; shift = 0; } }
    at += v[0];
    if (v.length > 3) { src += v[1]; line += v[2]; segs.push([at, src, line]); }
  }
  return { find(x) {
    let lo = 0, hi = segs.length;
    while (lo < hi) { const m = (lo + hi) >> 1; if (segs[m][0] <= x) lo = m + 1; else hi = m; }
    const g = segs[lo - 1];
    return g ? { source: map.sources[g[1]], line: g[2] } : null;
  } };
}

/** What a strike means, in words: {text, line}. */
export function explain(ref, strike, sourceMap) {
  const line = strike.kind <= 2 ? lineOf(ref, strike.error, sourceMap) : null, raw = `${strike.message || strike.error?.message || ''}`;
  if (strike.kind === 1) return { line, text: 'Out of fuel: one decision used all 2 billion instructions. Look for a loop that doesn’t end.' };
  if (strike.kind === 3) return { line, text: `Illegal pick: ${strike.pick} isn’t in the list of actions.` };
  if (strike.kind === 4) return { line, text: '400 actions in one turn, the most allowed.' };
  const why = /index out of range/i.test(raw) ? 'an index is outside the array'
    : /divide by zero|division by zero/i.test(raw) ? 'a whole number was divided by zero'
    : /stack/i.test(raw) ? 'a function calls itself too many times'
    : /unexpected 'null'/i.test(raw) ? 'a value is null'
    : /^unreachable/.test(raw) && !strike.message ? 'the code stopped itself, or used all 64 MB of memory'
    : raw;
  return { line, text: `Crashed: ${why.replace(/\.$/, '')}.` };
}
