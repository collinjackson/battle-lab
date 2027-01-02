// The bot tutorial and its free play (/bots/tutorial; docs/workshop.md): the editor, the compiler (workshop-compile.js) and the
// games (workshop-play.js), both in workers, and libaw's viewer for the board. The code is kept in this
// browser's storage and sent nowhere.
import { mountControls, initTheme, setTheme, initLook, initMenu, initSound, playRotation } from './controls.js';
import { viewerParams } from './arena-game.js';
import { OPPONENTS, MAPS, AWBW } from './workshop-foes.js';
import { LESSONS } from './workshop-lessons.js';
import { KEY, makeStore } from './workshop-store.js';
import { changed, compareBots } from './workshop-compare.js';
import { testReport, toWatch } from './workshop-report.js';
import { botIn, promptFor, retryFor, showCompare } from './workshop-answer.js';
import { mountWays } from './workshop-kit.js';
import { makeEditor, listNames } from './workshop-editor.js';
import { oldNames } from './workshop-names.js';

const $ = (id) => document.getElementById(id), GAMES = 20;
const el = (tag, props = {}, ...kids) => { const e = Object.assign(document.createElement(tag), props); e.append(...kids); return e; };
const store = makeStore(() => localStorage), timeOf = (at) => new Date(at).toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' });
let place = 'free', lesson = null;   // where the reader is: a lesson, or free play

mountControls(); initTheme();
const closeMenu = initMenu();
const look = initLook(() => { if (shown) showBoard(shown, { keep: true }); });
const { sound } = initSound({ boardTheme: (force) => playRotation(sound, force) });
addEventListener('storage', (e) => { if (e.key === 'battle-lab-theme') setTheme(e.newValue || 'auto'); });

// ---- The editor ----
const names = fetch('/workshop/lib/names.json').then((r) => { if (!r.ok) throw new Error(`names.json: ${r.status}`); return r.json(); });
const ed = makeEditor($('editor'), { label: 'Your bot’s code', names, onPaste, onRun: () => $('play').click(), onChange() { clearTimeout(saveTimer); saveTimer = setTimeout(save, 400); checkSoon(); } });
$('uses').addEventListener('toggle', () => names.then((n) => listNames($('names'), n)).catch(() => {}), { once: true });
let saveTimer = null;
function save() {
  clearTimeout(saveTimer); saveTimer = null;
  if (place !== 'free' && store.code(place) == null && ed.value === lesson.before) return;   // nothing changed yet
  $('saved').textContent = store.save(place, ed.value) ? `Saved in this browser at ${timeOf(Date.now())}.` : 'This browser won’t save it. Download a backup.';
}
/** Replaces the code. What was there is kept under Earlier versions, unless it's one of ours. */
function setCode(code, why) {
  if (ed.value !== code && !ours.has(ed.value)) store.keep(ed.value, why);
  ed.replace(code); bad = []; $('errors').replaceChildren(); save(); versions(); checkSoon();
}
const ours = new Set(LESSONS.flatMap((l) => [l.before, l.after]));   // and the example
function versions() {
  const all = store.versions();
  $('versions').hidden = !all.length;
  $('versions').replaceChildren(el('option', { value: '', textContent: 'Earlier versions' }), ...all.map((v, i) => el('option', { value: i, textContent: `${new Date(v.at).toLocaleDateString([], { month: 'short', day: 'numeric' })}, ${timeOf(v.at)}: ${v.why}` })));
}
$('versions').onchange = () => { const v = store.versions()[$('versions').value]; if (v && !running) setCode(v.code, 'before an earlier version'); $('versions').value = ''; };
addEventListener('pagehide', () => { if (saveTimer) save(); });
// The same page in another tab: this one takes its text, unless it has changes of its own on the way.
addEventListener('storage', (e) => { if (e.key !== KEY || saveTimer) return; const c = store.code(place); versions(); steps(); if (c != null && c !== ed.value) { ed.value = c; checkSoon(); $('saved').textContent = 'Updated from your other tab.'; } });

// ---- The workers ----
function worker(url) {
  const w = new Worker(url, { type: 'module' }), waits = new Map(); let n = 0, ready, failed;
  const up = new Promise((ok, no) => { ready = ok; failed = no; });
  up.catch(() => {});
  w.onmessage = ({ data }) => {
    if (data.ready) return ready();
    const x = waits.get(data.id);
    if (data.progress) return x?.onProgress?.(data.progress);
    waits.delete(data.id); data.error ? x?.no(new Error(data.error)) : x?.ok(data);
  };
  w.onerror = (e) => { const err = new Error(e.message || 'The page couldn’t load all of its files. Reload to try again.'); failed(err); for (const x of waits.values()) x.no(err); waits.clear(); };
  return { up, end() { w.terminate(); const e = new Error('stopped'); failed(e); for (const x of waits.values()) x.no(e); waits.clear(); },
    async ask(msg, onProgress) { await up; return new Promise((ok, no) => { const id = ++n; waits.set(id, { ok, no, onProgress }); w.postMessage({ ...msg, id }); }); } };
}
const marks = {}; window.__workshop = marks;   // times, for the tests, and the editor: its text (set as if typed) and the cursor's line
marks.editor = { get value() { return ed.value; }, set value(code) { ed.replace(code); clearTimeout(saveTimer); saveTimer = setTimeout(save, 400); checkSoon(); }, get line() { return ed.line; }, get full() { return ed.full; } };
const t0 = performance.now();
let compiler = worker('/workshop-compile.js'), player = worker('/workshop-play.js');

// A long test is split over a few workers, which are started the first time and then kept. The games don't depend on each other.
let more = [];
const HANDS = Math.max(1, Math.min(4, Math.floor((navigator.hardwareConcurrency || 2) / 2)));
async function playTest(msg, long, onProgress) {   // msg.games: how many
  const n = long ? HANDS : 1;
  while (more.length < n - 1) more.push(worker('/workshop-play.js'));
  const t = performance.now();
  const parts = await Promise.all([player, ...more.slice(0, n - 1)].map((w, from) => w.ask({ ...msg, job: 'test', from, by: n }, onProgress)));
  return { games: parts.flatMap((p) => p.games).sort((a, b) => a.n - b.n), ms: performance.now() - t, work: parts.reduce((s, p) => s + p.ms, 0) };
}

/** Code can keep the compiler busy for ever (a generic function that calls itself with a new type). Then a new worker takes over. */
async function compileIn(msg) {
  const w = compiler; let timer;
  await w.up;
  const late = new Promise((ok) => { timer = setTimeout(() => { if (compiler === w) newCompiler(); ok({ errors: [{ line: null, text: 'The compiler took too long, so it was stopped.' }] }); }, COMPILE_MS); });
  try { return await Promise.race([w.ask(msg), late]); } finally { clearTimeout(timer); }
}
const COMPILE_MS = 30000;
function newCompiler() { const w = compiler; compiler = worker('/workshop-compile.js'); w.end(); }
let built = null, compiling = null;   // {code, wasm, map}; the compile on its way, {code, done}
function compile(code) {
  if (compiling?.code === code) return compiling.done;
  const mine = { code, done: compileIn({ code }).finally(() => { if (compiling === mine) compiling = null; }) };
  return (compiling = mine).done;
}
async function build() {
  const code = ed.value;
  if (built?.code === code) return built;
  const r = await compile(code);
  if (r.errors) { const e = new Error('compile'); e.list = r.errors; throw e; }
  marks.compile = r.ms;
  return (built = { code, wasm: r.wasm, map: r.map });
}
/** Once typing stops, the code is compiled: mistakes get underlined, and Play has its module ready. */
let checkTimer = null;
function checkSoon() { clearTimeout(checkTimer); checkTimer = setTimeout(check, 600); }
async function check() {
  const code = ed.value, listed = $('errors').children.length > 0; let list = [];
  if (running) return;
  if (compiling) return checkSoon();   // one at a time
  try { await build(); } catch (e) { if (!e.list) return; list = e.list; }
  if (running || code !== ed.value) return;
  bad = [];
  if (listed) problems('errors', list); else { bad = list; ed.problems(bad); }
}

// ---- Problems ----
let bad = [];   // the ones with a line, underlined in the editor
const goLine = (n) => { tab('code'); ed.goLine(n); };
function problems(at, list) {
  $(at).replaceChildren(...list.slice(0, 8).map((p) => {
    const li = el('li');
    if (p.line) { li.append(el('button', { type: 'button', textContent: `Line ${p.line}`, onclick: () => goLine(p.line) })); }
    if (p.line) li.append(': ');
    li.append(p.text + (p.times > 1 ? ` (${p.times} times, first on day ${p.day})` : p.day ? ` (day ${p.day})` : ''));
    return li;
  }));
  if (list.length > 8) $(at).append(el('li', { textContent: `${list.length - 8} more.` }));
  bad = [...bad, ...list]; ed.problems(bad);
}
const gather = (list) => { const m = new Map(); for (const p of list) { const k = `${p.line} ${p.text}`, x = m.get(k); if (x) x.times++; else m.set(k, { ...p, times: 1 }); } return [...m.values()]; };

// ---- The board ----
let shown = null, frame = null, G = null, blob = null, seq = 0, speed = 2;
function showBoard(story, { keep = false, go = false } = {}) {
  const my = ++seq, at = keep && G ? G.info().index : 0, t = performance.now();
  shown = story; G = null;
  if (blob) URL.revokeObjectURL(blob);
  blob = URL.createObjectURL(new Blob([story], { type: 'application/json' }));
  const p = viewerParams({ ...look, ghost: false }, blob, getComputedStyle($('board')).backgroundColor);
  const f = el('iframe', { title: 'The game', src: `/libaw/web/replay.html?${p}` });
  f.onload = () => f.contentDocument?.addEventListener('pointerdown', closeMenu);
  frame?.remove(); frame = f; $('board').append(f);
  const wait = setInterval(() => {
    const w = f.contentWindow;
    if (my !== seq) return clearInterval(wait);
    if (!w?.__game?.info || !w.__replay?.ready) return;
    clearInterval(wait);
    G = w.__game; G.speed = speed; w.addEventListener('libaw-game', boardUI);
    if (at) G.go(G.game.at(at));
    $('ctl').hidden = G.game.total < 2;
    boardUI(); marks.board = performance.now() - t;
    if (go) G.play();
  }, 50);
}
function boardUI() {
  if (!G) return;
  const i = G.info();
  $('scrub').max = G.game.total - 1; $('scrub').value = i.index;
  $('at').textContent = `Day ${i.day}, ${i.name}`;
  $('pp').textContent = G.playing ? 'Pause' : 'Watch';
}
const withGame = (f) => () => { if (G) { f(G); boardUI(); } };
$('pp').onclick = withGame((g) => { if (!g.playing && g.info().index >= g.game.total - 1) g.go(g.game.first()); g.play(); });
$('pb').onclick = withGame((g) => { g.stop?.(); g.prev(); });
$('pn').onclick = withGame((g) => { g.stop?.(); g.next(); });
$('scrub').oninput = withGame((g) => { g.stop?.(); g.go(g.game.at(Number($('scrub').value))); });
$('speed').onclick = () => { speed = speed >= 8 ? 1 : speed * 2; $('speed').textContent = `${speed}×`; if (G) { const on = G.playing; if (on) G.stop(); G.speed = speed; if (on) G.play(); } };

// The board is drawn on the page's own background, so a change of theme, here or in the system's settings, draws it again.
{
  const shade = () => getComputedStyle($('board')).backgroundColor;
  let was = shade();
  const check = () => { if (shade() !== was) { was = shade(); if (shown) showBoard(shown, { keep: true }); } };
  new MutationObserver(check).observe(document.documentElement, { attributes: true });
  matchMedia('(prefers-color-scheme: dark)').addEventListener('change', check);
}

// ---- Playing ----
let running = false, cancelled = false, lastN = 0, results = null;
const NAME = () => $('opp').selectedOptions[0].textContent;
const options = (list) => list.map((o) => el('option', { value: o.id, textContent: o.name }));
$('opp').append(...options(OPPONENTS));
const inOurs = (on) => MAPS.find((m) => m.id === on), DRAFT = 'battle-lab-editor';   // the map editor's own key (web/editor.js)
/** The menu: ours, some of AWBW's (workshop-foes.js), the others this browser used, and a way to more. */
function mapMenu(on = $('map').value) {
  $('ask').hidden = !!lesson;
  const v = store.get(), known = (a) => (Array.isArray(a) ? a.filter((m) => Number.isInteger(m?.id) && typeof m.name === 'string') : []), mine = known(v.maps).filter((m) => !AWBW.some((l) => l.id === m.id));
  const opt = (m) => el('option', { value: m.id, textContent: m.name, hidden: !!m.lesson }), group = (label, ...o) => (o.length ? [el('optgroup', { label }, ...o)] : []);
  $('map').replaceChildren(...MAPS.map(opt), ...group('AWBW maps', ...AWBW.map(opt)), ...group('Your maps', ...mine.map(opt), ...(on === 'draft' || v.map === 'draft' ? [el('option', { value: 'draft', textContent: 'Map editor draft' })] : [])), el('option', { value: 'other', textContent: 'Another map…' }));
  $('map').value = on;
  if (!$('map').value) $('map').value = MAPS[0].id;
}
let tables = null;   // what it takes to read an AWBW map, loaded with the first one
const loaded = new Map();   // number -> {text, libaw, name, author}
async function mapInfo(id) {
  const url = `/playtest/api/map?m=${id}&full=1`;
  let box = null, kept = null;
  try { box = await caches.open('battle-lab-maps'); kept = await (await box.match(url))?.json(); } catch {}
  if (kept && Date.now() - kept.at < 86400_000) return kept;   // its author may change a map
  try {
    const r = await fetch(url), d = await r.json().catch(() => ({}));
    if (r.status === 401) throw new Error('Battle Lab doesn’t have this map yet. Load it once under Playtest, signed in, and then it opens here too.');
    if (!r.ok || !d.local?.map) throw new Error(d.error ?? 'That map can’t be loaded now. Try again later.');
    d.at = Date.now(); await box?.put(url, new Response(JSON.stringify(d))).catch(() => {});
    return d;
  } catch (e) { if (kept) return kept; throw e instanceof TypeError ? new Error('Battle Lab can’t be reached, so that map can’t be loaded.') : e; }
}
/** The map to play on: {on} for ours, and with its text for the others. */
async function mapFor(on) {
  if (inOurs(on)) return { on };
  if (loaded.has(on) && on !== 'draft') return { on, mapText: loaded.get(on).text };
  const json = (f) => fetch(f).then((r) => { if (!r.ok) throw new Error(`${f}: ${r.status}`); return r.json(); });
  tables ??= Promise.all([import('./workshop-maps.js'), json('/libaw/data/terrain.json'), json('/libaw/web/assets/terrain-map.json'), json('/libaw/data/units.json'), import('/libaw/web/js/art.js')]).catch((e) => { tables = null; throw e; });
  const [W, terrain, tmap, units, { AWBW_COUNTRIES }] = await tables, cat = W.catalog(terrain, tmap, AWBW_COUNTRIES);
  let map, name, author = '';
  if (on === 'draft') {
    let text = null; try { text = localStorage.getItem(DRAFT); } catch {}
    map = W.fromDraft(cat, text, units); name = map?.name || 'Your map';
    if (!map) throw new Error('There’s no map with two armies in this browser’s map editor.');
  } else {
    const d = await mapInfo(on);
    if (d.local.problem) throw new Error(d.local.problem);
    map = W.fromInfo(cat, d.local.map, units); name = d.name || `Map ${on}`; author = d.author ?? '';
  }
  const text = W.playable(cat, map, units);
  loaded.set(on, { text, name, author, ...JSON.parse(text).libaw });
  return { on, mapText: text };
}
const mapName = (on) => inOurs(on)?.name ?? loaded.get(on)?.name ?? $('map').selectedOptions[0]?.textContent;
const pace = () => { const p = store.get().pace; return p > 0.05 && p < 50 ? p : 1; };   // this machine's time over workshop-bots.js's
const took = (opponent = $('opp').value, on = $('map').value) => `${opponent}:${on}`;
/** A game's time here: as it was the last time, or a guess from the map's size. */
function gameMs(opponent, on) {
  const o = OPPONENTS.find((x) => x.id === opponent), i = MAPS.findIndex((m) => m.id === on), was = store.get().took?.[took(opponent, on)];
  return was > 0 ? was : (i >= 0 ? o.ms[i] : o.big * ((loaded.get(on)?.tiles ?? 420) / 420) ** 1.3) * pace();
}
const estimate = () => gameMs($('opp').value, $('map').value);
/** How many games a test has: twenty, or as many pairs as take about a minute. */
const many = () => Math.max(2, Math.min(GAMES, 2 * Math.floor(60000 * HANDS / estimate() / 2)));
const total = () => { const all = estimate() * many(); return all > 1000 ? all / HANDS : all; };
const secs = (ms) => (ms < 1000 ? 'under a second' : ms < 90000 ? `about ${Math.round(ms / 1000)} s` : `about ${Math.round(ms / 60000)} min`);
function about() {
  const o = OPPONENTS[$('opp').selectedIndex], on = $('map').value, m = inOurs(on) ?? loaded.get(on), link = (href, textContent) => el('a', { href, textContent, target: '_blank', rel: 'noopener' });
  $('about').replaceChildren(`${o.name} by ${o.by}: `, link(`/workshop/bots/${o.id}-LICENSE.txt`, o.license), ', ', link(o.source, 'source'), '. ', ...(m ? [/^\d/.test(on) ? link(`https://awbw.amarriner.com/prevmaps.php?maps_id=${on}`, m.name) : m.name, `${m.author ? ` by ${m.author}` : ''}: ${m.size}.${m.seams ? ' Its Pipe Seams can’t be broken here.' : ''} `] : []), `Working out one game takes ${secs(estimate())}, ${many()} take ${secs(total())}.`);
  $('test').textContent = `Test ${many()} games`;
}
function busy(text) { running = !!text; $('busy').textContent = text || ''; $('stop').hidden = !running; for (const b of ['copy', 'paste', 'keep', 'back', 'retry', 'folder', 'open-bot', 'way-wasm']) if ($(b)) $(b).disabled = running; for (const b of ['play', 'test', 'wasm', 'reset', 'load', 'versions', 'show']) $(b).disabled = running; for (const b of ['opp', 'map']) $(b).disabled = running || !!lesson; for (const b of $('steps').children) b.disabled = running; for (const b of $('tests').querySelectorAll('button')) b.disabled = running; }
function tab(t) { $('ws').dataset.tab = t; for (const x of ['code', 'game']) $(`tab-${x}`).setAttribute('aria-selected', String(x === t)); }
$('tab-code').onclick = () => tab('code'); $('tab-game').onclick = () => tab('game');

const fuelText = (g) => { const pc = g.most / 2e7; return `Its longest decision used ${pc < 0.1 ? 'under 0.1' : pc.toFixed(1)}% of the instructions allowed.`; };
function resultText(g, other) {
  const d = g.day;
  return g.outcome === 'win' ? `Your bot won on day ${d}.` : g.outcome === 'loss' ? `${other} won on day ${d}.` : g.outcome === 'draw' ? 'A draw: nobody had won by the end of day 30.' : 'The game stopped.';
}
const startText = (g) => `Game ${g.n + 1}: your bot moves ${g.seat ? 'second' : 'first'}${g.extra.length ? `, and each side starts with ${listed(g.extra)}` : ''}.${g.even ? ' The side that moves second has one more Infantry.' : ''}`;
const listed = (a) => { const n = new Map(); for (const x of a) n.set(x, (n.get(x) ?? 0) + 1); const s = [...n].map(([k, c]) => `${c} ${k}${c > 1 && !/(Infantry|Mech)$/.test(k) ? (k === 'Artillery' ? '' : 's') : ''}`); return s.length > 1 ? `${s.slice(0, -1).join(', ')} and ${s.at(-1)}` : s[0]; };

async function run(label, f) {
  if (running) return;
  clearTimeout(checkTimer); bad = []; ed.problems(bad); $('errors').replaceChildren(); save();
  busy(label); cancelled = false;
  try {
    const b = await build();
    if (cancelled) throw new Error('stopped');
    await f(b); busy('');
  } catch (e) {
    busy('');
    if (e.message === 'stopped') { $('busy').textContent = 'Stopped.'; return; }
    tab('code'); problems('errors', e.list ?? [{ line: null, text: e.message }]);
  }
}
/** Finds the line of a crash the optimized code can't name. Every game comes out the same again, so it's replayed. */
async function locate(b, list, n, opponent, on) {
  const lost = list.find((p) => p.kind === 2);
  if (!lost) return;
  try {
    const d = await compileIn({ code: b.code, debug: true });
    const { line } = d.wasm ? await player.ask({ job: 'where', wasm: d.wasm, map: d.map, opponent, ...await mapFor(on), n, name: 'Your bot' }) : {};
    if (line) for (const p of list) if (p.kind === 2 && p.text === lost.text && (!p.line || p === lost)) p.line = line;
  } catch (e) { if (e.message === 'stopped') throw e; }
}
function play(n = lastN) {
  const t = performance.now(), opponent = $('opp').value, on = $('map').value, other = NAME();
  return run('Playing…', async (b) => {
    const { game: g, ms } = await player.ask({ job: 'play', wasm: b.wasm, map: b.map, opponent, ...await mapFor(on), n, name: 'Your bot' });
    await locate(b, g.problems, n, opponent, on);
    if (!store.get().took?.[took()] && !g.stopped) { store.patch({ took: { ...store.get().took, [took()]: ms } }); about(); }   // a better guess than the map's size
    lastN = n; marks.game = ms; marks.playClick = performance.now() - t;
    tab('game'); showBoard(g.story, { go: true });
    const bugs = gather(g.problems), list = el('ul', { className: 'probs', id: 'bugs' });
    $('result').replaceChildren(el('p', { className: `say ${g.outcome}`, textContent: resultText(g, other) }), el('p', { className: 'muted', textContent: `${startText(g)} ${fuelText(g)}` }), list);
    if (g.fuel > 1e12) bugs.push({ line: null, text: 'It used more than 1 trillion instructions in this game. In rated games that loses the game.' });
    if (!g.moves && !bugs.length) bugs.push({ line: null, text: 'Your bot never did anything: nothing scored above 0.' });
    problems('bugs', bugs);
    if (g.stopped) list.append(el('li', { textContent: 'The game stopped there. In a rated game, only that turn would end.' }));
    else if (bugs.some((p) => p.day)) list.append(el('li', { textContent: 'Each time, its turn ended there.' }));
    if (g.logs.length) $('result').append(el('div', { className: 'log', textContent: g.logs.map((l) => l.text.split('\n').map((x) => `Day ${l.day}: ${x}`).join('\n')).join('\n') }));
    if (lesson) outcome(g, n);
    for (const c of $('tests').querySelectorAll('.grid20 button')) c.setAttribute('aria-pressed', String(Number(c.dataset.n) === n));
  });
}
function test() {
  const opponent = $('opp').value, on = $('map').value, other = NAME(), N = many(), before = results?.opponent === opponent && results.on === on && results.N === N ? results : null;
  return run(`Playing ${N} games…`, async (b) => {
    const cells = Array.from({ length: N }, (_, n) => el('button', { type: 'button', textContent: '·', title: `Watch game ${n + 1}`, disabled: true, onclick: () => play(n) }));
    cells.forEach((c, n) => { c.dataset.n = n; });
    const say = el('p', { className: 'say', textContent: `Against ${other} on ${mapName(on)}` }), note = el('p', { className: 'muted' }), list = el('ul', { className: 'probs', id: 'test-bugs' });
    tab('game');
    $('tests').replaceChildren(say, el('div', { className: 'grid20' }, ...cells), note, list);
    let done = 0;
    const { games, ms, work } = await playTest({ wasm: b.wasm, map: b.map, opponent, ...await mapFor(on), games: N, name: 'Your bot' }, estimate() * N > 1000, (g) => {
      $('busy').textContent = `Played ${++done} of ${N}…`;
      const c = cells[g.n]; c.className = g.outcome; c.textContent = { win: 'Won', loss: 'Lost', draw: 'Draw', stopped: 'Stop' }[g.outcome]; c.setAttribute('aria-label', `Game ${g.n + 1}: ${c.textContent}. Watch it.`);
    });
    marks.test = ms;
    if (games.length === N) { const v = store.get(), each = work / N; store.patch({ took: { ...v.took, [took()]: each }, ...(v.took?.[took()] ? {} : { pace: pace() * each / estimate() }) }); about(); }
    const won = games.filter((g) => g.outcome === 'win').length, drew = games.filter((g) => g.outcome === 'draw').length, whole = games.length === N;
    say.textContent = whole ? `Won ${won} of ${N} against ${other} on ${mapName(on)} (${Math.round(won / N * 100)}%)${drew ? `, with ${drew} draw${drew > 1 ? 's' : ''}` : ''}` : `Stopped after ${games.length} game${games.length > 1 ? 's' : ''}`;
    note.textContent = `Pick a game to watch it.${before && whole ? ` The test before this one won ${before.won}.` : ''} ${{ 2: 'One start', 4: 'Two starts', 20: 'Ten starts' }[N] ?? `${N / 2} starts`}, each played first and second. The same code always gets the same result.`;
    if (whole) results = { opponent, on, won, N };
    if (whole) played = { code: b.code, opponent, on, games };
    if (whole && won * 2 > N) $('tests').append(el('div', { className: 'bar' }, el('button', { type: 'button', className: 'btn go', id: 'won-add', textContent: 'Add it to Battle Lab', onclick: () => ways.show('add') })));
    const first = games.find((g) => g.problems.some((p) => p.kind === 2));
    if (first) await locate(b, first.problems, first.n, opponent, on);
    problems('test-bugs', gather(games.flatMap((g) => g.problems)));
  });
}
// ---- Copy for AI, and its answer ----
let played = null, prompt = null;   // the last test; a prompt that's ready when the browser wants another press to copy it
/** The last games as text: the test's, and a lost one in a few lines. Plays them first if the code, the opponent or the map has changed. */
async function report(b) {
  const opponent = $('opp').value, on = $('map').value, m = await mapFor(on), job = { wasm: b.wasm, map: b.map, opponent, ...m, name: 'Your bot' };
  if (!(played?.code === b.code && played.opponent === opponent && played.on === on)) {
    let done = 0; const N = many(), { games } = await playTest({ ...job, games: N }, estimate() * N > 1000, () => { $('busy').textContent = `Played ${++done} of ${N}…`; });
    const first = games.find((g) => g.problems.some((p) => p.kind === 2));
    if (first) await locate(b, first.problems, first.n, opponent, on);
    played = { code: b.code, opponent, on, games };
  }
  const stories = []; for (const n of toWatch(played.games)) stories.push((await player.ask({ job: 'play', ...job, n })).game);
  return testReport({ games: played.games, opponent: NAME(), map: mapName(on), stories });
}
const guideText = async (code) => {
  const [text, data] = await Promise.all([fetch('/workshop/lib/guide.txt').then((r) => { if (!r.ok) throw new Error('The prompt can’t be loaded.'); return r.text(); }), names]), old = oldNames(data, code);
  return old.length ? `${text.trimEnd()}\n\n# Older names in this bot\nThey still work.\n${old.map((t) => `- ${t}`).join('\n')}\n` : text;
};
async function copyPrompt() {
  const ok = await navigator.clipboard.writeText(prompt.text).then(() => true, () => false);
  $('ask-note').textContent = ok ? 'Copied. Paste it into your AI, and bring its answer back here.' : 'The prompt is ready. Press Copy for AI again.';
}
$('copy').onclick = async () => {
  const now = `${$('opp').value} ${$('map').value} ${ed.value}`;
  if (prompt?.now === now) return copyPrompt();
  await run('Playing the games it will see…', async (b) => {
    const guide = await guideText(b.code);
    prompt = { now, text: promptFor({ guide, code: b.code, report: await report(b), opponent: NAME(), map: mapName($('map').value) }) };
    await copyPrompt();
  });
};
/** New code from anywhere: it goes in the editor, the old is kept, and both play the same games. */
function tryCode(code, why) {
  const old = ed.value, opponent = $('opp').value, on = $('map').value, back = () => setCode(old, 'before going back'), box = (r, o = {}) => { showCompare($('compare'), r, { where: `Against ${NAME()} on ${mapName(on)}.`, onBack: back, ...o }); for (const x of ['keep', 'back']) if ($(x)) $(x).disabled = running; };
  if (code.trim() === old.trim()) { $('ask-note').textContent = 'That’s the code you have already.'; return; }
  setCode(code, why); box(null, { text: 'The new code is in the editor.' });
  return run('Playing old against new…', async (b) => {
    const N = many(), m = await mapFor(on), before = await compileIn({ code: old });
    if (before.errors) { box(null, { text: 'The new code compiles. The code before didn’t, so there’s nothing to compare.', onKeep() {} }); return; }
    box(null);
    const r = await compareBots({ compile: async (c) => (c === old ? before : b), test: (x, _, step) => playTest({ wasm: x.wasm, map: x.map, opponent, ...m, games: N, name: 'Your bot' }, estimate() * N > 1000, step) },
      old, code, { opponent, on }, ({ side, done }) => { $('busy').textContent = `${side === 'old' ? 'Old' : 'New'} code: played ${done} of ${N}…`; });
    played = { code, opponent, on, games: r.new.games };
    let again = null;
    const { up, down } = changed(r);
    if (down > up) {     // written now, so that the button can copy at once
      const lost = r.new.games.find((g, i) => g.outcome === 'loss' && r.old.games[i]?.outcome !== 'loss') ?? r.new.games.find((g) => g.outcome !== 'win');
      const guide = await guideText(old).catch(() => null), game = guide && lost && (await player.ask({ job: 'play', wasm: b.wasm, map: b.map, opponent, ...m, name: 'Your bot', n: lost.n })).game;
      if (guide) again = retryFor({ guide, was: old, now: code, r, report: testReport({ games: r.new.games, opponent: NAME(), map: mapName(on), stories: game ? [game] : [] }), opponent: NAME(), map: mapName(on) });
    }
    box(r, { onKeep() {}, ...(again ? { async onRetry() {
      if (!await navigator.clipboard.writeText(again).then(() => true, () => false)) { $('retry').textContent = 'Press again to copy'; return; }
      $('back').click(); $('ask-note').textContent = 'Copied. Your code before the change is back. Paste the result into your AI, and bring its answer here.';
    } } : {}) });
    problems('errors', gather(r.new.games.flatMap((g) => g.problems)));
  });
}
function pasted(text) {
  const code = botIn(text);
  if (code) tryCode(code, 'before pasted code'); else $('ask-note').textContent = 'There’s no whole bot in that. Ask for the complete file.';
}
$('paste').onclick = async () => { const text = await navigator.clipboard.readText().catch(() => null); if (text == null) { $('ask-note').textContent = 'This browser doesn’t let the page read the clipboard. Paste into the editor instead.'; ed.focus(); } else pasted(text); };
// A whole bot pasted into the editor takes the place of all that's there: two score() functions wouldn't compile.
function onPaste(text) { if (lesson || running || !ed.value.trim() || !botIn(text)) return false; pasted(text); return true; }

$('play').onclick = () => play(); $('test').onclick = test;
$('stop').onclick = () => {
  // A worker in the middle of a loop can only be ended; its files are in the browser's cache by now.
  cancelled = true; for (const w of [player, ...more]) w.end();
  more = []; player = worker('/workshop-play.js');
  if (compiling) newCompiler();
};
const startBoard = () => { const on = $('map').value; return Promise.all([mapFor(on), player.up]).then(([m]) => player.ask({ job: 'start', ...m })).then((r) => { if (on === $('map').value && !running) showBoard(r.story); }).catch(() => {}); };
$('opp').onchange = () => { store.patch({ opponent: $('opp').value }); about(); };
/** The board of the map that the menu names, loaded first if it's new here. */
function startHere() { if (inOurs($('map').value)) startBoard(); else toMap($('map').value).then((ok) => { if (!ok && place === 'free') startBoard(); }); }
/** Goes to a map, or stays on the one before and says why it can't. */
async function toMap(on) {
  const was = store.get().map, m = ++asked;
  $('map-note').textContent = inOurs(on) ? '' : 'Loading the map…';
  try { await mapFor(on); } catch (e) { if (m === asked) { $('map-note').textContent = e.message; mapMenu(inOurs(was) || loaded.has(was) ? was : MAPS[0].id); about(); } return false; }
  if (m !== asked || lesson || running) return false;
  const v = store.get(), { name, author } = loaded.get(on) ?? {}, listed = [AWBW, v.maps].some((a) => a?.some?.((x) => String(x.id) === on));
  store.patch({ map: on, ...(/^\d/.test(on) && !listed ? { maps: [{ id: Number(on), name, author }, ...(v.maps ?? [])].slice(0, 8) } : {}) });
  $('map-note').textContent = ''; $('other').hidden = true; mapMenu(on);
  lastN = 0; $('result').replaceChildren(); $('tests').replaceChildren(); about(); startBoard();
  return true;
}
let asked = 0;
$('map').onchange = () => {
  const on = $('map').value;
  if (on !== 'other') { $('other').hidden = true; return toMap(on); }
  let draft = null; try { draft = localStorage.getItem(DRAFT); } catch {}
  asked++; $('map-note').textContent = ''; $('draft').hidden = !draft; $('other').hidden = false; mapMenu(store.get().map ?? MAPS[0].id); $('other-id').focus();
};
$('draft').onclick = () => toMap('draft');
$('other').onsubmit = async (e) => {
  e.preventDefault();
  const id = (await import('./workshop-maps.js')).mapIdOf($('other-id').value);
  if (!id) { $('map-note').textContent = 'That isn’t an AWBW map link or number.'; return; }
  if (await toMap(String(id))) $('other-id').value = '';
};
// ---- Files ----
function download(name, data, kind) { const a = el('a', { download: name, href: URL.createObjectURL(new Blob([data], { type: kind })) }); a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 10000); }
$('save').onclick = () => { save(); download('battle-lab-bot.ts', ed.value, 'text/plain'); };
$('load').onclick = () => $('file').click();
$('file').onchange = async () => {
  const f = $('file').files[0]; $('file').value = '';
  if (!f) return;
  if (f.size > 500_000) { problems('errors', [{ line: null, text: 'That file is too big to be a bot’s code.' }]); return; }
  setCode(await f.text(), `before ${f.name}`);
};
$('reset').onclick = () => setCode(lesson ? lesson.before : EXAMPLE, 'before starting over');
$('wasm').onclick = () => run('Compiling…', async (b) => download('battle-lab-bot.wasm', b.wasm, 'application/wasm'));
const EXAMPLE = LESSONS.at(-1).after;   // free play's code for somebody who has none yet

// ---- Lessons ----
/** Scrolls to the functions that the lesson added. */
function showNew() { const at = ed.value.indexOf(lesson.fresh.split('\n').find((l) => /^function/.test(l))); if (at < 0) return; tab('code'); ed.show(ed.value.slice(0, at).split('\n').length); $('editor').scrollIntoView({ block: 'nearest' }); }
/** Text with `code` in it, and *a name for the lines that are marked as new*, in their color. */
const rich = (t) => t.split('`').flatMap((x, i) => (i % 2 ? [el('code', { textContent: x })] : x.split('*').map((y, j) => (j % 2 ? el('button', { type: 'button', className: 'new', textContent: y, onclick: showNew }) : y))));
function steps() {
  const done = store.get().done ?? {};
  $('steps').replaceChildren(...[...LESSONS, { id: 'free', title: 'Free play' }].map((l, i) => {
    const b = el('button', { type: 'button', className: done[l.id] ? 'done' : '', textContent: l.id === 'free' ? l.title : String(i + 1), title: l.title, onclick: () => enter(l.id) });
    if (l.id !== 'free') b.setAttribute('aria-label', `Lesson ${i + 1}: ${l.title}${done[l.id] ? ' (done)' : ''}`);
    if (l.id === place) b.setAttribute('aria-current', 'step');
    return b;
  }), ...ways.buttons());
}
const ways = mountWays($('way'), { el, running: () => running, inLesson: () => !!lesson, steps, top: () => $('steps').scrollIntoView({ block: 'nearest' }),
  code: () => ed.value, opponent: () => $('opp').value, map: () => mapFor($('map').value), names: () => [NAME(), mapName($('map').value)],
  download, wasm: () => $('wasm').click(),
  async open(text) { if (lesson) await enter('free'); if (botIn(text)) tryCode(text.replace(/\r\n?/g, '\n'), 'before bot.ts'); else problems('errors', [{ line: null, text: 'That file has no score() function.' }]); } });
$('agent').onclick = () => ways.show('agent');
/** Lesson code that was saved before its functions moved from the library into the bot. What the lesson says wouldn't compile in it, so the lesson starts again. */
function outdated() {
  const was = lesson?.fresh && store.code(lesson.id), name = /function (\w+)/.exec(lesson?.fresh ?? '')?.[1];
  if (!lesson?.fresh || store.get().moved?.[lesson.id]) return;
  if (was != null && !new RegExp(`\\bfunction\\s+${name}\\b`).test(was)) { store.keep(was, `lesson ${LESSONS.indexOf(lesson) + 1}, from before it changed`); store.save(lesson.id, lesson.before); }
  store.patch({ moved: { ...store.get().moved, [lesson.id]: true } });
}
async function enter(id) {
  if (running) return;
  if (ed.value) save();
  place = LESSONS.some((l) => l.id === id) ? id : 'free'; lesson = LESSONS.find((l) => l.id === id) ?? null;
  store.patch({ place });
  outdated();
  const was = store.get(), code = store.code(place) ?? lesson?.before ?? EXAMPLE;
  ed.value = code; bad = []; checkSoon(); $('errors').replaceChildren(); $('result').replaceChildren(); $('tests').replaceChildren(); $('saved').textContent = '';
  ways.hide(); versions(); tab('code');
  $('opp').value = lesson?.opponent ?? ([...$('opp').options].some((o) => o.value === was.opponent) ? was.opponent : 'greedy');
  const on = lesson?.on ?? (inOurs(was.map) && !inOurs(was.map).lesson ? was.map : inOurs(was.map) ? MAPS[0].id : was.map ?? MAPS[0].id);
  asked++; $('other').hidden = true; $('map-note').textContent = ''; mapMenu(on);
  $('opp').disabled = $('map').disabled = !!lesson;
  lastN = lesson?.n ?? 0;
  $('lesson').hidden = !lesson; $('compare').hidden = true;
  $('reset').textContent = lesson ? 'Start over' : 'Back to the example';
  if (lesson) {
    $('lesson-title').textContent = `${LESSONS.indexOf(lesson) + 1}. ${lesson.title}`;
    $('lesson-text').replaceChildren(...rich(lesson.text));
    $('lesson-write').hidden = !lesson.write; $('lesson-write').textContent = lesson.write ?? '';
    $('show').hidden = lesson.after === lesson.before;
  }
  const at = /\blines? (\d+)(?: to (\d+))?/.exec(lesson?.text ?? '');   // the lines the lesson is about
  const range = (from, to) => Array.from({ length: to - from + 1 }, (_, i) => from + i), start = lesson?.fresh ? code.indexOf(lesson.fresh) : -1, first = code.slice(0, Math.max(0, start)).split('\n').length;
  if (at || start >= 0) ed.mark(at ? range(Number(at[1]), Number(at[2] ?? at[1])) : [], start < 0 ? [] : range(first, first + lesson.fresh.trimEnd().split('\n').length - 1));
  about();
  startHere();
}
/** What the lesson's game came to, and the way on. */
function outcome(g, n) {
  const i = LESSONS.indexOf(lesson), next = LESSONS[i + 1], won = n === lesson.n && (lesson.before === lesson.after ? !g.stopped : g.outcome === 'win'), box = el('div', { className: 'outcome' });
  if (won) {
    store.patch({ done: { ...store.get().done, [lesson.id]: true } }); steps();
    box.append(el('p', { textContent: lesson.done }), el('button', { type: 'button', className: 'btn go', id: 'next', textContent: next ? `Next: ${next.title}` : 'Take this bot to free play', onclick: async () => { await (next ? enter(next.id) : toFree()); $('steps').scrollIntoView({ block: 'nearest' }); } }));
    if (!next) box.append(el('button', { type: 'button', className: 'btn', id: 'done-add', textContent: 'Add it to Battle Lab', onclick: async () => { await toFree(); ways.show('add'); } }));
  } else if (n === lesson.n) box.append(el('p', { textContent: 'The lesson is done when your bot wins this game.' }), el('button', { type: 'button', className: 'btn', textContent: 'Back to the code', onclick: () => tab('code') }));
  else box.append(el('button', { type: 'button', className: 'btn', textContent: 'Back to the lesson’s game', onclick: () => play(lesson.n) }));
  $('result').querySelector('.say').after(box);
}
async function toFree() {
  const code = ed.value, was = store.code('free');
  if (was != null && was !== code && !ours.has(was)) store.keep(was, 'free play, before the tutorial’s bot');
  store.patch({ code, at: Date.now(), opponent: 'commanderwars-normal', map: 'skirmish' });
  await enter('free');
}
$('show').onclick = () => { if (!running) setCode(lesson.after, `lesson ${LESSONS.indexOf(lesson) + 1}, before “Show me”`); };

// ---- Start ----
try {
  const at = store.get().place;
  await enter(/\/bots\/write$/.test(location.pathname) ? 'free' : at ?? LESSONS[0].id);
  marks.code = performance.now() - t0;
  await Promise.all([compiler.up, player.up]);
  marks.ready = performance.now();
  if (!running) busy('');
} catch (e) { $('busy').textContent = ''; problems('errors', [{ line: null, text: e.message }]); }
