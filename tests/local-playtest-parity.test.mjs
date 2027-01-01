// A playtest in the browser plays the same games as the servers' runner, and makes the same report (docs/local-playtest.md).
// The sets come from that runner and aren't in this repo: LOCAL_PLAYTEST_CASES=FOLDER node --test tests/local-playtest-parity.test.mjs
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { existsSync, readdirSync, readFileSync } from 'node:fs';
import { referee, loadBot } from '../web/workshop-run.js';
import { FUEL, playGame } from '../web/local-playtest-game.js';
import { gameStats, report, tablesOf } from '../web/local-playtest-report.js';

const dir = process.env.LOCAL_PLAYTEST_CASES, built = new URL('../vendor/workshop/', import.meta.url), data = new URL('../vendor/libaw/data/', import.meta.url);
const plain = (v) => JSON.parse(JSON.stringify(v));
// Without what the runner writes for its live view: its own game number, who runs each seat, and that it's live.
const turnsOf = (doc) => doc.turns.map(({ exhibition, turn, game, live, ...t }) => t);

const skip = !dir || !existsSync(new URL('referee.wasm', built)) ? 'needs LOCAL_PLAYTEST_CASES and tools/vendor_workshop.sh' : false;
if (skip) test('the same games as the servers', { skip }, () => {});
else {
  const module = new WebAssembly.Module(readFileSync(new URL('referee.wasm', built)));
  const json = (n) => JSON.parse(readFileSync(new URL(n, data))), tables = tablesOf(json('terrain.json'), json('units.json'));
  let moves = 0;
  for (const f of readdirSync(dir).filter((x) => x.endsWith('.json'))) test(f, async () => {
    const c = JSON.parse(readFileSync(`${dir}/${f}`)), ref = await referee(module);
    const bots = await Promise.all(c.lineup.map((b) => loadBot(ref, b.label, readFileSync(new URL(`bots/${b.id}.wasm`, built)), FUEL))), slots = [];
    for (const g of c.games) {
      const t = performance.now(), doc = playGame(ref, { n: g.n, map: c.map, mapName: c.mapName, cos: c.cos, teams: c.teams ?? ['1', '2'], labels: c.lineup.map((b) => b.label), seed: g.seed, ...c.rules }, bots), ms = performance.now() - t;
      const mine = turnsOf(doc), theirs = turnsOf(g.doc);
      for (let i = 0; i < Math.max(mine.length, theirs.length); i++) assert.deepEqual(mine[i], theirs[i], `game ${g.n + 1}, turn ${i + 1}`);
      assert.deepEqual(plain(doc.meta.bot_fault ?? null), g.doc.meta.bot_fault ?? null);
      assert.deepEqual(doc.meta.players, g.doc.meta.players);
      const stats = doc.meta.bot_fault ? null : plain(gameStats(doc, tables, c.teams));
      assert.deepEqual(stats, g.stats && (({ v, ...s }) => s)(g.stats));   // v: the relay’s version of its stored numbers
      slots.push({ n: g.n, state: stats ? 'done' : 'fault', stats });
      const steps = mine.reduce((n, x) => n + x.steps.length, 0);
      moves += steps;
      console.log(`${f} game ${g.n + 1}: ${mine.length} turns, ${steps} steps, ${Math.round(ms)} ms here, ${Math.round(g.secs * 1000)} ms there, ${Math.round(ref.w.memory.buffer.byteLength / 1e6)} MB referee`);
    }
    assert.deepEqual(plain(report({ slots, lineup: c.lineup, teams: c.teams }, tables)), c.report);
  });
  test('all', () => console.log(`${moves} steps, all the same`));
}
