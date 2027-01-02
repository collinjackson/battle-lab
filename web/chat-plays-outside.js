// An opponent of "Chat plays" that plays over the bot API (docs/chat-plays.md). The page has no key and calls nobody: what it asks is a string (show), which a
// program on the stream machine reads, and that program hands back an answer (take). One question is open at a time, and only its own id gets an answer in, once.
// No DOM here. Times are in seconds.
export const WAIT = { silent: 330, again: 30, most: 900, turn: 300 };   // no answer at all: it counts as offline; between two questions then; the game ends; a turn on the bot API
export const BANS = ['Black Bomb', 'Mega Tank', 'Piperunner', 'Stealth', 'Carrier'];   // units the bot API doesn't have (server/bot_api.py)
const LONG = 4000;      // characters in an answer
const newId = () => [...crypto.getRandomValues(new Uint8Array(16))].map((b) => b.toString(16).padStart(2, '0')).join('');
const sleep = (ms) => new Promise((ok) => setTimeout(ok, ms));
const object = (x) => x != null && typeof x === 'object' && !Array.isArray(x);

/** What an answer's text says: {action}, {late: true}, {gone: true} or {kept: true}, and nothing else; null when it's none of them. */
export function read(text, kind) {
  if (typeof text !== 'string' || text.length > LONG) return null;
  let d;
  try { d = JSON.parse(text); } catch { return null; }
  if (!object(d) || Object.keys(d).length !== 1) return null;
  if (kind === 'over') return d.kept === true ? { kept: true } : null;
  return object(d.action) ? { action: d.action } : d.late === true ? { late: true } : d.gone === true ? { gone: true } : null;
}

export class Outside {
  /** about: {game, playtest}. show(text): the string for the program. saved: toJSON's, {n, id, away}. now: the page's clock. */
  constructor({ about, show, now, save = () => {}, saved = null, wait = {} }) { Object.assign(this, { about, show, now, save, saved, wait: { ...WAIT, ...wait }, open: null }); this.write(); }
  toJSON() { return this.saved; }
  /** Also called now and then, so that the program sees that the page is alive. */
  write() { this.show(JSON.stringify({ v: 1, at: Date.now(), ...this.about, ask: this.open && { id: this.open.id, kind: this.open.kind, ...this.open.more } })); }
  #put(id, kind, more) { this.open = { id, kind, more, answer: null }; this.write(); return this.open; }
  #shut() { this.open = null; this.write(); }
  /** The program's answer to question `id`. True when it was taken. */
  take(id, text) {
    const o = this.open;
    if (!o || o.answer || id !== o.id) return false;
    o.answer = read(text, o.kind);
    return !!o.answer;
  }
  /** The bot's next action after the game's first n: {action}, {late} (its turn's time is up), {left} (offline for too long), or null when run() says stop.
   *  tick({away, left}) as time goes by: whether it's offline, and how long the game still waits. */
  async ask(n, body, { run = () => true, tick = () => {} } = {}) {
    if (this.saved?.n !== n) { this.saved = { n, id: newId(), away: null }; this.save(); }
    const s = this.saved, w = this.wait;
    let last = this.now(), noted = s.away;
    const passes = () => { const t = this.now(); if (s.away != null) { s.away += t - last; if (s.away - noted > 10) { noted = s.away; this.save(); } } last = t; tick({ away: s.away != null, left: w.most - (s.away ?? 0) }); return run() && !(s.away >= w.most); };
    const end = (r) => { this.#shut(); if (r) this.saved = null; return r; };
    for (;;) {
      const o = this.#put(s.id, 'act', { n, body }), from = this.now();
      while (!o.answer && this.now() - from < w.silent && passes()) await sleep(50);
      if (!run()) return end(null);
      if (o.answer && !o.answer.gone) return end(o.answer);
      if (s.away >= w.most) return end({ left: true });
      // Offline. The next question has an id of its own: the relay gives the same answer to the same one.
      s.id = newId(); s.away ??= 0; noted = s.away; last = this.now(); this.save(); this.#shut();
      for (const t = this.now(); this.now() - t < w.again && passes();) await sleep(50);
      if (!run()) return end(null);
      if (s.away >= w.most) return end({ left: true });
    }
  }
  /** The game is over: its storyboard (gzipped, in base64), or null for one without a result. True once the program has passed it on. */
  async over(story, run = () => true) {
    const o = this.#put(newId(), 'over', { story });
    while (!o.answer && run()) await sleep(200);
    this.#shut();
    return !!o.answer;
  }
}
