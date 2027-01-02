// Plays whole games of "Chat plays" (docs/chat-plays.md) with simulated people and a clock of its own, to see how long a game takes and who wins.
//   node tools/chat_plays_sim.mjs '{"people": 5, "games": 4, "map": "airfield", "lead": "commanderwars-counterpoint", "clock": {"window": 30}}'
// people: 0 for nobody. A person sees the board `delay` seconds late, answers a vote with chance `joins` after a pause (a median of `think` seconds) unless their
// last line still stands, and writes a letter of the list, or one to three actions: a bot's next ones (`skill` of the time), or any attack, capture, build or move.
import { readFileSync } from 'node:fs';
import { join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { referee, loadBot } from '../web/workshop-run.js';
import { ChatGame, browserBot, nextOf, mapInfo } from '../web/chat-plays-core.js';
import { Table } from '../web/chat-plays-table.js';
import { keyOf } from '../web/chat-plays-notation.js';

const V = resolve(fileURLToPath(import.meta.url), '../../vendor'), json = (f) => JSON.parse(readFileSync(join(V, f)));
const o = { people: 0, games: 1, first: 0, map: 'airfield', lead: 'commanderwars-counterpoint', opponent: 'jakeman', ideas: ['greedy', 'jakeman', 'commanderwars-normal'], joins: 0.6, think: 6, skill: 0.9, delay: 10, clock: {}, speed: 1.25, theirs: 2, plain: false, seats: [1], ...JSON.parse(process.argv[2] ?? '{}') };
const { applyStep, timeline, shots } = await import(join(V, 'libaw/web/js/story.js'));
const units = json('libaw/data/units.json'), ref = await referee(await WebAssembly.compile(readFileSync(join(V, 'workshop/referee.wasm')))), bots = {};
for (const id of new Set([o.lead, o.opponent, ...o.ideas])) bots[id] = await loadBot(ref, id, readFileSync(join(V, `workshop/bots/${id}.wasm`)), 20e9);
const map = readFileSync(join(V, `workshop/maps/${o.map}.json`), 'utf8');

let r = 1; const rand = () => { r = (r + 0x6D2B79F5) | 0; let t = Math.imul(r ^ (r >>> 15), 1 | r); t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t; return ((t ^ (t >>> 14)) >>> 0) / 2 ** 32; };
const one = (a) => a[Math.floor(rand() * a.length)], normal = () => Math.sqrt(-2 * Math.log(1 - rand())) * Math.cos(2 * Math.PI * rand());
/** Seconds that the steps from number `from` on take on the board. */
const shown = (turn, from, speed) => { const own = shots(turn).filter((s) => s.to > from); return own.length ? timeline(turn, own).duration / speed : 0; };
const median = (a) => [...a].sort((x, y) => x - y)[a.length >> 1] ?? 0, mean = (a) => a.reduce((x, y) => x + y, 0) / (a.length || 1), round = (x) => Math.round(x * 10) / 10;

async function play(n) {
  r = 7919 * n + 13;
  const seat = o.seats[n % o.seats.length], start = Math.floor(n / o.seats.length) % 10, them = browserBot(o.opponent, o.opponent);
  const game = new ChatGame(ref, bots, applyStep, { info: mapInfo(map, units, start), title: o.map, seat, names: ['a', 'b'], seed: 1000 + n });
  const table = new Table({ clock: { delay: o.delay, ...o.clock } }), why = {}, hintMs = [], turns = [], actions = [], by = {};
  let now = 0, theirs = 0, pending = [];
  for (let turn = null; game.seat;) {
    if (game.seat !== seat) {
      const me = game.seat, t0 = now;
      while (game.seat === me) { const x = game.play(await nextOf(them, game)); if (x.ended) now += shown(x.turn, 0, o.theirs) + 1; }
      theirs += now - t0; turn = null; continue;
    }
    if (!turn) { turn = { at: now, n: 0 }; table.turn(); pending = []; }
    const p = game.position(), t = performance.now(), hints = [...new Set([o.lead, ...o.ideas].map((id) => game.hint(id) ?? 'end'))]; hintMs.push(performance.now() - t);
    let key;
    if (table.finishing || o.plain) { key = hints[0]; by.finish = (by.finish ?? 0) + 1; } else {
      table.open(p, hints, now);
      const some = p.actions.filter((a) => a.kind === 'build' || (a.kind === 'move' && (a.then !== 'wait' || rand() < 0.1)));
      for (let i = 0; i < o.people; i++) if (rand() < o.joins) pending.push({ at: now + o.delay + o.think * Math.exp(0.5 * normal()), name: `p${i}` });
      pending.sort((a, b) => a.at - b.at);
      for (;;) {
        const end = table.closes();
        if (pending.length && pending[0].at < end.at) {
          const { at, name } = pending.shift();
          if (table.votes.lines.has(name)) continue;   // their last line still stands
          const listed = table.options.filter((x) => x.letter), act = () => (rand() < o.skill || !some.length ? one(hints) : keyOf(one(some)));
          const text = rand() < 0.5 ? one(listed).letter : Array.from({ length: 1 + Math.floor(rand() * 3) }, act).filter((k) => k !== 'end').join(', ');
          table.line({ name, text }, Math.max(at, now)); continue;
        }
        now = end.at; why[end.why] = (why[end.why] ?? 0) + 1;
        const c = await table.close(now, end.why); key = c.key; by[c.by] = (by[c.by] ?? 0) + 1; break;
      }
    }
    const x = game.play(key);
    now += shown(x.turn, x.from, table.finishing ? o.theirs : o.speed); turn.n++;
    if (x.ended) { turns.push(now - turn.at); actions.push(turn.n); }
  }
  return { n, seat, start, won: game.over.winner === seat, draw: game.over.winner == null, day: game.over.day, end: game.over.message, minutes: round(now / 60), theirs: round(theirs / 60), turn: round(median(turns)), longest: round(Math.max(...turns)), actions: round(mean(actions)), most: Math.max(...actions), why, by, hintMs: round(median(hintMs)), hintMax: round(Math.max(...hintMs)) };
}
const all = [];
for (let n = o.first; n < o.first + o.games; n++) { const g = await play(n); all.push(g); if (o.each) console.log(JSON.stringify(g)); }
console.log(JSON.stringify({ ...o, won: `${all.filter((g) => g.won).length}/${all.length}`, draws: all.filter((g) => g.draw).length, minutes: [Math.min(...all.map((g) => g.minutes)), median(all.map((g) => g.minutes)), Math.max(...all.map((g) => g.minutes))], days: median(all.map((g) => g.day)), turn: median(all.map((g) => g.turn)), longest: Math.max(...all.map((g) => g.longest)),
  actions: round(mean(all.map((g) => g.actions))), most: Math.max(...all.map((g) => g.most)), hintMs: median(all.map((g) => g.hintMs)), hintMax: Math.max(...all.map((g) => g.hintMax)) }));
