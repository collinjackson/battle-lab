import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { cpSync, existsSync, mkdirSync, mkdtempSync, readdirSync, readFileSync, renameSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import test from 'node:test';
import { fileURLToPath } from 'node:url';
import { get, log, save, undo } from '../tools/news-post.mjs';
import { addPublished, Conflict, init, openStore, readIndex, readPublished } from '../tools/news-store.mjs';
import { build, buildFrom, builtSlugs, feed, listPage, markdown, postPage, readPost, readPosts } from '../tools/news.mjs';

const post = (over = {}, body = 'Text.') => {
  const h = { title: 'A title', kind: 'Update', summary: 'One line.', ...over };
  return `---\n${Object.entries(h).filter(([, v]) => v).map(([k, v]) => `${k}: ${v}`).join('\n')}\n---\n${body}\n`;
};
const temp = (t) => { const d = mkdtempSync(join(tmpdir(), 'news-')); t.after(() => rmSync(d, { recursive: true, force: true })); return d; };

test('basic Markdown', () => {
  assert.equal(markdown('One **bold *both*** and *it*, `a*b*`,\nsame paragraph.\n\n## Head\n\n- a\n- b\n  more\n\n[x](/bots) [y](https://a.b/c_d?e=1&f=2)'),
    '<p>One <strong>bold <em>both</em></strong> and <em>it</em>, <code>a*b*</code>, same paragraph.</p>\n<h2>Head</h2>\n<ul><li>a</li><li>b more</li></ul>\n' +
    '<p><a href="/bots">x</a> <a href="https://a.b/c_d?e=1&amp;f=2">y</a></p>');
  assert.equal(markdown('2 * 3 * 4 [not a link]'), '<p>2 * 3 * 4 [not a link]</p>');
  assert.equal(markdown('```\na <b>\n  **c**\n```'), '<pre><code>a &lt;b&gt;\n  **c**</code></pre>');
  assert.throws(() => markdown('```\na\n\nb\n```'), /```/);
  const badges = markdown(':private: :github: at 12:30: :nope: `:webassembly:`');
  assert.match(badges, /^<p><svg class="badge"[^]*<title>Private<\/title><path [^]*<\/svg> <span class="repo badge"><img [^]*<\/span> at 12:30: :nope: <code>:webassembly:<\/code><\/p>$/);
  assert.match(markdown('[![A](/news/img/a.png)](/league)'), /^<p class="pic"><a href="\/league"><img src="\/news\/img\/a\.png" alt="A"[^>]*><\/a><\/p>$/);
  assert.throws(() => markdown('[![A](/news/img/a.png)](javascript:x)'), /a link must start/);
  assert.match(markdown('![A "chart"](/news/img/a.png)'), /<img src="\/news\/img\/a\.png" alt="A &quot;chart&quot;"/);
});

test('HTML is escaped everywhere, and only https and own-page links are allowed', () => {
  const bad = '<script>alert(1)</script>"\'&';
  const p = readPost('2026-12-30-x.md', post({ title: bad, summary: bad }, `${bad}\n\n- ${bad}\n\n## ${bad}\n\n\`${bad}\` **${bad}** [${bad}](/a"b)`));
  for (const out of [p.html, listPage([p]), postPage(p), feed([p])]) assert.ok(!out.includes('<script>alert'));
  assert.ok(p.html.includes('href="/a&quot;b"'));
  for (const u of ['javascript:alert', 'http://a.b', '//evil.com', '/\\evil.com', 'data:text/html,x', 'https:///x']) assert.throws(() => markdown(`[x](${u})`), /a link must/, u);
});

test('a post that is not right stops the deploy', (t) => {
  const F = '2026-12-30-x.md';
  assert.equal(readPost(F, post()).at, '2026-12-30T12:00:00Z');
  assert.equal(readPost(F, post({ time: '18:30' })).at, '2026-12-30T18:30:00Z');
  assert.throws(() => readPost('news.md', post()), /YYYY-MM-DD/);
  assert.throws(() => readPost('2026-02-30-x.md', post()), /no such date/);
  assert.throws(() => readPost(F, post({ time: '25:00' })), /no such date/);
  assert.throws(() => readPost(F, post({ kind: 'Rumor' })), /Update or Experiment/);
  assert.throws(() => readPost(F, post({ summary: '' })), /no summary/);
  assert.throws(() => readPost(F, post({ sumary: 'x' })), /can't read/);
  assert.throws(() => readPost(F, post({}, '')), /no text/);
  assert.throws(() => readPost(F, 'Text.'), /---/);
  const d = temp(t); mkdirSync(join(d, 'img'));
  writeFileSync(join(d, F), post({}, '![x](/news/img/a.png)'));
  assert.throws(() => readPosts(d), /no picture/);
  writeFileSync(join(d, 'img/a.png'), 'GIF');
  assert.throws(() => readPosts(d), /1200x630/);
});

// The size is all that is read of a picture.
const png = (mark = 0) => { const b = Buffer.alloc(32, mark); b.write('\x89PNG', 0, 'latin1'); b.writeUInt32BE(1200, 16); b.writeUInt32BE(630, 20); return b; };
const ONE = '2026-12-01-one.md', TWO = '2026-12-02-two.md';
/** A store with two made-up posts, one with a picture, and the folder they were saved from. */
function made(t) {
  const d = temp(t), url = join(d, 'store'), dir = join(d, 'work'), store = openStore(url);
  init(store); get(store, dir);
  writeFileSync(join(dir, ONE), post({ title: 'One' }, 'Text.\n\n![x](/news/img/a.png)\n\n[y](/stats)')); writeFileSync(join(dir, TWO), post({ title: 'Two' }));
  writeFileSync(join(dir, 'img/a.png'), png()); writeFileSync(join(dir, 'img/unused.png'), png(1));
  return { d, url, dir, store, first: save(store, dir) };
}

test('posts go to the store and come back as pages, previews and a feed', (t) => {
  const { d, store, first } = made(t), out = join(d, 'out');
  assert.deepEqual(first, [`added ${ONE}`, `added ${TWO}`, 'added a.png']);
  const posts = buildFrom(store, out), list = readFileSync(join(out, 'news.html'), 'utf8'), atom = readFileSync(join(out, 'news/feed.xml'), 'utf8');
  assert.deepEqual([...list.matchAll(/<h2><a href="\/news\/([^"]+)"/g)].map((m) => m[1]), ['two', 'one']);
  assert.equal((atom.match(/<entry>/g) ?? []).length, 2);
  assert.ok(!/ (href|src)=&quot;\//.test(atom));   // a feed reader needs whole addresses
  for (const p of posts) {
    const html = readFileSync(join(out, `news/${p.slug}.html`), 'utf8');
    for (const k of ['og:title', 'og:description', 'og:url']) assert.ok(html.includes(`property="${k}" content="`), `${p.slug}: ${k}`);
  }
  assert.ok(readFileSync(join(out, 'news/one.html'), 'utf8').includes('og:image" content="https://battlelab.tv/news/img/a.png"'));
  assert.deepEqual(readdirSync(join(out, 'news/img')), ['a.png']);
  assert.deepEqual(builtSlugs(out).sort(), ['one', 'two']);
});

test('anything missing or wrong in the store stops the deploy, and no page is written', (t) => {
  const { d, url } = made(t);
  let n = 0;
  const broken = (how, why) => {
    const s = join(d, `s${++n}`), out = join(d, `o${n}`);
    cpSync(url, s, { recursive: true }); how(s);
    assert.throws(() => buildFrom(openStore(s), out), why);
    assert.ok(!existsSync(out));
    const run = spawnSync(process.execPath, [fileURLToPath(new URL('../tools/news.mjs', import.meta.url)), out], { env: { ...process.env, NEWS_STORE: s }, encoding: 'utf8' });
    assert.equal(run.status, 1);
  };
  const edit = (f, to) => (s) => writeFileSync(join(s, f), to(readFileSync(join(s, f), 'utf8')));
  const file = (ext) => readdirSync(join(url, 'files')).find((f) => f.endsWith(ext));
  broken((s) => rmSync(s, { recursive: true }), /ENOENT/);
  broken((s) => rmSync(join(s, 'index.json')), /ENOENT/);
  broken((s) => rmSync(join(s, 'published.json')), /ENOENT/);
  broken((s) => rmSync(join(s, 'files', file('.md'))), /ENOENT/);
  broken((s) => rmSync(join(s, 'files', file('.png'))), /ENOENT/);
  broken((s) => edit(`files/${file('.md')}`, (x) => x.slice(0, -3))(s), /isn't the file that the index names/);
  broken(edit('index.json', (x) => x.slice(0, 40)), /isn't JSON/);
  broken(edit('index.json', (x) => x.replace(ONE, '../one.md')), /isn't a list of posts/);
  broken(edit('index.json', (x) => JSON.stringify({ ...JSON.parse(x), posts: {} })), /no posts/);
  broken(edit('published.json', (x) => x.replace('[]', '["gone"]')), /missing: \/news\/gone/);
  broken(edit('published.json', () => '{}'), /isn't a list of addresses/);
});

test('a post that was live keeps its address', (t) => {
  const { d, dir, store } = made(t), at = (f) => join(dir, f);
  renameSync(at(TWO), at('2026-12-02-deux.md'));        // not live yet
  assert.deepEqual(save(store, dir), ['added 2026-12-02-deux.md', `removed ${TWO}`]);
  buildFrom(store, join(d, 'out'));
  assert.equal(addPublished(store, builtSlugs(join(d, 'out'))), 2);
  assert.equal(addPublished(store, ['one']), 0);
  assert.deepEqual(readPublished(store).addresses, ['deux', 'one']);
  renameSync(at(ONE), at('2026-12-03-one.md'));         // another date is the same address
  save(store, dir);
  renameSync(at('2026-12-03-one.md'), at('2026-12-03-uno.md'));
  assert.throws(() => save(store, dir), /missing: \/news\/one$/);
  const [[, last], [rename]] = log(store);
  assert.deepEqual(last, [`removed ${ONE}`, 'added 2026-12-03-one.md']);
  assert.throws(() => undo(store, rename), /missing: \/news\/deux$/);
});

test('an edit is checked, can be undone, and never overwrites someone else\'s', (t) => {
  const { d, dir, store } = made(t), other = join(d, 'other'), text = (to) => readFileSync(join(to, TWO), 'utf8');
  get(store, other);
  const before = text(dir);
  writeFileSync(join(dir, TWO), 'not a post');
  assert.throws(() => save(store, dir), /---/);
  writeFileSync(join(dir, TWO), post({ title: 'Two' }, 'Bad edit.'));
  assert.throws(() => get(store, dir), /aren't saved/);
  assert.deepEqual(save(store, dir), [`changed ${TWO}`]);
  assert.deepEqual(save(store, dir), []);
  writeFileSync(join(other, ONE), post({ title: 'One' }, 'Theirs.'));
  const gen = readIndex(store).gen;
  assert.throws(() => save(store, other), (e) => e instanceof Conflict && e.message.includes(`changed ${TWO}`));
  assert.equal(readIndex(store).gen, gen);
  assert.deepEqual(undo(store), [`changed ${TWO}`]);
  get(store, join(d, 'after'));
  assert.equal(text(join(d, 'after')), before);
  undo(store);                                          // the undo, undone
  rmSync(join(d, 'after'), { recursive: true }); get(store, join(d, 'after'));
  assert.match(text(join(d, 'after')), /Bad edit/);
});
