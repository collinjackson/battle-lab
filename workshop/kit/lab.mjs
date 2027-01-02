// Builds and tests bot.ts on your computer, with the compiler, the rules and the opponents of the page it came from.
//   node lab.mjs build                       bot.ts -> bot.wasm
//   node lab.mjs test [OPPONENT] [MAP]       20 games, as the page plays them
//   node lab.mjs play N [OPPONENT] [MAP]     what happened in game N
//   node lab.mjs list                        opponents and maps
//   node lab.mjs update                      fetch everything again
// Needs Node 22 or later, and nothing else. The first run downloads about 20 MB into .lab/. No command sends your code anywhere.
import { existsSync, mkdirSync, readFileSync, renameSync, rmSync, writeFileSync } from 'node:fs';
import { cpus } from 'node:os';
import { dirname, join } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { isMainThread, parentPort, Worker, workerData } from 'node:worker_threads';

const SITE = 'https://battlelab.tv', DEFAULT = ['greedy', 'skirmish'];   // the page fills these in
const HERE = dirname(fileURLToPath(import.meta.url)), LAB = join(HERE, '.lab');
const stop = (text) => { console.error(text); process.exit(1); };

/** A file of the page's, downloaded once. */
async function file(path) {
  const at = join(LAB, path);
  if (!existsSync(at)) {
    let r; try { r = await fetch(`${SITE}/${path}`); } catch { throw new Error(`${SITE} can’t be reached.`); }
    if (!r.ok) throw new Error(`${SITE}/${path}: ${r.status}`);
    mkdirSync(dirname(at), { recursive: true });
    writeFileSync(`${at}.${process.pid}`, Buffer.from(await r.arrayBuffer())); renameSync(`${at}.${process.pid}`, at);   // whole or not at all
  }
  return at;
}
const load = async (path) => import(pathToFileURL(await file(path)).href), text = async (path) => readFileSync(await file(path), 'utf8');

const foes = async () => { await file('workshop-bots.js'); return load('workshop-foes.js'); };   // the one imports the other

async function build() {
  if (!existsSync(join(LAB, 'package.json'))) { mkdirSync(LAB, { recursive: true }); writeFileSync(join(LAB, 'package.json'), '{ "type": "module" }\n'); }
  for (const f of ['assemblyscript', 'binaryen', 'long']) await file(`workshop/asc/${f}.js`);
  const { makeCompiler } = await load('workshop-build.js'), { default: asc } = await load('workshop/asc/asc.js');
  const code = readFileSync(join(HERE, 'bot.ts'), 'utf8').replace(/\r\n?/g, '\n');
  const r = await makeCompiler(asc, await text('workshop/lib/main.ts'), await text('workshop/lib/battlelab.ts'))(code);
  if (r.errors) stop(r.errors.map((e) => `bot.ts${e.line ? `:${e.line}:${e.column}` : ''}: ${e.text}`).join('\n'));
  writeFileSync(join(HERE, 'bot.wasm'), r.wasm);
  return r;
}

/** What a game needs: {run, ref, units, map, me, other, lines}. */
async function table({ wasm, map: lines, opponent, on }) {
  const run = await load('workshop-run.js'), { OPPONENTS } = await foes(), own = join(HERE, 'maps', `${on}.json`);
  const ref = await run.referee(await WebAssembly.compile(readFileSync(await file('workshop/referee.wasm'))));
  const o = OPPONENTS.find((x) => x.id === opponent), units = JSON.parse(await text('libaw/data/units.json'));
  const map = existsSync(own) ? readFileSync(own, 'utf8') : await text(`workshop/maps/${on}.json`);
  const other = await run.loadBot(ref, o.name, readFileSync(await file(`workshop/bots/${o.id}.wasm`)));
  return { run, ref, units, map, other, me: await run.loadBot(ref, 'Your bot', wasm), lines: run.readMap(lines) };
}
function game(t, n, story = false) {
  const s = t.run.gameSetup(t.map, t.units, n), g = t.run.playGame(t.ref, s.map, s.seat ? [t.other, t.me] : [t.me, t.other], s.seed, { watch: s.seat, story });
  const w = g.result?.winner, problems = g.strikes.filter((x) => x.seat === s.seat).map((x) => ({ day: x.day, ...t.run.explain(t.ref, x, t.lines) }));
  return { n, outcome: w == null ? 'draw' : String(w) === ['101', '102'][s.seat] ? 'win' : 'loss', day: g.result?.day, reason: g.result?.reason, seat: s.seat, extra: s.extra, problems, logs: g.logs, story: g.story };
}
const SAY = { win: 'won', loss: 'lost', draw: 'draw' };
const problemText = (p) => `  Day ${p.day}${p.line ? `, line ${p.line}` : ''}: ${p.text}`;

async function choose(opponent = DEFAULT[0], on = DEFAULT[1]) {
  const { OPPONENTS, MAPS } = await foes();
  if (!OPPONENTS.some((o) => o.id === opponent)) stop(`No opponent “${opponent}”. There are: ${OPPONENTS.map((o) => o.id).join(', ')}.`);
  if (!/^\w+$/.test(on) || !(MAPS.some((m) => m.id === on) || existsSync(join(HERE, 'maps', `${on}.json`)))) stop(`No map “${on}”. There are: ${MAPS.map((m) => m.id).join(', ')}, and the files in maps/.`);
  return { opponent, on };
}

async function test(opponent, on) {
  const pick = await choose(opponent, on), b = await build(), GAMES = 20, games = [];
  await table({ ...b, ...pick });   // everything is downloaded before the threads start
  const threads = Math.max(1, Math.min(4, cpus().length >> 1));
  await Promise.all(Array.from({ length: threads }, (_, from) => new Promise((ok, no) => {
    const w = new Worker(fileURLToPath(import.meta.url), { workerData: { ...pick, wasm: b.wasm, map: b.map, from, by: threads, GAMES } });
    w.on('message', (g) => games.push(g)); w.on('error', no); w.on('exit', ok);
  })));
  games.sort((a, c) => a.n - c.n);
  for (const g of games) {
    console.log(`Game ${String(g.n + 1).padStart(2)}  ${SAY[g.outcome]}  day ${g.day}  you move ${g.seat ? 'second' : 'first'}${g.extra.length ? `, each side also has ${g.extra.join(', ')}` : ''}`);
    for (const p of g.problems.slice(0, 2)) console.log(problemText(p));
  }
  const count = (o) => games.filter((g) => g.outcome === o).length;
  console.log(`Won ${count('win')} of ${GAMES} against ${pick.opponent} on ${pick.on}. Lost ${count('loss')}, drew ${count('draw')}.`);
}

async function play(n, opponent, on) {
  if (!/^([1-9]|1\d|20)$/.test(n ?? '')) stop('Which game? node lab.mjs play 1, up to 20.');
  const pick = await choose(opponent, on), t = await table({ ...await build(), ...pick }), g = game(t, n - 1, true), { testReport } = await load('workshop-report.js');
  console.log(testReport({ games: [g], opponent: t.other.name, map: pick.on, story: g }));
  for (const l of g.logs) console.log(`log, day ${l.day}: ${l.text}`);
}

if (!isMainThread) {
  const t = await table(workerData);
  for (let n = workerData.from; n < workerData.GAMES; n += workerData.by) parentPort.postMessage(game(t, n));
} else {
  const [what, ...args] = process.argv.slice(2);
  try {
    if (what === 'build') { const { wasm } = await build(); console.log(`bot.wasm: ${wasm.length} bytes`); }
    else if (what === 'test') await test(...args);
    else if (what === 'play') await play(...args);
    else if (what === 'list') { const { OPPONENTS, MAPS } = await foes(); console.log(`Opponents, by rating: ${OPPONENTS.map((o) => o.id).join(', ')}\nMaps: ${MAPS.map((m) => m.id).join(', ')}, and the files in maps/`); }
    else if (what === 'update') { rmSync(LAB, { recursive: true, force: true }); await build(); console.log('Up to date.'); }
    else stop('node lab.mjs build | test [OPPONENT] [MAP] | play N [OPPONENT] [MAP] | list | update');
  } catch (e) { stop(e.message); }
}
