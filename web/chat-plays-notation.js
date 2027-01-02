// What people type to play ("Chat plays", docs/chat-plays.md), read against the actions that are legal now. No DOM.
//   c4 e5          move          c4 e5 x f5   move and attack      c4 x f5   attack (from the nearest tile)
//   c4 cap         capture       c4 e5 cap    move and capture     b2 tank   build
//   end            end turn      power, super                      c4 e5, b2 tank   one after the other
// An action here: {i (its place in the legal list), kind: 'end' | 'move' | 'build' | 'power', then, unit (a unit's name), from, to, target ('c4'), len, damage}.

export const THEN = ['wait', 'attack', 'capture', 'load', 'join', 'supply', 'repair', 'unload', 'seam', 'hide', 'unhide', 'launch', 'delete'];
const SAY = { wait: 'wait', attack: 'x', seam: 'x', capture: 'cap', load: 'load', join: 'join', supply: 'supply', repair: 'repair', unload: 'drop', hide: 'hide', unhide: 'unhide', launch: 'launch', delete: 'delete' };
const word = (kind) => kind.toLowerCase().replace(/[^a-z]/g, '');
export const tile = (x, y) => `${String.fromCharCode(97 + x)}${y + 1}`;
export const spot = (t) => [t.charCodeAt(0) - 97, Number(t.slice(1)) - 1];

/** An action's own text. Typing it means this action and no other. */
export function keyOf(a) {
  if (a.kind === 'end') return 'end';
  if (a.kind === 'power') return a.super ? 'super' : 'power';
  if (a.kind === 'build') return `${a.from} ${word(a.unit)}`;
  return [a.from, ...(a.to !== a.from ? [a.to] : []), ...(a.then === 'wait' && a.to !== a.from ? [] : [SAY[a.then]]), ...(a.target ? [a.target] : [])].join(' ');
}

const VERBS = { attack: 'x × * attack attacks atk att hit hits fire shoot shoots kill kills vs at', capture: 'cap capture captures capt take takes', wait: 'wait stay stop', load: 'load board', join: 'join merge combine',
  supply: 'supply resupply refuel', repair: 'repair heal', unload: 'drop unload', hide: 'hide dive submerge', unhide: 'unhide surface appear', launch: 'launch silo', build: 'build buy make' };
const VERB = new Map(Object.entries(VERBS).flatMap(([v, words]) => words.split(' ').map((w) => [w, v])));
// What units are called, beside their own names.
const UNITS = { infantry: 'infantry inf infantryman soldier foot', mech: 'mech mechs bazooka', tank: 'tank lighttank lttank', mdtank: 'mdtank medtank mediumtank md medium', megatank: 'megatank mega', neotank: 'neotank neo',
  recon: 'recon reco', antiair: 'antiair aa', artillery: 'artillery arty art arti', rocket: 'rocket rockets', missile: 'missile missiles', apc: 'apc', bcopter: 'bcopter bcop copter battlecopter heli', tcopter: 'tcopter tcop transport',
  fighter: 'fighter jet', bomber: 'bomber', stealth: 'stealth', blackbomb: 'blackbomb', blackboat: 'blackboat', lander: 'lander', cruiser: 'cruiser', sub: 'sub submarine', battleship: 'battleship bship', carrier: 'carrier', piperunner: 'piperunner pipe' };
const UNIT = new Map(Object.entries(UNITS).flatMap(([u, words]) => words.split(' ').map((w) => [w, u])));
const PAIRS = /\b(anti|md|med|medium|mega|neo|light|lt|b|t|battle|black|pipe)[\s.-]+(air|tank|copter|cop|bomb|boat|runner)\b/g;
const WHOLE = { end: 'end', 'end turn': 'end', endturn: 'end', pass: 'end', 'end the turn': 'end', finish: 'finish', 'finish turn': 'finish', 'finish it': 'finish', 'finish the turn': 'finish',
  power: 'power', cop: 'power', 'co power': 'power', 'use power': 'power', super: 'super', scop: 'super', 'super power': 'super', 'super co power': 'super' };
const SMALL = new Set('to and then with on from the a pls please go move'.split(' '));

/** A chat line in lower case, without the invisible characters that chat programs add to send the same line twice. */
export const plain = (text) => String(text ?? '').slice(0, 200).replace(/[\p{Cf}\p{Cc}\p{Mn}\u{E0000}-\u{E0FFF}]/gu, ' ').trim().toLowerCase().replace(/^!\s*/, '').replace(/\s+/g, ' ');

/** One action's text as what it says, or null when it isn't about the game: {whole: 'end' | 'finish' | 'power' | 'super'} or {tiles: ['c4'], verb, unit}. */
export function intentOf(text) {
  let t = plain(text).replace(/^(?:vote|play|move|go) (?=\S)/, '');
  const name = t.replace(/[.!?]+$/, ''), whole = Object.hasOwn(WHOLE, name) && WHOLE[name];
  if (whole) return { whole };
  if (/\b(?:not|no|don'?t|never|why|who|how)\b/.test(t)) return null;
  t = t.replace(PAIRS, '$1$2').replace(/[^a-z0-9×*]+/g, ' ');
  const tiles = [];
  // A tile is a letter and a number, "c4" or "c 4". Tiles may run together ("c4e5", "c4xf5"); a word's last letter isn't one ("tank 2").
  t = t.replace(/(?<![a-z])(x?)([a-z]) ?0?([1-9]\d?)(?!\d)/g, (_, x, c, n) => { tiles.push(c + n); return ` ${x} `; });
  let verb = null, unit = null, other = 0;
  for (const w of t.split(' ').filter(Boolean)) {
    if (VERB.has(w)) verb ??= VERB.get(w); else if (UNIT.has(w)) unit ??= UNIT.get(w); else if (!SMALL.has(w)) other++;
  }
  return !tiles.length || tiles.length > 3 || other > 2 ? null : { tiles, verb, unit };
}

const nearest = (list) => list.reduce((a, b) => (!a || (b.to === b.from) > (a.to === a.from) || ((b.to === b.from) === (a.to === a.from) && b.len < a.len) ? b : a), null);
const AIMED = ['attack', 'seam', 'repair', 'unload', 'launch'];
/** The legal action that an intent means, or null. */
export function match(intent, actions) {
  if (!intent) return null;
  if (intent.whole) return actions.find((a) => ['end', 'power'].includes(a.kind) && keyOf(a) === intent.whole) ?? null;
  const { tiles: [p, q, r], verb, unit } = intent, moves = actions.filter((a) => a.kind === 'move' && a.from === p);
  if (!q && unit && (!verb || verb === 'build')) return actions.find((a) => a.kind === 'build' && a.from === p && word(a.unit) === unit) ?? null;
  const does = (a) => a.then === verb || (verb === 'attack' && a.then === 'seam');
  if (r) return nearest(moves.filter((a) => a.to === q && a.target === r && (verb ? does(a) : AIMED.includes(a.then))));
  if (q && !verb) {
    return moves.find((a) => a.to === q && a.then === 'wait') ?? moves.find((a) => a.to === q && ['load', 'join'].includes(a.then)) ?? nearest(moves.filter((a) => a.target === q && ['attack', 'seam'].includes(a.then)));
  }
  if (q) return nearest(moves.filter((a) => a.to === q && does(a) && !a.target)) ?? nearest(moves.filter((a) => a.target === q && does(a)));
  if (!verb) return null;
  const here = nearest(moves.filter((a) => a.to === p && does(a) && !a.target));
  if (here) return here;
  // "x f5", "e5 cap": the tile is the target, when only one unit can do it.
  const aimed = actions.filter((a) => a.kind === 'move' && does(a) && (verb === 'attack' ? a.target === p : verb === 'capture' && a.to === p));
  return new Set(aimed.map((a) => a.from)).size === 1 ? nearest(aimed) : null;
}

const caps = (t) => t.toUpperCase();
/** Why an intent isn't a legal action. units: {tile: {kind, mine, moved}}. */
export function whyNot(intent, units) {
  if (intent.whole) return ['finish', 'end'].includes(intent.whole) ? 'Not now' : 'The CO Power isn’t charged';
  const { tiles: [p, q, r], verb, unit } = intent, u = units[p];
  if (!q && unit && (!verb || verb === 'build')) return `Can’t build that on ${caps(p)}`;
  if (!u) return `No unit on ${caps(p)}`;
  if (!u.mine) return `${caps(p)} is an enemy ${u.kind}`;
  if (u.moved) return `${u.kind} ${caps(p)} has already moved`;
  const act = verb === 'unload' ? 'drop' : verb;
  if (!q) return verb ? `${u.kind} ${caps(p)} can’t ${act} there` : `${u.kind} ${caps(p)}: where to?`;
  if (r || verb === 'attack' || (units[q] && !units[q].mine)) return `${u.kind} ${caps(p)} can’t attack ${caps(r ?? q)}${r ? ` from ${caps(q)}` : ''}`;
  return verb ? `${u.kind} ${caps(p)} can’t ${act} at ${caps(q)}` : `${u.kind} ${caps(p)} can’t move to ${caps(q)}`;
}

/** An action in words: 'Tank C4 → E5, attacks Infantry F5 (55–64%)'. */
export function say(a, units = {}) {
  if (a.kind === 'end') return 'End turn';
  if (a.kind === 'power') return a.super ? 'Super CO Power' : 'CO Power';
  if (a.kind === 'build') return `Build ${a.unit} on ${caps(a.from)}`;
  const go = `${a.unit} ${caps(a.from)}${a.to !== a.from ? ` → ${caps(a.to)}` : ''}`, on = a.target && caps(a.target), foe = units[a.target]?.kind;
  return go + { wait: a.to === a.from ? ' waits' : '', attack: `, attacks ${foe ? `${foe} ` : ''}${on}${a.damage ? ` (${a.damage[0] === a.damage[1] ? '' : `${a.damage[0]}–`}${a.damage[1]}%)` : ''}`, seam: `, attacks the Pipe Seam ${on}`,
    capture: ', captures', load: ', loads', join: ', joins', supply: ', supplies', repair: `, repairs ${on}`, unload: `, drops at ${on}`, hide: ', hides', unhide: ', appears', launch: `, launches at ${on}`, delete: ', deletes itself' }[a.then];
}
