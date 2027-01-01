// The bot authors' guide at /bots/guide (tools/bot_guide.py from docs/bot-api.md, in web/bot-guide.html). The last test needs a
// browser (playtest-browser.mjs).
import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { existsSync, mkdtempSync, readFileSync, realpathSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, relative } from 'node:path';
import test, { after } from 'node:test';
import { PHONE, WEB, shot, site, skip } from './playtest-browser.mjs';

const ROOT = join(WEB, '..'), TOOL = join(ROOT, 'tools/bot_guide.py'), OUT = realpathSync(mkdtempSync(join(tmpdir(), 'bot-guide-')));
after(() => rmSync(OUT, { recursive: true, force: true }));
const run = (...args) => execFileSync('python3', ['-I', TOOL, OUT, ...args], { stdio: 'pipe' });
run();
const page = readFileSync(join(OUT, 'bots/guide.html'), 'utf8'), md = readFileSync(join(ROOT, 'docs/bot-api.md'), 'utf8');
const main = page.slice(page.indexOf('<main'), page.indexOf('</main>'));

test('every heading has GitHub’s anchor', () => {
  const seen = {}, want = md.replace(/^```[\s\S]*?^```/gm, '').split('\n').filter((l) => /^#{1,6} /.test(l)).map((l) => {
    const s = l.replace(/^#+ +/, '').replace(/\[([^\]]*)\]\([^)]*\)/g, '$1').replace(/[`*]/g, '').toLowerCase().replace(/[^\p{L}\p{N}_ -]/gu, '').replace(/ /g, '-');
    const n = seen[s] ?? 0; seen[s] = n + 1;
    return n ? `${s}-${n}` : s;
  });
  assert.ok(want.includes('rated-games'));
  assert.deepEqual([...main.matchAll(/<h\d id="([^"]*)">/g)].map((m) => m[1]), want);
});

test('a renamed part keeps its old anchor, and visitors don’t read of sealing', () => {
  assert.ok(main.includes('<span id="sealed-bots"></span><h3 id="private-bots">Private bots</h3>')); assert.equal(main.split('id="sealed-bots"').length, 2);
  const text = main.replace(/<(code|pre)[^>]*>[\s\S]*?<\/\1>/g, '').replace(/<[^>]*>/g, '');
  assert.deepEqual(text.match(/.*seal(?!ed bots, with COs picked).*/gi) ?? [], []);
});

test('no link is left broken, and the bot downloads', () => {
  const ids = new Set([...main.matchAll(/ id="([^"]*)"/g)].map((m) => m[1]));
  for (const [, href] of main.matchAll(/href="([^"]*)"/g)) {
    if (href.startsWith('#')) assert.ok(ids.has(href.slice(1)), href);
    else if (href.startsWith('/')) assert.ok(existsSync(join(OUT, href)) || existsSync(join(WEB, href)), href);
    else assert.match(href, /^(https?:|mailto:)/);
  }
  assert.equal(readFileSync(join(OUT, 'bots/guide/bot.py'), 'utf8'), /^```python\n([\s\S]*?)^```/m.exec(md)[1]);
  assert.match(main, /href="https:\/\/github\.com\/collinjackson\/battle-lab\/blob\/main\/docs\/bot-api\.md">Also on GitHub</);
});

test('raw HTML is text, a repo file is on GitHub, and what can’t be shown stops the build', () => {
  const source = join(OUT, 'x.md'), from = relative(ROOT, source);
  const build = (text) => { writeFileSync(source, text); run(from); return readFileSync(join(OUT, 'bots/guide.html'), 'utf8'); };
  const up = relative(join(source, '..'), join(ROOT, 'server/api_bots.py'));
  const html = build(`# T\n\n<script>alert(1)</script> \`<b>\` [code](${up})\n`);
  assert.ok(html.includes('&lt;script&gt;alert(1)&lt;/script&gt; <code>&lt;b&gt;</code> <a href="https://github.com/collinjackson/battle-lab/blob/main/server/api_bots.py">code</a>'));
  for (const bad of ['[x](no-such-file.md)', '[x](#no-such-heading)', '[x](javascript:alert)', '![x](a.png)', '> quoted', '```\nnot closed']) assert.throws(() => build(`# T\n\n${bad}\n`), undefined, bad);
  run();
});

test('the guide is there as Markdown too, and llms.txt sends coding agents to it', () => {
  const plain = readFileSync(join(OUT, 'bots/guide.md'), 'utf8'), llms = readFileSync(join(WEB, 'llms.txt'), 'utf8'), web = readFileSync(join(ROOT, 'deploy/web.sh'), 'utf8');
  const bare = (t) => t.replace(/^```[\s\S]*?^```/gm, '');
  assert.equal(plain.split('\n').length, md.split('\n').length);
  assert.equal(/^```python\n([\s\S]*?)^```/m.exec(plain)[1], /^```python\n([\s\S]*?)^```/m.exec(md)[1]);
  for (const [, href] of bare(plain).matchAll(/\]\(([^()\s]+)\)/g)) assert.match(href, /^(https?:|mailto:|#)/);
  for (const f of ['guide.md', 'guide/bot.py']) assert.ok(llms.includes(`https://battlelab.tv/bots/${f}`) && existsSync(join(OUT, 'bots', f)), f);
  // What both say: if one changes, so must the other.
  for (const fact of ['6 of them|After 6', '300 seconds a turn|A turn: 300 seconds', '110 seconds a decision|110 seconds for each decision', '60 minutes for a whole game|60 minutes of thinking for a whole game', '6 cents a month', '2 CPUs', '8 GB',
    'check my-folder --start "python bot.py"', 'nextCursor', 'carriedBy', 'BATTLE_LAB_BOT_URL', 'Test connection', '"Get verified (optional)"', 'read -rs BATTLE_LAB_BOT_KEY && export BATTLE_LAB_BOT_KEY']) {
    const [a, b = a] = fact.split('|'), flat = (t) => t.replace(/\s+/g, ' ').replaceAll('**', '');
    assert.ok(flat(llms).includes(a), `llms.txt: ${a}`); assert.ok(flat(md).includes(b), `the guide: ${b}`);
  }
  assert.ok(web.includes('cp $HERE/web/llms.txt $OUT/'));
  assert.ok(web.includes('/bots/:name([^/.]+)'), 'an address with a dot is a file or nothing, never a bot’s page');
  for (const f of ['bots.html', 'bot-guide.html']) assert.match(readFileSync(join(WEB, f), 'utf8'), /<link rel="alternate" type="text\/markdown" href="\/(llms\.txt|bots\/guide\.md)"/);
  assert.ok(page.includes('<a href="/llms.txt">battlelab.tv/llms.txt</a>') && page.includes('<a href="/bots/guide.md">'));
});

test('the site builds it, and /bots links to it', () => {
  assert.match(readFileSync(join(ROOT, 'deploy/web.sh'), 'utf8'), /tools\/bot_guide\.py \$OUT/);
  assert.match(readFileSync(join(WEB, 'bots.html'), 'utf8'), /<a href="\/bots\/guide">The guide<\/a>/);
});

test('it fits the screen', { skip }, () => site(async (browser, at) => {
  for (const [size, view] of [['phone', PHONE], ['wide', { viewport: { width: 1280, height: 900 } }]]) {
    const c = await browser.newContext(view), p = await c.newPage(), bad = [];
    p.on('pageerror', (e) => bad.push(e.message));
    await p.route((u) => u.pathname === '/bots/guide', (r) => r.fulfill({ body: readFileSync(join(OUT, 'bots/guide.html'), 'utf8'), contentType: 'text/html' }));
    await p.goto(`${at}/bots/guide`);
    assert.ok(await p.evaluate(() => document.documentElement.scrollWidth <= innerWidth), 'the page is wider than the screen');
    await shot(p, `bot-guide-${size}`);
    await p.goto(`${at}/bots/guide#rated-games`);
    assert.ok(await p.locator('#rated-games').evaluate((e) => e.getBoundingClientRect().top < innerHeight && e.getBoundingClientRect().bottom > 0));
    await shot(p, `bot-guide-${size}-practice`);
    assert.deepEqual(bad, []);
  }
}));
