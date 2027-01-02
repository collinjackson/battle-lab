// Makes lib/tables.ts from libaw's data tables:  node workshop/lib/tables.mjs LIBAW > tables.ts
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
const read = (f) => JSON.parse(readFileSync(join(process.argv[2], 'data', f), 'utf8'));
const units = read('units.json'), damage = read('damage.json'), terrain = read('terrain.json');
// The arena numbers unit types alphabetically (libaw-arena docs/bot-abi.md), capitals and all.
const ORDER = ['APC', 'Anti-Air', 'Artillery', 'B-Copter', 'Battleship', 'Black Boat', 'Black Bomb', 'Bomber', 'Carrier', 'Cruiser', 'Fighter', 'Infantry', 'Lander',
  'Md.Tank', 'Mech', 'Mega Tank', 'Missile', 'Neotank', 'Piperunner', 'Recon', 'Rocket', 'Stealth', 'Sub', 'T-Copter', 'Tank'];
if (ORDER.length !== Object.keys(units).length || ORDER.some((n) => !units[n])) throw new Error('libaw’s units aren’t the arena’s');
const WALK = ['F', 'B', 'T', 'W', 'A', 'S', 'L', 'P'];   // ways to move: on foot, tires, and so on
if (ORDER.some((n) => !WALK.includes(units[n].move_type))) throw new Error('a way to move that isn’t known');
const last = Math.max(...Object.keys(terrain).map(Number).filter((n) => n < 1000));
const byId = (f) => Array.from({ length: last + 1 }, (_, i) => (terrain[i] ? f(terrain[i]) : 0));
const list = (name, type, v) => `export const ${name}: StaticArray<${type}> = [${v.join(', ')}];`;
console.log(['// Made by tables.mjs from libaw’s data (MIT OR Apache-2.0).',
  ...ORDER.map((n, i) => `export const ${n.toUpperCase().replace(/[^A-Z]/g, '_').replace('MD_TANK', 'MED_TANK')}: i32 = ${i};`),
  list('UNIT_NAMES', 'string', ORDER.map((n) => JSON.stringify(n))),
  list('UNIT_COST', 'i32', ORDER.map((n) => units[n].cost)),
  list('UNIT_AIR', 'u8', ORDER.map((n) => (units[n].move_type === 'A' ? 1 : 0))),
  list('UNIT_INDIRECT', 'u8', ORDER.map((n) => (units[n].range?.[1] > 1 ? 1 : 0))),
  list('UNIT_MOVE', 'i32', ORDER.map((n) => units[n].move)),
  list('UNIT_WALK', 'i32', ORDER.map((n) => WALK.indexOf(units[n].move_type))),
  list('UNIT_RANGE_MIN', 'i32', ORDER.map((n) => units[n].range?.[0] ?? 0)),
  list('UNIT_RANGE_MAX', 'i32', ORDER.map((n) => units[n].range?.[1] ?? 0)),
  list('TERRAIN_COST', 'u8', Array.from({ length: last + 1 }, (_, i) => WALK.map((w) => terrain[i]?.move?.[w] ?? 0)).flat()),
  list('UNIT_DAMAGE', 'i32', ORDER.flatMap((a) => ORDER.map((d) => damage[a]?.[d] ?? 0))),
  list('TERRAIN_DEFENSE', 'i32', byId((t) => t.defense ?? 0)),
  list('TERRAIN_BUILDING', 'u8', byId((t) => (t.building && !['Missile', 'PipeSeam'].includes(t.building) ? 1 : 0))),
  list('TERRAIN_HQ', 'u8', byId((t) => (t.building === 'HQ' ? 1 : 0))), ''].join('\n'));
