#!/usr/bin/env node
// The news page (/news): the posts -> news.html, news/some-title.html and news/feed.xml (Atom).
//   node tools/news.mjs OUT                deploy/web.sh runs it: reads the posts from the store (tools/news-store.mjs) and makes the pages
//   node tools/news.mjs --published OUT    after the deploy: the addresses in OUT are live, and can't go away any more
// How to write a post: docs/news.md. Everything in one is escaped. The Markdown it knows: paragraphs, "## " headings, "- " lists, "```" blocks, **bold**,
// *italic*, `code`, a bot's badge as :private:, :webassembly:, :proofs:, :committed: or :github:, [links](https://... or /page) and a picture on its own line, ![what it shows](/news/img/name.png), or [![...](...)](/page) for one that links.
import { cpSync, existsSync, mkdirSync, mkdtempSync, readdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { pathToFileURL } from 'node:url';
import { art, BADGES } from '../web/badges.js';
import { addPublished, fetchNews, NAME, openStore, readIndex, readPublished } from './news-store.mjs';

export const SITE = 'https://battlelab.tv';
export const KINDS = ['Update', 'Experiment'];
const ABOUT = 'New features, experiments and stats from Battle Lab.';

export const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]);
const okLink = (u) => /^(https:\/\/[^\s/\\]|\/(?![/\\]))[^\s\\]*$/.test(u);
const PICTURE = /^(\[)?!\[([^\]]+)\]\((\/news\/img\/[\w-]+\.png)\)(?:\]\(([^()\s]+)\))?$/;

// A badge as the League shows it: {its name here: its picture}.
const BADGE = Object.fromEntries(Object.entries(BADGES).map(([k, b]) => [b.name.toLowerCase(), `<svg class="badge" viewBox="0 0 15 15" shape-rendering="crispEdges" role="img" aria-label="${esc(b.name)} badge"><title>${esc(b.name)}</title>${
  Object.entries(art(k)).map(([fill, d]) => `<path fill="${fill}" d="${d}"/>`).join('')}</svg>`]));
BADGE.github = `<span class="repo badge">${['black', 'white'].map((c) => `<img class="on-${c === 'black' ? 'light' : 'dark'}" src="/github-mark-${c}.svg" alt="GitHub" title="GitHub">`).join('')}</span>`;

function inline(text) {
  let out = '', rest = text;
  const rules = [
    [/^:([a-z-]+):/, (m) => BADGE[m[1]] ?? esc(m[0])],
    [/^`([^`]+)`/, (m) => `<code>${esc(m[1])}</code>`],
    [/^\*\*(?=\S)(.+?)\*\*(?!\*)/, (m) => `<strong>${inline(m[1])}</strong>`],
    [/^\*(?=[^\s*])([^*]*[^\s*])\*/, (m) => `<em>${inline(m[1])}</em>`],
    [/^\[([^\]]+)\]\(([^()\s]+)\)/, (m) => {
      if (!okLink(m[2])) throw new Error(`a link must start with https:// or /: ${m[2]}`);
      return `<a href="${esc(m[2])}">${inline(m[1])}</a>`;
    }],
  ];
  outer: while (rest) {
    for (const [re, to] of rules) {
      const m = re.exec(rest);
      if (m) { out += to(m); rest = rest.slice(m[0].length); continue outer; }
    }
    const plain = /^(?:[^`*[:]+|[^])/u.exec(rest)[0];
    out += esc(plain); rest = rest.slice(plain.length);
  }
  return out;
}

/** A post's body as HTML. */
export function markdown(src) {
  return src.trim().split(/\n\s*\n/).filter(Boolean).map((block) => {
    const lines = block.split('\n').map((l) => l.trim()), pic = PICTURE.exec(block.trim());
    if (pic && !pic[1] === !pic[4]) {
      const img = `<img src="${esc(pic[3])}" alt="${esc(pic[2])}" width="1200" height="630">`;
      if (pic[4] && !okLink(pic[4])) throw new Error(`a link must start with https:// or /: ${pic[4]}`);
      return `<p class="pic">${pic[4] ? `<a href="${esc(pic[4])}">${img}</a>` : img}</p>`;
    }
    if (lines[0] === '```') {
      if (lines.length < 3 || lines.at(-1) !== '```') throw new Error('a ``` block has no blank line in it and ends with ```');
      return `<pre><code>${esc(block.trim().split('\n').slice(1, -1).join('\n'))}</code></pre>`;
    }
    if (lines.length === 1 && lines[0].startsWith('## ')) return `<h2>${inline(lines[0].slice(3))}</h2>`;
    if (lines[0].startsWith('- ')) {
      const items = [];
      for (const l of lines) l.startsWith('- ') ? items.push(l.slice(2)) : (items[items.length - 1] += ` ${l}`);
      return `<ul>${items.map((i) => `<li>${inline(i)}</li>`).join('')}</ul>`;
    }
    return `<p>${inline(lines.join(' '))}</p>`;
  }).join('\n');
}

/** A post from its file: {slug, date, at, title, kind, summary, picture, html}. picture: its first one, the link preview's. */
export function readPost(file, src) {
  const fail = (why) => { throw new Error(`${file}: ${why}`); };
  const name = NAME.exec(file) ?? fail('the name must be YYYY-MM-DD-some-title.md');
  const parts = /^---\n([^]*?)\n---\n([^]*)$/.exec(src.replace(/\r\n/g, '\n')) ?? fail('starts with title, kind and summary between two --- lines');
  const head = {};
  for (const l of parts[1].split('\n').filter((x) => x.trim())) {
    const [, k, v] = /^(title|kind|summary|time): (.*\S)\s*$/.exec(l) ?? fail(`can't read "${l}"`);
    head[k] = v;
  }
  for (const k of ['title', 'kind', 'summary']) if (!head[k]) fail(`no ${k}`);
  if (!KINDS.includes(head.kind)) fail(`kind is ${KINDS.join(' or ')}`);
  const at = `${name[1]}T${head.time ?? '12:00'}:00Z`, d = new Date(at);
  if (Number.isNaN(+d) || d.toISOString().slice(0, 16) !== at.slice(0, 16)) fail(`no such date or time: ${at}`);
  if (!parts[2].trim()) fail('no text');
  let html;
  try { html = markdown(parts[2]); } catch (e) { fail(e.message); }
  const pic = parts[2].split('\n').map((l) => PICTURE.exec(l.trim())).find(Boolean);
  return { slug: name[2], date: name[1], at, title: head.title, kind: head.kind, summary: head.summary, html, picture: pic ? { src: pic[3], alt: pic[2] } : null };
}

/** Every post in a folder, newest first. Its pictures must be there, as PNGs of 1200x630 (what Discord shows whole). */
export function readPosts(dir) {
  const posts = readdirSync(dir).filter((f) => f.endsWith('.md')).map((f) => readPost(f, readFileSync(join(dir, f), 'utf8')));
  posts.sort((a, b) => b.at.localeCompare(a.at) || a.slug.localeCompare(b.slug));
  const seen = new Set();
  for (const p of posts) {
    if (seen.has(p.slug)) throw new Error(`two posts are called ${p.slug}`);
    seen.add(p.slug);
    for (const [, src] of p.html.matchAll(/<img src="\/news\/([^"]+)"/g)) {
      if (!existsSync(join(dir, src))) throw new Error(`${p.slug}: no picture ${src}`);
      const png = readFileSync(join(dir, src)), size = png.toString('latin1', 1, 4) === 'PNG' ? `${png.readUInt32BE(16)}x${png.readUInt32BE(20)}` : 'not a PNG';
      if (size !== '1200x630') throw new Error(`${src} is ${size}; pictures are 1200x630 PNGs`);
    }
  }
  return posts;
}

/** A post's address is for good: links to it are out there. */
export function checkAddresses(published, posts) {
  const gone = published.filter((s) => !posts.some((p) => p.slug === s));
  if (gone.length) throw new Error(`published posts must keep their address; missing: ${gone.map((s) => `/news/${s}`).join(', ')}`);
}

const dayOf = (p) => new Date(p.at).toLocaleDateString('en-US', { timeZone: 'UTC', year: 'numeric', month: 'long', day: 'numeric' });
const meta = (p) => `<p class="meta"><time datetime="${p.date}">${dayOf(p)}</time> <span class="kind">${p.kind}</span></p>`;

const THEME = `<script>try { const t = localStorage.getItem('battle-lab-theme'), r = document.documentElement, P = { os: 'light', yc: 'light', bm: 'dark', ge: 'dark', bh: 'dark', nord: 'dark', tokyo: 'dark', classic: 'light' }; if (t === 'light' || t === 'dark') r.dataset.theme = t; else if (P[t]) { r.dataset.theme = P[t]; r.dataset.palette = t; } } catch {}</script>`;
const CSS = `
  main.news { display: block; flex: 0 0 auto; max-width: 680px; min-width: 0; width: 100%; box-sizing: border-box; margin: 0 auto; padding: 18px 16px 64px; overflow-wrap: anywhere; }
  main.news h1 { margin: 0; font-size: 1.6rem; line-height: 1.25; }
  .meta { margin: 0 0 4px; color: var(--muted); font-size: .85rem; }
  .kind { display: inline-block; margin-left: 6px; padding: 1px 8px; border: 1px solid var(--line); border-radius: 999px; background: var(--chip); font-size: .75rem; font-weight: 600; }
  .top { display: flex; align-items: baseline; justify-content: space-between; margin-bottom: 14px; }
  .item { padding: 18px 0; border-top: 1px solid var(--line); }
  .item h2 { margin: 0; font-size: 1.15rem; line-height: 1.3; }
  .item p:last-child { margin: 4px 0 0; }
  .post { font-size: 1rem; line-height: 1.55; }
  .post p, .post ul, .post pre { margin: 14px 0; }
  .post ul { padding-left: 22px; } .post li { margin: 6px 0; }
  .post h2 { margin: 28px 0 0; font-size: 1.15rem; }
  .pic a { display: block; } .pic a:focus-visible { outline: 2px solid var(--accent); outline-offset: 3px; border-radius: 10px; }
  .post img { display: block; width: 100%; height: auto; border: 1px solid var(--line); border-radius: 10px; box-sizing: border-box; }
  .post .badge { width: 20px; height: 20px; margin: 0 1px; padding: 0; vertical-align: -4px; }
  .post .badge img { width: 20px; height: 20px; border: 0; border-radius: 0; }
  .post .badge .on-light { display: block; } .post .badge .on-dark { display: none; }
  :root[data-theme="dark"] .post .badge .on-light { display: none; } :root[data-theme="dark"] .post .badge .on-dark { display: block; }
  @media (prefers-color-scheme: dark) { :root:not([data-theme="light"]) .post .badge .on-light { display: none; } :root:not([data-theme="light"]) .post .badge .on-dark { display: block; } }
  .post code { font-size: .88em; }
  .post pre { padding: 10px 12px; border: 1px solid var(--line); border-radius: 8px; background: var(--panel); overflow-x: auto; overflow-wrap: normal; }
  .back { margin: 32px 0 0; }`;

function page({ title, tab, about, path, type, picture, extra = '', body }) {
  return `<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>${esc(tab)}</title>
<meta name="description" content="${esc(about)}">
<link rel="canonical" href="${SITE}${path}">
<meta property="og:type" content="${type}">
<meta property="og:site_name" content="Battle Lab">
<meta property="og:title" content="${esc(title)}">
<meta property="og:description" content="${esc(about)}">
<meta property="og:url" content="${SITE}${path}">
${picture ? `<meta property="og:image" content="${SITE}${picture.src}">
<meta property="og:image:width" content="1200">
<meta property="og:image:height" content="630">
<meta property="og:image:alt" content="${esc(picture.alt)}">
` : ''}${extra}<meta name="twitter:card" content="${picture ? 'summary_large_image' : 'summary'}">
<link rel="alternate" type="application/atom+xml" title="Battle Lab news" href="/news/feed.xml">
<link rel="icon" href="/favicon.svg" type="image/svg+xml">
<link rel="stylesheet" href="/lab.css">
<link rel="stylesheet" href="/theme-classic.css">
${THEME}
<style>${CSS}
</style>
</head>
<body data-page="news">
<header>
  <h1><a href="/" style="color:inherit;text-decoration:none">Battle Lab</a></h1>
  <nav class="pages site-nav" data-current="news" aria-label="Site"></nav><script src="/nav.js"></script>
  <div class="controls" id="controls"></div>
</header>
<main class="news">
${body}
</main>
<script src="/config.js"></script>
<script src="/visit.js" defer></script>
<script type="module" src="/page-sound.js"></script>
<script src="/site-foot.js"></script>
</body>
</html>
`;
}

export const listPage = (posts) => page({
  title: 'Battle Lab news', tab: 'Battle Lab · News', about: ABOUT, path: '/news', type: 'website', picture: posts.find((p) => p.picture)?.picture,
  body: `  <div class="top"><h1>News</h1><a href="/news/feed.xml">Feed</a></div>\n${posts.map((p) => `  <article class="item">
    ${meta(p)}
    <h2><a href="/news/${p.slug}">${esc(p.title)}</a></h2>
    <p>${esc(p.summary)}</p>
  </article>`).join('\n')}`,
});

export const postPage = (p) => page({
  title: p.title, tab: `${p.title} · Battle Lab`, about: p.summary, path: `/news/${p.slug}`, type: 'article', picture: p.picture,
  extra: `<meta property="article:published_time" content="${p.at}">\n`,
  body: `  ${meta(p)}\n  <h1>${esc(p.title)}</h1>\n  <article class="post">\n${p.html}\n  </article>\n  <p class="back"><a href="/news">All news</a></p>`,
});

/** The Atom feed: the newest 30 posts, whole, with full addresses. */
export function feed(posts) {
  const full = (html) => html.replace(/ (href|src)="\//g, ` $1="${SITE}/`);
  return `<?xml version="1.0" encoding="utf-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
<title>Battle Lab news</title>
<id>${SITE}/news</id>
<link href="${SITE}/news"/>
<link rel="self" href="${SITE}/news/feed.xml"/>
<updated>${posts[0]?.at ?? '2026-12-30T12:00:00Z'}</updated>
<author><name>Battle Lab</name></author>
${posts.slice(0, 30).map((p) => `<entry>
<title>${esc(p.title)}</title>
<id>${SITE}/news/${p.slug}</id>
<link href="${SITE}/news/${p.slug}"/>
<published>${p.at}</published>
<updated>${p.at}</updated>
<category term="${p.kind}"/>
<summary>${esc(p.summary)}</summary>
<content type="html">${esc(full(p.html))}</content>
</entry>`).join('\n')}
</feed>
`;
}

export function build(dir, out) {
  const posts = readPosts(dir);
  mkdirSync(join(out, 'news'), { recursive: true });
  cpSync(join(dir, 'img'), join(out, 'news', 'img'), { recursive: true });
  writeFileSync(join(out, 'news.html'), listPage(posts));
  for (const p of posts) writeFileSync(join(out, 'news', `${p.slug}.html`), postPage(p));
  writeFileSync(join(out, 'news', 'feed.xml'), feed(posts));
  return posts;
}

/** The pages from the store, whole or not at all. */
export function buildFrom(store, out) {
  const dir = mkdtempSync(join(tmpdir(), 'news-'));
  try {
    const index = readIndex(store), { addresses } = readPublished(store);
    fetchNews(store, index, dir);
    const posts = readPosts(dir);
    if (!posts.length) throw new Error('the store has no posts');
    checkAddresses(addresses, posts);
    return build(dir, out);
  } finally { rmSync(dir, { recursive: true, force: true }); }
}
export const builtSlugs = (out) => readdirSync(join(out, 'news')).filter((f) => f.endsWith('.html')).map((f) => f.slice(0, -5));

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const [a, b] = process.argv.slice(2);
  if (!a || (a === '--published' ? !b : a.startsWith('-'))) { console.error('usage: node tools/news.mjs OUT, or --published OUT'); process.exit(1); }
  try {
    if (a === '--published') console.log(`news: ${addPublished(openStore(), builtSlugs(b))} new addresses are live`);
    else console.log(`news: ${buildFrom(openStore(), a).length} posts`);
  } catch (e) { console.error(`news.mjs: ${e.message}`); process.exit(1); }
}
