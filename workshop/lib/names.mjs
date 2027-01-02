// Makes lib/names.json, what the page's editor completes and explains and what "What score() can use" lists, from
// battlelab.ts itself (with tables.mjs's output in front) and its comments:  node workshop/lib/names.mjs battlelab.ts LIBAW > names.json
// A name a bot can use must have a /** comment */; a leading _ keeps one out. A comment that starts with "Old." is for a name that only
// saved bots use: the page explains it where it's used, and doesn't list or complete it. "// Group: …" names the names after it.
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { pathToFileURL } from 'node:url';

/** What AssemblyScript itself has that a bot is likely to want. T is the kind of thing in the list. tests/workshop-names.test.mjs compiles each one. */
const LANGUAGE = {
  list: [['length', 'i32', null, 'How many there are.'], ['filter', 'T[]', '(u) => …', 'Only those the test is true for. The test can’t use your other variables.'], ['some', 'bool', '(u) => …', 'True if the test is true for any of them.'],
    ['every', 'bool', '(u) => …', 'True if the test is true for all of them.'], ['findIndex', 'i32', '(u) => …', 'The place of the first one the test is true for; -1 if there is none.'],
    ['sort', 'T[]', '(p, q) => …', 'Puts them in order: the test gives below 0 if p comes first.'], ['slice', 'T[]', 'from, to', 'A copy of a part, or of all of it.'],
    ['push', 'i32', 'item', 'Adds one at the end.'], ['pop', 'T', '', 'Takes the last one off.'], ['includes', 'bool', 'item', 'True if it’s in there.'], ['indexOf', 'i32', 'item', 'Its place in the list; -1 if it isn’t there.']],
  number: [['toString', 'string', '', 'The number as text, for log().']],
  string: [['length', 'i32', null, 'How many characters it has.']],
  Math: [['floor', 'f64', 'n', 'Rounds down.'], ['ceil', 'f64', 'n', 'Rounds up.'], ['round', 'f64', 'n', 'Rounds to the nearest whole number.'], ['sqrt', 'f64', 'n', 'The square root.'], ['pow', 'f64', 'n, power', 'n to a power.']],
  functions: [['min', 'i32', 'a, b', 'The smaller of two numbers.'], ['max', 'i32', 'a, b', 'The larger of two numbers.'], ['abs', 'i32', 'n', 'The number without its minus sign.']],
  types: [['i32', 'A whole number.'], ['f64', 'A number with decimals.'], ['bool', 'True or false.'], ['string', 'Text.'], ['void', 'Nothing: for a function that gives nothing back.']],
};
const old = (help) => (/^Old\. /.test(help) ? { old: true, help: `${help.slice(5)} An older name: it still works.` } : { help });
const named = ([name, type, args, help]) => ({ name, type, ...(args == null ? {} : { args }), help });

const tidy = (c) => c.replace(/^\s*\*\s?/gm, '').replace(/\s+/g, ' ').replace(/'/g, '’').trim();
export function names(source, units) {
  const out = { classes: {}, functions: [], units: [], ...Object.fromEntries(['list', 'number', 'string', 'Math'].map((k) => [k, LANGUAGE[k].map(named)])), builtins: LANGUAGE.functions.map(named), types: LANGUAGE.types.map(([name, help]) => ({ name, help })) };
  const full = /"([^"]+)"/g, called = [...(/UNIT_NAMES[^\n]*/.exec(source)?.[0] ?? '').matchAll(full)].map((m) => m[1]);
  const bare = (name, what) => { throw new Error(`${name} needs a /** comment */: ${what}`); };
  let group = null, cls = null, doc = null, open = null;
  for (const line of source.split('\n')) {
    if (open != null) { open += `\n${line}`; if (line.includes('*/')) { doc = tidy(open.slice(0, open.indexOf('*/'))); open = null; } continue; }
    let m;
    if ((m = /^\s*\/\/ Group: (.+)/.exec(line))) { group = m[1]; continue; }
    if ((m = /^\s*\/\*\*(.*)/.exec(line))) { if (m[1].includes('*/')) doc = tidy(m[1].slice(0, m[1].indexOf('*/'))); else open = m[1]; continue; }
    const help = doc; doc = null;
    if (cls) {
      if (line.startsWith('}')) { cls = null; group = null; continue; }
      if (!(m = /^ {2}(?:get (\w+)\(\): ([\w<>[\]| ]+?) \{|(\w+): ([\w<>[\]| ]+?) = )/.exec(line))) continue;
      const name = m[1] ?? m[3];
      if (!name.startsWith('_')) cls.members.push({ name, type: m[2] ?? m[4], ...old(help ?? bare(name, line)), ...(group ? { group } : {}) });
    } else if ((m = /^export class (\w+)/.exec(line))) { cls = out.classes[m[1]] = { help: help ?? bare(m[1], line), members: [] }; group = null; }
    else if ((m = /^export function (\w+)\((.*?)\): ([\w[\]]+)/.exec(line))) {
      if (!m[1].startsWith('_')) out.functions.push({ name: m[1], type: m[3], args: m[2].replace(/: \w+/g, ''), ...old(help ?? bare(m[1], line)), group: group ?? bare(m[1], 'no // Group: above it') });
    } else if ((m = /^export const (\w+): i32 = (\d+);/.exec(line))) {
      const u = units[called[m[2]]], [near, far] = u.range;
      out.units.push({ name: m[1], type: 'i32', help: `${called[m[2]]}: ${u.cost.toLocaleString('en-US')} funds, moves ${u.move}${far > 1 ? `, hits ${near} to ${far} tiles away` : ''}.` });
    } else if (/^export (?!const [A-Z_]+: StaticArray)/.test(line)) throw new Error(`names.mjs can't read this: ${line}`);
  }
  return out;
}

if (import.meta.url === pathToFileURL(process.argv[1] ?? '').href) {
  const [file, libaw] = process.argv.slice(2);
  console.log(JSON.stringify(names(readFileSync(file, 'utf8'), JSON.parse(readFileSync(join(libaw, 'data/units.json'), 'utf8')))));
}
