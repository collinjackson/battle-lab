// Battle Lab's own maps for /bots/write (CC0, like libaw's skirmish map):  node workshop/maps/make.mjs LIBAW OUT
// Each is its top half and a middle row that reads the same backwards; the bottom half is the top turned
// 180 degrees with the owners swapped, so both sides have the same. libaw's skirmish map is written along with them.
// EVEN: where the side that moves second gets one more Infantry (web/workshop-run.js), and why: 12 games of Greedy, JakeMan
// and Commander Wars Normal each against itself. Moving first won 27 to 8 on Skirmish and 22 to 8 on Airfield; with the Infantry
// 16 to 17 and 12 to 14. On Long Valley it's closer without: 17 to 10, and 6 to 22 with.
//   .  plain   f  wood   m  mountain   ~  sea   r  road   n  city   N  base   A  airport   T  com tower   (neutral)
//   H  HQ   B  base   P  airport   C  city   (player 1's; player 2's in the turned half)
import { readFileSync, writeFileSync, mkdirSync } from 'node:fs';
import { join } from 'node:path';
import { pathToFileURL } from 'node:url';

export const MAPS = {
  airfield: ['Airfield', [
    '~~.C...f..n..m...~~',
    '~.B.....m....f.n..~',
    'C.Hrrr.f..n.....m.~',
    '.Pf..r.n..m..f..n..',
    '..C..r....f.......f',
    'f.n..rrrrT.m....N..',
    'm..f....rrr....f..m']],
  valley: ['Long Valley', [
    '~~..f.n...m..f..n..~~',
    '~.C..m..f...n....f..~',
    'C.Brrr....f...m....m.',
    'f.H..r.n....f...n.f..',
    'C.Brrrr..m....A..m..n',
    'm..f..rr...n.....f...',
    '..n..m.rrrrrrr.m..n..']],
};
const EVEN = ['skirmish', 'airfield'];
const PLAIN = { '.': 1, m: 2, f: 3, '~': 28 }, NEUTRAL = { n: 34, N: 35, A: 36, T: 133 }, OWNED = [{ H: 42, B: 39, P: 40, C: 38 }, { H: 47, B: 44, P: 45, C: 43 }];
const ROAD = { ew: 15, ns: 16, ensw: 17, es: 18, sw: 19, nw: 20, en: 21, esw: 22, nsw: 23, enw: 24, ens: 25 };

/** A map in the form of libaw's skirmish.json, whose players it takes. */
export function build(id, skirmish) {
  const [name, top] = MAPS[id], W = top[0].length, mid = top.at(-1);
  if (top.some((r) => r.length !== W) || mid !== [...mid].reverse().join('')) throw new Error(`${id}: rows of ${top.map((r) => r.length)}; the middle row has to read the same backwards`);
  const rows = [...top, ...top.slice(0, -1).reverse().map((r) => [...r].reverse().join(''))], H = rows.length, road = (x, y) => rows[y]?.[x] === 'r';
  const map = JSON.parse(skirmish), g = map.gameState, ids = g.players.map((p) => p.players_id), income = [0, 0];
  g.terrain = []; g.buildings = []; g.units = [];
  for (let x = 0; x < W; x++) {
    const tiles = [], owned = [];
    for (let y = 0; y < H; y++) {
      const c = rows[y][x], side = y < top.length - 1 ? 0 : 1;
      let id = PLAIN[c] ?? NEUTRAL[c] ?? OWNED[side][c];
      if (c === 'r') { const k = ['e', 'n', 's', 'w'].filter((_, i) => road(x + [1, 0, 0, -1][i], y + [0, -1, 1, 0][i])).join(''); id = ROAD[k] ?? (k === 'n' || k === 's' ? 16 : 15); }
      if (!id) throw new Error(`${name}: ${c}`);
      tiles.push({ tiles_x: x, tiles_y: y, terrain_id: id });
      if (NEUTRAL[c] || OWNED[0][c]) {
        if (OWNED[0][c]) income[side] += 1000;
        owned.push({ buildings_x: x, buildings_y: y, terrain_id: id, buildings_players_id: NEUTRAL[c] ? null : ids[side], buildings_capture: 20 });
      }
    }
    g.terrain.push(tiles); g.buildings.push(owned);
  }
  g.players.forEach((p, i) => { p.players_income = income[i]; p.players_funds = i ? 0 : income[0]; });
  map.players.forEach((p, i) => { p.funds = i ? 0 : income[0]; });
  map.libaw = { map: id, license: 'CC0', rows, even: EVEN.includes(id) };
  return map;
}

if (import.meta.url === pathToFileURL(process.argv[1]).href) {
  const [libaw, out] = process.argv.slice(2), skirmish = readFileSync(join(libaw, 'web/states/skirmish.json'), 'utf8');
  mkdirSync(out, { recursive: true });
  const own = JSON.parse(skirmish); own.libaw.even = true;
  writeFileSync(join(out, 'skirmish.json'), JSON.stringify(own));
  for (const id of Object.keys(MAPS)) writeFileSync(join(out, `${id}.json`), JSON.stringify(build(id, skirmish)));
}
