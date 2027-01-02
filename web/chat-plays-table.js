// One turn's votes after another ("Chat plays", docs/chat-plays.md): what is on the list, when a vote closes and what it decides. No DOM, no timers and no
// network: the page (chat-plays.js) and tools/chat_plays_sim.mjs call it with their own clock. Times are in seconds.
import { intentOf, match, whyNot, say, keyOf } from './chat-plays-notation.js';
import { Letters, VoteCounter } from './chat-plays-vote.js';

export const CLOCK = {
  window: 35,   // a vote's longest
  quiet: 10,    // it closes when there are votes and nobody has added one for this long
  alone: 3,     // the same with only one person voting
  delay: 10,    // how far behind the stream is: with no vote yet, it waits for this and quiet
  asleep: 1,    // a vote's length after SLEEP of them without a single vote, until somebody writes again
  turn: 300,    // the time for one turn's votes; then the bot plays the rest. 0: no end
};
const SLEEP = 2, AFTER = 60;   // and nobody has written about the game for this long

/** A tie's or an empty vote's decision. options: the tied keys with the bots' ideas first, or none. hint: the bot's own next action, which is always legal.
 *  A stand-in for AI models: an async function with the same arguments can take its place. */
export const standIn = ({ options, hint }) => (!options.length || options.includes(hint) ? hint : options[0]);

export class Table {
  constructor({ clock = {}, decide = standIn, saved = null } = {}) {
    this.clock = { ...CLOCK, ...clock }; this.decide = decide; this.letters = new Letters(); this.votes = new VoteCounter().load(saved?.votes);
    this.empty = saved?.empty ?? 0; this.heard = -Infinity; this.spent = saved?.spent ?? 0; this.finishing = saved?.finishing ?? false; this.position = null; this.options = [];
  }
  /** A new turn of Chat's. */
  turn() { this.votes.clear(); this.spent = 0; this.finishing = false; }
  /** A vote on this position. position: {actions, units} (chat-plays-core.js). hints: keys of the bots' ideas, the first one the bot's that stands in. at: when people
   *  can see the position, which may be a little later than now. */
  open(position, hints, at) {
    const byKey = new Map(position.actions.map((a) => [keyOf(a), a]));
    Object.assign(this, { position, byKey, hints, opened: at, last: null });
    const known = new Map();      // a text means the same for the whole vote
    const read = (text) => {
      if (known.has(text)) return known.get(text);
      const intent = intentOf(text), a = byKey.get(text) ?? match(intent, position.actions);
      const r = intent?.whole === 'finish' ? { key: 'finish' } : a ? { key: keyOf(a) } : intent ? { why: whyNot(intent, position.units) } : null;
      if (known.size < 2000) known.set(text, r);
      return r;
    };
    this.votes.open({ read, letter: (l) => this.letters.key(l) });
    this.#list();
  }
  text(key) { return key === 'finish' ? 'Bot plays the rest of the turn' : this.byKey.has(key) ? say(this.byKey.get(key), this.position.units) : key; }
  #list() {
    const votes = this.votes.votes(), named = new Map(votes);
    const keys = [...new Set([...this.hints, ...votes.map(([k]) => k)])];
    this.letters.list(keys);
    this.options = keys.map((key) => ({ key, letter: this.letters.of.get(key) ?? null, names: named.get(key) ?? [], votes: named.get(key)?.length ?? 0, hint: this.hints.includes(key), action: this.byKey.get(key) ?? null, text: this.text(key) }))
      .sort((a, b) => b.votes - a.votes);
  }
  /** A chat line. What came of it, for the screen: {key, letter, text, more} or {why}; null for other talk. */
  line(line, now) {
    const r = this.votes.add(line, now);
    if (!r) return null;
    this.heard = now;
    if (!r.key) return r;
    this.last = Math.max(now, this.opened); this.#list();
    return { ...r, text: this.text(r.key), letter: this.letters.of.get(r.key) ?? null };
  }
  /** When this vote closes as things are: {at, why: 'time' | 'quiet' | 'clear' | 'asleep'}. */
  closes() {
    const c = this.clock, most = this.options[0]?.votes ?? 0, end = { at: this.opened + c.window, why: 'time' };
    const earlier = (at, why) => { if (at < end.at) Object.assign(end, { at, why }); };
    if (!most) {
      if (this.empty >= SLEEP && this.opened - this.heard > AFTER) earlier(this.opened + c.asleep, 'asleep');
      else earlier(this.opened + c.delay + c.quiet, 'quiet');
    } else {
      earlier((this.last ?? this.opened) + (this.votes.active() > 1 ? c.quiet : c.alone), 'quiet');
      // More than half of the people who voted lately want the same.
      if (most >= 2 && most > this.votes.active() / 2) earlier(Math.max(this.opened + 1, this.last ?? 0), 'clear');
    }
    if (c.turn) earlier(Math.max(this.opened, this.opened + c.turn - this.spent), 'turn');
    return end;
  }
  /** Closes the vote: {key, by: 'chat' | 'tie' | 'bot', names, votes, text, letter}. 'finish' is never the key: it has the bot's action, and finishing is then true. */
  async close(now, why = 'quiet') {
    const first = this.options[0], most = first?.votes ?? 0, tied = most ? this.options.filter((o) => o.votes === most) : [];
    this.spent += Math.max(0, now - this.opened);
    this.empty = most ? 0 : this.empty + 1;
    let key = tied.length === 1 ? tied[0].key : null, by = key ? 'chat' : tied.length ? 'tie' : 'bot';
    if (!key) {
      const answer = await (async () => this.decide({ options: tied.map((o) => o.key), hint: this.hints[0], position: this.position }))().catch(() => null);
      key = (tied.length ? tied.some((o) => o.key === answer) : this.byKey.has(answer)) ? answer : tied[0]?.key ?? this.hints[0];
    }
    const won = this.options.find((o) => o.key === key);
    if (key === 'finish' || why === 'turn') this.finishing = true;
    if (key === 'finish') { key = this.hints[0]; by = 'finish'; }
    this.votes.close();
    return { key, by, names: won?.names ?? [], votes: won?.votes ?? 0, text: this.text(key), letter: won?.letter ?? null };
  }
  toJSON() { return { votes: this.votes.toJSON(), empty: this.empty, spent: this.spent, finishing: this.finishing }; }
}
