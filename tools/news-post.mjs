#!/usr/bin/env node
// Add, change, preview and undo the news page's posts, which are in Battle Lab's bucket (tools/news-store.mjs; how to write one: docs/news.md).
//   node tools/news-post.mjs get              the posts and pictures, into var/news (not committed)
//   node tools/news-post.mjs preview [PORT]   var/news as the site will show it, on this computer only
//   node tools/news-post.mjs save             checks var/news and makes it the news. The next web deploy publishes it, whoever runs it
//   node tools/news-post.mjs log              the changes, newest first
//   node tools/news-post.mjs undo [CHANGE]    puts the news back to what it was before the last change, or before that one and all after it
// NEWS_DIR=another folder, NEWS_STORE=another store (a folder works).
import { existsSync, mkdirSync, mkdtempSync, readdirSync, readFileSync, rmSync, statSync, writeFileSync } from 'node:fs';
import { createServer } from 'node:http';
import { tmpdir } from 'node:os';
import { extname, join, normalize } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { build, checkAddresses, readPosts } from './news.mjs';
import { Conflict, fetchNews, init, openStore, putFile, readHistory, readIndex, readPublished, sha256, writeIndex } from './news-store.mjs';

const ROOT = fileURLToPath(new URL('..', import.meta.url)), BASE = '.base.json';
const same = (a, b) => JSON.stringify(Object.entries(a).sort()) === JSON.stringify(Object.entries(b).sort());

/** The news in a folder, as an index has it. Only the pictures that a post shows count. */
function inFolder(dir) {
  const posts = readPosts(dir), used = new Set(posts.flatMap((p) => [...p.html.matchAll(/<img src="\/news\/img\/([^"]+)"/g)].map((m) => m[1])));
  const shas = (names, at) => Object.fromEntries(names.sort().map((f) => [f, sha256(readFileSync(join(dir, at, f)))]));
  return { list: posts, posts: shas(readdirSync(dir).filter((f) => f.endsWith('.md')), ''), pictures: shas([...used], 'img') };
}
const filesIn = (dir) => {
  const all = (at, re) => (existsSync(join(dir, at)) ? readdirSync(join(dir, at)).filter((f) => re.test(f)) : []);
  return Object.fromEntries([...all('', /\.md$/).map((f) => [f, f]), ...all('img', /\.png$/).map((f) => [f, join('img', f)])].map(([f, p]) => [f, sha256(readFileSync(join(dir, p)))]));
};
/** ["added x", "changed y", "removed z"] from one index to another. */
export function changes(was, now) {
  const a = { ...was.posts, ...was.pictures }, b = { ...now.posts, ...now.pictures };
  return [...new Set([...Object.keys(a), ...Object.keys(b)])].sort().filter((f) => a[f] !== b[f]).map((f) => `${!a[f] ? 'added' : !b[f] ? 'removed' : 'changed'} ${f}`);
}

export function get(store, dir) {
  const base = join(dir, BASE);
  if (existsSync(dir) && readdirSync(dir).length) {
    if (!existsSync(base)) throw new Error(`${dir} isn't empty, and isn't from "get"`);
    const b = JSON.parse(readFileSync(base, 'utf8'));
    if (!same(filesIn(dir), { ...b.posts, ...b.pictures })) throw new Error(`${dir} has changes that aren't saved. Save them, or move the folder away`);
  }
  const index = readIndex(store), fresh = mkdtempSync(join(tmpdir(), 'news-'));
  try {
    fetchNews(store, index, fresh);      // whole, before anything here goes
    rmSync(dir, { recursive: true, force: true }); mkdirSync(join(dir, 'img'), { recursive: true });
    for (const [f, at] of [...Object.keys(index.posts).map((f) => [f, f]), ...Object.keys(index.pictures).map((f) => [f, join('img', f)])]) writeFileSync(join(dir, at), readFileSync(join(fresh, at)));
    writeFileSync(base, JSON.stringify({ gen: index.gen, posts: index.posts, pictures: index.pictures }));
  } finally { rmSync(fresh, { recursive: true, force: true }); }
  return Object.keys(index.posts).length;
}

export function save(store, dir) {
  if (!existsSync(join(dir, BASE))) throw new Error(`no news in ${dir}: run "get" first`);
  const base = JSON.parse(readFileSync(join(dir, BASE), 'utf8')), now = inFolder(dir), index = readIndex(store);
  if (!now.list.length) throw new Error('no posts');
  if (index.gen !== base.gen) throw new Conflict(`the news was changed by someone else since you ran "get" (${changes(base, index).join(', ') || 'and changed back'}). Move ${dir} away, run "get" and make your change again`);
  const diff = changes(base, now);
  if (!diff.length) return diff;
  checkAddresses(readPublished(store).addresses, now.list);
  for (const f of Object.keys(now.posts)) if (now.posts[f] !== base.posts[f]) now.posts[f] = putFile(store, readFileSync(join(dir, f)), 'md');
  for (const f of Object.keys(now.pictures)) if (now.pictures[f] !== base.pictures[f]) now.pictures[f] = putFile(store, readFileSync(join(dir, 'img', f)), 'png');
  writeIndex(store, base.gen, now.posts, now.pictures);
  writeFileSync(join(dir, BASE), JSON.stringify({ gen: readIndex(store).gen, posts: now.posts, pictures: now.pictures }));
  return diff;
}

/** [[change, what it did]], newest first. */
export function log(store) {
  const names = store.list('history'), all = [...names.map((n) => readHistory(store, n)), readIndex(store)];
  return names.map((n, i) => [n.replace(/\.json$/, ''), changes(all[i], all[i + 1])]).reverse();
}

export function undo(store, change) {
  const names = store.list('history'), name = change ? `${change}.json` : names.at(-1);
  if (!names.includes(name)) throw new Error(change ? `no change ${change}` : 'there is nothing to undo');
  const index = readIndex(store), old = readHistory(store, name), dir = mkdtempSync(join(tmpdir(), 'news-'));
  try {
    fetchNews(store, old, dir);
    const posts = readPosts(dir);
    if (!posts.length) throw new Error('there were no posts before that');
    checkAddresses(readPublished(store).addresses, posts);
  } finally { rmSync(dir, { recursive: true, force: true }); }
  writeIndex(store, index.gen, old.posts, old.pictures);
  return changes(index, old);
}

const TYPES = { '.html': 'text/html; charset=utf-8', '.js': 'text/javascript', '.css': 'text/css', '.svg': 'image/svg+xml', '.png': 'image/png', '.xml': 'application/xml' };
function preview(dir, port) {
  const out = mkdtempSync(join(tmpdir(), 'news-'));
  const server = createServer((q, r) => {
    const p = normalize(new URL(q.url, 'http://x').pathname);
    try {
      if (/^\/news(\/|$)/.test(p)) build(dir, out);        // again at each look, so that a reload shows an edit
    } catch (e) { r.writeHead(500, { 'content-type': 'text/plain; charset=utf-8' }); return r.end(e.message); }
    const f = [out, join(ROOT, 'web')].flatMap((d) => [join(d, p), join(d, `${p}.html`)]).find((x) => existsSync(x) && statSync(x).isFile());
    r.writeHead(f ? 200 : 404, { 'content-type': TYPES[extname(f ?? '')] ?? 'application/octet-stream', 'cache-control': 'no-store' });
    r.end(f && p !== '/visit.js' ? readFileSync(f) : '');      // a look here isn't a visit
  });
  process.on('exit', () => rmSync(out, { recursive: true, force: true }));
  for (const s of ['SIGINT', 'SIGTERM']) process.on(s, () => process.exit());
  build(dir, out);
  server.listen(port, '127.0.0.1', () => console.log(`http://127.0.0.1:${port}/news (Ctrl-C stops it)`));
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const [cmd, arg] = process.argv.slice(2), dir = process.env.NEWS_DIR || join(ROOT, 'var', 'news'), store = openStore();
  const say = (list) => list.forEach((x) => console.log(x));
  try {
    if (cmd === 'get') console.log(`${get(store, dir)} posts in ${dir}`);
    else if (cmd === 'preview') preview(dir, Number(arg) || 8979);
    else if (cmd === 'save') { const d = save(store, dir); say(d); console.log(d.length ? 'Saved. The next web deploy publishes it.' : 'Nothing has changed.'); }
    else if (cmd === 'log') say(log(store).map(([n, d]) => `${n}  ${d.join(', ')}`));
    else if (cmd === 'undo') { say(undo(store, arg)); console.log('Undone. The next web deploy publishes it.'); }
    else if (cmd === 'init') { init(store); console.log('An empty store.'); }        // once, for a new one
    else throw new Error('usage: node tools/news-post.mjs get | preview [PORT] | save | log | undo [CHANGE]');
  } catch (e) { console.error(`news-post.mjs: ${e.message}`); process.exit(1); }
}
