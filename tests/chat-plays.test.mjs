// "Chat plays" (docs/chat-plays.md): what people type, the votes, the clock, Twitch's chat, and games on the real referee and bots (vendor/workshop, tools/vendor_workshop.sh).
//   PLAYWRIGHT=/path/to/playwright-core node --test tests/chat-plays.test.mjs     # with the page in a headless browser
import test from 'node:test';
import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { existsSync, readFileSync } from 'node:fs';
import { createServer } from 'node:net';
import { join, resolve } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { intentOf, match, keyOf, whyNot, say } from '../web/chat-plays-notation.js';
import { VoteCounter, Letters, LETTERS, KEEP } from '../web/chat-plays-vote.js';
import { Table, CLOCK } from '../web/chat-plays-table.js';
import { parse, listen, shownName } from '../web/chat-plays-twitch.js';
import { ChatGame, browserBot, nextOf, mapInfo } from '../web/chat-plays-core.js';
import { referee, loadBot } from '../web/workshop-run.js';
import { Outside, read } from '../web/chat-plays-outside.js';
import { launch } from './playtest-browser.mjs';

const ROOT = resolve(fileURLToPath(import.meta.url), '../..'), V = join(ROOT, 'vendor'), skip = !existsSync(join(V, 'workshop/referee.wasm')) && 'run tools/vendor_workshop.sh';

const mv = (unit, from, to, then = 'wait', target = null, len = 2) => ({ kind: 'move', unit, from, to, then, target, len });
const ACTIONS = [{ kind: 'end' }, { kind: 'power', super: false }, { kind: 'build', unit: 'Tank', from: 'b2', to: 'b2' }, { kind: 'build', unit: 'Infantry', from: 'b2', to: 'b2' }, { kind: 'build', unit: 'Md.Tank', from: 'b2', to: 'b2' }, { kind: 'build', unit: 'Anti-Air', from: 'b2', to: 'b2' },
  mv('Tank', 'c4', 'c4', 'wait', null, 1), mv('Tank', 'c4', 'e5'), mv('Tank', 'c4', 'e5', 'attack', 'f5', 4), mv('Tank', 'c4', 'f4', 'attack', 'f5', 3), mv('Tank', 'c4', 'c10'), mv('Infantry', 'g7', 'g8'), mv('Infantry', 'g7', 'g8', 'capture'), mv('Infantry', 'g7', 'h7', 'load'), mv('APC', 'h7', 'h7', 'unload', 'h8', 1)]
  .map((a, i) => ({ i, ...a }));
const UNITS = { c4: { kind: 'Tank', mine: true }, f5: { kind: 'Recon', mine: false }, g7: { kind: 'Infantry', mine: true }, h7: { kind: 'APC', mine: true }, a1: { kind: 'Mech', mine: true, moved: true } };
const means = (text) => { const a = match(intentOf(text), ACTIONS); return a && keyOf(a); };

test('what people type', () => {
  for (const [key, ...texts] of [
    ['c4 e5', 'c4 e5', 'C4 E5', '!c4 e5', 'c4e5', 'c4-e5', 'c4 -> e5', 'c4 to e5', 'move c4 e5', 'tank c4 to e5 please', 'c 4 e 5', 'c4, e5', 'c04 e05', 'c4\u{E0000} e5', '  c4   e5 !!'],
    ['c4 f4 x f5', 'c4 x f5', 'c4xf5', 'c4 attack f5', 'c4 hits f5', 'c4 f5', 'tank c4 kill the recon f5', 'x f5', 'attack f5'],
    ['c4 e5 x f5', 'c4 e5 x f5', 'c4e5xf5', 'c4 e5 f5', 'c4 e5 attack f5', 'c4 to e5 then attack f5'],
    ['g7 g8 cap', 'g7 g8 cap', 'g7 g8 capture', 'g7 cap g8', 'g8 cap', 'inf g7 captures g8'],
    ['g7 h7 load', 'g7 h7', 'g7 load h7'], ['h7 drop h8', 'h7 drop h8', 'h7 unload h8'],
    ['b2 tank', 'b2 tank', 'tank b2', 'build tank b2', 'build a tank on b2', 'b2 TANK'], ['b2 mdtank', 'b2 md tank', 'b2 medium tank', 'b2 md.tank', 'b2 mdtank'], ['b2 antiair', 'b2 aa', 'b2 anti-air', 'b2 anti air'],
    ['end', 'end', '!end', 'End Turn', 'end turn!', 'pass'], ['power', 'power', 'cop', 'co power'], ['c4 wait', 'c4 wait', 'c4 stay'], ['c4 c10', 'c4 c10', 'c4c10'],
  ]) for (const t of texts) assert.equal(means(t), key, t);
  for (const t of ['', 'lol', 'gg', 'c4', 'c4 z9', 'super', 'the end is near', 'end him', 'why did we c4 e5', 'don\'t c4 e5', 'not c4 e5', 'c4 e5 f6 g7 h8', 'tank', 'b2 fighter', 'top 10', 'i am 2 good', '<img src=x onerror=alert(1)>', '__proto__', 'constructor', 'toString', '💥💥', null, undefined, 7, 'x'.repeat(5000)]) assert.equal(means(t), null, String(t).slice(0, 40));
  for (const a of ACTIONS) assert.equal(means(keyOf(a)), keyOf(a), keyOf(a));   // an action's own text means that action
});
test('why not, in words', () => {
  const why = (t) => whyNot(intentOf(t), UNITS);
  assert.equal(why('a9 b9'), 'No unit on A9'); assert.equal(why('a1 a2'), 'Mech A1 has already moved'); assert.equal(why('f5 f6'), 'F5 is an enemy Recon');
  assert.equal(why('g7 f5'), 'Infantry G7 can’t attack F5'); assert.equal(why('c4 a9'), 'Tank C4 can’t move to A9'); assert.equal(why('b2 fighter'), 'Can’t build that on B2'); assert.equal(why('c4'), 'Tank C4: where to?');
  assert.equal(say({ ...ACTIONS[8], damage: [55, 64] }, UNITS), 'Tank C4 → E5, attacks Recon F5 (55–64%)');
});

const reads = (legal) => (t) => (legal.includes(t) ? { key: t } : /^[a-z]\d/.test(t) ? { why: 'no' } : null);
test('one vote a name, and the last line counts', () => {
  const v = new VoteCounter();
  v.open({ read: reads(['a1 a2', 'b1 b2', 'c1 c2']) });
  assert.deepEqual(v.add({ name: 'Ann', text: 'a1 a2' }), { key: 'a1 a2', more: 0 });
  v.add({ name: 'ann', text: 'b1 b2' }); v.add({ name: '@ANN', text: 'lol' });
  assert.deepEqual(v.add({ name: 'ann', text: 'z1 z2' }), { why: 'no' });   // the vote before it stays
  v.add({ name: 'bob', text: 'b1 b2' }); v.add({ name: '__proto__', text: 'c1 c2' });
  assert.deepEqual(v.votes(), [['b1 b2', ['ann', 'bob']], ['c1 c2', ['__proto__']]]);
  for (const name of ['', null, undefined, '  ']) assert.equal(v.add({ name, text: 'a1 a2' }), null);
  const again = new VoteCounter().load(JSON.parse(JSON.stringify(v)));
  again.open({ read: reads(['b1 b2']) }); assert.deepEqual(again.votes(), [['b1 b2', ['ann', 'bob']]]);
});
test('a few actions in a line are played one after the other', () => {
  const v = new VoteCounter(), one = () => v.votes()[0]?.[0];
  v.open({ read: reads(['a1 a2', 'b1 b2']) });
  assert.deepEqual(v.add({ name: 'ann', text: 'a1 a2, c1 c2; b1 b2' }), { key: 'a1 a2', more: 2 });
  v.close(); v.open({ read: reads(['b1 b2', 'c1 c2']) }); assert.equal(one(), 'c1 c2');
  v.close(); v.open({ read: reads(['b1 b2']) }); assert.equal(one(), 'b1 b2');
  for (let i = 0; i <= KEEP; i++) v.open({ read: reads(['b1 b2']) });
  assert.equal(one(), undefined);   // it has stood long enough
});
test('"end" counts for one vote only', () => {
  const v = new VoteCounter(), read = (t) => (t === 'end' ? { key: 'end' } : null);
  v.open({ read }); v.add({ name: 'ann', text: 'end' }); assert.equal(v.votes().length, 1);
  v.close(); v.open({ read }); assert.equal(v.votes().length, 0);
});
test('a flood of lines', () => {
  const v = new VoteCounter(); v.open({ read: reads(['a1 a2', 'b1 b2']) });
  for (let i = 0; i < 100; i++) v.add({ name: 'spam', text: i % 2 ? 'a1 a2' : 'b1 b2' }, 1);
  assert.equal(v.votes().flatMap(([, n]) => n).length, 1); assert.equal(v.add({ name: 'spam', text: 'a1 a2' }, 5), null); assert.ok(v.add({ name: 'spam', text: 'a1 a2' }, 12));
  for (let i = 0; i < 20000; i++) v.add({ name: `n${i}`, text: 'a1 a2' }, 20);
  assert.ok(v.lines.size <= 5000 && v.sent.size <= 5001);
});
test('a letter stays with its action, and one of the list before still means what it did', () => {
  const l = new Letters(), of = () => Object.fromEntries(l.of);
  l.list(['p', 'q', 'r']); assert.deepEqual(of(), { p: 'a', q: 'b', r: 'c' });
  l.list(['r', 's']); assert.deepEqual(of(), { r: 'c', s: 'd' });
  assert.equal(l.key('a'), 'p'); assert.equal(l.key('z'), null);
  l.list(Array.from({ length: 40 }, (_, i) => `k${i}`)); assert.equal(new Set(l.of.values()).size, LETTERS.length);
});

const position = { actions: ACTIONS, units: UNITS };
test('when a vote closes', async () => {
  const t = new Table(), { window, quiet, alone, turn } = CLOCK, asleep = 1;
  t.turn(); t.open(position, ['c4 e5', 'b2 tank'], 100);
  assert.deepEqual(t.closes(), { at: 100 + window, why: 'time' });
  assert.equal(t.line({ name: 'ann', text: 'g7 g8 cap' }, 104).key, 'g7 g8 cap');
  assert.deepEqual(t.closes(), { at: 104 + alone, why: 'quiet' });
  t.line({ name: 'bob', text: 'b' }, 105); assert.deepEqual(t.closes(), { at: 105 + quiet, why: 'quiet' });
  t.line({ name: 'bob', text: 'b' }, 100 + window - 1); assert.deepEqual(t.closes(), { at: 100 + window, why: 'time' });
  assert.equal(t.options.length, 3);
  const c = await t.close(135); assert.deepEqual([c.by, c.key], ['tie', 'b2 tank']);   // neither is the first bot's idea, but one is another bot's
  for (let i = 0, late = 200; i < 4; i++, late += 50) { const calm = t; if (!i) calm.turn(); calm.open(position, ['c4 e5'], late); assert.deepEqual(calm.closes(), { at: late + window, why: 'time' }); await calm.close(late + 1); }   // nobody votes: still no hurry
  t.clock.asleep = asleep; t.empty = 0; t.turn(); let at = 400;   // what was typed for the turn before is gone
  for (; t.closes().why !== 'asleep'; at += 50) { assert.ok(at < 700); t.open(position, ['c4 e5'], at); if (t.closes().why !== 'asleep') assert.equal((await t.close(at)).by, 'bot'); }
  assert.deepEqual(t.closes(), { at: t.opened + asleep, why: 'asleep' });
  t.line({ name: 'ann', text: 'c4 a9' }, t.opened + 0.5); assert.equal(t.closes().at, t.opened + window);   // somebody is there, if only with a mistake
  const late = new Table({ saved: { ...t.toJSON(), spent: turn - 4 } }); late.empty = 0; late.open(position, ['end'], 0);
  assert.deepEqual(late.closes(), { at: 4, why: 'turn' }); await late.close(4, 'turn'); assert.ok(late.finishing);
});
test('most of the people agree: no need to wait', () => {
  const t = new Table(); t.open(position, ['c4 e5'], 0);
  for (const n of ['a1', 'a2']) t.line({ name: n, text: 'c4 e5' }, 3);
  assert.deepEqual(t.closes(), { at: 3, why: 'clear' });
});
test('"finish", and a decision that isn’t possible', async () => {
  const t = new Table(); t.open(position, ['c4 e5'], 0); t.line({ name: 'a', text: 'finish' }, 1);
  const c = await t.close(5); assert.deepEqual([c.key, c.by, t.finishing], ['c4 e5', 'finish', true]);
  for (const decide of [() => 'nonsense', () => { throw new Error('no'); }, async () => { throw new Error('no'); }]) { const u = new Table({ decide }); u.open(position, ['c4 e5'], 0); assert.equal((await u.close(1)).key, 'c4 e5'); }
});

test('Twitch’s lines', () => {
  assert.deepEqual(parse(':ann!ann@ann.tmi.twitch.tv PRIVMSG #battlelabtv :c4 e5 :)'), { name: 'ann', text: 'c4 e5 :)' });
  assert.deepEqual(parse('@display-name=Ann;id=1 :ann!ann@ann.tmi.twitch.tv PRIVMSG #x :\x01ACTION end\x01'), { name: 'ann', text: 'end' });
  assert.deepEqual(parse('PING :tmi.twitch.tv'), { ping: ':tmi.twitch.tv' });
  for (const raw of ['', ':', 'PRIVMSG', ':x PRIVMSG #a :hi', ':tmi.twitch.tv 366 a #b :End', 'junk \u0000', ':<b>!x PRIVMSG #a :hi']) assert.equal(parse(raw).text, undefined, raw);
});
test('names on the screen', () => {
  assert.equal(shownName('Olaf_Enjoyer99'), 'olaf_enjoyer99'); assert.equal(shownName('<img src=x>'), 'imgsrcx'); assert.equal(shownName('x'.repeat(99)).length, 25);
  for (const n of ['fuck_you', 'sh1tlord', 'FUUUCK', 'big_cock', '']) assert.equal(shownName(n), 'a viewer', n);
  for (const n of ['assassin', 'grassdark']) assert.equal(shownName(n), n);
});
test('chat that drops comes back, and the page never writes to it', async () => {
  const made = [], lines = [], states = [];
  class Fake {
    constructor() { this.sent = []; this.readyState = 1; made.push(this); setTimeout(() => { this.onopen?.(); this.say(':tmi.twitch.tv 366 j #c :End of /NAMES list'); }); }
    send(x) { this.sent.push(x); } close() {} say(x) { this.onmessage?.({ data: `${x}\r\n` }); }
  }
  const stop = listen('c', { Socket: Fake, wait: 0.01, silent: 0.5, onLine: (l) => lines.push(l.text), onState: (s) => states.push(s) }), pass = (ms = 60) => new Promise((ok) => setTimeout(ok, ms));
  await pass(); made[0].say('PING :x'); made[0].say(':a!a@a PRIVMSG #c :one'); made[0].onclose();
  await pass(); made[1].say(':a!a@a PRIVMSG #c :two'); made[1].say(':tmi.twitch.tv RECONNECT');
  await pass(); made[2].say(':a!a@a PRIVMSG #c :three');
  assert.deepEqual(lines, ['one', 'two', 'three']); assert.deepEqual(states, [true, false, true, false, true]);
  await pass(1700); assert.ok(made[2].sent.includes('PING :battlelab'));   // silence: it asks
  stop(); await pass();
  for (const s of made.flatMap((m) => m.sent)) assert.match(s, /^(PASS SCHMOOPIIE|NICK justinfan\d+|JOIN #c|PONG :x|PING :battlelab)$/);
});

const load = async () => {
  const units = JSON.parse(readFileSync(join(V, 'libaw/data/units.json'))), ref = await referee(await WebAssembly.compile(readFileSync(join(V, 'workshop/referee.wasm')))), bots = {};
  for (const id of ['jakeman', 'commanderwars-counterpoint']) bots[id] = await loadBot(ref, id, readFileSync(join(V, `workshop/bots/${id}.wasm`)), 20e9);
  const { applyStep } = await import(join(V, 'libaw/web/js/story.js')), info = mapInfo(readFileSync(join(V, 'workshop/maps/skirmish.json'), 'utf8'), units);
  return { bots, game: (keys = []) => new ChatGame(ref, bots, applyStep, { info, title: 'Skirmish', seat: 1, names: ['Chat', 'JakeMan'], seed: 7 }, keys) };
};
test('every legal action can be typed, a game goes on from its actions, and a failing bot doesn’t stop it', { skip }, async () => {
  const { bots, game } = await load(), g = game(), wrong = new Set();
  for (let n = 0; n < 120 && g.seat; n++) {
    const p = g.position();
    for (const a of p.actions) if (keyOf(match(intentOf(keyOf(a)), p.actions) ?? { from: 'nothing', then: 'wait' }) !== keyOf(a)) wrong.add(keyOf(a));
    g.play(g.hint(g.seat === 1 ? 'commanderwars-counterpoint' : 'jakeman'));
  }
  assert.deepEqual([...wrong], []);
  const now = JSON.stringify(g.position()), keys = [...g.keys], again = game(keys);
  assert.equal(JSON.stringify(again.position()), now); assert.deepEqual(again.keys, keys);
  assert.equal(game([...keys.slice(0, 20), 'z9 z8', 'end']).keys.length, 20);   // a save that no longer fits
  const jm = bots.jakeman; bots.jakeman = { ...jm, memory: new WebAssembly.Memory({ initial: 1 }) };
  assert.equal(again.hint('jakeman'), null); assert.equal(await nextOf(browserBot('jakeman', 'x'), again), 'end'); bots.jakeman = jm;
  for (const next of [async () => 'z9 z8', () => { throw new Error('no'); }, () => new Promise(() => {})]) assert.equal(await nextOf({ next }, again, 20), 'end');
});

test('what a bot over the bot API is asked, and its answers', { skip }, async () => {
  const { game } = await load(), g = game(); g.play('end');
  for (let i = 0; i < 40 && !(g.seat === 2 && g.position().actions.some((x) => x.kind === 'build')); i++) g.play(g.hint('jakeman'));
  const q = JSON.parse(g.question()); assert.deepEqual([q.player_id, q.state.gameState.currentTurnPId, q.powers, q.banned], [2, 2, true, []]); assert.equal(JSON.stringify(q).includes('seed'), false);
  const a = g.position().actions.find((x) => x.kind === 'build'), at = [a.from.charCodeAt(0) - 97, Number(a.from.slice(1)) - 1];
  assert.equal(g.answer({ type: 'build', at, unit: a.unit }), keyOf(a)); assert.equal(g.answer({ type: 'end_turn' }), 'end');
  for (const no of [null, 7, 'end', {}, [], { type: 'build', at, unit: 'Nonsense' }, { type: 'build', at: [99999, -1], unit: 'Infantry' }, { type: 'move', unit_id: 1e12, path: [[0, 0]], then: { type: 'wait' } }]) assert.equal(g.answer(no), null, JSON.stringify(no));
  assert.equal(g.whole.turns.length, g.turns + 1); assert.equal(g.seat, 2);
});
test('only an answer to the open question gets in, once', async () => {
  for (const t of [null, 5, '', 'x', '[]', '{}', '{"kept":true}', '{"late":1}', '{"action":"end"}', '{"action":[]}', '{"late":true,"gone":true}', `{"action":{"type":"${'x'.repeat(5000)}"}}`]) assert.equal(read(t, 'act'), null, String(t).slice(0, 40));
  assert.equal(read('{"late":true}', 'over'), null);
  const shown = [], now = () => performance.now() / 1000, o = new Outside({ about: { game: 1, playtest: 'a' }, now, show: (t) => shown.push(JSON.parse(t)), wait: { silent: 0.3, again: 0.05, most: 0.6 } }), asked = () => shown.at(-1).ask, until = async (f) => { for (let i = 0; i < 100 && !f(); i++) await new Promise((ok) => setTimeout(ok, 10)); assert.ok(f()); };
  assert.equal(asked(), null); assert.equal(o.take(undefined, '{"late":true}'), false);
  let p = o.ask(3, { x: 1 }); const first = asked(); assert.match(first.id, /^[0-9a-f]{32}$/); assert.deepEqual([first.kind, first.n, first.body], ['act', 3, { x: 1 }]);
  assert.equal(o.take('0'.repeat(32), '{"late":true}'), false); assert.equal(o.take(first.id, 'junk'), false);
  assert.equal(o.take(first.id, '{"action":{"type":"end_turn"}}'), true); assert.equal(o.take(first.id, '{"late":true}'), false);
  assert.deepEqual(await p, { action: { type: 'end_turn' } }); assert.equal(asked(), null); assert.equal(o.take(first.id, '{"late":true}'), false); assert.equal(o.toJSON(), null);
  // Offline: another id each time, and back again.
  const away = []; p = o.ask(4, {}, { tick: (t) => away.push(t.away) }); const a = asked(); o.take(a.id, '{"gone":true}'); await until(() => asked() && asked().id !== a.id);
  assert.equal(o.take(a.id, '{"late":true}'), false); assert.ok(away.at(-1)); o.take(asked().id, '{"late":true}'); assert.deepEqual(await p, { late: true });
  // A reload asks the same again.
  let go = true; p = o.ask(5, {}, { run: () => go }); const b = asked().id, kept = JSON.parse(JSON.stringify(o)); go = false; assert.equal(await p, null);
  const again = new Outside({ about: {}, now, saved: kept, show: (t) => shown.push(JSON.parse(t)), wait: { silent: 0.1, again: 0.05, most: 0.3 } }); p = again.ask(5, {}); assert.equal(asked().id, b);
  assert.deepEqual(await p, { left: true });   // nobody there at all
});

const PW = process.env.PLAYWRIGHT, noPage = skip || (!PW && 'set PLAYWRIGHT');
/** The page on a server of its own, with made-up chat. control: what the controls' file says; change it as the game goes on. */
async function page(run) {
  const port = await new Promise((ok) => { const s = createServer().listen(0, '127.0.0.1', () => { const { port: p } = s.address(); s.close(() => ok(p)); }); });
  const server = spawn('python3', ['-I', join(ROOT, 'tools/workshop_serve.py'), String(port)], { stdio: ['ignore', 'pipe', 'inherit'] });
  await new Promise((ok) => server.stdout.once('data', ok));
  const m = await import(pathToFileURL(join(PW, 'index.js')).href), browser = await launch((m.default ?? m).chromium), errors = [], control = { game: 1, paused: false, ended: false, opponent: 'jakeman', map: 'skirmish' };
  try {
    const ctx = await browser.newContext({ viewport: { width: 1280, height: 720 }, permissions: ['clipboard-read', 'clipboard-write'] });
    await ctx.route((u) => !['127.0.0.1', 'localhost'].includes(u.hostname) && u.protocol !== 'blob:', (r) => r.abort());
    await ctx.route('**/chat-plays/control.json', (r) => (control.gone ? r.fulfill({ status: 500, body: 'no' }) : r.fulfill({ json: control })));
    const open = async (query = 'host=1&test=1&fast=1&art=libaw') => { const p = await ctx.newPage(); p.on('pageerror', (e) => errors.push(e.message)); p.on('dialog', () => errors.push('a dialog')); await p.goto(`http://localhost:${port}/chat-plays?${query}`); return p; };
    await run({ open, control });
    assert.deepEqual(errors, []);
  } finally { await browser.close(); server.kill(); }
}
const voting = (p) => p.waitForFunction(() => window.__chatPlays?.state.voting && document.querySelector('#list li'), null, { timeout: 60_000 });
const keysOf = (p) => p.evaluate(() => window.__chatPlays.game.keys);
/** People who type on their own: legal actions, letters, junk and markup. */
const crowd = (p) => p.evaluate(() => {
  const any = (a) => a[Math.floor(Math.random() * a.length)], junk = ['lol', '<img src=x onerror=alert(1)>', '"><script>alert(1)</script>', 'c99 z0', '!!!', 'finish', '\u202Egnp', '💣', 'a'.repeat(400)];
  setInterval(() => { const t = window.__chatPlays.table; for (let i = 0; i < 6; i++) { const a = t?.position?.actions ?? [], x = any(a), text = Math.random() < 0.3 || !x ? any(junk) : Math.random() < 0.5 ? any(t.options)?.letter : x.kind === 'move' ? `${x.from} ${x.to} ${x.target ? `x ${x.target}` : ''}` : x.kind === 'build' ? `${x.from} ${x.unit}` : 'lol';
    window.__chatPlays.line({ name: any(['ann', 'bob', '<b>eve</b>', 'fuck_you', `n${Math.floor(Math.random() * 1e6)}`]), text }); } }, 50);
});
test('a whole game with a crowd, and a reload in the middle', { skip: noPage, timeout: 400_000 }, () => page(async ({ open }) => {
  const p = await open(); await voting(p); await crowd(p);
  await p.waitForFunction(() => window.__chatPlays.game.keys.length > 60, null, { timeout: 120_000 });
  const before = await keysOf(p); await p.reload(); await voting(p);
  const after = await keysOf(p), both = Math.min(before.length, after.length); assert.ok(after.length >= before.length - 1, `${before.length} actions, then ${after.length}`); assert.deepEqual(after.slice(0, both), before.slice(0, both));
  await crowd(p);
  await p.waitForFunction(() => window.__chatPlays.game.result, null, { timeout: 300_000 });
  await p.waitForFunction(() => !document.querySelector('#over').hidden);
  assert.match(await p.locator('#over').innerText(), /(Chat|JakeMan) wins|A draw/);
  const body = await p.locator('body').innerHTML(); assert.ok(!/<img|<script>alert|onerror/.test(body)); assert.ok(!body.includes('fuck'));
  await p.reload(); await p.waitForFunction(() => !document.querySelector('#over').hidden, null, { timeout: 60_000 });   // the result stays
}));
test('pause, end, and another game', { skip: noPage, timeout: 200_000 }, () => page(async ({ open, control }) => {
  const p = await open(); await voting(p);
  control.paused = true; await p.waitForFunction(() => window.__chatPlays.state.paused, null, { timeout: 15_000 }); await p.waitForTimeout(300);
  const n = (await keysOf(p)).length; await p.waitForTimeout(1500); assert.ok((await keysOf(p)).length <= n + 1);
  control.gone = true; await p.reload(); await p.waitForFunction(() => window.__chatPlays?.state.paused, null, { timeout: 30_000 });   // without the file it is as it was: paused
  await p.waitForTimeout(1500); const m = (await keysOf(p)).length; await p.waitForTimeout(1500); assert.equal((await keysOf(p)).length, m);
  control.gone = false; control.paused = false; await p.waitForFunction((k) => window.__chatPlays.game.keys.length > k + 3, m, { timeout: 30_000 });
  control.ended = true; await p.waitForFunction(() => !document.querySelector('#over').hidden, null, { timeout: 30_000 }); assert.match(await p.locator('#over').innerText(), /Game ended|wins/);
  Object.assign(control, { game: 2, ended: false, opponent: 'greedy', map: 'valley' }); await p.waitForFunction(() => window.__chatPlays.game.game === 2, null, { timeout: 15_000 }); await voting(p);
  assert.match(await p.locator('.vs').innerText(), /^Chat\s*vs\s*Greedy$/);
}));
/** The stream machine's program, with a bot that builds Infantry. how(ask): another answer, or null for none. */
const program = (p, how = () => undefined) => {
  const seen = []; let on = true;
  const done = (async () => {
    while (on) {
      try {
        const d = JSON.parse(await p.evaluate(() => window.__chatPlaysAsk ?? 'null')), a = d?.ask;
        if (a && !seen.some((x) => x.id === a.id && x.took)) {
          const gs = a.body?.state.gameState, me = a.body?.player_id, used = new Set(Object.values(gs?.units ?? {}).map((u) => `${u.units_x},${u.units_y}`));
          const base = Object.values(gs?.buildings ?? {}).flatMap((c) => Object.values(c)).find((b) => b.buildings_players_id === me && /Base/.test(b.terrain_name) && !used.has(`${b.buildings_x},${b.buildings_y}`));
          const own = a.kind === 'over' ? { kept: true } : { action: base && gs.players[me].players_funds >= 1000 ? { type: 'build', at: [base.buildings_x, base.buildings_y], unit: 'Infantry' } : { type: 'end_turn' } };
          const said = how(a, d); if (said !== null) seen.push({ ...a, playtest: d.playtest, took: await p.evaluate(([id, t]) => window.__chatPlaysAnswer(id, t), [a.id, JSON.stringify(said ?? own)]) });
        }
      } catch { /* the page is loading */ }
      await new Promise((ok) => setTimeout(ok, 30));
    }
  })();
  return { seen, stop: () => { on = false; return done; } };
};
const API = { opponent: 'api', name: 'Some Bot', playtest: '0123456789' };
test('a bot over the bot API: a reload, a slow one, an illegal answer, and the result', { skip: noPage, timeout: 200_000 }, () => page(async ({ open, control }) => {
  Object.assign(control, API); const p = await open(); await voting(p); assert.match(await p.locator('.vs').innerText(), /^Chat\s*vs\s*Some Bot$/);
  const theirs = (s) => p.waitForFunction((t) => t === (JSON.parse(window.__chatPlaysAsk).ask !== null), s, { timeout: 60_000 }), asked = () => p.evaluate(() => JSON.parse(window.__chatPlaysAsk).ask);
  await p.evaluate(() => window.__chatPlays.line({ name: 'ann', text: 'finish' })); await theirs(true); await p.waitForFunction(() => document.querySelector('#phase').textContent === 'Waiting for Some Bot');
  const before = await asked(), n = (await keysOf(p)).length; await p.reload(); await p.waitForFunction(() => window.__chatPlaysAsk && JSON.parse(window.__chatPlaysAsk).ask, null, { timeout: 60_000 });
  assert.equal((await asked()).id, before.id); assert.deepEqual((await asked()).body, before.body);
  let k = 0; const bot = program(p, () => [{ action: { type: 'build', at: [0, 0], unit: 'Tank' } }, undefined, { late: true }][k++]); await voting(p);
  const keys = await keysOf(p); assert.equal(keys[n], 'end'); assert.equal(bot.seen[0].playtest, API.playtest);   // what isn't legal ends the turn
  await p.evaluate(() => setInterval(() => window.__chatPlays.line({ name: 'ann', text: 'end' }), 50)); await p.waitForFunction(() => window.__chatPlays.game.told, null, { timeout: 150_000 }); await bot.stop();
  const over = bot.seen.at(-1); assert.equal(over.kind, 'over'); const { gunzipSync } = await import('node:zlib'), doc = JSON.parse(gunzipSync(Buffer.from(over.story, 'base64')));
  assert.equal(doc.format, 'libaw-game'); assert.ok(doc.turns.length > 10 && doc.turns.at(-1).over); assert.ok((await keysOf(p)).some((x) => / infantry$/.test(x)));
  const acts = bot.seen.filter((x) => x.kind === 'act'); assert.equal(new Set(acts.map((x) => x.n)).size, acts.length);   // each action asked and answered once
  await p.reload(); await p.waitForFunction(() => !document.querySelector('#over').hidden, null, { timeout: 60_000 }); await p.waitForTimeout(500); assert.equal(await asked(), null);
}));
test('a bot over the bot API that goes offline: back in time, then gone for good', { skip: noPage, timeout: 200_000 }, () => page(async ({ open, control }) => {
  Object.assign(control, API); const p = await open(); await voting(p); let gone = true; const bot = program(p, (a) => (gone && a.kind === 'act' ? { gone: true } : undefined));
  const offline = () => p.waitForFunction(() => document.querySelector('#phase').textContent === 'Some Bot is offline' && JSON.parse(window.__chatPlaysLive).away === true, null, { timeout: 60_000 });
  const finish = () => p.evaluate(() => window.__chatPlays.line({ name: 'ann', text: 'finish' }));
  await finish(); await offline(); gone = false; await voting(p); assert.ok(await p.locator('#note').isHidden());
  gone = true; await finish(); await offline(); await p.waitForFunction(() => window.__chatPlays.game.told, null, { timeout: 60_000 }); await bot.stop();
  assert.match(await p.locator('#over').innerText(), /Game ended\s*Some Bot went offline/); assert.equal(bot.seen.at(-1).story, null); assert.equal(JSON.parse(await p.evaluate(() => window.__chatPlaysLive)).left, true);
  Object.assign(control, { game: 2, opponent: 'jakeman' }); await p.waitForFunction(() => window.__chatPlays.game.game === 2, null, { timeout: 15_000 }); await voting(p); assert.equal(await p.evaluate(() => window.__chatPlaysAsk), null);
  Object.assign(control, { game: 3, opponent: 'api', name: '<b>x</b>' }); await p.waitForTimeout(6000); assert.equal(await p.evaluate(() => window.__chatPlays.game.game), 2);   // not a name
}));
/** Clicks a tile of the board. */
const click = async (p, t) => p.mouse.click(...await p.evaluate((t) => { const f = document.querySelector('#view iframe'), m = f.contentDocument.getElementById('board').getScreenCTM(), r = f.getBoundingClientRect(); return [r.left + m.e + m.a * 40 * (t.charCodeAt(0) - 96.5), r.top + m.f + m.d * 40 * (Number(t.slice(1)) - 0.5)]; }, t));
test('a viewer picks a move on the board and gets the line for chat', { skip: noPage, timeout: 200_000 }, () => page(async ({ open }) => {
  const h = await open('host=1&test=1&art=libaw'); await voting(h);
  const finish = async (day) => { await h.evaluate(() => window.__chatPlays.line({ name: 'secret_name', text: 'finish' })); await h.waitForFunction((d) => document.querySelector('#day').textContent.startsWith(`Day ${d} `) && window.__chatPlays.state.voting, day, { timeout: 60_000 }); await voting(h); };
  await finish(2);
  const v = await open('art=libaw'); await v.waitForSelector('#list li.pickable', { timeout: 30_000 });
  const acts = await h.evaluate(() => window.__chatPlays.table.position.actions), go = acts.find((a) => a.kind === 'move' && a.len > 2 && !acts.some((b) => b.from === a.from && b.to === a.to && b.then !== 'wait'));
  for (const [p, out] of [[h, () => h.inputValue('#try-text')], [v, () => v.textContent('#line')]]) {
    await p.bringToFront(); await click(p, go.from); await click(p, go.to); await p.waitForFunction(() => /^Copied/.test(document.querySelector('#picked').textContent));
    assert.equal(await out(), keyOf(go));
  }
  await v.locator('#list li').first().click(); assert.match(await v.textContent('#line'), /^[a-z]$/);
  const build = acts.find((a) => a.kind === 'build');
  if (build) { await click(v, build.from); await v.locator('#menu button').first().click(); assert.match(await v.textContent('#line'), new RegExp(`^${build.from} `)); }
  assert.ok(!(await h.evaluate(() => window.__chatPlaysLive)).includes('secret_name'));   // the file is public
  await finish(3);
  await v.waitForFunction(() => document.querySelector('#line').classList.contains('old') && document.querySelector('#copy').disabled, null, { timeout: 15_000 });
  await h.close(); assert.equal(await v.locator('#host').isVisible(), true);
}));
test('everyone else sees what it is, and no game', { skip: noPage }, () => page(async ({ open }) => {
  const ctx = (await open('')).context(); await ctx.route('**/chat-plays/live.json', (r) => r.fulfill({ json: { v: 1, at: Date.now(), game: 0, n: 3, test: true } }));   // a file without a game
  const p = await open(''); await p.waitForSelector('#about:not([hidden])');
  assert.equal(await p.locator('#about .go').getAttribute('href'), 'https://www.twitch.tv/battlelabtv'); assert.equal(await p.locator('iframe').count(), 0); assert.ok(await p.locator('#host').isHidden());
}));
