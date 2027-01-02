// node --test tests/registry.test.mjs: the Arena's Verified badge (web/registry.js) counts a registry
// bot as verified only if its `verified` object names a loader listed in sealed/LOADERS.
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync, existsSync } from 'node:fs';
import { parseLoaders, parseRegistry, loadRegistry, regBadge, regButton, regInfo, regTag, regVersion } from '../web/registry.js';

const A = 'sha256:' + 'a'.repeat(64), B = 'sha256:' + 'b'.repeat(64), C = 'sha256:' + 'c'.repeat(64);
const LOADERS = `# comment ${B}\n\n${A}  ${'1'.repeat(40)}  2026-12-08  First loader\n  # ${C}\nnot-a-digest x\n`;
const entry = (name, verified) => ({ name, title: name.toUpperCase(), owner: 'o', endpoint: 'https://x', protocol: { name: 'act', version: 1 }, source: 'closed', style: 'Plays <well>.', ...(verified ? { verified } : {}) });
const v = (loader, extra = {}) => ({ sealed: true, commitment: C, ciphertext: B, loader, since: '2026-12-08', ...extra });
const BOTS = JSON.stringify({ open: [], hosted: [entry('ok', v(A)), entry('unlisted', v(B)), entry('plain'), entry('unsealed', v(A, { sealed: false })),
  entry('evil', v(A, { transcripts: 'javascript:alert(1)' }))] }, null, 2);

test('LOADERS: digests only, comments and junk skipped', () => {
  assert.deepEqual([...parseLoaders(LOADERS)], [A]);
  assert.equal(parseLoaders('').size, 0);
});

test('verified only with a listed loader and a sealed entry', () => {
  const r = parseRegistry(BOTS, LOADERS);
  assert.equal(r.get('ok').verified.commitment, C);
  assert.match(r.get('ok').verified.transcripts, /libaw-arena\/tree\/main\/sealed\/transcripts$/);
  assert.equal(r.get('unlisted').verified, null);
  assert.equal(r.get('plain').verified, null);
  assert.equal(r.get('unsealed').verified, null);
  assert.equal(parseRegistry(BOTS, '').get('ok').verified, null);   // no LOADERS: nobody is verified
  assert.match(r.get('evil').verified.transcripts, /^https:\/\/github\.com\//);   // a non-https URL is replaced
  const line = BOTS.split('\n').findIndex((l) => l.includes('"name": "ok"')) + 1;
  assert.equal(r.get('ok').href, `https://github.com/collinjackson/libaw-arena/blob/main/bots.json#L${line}`);
});

test('badges: Verified links the entry and its transcripts; hosted is unranked', () => {
  const r = parseRegistry(BOTS, LOADERS);
  const b = regBadge(r.get('ok'));
  assert.match(b, /class="verified" href="https:\/\/github\.com\/collinjackson\/libaw-arena\/blob\/main\/bots\.json#L\d+"[^>]*>Verified</);
  assert.match(b, /class="vtx" href="https:\/\/github\.com\/collinjackson\/libaw-arena\/tree\/main\/sealed\/transcripts"/);
  assert.doesNotMatch(regBadge(r.get('ok'), { transcripts: false }), /vtx/);
  assert.match(regBadge(r.get('unlisted')), /class="unranked"/);
  assert.doesNotMatch(regBadge(r.get('unlisted')), /Verified/);
  assert.equal(regBadge(undefined), '');
  assert.match(regInfo(r.get('ok')), /Plays &lt;well&gt;\. Closed source\. Verified: its code is private, and the Arena runs it without being able to read it\./);
  assert.match(regTag(r.get('ok'), 'ok'), />OK<\/a>$/);
  assert.match(regInfo(r.get('ok')), /Anyone can <a href="https:\/\/github\.com\/collinjackson\/libaw-arena\/tree\/main\/sealed\/transcripts"[^>]*>check its games<\/a>\.$/);
  assert.match(regButton(r.get('ok'), 't:"A"', true), /^ <button type="button" class="verified" data-k="t:&quot;A&quot;" aria-expanded="true" aria-label="Verified" title="[^"]+"><\/button>$/);
  assert.match(regButton(r.get('unlisted'), 'k', false), /class="unranked".*aria-expanded="false"/);
  assert.equal(regButton(undefined, 'k', false), '');
  assert.equal(regTag(null, '<x>'), '<span class="tag">&lt;x&gt;</span>');
});

test('a public source links to the entry\'s commit, never a default branch', () => {
  const fork = 'https://github.com/alice/Commander_Wars', c = '2ca9cae02a17227e6e362b4498aee0c23b7fd6ad';
  const r = parseRegistry(JSON.stringify({ hosted: [
    { ...entry('pinned', v(A)), source: fork, commit: c },
    { ...entry('repo'), source: fork },
    { ...entry('badcommit'), source: fork, commit: 'master' },
    { ...entry('badsource'), source: 'javascript:alert(1)', commit: c },
  ] }), LOADERS);
  assert.equal(r.get('pinned').sourceHref, `${fork}/tree/${c}`);
  assert.match(regInfo(r.get('pinned')), new RegExp(`<a href="${fork}/tree/${c}"[^>]*>Source</a>\\. Verified: the Arena runs it in a sandbox, with no outside help\\.`));
  assert.equal(r.get('repo').sourceHref, fork);
  assert.equal(r.get('badcommit').sourceHref, fork);
  assert.equal(r.get('badsource').sourceHref, null);
  assert.doesNotMatch(regInfo(r.get('badsource')), /Source/);
  assert.equal(parseRegistry(BOTS, LOADERS).get('ok').sourceHref, null);   // closed
});

test('a registry that cannot be read gives no badges', async () => {
  const m = await loadRegistry(() => Promise.resolve({ ok: false }));
  assert.equal(m.size, 0);
});

// The real files, when libaw-arena is checked out beside this repo: Search AI is verified today.
const ARENA = new URL('../../libaw-arena/', import.meta.url);
test('libaw-arena checkout: search-ai is verified', { skip: !existsSync(new URL('bots.json', ARENA)) }, () => {
  const r = parseRegistry(readFileSync(new URL('bots.json', ARENA), 'utf8'), readFileSync(new URL('sealed/LOADERS', ARENA), 'utf8'));
  assert.ok(r.get('search-ai')?.verified, 'search-ai verified');
});

test('an older version says so, keeps its badge and names its own commitment', () => {
  const e = parseRegistry(BOTS, LOADERS).get('ok'), old = { registry: 'ok', commitment: B, version: 1, old: true }, now = { registry: 'ok', commitment: C, version: 2 };
  assert.match(regVersion(old), />version 1 \(old\)</);
  for (const x of [now, { registry: 'ok' }, {}, null, { old: true, version: '<b>' }]) assert.equal(regVersion(x), '');
  const b = regBadge(e, { transcripts: false, row: old });
  assert.match(b, />Verified</);
  assert.ok(b.includes(B.slice(0, 19)) && !b.includes(C.slice(0, 19)) && !b.includes('since'));   // the entry's date is the current build's
  assert.equal(regBadge(e, { row: now }), regBadge(e));
});

test('FlakBot, by its title until January 2027 too', () => {
  const title = (t) => parseRegistry(JSON.stringify({ hosted: [{ name: 'x', title: t }] }), '').get('x').title;
  assert.deepEqual(['FlakBot 53', 'FlakBot', 'FlakBot 13'].map(title), ['FlakBot', 'FlakBot', 'FlakBot 13']);
});
