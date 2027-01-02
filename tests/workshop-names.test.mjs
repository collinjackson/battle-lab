// What the bot editor completes and explains (web/workshop-names.js), and that its names are battlelab.ts's own, all of them, each with
// a line of help (workshop/lib/names.mjs). The last two need vendor/workshop (tools/vendor_workshop.sh).
import test from 'node:test';
import assert from 'node:assert/strict';
import { existsSync, readFileSync } from 'node:fs';
import { join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { names } from '../workshop/lib/names.mjs';
import { makeNames, bare, oldNames } from '../web/workshop-names.js';
import { LESSONS } from '../web/workshop-lessons.js';

const ROOT = resolve(fileURLToPath(import.meta.url), '../..'), V = join(ROOT, 'vendor/workshop'), skip = !existsSync(join(V, 'editor/codemirror.js')) && 'run tools/vendor_workshop.sh';
const lib = readFileSync(join(ROOT, 'workshop/lib/battlelab.ts'), 'utf8');
// tables.mjs's part, made here from two units, so that this much runs without libaw.
const data = names(`export const INFANTRY: i32 = 0;\nexport const ROCKET: i32 = 1;\nexport const UNIT_NAMES: StaticArray<string> = ["Infantry", "Rocket"];\n${lib}`,
  { Infantry: { cost: 1000, move: 3, range: [1, 1] }, Rocket: { cost: 15000, move: 5, range: [3, 5] } });
const N = makeNames(data);
/** | is the cursor, the last one if there are more. */
const at = (s, asked) => N.complete(s.slice(0, s.lastIndexOf('|')) + s.slice(s.lastIndexOf('|') + 1), s.lastIndexOf('|'), asked)?.options.map((o) => o.label) ?? [];
const score = (body) => `export function score(a: Action): f64 {\n  ${body}\n}\n`;

test('every name a bot can use is there, with a short line of help', () => {
  const exported = [...lib.matchAll(/^export (?:function|class) (\w+)/gm)].map((m) => m[1]).filter((n) => !n.startsWith('_'));
  assert.deepEqual([...Object.keys(data.classes), ...data.functions.map((f) => f.name)].sort(), exported.sort());
  const A = /^export class Action \{([\s\S]*?)^\}/m.exec(lib)[1], fields = [...A.matchAll(/^ {2}(?:get )?(\w+)(?:\(\))?: /gm)].map((m) => m[1]);
  assert.deepEqual(data.classes.Action.members.map((m) => m.name), fields); assert.ok(fields.length > 25);
  for (const x of [...data.functions, ...Object.values(data.classes).flatMap((c) => c.members)]) assert.ok(x.help.length > 4 && x.help.length < 330 && /^[A-Z]/.test(x.help) && x.help.endsWith('.'), `${x.name}: ${x.help}`);
  assert.throws(() => names(lib.replace('/** How many units of this type you have. */\n', ''), {}), /count needs/);
  assert.equal(data.units[1].help, 'Rocket: 15,000 funds, moves 5, hits 3 to 5 tiles away.');
});

test('after a dot: what that thing has, and nothing when that isn’t clear', () => {
  const action = data.classes.Action.members.filter((m) => !m.old).map((m) => m.name), unit = data.classes.Unit.members.map((m) => m.name), list = data.list.map((m) => m.name);
  const cases = [['a.|', action], ['if (a.is|', action], ['a.unit.|', unit], ['a.target.h|', unit], ['const u = a.unit;\n  u.|', unit], ['const all = units();\n  all.|', list], ['const all = units(), n = all.length;\n  all[n - 1].|', unit],
    ['units()[0].|', unit], ['unitAt(a.x, distance(1, 2, 3, 4)).|', unit], ['return units().filter((v) => v.|', unit], ['units().filter((v) => v.isMine).sort((p, q) => q.|', unit], ['buildings()[0].|', data.classes.Building.members.map((m) => m.name)],
    ['let best: Unit | null = null;\n  best!.|', unit], ['(a.unit as Unit).|', unit], ['a.steps.|', ['toString']], ['const n = a.steps / 2;\n  n.|', ['toString']], ['a.unit.name.|', ['length']], ['log(`worth ${a.|', action], ['Math.|', data.Math.map((m) => m.name)],
    ['3.|', []], ['what.|', []], ['a.nothing.|', []], ['// a.|', []], ['log("a.|")', []], ['log(`a.|`)', []], ['units.|', []]];
  for (const [code, want] of cases) assert.deepEqual(at(score(code)), want, code);
  assert.deepEqual(at(`${score('return pick(a).|')}function pick(a: Action): Unit { return a.unit; }`), unit, 'its own function');
  assert.deepEqual(at('function f(u: Unit): i32 { return u.|'), unit);
  assert.deepEqual(at('function f(u: Unit): i32 { return 1; }\nfunction g(u: Building): i32 { return u.|'), data.classes.Building.members.map((m) => m.name), 'the nearest one');
});

test('a bare name: functions, units, its own variables; never for a new name, a number, a comment or text', () => {
  const all = at(score('const mine = 3;\n  return m|'));
  for (const n of ['canAttack', 'mine', 'a', 'score', 'INFANTRY', 'min', 'myFunds', 'Math']) assert.ok(all.includes(n), n);
  assert.ok(!at(`${score('const inner = 1;\n  return 0;')}function g(): i32 { i|`).includes('inner'), 'another function’s variable');
  assert.deepEqual(at(score('if (a.unit.type == |')), ['INFANTRY', 'ROCKET']); assert.deepEqual(at(score('return count(R|')), ['INFANTRY', 'ROCKET']);
  for (const no of ['const m|', 'let m|', 'return 40|', '// m|', 'log("m|', 'return |']) assert.deepEqual(at(score(no)), [], no);
  assert.ok(at(score('return |'), true).length > 20, 'asked for by a key');
  assert.deepEqual(at('function foo(m|'), []); assert.ok(at('function foo(m: U|').includes('Unit')); assert.ok(at(score('return a.isMove ? 1 : m|')).includes('myFunds'));
});

test('help for the name under the pointer', () => {
  const code = score('const u = a.unit, far = enemyDistance(a.x, a.y);\n  return u.type == ROCKET ? a.gain : far; // gain;'), on = (w, k = 0) => N.explain(code, code.indexOf(w) + k);
  assert.match(on('gain :').help, /funds/); assert.equal(on('gain :').sign, 'gain: i32'); assert.equal(on('enemyDist', 4).sign, 'enemyDistance(x, y): i32'); assert.match(on('ROCKET').help, /15,000/);
  assert.equal(on('u.type').sign, 'u: Unit'); assert.equal(on('far;').sign, 'far: i32'); assert.equal(on('// gain', 4), null); assert.equal(on('return'), null);
  assert.equal(bare('a"b"c').length, 5);
});

test('older names: not offered or listed, but explained where a bot has them, and told to an AI', () => {
  const old = [...data.classes.Action.members, ...data.functions].filter((x) => x.old).map((x) => x.name).sort();
  assert.deepEqual(old, ['captureDistance', 'counter', 'damage', 'danger', 'danger', 'enemyDistance', 'enemyHQDistance', 'gain', 'matchup', 'risk', 'safer']);
  for (const [w, n] of [['a.', 'gain'], ['', 'matchup'], ['', 'captureDistance']]) assert.ok(!at(score(`return ${w}${n.slice(0, 2)}|`)).includes(n), n);
  assert.match(N.explain(score('return a.gain;'), score('return a.gain;').indexOf('gain')).help, /older name: it still works/);
  assert.deepEqual(oldNames(data, score('return a.gain + matchup(a.unit); // a.safer')).map((t) => t.split(':')[0]), ['a.gain', 'matchup(u)']);
  for (const l of LESSONS) assert.deepEqual(oldNames(data, l.after), [], l.id);
});

test('the page’s names are made from the library it compiles with', { skip }, () => {
  const served = JSON.parse(readFileSync(join(V, 'lib/names.json'))), { units, ...rest } = served, { units: _, ...now } = data;
  assert.deepEqual(rest, now, 'run tools/vendor_workshop.sh again');
  assert.ok(readFileSync(join(V, 'lib/battlelab.ts'), 'utf8').endsWith(lib));
  assert.equal(units.length, 25); assert.match(units.find((u) => u.name === 'MED_TANK').help, /^Md\.Tank: 16,000 funds/);
});

test('the compiler takes every name that is offered, and the lessons use none that isn’t', { skip }, async () => {
  const d = JSON.parse(readFileSync(join(V, 'lib/names.json'))), one = { Unit: 'a.unit', Building: 'buildings()[0]', Action: 'a' }, use = [];
  const args = { type: 'TANK', u: 'a.unit', text: '"x"', item: 'a.unit', 'from': '0', to: '1', '(u) => …': '(u) => u.isMine', '(p, q) => …': '(p, q) => p.hp - q.hp' }, call = (s) => (!s ? '' : args[s] ?? s.split(', ').map((x) => args[x] ?? '1').join(', '));
  for (const [c, { members }] of Object.entries(d.classes)) for (const m of members) use.push(`{ const v: ${m.type} = ${one[c]}.${m.name}; }`);
  for (const f of [...d.functions, ...d.builtins]) use.push(f.type === 'void' ? `${f.name}(${call(f.args)});` : `{ const v: ${f.type} = ${f.name}(${call(f.args)}); }`);
  for (const m of d.list) use.push(`{ const l = units(); const v: ${m.type.replace('T', 'Unit')} = l.${m.name}${m.args == null ? '' : `(${call(m.args)})`}; }`);
  for (const m of d.Math) use.push(`{ const v: f64 = Math.${m.name}(${call(m.args)}); }`);
  for (const u of d.units) use.push(`n += ${u.name};`);
  for (const t of d.types.filter((t) => t.name !== 'void')) use.push(`{ let v: ${t.name}; }`);
  use.push('{ const v: string = a.gain.toString(); const n: i32 = v.length; }');
  const asc = (await import(join(V, 'asc/asc.js'))).default, f = (n) => readFileSync(join(V, 'lib', n), 'utf8'), errors = [];
  const files = { 'main.ts': f('main.ts'), 'lib/battlelab.ts': f('battlelab.ts'), 'bot.ts': `export function score(a: Action): f64 {\n  let n = 0;\n  ${use.join('\n  ')}\n  return n;\n}\n` };
  await asc.main(['main.ts', '--lib', 'lib', '-o', 'bot.wasm', '--runtime', 'stub', '--use', 'abort=main/_abort'], { readFile: (n, dir) => files[n] ?? files[`${dir}/${n}`] ?? null, writeFile() {}, listFiles: (dir) => (dir === 'lib' ? ['battlelab.ts'] : []),
    reportDiagnostic: (x) => { if (x.category === 'ERROR' || x.category === 3) errors.push(`${x.message} ${files['bot.ts'].slice(x.range?.start, x.range?.end)}`); } });
  assert.deepEqual(errors, []);
  const M = makeNames(d);
  for (const l of LESSONS) for (const m of bare(l.after).matchAll(/\b([a-z]\w*)\.(\w+)/g)) assert.ok(M.explain(l.after, m.index + m[0].length), `${l.id}: ${m[0]}`);
});
