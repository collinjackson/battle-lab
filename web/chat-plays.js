// "Chat plays" (docs/chat-plays.md): Twitch chat plays a bot, one vote an action. With ?host=1 this page holds the game: the rules and the bots run in a worker,
// chat is read here, and the picture is the stream's. Without it, the page is the viewers' (chat-plays-view.js). A local copy has ?host=1&test=1: a box for made-up chat lines.
import { Table } from './chat-plays-table.js';
import { listen, shownName } from './chat-plays-twitch.js';
import { keyOf } from './chat-plays-notation.js';
import { $, el, sleep, viewer, showTurn, shown, newBoard, clear, header as drawHeader, list as drawList, clock, history } from './chat-plays-screen.js';
import { Picker, hand } from './chat-plays-pick.js';
import { OPPONENTS } from './workshop-bots.js';
import { Outside, BANS } from './chat-plays-outside.js';
import { timeline, shots, applyStep } from '/libaw/web/js/story.js';

const CHANNEL = 'battlelabtv';
const MAPS = { skirmish: 'Skirmish', airfield: 'Airfield', valley: 'Long Valley' };
const IDEAS = ['commanderwars-counterpoint', 'jakeman', 'commanderwars-normal', 'greedy'];   // the first stands in when nobody votes
const CONTROL = { game: 1, paused: false, ended: false, opponent: 'jakeman', map: 'airfield' };
// Chat lines that programs write, and this channel's own.
const PROGRAMS = new Set([CHANNEL, 'nightbot', 'streamelements', 'streamlabs', 'moobot', 'fossabot', 'wizebot', 'soundalerts', 'sery_bot', 'kofistreambot']);

const q = new URLSearchParams(location.search), local = ['localhost', '127.0.0.1'].includes(location.hostname), test = local && q.get('test') === '1', fast = test && q.get('fast') === '1';
const SPEED = fast ? { chat: 20, them: 40, quick: 40 } : { chat: 1.25, them: 2, quick: 2.5 }, BREATH = fast ? 0.01 : 0.8;

// ---- What is kept ----
const db = new Promise((ok, no) => { const r = indexedDB.open('battle-lab-chat-plays', 1); r.onupgradeneeded = () => r.result.createObjectStore('kv'); r.onsuccess = () => ok(r.result); r.onerror = () => no(r.error); });
const kept = async (mode, f) => { const t = (await db).transaction('kv', mode, { durability: 'strict' }), r = f(t.objectStore('kv')); return new Promise((ok, no) => { t.oncomplete = () => ok(r.result); t.onerror = t.onabort = () => no(t.error); }); };
const load = () => kept('readonly', (s) => s.get('game')).catch(() => null);
let G = null;       // the game: {game, opponent, map, seed, keys, table, tally, ended, result}
const save = () => { if (G) { G.table = table?.toJSON() ?? G.table; if (them) G.ask = them.toJSON(); const copy = JSON.parse(JSON.stringify(G)); kept('readwrite', (s) => s.put(copy, 'game')).catch((e) => console.warn('not saved', e)); } };

// ---- The controls: a file that only we can write (docs/chat-plays.md). One that is missing or broken changes nothing. ----
let control = null;
async function readControl() {
  try {
    const r = await fetch('/chat-plays/control.json', { cache: 'no-store', signal: AbortSignal.timeout(4000) }), c = r.ok ? await r.json() : null;
    if (!c || !Number.isSafeInteger(c.game) || c.game < 1) return;
    const api = c.opponent === 'api';
    if (api && !(/^[0-9a-f]{10}$/.test(c.playtest) && typeof c.name === 'string' && /^[\p{L}\p{N} .,'’()+_-]{1,24}$/u.test(c.name.trim()))) return;
    control = { game: c.game, paused: c.paused === true, ended: c.ended === true, opponent: api || OPPONENTS.some((o) => o.id === c.opponent) ? c.opponent : CONTROL.opponent, map: Object.hasOwn(MAPS, c.map) ? c.map : CONTROL.map, ...(api ? { name: c.name.trim(), playtest: c.playtest } : {}) };
  } catch { /* as it was */ }
}

// ---- Time, in seconds, which stands still while the game is paused ----
let stood = 0, since = null;
const now = () => (since ?? performance.now() / 1000) - stood;
function pause(on) {
  if (on === (since != null)) return;
  if (on) since = performance.now() / 1000; else { stood += performance.now() / 1000 - since; since = null; }
  if (G) { G.paused = on; save(); write(); }
}
const until = async (t, run) => { while (now() < t && run()) await sleep(Math.max(20, Math.min(100, 1000 * (t - now())))); };

// ---- The worker ----
const worker = q.get('host') === '1' ? new Worker('/chat-plays-worker.js', { type: 'module' }) : {}, asks = new Map();
let asked = 0;
worker.onmessage = ({ data }) => { const a = asks.get(data.id); asks.delete(data.id); data.error ? a?.no(new Error(data.error)) : a?.ok(data.ok); };
const ask = (what, more = {}) => new Promise((ok, no) => { const id = ++asked; asks.set(id, { ok, no }); worker.postMessage({ id, do: what, ...more }); });
/** Something that can't be helped here: the saved game goes on in a fresh page. */
let failing = false;
function startOver(e) { console.error('chat plays', e); if (failing) return; failing = true; note('wrong', 'Starting again in a moment'); setTimeout(() => location.reload(), 10_000); }
worker.onerror = (e) => startOver(e.message);

// ---- The board ----
/** Plays the steps of a turn from number `from` on. */
async function animate(turn, from, speed, run) {
  await showTurn(turn, 0);
  const r = viewer(), first = r.segments.find((x) => x.step >= from), end = r.duration;
  if (!first) { r.renderAt(end); return; }
  const t0 = now();
  for (let t = first.t0; run(); t = first.t0 + (now() - t0) * speed) { r.renderAt(Math.min(t, end)); if (t >= end) break; await new Promise(requestAnimationFrame); }
  r.renderAt(end);
}
const lengthOf = (turn, from, speed) => { const own = shots(turn).filter((s) => s.to > from); return own.length ? timeline(turn, own).duration / speed : 0; };
// ---- The words around it ----
const notes = new Map();
function note(id, text) { text ? notes.set(id, text) : notes.delete(id); $('note').hidden = !notes.size; $('note').textContent = [...notes.values()].join(' · '); }
const feed = [];
function echo(name, r) {
  const more = r.more ? `, then ${r.more} more` : '';
  feed.push(el('p', { className: r.key ? 'yes' : 'no' }, el('b', { textContent: shownName(name) }), ` ${r.key ? `${r.letter ? `${r.letter.toUpperCase()}: ` : ''}${r.text}${more}` : r.why}`));
  if (feed.length > 5) feed.shift();
  $('feed').replaceChildren(...feed);
}
const header = (p) => drawHeader(G.names, p);
let examples = {};
const SHORT = { Infantry: 'inf', Artillery: 'arty', 'Anti-Air': 'aa', 'Md.Tank': 'md tank' };
/** What to type, with examples that are possible now: the bots' ideas where they have one, else what a unit would do nearest to it. */
function how(p) {
  const near = [...p.actions].sort((a, b) => a.len - b.len || (a.unit !== 'Infantry') - (b.unit !== 'Infantry')), legal = new Set(p.actions.map(keyOf));
  const pick = (k, f) => { if (examples[k] && legal.has(examples[k].key)) return examples[k]; const all = near.filter(f), a = all.find((x) => table?.hints?.includes(keyOf(x))) ?? all[0]; return a && { key: keyOf(a), a }; };
  examples = { move: pick('move', (a) => a.kind === 'move' && a.then === 'wait' && a.to !== a.from), hit: pick('hit', (a) => a.then === 'attack'), build: pick('build', (a) => a.kind === 'build'), cap: pick('cap', (a) => a.then === 'capture') };
  const row = (text, means) => el('span', {}, el('code', { textContent: text }), means), { move, hit, build, cap } = examples, letter = table?.options[0]?.letter ?? 'b';
  $('how').replaceChildren(el('b', { textContent: 'Type in chat:' }), row(move ? move.key : 'c4 e5', 'move'), ...(hit ? [row(`${hit.a.from} x ${hit.a.target}`, 'attack')] : []), ...(cap ? [row(cap.key, 'capture')] : []), ...(build ? [row(`${build.a.from} ${SHORT[build.a.unit] ?? build.key.split(' ')[1]}`, 'build')] : []),
    row(letter, `vote for ${letter.toUpperCase()}`), row('end', 'end turn'), row('finish', 'bot plays the rest'));
}
const shownOptions = () => table.options.slice(0, 6).map((o) => ({ ...o, by: o.names.length ? `${shownName(o.names[0])}${o.names.length > 1 ? ` and ${o.names.length - 1} more` : ''}` : 'Bot’s idea' }));
function list() { drawList(shownOptions(), table.position, test ? (o) => picked(o.letter) : null); picker?.again(); }
const whoOf = (c) => ({ chat: `${shownName(c.names[0] ?? '')}${c.votes > 1 ? ` and ${c.votes - 1} more` : ''}`, tie: `Tie at ${c.votes} ${c.votes === 1 ? 'vote' : 'votes'}`, bot: 'Bot', finish: 'Bot' })[c.by];
function played(c) {
  $('played').hidden = !c;
  if (c) $('played').replaceChildren(el('small', { textContent: c.by === 'bot' ? 'Nobody voted: the bot plays' : whoOf(c) }), c.text);
}
/** What an attack did, from its steps: 'Recon 10 → 4 HP, Tank 10 → 9 HP'. */
function result(turn, from) {
  let s = turn.start, out = '';
  turn.steps.forEach((st, i) => {
    if (i >= from && st.type === 'fire') out = [st.defender, st.attacker].map((x) => { const u = s.units[x.unit_id], was = u && Math.ceil(u.hp.hi / 10); return u && (x.display_hp > 0 ? `${u.kind} ${was === x.display_hp ? `still ${was}` : `${was} → ${x.display_hp}`} HP` : `${u.kind} destroyed`); }).filter(Boolean).join(', ');
    s = applyStep(s, st);
  });
  return out;
}
let past = [];
function remember(c, turn, from) {
  past = [{ who: whoOf(c), bot: ['bot', 'finish'].includes(c.by), text: c.text.replace(/ \([\d–]+%\)$/, ''), result: result(turn, from) }, ...past].slice(0, 4);
}
// ---- Chat ----
let table = null, waiting = [];
function line({ name, text }) {
  const who = String(name ?? '').toLowerCase();
  if (!who || PROGRAMS.has(who)) return;
  if (!voting) { if (waiting.length < 200) waiting.push({ name, text }); return; }   // between two votes: for the next one
  const r = table.line({ name, text }, now());
  if (!r) return;
  echo(name, r);
  writeSoon();
  if (r.key) { shownAt <= now() && list(); saveSoon(); }
}
let saving = null;
const saveSoon = () => { saving ??= setTimeout(() => { saving = null; save(); }, 1000); };

// ---- What viewers' pages read: this string, which the stream machine copies to a public file (docs/chat-plays.md). No names and no chat lines. ----
let live = null, text = '', soon = null, wrote = 0;
/** The position changed: what is shown from now on. */
function publish(phase, more = {}) { live = { ...live, phase, closes: null, options: [], ...more }; write(); }
function write() {
  clearTimeout(soon); soon = null;
  if (!live?.turn) return;
  const on = live.phase === 'vote' && voting && since == null, end = on ? table.closes() : null;
  const doc = { ...live, v: 1, game: G.game, n: G.keys.length, names: G.names, paused: since != null, result: G.result, left: !!G.left, closes: end && Math.round(Date.now() + 1000 * (end.at - now())),
    options: on ? table.options.slice(0, 6).map(({ key, letter, text: says, votes }) => ({ key, letter, text: says, votes })) : [], past: past.map(({ bot, text: says, result: r }) => ({ bot, text: says, result: r })) };
  wrote = Date.now(); window.__chatPlaysLive = text = JSON.stringify({ at: wrote, ...doc });
  if (test) fetch('/chat-plays/live.json', { method: 'POST', body: text }).catch(() => {});
}
const writeSoon = () => { soon ??= setTimeout(write, 400); };
setInterval(() => { if (Date.now() - wrote > 20_000) write(); }, 5000);   // it's alive
const at = (s) => ({ position: s.position, turn: s.still });

// ---- The game ----
let voting = false, shownAt = 0;
/** Chat's vote on one action: what it decided. */
async function vote(state, at, run) {
  const hints = (await ask('hints', { ids: IDEAS })).map(([, k]) => k ?? 'end'), ideas = [...new Set(hints)];
  table.open(state.position, ideas.filter((k, i) => !i || k !== 'end'), at);
  voting = true; shownAt = at;
  for (const l of waiting.splice(0)) line(l);
  publish('vote');
  await until(at, run);
  picker?.set(state.position);
  header(state.position); how(state.position); played(null); list(); history(past);
  for (let end; run();) {
    end = table.closes();
    const left = end.at - now();
    if (left <= 0) { voting = false; const c = await table.close(now(), end.why); save(); return c; }
    const empty = !table.options[0]?.votes;
    clock(since != null ? 'Paused' : empty ? 'Chat’s move' : 'Votes close', left, left / table.clock.window);
    await sleep(Math.min(200, 1000 * left + 5));
  }
  voting = false;
  return null;
}
// A bot that plays over the bot API (chat-plays-outside.js): the program on the stream machine reads the question and hands in the answer.
let them = null;
const banned = () => (G.opponent === 'api' ? BANS : []);
const inPage = () => (G.opponent === 'api' ? null : G.opponent);
window.__chatPlaysAnswer = (id, answer) => them?.take(id, answer) ?? false;
function outside() {
  them = G.opponent !== 'api' ? null : new Outside({ about: { game: G.game, playtest: G.playtest }, now, save, saved: G.ask, show: (t) => { window.__chatPlaysAsk = t; }, wait: fast ? { silent: 5, again: 0.3, most: 6 } : {} });
  if (!them) window.__chatPlaysAsk = null;
}
setInterval(() => them?.write(), 20_000);
/** Its turn, shown as its answers come. Null when the game stops here. */
async function theirs(state, run) {
  const name = G.names[1], began = now();
  let r = state, moving = Promise.resolve(), busy = 0, off = null;
  voting = false; waiting = []; header(state.position); played(null); clock(`${name}’s turn`);
  const tick = ({ away, left }) => {
    if (away !== off) { off = away; publish('them', { away }); if (!away) note('away'); }
    if (away) { clock(since != null ? 'Paused' : `${name} is offline`); note('away', `Without it the game ends in ${Math.max(1, Math.ceil(left / 60))} min`); } else if (busy || since != null) clock(since != null ? 'Paused' : `${name}’s turn`);
    else clock(`Waiting for ${name}`, now() - began, (now() - began) / them.wait.turn);
  };
  do {
    const said = await them.ask(G.keys.length, JSON.parse(await ask('question')), { run, tick });
    note('away');
    if (!said || said.left) { if (said) { G.left = true; G.ended = true; save(); } return null; }
    r = await ask('answer', { action: said.action ?? null });
    G.keys.push(r.key); if (r.ended) table.turn();
    save(); off = false; publish('them', { ...at(r), away: false });
    busy++; moving = moving.then(() => animate(r.turn, r.from, SPEED.them, run)).finally(() => { busy--; }); moving.catch(startOver);
  } while (!r.ended);
  clock(`${name}’s turn`);
  await moving; await until(now() + BREATH, run);
  return r;
}
async function play(run) {
  let state = await ask('start', { map: G.map, title: MAPS[G.map], seat: 1, names: G.names, seed: G.seed, keys: G.keys, bots: IDEAS, opponent: inPage(), banned: banned() });
  G.keys.length = state.keys;
  table = new Table({ clock: fast ? { window: 2, quiet: 0.3, alone: 0.2, asleep: 0.02 } : {}, saved: G.table });
  header(state.position); how(state.position);
  await showTurn(state.turn, 1e9);
  publish(state.position.seat === 1 ? 'vote' : 'them', { ...at(state), away: false });
  let from = now();
  while (!state.position.over && run()) {
    if (state.position.seat === 1) {
      let c;
      if (table.finishing) { const key = (await ask('hints', { ids: IDEAS.slice(0, 1) }))[0][1] ?? 'end', a = state.position.actions.find((x) => keyOf(x) === key); table.position = state.position; table.byKey = new Map([[key, a]]); c = { key, by: 'finish', text: table.text(key), names: [] }; await until(from, run); header(state.position); } else c = await vote(state, from, run);
      if (!c || !run()) return;
      const quick = table.finishing ? SPEED.quick : SPEED.chat, next = await ask('play', { key: c.key });
      remember(c, next.turn, next.from);
      G.keys.push(c.key); G.tally[c.by] = (G.tally[c.by] ?? 0) + 1;
      if (next.ended) table.turn();
      save(); publish(next.ended ? 'them' : 'vote', at(next));
      picker?.set(null); clear(); played(c); $('list').replaceChildren(); clock(since != null ? 'Paused' : 'Playing');
      from = now() + lengthOf(next.turn, next.from, quick);
      const moving = animate(next.turn, next.from, quick, run);
      if (next.ended) { await moving; history(past); await until(now() + BREATH, run); } else moving.catch(startOver);
      state = next; if (!next.ended) continue;
      played(null);
    } else if (them) {
      state = await theirs(state, run); from = now();
      if (!state) return;
    } else {
      // The opponent's turn: worked out first, then shown as one.
      clock(`${G.names[1]}’s turn`); voting = false; waiting = []; header(state.position);
      const keys = []; let r = state;
      do { r = await ask('reply'); keys.push(r.key); } while (!r.ended);
      G.keys.push(...keys); table.turn(); save();
      await animate(r.turn, 0, SPEED.them, run);
      await until(now() + BREATH, run);
      state = r; publish('vote', at(r));
    }
    if (!state.position.over) await showTurn((await ask('state')).turn, 1e9);
    from = now();
  }
  if (state.position.over) { G.result = state.position.over; save(); }
}
function finished() {
  const w = G.result, won = w?.winner === 1 ? `${G.names[0]} wins` : w?.winner === 2 ? `${G.names[1]} wins` : w ? 'A draw' : 'Game ended';
  const t = G.tally, chat = (t.chat ?? 0) + (t.tie ?? 0), bot = (t.bot ?? 0) + (t.finish ?? 0);
  const gone = G.left ? `${G.names[1]} went offline · ` : '';
  $('over').replaceChildren(el('b', { textContent: won, className: w?.winner === 1 ? 'a' : w?.winner === 2 ? 'b' : '' }), ...(w ? [`${w.message ? `${w.message} · ` : ''}Day ${w.day} · `] : []), `${gone}${chat} ${chat === 1 ? 'action' : 'actions'} by chat, ${bot} by the bot`);
  publish('over'); picker?.set(null);
  $('over').hidden = false; clock('Game over'); played(null); $('list').replaceChildren(); clear();
}
const newGame = (c) => ({ v: 1, game: c.game, opponent: c.opponent, map: c.map, names: ['Chat', c.name ?? OPPONENTS.find((o) => o.id === c.opponent).name], ...(c.playtest ? { playtest: c.playtest, ask: null } : {}), seed: 1 + Math.floor(Math.random() * 1e9), keys: [], table: null, tally: {}, ended: false, result: null, paused: c.paused });
async function host() {
  $('host').hidden = false;
  if (!test) document.documentElement.classList.add('stream-size');
  await readControl();
  const had = await load();
  G = had?.v === 1 && !(control && control.game > had.game) ? had : newGame(control ?? CONTROL);
  if (G.paused || control?.paused) pause(true);
  if (test) tryBox(); else listen(CHANNEL, { onLine: line, onState: (() => { let off = null; return (on) => { clearTimeout(off); if (on) note('chat'); else off = setTimeout(() => note('chat', 'Chat is reconnecting'), 1500); }; })() });
  setInterval(async () => { await readControl(); if (control) pause(control.paused); }, 5000);
  for (;;) {
    const mine = G.game, run = () => (!control || (control.game <= mine && !control.ended)) && !G.ended;
    $('over').hidden = true; outside(); save();
    if (!G.result && !G.ended) await play(run);
    voting = false; waiting = [];
    const next = () => control && control.game > mine;
    if (!next()) {
      if (!G.result) G.ended = true;
      save();
      if (!shown()) { const s = await ask('start', { map: G.map, title: MAPS[G.map], seat: 1, names: G.names, seed: G.seed, keys: G.keys, bots: [], opponent: null, banned: banned() }); live = at(s); header(s.position); how(s.position); await showTurn(s.turn, 1e9); }
      finished();
      if (them && !G.told) { const told = G; ask('whole').then((story) => them.over(told.result ? story : null, () => G === told)).then((ok) => { if (ok) { told.told = true; if (G === told) save(); } }).catch((e) => console.error('chat plays', e)); }
      while (!next()) await sleep(500);
    }
    G = newGame(control); table = null; examples = {}; past = []; history(past); feed.length = 0; $('feed').replaceChildren(); newBoard();
  }
}

/** A local copy's made-up chat: a box, which also takes what is picked on the board, and people who type now and then. */
let picker = null;
const picked = (t) => { $('try-text').value = t; hand(t); };
function tryBox() {
  $('try').hidden = false; $('pick').hidden = false; $('how').hidden = true;
  picker = new Picker({ onLine: picked });
  $('try').onsubmit = (e) => { e.preventDefault(); const t = $('try-text'); line({ name: $('try-name').value, text: t.value }); t.value = ''; };
  const act = () => { const a = table?.position?.actions ?? [], some = a.filter((x) => x.kind === 'build' || ['attack', 'capture'].includes(x.then) || Math.random() < 0.1), o = table?.options ?? [];
    return Math.random() < 0.5 && o.length ? o[Math.floor(Math.random() * o.length)].letter ?? 'a' : some.length ? keyOf(some[Math.floor(Math.random() * some.length)]) : 'lol'; };
  setInterval(() => { const n = Number($('try-people').value); for (let i = 0; i < n; i++) if (voting && Math.random() < 0.05) line({ name: `viewer${i + 1}`, text: act() }); }, 500);
  window.__chatPlays = { line, get game() { return G; }, get table() { return table; }, get state() { return { voting, paused: since != null, phase: $('phase').textContent, left: $('left').textContent }; } };
}

if (q.get('host') === '1') host().catch(startOver); else import('./chat-plays-view.js');
