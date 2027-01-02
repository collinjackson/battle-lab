// "Chat plays" (docs/chat-plays.md): a game played one action at a time, by the rules of map playtests (libaw's, through the referee in
// workshop/referee/src/playtest.rs). No DOM: a worker, the tests and tools/chat_plays_sim.mjs run it. apply: libaw's applyStep (js/story.js).
import { decide, gameSetup } from './workshop-run.js';
import { THEN, tile, keyOf } from './chat-plays-notation.js';

export const MAX_DAYS = 30, FUNDS = 1000;
const NAMES = ['APC', 'Anti-Air', 'Artillery', 'B-Copter', 'Battleship', 'Black Boat', 'Black Bomb', 'Bomber', 'Carrier', 'Cruiser', 'Fighter', 'Infantry', 'Lander', 'Md.Tank', 'Mech', 'Mega Tank', 'Missile', 'Neotank',
  'Piperunner', 'Recon', 'Rocket', 'Stealth', 'Sub', 'T-Copter', 'Tank'];   // by the number in the bots' interface (libaw-arena docs/bot-abi.md)

/** One of our own maps (vendor/workshop/maps) as AWBW's map_info, which the referee's playtests take. start: 0 is the map as it is, and
 *  1 to 9 have a few more units, the same for both sides (workshop-run.js). */
export function mapInfo(text, units, start = 0) {
  const g = JSON.parse(gameSetup(text, units, start * 2).map).gameState;
  return { 'Terrain Map': g.terrain.map((col) => col.map((t) => t.terrain_id)),
    'Predeployed Units': g.units.map((u) => ({ 'Unit ID': units[u.units_name].id, 'Unit X': u.units_x, 'Unit Y': u.units_y, 'Country Code': u.countries_code, 'Unit HP': u.units_hit_points })) };
}

/** The legal list as the bots get it, 20 bytes each. */
export function actionsIn(bytes, damage = () => -1) {
  const d = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength), out = [], at = (o) => (d.getUint8(o) === 255 ? null : tile(d.getUint8(o), d.getUint8(o + 1)));
  for (let i = 0, n = d.getUint32(0, true); i < n; i++) {
    const o = 4 + 20 * i, kind = ['end', 'move', 'build', 'power'][d.getUint8(o)], a = { i, kind };
    if (kind === 'power') a.super = d.getUint8(o + 2) === 2;
    else if (kind !== 'end') Object.assign(a, { unit: NAMES[d.getUint8(o + 2)], from: at(o + 8), to: at(o + 10) });
    if (kind === 'move') {
      Object.assign(a, { then: THEN[d.getUint8(o + 1)], len: d.getUint8(o + 3), target: at(o + 12) });
      const x = a.then === 'attack' ? damage(i) : -1;
      if (x >= 0) a.damage = [Math.floor(x / 1000), x % 1000];
    }
    out.push(a);
  }
  return out;
}

export class ChatGame {
  /** ref: workshop-run.js's referee. bots: {id: loadBot's}. setup: {info (mapInfo), title, seat (1 or 2: Chat's), names: [first, second], seed, cos, banned: units nobody may build}.
   *  The opponent resigns a lost game, as in playtests; Chat plays on. keys: the actions played so far, to go on from. */
  constructor(ref, bots, apply, setup, keys = []) {
    Object.assign(this, { ref, w: ref.w, bots, apply, setup, keys: [], over: null });
    const { info, title, seat, names, seed, cos = ['Andy', 'Andy'], banned = [] } = setup, w = this.w;
    const text = new TextEncoder().encode(JSON.stringify({ map: info, title, cos, teams: ['1', '2'], names, funds: FUNDS, fog: false, banned, lab_units: [], seed, max_days: MAX_DAYS, plays_on: String(seat) }));
    const at = w.alloc(text.length);
    new Uint8Array(w.memory.buffer, at, text.length).set(text);
    const wrong = new TextDecoder().decode(ref.read(w.pt_start(at, text.length)));
    if (wrong) throw new Error(wrong);
    this.turns = 0;
    for (const k of keys) { if (!this.seat || this.index(k) == null) break; this.#pick(k); }   // a game saved under other rules goes on from the last action they allow
    this.#look(0);
  }
  /** Whose turn it is: 1, 2, or 0 when the game is over. */
  get seat() { return this.w.pt_seat(); }
  get day() { return this.w.pt_day(); }
  #list(damage) { return actionsIn(this.ref.read(this.w.pt_answer(0, 0)).slice(), damage ? (i) => this.w.pt_damage(i) : undefined); }
  /** The place of an action in the legal list (-1 ends the turn), or null when it isn't legal now. */
  index(key) { return key === 'end' ? -1 : this.#list().find((a) => keyOf(a) === key)?.i ?? null; }
  #pick(key) {
    const i = this.index(key);
    if (i == null) throw new Error(`${key} isn’t legal now.`);
    if (this.w.pt_play(i)) throw new Error('The rules engine couldn’t go on.');
    this.keys.push(key);
  }
  /** Reads the turns since number `from`, and the board now. */
  #look(from) {
    const { turns, now } = this.ref.json(this.w.pt_since(from)), end = turns.at(-1)?.over;
    this.turns = from + turns.length;
    if (end) this.over = { winner: end.winners?.length === 1 ? Number(end.winners[0]) : null, message: end.message ?? null, day: turns.at(-1).day };
    this.story = now ?? turns.at(-1);
    this.state = this.story.steps.reduce((s, st) => this.apply(s, st), this.story.start);
    return turns;
  }
  /** Plays an action. Returns {turn: the turn so far as a storyboard, from: how many of its steps were there before, ended}. */
  play(key) {
    const from = this.story.steps.length;
    this.#pick(key);
    const turns = this.#look(this.turns);
    return { turn: turns[0] ?? this.story, from, ended: turns.length > 0 };
  }
  /** What a bot would do next from here: an action's key, or null when the bot fails. */
  hint(id) {
    const w = this.w;
    let d;
    try { d = decide({ w: { answer: w.pt_answer, answer_cost: w.pt_answer_cost }, read: this.ref.read }, this.bots[id], this.seat); } catch { return null; }
    if (d.fault) return null;
    if (d.pick === -1) return 'end';
    const a = this.#list()[d.pick];
    return a ? keyOf(a) : null;
  }
  /** What a bot over the bot API is asked about its next action: the relay's act request (docs/bot-api.md), as JSON. */
  question() { return new TextDecoder().decode(this.ref.read(this.w.pt_question())); }
  /** The key of such a bot's answer, or null when it isn't legal now. */
  answer(action) {
    const w = this.w, text = new TextEncoder().encode(JSON.stringify(action ?? null)), at = w.alloc(text.length);
    new Uint8Array(w.memory.buffer, at, text.length).set(text);
    const i = w.pt_place(at, text.length);
    if (i === -1) return 'end';
    const a = i < 0 ? null : this.#list()[i];
    return a ? keyOf(a) : null;
  }
  /** The whole game so far as a libaw game storyboard, as playtests keep it. */
  get whole() { const { turns, now } = this.ref.json(this.w.pt_since(0)); return { format: 'libaw-game', turns: now && !this.over ? [...turns, now] : turns }; }
  /** The position for a vote: {seat, day, actions, units: {tile: {kind, mine, moved}}, players: [{id, funds, units, properties, name}], over}. */
  position() {
    const { seat, state: s } = this, g = this.over ? null : this.ref.read(this.w.pt_answer(3, 0)).slice(), funds = {};
    if (g) { const d = new DataView(g.buffer); for (let i = 0; i < d.getUint32(12, true); i++) funds[d.getUint32(16 + 16 * i, true)] = d.getUint32(20 + 16 * i, true); }
    const units = {};
    for (const u of Object.values(s.units)) if (u.carried_by == null) units[tile(u.x, u.y)] = { kind: u.kind, mine: u.owner === seat, moved: !!u.moved };
    return { seat, day: this.over?.day ?? this.day, actions: this.over ? [] : this.#list(true), units, over: this.over,
      players: s.players.map((p, i) => ({ id: p.id, name: this.setup.names[i], funds: funds[p.id] ?? p.funds, units: Object.values(s.units).filter((u) => u.owner === p.id).length, properties: s.buildings.filter(([, , b]) => b.owner === p.id).length })) };
  }
}

/** Who Chat plays against: {name, next(game)}, where next promises the key of its next action, 'end' to end its turn. It's asked only on its own turn.
 *  This is one of the open bots, in this browser; one that plays over the bot API is chat-plays-outside.js's. */
export const browserBot = (id, name) => ({ name, next: async (game) => game.hint(id) });
/** An opponent's next action. An answer that isn't legal, a failure and no answer in `wait` ms all end its turn. */
export async function nextOf(opponent, game, wait = 60_000) {
  let timer;
  try {
    const key = await Promise.race([opponent.next(game), new Promise((_, no) => { timer = setTimeout(() => no(new Error('late')), wait); })]);
    return game.index(key) == null ? 'end' : key;
  } catch { return 'end'; } finally { clearTimeout(timer); }
}
