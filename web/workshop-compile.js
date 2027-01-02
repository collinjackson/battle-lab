// A worker that compiles a bot: AssemblyScript's own compiler, in the page (docs/workshop.md). One
// message in, {id, code}; one out, {id, wasm, map, ms} or {id, errors: [{line, column, length, text}]}.
import asc from '/workshop/asc/asc.js';
import { makeCompiler } from './workshop-build.js';

const file = (f) => fetch(`/workshop/lib/${f}`).then((r) => { if (!r.ok) throw new Error(`${f}: ${r.status}`); return r.text(); });
const [main, lib] = await Promise.all([file('main.ts'), file('battlelab.ts')]);
const compile = makeCompiler(asc, main, lib);

onmessage = async ({ data: { id, code, debug } }) => {
  try { postMessage({ id, ...await compile(code, debug) }); } catch (e) { postMessage({ id, errors: [{ line: null, text: `The compiler stopped: ${e.message}` }] }); }
};
await compile('export function score(a: Action): f64 { return 0; }');   // the first compile is the slow one: done before anyone waits for it
postMessage({ ready: true });
