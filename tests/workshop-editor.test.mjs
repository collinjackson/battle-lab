// The bot tutorial's editor (web/workshop-editor.js) in a headless browser, by typing: the textarea that works at once, the change
// to CodeMirror, completion, help, mistakes, undo, indenting, search, the keyboard, a phone. Needs what tests/workshop.test.mjs does.
import test, { before, after } from 'node:test';
import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { existsSync } from 'node:fs';
import { join, resolve } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { launch, PHONE, shot, codeOf, setCode } from './playtest-browser.mjs';

const ROOT = resolve(fileURLToPath(import.meta.url), '../..'), PORT = Number(process.env.PORT ?? 8793), SITE = `http://127.0.0.1:${PORT}/bots/write`;
const skip = !existsSync(join(ROOT, 'vendor/workshop/editor/codemirror.js')) ? 'run tools/vendor_workshop.sh' : !process.env.PLAYWRIGHT && 'set PLAYWRIGHT';
const MOD = process.platform === 'darwin' ? 'Meta' : 'Control';
let server, browser;
before(async () => {
  if (skip) return;
  server = spawn('python3', ['-I', join(ROOT, 'tools/workshop_serve.py'), String(PORT)], { stdio: ['ignore', 'pipe', 'inherit'] });
  await new Promise((ok) => server.stdout.once('data', ok));
  const m = await import(pathToFileURL(join(process.env.PLAYWRIGHT, 'index.js')).href);
  browser = await launch(m.chromium ?? m.default.chromium);
});
after(async () => { await browser?.close(); server?.kill(); });

/** hold: a promise that CodeMirror's file waits for; 'never' breaks it. */
async function open({ code, hold, full = true, ...opts } = {}) {
  const ctx = await browser.newContext({ viewport: { width: 1360, height: 900 }, colorScheme: 'light', ...opts });
  await ctx.addInitScript(() => { if (!localStorage.getItem('battle-lab-look')) localStorage.setItem('battle-lab-look', JSON.stringify({ art: 'libaw', v: 2 })); });
  const page = await ctx.newPage(), errors = [];
  page.on('pageerror', (e) => errors.push(e.message));
  if (hold) await page.route('**/editor/codemirror.js', async (r) => { if (hold === 'never') return r.abort(); await hold; await r.continue(); });
  await page.goto(SITE);
  await page.waitForFunction(() => window.__workshop?.editor.value);
  if (full && !hold) await page.waitForSelector('.cm-content');
  if (code != null) await setCode(page, code);
  return { page, errors, close: () => ctx.close() };
}
const bot = (body, more = '') => `export function score(a: Action): f64 {\n${body}\n}\n${more}`;
/** Puts the cursor after the first `text`. */
async function after_(page, text) {
  await page.click('.cm-content');
  await page.evaluate((t) => {
    const w = document.createTreeWalker(document.querySelector('.cm-content'), NodeFilter.SHOW_TEXT), line = [...document.querySelectorAll('.cm-line')].find((l) => l.textContent.includes(t));
    let left = line.textContent.indexOf(t) + t.length; w.currentNode = line;
    for (let n = w.nextNode(); n; n = w.nextNode()) { if (left <= n.length) { getSelection().collapse(n, left); return; } left -= n.length; }
  }, text);
  await page.waitForTimeout(60);
}
const options = (page) => page.locator('.cm-tooltip-autocomplete li .cm-completionLabel').allInnerTexts();
const picked = (page) => page.locator('.cm-tooltip-autocomplete li[aria-selected]');

test('typing works before CodeMirror is there, and the text, cursor and undo carry over to it', { skip }, async () => {
  let go; const { page, errors, close } = await open({ hold: new Promise((ok) => { go = ok; }) }), was = await codeOf(page);
  await page.click('.ed textarea'); await page.keyboard.press(`${MOD}+a`); await page.keyboard.press('ArrowLeft'); await page.keyboard.type('// early');
  assert.ok(!await page.evaluate(() => window.__workshop.editor.full));
  go(); await page.waitForSelector('.cm-content');
  await page.keyboard.type(' bird'); await page.keyboard.press('Enter');   // goes on in the same place, without a click
  assert.equal(await codeOf(page), `// early bird\n${was}`);
  for (let i = 0; i < 5; i++) await page.keyboard.press(`${MOD}+z`);
  assert.equal(await codeOf(page), was);
  assert.deepEqual(errors, []); await close();
});

test('the change waits for a letter that’s being composed, and on a phone for its keyboard', { skip }, async () => {
  let go; const a = await open({ hold: new Promise((ok) => { go = ok; }) });
  await a.page.click('.ed textarea'); await a.page.evaluate(() => document.querySelector('.ed textarea').dispatchEvent(new CompositionEvent('compositionstart', { bubbles: true })));
  go(); await a.page.waitForTimeout(500); assert.ok(await a.page.isVisible('.ed textarea'));
  await a.page.evaluate(() => document.querySelector('.ed textarea').dispatchEvent(new CompositionEvent('compositionend', { bubbles: true })));
  await a.page.waitForSelector('.cm-content'); await a.close();
  const b = await open({ ...PHONE, hold: new Promise((ok) => { go = ok; }) });
  await b.page.tap('.ed textarea'); go(); await b.page.waitForTimeout(500); assert.ok(await b.page.isVisible('.ed textarea'));
  await b.page.keyboard.type('x'); await b.page.tap('.ws-top p'); await b.page.evaluate(() => document.activeElement.blur());
  await b.page.waitForSelector('.cm-content'); await b.close();
});

test('without CodeMirror the textarea stays, and everything still works', { skip }, async () => {
  const { page, errors, close } = await open({ hold: 'never' });
  await page.waitForFunction(() => !document.getElementById('play').disabled);
  await page.click('.ed textarea'); await page.keyboard.press(`${MOD}+a`); await page.keyboard.type('export function score(a: Action): f64 {\nreturn a.gian;');
  assert.match(await codeOf(page), /\{\n {2}return/);
  await page.keyboard.type('\n}'); await page.click('#play'); await page.waitForSelector('#errors button'); await page.click('#errors button');
  assert.equal(await page.evaluate(() => window.__workshop.editor.line), 2); assert.equal(await page.locator('.ed-n .bad').count(), 1);
  assert.deepEqual(errors, []); await close();
});

test('completion: after a dot, for functions and units, with help, and out of the way when the word is done', { skip }, async () => {
  const { page, errors, close } = await open({ code: bot('  const u = a.unit;\n  return 0;') });
  await after_(page, 'return 0'); await page.keyboard.press('Backspace');
  await page.keyboard.type('a.');
  await page.waitForSelector('.cm-tooltip-autocomplete'); assert.equal((await options(page))[0], 'isAttack'); assert.ok((await options(page)).length > 15);
  await page.keyboard.type('st'); await page.waitForFunction(() => document.querySelector('.cm-tooltip-autocomplete li[aria-selected]')?.textContent.startsWith('steps'));
  await page.waitForSelector('.cm-completionInfo'); assert.match(await page.innerText('.cm-completionInfo'), /tiles/);
  await shot(page, 'completion');
  await page.waitForTimeout(100); await page.keyboard.press('Enter');
  assert.match(await codeOf(page), /return a\.steps;/);
  await page.keyboard.type(' + defe'); await page.waitForSelector('.cm-tooltip-autocomplete'); await page.waitForTimeout(100); await page.keyboard.press('Tab');
  await page.keyboard.type('a.x, a.y)');   // the bracket it put there is typed over
  assert.match(await codeOf(page), /a\.steps \+ defense\(a\.x, a\.y\);/);
  await page.keyboard.type(' + u.h'); await page.waitForSelector('.cm-tooltip-autocomplete'); assert.ok((await options(page)).includes('hp'));
  await page.keyboard.type('p'); await page.waitForFunction(() => !document.querySelector('.cm-tooltip-autocomplete'));   // finished
  await page.keyboard.press('Enter'); assert.match(await codeOf(page), /u\.hp\n\s*;/);
  await page.keyboard.type('+ coun'); await page.waitForSelector('.cm-tooltip-autocomplete'); await page.waitForTimeout(100); await page.keyboard.press('Enter');
  await page.waitForFunction(() => [...document.querySelectorAll('.cm-tooltip-autocomplete li')].some((l) => l.textContent.startsWith('INFANTRY')));
  await page.keyboard.type('ta'); await page.waitForFunction(() => document.querySelector('.cm-tooltip-autocomplete li[aria-selected]')?.textContent.startsWith('TANK')); await page.waitForTimeout(100); await page.keyboard.press('Enter');
  assert.match(await codeOf(page), /count\(TANK\)/);
  await page.keyboard.press(`${MOD}+ArrowUp`); await page.keyboard.type('// a.'); await page.waitForTimeout(300); assert.equal(await page.locator('.cm-tooltip-autocomplete').count(), 0, 'not in a comment');
  assert.deepEqual(errors, []); await close();
});

test('what a screen reader hears: a labeled text box, and the choice it is on', { skip }, async () => {
  const { page, close } = await open({ code: bot('  return 0;') }), box = page.getByRole('textbox', { name: 'Your bot’s code' });
  await box.waitFor(); await after_(page, 'return 0'); await page.keyboard.press('Backspace'); await page.keyboard.type('a.st'); await page.waitForSelector('.cm-tooltip-autocomplete li[aria-selected]');
  const at = await box.evaluate((e) => ({ id: e.getAttribute('aria-activedescendant'), list: e.getAttribute('aria-controls'), auto: e.getAttribute('aria-autocomplete') }));
  assert.equal(at.auto, 'list'); assert.match(await page.locator(`#${at.id}`).innerText(), /steps/); assert.equal(await page.locator(`#${at.list}`).getAttribute('role'), 'listbox');
  await page.keyboard.press('Escape'); await page.keyboard.press('Escape'); await page.keyboard.press('Tab');   // and Tab leaves
  assert.ok(!await page.evaluate(() => document.activeElement.closest('.ed'))); await close();
});

test('mistakes are underlined where they are, soon after typing stops, and go away when they’re fixed', { skip }, async () => {
  const { page, errors, close } = await open({ code: bot('  const n: i32 = a.steps * 1.5;\n  return n;') });
  await page.waitForFunction(() => !document.getElementById('play').disabled); await page.waitForSelector('.cm-lintRange-error');
  assert.equal(await page.innerText('.cm-lintRange-error'), 'a.steps * 1.5'); assert.equal(await page.locator('#errors li').count(), 0, 'no list before Play');
  await page.hover('.cm-lintRange-error'); await page.waitForSelector('.cm-diagnostic'); assert.match(await page.innerText('.cm-diagnostic'), /whole number/);
  await shot(page, 'mistake');
  await page.click('#play'); await page.waitForSelector('#errors li'); assert.match(await page.innerText('#errors'), /^Line 2/);
  await after_(page, '1.5'); for (let i = 0; i < 2; i++) await page.keyboard.press('Backspace');
  await page.waitForFunction(() => !document.querySelector('.cm-lintRange-error') && !document.querySelector('#errors li'));
  await setCode(page, bot('  return 1;')); await page.waitForTimeout(900); assert.equal(await page.locator('.ed .bad').count(), 0);
  assert.deepEqual(errors, []); await close();
});

test('help for a name that’s pointed at', { skip }, async () => {
  const { page, close } = await open({ code: bot('  if (a.unit.type == ROCKET) return 1;\n  return a.steps;') });
  const on = async (word) => { const b = await page.evaluate((w) => { const l = [...document.querySelectorAll('.cm-line')].find((x) => x.textContent.includes(w)), t = document.createTreeWalker(l, NodeFilter.SHOW_TEXT), r = document.createRange(); for (let n = t.nextNode(); n; n = t.nextNode()) { const i = n.data.indexOf(w); if (i >= 0) { r.setStart(n, i); r.setEnd(n, i + w.length); return r.getBoundingClientRect().toJSON(); } } }, word); await page.mouse.move(b.x + b.width / 2, b.y + b.height / 2, { steps: 3 }); };
  await page.mouse.move(5, 5); await on('ROCKET'); await page.waitForSelector('.ed-help'); assert.match(await page.innerText('.ed-help'), /15,000 funds/);
  await page.mouse.move(5, 5); await page.waitForFunction(() => !document.querySelector('.ed-help'));
  await on('steps'); await page.waitForSelector('.ed-help'); assert.match(await page.innerText('.ed-help'), /steps: i32[\s\S]*moves/); await shot(page, 'help'); await close();
});

test('undo, indenting, search, Play by keyboard, and replaced code can be undone', { skip }, async () => {
  const { page, errors, close } = await open(), was = await codeOf(page);
  await page.waitForFunction(() => !document.getElementById('play').disabled);
  await setCode(page, bot('  return a.isBuild ? 2 : 0;')); await page.click('.cm-content'); await page.keyboard.press(`${MOD}+z`); assert.equal(await codeOf(page), was, 'replaced code');
  await setCode(page, bot('  return 0;')); await after_(page, 'f64 {'); await page.keyboard.press('Enter'); await page.keyboard.type('if (a.isBuild) {'); await page.keyboard.press('Enter'); await page.keyboard.type('return 2;');
  assert.match(await codeOf(page), /\{\n {2}if \(a\.isBuild\) \{\n {4}return 2;\n {2}\}/);
  await page.keyboard.press(`${MOD}+f`); await page.waitForSelector('.cm-search'); await page.keyboard.type('return'); await page.waitForSelector('.cm-searchMatch'); await shot(page, 'search'); await page.keyboard.press('Escape');
  await page.keyboard.press(`${MOD}+Enter`); await page.waitForSelector('#result .say'); assert.deepEqual(errors, []);
  await close();
});

test('the lines a lesson is about are marked, and stay so while typing above them', { skip }, async () => {
  const { page, close } = await open(), step = (n) => page.locator('#steps button', { hasText: new RegExp(`^${n}$`) }).click(), marked = () => page.locator('.ed-mark').allInnerTexts();
  await step(2); assert.deepEqual(await marked(), ['  if (u.type == TANK) return 100;']); await shot(page, 'mark');
  await page.click('.cm-line >> nth=0'); await page.keyboard.press('Home'); await page.keyboard.press('Enter'); assert.deepEqual(await marked(), ['  if (u.type == TANK) return 100;']);
  await step(6); assert.equal((await marked()).length, 3); await step(1); assert.equal((await marked()).length, 0); await close();
});

test('on a phone: text big enough not to zoom, a list that fits, help under it', { skip }, async () => {
  const { page, errors, close } = await open({ ...PHONE, code: bot('  return 0;') });
  const box = await page.locator('.cm-line', { hasText: 'return 0' }).locator('.n').boundingBox();
  await page.touchscreen.tap(box.x + box.width - 1, box.y + box.height / 2); await page.keyboard.press('Backspace'); await page.keyboard.type('a.st'); await page.waitForSelector('.cm-completionInfo');
  assert.ok(await page.evaluate(() => parseFloat(getComputedStyle(document.querySelector('.cm-content')).fontSize)) >= 16);
  const fit = await page.evaluate(() => { const t = document.querySelector('.cm-tooltip-autocomplete').getBoundingClientRect(), i = document.querySelector('.cm-completionInfo').getBoundingClientRect(); return { wide: document.documentElement.scrollWidth <= innerWidth, in: t.left >= 0 && t.right <= innerWidth, below: i.top >= t.top && i.right <= t.right + 1 }; });
  await shot(page, 'phone-completion');
  assert.deepEqual(fit, { wide: true, in: true, below: true });
  await page.locator('.cm-tooltip-autocomplete li', { hasText: 'steps' }).tap(); assert.match(await codeOf(page), /return a\.steps;/);
  assert.deepEqual(errors, []); await close();
});

test('the list of what score() can use: every name, and what it is when it’s picked', { skip }, async () => {
  for (const [name, opts] of [['wide', {}], ['phone', PHONE]]) {
    const { page, close } = await open(opts); await page.click('#uses summary'); await page.waitForSelector('#names button');
    const all = await page.locator('#names button').allInnerTexts(), data = await page.evaluate(() => fetch('/workshop/lib/names.json').then((r) => r.json()));
    for (const x of [...data.functions, ...data.units, ...data.classes.Action.members, ...data.classes.Unit.members]) assert.equal(all.some((t) => t.split('(')[0] === x.name), !x.old, x.name);
    await page.locator('#names button', { hasText: /^steps$/ }).click(); assert.match(await page.innerText('.names-help:visible'), /^steps: i32 How many tiles/);
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)); await page.locator('#uses').scrollIntoViewIfNeeded(); if (process.env.SHOTS) await page.locator('#uses').screenshot({ path: join(process.env.SHOTS, `uses-${name}.png`) }); await close();
  }
});

test('long lines go on below, as far in as they start, at every width, before CodeMirror and after', { skip }, async () => {
  const long = `export function score(a: Action): f64 {\n  if (a.isBuild) {\n    return ${Array.from({ length: 30 }, (_, i) => `count(TANK) * ${i}`).join(' + ')};\n  }\n  return oops;\n}\n/* one\ntwo */\n`;
  for (const [name, width] of [['wide', 1360], ['narrow', 900], ['phone', 390]]) for (const plain of [true, false]) {
    const ctx = await browser.newContext({ viewport: { width, height: 900 } }), page = await ctx.newPage();
    if (plain) await page.route('**/editor/codemirror.js', (r) => r.abort());
    await page.goto(SITE); await page.waitForFunction(() => !document.getElementById('play').disabled);
    await page.waitForSelector(plain ? '.ed textarea' : '.cm-content');
    await setCode(page, long); await page.waitForFunction(() => document.querySelector('.ed .bad'));
    const r = await page.evaluate((plain) => {
      const box = (e) => e.getBoundingClientRect(), scroller = document.querySelector(plain ? '.ed textarea' : '.cm-scroller');
      const lines = [...document.querySelectorAll(plain ? '.ed pre > div' : '.cm-line')].map(box), numbers = [...document.querySelectorAll(plain ? '.ed-n span' : '.cm-lineNumbers .cm-gutterElement')].filter((e) => box(e).height > 0).map((e) => ({ n: e.textContent, bad: e.classList.contains('bad'), ...box(e).toJSON() }));
      const out = { wide: scroller.scrollWidth - scroller.clientWidth, lines: lines.length, off: Math.max(...lines.map((l, i) => Math.abs(l.top - numbers[i].top))), rows: lines[2].height / lines[1].height, bad: numbers.filter((x) => x.bad).map((x) => x.n).join() };
      if (plain) out.tall = scroller.scrollHeight - document.querySelector('.ed pre').scrollHeight;
      else { const g = document.createRange(); g.selectNodeContents(document.querySelectorAll('.cm-line')[2]); const left = [...g.getClientRects()].filter((x) => x.width > 9), top = Math.min(...left.map((x) => x.top)); const first = document.createRange(), t = document.querySelectorAll('.cm-line')[2]; const w = document.createTreeWalker(t, 4); let n = w.nextNode(); while (!n.data.includes('return')) n = w.nextNode(); first.setStart(n, n.data.indexOf('return')); first.setEnd(n, n.data.indexOf('return') + 1); out.in = box(first).left - Math.min(...left.filter((x) => x.top > top + 5).map((x) => x.left)); out.underline = document.querySelector('.cm-lintRange-error')?.textContent; }
      return out;
    }, plain);
    const at = `${name}${plain ? ', textarea' : ''} ${JSON.stringify(r)}`;
    assert.ok(r.wide <= 0, at); assert.equal(r.lines, 9, at); assert.ok(r.off < 1.5, at); assert.ok(r.rows >= 3, at); assert.equal(r.bad, '5', at);
    if (plain) assert.ok(Math.abs(r.tall) < 1.5, at); else { assert.ok(Math.abs(r.in) < 1.5, at); assert.equal(r.underline, 'oops', at); }
    await shot(page, `wrap-${name}${plain ? '-plain' : ''}`);
    await ctx.close();
  }
});
