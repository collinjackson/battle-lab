// Where the news page's posts are kept: a folder of Battle Lab's private bucket, not this repo (docs/news.md).
//   index.json       {format, saved, posts: {"2027-01-31-some-title.md": sha256}, pictures: {"name.png": sha256}}: the news as it is now
//   files/SHA256.md  the posts and pictures themselves. A file is never changed or deleted, so an earlier copy is always there
//   history/*.json   index.json as it was before each change
//   published.json   {format, addresses: ["some-title"]}: every address that was ever live. It only grows
// Reading is all or nothing: a file that is missing, or isn't the one the index names, is an error, never a shorter list of posts.
import { execFileSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import { copyFileSync, existsSync, mkdirSync, mkdtempSync, readdirSync, readFileSync, renameSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { basename, dirname, join } from 'node:path';

export const NEWS_STORE = process.env.NEWS_STORE || `gs://${process.env.BUCKET || 'comtower-battle-lab'}/battle-lab/news`;
const FORMAT = 'battle-lab-news-v1';
export const NAME = /^(\d{4}-\d\d-\d\d)-([a-z0-9]+(?:-[a-z0-9]+)*)\.md$/;
const PICTURE = /^[\w-]+\.png$/, SHA = /^[0-9a-f]{64}$/, SLUG = /^[a-z0-9]+(?:-[a-z0-9]+)*$/;
export const sha256 = (data) => createHash('sha256').update(data).digest('hex');
/** Somebody else wrote it since it was read. */
export class Conflict extends Error {}

/** A folder on this computer, for tests and for trying things out. A file's generation is its sha256, and '0' is no file. */
class LocalStore {
  constructor(dir) { this.dir = dir; }
  gen(name) { const p = join(this.dir, name); return existsSync(p) ? sha256(readFileSync(p)) : '0'; }
  read(name) { const data = readFileSync(join(this.dir, name)); return { data, gen: sha256(data) }; }
  write(name, data, gen) {
    if (this.gen(name) !== gen) throw new Conflict(`${name} was changed by someone else`);
    const p = join(this.dir, name);
    mkdirSync(dirname(p), { recursive: true });
    writeFileSync(`${p}.tmp`, data); renameSync(`${p}.tmp`, p);
  }
  fetch(names, to) { for (const n of names) copyFileSync(join(this.dir, n), join(to, basename(n))); }
  list(folder) { const d = join(this.dir, folder); return existsSync(d) ? readdirSync(d).filter((f) => !f.endsWith('.tmp')).sort() : []; }
}

/** Cloud Storage through gcloud, with the configuration that deploy/web.sh uses. */
class GcsStore {
  constructor(url) { this.url = url.replace(/\/+$/, ''); }
  run(...args) {
    const env = { ...process.env, CLOUDSDK_ACTIVE_CONFIG_NAME: process.env.CLOUDSDK_ACTIVE_CONFIG_NAME || process.env.GCLOUD_CONFIG || 'com-tower', CLOUDSDK_CORE_DISABLE_PROMPTS: '1' };
    try { return execFileSync('gcloud', ['storage', ...args], { env, maxBuffer: 1 << 26, stdio: ['ignore', 'pipe', 'pipe'] }); }
    catch (e) { throw new Error(`gcloud storage ${args[0]}: ${String(e.stderr || e.message).trim().split('\n').slice(-3).join(' ')}`); }
  }
  read(name) {
    const gen = this.run('objects', 'describe', `${this.url}/${name}`, '--format=value(generation)').toString().trim();
    if (!/^\d+$/.test(gen)) throw new Error(`${name}: no generation`);
    return { data: this.run('cat', `${this.url}/${name}#${gen}`), gen };      // that very copy, whatever is written meanwhile
  }
  write(name, data, gen) {
    const d = mkdtempSync(join(tmpdir(), 'news-put-')), f = join(d, basename(name));
    try {
      writeFileSync(f, data);
      this.run('cp', `--if-generation-match=${gen}`, f, `${this.url}/${name}`);
    } catch (e) {
      if (/\b412\b|precondition/i.test(e.message)) throw new Conflict(`${name} was changed by someone else`);
      throw e;
    } finally { rmSync(d, { recursive: true, force: true }); }
  }
  fetch(names, to) { if (names.length) this.run('cp', ...names.map((n) => `${this.url}/${n}`), `${to}/`); }
  list(folder) { return this.run('ls', `${this.url}/${folder}/`).toString().split('\n').map((l) => basename(l.trim())).filter((f) => f.endsWith('.json')).sort(); }
}
export const openStore = (url = NEWS_STORE) => (url.startsWith('gs://') ? new GcsStore(url) : new LocalStore(url));

const json = (name, data) => { try { return JSON.parse(data.toString('utf8')); } catch { throw new Error(`${name} isn't JSON`); } };
const filesOk = (o, re) => o && typeof o === 'object' && !Array.isArray(o) && Object.entries(o).every(([k, v]) => re.test(k) && SHA.test(v));
function parseIndex(name, data) {
  const d = json(name, data);
  if (d?.format !== FORMAT || !filesOk(d.posts, NAME) || !filesOk(d.pictures, PICTURE)) throw new Error(`${name} isn't a list of posts`);
  return d;
}
export function readIndex(store) { const { data, gen } = store.read('index.json'); return { ...parseIndex('index.json', data), gen }; }
export function readPublished(store) {
  const { data, gen } = store.read('published.json'), d = json('published.json', data);
  if (d?.format !== FORMAT || !Array.isArray(d.addresses) || !d.addresses.every((s) => typeof s === 'string' && SLUG.test(s))) throw new Error("published.json isn't a list of addresses");
  return { addresses: d.addresses, gen };
}

const stored = (index) => [...Object.entries(index.posts).map(([f, sha]) => [f, `${sha}.md`]), ...Object.entries(index.pictures).map(([f, sha]) => [join('img', f), `${sha}.png`])];
/** Puts the news of an index in an empty folder: its posts, and img/. Every file is checked against the index. */
export function fetchNews(store, index, dir) {
  const files = stored(index), tmp = mkdtempSync(join(tmpdir(), 'news-get-'));
  try {
    store.fetch([...new Set(files.map(([, s]) => `files/${s}`))], tmp);
    mkdirSync(join(dir, 'img'), { recursive: true });
    for (const [name, s] of files) {
      const from = join(tmp, s);
      if (!existsSync(from)) throw new Error(`${name} is missing from the store`);
      if (sha256(readFileSync(from)) !== s.split('.')[0]) throw new Error(`${name} isn't the file that the index names`);
      copyFileSync(from, join(dir, name));
    }
  } finally { rmSync(tmp, { recursive: true, force: true }); }
}

const indexText = (posts, pictures, now) => `${JSON.stringify({ format: FORMAT, saved: now.toISOString(), posts, pictures }, null, 1)}\n`;
/** An empty store. It refuses where there is one. */
export function init(store, now = new Date()) {
  store.write('published.json', `${JSON.stringify({ format: FORMAT, addresses: [] }, null, 1)}\n`, '0');
  store.write('index.json', indexText({}, {}, now), '0');
}

/** Makes posts and pictures ({name: sha256}) the news, if the index is still the one of that generation. The index before it is kept. */
export function writeIndex(store, gen, posts, pictures, now = new Date()) {
  const was = store.read('index.json');
  if (was.gen !== gen) throw new Conflict('the news was changed by someone else since it was read');
  now = new Date(Math.max(+now, Date.parse(parseIndex('index.json', was.data).saved) + 1));      // history is in order, whatever this computer's clock says
  store.write(`history/${now.toISOString().replace(/[:.]/g, '-')}-${gen.slice(0, 16)}.json`, was.data, '0');
  store.write('index.json', indexText(posts, pictures, now), gen);
}

/** Uploads a file under its sha256, unless it's there. */
export function putFile(store, data, ext) {
  const sha = sha256(data), name = `files/${sha}.${ext}`;
  try { store.write(name, data, '0'); } catch (e) {
    if (!(e instanceof Conflict) || sha256(store.read(name).data) !== sha) throw e;
  }
  return sha;
}

/** Adds addresses to the published ones. Two deploys may do it at once. */
export function addPublished(store, slugs) {
  for (let left = 5; ; left--) {
    const { addresses, gen } = readPublished(store), all = [...new Set([...addresses, ...slugs])].sort();
    if (all.length === addresses.length) return 0;
    try { store.write('published.json', `${JSON.stringify({ format: FORMAT, addresses: all }, null, 1)}\n`, gen); return all.length - addresses.length; }
    catch (e) { if (!(e instanceof Conflict) || !left) throw e; }
  }
}
export const readHistory = (store, name) => { if (!/^[\w-]+\.json$/.test(name)) throw new Error(`no such earlier copy: ${name}`); return parseIndex(name, store.read(`history/${name}`).data); };
