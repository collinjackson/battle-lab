// The lessons of /bots/tutorial (docs/workshop.md): every lesson's code really wins, a reader can go through them all by typing,
// nobody's code gets lost, and nothing is wider than its column. The browser tests need PLAYWRIGHT, as tests/workshop.test.mjs does.
import test, { before, after } from 'node:test';
import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { existsSync, mkdtempSync, readFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { referee, loadBot, playGame, gameSetup, GAMES, SEATS } from '../web/workshop-run.js';
import { LESSONS } from '../web/workshop-lessons.js';
import { makeStore, KEPT } from '../web/workshop-store.js';
import { launch, windowless, PHONE, shot, codeOf, setCode } from './playtest-browser.mjs';

const ROOT = resolve(fileURLToPath(import.meta.url), '../..'), V = join(ROOT, 'vendor/workshop'), PORT = Number(process.env.PORT ?? 8796), SITE = `http://127.0.0.1:${PORT}`;
const noVendor = !existsSync(join(V, 'maps/valley.json')) && 'run tools/vendor_workshop.sh', skip = noVendor || (!process.env.PLAYWRIGHT && 'set PLAYWRIGHT');
let server, chromium;
const opened = [];   // closed at the end, also when a test fails halfway
before(async () => {
  if (skip) return;
  server = spawn('python3', ['-I', join(ROOT, 'tools/workshop_serve.py'), String(PORT)], { stdio: ['ignore', 'pipe', 'inherit'] });
  await new Promise((ok) => server.stdout.once('data', ok));
  const m = await import(pathToFileURL(join(process.env.PLAYWRIGHT, 'index.js')).href);
  chromium = m.chromium ?? m.default.chromium;
});
after(async () => { for (const b of opened) await b.close().catch(() => {}); server?.kill(); });

test('every lesson: its answer wins all twenty games, and the code it starts from doesn’t win its own', { skip: noVendor }, async () => {
  const asc = (await import(join(V, 'asc/asc.js'))).default, lib = (f) => readFileSync(join(V, 'lib', f), 'utf8'), units = JSON.parse(readFileSync(join(ROOT, 'vendor/libaw/data/units.json')));
  const ref = await referee(await WebAssembly.compile(readFileSync(join(V, 'referee.wasm'))));
  const compile = async (code) => {
    const files = { 'main.ts': lib('main.ts'), 'bot.ts': code, 'lib/battlelab.ts': lib('battlelab.ts') }, out = {};
    const { error, stderr } = await asc.main(['main.ts', '--lib', 'lib', '-o', 'bot.wasm', '-O', '--runtime', 'stub', '--use', 'abort=main/_abort'],
      { readFile: (n, d) => files[n] ?? files[`${d}/${n}`] ?? null, writeFile: (n, b) => { out[n] = b; }, listFiles: (d) => (d === 'lib' ? ['battlelab.ts'] : []) });
    assert.ok(!error, stderr.toString());
    return loadBot(ref, 'me', out['bot.wasm']);
  };
  for (const [i, l] of LESSONS.entries()) {
    const map = readFileSync(join(V, `maps/${l.on}.json`), 'utf8'), other = await loadBot(ref, l.opponent, readFileSync(join(V, `bots/${l.opponent}.wasm`)));
    const won = (me, n) => { const s = gameSetup(map, units, n), g = playGame(ref, s.map, s.seat ? [other, me] : [me, other], s.seed); assert.equal(g.strikes.length, 0); return String(g.result.winner) === String(SEATS[s.seat]); };
    assert.ok(!won(await compile(l.before), l.n), `${l.id}: the code it starts from wins already`);
    if (i) assert.equal(l.before, LESSONS[i - 1].after);
    if (l.after === l.before) continue;
    const me = await compile(l.after), wins = Array.from({ length: GAMES }, (_, n) => won(me, n)).filter(Boolean).length;
    if (process.env.TIMES) console.log(l.id, `${wins} of ${GAMES}`);
    assert.equal(wins, GAMES, l.id);
    for (const w of (l.write ?? '').split('\n')) assert.ok(l.after.includes(w), `${l.id}: shows what it fills in`);
  }
});

const look = () => { try { if (!localStorage.getItem('battle-lab-look')) localStorage.setItem('battle-lab-look', JSON.stringify({ art: 'libaw', v: 2 })); } catch {} };
const ready = (p) => p.waitForFunction(() => !document.getElementById('play').disabled, null, { timeout: 60000 });
const play = async (p) => { await p.click('#play'); await p.waitForFunction(() => document.getElementById('stop').hidden, null, { timeout: 60000 }); };
const text = (p, sel) => p.locator(sel).innerText();
const step = (p, name) => ({ click: async () => { await p.locator('#steps button', { hasText: new RegExp(`^${name}$`) }).click(); await p.waitForFunction((n) => document.querySelector('#steps [aria-current]')?.textContent === n, name); } });
async function open(opts = {}, path = '/bots/tutorial', init = null) {
  const browser = await launch(chromium);
  opened.push(browser);
  const ctx = await browser.newContext({ viewport: { width: 1360, height: 900 }, colorScheme: 'light', ...opts });
  if (init) await ctx.addInitScript(init);
  await ctx.addInitScript(look);
  const page = await ctx.newPage(), errors = [];
  page.on('pageerror', (e) => errors.push(e.message));
  await page.goto(SITE + path); await ready(page);
  return { page, errors, close: () => browser.close() };
}
/** What the lesson asks for, done to its code as a reader would. */
const EDITS = {
  run: (c) => c,
  number: (c) => c.replace('TANK) return 100', 'TANK) return 400'),
  capture: (c, w) => c.replace('  if (a.isAttack)', `  ${w}\n  if (a.isAttack)`),
  trade: (c, w) => c.replace(/  if \(a\.isAttack\).*/, `  ${w}`),
  danger: (c, w) => c.replace(/  if \(a\.isMove\).*/, `  ${w}`),
  counter: (c, w) => c.replace(/  if \(u\.type == INFANTRY\)[\s\S]*?return 0;/, w),
};

test('a reader goes through every lesson by changing the code, and on to free play', { skip }, async () => {
  const { page, errors, close } = await open();
  for (const [i, l] of LESSONS.entries()) {
    assert.equal(await text(page, '#lesson-title'), `${i + 1}. ${l.title}`);
    if (i) {   // as it is, the code doesn't do it
      await play(page);
      assert.match(await text(page, '#result'), /done when your bot wins/); assert.equal(await page.locator('#next').count(), 0);
    }
    for (const m of (await text(page, '#lesson-text')).matchAll(/lines? (\d+)/g)) assert.match((await codeOf(page)).split('\n')[m[1] - 1], /return/);
    await setCode(page, EDITS[l.id](await codeOf(page), l.write));
    await shot(page, `lesson-${i + 1}`);
    await play(page);
    assert.ok((await text(page, '#result')).includes(l.done), `${l.id}: ${await text(page, '#result')}`);
    await page.waitForFunction(() => /Day [3-9]/.test(document.getElementById('at').textContent), null, { timeout: 30000 });
    await shot(page, `lesson-${i + 1}-done`);
    assert.equal(await page.locator('#steps button.done').count(), i + 1);
    await page.click('#next');
  }
  await page.waitForFunction(() => document.querySelector('#steps [aria-current]').textContent === 'Free play');
  assert.ok((await codeOf(page)).includes('matchup(u)')); assert.equal(await page.inputValue('#opp'), 'commanderwars-normal');
  assert.ok(await page.locator('#opp').isEnabled());
  await shot(page, 'free-play');
  assert.deepEqual(errors, []);
  await close();
});

test('lessons can be skipped, and “Show me” keeps the reader’s own code', { skip }, async () => {
  const { page, close } = await open(), code = () => codeOf(page);
  await step(page, '5').click();
  await setCode(page, `${await code()}// my own note\n`);
  await page.click('#show');
  assert.ok(!(await code()).includes('my own note'));
  await play(page); assert.ok(await page.locator('#next').isVisible());
  await page.selectOption('#versions', '0');
  assert.ok((await code()).includes('my own note'), 'an earlier version comes back');
  // Free play's code isn't touched by any of this, and taking a lesson's bot there keeps what was there.
  await step(page, 'Free play').click(); await setCode(page, '// mine\nexport function score(a: Action): f64 { return 1; }\n');
  await step(page, '6').click(); await page.click('#show'); await play(page); await page.click('#next');
  await page.waitForFunction(() => window.__workshop.editor.value.includes('matchup(u)') && document.getElementById('lesson').hidden);
  const at = (await page.locator('#versions option').allInnerTexts()).findIndex((t) => t.includes('free play'));
  assert.ok(at > 0); await page.selectOption('#versions', String(at - 1));
  assert.ok((await code()).includes('// mine'));
  await close();
});

test('closing the browser and opening it again brings everything back', { skip }, async () => {
  const dir = mkdtempSync(join(tmpdir(), 'tutorial-')), start = () => windowless(chromium, (o) => chromium.launchPersistentContext(dir, o));
  let ctx = await start(); opened.push(ctx); await ctx.addInitScript(look);
  let p = await ctx.newPage(); await p.goto(`${SITE}/bots/tutorial`); await ready(p);
  const add = async (note) => setCode(p, `${await codeOf(p)}// ${note}\n`);
  await play(p); await p.click('#next'); await add('lesson two, mine');
  await step(p, 'Free play').click(); await add('free, mine');
  await step(p, '3').click(); await add('lesson three, mine');
  await p.close({ runBeforeUnload: false }); await ctx.close();   // at once, before the editor's save delay is over
  ctx = await start(); opened.push(ctx); await ctx.addInitScript(look); p = await ctx.newPage(); await p.goto(`${SITE}/bots/tutorial`); await ready(p);
  assert.equal(await text(p, '#lesson-title'), `3. ${LESSONS[2].title}`);
  assert.ok((await codeOf(p)).includes('// lesson three, mine'));
  assert.equal(await p.locator('#steps button.done').count(), 1);
  await step(p, '2').click(); assert.ok((await codeOf(p)).includes('// lesson two, mine'));
  await step(p, 'Free play').click(); await p.waitForFunction(() => window.__workshop.editor.value.includes('// free, mine'));
  await ctx.close();
});

test('code saved before there were lessons is free play’s', { skip }, async () => {
  const { page, close } = await open({}, '/bots/tutorial', () => { if (!localStorage.getItem('battle-lab-workshop')) localStorage.setItem('battle-lab-workshop', JSON.stringify({ code: '// from before\nexport function score(a: Action): f64 { return 1; }\n', at: 1, opponent: 'random' })); });
  assert.equal(await text(page, '#lesson-title'), `1. ${LESSONS[0].title}`);
  await step(page, 'Free play').click();
  assert.ok((await codeOf(page)).startsWith('// from before')); assert.equal(await page.inputValue('#opp'), 'random');
  await close();
});

const FULL = () => { const set = Storage.prototype.setItem; Storage.prototype.setItem = function (k, v) { if (k === 'battle-lab-workshop') throw new DOMException('full', 'QuotaExceededError'); return set.call(this, k, v); }; };
const BLOCKED = () => { Object.defineProperty(window, 'localStorage', { get() { throw new DOMException('no', 'SecurityError'); } }); };
for (const [what, init] of [['full', FULL], ['blocked', BLOCKED]]) test(`storage that is ${what}: the page says so, and works until it’s closed`, { skip }, async () => {
  const { page, errors, close } = await open({}, '/bots/tutorial', init);
  await setCode(page, `${await codeOf(page)}// mine\n`);
  await page.waitForFunction(() => /won’t save it. Download a backup/.test(document.getElementById('saved').textContent));
  await play(page); await page.click('#next');
  await page.click('#show'); await play(page); await page.click('#next');
  await step(page, '1').click(); assert.ok((await codeOf(page)).includes('// mine'), 'kept while the page is open');
  assert.equal(await page.locator('#steps button.done').count(), 2);
  assert.deepEqual(errors, []);
  await close();
});

test('storage: the oldest versions go first when it’s full, and the newest code is never lost', () => {
  const data = {}; let room = 4000;
  const s = makeStore(() => ({ getItem: (k) => data[k] ?? null, setItem: (k, v) => { if (v.length > room) throw new Error('full'); data[k] = v; } }));
  for (let i = 0; i < 50; i++) assert.ok(s.keep(`${i}`.padEnd(300, '.'), 'test'));
  assert.ok(s.versions().length > 1 && s.versions().length <= KEPT && s.versions()[0].code.startsWith('49'));
  room = 100; assert.equal(s.save('free', 'x'.repeat(200)), false); assert.equal(s.code('free').length, 200);
  room = 90000; assert.ok(s.save('run', 'y')); assert.equal(s.code('free').length, 200); assert.equal(s.code('run'), 'y');
  data['battle-lab-workshop'] = '{broken'; assert.deepEqual(s.get(), {});
});

for (const [name, opts] of [['1290', { viewport: { width: 1290, height: 900 } }], ['390', PHONE]]) test(`at ${name} wide nothing is wider than its column, in free play and every lesson`, { skip }, async () => {
  const { page, close } = await open(opts);
  for (const s of [...LESSONS.map((_, i) => String(i + 1)), 'Free play']) {
    await step(page, s).click();
    if (s === '2') await page.click('#show');
    if (s === '2' || s === 'Free play') await play(page);
    const wide = await page.evaluate(() => {
      for (const d of document.querySelectorAll('main details')) d.open = true;
      const bad = [];
      for (const t of ['game', 'code']) {
        document.getElementById('ws').dataset.tab = t;
        if (document.documentElement.scrollWidth > innerWidth) bad.push(`page ${document.documentElement.scrollWidth}`);
        for (const col of document.querySelectorAll('.ws-top, #code, #game')) {
          const c = col.getBoundingClientRect(); if (!c.width) continue;
          for (const e of col.querySelectorAll('*')) { if (e.closest('.ed, .board')) continue; const r = e.getBoundingClientRect(); if (r.width && (r.right > c.right + 1 || r.left < c.left - 1)) bad.push(`${t}: ${e.tagName}.${e.className} ${Math.round(r.right - c.right)}`); }
        }
      }
      return bad;
    });
    assert.deepEqual(wide, [], s);
  }
  await page.locator('#names').scrollIntoViewIfNeeded(); await shot(page, `reference-${name}`);
  await close();
});

test('on a phone: lessons 1 and 2 by touch', { skip }, async () => {
  const { page, close } = await open(PHONE);
  await shot(page, 'phone-lesson-1');
  await page.tap('#play'); await page.waitForSelector('#next'); await shot(page, 'phone-lesson-1-done');
  await page.tap('#next');
  await page.waitForSelector('.cm-content');
  const number = page.locator('.cm-line', { hasText: 'u.type == TANK' }).locator('.n'); await number.scrollIntoViewIfNeeded();
  const n = await number.boundingBox();
  await page.touchscreen.tap(n.x + n.width - 1, n.y + n.height / 2);   // just after the number
  for (let i = 0; i < 3; i++) await page.keyboard.press('Backspace');
  await page.keyboard.type('400');
  await shot(page, 'phone-lesson-2');
  await page.tap('#play'); await page.waitForSelector('#next');
  assert.match(await text(page, '#result .say'), /Your bot won/);
  await shot(page, 'phone-lesson-2-done');
  await close();
});
