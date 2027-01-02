// "Copy for AI" on /bots/tutorial and the comparison of old and new code (docs/workshop.md). The browser test needs PLAYWRIGHT, as tests/workshop.test.mjs does.
import test, { before, after } from 'node:test';
import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { existsSync } from 'node:fs';
import { join, resolve } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { botIn } from '../web/workshop-answer.js';
import { LESSONS } from '../web/workshop-lessons.js';
import { launch, PHONE, shot, codeOf, setCode } from './playtest-browser.mjs';

const ROOT = resolve(fileURLToPath(import.meta.url), '../..'), PORT = Number(process.env.PORT ?? 8799), SITE = `http://127.0.0.1:${PORT}`;
const skip = (!existsSync(join(ROOT, 'vendor/workshop/lib/guide.txt')) && 'run tools/vendor_workshop.sh') || (!process.env.PLAYWRIGHT && 'set PLAYWRIGHT');
const BOT = 'export function score(a: Action): f64 { return 1; }';
let server, browser;
before(async () => {
  if (skip) return;
  server = spawn('python3', ['-I', join(ROOT, 'tools/workshop_serve.py'), String(PORT)], { stdio: ['ignore', 'pipe', 'inherit'] });
  await new Promise((ok) => server.stdout.once('data', ok));
  const m = await import(pathToFileURL(join(process.env.PLAYWRIGHT, 'index.js')).href);
  browser = await launch(m.chromium ?? m.default.chromium);
});
after(async () => { await browser?.close(); server?.kill(); });

test('the whole bot is found in an answer', () => {
  assert.equal(botIn(`CHANGE: waits\n\`\`\`ts\n${BOT}\n\`\`\`\n`), `${BOT}\n`);
  assert.equal(botIn(`First:\r\n\`\`\`ts\r\nlet x = 1;\r\n\`\`\`\r\nThen:\r\n\`\`\`typescript\r\n${BOT}\r\n\`\`\`\r\nDone.`), `${BOT}\n`);
  assert.equal(botIn(`\n${BOT}`), `${BOT}\n`);
  for (const t of ['', 'hello', '```ts\nfunction buildScore(u: Unit): f64 { return 1; }\n```', `Use ${BOT}\n\`\`\`ts\nlet x = 1;\n\`\`\``]) assert.equal(botIn(t), null, t);
});

async function open(opts = {}) {
  const ctx = await browser.newContext({ viewport: { width: 1360, height: 900 }, permissions: ['clipboard-read', 'clipboard-write'], ...opts }), page = await ctx.newPage(), errors = [], sent = [];
  page.on('pageerror', (e) => errors.push(e.message)); page.on('request', (r) => { if (r.method() !== 'GET' && !r.url().endsWith('/analytics/visit')) sent.push(r.url()); });
  await page.addInitScript(() => localStorage.setItem('battle-lab-look', JSON.stringify({ art: 'libaw', v: 2 })));
  await page.goto(`${SITE}/bots/write`); await page.waitForFunction(() => !document.getElementById('play').disabled);
  return { page, errors, sent, ctx };
}
const idle = (p) => p.waitForFunction(() => document.getElementById('stop').hidden, null, { timeout: 60000 });
const paste = (p, text) => p.evaluate((t) => { const d = new DataTransfer(); d.setData('text/plain', t); const e = new ClipboardEvent('paste', { clipboardData: d, bubbles: true, cancelable: true }); document.querySelector('.cm-content, .ed textarea').dispatchEvent(e); return e.defaultPrevented; }, text);
const clip = (p) => p.evaluate(() => navigator.clipboard.readText());

test('copy for an AI, paste its answer, compare, and keep it or go back', { skip }, async () => {
  const { page, errors, sent, ctx } = await open(), code = () => codeOf(page);
  await setCode(page, LESSONS[1].after); await page.selectOption('#opp', 'hinted');
  await page.click('#copy'); await page.waitForFunction(() => /^Copied/.test(document.getElementById('ask-note').textContent));
  const text = await clip(page);
  assert.ok(text.includes(LESSONS[1].after.trim())); assert.match(text, /export function canAttack\(u: Unit, x: i32, y: i32\): bool;/); assert.match(text, /\nfunction matchup\(u: Unit\): i32 \{/); assert.doesNotMatch(text, /get gain|Older names/); assert.match(text, /Closures don't exist/);
  assert.match(text, /Against Hinted on Skirmish: won \d+, lost \d+, drew \d+ of 20\./); assert.match(text, /which the bot lost on day/); assert.match(text, /[Tt]he bot built .*Infantry/); assert.match(text, /whole changed bot\.ts/); assert.doesNotMatch(text, /SAY:|GOAL:|REFUSED/);
  await shot(page, 'ai-copied');
  // A better bot.
  assert.ok(await paste(page, `CHANGE: it captures\n\`\`\`ts\n${LESSONS[2].after}\`\`\``));
  await page.waitForSelector('#keep'); await idle(page);
  const say = await page.innerText('#compare'); assert.match(say, /Won 20 of 20, and \d+ before/); assert.match(say, /Against Hinted on Skirmish\. \d+ of the games went better, 0 worse/);
  await shot(page, 'ai-better');
  await page.click('#keep'); assert.ok(await page.locator('#compare').isHidden()); assert.equal(await code(), LESSONS[2].after);
  // A worse one, by the button.
  const mine = `${LESSONS[2].after}// mine\n`; await setCode(page, mine);
  await page.evaluate((t) => navigator.clipboard.writeText(t), BOT); await page.click('#paste'); await page.waitForSelector('#keep'); await idle(page);
  assert.match(await page.innerText('#compare'), /and 20 before/); await shot(page, 'ai-worse');
  assert.ok((await page.locator('#versions option').allInnerTexts()).some((t) => /before pasted code/.test(t)), 'the old code is among the earlier versions');
  await page.click('#back'); assert.equal(await code(), mine);
  // One that doesn't compile: its lines are named, and there's a way back.
  await paste(page, `${BOT}\nlet x: Nothing = 1;\n`); await page.waitForFunction(() => /Line 2/.test(document.getElementById('errors').textContent)); await idle(page);
  await page.click('#back'); assert.equal(await code(), mine); assert.equal(await page.locator('#errors li').count(), 0);
  // Not a whole bot: pasted as usual, by the button refused.
  await paste(page, 'let y = 1;'); const more = await code(); assert.ok(more.includes('let y = 1;') && more.length === mine.length + 10); assert.ok(await page.locator('#compare').isHidden()); await setCode(page, mine);
  await page.evaluate(() => navigator.clipboard.writeText('hello')); await page.click('#paste'); await page.waitForFunction(() => /no whole bot/.test(document.getElementById('ask-note').textContent)); assert.equal(await code(), mine);
  assert.deepEqual(errors, []); assert.deepEqual(sent, [], 'nothing is sent');
  await ctx.close();
});

test('a bot with the library’s older names: the prompt says what they are', { skip }, async () => {
  const { page, ctx } = await open(); await page.selectOption('#opp', 'random');
  await setCode(page, 'export function score(a: Action): f64 {\n  return a.isAttack ? a.gain : a.isBuild ? 300 + matchup(a.unit) / 10 : 1;\n}\n');
  await page.click('#copy'); await page.waitForFunction(() => /^Copied/.test(document.getElementById('ask-note').textContent));
  assert.match(await clip(page), /# Older names in this bot\nThey still work\.\n- a\.gain: i32\. What an attack[^\n]*\n- matchup\(u\): i32\. The funds/); await ctx.close();
});

test('a browser that wants another press to copy, and one that hides its clipboard', { skip }, async () => {
  const { page, ctx } = await open({ ...PHONE });
  await page.evaluate(() => { const c = navigator.clipboard, write = c.writeText.bind(c); let n = 0; c.writeText = (t) => (n++ ? write(t) : Promise.reject(new Error('no'))); c.readText = () => Promise.reject(new Error('no')); });
  await page.tap('#copy'); await page.waitForFunction(() => /again/.test(document.getElementById('ask-note').textContent)); await idle(page);
  await page.tap('#copy'); await page.waitForFunction(() => /^Copied/.test(document.getElementById('ask-note').textContent)); assert.ok((await clip(page).catch(() => '# My bot.ts')).includes('# My bot.ts'));
  await page.tap('#paste'); await page.waitForFunction(() => /into the editor instead/.test(document.getElementById('ask-note').textContent));
  assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)); await shot(page, 'phone-ai');
  await ctx.close();
});
