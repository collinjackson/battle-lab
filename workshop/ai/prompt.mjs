// The fixed part of Copy for AI's prompt (docs/workshop.md): the rules, and the helper library's own declarations and comments,
// taken from the file the bot is compiled with so that the two can't disagree.
//   node workshop/ai/prompt.mjs vendor/workshop/lib > prompt.txt
import { readFileSync } from 'node:fs';
import { pathToFileURL } from 'node:url';

/** battlelab.ts without its bodies: exported classes with their fields and getters, and exported functions, each with its comment; not the old names. */
export function declarations(src) {
  const out = [], lines = src.split('\n');
  let doc = [], inClass = false, skip = 0;
  const depth = (s) => { const t = s.replace(/\/\/.*|\/\*.*?\*\/|"(?:[^"\\]|\\.)*"/g, ''); return (t.match(/\{/g) ?? []).length - (t.match(/\}/g) ?? []).length; };
  for (const l of lines) {
    if (skip > 0) { skip += depth(l); continue; }
    if (/^\s*(\/\*\*| \*)/.test(l)) { doc.push(l); continue; }
    if (/^export class /.test(l)) { out.push(...doc, l); doc = []; inClass = true; continue; }
    if (inClass && l === '}') { out.push(l); inClass = false; continue; }
    const old = doc.join('').includes('/** Old. ');
    const fn = /^(\s*)((?:export function|get) \w+\([^)]*\): [\w\[\]]+) \{/.exec(l);
    if (fn && !/ _/.test(fn[2]) && (inClass || fn[2].startsWith('export'))) { if (!old) out.push(...doc, `${fn[1]}${fn[2]};`); doc = []; skip = depth(l); continue; }
    if (inClass && /^\s+\w+: /.test(l) && !/^\s+_/.test(l)) out.push(...doc, l);
    doc = []; skip = /\{/.test(l) ? Math.max(0, depth(l)) : 0;
  }
  return out.join('\n');
}

const list = (src, name) => JSON.parse(new RegExp(`export const ${name}: [^=]+ = (\\[[^;]*\\]);`).exec(src)[1]);
/** The units: constant, cost, movement, range, and what each does well against. */
function table(src) {
  const ids = [...src.matchAll(/^export const ([A-Z_]+): i32 = (\d+);/gm)].map((m) => [m[1], Number(m[2])]).sort((a, b) => a[1] - b[1]);
  const cost = list(src, 'UNIT_COST'), move = list(src, 'UNIT_MOVE'), min = list(src, 'UNIT_RANGE_MIN'), max = list(src, 'UNIT_RANGE_MAX'), dmg = list(src, 'UNIT_DAMAGE');
  const show = ['INFANTRY', 'MECH', 'RECON', 'TANK', 'MED_TANK', 'NEOTANK', 'ARTILLERY', 'ROCKET', 'ANTI_AIR', 'MISSILE', 'APC', 'B_COPTER', 'T_COPTER', 'FIGHTER', 'BOMBER'];
  const foes = ['INFANTRY', 'MECH', 'RECON', 'TANK', 'MED_TANK', 'ARTILLERY', 'ANTI_AIR', 'B_COPTER'], id = Object.fromEntries(ids);
  return [`type | cost | moves | range | damage in % at full HP to ${foes.join(', ')}`,
    ...show.map((n) => `${n} | ${cost[id[n]]} | ${move[id[n]]} | ${max[id[n]] ? `${min[id[n]]}-${max[id[n]]}` : 'none'} | ${foes.map((f) => dmg[id[n] * 25 + id[f]]).join(' ')}`),
    `Ships and rarer units also have constants: ${ids.map((x) => x[0]).filter((n) => !show.includes(n)).join(', ')}.`].join('\n');
}

export function prompt(lib, main, starter) {
  const pick = main.slice(main.indexOf('export function arena_pick'), main.indexOf('/** For the page'));
  return `You help me with one file, bot.ts: a bot for an Advance Wars-style game, written in AssemblyScript.

# How the bot runs
\`score(a)\` is called once for every legal action. The highest score above 0 is played, then everything is scored again. When nothing is above 0, the turn ends. So:
- A unit that could do something useful later must not be stopped early: score order decides the order of play. Each unit acts once a turn.
- An action scored 0 or less is never played. A unit that isn't given a move stays where it is.
- Every decision starts with a fresh copy of the program: global variables don't last from one decision to the next.
- A win is capturing the enemy's HQ or destroying every enemy unit. A game is a draw after day 30, and a draw isn't a win: the bot has to keep attacking.
- Capturing takes an Infantry or Mech at full HP two turns. Each building gives 1000 funds a turn. Units build at Bases, Airports and Ports.
- A decision has 2 billion instructions, plenty for loops over units, buildings and tiles. Don't loop over actions() inside score().
This is what calls it:
\`\`\`ts
${pick.trim()}
\`\`\`

# Changing a bot so that it wins more
Measured with this game's own bots and maps, over hundreds of games. Most changes that sound sensible lose games, so:
- Make one small change: a line or two. Don't rewrite the bot or add several ideas at once. That usually loses, and nobody can tell which idea did it.
- If I didn't ask about building, leave what it builds alone. Nearly every change there lost games: fewer Infantry, saving up for a Tank, putting a different unit first, or a few Artillery, Mechs or Recons first. Look at how it attacks and moves instead.
- Long lists of lost Infantry are normal, for the winner too. They aren't a reason to build fewer: Infantry capture, and income pays for everything else.
- Don't refuse attacks. Taking only attacks with a large gain, or with a gain larger than the risk, was the worst change of all. The side that attacks more often wins. Captures still come before attacks.
- Danger belongs in the score of a move, where it can help a lot: safer(a) in the example below, weighted so that it's worth about as much as a few tiles (safer(a) / 200 to safer(a) / 400 when a tile is worth 3).
- What helped when it was missing: between attacks with about the same gain, preferring the one made from a tile with more defense(a.x, a.y), and the one that leaves the unit safer. Keep these small next to the gain.
- What a number means: cost and value are funds (a Tank is 7000), baseDamage() is percent, and distances are tiles. In the example, gain, danger, safer and matchup are funds and damage is percent. Before you add two of them, work out a typical value of each.

# AssemblyScript isn't TypeScript
- Every number has a type. i32 is a whole number and f64 has decimals. i32 to f64 converts by itself; f64 to i32 needs a cast: \`<i32>x\`. i32 / i32 drops the decimals.
- Closures don't exist: a function inside another can't read the outer one's variables. Don't use filter, map, find, some, forEach or reduce with an arrow function that reads a local variable. Write a for loop.
- No union types (\`Unit | null\` is the only kind, and a null check is needed), no \`any\`, no optional chaining (?.), no ??, no destructuring, no spread, no for...of, no object literals, no template strings with numbers that aren't turned into text: use \`x.toString()\`.
- Every parameter and return value needs a type. Use === only like ==. \`let x: i32 = 0\`.
- min, max and abs are built in and both sides must have the same type. Math.min and the like work on f64.
- Math.random, Date, console and import aren't available.

# What bot.ts can use (global, don't import it)
\`\`\`ts
${declarations(lib)}
\`\`\`
unitAt() gives a unit with type -1, never null, when the tile is empty.

# Units
${table(lib)}
Infantry and Mechs capture. Indirect units (range from 2) can't move and attack in the same turn. Transports have no weapon.

# An example of a bot.ts
Its estimates (gain, damage, danger, safer, matchup, the distances) are its own functions, not the library's. A bot without them can copy them, and any of them can be changed.
\`\`\`ts
${starter.trim()}
\`\`\`
`;
}

if (import.meta.url === pathToFileURL(process.argv[1] ?? '').href) {
  const at = process.argv[2], f = (n) => readFileSync(`${at}/${n}`, 'utf8');
  process.stdout.write(prompt(f('battlelab.ts'), f('main.ts'), f('starter.ts')));
}
