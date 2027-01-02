// The opponents and maps of the bot editor (docs/workshop.md): the open bots that playtests offer too, and two small ones for the lessons.
// Weakest first. ms: about how long a game takes on each of our maps, and `big` on an AWBW map, on an Apple laptop; the page scales it to the visitor's.
import { OPPONENTS as OPEN } from './workshop-bots.js';
const ARENA = { by: 'libaw-arena', license: 'MIT OR Apache-2.0', source: 'https://github.com/collinjackson/libaw-arena/tree/5be02edfea95a380b0f37c0e997cadc59e5c0fe8/bots' };
const MS = { greedy: [[50, 200, 250], 550], 'commanderwars-normal': [[500, 1500, 2500], 4000], 'commanderwars-counterpoint': [[600, 2000, 3000], 5500], jakeman: [[200, 600, 1000], 3000] };
export const OPPONENTS = [
  { id: 'random', name: 'Random', ...ARENA, ms: [20, 50, 60], big: 200 },
  { id: 'hinted', name: 'Hinted', ...ARENA, ms: [50, 150, 200], big: 500 },
  ...OPEN.filter((o) => MS[o.id]).map((o) => ({ ...o, ms: MS[o.id][0], big: MS[o.id][1] })),
];
// Ours. `lesson`: only for a lesson.
export const MAPS = [
  { id: 'skirmish', name: 'Skirmish', size: '15×9' },
  { id: 'airfield', name: 'Airfield', size: '19×13', lesson: true },
  { id: 'valley', name: 'Long Valley', size: '21×13', lesson: true },
];
// AWBW maps in the menu, loaded from the relay when they're picked. Any other can be loaded by its number (workshop-maps.js).
export const AWBW = [
  { id: 36927, name: 'Caustic Finale', author: 'Hellraider' },
  { id: 77060, name: 'A Hope Forlorn', author: 'Voice of Akasha' },
  { id: 61748, name: 'Amber Valley', author: 'Bamboozle' },
  { id: 82950, name: 'End of Entropy', author: 'Voice of Akasha' },
  { id: 80184, name: 'Celeste', author: 'PikachuDX' },
];
