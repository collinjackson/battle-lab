// Counts a chat's votes for "Chat plays" (docs/chat-plays.md). It takes {name, text}, a chat line, and knows nothing of where the line came from.
// One vote a name; the last line counts. A line is a letter of the list ("b"), an action, or a few actions with commas between them. It stays its
// name's vote, for the first of its actions that is possible, until all of them are played, the turn ends or KEEP windows went by.
import { plain } from './chat-plays-notation.js';

export const KEEP = 8;
// No letters that people write by themselves: f, i, k, l, o, u, w, and x, which is an attack.
export const LETTERS = 'abcdeghjmnpqrstvyz';
const MOST = 12;          // actions in a line
const NAMES = 5000;       // names kept
const RATE = [6, 10];     // lines a name may send in so many seconds; the rest are dropped
const nameOf = (name) => String(name ?? '').trim().replace(/^@/, '').toLowerCase().slice(0, 50);
const ONCE = ['end', 'finish'];

/** Gives each action on the list a letter, which it keeps while it's listed. A letter that is free again is used last, and until then it still
 *  means what it did: a stream is seconds behind, so people answer the list before this one. */
export class Letters {
  constructor() { this.free = [...LETTERS]; this.of = new Map(); this.old = new Map(); }
  /** keys: all that are listed now, in order. */
  list(keys) {
    for (const [k, l] of this.of) if (!keys.includes(k)) { this.of.delete(k); this.free.push(l); this.old.set(l, k); }
    for (const k of keys) if (!this.of.has(k) && this.free.length) { const l = this.free.shift(); this.old.delete(l); this.of.set(k, l); }
  }
  key(letter) { for (const [k, l] of this.of) if (l === letter) return k; return this.old.get(letter) ?? null; }
}

export class VoteCounter {
  constructor() { this.lines = new Map(); this.window = 0; this.read = () => null; this.letter = () => null; this.recent = new Map(); this.sent = new Map(); }
  /** The next window. read(text) → {key} for an action that is legal now, {why} for one that isn't, or null for other talk. letter(l) → the key that
   *  the letter means, or null. */
  open({ read, letter = () => null }) {
    this.window++; this.read = read; this.letter = letter;
    for (const [who, line] of this.lines) if (this.window - line.window > KEEP || !this.#vote(line)) this.lines.delete(who);
    for (const [who, w] of this.recent) if (this.window - w > KEEP) this.recent.delete(who);
  }
  /** A new turn: nothing said before counts. */
  clear() { this.lines.clear(); }
  /** A window has closed: "end" and "finish" were for it alone. */
  close() { for (const [who, line] of this.lines) { line.parts = line.parts.filter((p) => !ONCE.includes(p)); if (!line.parts.length) this.lines.delete(who); } }
  #vote(line) {
    for (const p of line.parts) { const r = this.read(p); if (r?.key) return r.key; }
    return null;
  }
  #tooMany(who, now) {
    const [most, seconds] = RATE, had = (this.sent.get(who) ?? []).filter((t) => now - t < seconds);
    if (this.sent.size > NAMES) this.sent.clear();
    if (had.length < most) had.push(now);
    else return true;
    this.sent.set(who, had);
    return false;
  }
  /** Takes a chat line; now is in seconds. null: not about the game, or too many lines. {key, more}: the vote it is now, and how many of its actions come
   *  after. {why}: about the game, but not possible; the name's vote before it stays. */
  add({ name, text }, now = 0) {
    const who = nameOf(name), t = plain(text);
    if (!who || !t || this.#tooMany(who, now)) return null;
    const l = /^(?:vote )?([a-z])[.!)]*$/.exec(t)?.[1];
    let parts, why = null;
    if (l) {
      if (!LETTERS.includes(l)) return null;
      const key = this.letter(l);
      if (!key || !this.read(key)?.key) return { why: `${l.toUpperCase()} isn’t on the list` };
      parts = [key];
    } else {
      const read = t.split(/\s*(?:[,;+]|\bthen\b)\s*/).filter(Boolean).slice(0, MOST).map((p) => [p, this.read(p)]).filter(([, r]) => r);
      if (!read.length) return null;
      parts = read.map(([p, r]) => r.key ?? p);   // an action that isn't possible yet may be later: it's read again then
      why = read[0][1].why ?? null;
    }
    const key = this.#vote({ parts });
    if (!key) return { why };
    if (this.lines.size >= NAMES && !this.lines.has(who)) return null;
    this.lines.delete(who);
    this.lines.set(who, { parts, window: this.window }); this.recent.set(who, this.window);
    return { key, more: parts.length - 1 };
  }
  /** [[key, [names]]], the most votes first; equal ones in the order they came. */
  votes() {
    const by = new Map();
    for (const [who, line] of this.lines) { const k = this.#vote(line); if (k) by.has(k) ? by.get(k).push(who) : by.set(k, [who]); }
    return [...by].sort((a, b) => b[1].length - a[1].length);
  }
  /** How many names voted in this window or the last few. */
  active(windows = 3) { let n = 0; for (const w of this.recent.values()) if (this.window - w < windows) n++; return n; }
  toJSON() { return { lines: [...this.lines], window: this.window, recent: [...this.recent] }; }
  load(saved) { if (saved) { this.lines = new Map(saved.lines); this.window = saved.window; this.recent = new Map(saved.recent); } return this; }
}
