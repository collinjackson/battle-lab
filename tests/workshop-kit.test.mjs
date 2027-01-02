// The ways on from /bots/tutorial: how to add the bot to the site, and the folder for a coding agent, there and back (docs/workshop.md). Needs PLAYWRIGHT,
// as tests/workshop.test.mjs does, and unzip.
import test, { before, after } from 'node:test';
import assert from 'node:assert/strict';
import { execFile, spawn } from 'node:child_process';
import { existsSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { promisify } from 'node:util';
import { LESSONS } from '../web/workshop-lessons.js';
import { launch, PHONE, shot, codeOf, setCode } from './playtest-browser.mjs';

const ROOT = resolve(fileURLToPath(import.meta.url), '../..'), PORT = Number(process.env.PORT ?? 8799), SITE = `http://127.0.0.1:${PORT}`, sh = promisify(execFile);
const skip = (!existsSync(join(ROOT, 'vendor/workshop/kit/AGENTS.md')) && 'run tools/vendor_workshop.sh') || (!process.env.PLAYWRIGHT && 'set PLAYWRIGHT');
let server, browser, dir;
before(async () => {
  if (skip) return;
  dir = mkdtempSync(join(tmpdir(), 'battle-lab-kit-'));
  server = spawn('python3', ['-I', join(ROOT, 'tools/workshop_serve.py'), String(PORT)], { stdio: ['ignore', 'pipe', 'inherit'] });
  await new Promise((ok) => server.stdout.once('data', ok));
  const m = await import(pathToFileURL(join(process.env.PLAYWRIGHT, 'index.js')).href);
  browser = await launch(m.chromium ?? m.default.chromium);
});
after(async () => { await browser?.close(); server?.kill(); if (dir) rmSync(dir, { recursive: true }); });
async function open(path, opts = {}) {
  const ctx = await browser.newContext({ viewport: { width: 1360, height: 900 }, permissions: ['clipboard-read', 'clipboard-write'], ...opts }), page = await ctx.newPage(), errors = [];
  page.setDefaultTimeout(60000); page.on('pageerror', (e) => errors.push(e.message));
  await page.addInitScript(() => localStorage.setItem('battle-lab-look', JSON.stringify({ art: 'libaw', v: 2 })));
  await page.goto(`${SITE}${path}`); await page.waitForFunction(() => !document.getElementById('play').disabled);
  return { page, errors, ctx };
}
const idle = (p) => p.waitForFunction(() => document.getElementById('stop').hidden);
const save = async (p, id, name) => { const [d] = await Promise.all([p.waitForEvent('download'), p.click(id)]); assert.equal(d.suggestedFilename(), name); const f = join(dir, name); await d.saveAs(f); return f; };

test('the way out is always there: from lesson 1, after the last lesson, and after a won test', { skip }, async () => {
  const { page, errors, ctx } = await open('/bots/tutorial');
  assert.deepEqual(await page.locator('#steps button').allInnerTexts(), ['1', '2', '3', '4', '5', '6', 'Free play', 'Add it to Battle Lab', 'Use your own coding agent']);
  await page.click('#steps button:nth-child(1)'); await shot(page, 'way-lesson');
  await page.click('#to-add'); assert.match(await page.innerText('#way'), /GitHub release/); assert.deepEqual(await page.locator('#way a').evaluateAll((l) => l.map((a) => a.getAttribute('href'))), ['https://github.com/new', '/bots/new#webassembly', '/bots/guide#open-source-bots-that-run-here']); await shot(page, 'way-add');
  const wasm = readFileSync(await save(page, '#way-wasm', 'battle-lab-bot.wasm')); assert.equal(wasm.subarray(1, 4).toString(), 'asm'); await idle(page);
  await page.click('#way-close'); assert.ok(await page.locator('#way').isHidden());
  await page.click('#steps button:nth-child(7)'); await page.waitForFunction(() => document.getElementById('lesson').hidden);   // one click to free play
  await page.click('#steps button:nth-child(6)'); await page.waitForFunction(() => !document.getElementById('lesson').hidden);
  await page.click('#show'); await page.click('#play'); await page.waitForSelector('#done-add'); await idle(page);
  await page.click('#done-add'); await page.waitForSelector('#way:not([hidden])');
  assert.equal(await codeOf(page), LESSONS[5].after); assert.ok(await page.locator('#lesson').isHidden());
  await page.click('#way-close'); await page.selectOption('#opp', 'random'); await page.click('#test'); await page.waitForSelector('#won-add'); await idle(page); await shot(page, 'way-won');
  await page.click('#won-add'); assert.ok(await page.locator('#way').isVisible());
  assert.deepEqual(errors, []); await ctx.close();
});

test('the folder: out, changed, built and tested with Node, and back', { skip, timeout: 240000 }, async () => {
  const { page, errors, ctx } = await open('/bots/write');
  await setCode(page, LESSONS[2].after); await page.selectOption('#opp', 'greedy');
  await page.click('#agent'); await shot(page, 'way-agent');
  await page.click('#copy-agent'); assert.match(await page.evaluate(() => navigator.clipboard.readText()), /^Read AGENTS\.md here .* Greedy on Skirmish/);
  await sh('unzip', ['-q', await save(page, '#folder', 'battle-lab-bot.zip'), '-d', dir]);
  const at = join(dir, 'battle-lab-bot'), lab = (...a) => sh(process.execPath, ['lab.mjs', ...a], { cwd: at }).then((r) => r.stdout, (e) => e.stderr);
  assert.equal(readFileSync(join(at, 'bot.ts'), 'utf8'), LESSONS[2].after);
  assert.match(readFileSync(join(at, 'AGENTS.md'), 'utf8'), /node lab\.mjs test[\s\S]*Closures don't exist[\s\S]*export function canAttack[\s\S]*\nfunction matchup/);
  // The same module and the same games as the page's.
  assert.match(await lab('build'), /^bot\.wasm: \d+ bytes/);
  assert.deepEqual(readFileSync(join(at, 'bot.wasm')), readFileSync(await save(page, '#wasm', 'battle-lab-bot.wasm'))); await idle(page);
  await page.click('#test'); await page.waitForFunction(() => /^Won/.test(document.querySelector('#tests .say')?.textContent)); await idle(page);
  const won = (await page.innerText('#tests .say')).match(/^Won (\d+)/)[1], out = await lab('test');
  assert.match(out, new RegExp(`\nWon ${won} of 20 against greedy on skirmish`)); assert.equal(out.match(/^Game/gm).length, 20);
  assert.match(await lab('play', '3'), /[Tt]he bot built .*Infantry|built .*Infantry/);
  assert.match(await lab('test', 'nobody'), /No opponent/); assert.match(await lab('test', 'random', '../../x'), /No map/);
  writeFileSync(join(at, 'bot.ts'), `${LESSONS[2].after}let x: Nothing = 1;\n`); assert.match(await lab('build'), /^bot\.ts:\d+:\d+: /);
  // A better bot, back in the page.
  writeFileSync(join(at, 'bot.ts'), LESSONS[4].after); await lab('build');
  await page.setInputFiles('#way input[type=file]', join(at, 'bot.ts')); await page.waitForSelector('#keep'); await idle(page);
  assert.match(await page.innerText('#compare'), new RegExp(`Won \\d+ of 20, and ${won} before`)); await page.click('#keep'); assert.equal(await codeOf(page), LESSONS[4].after);
  // A much worse one: the way back comes first, and the result can go to the AI.
  await page.click('#agent'); writeFileSync(join(at, 'bot.ts'), 'export function score(a: Action): f64 { return 1; }\n');
  await page.setInputFiles('#way input[type=file]', join(at, 'bot.ts')); await page.waitForSelector('#retry'); await idle(page);
  assert.deepEqual(await page.locator('#compare button').allInnerTexts(), ['Go back', 'Copy the result for AI', 'Keep it anyway']); assert.match(await page.locator('#back').getAttribute('class'), /\bgo\b/); await shot(page, 'way-worse');
  await page.click('#retry'); await page.waitForFunction(() => /^Copied/.test(document.getElementById('ask-note').textContent));
  const text = await page.evaluate(() => navigator.clipboard.readText());
  assert.ok(text.includes(LESSONS[4].after.trim())); assert.match(text, /It won \d+ of 20 games against Greedy on Skirmish with the code below, and \d+ with/); assert.match(text, /which the bot lost on day[\s\S]*The bot's \d+ attacks/);
  assert.equal(await codeOf(page), LESSONS[4].after);
  assert.deepEqual(errors, []); await ctx.close();
});

test('on a phone', { skip }, async () => {
  const { page, errors, ctx } = await open('/bots/tutorial', { ...PHONE });
  for (const id of ['#to-add', '#to-agent']) { await page.tap(id); assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), id); await shot(page, `phone-way${id.slice(1)}`); }
  assert.deepEqual(errors, []); await ctx.close();
});
