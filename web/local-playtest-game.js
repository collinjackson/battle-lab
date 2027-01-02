// One game of a map playtest in this browser (docs/local-playtest.md): the referee and the bots, both WebAssembly, by the rules
// of the servers' games. No DOM: web/local-playtest-worker.js and the tests use it.
import { decide } from './workshop-run.js';

export const FUEL = 20_000_000_000;   // a decision's limit in the servers' playtests
export const MAX_DAYS = 30;
/** Random openings, for big sets: the open bots play a map the same way every time, and luck alone hardly changes that. On the first
 *  `days` days this share of the actions is a random legal one, from the game's luck seed. */
export const OPENING = { days: 2, share: 0.1 };
function random(seed) {   // mulberry32
  return () => { seed = (seed + 0x6D2B79F5) | 0; let t = Math.imul(seed ^ (seed >>> 15), 1 | seed); t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t; return ((t ^ (t >>> 14)) >>> 0) / 2 ** 32; };
}
const utf8 = new TextDecoder(), bytes = new TextEncoder();

/** Who plays each player: the lineup's bot A (0) has side 1, or side 2 in a swapped game. */
export const botOf = (job, i) => ((job.teams[i] !== '1') !== job.n % 2 > 0 ? 1 : 0);
/** Each player's name: "Greedy (A)", with teams "Greedy (A1)", in a free-for-all "Greedy (1)". */
export function seatNames(job) {
  const count = [0, 0], ffa = new Set(job.teams).size > 2;
  return job.teams.map((_, i) => {
    const b = botOf(job, i), k = ++count[b];
    return `${job.labels[b]} (${ffa ? i + 1 : `${'AB'[b]}${job.teams.length > 2 ? k : ''}`})`;
  });
}

/** Plays game job.n: {n, map (AWBW's map_info), mapName, cos, teams (each player's side), labels, funds, fog, banned, lab_units, seed, openings (random ones, OPENING)}.
 *  bots: the lineup's two, from loadBot with FUEL. onDay({day, odds}) as each day starts. Returns the game's storyboard; a game that a
 *  bot's failure stopped has meta.bot_fault {seat, kind, day}. */
export function playGame(ref, job, bots, onDay = null) {
  const w = ref.w, names = seatNames(job), text = bytes.encode(JSON.stringify({ map: job.map, title: `${job.mapName} (playtest)`, cos: job.cos, teams: job.teams, names,
    funds: job.funds, fog: job.fog, banned: job.banned, lab_units: job.lab_units, seed: job.seed, max_days: MAX_DAYS }));
  const at = w.alloc(text.length);
  new Uint8Array(w.memory.buffer, at, text.length).set(text);
  const wrong = utf8.decode(ref.read(w.pt_start(at, text.length)));
  if (wrong) throw new Error(wrong);
  const game = { w: { answer: w.pt_answer, answer_cost: w.pt_answer_cost }, read: ref.read };
  const rand = job.openings ? random(job.seed) : null;
  let fault = null;
  for (let seat, day = 0; (seat = w.pt_seat());) {
    if (w.pt_day() !== day) { day = w.pt_day(); onDay?.({ day, odds: ref.json(w.pt_odds()) }); }
    const odd = rand && day <= OPENING.days && rand() < OPENING.share && w.pt_legal();
    const d = odd ? { pick: Math.floor(rand() * odd), fault: 0 } : decide(game, bots[botOf(job, seat - 1)], seat);
    const played = d.fault ? w.pt_fault() : w.pt_play(d.pick);
    if (played === 2) throw new Error('The rules engine couldn’t go on.');
    if (d.fault || played) fault = { seat: String(seat), kind: d.fault === 1 ? 'timeout' : d.fault ? 'crash' : 'illegal', day };
  }
  const doc = ref.json(w.pt_story()), last = doc.turns.at(-1);
  doc.meta = { map: job.mapName, players: last.start.players.map((p) => ({ id: p.id, name: names[p.id - 1], co: p.co, team: String(p.team) })), day: last.day, over: !!last.over,
    playtest_game: job.n, ...(fault ? { bot_fault: fault } : {}) };
  return doc;
}
