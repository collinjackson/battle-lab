// Map playtests played in this browser (docs/local-playtest.md): who can, the games' workers, and the sets kept here
// (IndexedDB). Nothing is sent anywhere. The page is web/map-playtest.js; the replay page reads a game with gameOf().
import { OPPONENTS } from './workshop-bots.js';
import { pairings, report } from './local-playtest-report.js';

const KEEP = 50;   // sets kept in this browser; the oldest finished one goes first
const MATCHUP = 'These wins compare the two bots, not the map’s sides. To check balance, playtest one bot against itself.';
const FAULT = { illegal: 'made an illegal move', timeout: 'ran out of compute', crash: 'crashed' };   // as server/playtest.py's FAULT_KINDS
const HERE = new Set(OPPONENTS.map((b) => b.id));
/** A choice beside the bots: every one of them against every one, itself too, so each has each side equally often. */
export function mixOf(bots) {
  const r = bots.map((b) => b.rules ?? {}), least = (k) => Math.min(...r.map((x) => x[k] || Infinity));
  return bots.length < 2 ? null : { id: 'mix', label: 'Mix of open bots', mix: bots, note: `${bots.map((b) => b.label).join(', ').replace(/, ([^,]*)$/, ' and $1')}: each plays every one, itself too, as the first and as the second player.`,
    rules: { ...Object.fromEntries(['fog', 'funds', 'units', 'ghosts'].map((k) => [k, r.every((x) => x[k])])), teams: false, ffa: false, max_side: least('max_side'), max_area: least('max_area') } };
}
/** A mix's sizes: whole rounds of its pairings. */
export const mixSizes = (mix) => [1, 2, 3, 6].map((k) => k * mix.length ** 2);
const OPENINGS_FROM = 9;   // a set this big has random openings; a smaller one plays exactly the servers' games
/** Of the relay's open bots, those this site has a module of. */
export const localBots = (me) => (me.local_bots ?? []).filter((b) => HERE.has(b.id));
export const canPlay = () => typeof WebAssembly === 'object' && typeof Worker === 'function' && typeof CompressionStream === 'function' && typeof indexedDB === 'object' && !!indexedDB;
/** Games at once: a core stays free, and a small device plays fewer. */
export const lanes = (cores = navigator.hardwareConcurrency || 2, memory = navigator.deviceMemory ?? 8) => Math.min(memory < 4 ? 2 : 4, Math.max(1, cores - 1));

// ---------- the sets kept here ----------
let opened = null;
function open() {
  return opened ??= new Promise((ok, no) => {
    const r = indexedDB.open('battle-lab-playtests', 1);
    r.onupgradeneeded = () => { r.result.createObjectStore('sets', { keyPath: 'id' }); r.result.createObjectStore('games'); };
    r.onsuccess = () => ok(r.result); r.onerror = () => { opened = null; no(r.error); };
  });
}
async function tx(stores, mode, fn) {
  const t = (await open()).transaction(stores, mode), r = fn(...[stores].flat().map((s) => t.objectStore(s)));
  return new Promise((ok, no) => { t.oncomplete = () => ok(r?.result); t.onabort = t.onerror = () => no(t.error); });
}
export const load = (id) => tx('sets', 'readonly', (s) => s.get(id));
export const all = async () => (await tx('sets', 'readonly', (s) => s.getAll())).sort((a, b) => b.created - a.created);
const save = (rec) => tx('sets', 'readwrite', (s) => { s.put(rec); });
const games = (id) => IDBKeyRange.bound(`${id}/`, `${id}/~`);
export const remove = (id) => tx(['sets', 'games'], 'readwrite', (s, g) => { s.delete(id); g.delete(games(id)); });
/** A game's storyboard, from its address "ID/N" (the replay page's &game=local:ID/N). null when it isn't kept here. */
export async function gameOf(at) {
  const b = await tx('games', 'readonly', (g) => g.get(at));
  return b ? new Response(new Blob([b]).stream().pipeThrough(new DecompressionStream('gzip'))).json() : null;
}

// ---------- a set ----------
/** A new set, kept here. ask: {map (facts, with local), cos, teams, rules, lineup (two of localBots(), or mixOf() twice), games, seeds ([luck] or null), caveat}. */
export async function create({ map, cos, teams, rules, lineup, games: n, seeds, caveat }) {
  const id = [...crypto.getRandomValues(new Uint8Array(5))].map((b) => b.toString(16).padStart(2, '0')).join('');
  const luck = crypto.getRandomValues(new Uint32Array(n)), { mix } = lineup[0], about = (b) => ({ kind: 'house', id: b.id, label: b.label, note: b.note, author: b.author, link: b.link, license: b.license });
  const rec = { id, created: Date.now() / 1000, status: 'stopped', map: { id: map.id, name: map.name, author: map.author, width: map.width, height: map.height, armies: map.armies, v: map.local.v }, board: map.local.map,
    cos, teams, rules, lineup: lineup.map(about), games: n, ...(mix ? { mix: mix.map(about) } : {}), ...(n >= OPENINGS_FROM ? { openings: true } : {}),
    caveat: lineup[0].id === lineup[1].id ? caveat : MATCHUP, slots: Array.from({ length: n }, (_, i) => ({ n: i, state: 'pending', luck: seeds?.[i] ?? luck[i] % 2 ** 31, ...(mix ? { pair: [Math.floor(i / mix.length) % mix.length, i % mix.length] } : {}) })) };
  await save(rec);
  for (const old of (await all()).filter((r) => r.status !== 'running').slice(KEEP)) await remove(old.id);
  return rec;
}
/** A game's two bots, bot A first: bot A is the second player in every other game. A mix's game says who the first player is. */
const pairOf = (rec, s) => { const two = s.pair ? s.pair.map((i) => rec.mix[i]) : rec.lineup; return s.pair && s.n % 2 ? [two[1], two[0]] : two; };
/** The set as the page shows one: the relay's shape (server/playtest.py public()), with local: true. */
export function shown(rec) {
  const who = (s, seat) => pairOf(rec, s)[(teamsOf(rec)[seat - 1] !== '1') !== s.n % 2 > 0 ? 1 : 0].label;
  const { board, ...r } = rec;
  return { ...r, teams: rec.teams ?? undefined, local: true, can_cancel: rec.status === 'running', slots: rec.slots.map((s) => ({ n: s.n, state: s.state, swap: s.n % 2 === 1, seeds: { luck: s.luck }, kept: s.kept, ...(s.pair ? { bots: s.pair.map((i) => ({ label: rec.mix[i].label })) } : {}),
    ...(s.stats ? { winner: s.stats.winner, day: s.stats.day, reason: s.stats.reason } : {}), ...(s.state === 'claimed' ? { live_day: s.day, live_odds: s.odds } : {}),
    ...(s.fault ? { fault: { ...s.fault, text: `${who(s, s.fault.seat)} ${FAULT[s.fault.kind]} on day ${s.fault.day}` } } : {}) })) };
}
const teamsOf = (rec) => rec.teams ?? ['1', '2'];

/** Plays the games that are left. changed(rec, small): after each change (small: a game's day only). One tab plays a set: null when
 *  another one does. Returns {over (a promise), cancel()}. */
export async function play(rec, kinds, changed) {
  const free = navigator.locks ? await new Promise((ok) => { navigator.locks.request(`playtest-${rec.id}`, { ifAvailable: true }, (lock) => (lock ? new Promise((done) => ok(done)) : ok(null))); }) : () => {};
  if (!free) return null;
  const workers = [], left = rec.slots.filter((s) => ['pending', 'claimed', 'failed'].includes(s.state));
  let end, full = false, wake = null;
  const over = new Promise((ok) => { end = ok; });
  for (const s of left) Object.assign(s, { state: 'pending', day: undefined, odds: undefined });
  Object.assign(rec, { status: 'running', error: undefined });
  const keep = () => save(rec).catch(() => { full = true; });
  // A phone that turns its screen off stops the games.
  const awake = () => { if (!document.hidden) navigator.wakeLock?.request('screen').then((w) => { if (rec.status === 'running') wake = w; else w.release(); }).catch(() => {}); };
  awake(); document.addEventListener('visibilitychange', awake);
  const finish = async (status, error) => {
    if (rec.status !== 'running') return;
    Object.assign(rec, { status, finished: Date.now() / 1000, ...(error ? { error } : {}) });
    for (const w of workers) w.terminate();
    for (const s of rec.slots) if (s.state === 'claimed' || (s.state === 'pending' && status === 'cancelled')) s.state = status === 'cancelled' ? 'cancelled' : 'pending';
    document.removeEventListener('visibilitychange', awake); wake?.release().catch(() => {});
    await keep(); free(); changed(rec); end();
  };
  const start = (tries = {}) => {
    const w = new Worker(new URL('./local-playtest-worker.js', import.meta.url), { type: 'module' });
    let s = null;
    workers.push(w);
    const next = () => {
      s = rec.slots.find((x) => x.state === 'pending');
      if (!s) { w.terminate(); workers.splice(workers.indexOf(w), 1); if (!workers.length) finish('done'); return; }
      s.state = 'claimed';
      w.postMessage({ id: rec.id, n: s.n, map: rec.board, mapName: rec.map.name, cos: rec.cos, teams: teamsOf(rec), bots: pairOf(rec, s).map((b) => b.id), labels: pairOf(rec, s).map((b) => b.label), ...rec.rules, seed: s.luck, openings: rec.openings });
    };
    // A game that broke (out of memory, say) is played once more, in a new worker.
    const broke = () => {
      if (rec.status !== 'running' || !s) return;
      const again = !tries[s.n];
      tries[s.n] = 1; s.state = again ? 'pending' : 'failed'; s = null;
      w.terminate(); workers.splice(workers.indexOf(w), 1);
      start(tries); changed(rec);
    };
    w.onerror = (e) => { e.preventDefault?.(); if (s?.day) broke(); else finish('stopped', 'The games couldn’t be loaded. Check your connection.'); };
    w.onmessage = async ({ data: d }) => {
      if (rec.status !== 'running') return;
      if (d.error) { if (d.step === 'load') finish('stopped', 'The games couldn’t be loaded. Check your connection.'); else broke(); return; }
      if (!d.done) { s.day = d.day; s.odds = d.odds; changed(rec, true); return; }
      const mine = s;
      Object.assign(mine, { state: d.fault ? 'fault' : 'done', stats: d.stats, fault: d.fault, day: undefined, odds: undefined });
      mine.kept = await tx('games', 'readwrite', (g) => { g.put(d.game, `${rec.id}/${mine.n}`); }).then(() => true, () => { full = true; return false; });
      rec.report = report(rec, { kind: kinds });
      if (rec.mix && rec.report) rec.report.pairings = pairings(rec);
      await keep();
      if (rec.status !== 'running') return;
      if (full) rec.error = 'This browser’s storage is full or off, so some of this won’t be kept.';
      next(); changed(rec);
    };
    next();
  };
  for (let i = 0, n = Math.min(lanes(), left.length); i < n; i++) start();
  if (!left.length) finish('done');
  await keep(); changed(rec);
  return { over, cancel: () => finish('cancelled') };
}
/** Whether a tab is playing it now. */
export const playing = async (id) => !!navigator.locks && (await navigator.locks.query()).held.some((l) => l.name === `playtest-${id}`);
