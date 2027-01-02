// What the bot editor completes and explains: the names of workshop/lib/battlelab.ts with their comments (names.json,
// made by workshop/lib/names.mjs), plus the bot's own variables and functions. It reads the text with a few rules, not
// a type checker: TypeScript's underlines correct AssemblyScript and misses its errors (docs/workshop.md). When it can't
// tell what something is, it offers nothing. No DOM, so Node runs it in the tests.

/** The older names that a bot uses, for an AI that isn't told about them otherwise. */
export function oldNames(data, text) {
  const code = bare(text), own = (n) => new RegExp(`\\bfunction\\s+${n}\\b`).test(code);
  return [...data.classes.Action.members.filter((m) => m.old && new RegExp(`\\.\\s*${m.name}\\b`).test(code)).map((m) => `a.${m.name}: ${m.type}. ${m.help}`),
    ...data.functions.filter((f) => f.old && !own(f.name) && new RegExp(`(^|[^\\w$.])${f.name}\\s*\\(`).test(code)).map((f) => `${f.name}(${f.args}): ${f.type}. ${f.help}`)];
}

/** The code with comments and text blanked out, every other character in its place. What's in a template's ${ } stays. */
export function bare(code) {
  const out = code.split(''), templates = []; let depth = 0;
  const blank = (from, to) => { for (let k = from; k < to; k++) if (out[k] !== '\n') out[k] = '\u0001'; };
  const template = (i) => { let k = i; while (k < code.length && code[k] !== '`' && !(code[k] === '$' && code[k + 1] === '{')) k += code[k] === '\\' ? 2 : 1;
    blank(i, Math.min(k, code.length)); if (code[k] === '$') { blank(k, k + 2); templates.push(depth); return k + 2; } blank(k, Math.min(k + 1, code.length)); return k + 1; };
  for (let i = 0; i < code.length;) {
    const c = code[i], two = code.slice(i, i + 2); let end;
    if (two === '//') { end = code.indexOf('\n', i); if (end < 0) end = code.length; blank(i, end); i = end; }
    else if (two === '/*') { end = code.indexOf('*/', i + 2); end = end < 0 ? code.length : end + 2; blank(i, end); i = end; }
    else if (c === '"' || c === "'") { end = i + 1; while (end < code.length && code[end] !== c && code[end] !== '\n') end += code[end] === '\\' ? 2 : 1; end = Math.min(end + 1, code.length); blank(i, end); i = end; }
    else if (c === '`') { blank(i, i + 1); i = template(i + 1); }
    else if (c === '{') { depth++; i++; }
    else if (c === '}') { if (templates.at(-1) === depth) { templates.pop(); blank(i, i + 1); i = template(i + 1); } else { depth--; i++; } }
    else i++;
  }
  return out.join('');
}

const KEYWORDS = ['if', 'else', 'for', 'while', 'return', 'const', 'let', 'function', 'true', 'false', 'null', 'new', 'break', 'continue', 'switch', 'case', 'default', 'class', 'export', 'this', 'as', 'do'];
const NUMBERS = new Set(['i32', 'f64', 'u8', 'u32', 'i64', 'u64', 'f32', 'i8', 'i16', 'u16', 'usize', 'isize']);
const OPEN = { ')': '(', ']': '[', '}': '{' };

export function makeNames(data) {
  const globals = new Map([...data.functions, ...data.builtins, ...data.units].map((x) => [x.name, x]));
  const types = new Map([...Object.entries(data.classes).map(([name, c]) => [name, { name, help: c.help }]), ...data.types.map((t) => [t.name, t])]);
  const isList = (t) => /\[\]$/.test(t) || /^(Static)?Array</.test(t), item = (t) => (t.endsWith('[]') ? t.slice(0, -2) : /<(.+)>$/.exec(t)?.[1]);
  /** The members of a type, for what comes after a dot. */
  function members(type) {
    if (!type) return [];
    if (isList(type)) return data.list.map((m) => ({ ...m, type: m.type.replace('T', item(type)) }));
    return data.classes[type]?.members ?? (type === 'string' ? data.string : type === 'Math' ? data.Math : NUMBERS.has(type) ? data.number : []);
  }
  const clean = (t) => t?.replace(/\s*\|\s*null\b/, '').trim();

  function opening(code, at) {   // the bracket that the one at `at` closes
    let n = 0;
    for (let i = at; i >= 0; i--) { if (')]}'.includes(code[i])) n++; else if ('([{'.includes(code[i]) && !--n) return code[i] === OPEN[code[at]] ? i : -1; }
    return -1;
  }
  function ending(code, from) {   // where the expression that starts at `from` ends
    let n = 0, i = from;
    for (; i < code.length; i++) { const c = code[i]; if ('([{'.includes(c)) n++; else if (')]}'.includes(c)) { if (!n--) break; } else if (!n && (c === ',' || c === ';' || (c === '\n' && /\S/.test(code.slice(from, i))))) break; }
    return i;
  }
  /** What the expression that ends just before `end` is; null if that isn't clear. */
  function typeAt(code, end, deep = 0) {
    while (end > 0 && /[\s!]/.test(code[end - 1])) end--;
    if (!end || deep > 12) return null;
    const c = code[end - 1];
    if (c === ']') { const o = opening(code, end - 1), t = o > 0 && typeAt(code, o, deep + 1); return t && isList(t) ? item(t) : null; }
    if (c === ')') {
      const o = opening(code, end - 1);
      if (o < 0) return null;
      const callee = /([\w$]+)\s*$/.exec(code.slice(0, o));
      if (callee && !KEYWORDS.includes(callee[1])) return nameAt(code, callee.index, callee[1], true, deep + 1);
      const as = /\bas\s+([\w$[\]]+)\s*$/.exec(code.slice(o + 1, end - 1));
      return as ? as[1] : typeAt(code, end - 1, deep + 1);
    }
    const w = /[\w$]+$/.exec(code.slice(0, end));
    if (!w) return null;
    if (/^\d/.test(w[0])) return /\.\s*$/.test(code.slice(0, w.index)) ? 'f64' : 'i32';
    return nameAt(code, w.index, w[0], false, deep + 1);
  }
  function nameAt(code, at, name, called, deep) {
    const before = code.slice(0, at);
    if (/\.\s*$/.test(before)) { const m = members(typeAt(code, before.trimEnd().length - 1, deep)).find((x) => x.name === name); return m && !!called === (m.args != null) ? clean(m.type) : null; }
    if (/\bnew\s+$/.test(before)) return name;
    if (name === 'true' || name === 'false') return 'bool';
    if (called) { const own = new RegExp(`\\bfunction\\s+${name}\\s*\\([^)]*\\)\\s*:\\s*([\\w$[\\]| ]+)`).exec(code); return clean(own?.[1]) ?? globals.get(name)?.type ?? (NUMBERS.has(name) ? name : null); }
    return declared(code, at, name, deep)?.type ?? (name === 'Math' ? 'Math' : globals.get(name)?.args == null ? globals.get(name)?.type ?? null : null);
  }
  /** The nearest declaration of a variable before `at`: {type}, with null when it has none that's clear. */
  function declared(code, at, name, deep = 0) {
    const n = name.replace(/\$/g, '\\$&'), before = code.slice(0, at); let best = null;
    const take = (m, type) => { if (!best || m.index > best.at) best = { at: m.index, type }; };
    for (const m of before.matchAll(new RegExp(`(?:\\b(?:let|const)\\s+|,\\s*)${n}\\s*(?::\\s*([\\w$[\\]<>| ]+?))?\\s*=(?![=>])`, 'g')))
      take(m, () => clean(m[1]) ?? typeAt(code, ending(code, m.index + m[0].length), deep + 1));
    for (const m of before.matchAll(new RegExp(`[(,]\\s*${n}\\s*:\\s*([\\w$[\\]<>]+(?:\\s*\\|\\s*null)?)`, 'g'))) take(m, () => clean(m[1]));
    for (const m of code.matchAll(new RegExp(`(?:\\.\\s*(\\w+)\\s*\\(\\s*)(?:\\(\\s*(?:\\w+\\s*,\\s*)?${n}\\b[^():]*\\)|${n})\\s*=>`, 'g')))   // units().filter((u) => …
      if (m.index < at) take(m, () => { const t = typeAt(code, m.index, deep + 1); return t && isList(t) ? item(t) : null; });
    return best && { type: best.type() };
  }
  /** The bot's own names that can be used at `at`. */
  function own(code, at) {
    const found = new Map(), before = code.slice(0, at);
    for (const m of code.matchAll(/\bfunction\s+([\w$]+)\s*\(([^)]*)\)\s*(?::\s*([\w$[\]| ]+))?/g))
      found.set(m[1], { name: m[1], type: clean(m[3]) ?? '', args: m[2].replace(/\s*:\s*[^,]+/g, ''), help: '' });
    const body = before.lastIndexOf('\nfunction ') > before.lastIndexOf('\nexport function ') ? before.lastIndexOf('\nfunction ') : before.lastIndexOf('\nexport function ');
    for (const [from, part] of [[0, body < 0 ? '' : before.slice(0, body + 1)], [Math.max(0, body), before.slice(Math.max(0, body))]]) {
      const top = from === 0 && body >= 0;   // outside this function, only what's declared at the start of a line
      for (const m of part.matchAll(top ? /^(?:let|const)\s+([\w$]+)/gm : /\b(?:let|const)\s+([\w$]+)|[(,]\s*([\w$]+)\s*(?::(?!:)|=(?!=))|[(,]\s*([\w$]+)\s*(?=[,)][^;{]*=>)/g)) {
        const name = m[1] ?? m[2] ?? m[3];
        if (name && !/^\d/.test(name) && !KEYWORDS.includes(name)) found.set(name, { name, type: declared(code, at, name)?.type ?? '', help: '' });
      }
    }
    return [...found.values()];
  }

  const kind = (x) => (x.args != null ? 'function' : 'variable'), sign = (x) => `${x.args != null ? `(${x.args})` : ''}${x.type ? `${x.args != null ? ' ' : ''}${x.type}` : ''}`;
  const option = (x, type = kind(x), boost = 0) => ({ label: x.name, type, detail: sign(x), info: x.help || null, args: x.args, boost });
  /** What can come at `at`: {from, options}, or null for nothing. `asked`: by a key, not by typing. */
  function complete(text, at, asked = false) {
    const code = bare(text), before = code.slice(0, at);
    if (code[at - 1] === '\u0001' || /[\w$]/.test(text[at] ?? '') && !asked) return null;
    const word = /[\w$]*$/.exec(before)[0], from = at - word.length, lead = before.slice(0, from);
    if (/^\d/.test(word)) return null;
    if (/\.\s*$/.test(lead)) {
      if (/(^|[^\w$.])\d+\.$/.test(lead)) return null;
      const list = members(typeAt(code, lead.trimEnd().length - 1)).filter((m) => !m.old), last = list.length;
      return last ? { from, options: list.map((m, i) => option(m, m.args != null ? 'method' : 'property', last - i)) } : null;
    }
    if (/\b(?:let|const|function|class)\s+$/.test(lead) || /\bfunction\s+[\w$]+\s*\((?:[^)]*,)?\s*$/.test(lead)) return null;   // a new name
    if (/\.type\s*[!=]=\s*$|\bcount\(\s*$/.test(lead)) return { from, options: data.units.map((u) => option(u, 'constant')) };
    if (!asked && !word) return null;
    const mine = own(code, from), has = new Set(mine.map((x) => x.name));
    const typing = /:\s*$/.test(lead) && !/\?[^;{]*:\s*$/.test(lead.slice(lead.lastIndexOf('\n') + 1));
    if (typing) return { from, options: [...types.values()].map((t) => option(t, 'type')) };
    return { from, options: [...mine.map((x) => option(x, kind(x), 3)), ...[...data.functions, ...data.builtins].filter((x) => !has.has(x.name) && !x.old).map((x) => option(x, 'function', 2)),
      ...data.units.filter((x) => !has.has(x.name)).map((x) => option(x, 'constant')), { label: 'Math', type: 'variable', detail: '', info: 'Rounding and the like.', boost: 0 },
      ...[...types.values()].map((t) => option(t, 'type')), ...KEYWORDS.map((k) => ({ label: k, type: 'keyword', detail: '', info: null, boost: 1 }))] };
  }
  /** What the name at `at` is: {from, to, name, sign, help}, or null. */
  function explain(text, at) {
    const code = bare(text), left = /[\w$]*$/.exec(code.slice(0, at))[0], right = /^[\w$]*/.exec(code.slice(at))[0], name = left + right, from = at - left.length, to = at + right.length;
    if (!name || /^\d/.test(name) || KEYWORDS.includes(name)) return null;
    const say = (x, help = x.help) => ({ from, to, name, sign: x.args != null ? `${name}(${x.args})${x.type ? `: ${x.type}` : ''}` : x.type ? `${name}: ${x.type}` : name, help });
    const lead = code.slice(0, from);
    if (/\.\s*$/.test(lead)) { const m = members(typeAt(code, lead.trimEnd().length - 1)).find((x) => x.name === name); return m ? say(m) : null; }
    const mine = own(code, to).find((x) => x.name === name);
    if (mine) return mine.type ? say(mine, mine.args != null ? '' : types.get(mine.type)?.help ?? '') : null;
    const g = globals.get(name);
    if (g) return data.units.includes(g) ? { from, to, name, sign: name, help: g.help } : say(g);
    return types.has(name) ? say(types.get(name)) : null;
  }
  return { complete, explain, data };
}
