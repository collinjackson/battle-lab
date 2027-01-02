// libaw-arena's bot registry (bots.json) and its approved loaders (sealed/LOADERS), read from GitHub
// at runtime, for the Arena's Verified badge: a hosted bot's author seals it, the arena sandboxes it,
// and anyone verifies its games' signed transcripts. A bot is Verified only if its entry has a
// `verified` object whose loader digest is listed in LOADERS; a hosted bot that isn't plays unranked.
// If either file can't be read, no bot gets the badge.
const REPO = 'https://github.com/collinjackson/libaw-arena';
const RAW = 'https://raw.githubusercontent.com/collinjackson/libaw-arena/main/';
const DIGEST = /^sha256:[0-9a-f]{64}$/;
const esc = (x) => String(x ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const REPO_URL = /^https:\/\/github\.com\/[A-Za-z0-9-]+\/[A-Za-z0-9._-]+$/;
const COMMIT = /^[0-9a-f]{40}$/;
// A public source's link: at the entry's commit when it gives one (a fork's default branch may not
// be what was built), else the repo.
const sourceHref = (h) => (REPO_URL.test(h.source ?? '') ? (COMMIT.test(h.commit ?? '') ? `${h.source}/tree/${h.commit}` : h.source) : null);
const https = (u) => (/^https:\/\/[^\s"'<>]+$/.test(String(u ?? '')) ? String(u) : null);

// The approved loader digests: the first field of each line that isn't blank or a # comment.
export function parseLoaders(text) {
  const out = new Set();
  for (const line of String(text ?? '').split('\n')) {
    const d = line.trim().split(/\s+/)[0];
    if (d && !d.startsWith('#') && DIGEST.test(d)) out.add(d);
  }
  return out;
}

// Hosted entries by name: { name, title, owner, style, source, sourceHref (the public source at the
// entry's commit, else null), href (its lines in bots.json), verified: null or
// { commitment, loader, since, transcripts } }.
export function parseRegistry(botsText, loadersText) {
  const doc = JSON.parse(botsText), loaders = parseLoaders(loadersText), lines = String(botsText).split('\n');
  const out = new Map();
  for (const h of doc.hosted ?? []) {
    if (!h || typeof h.name !== 'string') continue;
    const at = lines.findIndex((l) => l.includes(`"name": ${JSON.stringify(h.name)}`));
    const v = h.verified;
    const ok = v && v.sealed === true && DIGEST.test(v.commitment ?? '') && loaders.has(v.loader);
    out.set(h.name, {
      name: h.name, title: h.title === 'FlakBot 53' ? 'FlakBot' : h.title || h.name,       // its name until January 2027
      owner: h.owner ?? '', style: h.style ?? '', source: h.source ?? '', sourceHref: sourceHref(h),
      href: `${REPO}/blob/main/bots.json${at >= 0 ? `#L${at + 1}` : ''}`,
      verified: ok ? { commitment: v.commitment, loader: v.loader, since: v.since ?? '',
        transcripts: https(v.transcripts) ?? `${REPO}/tree/main/sealed/transcripts` } : null,
    });
  }
  return out;
}

let loading = null;
// The registry, fetched once per page (raw GitHub allows any origin); an empty Map if it can't be read.
export function loadRegistry(get = fetch) {
  if (!loading) {
    const text = (p) => get(RAW + p, { cache: 'no-store' }).then((r) => { if (!r.ok) throw new Error(p); return r.text(); });
    loading = Promise.all([text('bots.json'), text('sealed/LOADERS')]).then(([b, l]) => parseRegistry(b, l)).catch(() => new Map());
  }
  return loading;
}

// A registry bot's brain tag: its title, linked to its registry entry.
export function regTag(e, name, cls = 'tag') {
  if (!e) return `<span${cls ? ` class="${cls}"` : ''}>${esc(name)}</span>`;
  return `<a${cls ? ` class="${cls}"` : ''} href="${esc(e.href)}" target="_blank" rel="noopener" title="${esc(`${e.title}${e.owner ? ` by ${e.owner}` : ''}: its libaw-arena registry entry`)}">${esc(e.title)}</a>`;
}

// A sealed bot's older build on the leaderboard ({ version, old }): its number. '' for every other row.
export const regVersion = (x) => (x?.old && Number.isInteger(x.version) ? ` <small class="ver" title="An older version, with its own games and rating">version ${x.version} (old)</small>` : '');

// What Verified means for a bot. One whose source is public can be read by everyone.
const means = (e) => (e.source === 'closed' ? 'its code is private, and the Arena runs it without being able to read it' : 'the Arena runs it in a sandbox, with no outside help');

// "Verified" (linked to its registry entry, which holds its commitment) and a link to its signed
// transcripts; for a hosted bot that isn't verified, "unranked". Empty for anything else.
// `row`: a leaderboard row, which names the sealed build that played it. An older build's badge gives
// its own commitment, not the entry's current one (nor its date).
export function regBadge(e, { transcripts = true, row = null } = {}) {
  if (!e) return '';
  if (!e.verified) return ' <span class="unranked" title="A hosted bot on its owner\'s server: nothing shows its moves are its own, so its games are unranked">unranked</span>';
  const v = e.verified;
  const own = row?.old && row.commitment ? String(row.commitment) : null;
  const t = `Verified${v.since && !own ? ` since ${v.since}` : ''}: ${means(e)}, so its games are ranked (commitment ${(own ?? v.commitment).slice(0, 19)}…). Opens its registry entry.`;
  return ` <a class="verified" href="${esc(e.href)}" target="_blank" rel="noopener" title="${esc(t)}">Verified</a>` +
    (transcripts ? ` <a class="vtx" href="${esc(v.transcripts)}" target="_blank" rel="noopener" title="The signed transcripts of its verified games: anyone can check them with libaw-arena's verify">transcripts</a>` : '');
}

// The badge on a seat (a bare check mark if verified): a button (data-k) that opens and closes what it means. '' for a bot not in the registry.
export function regButton(e, key, open) {
  if (!e) return '';
  const [cls, text, t] = e.verified ? ['verified', 'Verified', `Verified: ${means(e)}. Anyone can check its games`]
    : ['unranked', 'unranked', "Runs on its owner's server, so its games are unranked"];
  return ` <button type="button" class="${cls}" data-k="${esc(key)}" aria-expanded="${!!open}" aria-label="${text}" title="${esc(t)}">${e.verified ? '' : text}</button>`;
}

// What a registry bot is, for the panel its badge opens: its style, and how it plays.
export function regInfo(e) {
  if (!e) return '';
  const how = e.verified
    ? `Verified: ${means(e)}. Anyone can <a href="${esc(e.verified.transcripts)}" target="_blank" rel="noopener">check its games</a>.`
    : "Runs on its owner's server, so its games are unranked.";
  const src = e.source === 'closed' ? 'Closed source. '
    : e.sourceHref ? `<a href="${esc(e.sourceHref)}" target="_blank" rel="noopener">Source</a>. ` : '';
  return `${esc(e.style)}${e.style ? ' ' : ''}${src}${how}`;
}
