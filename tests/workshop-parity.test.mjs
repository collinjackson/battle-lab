// The workshop page plays as the arena does: the same moves, the same end and the same fuel for every
// decision, in the browser's referee (workshop/referee) and in libaw-arena's own (wasmtime).
//   ARENA=/path/to/libaw-arena (built: cargo build --release) node --test tests/workshop-parity.test.mjs
// BOTS=a.wasm,b.wasm adds modules. Node runs the page's own code (web/workshop-run.js).
import test from 'node:test';
import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { existsSync, mkdtempSync, readFileSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { OPPONENTS } from '../web/workshop-foes.js';
import { referee, loadBot, playGame, gameSetup } from '../web/workshop-run.js';

const ROOT = resolve(fileURLToPath(import.meta.url), '../..'), V = join(ROOT, 'vendor/workshop'), ARENA = process.env.ARENA;
const skip = !existsSync(join(V, 'referee.wasm')) ? 'run tools/vendor_workshop.sh' : !ARENA && 'set ARENA';
const dir = mkdtempSync(join(tmpdir(), 'parity-'));

/** A bot compiled as the page compiles it, from the AssemblyScript in vendor/. */
async function compiled(name, code) {
  const asc = (await import(join(V, 'asc/asc.js'))).default, files = { 'main.ts': readFileSync(join(V, 'lib/main.ts'), 'utf8'), 'bot.ts': code, 'lib/battlelab.ts': readFileSync(join(V, 'lib/battlelab.ts'), 'utf8') }, out = {};
  const { error, stderr } = await asc.main(['main.ts', '--lib', 'lib', '-o', 'bot.wasm', '-O', '--runtime', 'stub', '--use', 'abort=main/_abort'],
    { readFile: (n, d) => files[n] ?? files[`${d}/${n}`] ?? null, writeFile: (n, b) => { out[n] = b; }, listFiles: (d) => (d === 'lib' ? ['battlelab.ts'] : []) });
  assert.ok(!error, stderr.toString());
  const f = join(dir, `${name}.wasm`);
  writeFileSync(f, out['bot.wasm']);
  return f;
}

test('the same games as the arena, decision by decision', { skip }, async () => {
  const starter = readFileSync(join(V, 'lib/starter.ts'), 'utf8'), units = JSON.parse(readFileSync(join(ROOT, 'vendor/libaw/data/units.json')));
  const files = { ...Object.fromEntries(OPPONENTS.map((o) => [o.id, join(V, `bots/${o.id}.wasm`)])), starter: await compiled('starter', starter),
    // Crashes on day 4, runs out of fuel on day 6, and uses sorting, strings and bulk copies on the way.
    wild: await compiled('wild', `${starter.replace('score(a: Action): f64 {', `score(a: Action): f64 {
  if (day() == 4) return units()[999].x;
  if (day() == 6) { let n = 1; while (n != 0) n = n * 3; return n; }
  const s = new Array<i32>(50); for (let i = 0; i < 50; i++) s[i] = (i * 37) % 11;
  s.sort(); const t = s.slice(3).concat(s); if (a.index == 0) log(t.join(",") + a.unit.name.toUpperCase());`)}`) };
  for (const f of (process.env.BOTS ?? '').split(',').filter(Boolean)) files[f] = f;
  const ref = await referee(await WebAssembly.compile(readFileSync(join(V, 'referee.wasm')))), maps = ['skirmish', 'airfield', 'valley'].map((m) => readFileSync(join(V, `maps/${m}.json`), 'utf8'));
  const bots = {};
  for (const [n, f] of Object.entries(files)) bots[n] = await loadBot(ref, n, readFileSync(f));
  let games = 0, decisions = 0;
  for (const a of Object.keys(files)) for (const b of Object.keys(files)) {
    if (a === b) continue;
    const s = gameSetup(maps[games % 3], units, games % 20), m = join(dir, 'map.json'), out = join(dir, 'game.json');
    writeFileSync(m, s.map);
    const mine = playGame(ref, s.map, [bots[a], bots[b]], s.seed, { record: true }).record;
    execFileSync(join(ARENA, 'target/release/arena'), ['play', '--map', m, '--bot', `a=${files[a]}`, '--bot', `b=${files[b]}`, '--seed', String(s.seed), '--out', out], { stdio: 'pipe' });
    const theirs = JSON.parse(readFileSync(out));
    assert.equal(mine.moves.length, theirs.moves.length, `${a} v ${b}`);
    mine.moves.forEach((x, i) => {
      const y = theirs.moves[i], at = `${a} v ${b}, decision ${i}`;
      assert.deepEqual(x.action, y.action, at); assert.equal(x.seat, y.seat, at);
      assert.equal(x.note?.split(':')[0], y.note?.split(':')[0], at);
      if (!x.note) assert.equal(x.fuel, y.fuel, `${at}: fuel`);
    });
    assert.deepEqual(mine.result, theirs.result); assert.deepEqual(mine.strikes, theirs.strikes);
    assert.equal(mine.final_hash, theirs.final_hash);
    // And the arena accepts the page's own record.
    writeFileSync(out, JSON.stringify({ ...mine, bots: theirs.bots }));
    execFileSync(join(ARENA, 'target/release/arena'), ['verify', out], { stdio: 'pipe' });
    games++; decisions += mine.moves.length;
  }
  console.log(`${games} games, ${decisions} decisions: identical`);
});
