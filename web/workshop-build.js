// How a bot is compiled: in the editor's page (workshop-compile.js), and in the folder for a coding agent (workshop/kit/lab.mjs).
const dec = new TextDecoder();

const kind = (t) => ({ f64: 'a number with decimals (f64)', i32: 'a whole number (i32)', bool: 'true or false (bool)', void: 'nothing (void)' })[t] ?? t.split('/').pop();
const SAY = [
  [/has no exported member 'score'/, () => 'The bot needs this function: export function score(a: Action): f64'],
  [/^Not implemented: Closures/, () => 'A function inside another can’t use the outer one’s variables. Write it as a function of its own, and pass it what it needs.'],
  [/^Conversion from type '(.+)' to '(.+)' requires an explicit cast/, (m) => `This is ${kind(m[1])}, and ${kind(m[2])} is needed. Convert it: <${m[2].split('/').pop()}>(…)`],
  [/^Type '(.+)' is not assignable to type '(.+)'/, (m) => `This is ${kind(m[1])}, and ${kind(m[2])} is needed.`],
];
const friendly = (t) => { for (const [re, f] of SAY) { const m = re.exec(t); if (m) return f(m); } return t.replace(/'[^' ]*\/([\w#.]+)'/g, "'$1'"); };

/** The module without the name of its source map, which the browser's developer tools would try to load. It's the last section, so nothing else moves. */
function unmapped(wasm) {
  const size = (i) => { let n = 0, k = 0, b; do { b = wasm[i++]; n |= (b & 127) << k; k += 7; } while (b & 128); return [n, i]; };
  for (let at = 8; at < wasm.length;) {
    const [n, body] = size(at + 1), end = body + n;
    if (wasm[at] === 0 && end === wasm.length) { const [len, name] = size(body); if (dec.decode(wasm.subarray(name, name + len)) === 'sourceMappingURL') return wasm.slice(0, at); }
    at = end;
  }
  return wasm;
}

/** compile(code, debug) -> {wasm, map, ms} or {errors: [{line, column, length, text}]}. asc: AssemblyScript's compiler; main, lib: main.ts and battlelab.ts. */
export function makeCompiler(asc, main, lib) {
  /** debug: unoptimized, so that every function is still there to name the line of a crash. */
  async function compile(code, debug = false) {
    const files = { 'main.ts': main, 'bot.ts': code, 'lib/battlelab.ts': lib }, out = {}, errors = [];
    const t = performance.now();
    const { error, stderr } = await asc.main(
      ['main.ts', '--lib', 'lib', '-o', 'bot.wasm', ...(debug ? [] : ['-O']), '--runtime', 'stub', '--use', 'abort=main/_abort', '--sourceMap'],
      { readFile: (n, d) => files[n] ?? files[`${d}/${n}`] ?? null, writeFile: (n, data) => { out[n] = data; }, listFiles: (d) => (d === 'lib' ? ['battlelab.ts'] : []),
        reportDiagnostic: (d) => {
          if (d.category !== 'ERROR' && d.category !== 3) return;
          const mine = d.range?.source?.normalizedPath === 'bot.ts';
          const before = mine ? code.slice(0, d.range.start) : '';
          errors.push({ line: mine ? before.split('\n').length : null, ...(mine ? { column: d.range.start - before.lastIndexOf('\n'), length: d.range.end - d.range.start } : {}), text: friendly(d.message) });
        } });
    if (!error && out['bot.wasm']) {
      const wasm = unmapped(out['bot.wasm']), bad = WebAssembly.Module.imports(new WebAssembly.Module(wasm)).filter((i) => i.module !== 'libaw' || i.name !== 'ask');
      if (!bad.length) return { wasm, map: typeof out['bot.wasm.map'] === 'string' ? out['bot.wasm.map'] : dec.decode(out['bot.wasm.map']), ms: performance.now() - t };
      for (const i of bad) errors.push({ line: null, text: i.name === 'seed' ? 'Math.random isn’t available: a bot has to choose the same way in the same position.'
        : i.name.startsWith('console') ? 'console isn’t available. Use log("…").' : /Date/.test(i.name) ? 'The time isn’t available to a bot.' : `${i.module}.${i.name} isn’t available to a bot.` });
    }
    // The same mistake can be reported once for each time the code is used.
    const none = errors.find((e) => e.text.startsWith('The bot needs this')), seen = new Set(), list = (none ? [none, ...errors.filter((e) => e.line)] : errors).filter((e) => { const k = `${e.line} ${e.text}`; return !seen.has(k) && seen.add(k); });
    return { errors: list.length ? list : [{ line: null, text: error?.message || stderr.toString().trim() || 'It didn’t compile.' }] };
  }
  return compile;
}
