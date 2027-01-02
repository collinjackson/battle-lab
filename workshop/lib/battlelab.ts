// The helpers a bot written on the page can use without importing anything (docs/workshop.md). They read the
// arena's answers (libaw-arena docs/bot-abi.md) once per decision: every decision is a fresh start, so nothing
// is kept from one to the next. The page's copy starts with tables.mjs's output:
// unit names, costs, damage and terrain, from libaw's data.

@external("libaw", "ask")
declare function ask(kind: i32, arg: i32): i64;

// What was asked already, this decision.
let unitList: Unit[] | null = null, buildingList: Building[] | null = null;
let terrainAt: usize = 0, gameAt: usize = 0;
let seat: i32 = 0;
let logText: string = "";

function answer(kind: i32): usize { return <usize>(ask(kind, 0) >> 32); }
// @ts-ignore: decorator
@inline function u8at(p: usize, i: usize): i32 { return <i32>load<u8>(p + i); }

// The comments below are also the editor's help: names.mjs reads each /** */ and the // Group: lines into names.json.

/** A unit: on the map, or the one a build would make. */
export class Unit {
  /** A number that stays the unit's own. */
  id: i32 = 0;
  /** INFANTRY, TANK and so on; -1 if there's no unit. */
  type: i32 = -1;
  /** The player it belongs to. */
  owner: i32 = 0;
  /** It's yours. */
  isMine: bool = false;
  /** Its column; 0 is the left edge. */
  x: i32 = -1;
  /** Its row; 0 is the top edge. */
  y: i32 = -1;
  /** Its HP, 1 to 10. */
  hp: i32 = 10;
  /** Shots left for its main weapon. */
  ammo: i32 = 0;
  /** Fuel left. */
  fuel: i32 = 0;
  /** It has acted this turn. */
  hasMoved: bool = false;
  /** It's in a transport. */
  isCarried: bool = false;
  /** Its name, as text. */
  get name(): string { return this.type < 0 ? "none" : UNIT_NAMES[this.type]; }
  /** What a new one costs. */
  get cost(): i32 { return this.type < 0 ? 0 : UNIT_COST[this.type]; }
  /** What it's worth now, by its HP. */
  get value(): i32 { return this.cost * this.hp / 10; }
  /** Infantry or Mech. */
  get canCapture(): bool { return this.type == INFANTRY || this.type == MECH; }
  /** It flies, so terrain doesn't protect it. */
  get isAir(): bool { return this.type >= 0 && UNIT_AIR[this.type] == 1; }
  /** Artillery and the like: it hits from a distance, and isn't shot back at. */
  get isIndirect(): bool { return this.type >= 0 && UNIT_INDIRECT[this.type] == 1; }
  _hits: StaticArray<u8> | null = null;
}

const NOBODY = new Unit();

/** A city, base, airport, port, HQ and so on. */
export class Building {
  /** Its column; 0 is the left edge. */
  x: i32 = -1;
  /** Its row; 0 is the top edge. */
  y: i32 = -1;
  /** The number of its kind of terrain. */
  terrain: i32 = 0;
  /** The player it belongs to; 0 is nobody. */
  owner: i32 = 0;
  /** It's yours. */
  isMine: bool = false;
  /** Nobody owns it. */
  get isNeutral(): bool { return this.owner == 0; }
  /** The enemy owns it. */
  get isEnemy(): bool { return this.owner != 0 && !this.isMine; }
  /** It can be captured: it's a property, and not yours. */
  get canBeCaptured(): bool { return !this.isMine && TERRAIN_BUILDING[this.terrain] == 1; }
  /** It's an HQ. */
  get isHQ(): bool { return TERRAIN_HQ[this.terrain] == 1; }
}

/** One thing your side could do now. */
export class Action {
  // Group: What kind it is
  /** Attack a unit. */
  isAttack: bool = false;
  /** Capture a building. */
  isCapture: bool = false;
  /** Build a unit. */
  isBuild: bool = false;
  /** Move and do nothing else. */
  isMove: bool = false;
  /** Use a CO power. */
  isPower: bool = false;
  /** Get into a transport. */
  isLoad: bool = false;
  /** Drop a unit from a transport. */
  isUnload: bool = false;
  /** Join a damaged unit of the same type. */
  isJoin: bool = false;
  /** Give the units next to it fuel and ammo. */
  isSupply: bool = false;
  /** A Black Boat repairs the unit next to it. */
  isRepair: bool = false;
  /** Remove your own unit. */
  isDelete: bool = false;
  /** End the turn. It's never chosen by its score, only when nothing scores above 0. */
  isEndTurn: bool = false;
  // Group: Who and where
  /** The unit that acts, or the one a build makes. */
  unit: Unit = NOBODY;
  /** The unit an attack aims at. */
  target: Unit = NOBODY;
  /** The column the unit is in now. */
  fromX: i32 = -1;
  /** The row the unit is in now. */
  fromY: i32 = -1;
  /** The column it ends up in. */
  x: i32 = -1;
  /** The row it ends up in. */
  y: i32 = -1;
  /** How many tiles it moves. */
  steps: i32 = 0;
  /** Its place in the list of actions. */
  index: i32 = 0;
  // Estimates that bots now make in their own code (web/workshop-lessons.js). "Old." keeps a name out of the lists: bots saved before still use it.
  /** Old. An attack's damage, in percent of a full unit, without luck or CO effects. */
  get damage(): i32 { return this.isAttack ? hit(this.unit, this.unit.hp, this.target, this.target.hp, this.target.x, this.target.y) : 0; }
  /** Old. The damage expected back, in percent. */
  get counter(): i32 {
    const t = this.target, left = t.hp - this.damage / 10;
    if (!this.isAttack || left <= 0 || this.unit.isIndirect || t.isIndirect) return 0;
    return hit(t, left, this.unit, this.unit.hp, this.x, this.y);
  }
  /** Old. What an attack is worth: the funds its damage destroys, less the funds lost to the answer. */
  get gain(): i32 {
    if (!this.isAttack) return 0;
    const lose = min(this.counter, this.unit.hp * 10), win = min(this.damage, this.target.hp * 10);
    return (this.target.cost * win - this.unit.cost * lose) / 100;
  }
  /** Old. The damage the enemy could do to the unit next turn where it ends up, in percent of a full unit: everything that can reach it, added up. */
  get danger(): i32 {
    if (!this.isAttack) return danger(this.unit, this.x, this.y);
    return harm(this.unit, max(0, this.unit.hp - this.counter / 10), this.x, this.y, this.target, max(0, this.target.hp - this.damage / 10));
  }
  /** Old. The same as danger, in funds. */
  get risk(): i32 { return this.unit.cost * this.danger / 100; }
  /** Old. The risk where the unit is now, less the risk where it ends up: above 0 if going there is safer than staying. */
  get safer(): i32 { return this.unit.cost * danger(this.unit, this.fromX, this.fromY) / 100 - this.risk; }
}

function hit(a: Unit, hpA: i32, d: Unit, hpD: i32, x: i32, y: i32): i32 {
  if (a.type < 0 || d.type < 0) return 0;
  const base = UNIT_DAMAGE[a.type * 25 + d.type];
  const stars = UNIT_AIR[d.type] == 1 ? 0 : defense(x, y);
  return base * hpA * (100 - stars * hpD) / 1000;
}

// Group: The rules of attacks
/** The game's damage table: what a unit of the first type does to one of the second, in percent, when both have full HP and the terrain gives no cover. 0 if it can't hurt it. */
export function baseDamage(from: i32, to: i32): i32 { return from < 0 || to < 0 ? 0 : UNIT_DAMAGE[from * 25 + to]; }

/** Whether this unit could attack a tile on its next turn. Direct units move first, by movement cost and fuel, and the other side's units block them where they are now. Indirect units fire from where they are. Ammo isn't checked, nor whether a free tile is left to attack from. */
export function canAttack(u: Unit, x: i32, y: i32): bool {
  const g = game(), w = <i32>load<u16>(g);
  if (u.type < 0 || u.isCarried || UNIT_RANGE_MAX[u.type] == 0 || x < 0 || y < 0 || x >= w || y >= <i32>load<u16>(g, 2)) return false;
  return hits(u)[y * w + x] == 1;
}

// Group: Old
/** Old. The damage the enemy could do to this unit next turn if it stood at (x, y), in percent of a full unit. */
export function danger(u: Unit, x: i32, y: i32): i32 { return harm(u, u.hp, x, y, NOBODY, 0); }

/** Old. The funds one attack by this unit would destroy, less the funds lost to one, averaged over the enemy's units; minus its cost if it can't hurt any. */
export function matchup(u: Unit): i32 {
  if (u.type < 0) return 0;
  const all = units();
  let sum = 0, n = 0, harmless = true;
  for (let i = 0; i < all.length; i++) {
    const e = all[i];
    if (e.isMine) continue;
    if (UNIT_DAMAGE[u.type * 25 + e.type] > 0) harmless = false;
    sum += (e.cost * min(100, UNIT_DAMAGE[u.type * 25 + e.type]) - u.cost * min(100, UNIT_DAMAGE[e.type * 25 + u.type])) / 100; n++;
  }
  return !n ? 0 : harmless ? -u.cost : sum / n;
}

/** What the enemy's units could do to u, with hp, at (x, y); `but` has only `left` HP by then. */
function harm(u: Unit, hp: i32, x: i32, y: i32, but: Unit, left: i32): i32 {
  const g = game(), w = <i32>load<u16>(g);
  if (u.type < 0 || x < 0 || y < 0 || x >= w || y >= <i32>load<u16>(g, 2)) return 0;
  const all = units(), at = y * w + x;
  let sum = 0;
  for (let i = 0; i < all.length; i++) {
    const e = all[i], n = e == but ? left : e.hp;
    if (e.isMine || e.isCarried || n <= 0 || UNIT_DAMAGE[e.type * 25 + u.type] == 0) continue;
    if (hits(e)[at]) sum += hit(e, n, u, hp, x, y);
  }
  return min(sum, hp * 10);
}

/** Where a unit could attack on its next turn: 1 for each tile, row by row. Direct units move first, indirect ones stay. */
function hits(u: Unit): StaticArray<u8> {
  const known = u._hits;
  if (known) return known;
  const g = game(), w = <i32>load<u16>(g), h = <i32>load<u16>(g, 2), out = new StaticArray<u8>(w * h), far = UNIT_RANGE_MAX[u.type];
  u._hits = out;
  if (u.isIndirect) {
    for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) {
      const d = distance(x, y, u.x, u.y);
      if (d <= far && d >= UNIT_RANGE_MIN[u.type]) out[y * w + x] = 1;
    }
    return out;
  }
  if (!terrainAt) terrainAt = answer(4);
  // What moving to each tile leaves of its movement, plus 1; the other side's units are in the way.
  const left = new StaticArray<i32>(w * h), all = units(), todo = new Array<i32>();
  for (let i = 0; i < all.length; i++) if (all[i].isMine != u.isMine && all[i].x < w && all[i].y < h) left[all[i].y * w + all[i].x] = 99;
  left[u.y * w + u.x] = min(UNIT_MOVE[u.type], u.fuel) + 1; todo.push(u.y * w + u.x);
  for (let i = 0; i < todo.length; i++) {
    const t = todo[i], x = t % w, y = t / w;
    for (let k = 0; k < 4; k++) {
      const nx = x + (k == 0 ? 1 : k == 1 ? -1 : 0), ny = y + (k == 2 ? 1 : k == 3 ? -1 : 0);
      if (nx < 0 || ny < 0 || nx >= w || ny >= h) continue;
      const n = ny * w + nx;
      out[n] = 1;
      const id = <i32>load<u16>(terrainAt + <usize>n * 2), cost = id * 8 < TERRAIN_COST.length ? <i32>TERRAIN_COST[id * 8 + UNIT_WALK[u.type]] : 0;
      if (cost && left[t] - cost > left[n]) { left[n] = left[t] - cost; todo.push(n); }
    }
  }
  return out;
}

function game(): usize { if (!gameAt) gameAt = answer(3); return gameAt; }
function player(mine: bool): usize {
  const g = game(), n = load<u32>(g, 12);
  for (let i: u32 = 0; i < n; i++) {
    const p = g + 16 + i * 16;
    if ((<i32>load<u32>(p) == seat) == mine) return p;
  }
  return g + 16;
}

// Group: Looking around
/** Every unit you can see, yours too, and units in transports. */
export function units(): Unit[] {
  const known = unitList;
  if (known) return known;
  const b = answer(1), n = load<i32>(b), out = new Array<Unit>(n);
  for (let i = 0; i < n; i++) {
    const r = b + 4 + i * 16, u = new Unit();
    u.id = load<i32>(r); u.owner = load<i32>(r, 4); u.isMine = u.owner == seat;
    u.type = u8at(r, 8); u.x = u8at(r, 9); u.y = u8at(r, 10); u.hp = u8at(r, 11); u.ammo = u8at(r, 12); u.fuel = u8at(r, 13);
    u.hasMoved = (u8at(r, 14) & 1) == 1; u.isCarried = (u8at(r, 14) & 2) == 2;
    out[i] = u;
  }
  unitList = out;
  return out;
}

/** Every building on the map. */
export function buildings(): Building[] {
  const known = buildingList;
  if (known) return known;
  const b = answer(2), n = load<i32>(b), out = new Array<Building>(n);
  for (let i = 0; i < n; i++) {
    const r = b + 4 + i * 8, p = new Building();
    p.x = u8at(r, 0); p.y = u8at(r, 1); p.terrain = <i32>load<u16>(r, 2); p.owner = load<i32>(r, 4); p.isMine = p.owner == seat;
    out[i] = p;
  }
  buildingList = out;
  return out;
}

/** How many units of this type you have. */
export function count(type: i32): i32 {
  const all = units();
  let n = 0;
  for (let i = 0; i < all.length; i++) if (all[i].isMine && all[i].type == type) n++;
  return n;
}

// Group: Distances, in tiles
/** Tiles between two places, going up, down and sideways, whatever is in the way. */
export function distance(x1: i32, y1: i32, x2: i32, y2: i32): i32 { return abs(x1 - x2) + abs(y1 - y2); }

/** Old. Tiles to the nearest enemy unit you can see; 99 if there is none. */
export function enemyDistance(x: i32, y: i32): i32 {
  const all = units();
  let best = 99;
  for (let i = 0; i < all.length; i++) if (!all[i].isMine) best = min(best, distance(x, y, all[i].x, all[i].y));
  return best;
}

/** Old. Tiles to the nearest building that isn't yours and has none of your other units on it; 99 if there is none. */
export function captureDistance(x: i32, y: i32): i32 {
  const all = buildings();
  let best = 99;
  for (let i = 0; i < all.length; i++) {
    const b = all[i];
    if (b.isMine || TERRAIN_BUILDING[b.terrain] == 0) continue;
    const u = unitAt(b.x, b.y);
    if (u.isMine && !(b.x == x && b.y == y)) continue;
    best = min(best, distance(x, y, b.x, b.y));
  }
  return best;
}

/** Old. Tiles to the enemy's HQ; 99 if there is none. */
export function enemyHQDistance(x: i32, y: i32): i32 {
  const all = buildings();
  let best = 99;
  for (let i = 0; i < all.length; i++) if (all[i].isHQ && all[i].isEnemy) best = min(best, distance(x, y, all[i].x, all[i].y));
  return best;
}

// Group: Looking around
/** The unit at a place; its type is -1 if there is none. */
export function unitAt(x: i32, y: i32): Unit {
  const all = units();
  for (let i = 0; i < all.length; i++) if (all[i].x == x && all[i].y == y) return all[i];
  return NOBODY;
}

/** The terrain's defense stars at a place. */
export function defense(x: i32, y: i32): i32 {
  const g = game(), w = <i32>load<u16>(g), h = <i32>load<u16>(g, 2);
  if (x < 0 || y < 0 || x >= w || y >= h) return 0;
  if (!terrainAt) terrainAt = answer(4);
  const id = <i32>load<u16>(terrainAt + <usize>(y * w + x) * 2);
  return id < TERRAIN_DEFENSE.length ? TERRAIN_DEFENSE[id] : 0;
}

// Group: The game
/** The day, from 1 to 30. */
export function day(): i32 { return load<i32>(game(), 4); }
/** Your funds. */
export function myFunds(): i32 { return load<i32>(player(true), 4); }
/** The enemy's funds. */
export function enemyFunds(): i32 { return load<i32>(player(false), 4); }

// Group: Looking around
/** Everything your side could do now. */
export function actions(): Action[] {
  const b = answer(0), n = load<i32>(b), out = new Array<Action>(n);
  for (let i = 0; i < n; i++) {
    const r = b + 4 + i * 20, a = new Action(), kind = u8at(r, 0), then = u8at(r, 1);
    a.index = i;
    a.isEndTurn = kind == 0; a.isBuild = kind == 2; a.isPower = kind == 3;
    if (kind == 1) {
      a.isMove = then == 0; a.isAttack = then == 1; a.isCapture = then == 2; a.isLoad = then == 3; a.isJoin = then == 4;
      a.isSupply = then == 5; a.isRepair = then == 6; a.isUnload = then == 7; a.isDelete = then == 12;
      const id = load<i32>(r, 4), all = units();
      for (let j = 0; j < all.length; j++) if (all[j].id == id) { a.unit = all[j]; break; }
    }
    a.fromX = u8at(r, 8); a.fromY = u8at(r, 9); a.x = u8at(r, 10); a.y = u8at(r, 11);
    a.steps = max(0, u8at(r, 3) - 1);
    if (a.isAttack) a.target = unitAt(u8at(r, 12), u8at(r, 13));
    if (a.isBuild) {
      const u = new Unit();
      u.type = u8at(r, 2); u.isMine = true; u.owner = seat; u.x = a.x; u.y = a.y;
      a.unit = u;
    }
    out[i] = a;
  }
  return out;
}

// Group: The game
/** Shows a line under the board. Rated games ignore it. */
export function log(text: string): void { logText = logText.length ? logText + "\n" + text : text; }

// What the page's entry file (main.ts) and the host use; not for bots.
export function _begin(s: i32): void { seat = s; }
export function _log(): usize { return logText.length ? changetype<usize>(logText) : 0; }
