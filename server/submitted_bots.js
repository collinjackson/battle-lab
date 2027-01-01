// The bots people have submitted (server/submitted_bots.py), for whoever runs Battle Lab. Names, contacts and links are
// other people's words: they only ever become text, and a link only if it is https.
const DATA = '/playtest/api/admin/bots/data', VISIT = 'battle-lab-submitted-bots', BREAK_S = 1800;   // looks closer together than BREAK_S are one visit
const $ = (id) => document.getElementById(id);
const el = (tag, props = {}, ...kids) => { const e = Object.assign(document.createElement(tag), props); e.append(...kids.filter((k) => k)); return e; };
const day = (t) => new Date(t * 1000).toLocaleDateString([], { year: 'numeric', month: 'short', day: 'numeric' });
const time = (t) => new Date(t * 1000).toLocaleString([], { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' });
const count = (n, one) => `${n} ${one}${n === 1 ? '' : 's'}`;
const tag = (text, cls = '') => el('span', { className: `tag ${cls}`, textContent: text });
let D = null, since = Infinity, only = 'all', asking = null, busy = false;   // asking: {id, do, ...}, the action being confirmed

try {
  const t = localStorage.getItem('battle-lab-theme'), r = document.documentElement, P = { os: 'light', yc: 'light', bm: 'dark', ge: 'dark', bh: 'dark', nord: 'dark', tokyo: 'dark', classic: 'light' };
  if (t === 'light' || t === 'dark') r.dataset.theme = t; else if (P[t]) { r.dataset.theme = P[t]; r.dataset.palette = t; }
} catch { /* no storage */ }

function outside(url, text = url.replace(/^https:\/\//, '')) {
  let ok = false;
  try { ok = new URL(url).protocol === 'https:'; } catch { /* not a link */ }
  return ok ? el('a', { href: url, target: '_blank', rel: 'noopener noreferrer nofollow', textContent: `${text} ↗` }) : text;
}

/** What is new: added after the last visit. The first visit has nothing to compare with. */
function visited(now) {
  try {
    const v = JSON.parse(localStorage.getItem(VISIT) || 'null') ?? { before: now, at: now };
    if (now - v.at > BREAK_S) v.before = v.at;
    v.at = now;
    localStorage.setItem(VISIT, JSON.stringify(v));
    since = v.before;
  } catch { /* no storage: nothing is marked */ }
}
const fresh = (x) => (x.created ?? x.at) > since;

async function ask(body) {
  try {
    const r = await fetch(DATA, { cache: 'no-store', credentials: 'same-origin', ...(body ? { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) } : {}) });
    if (r.status === 404) return { error: 'You’re signed out. Sign in at battlelab.tv/bots, then reload.' };
    const d = await r.json();
    return r.ok ? d : { error: d.error || 'That didn’t work. Reload the page and try again.' };
  } catch { return { error: 'Battle Lab can’t be reached. Try again.' }; }
}

const TYPED = { rename: 'New name', 'ask-proof': 'Turn' };      // the actions that want something typed
async function act() {
  if (busy) return;
  busy = true;
  document.querySelectorAll('.ask button').forEach((b) => { b.disabled = true; });
  const was = asking, d = await ask({ do: was.do, id: was.id, ...(TYPED[was.do] ? { to: was.to } : was.do === 'clear-note' ? { id: was.bot, to: was.id.slice(was.bot.length + 1) } : {}) });
  busy = false;
  if (d.error && TYPED[was.do]) { was.error = d.error; draw(); document.querySelector('.ask input').focus(); return; }     // what was typed stays
  $('err').textContent = d.error || '';
  if (d.error) $('err').scrollIntoView({ block: 'nearest' }); else D = d;
  close(was);
}

function close(was) {
  asking = null;
  draw();
  (document.querySelector(`[data-key="${CSS.escape(`${was.do} ${was.id}`)}"]:enabled`) ?? document.querySelector(`[data-key="${CSS.escape(`${OTHER[was.do]} ${was.id}`)}"]:enabled`) ?? document.querySelector(`[data-bot="${CSS.escape(was.bot)}"]`))?.focus();
}

const OTHER = { 'league-on': 'league-off', 'league-off': 'league-on' };
/** One of a pair of buttons that act at once. Both keep their places, so a second tap never undoes the first. */
function atOnce(bot, what, text, can) {
  const b = el('button', { className: 'btn', type: 'button', textContent: text, disabled: !can });
  b.setAttribute('aria-label', `${text}: ${bot.name}`);
  b.dataset.key = `${what} ${bot.id}`;
  b.onclick = () => { if (busy) return; asking = { id: bot.id, do: what, bot: bot.id }; act(); };
  return b;
}

/** A button that asks first, in the page. */
function action(bot, id, what, text, sure, about, cls = '') {
  const b = el('button', { className: `btn ${cls}`, type: 'button', textContent: text });
  b.setAttribute('aria-label', `${text}: ${about}`);
  b.dataset.key = `${what} ${id}`;
  b.onclick = () => { asking = { id, do: what, bot: bot.id, text, sure, to: what === 'rename' ? bot.name : '' }; draw(); document.querySelector('.ask input, .ask .no').focus(); };
  return b;
}
function row(id, ...buttons) {
  if (asking?.id !== id) return buttons.some(Boolean) ? el('div', { className: 'row' }, ...buttons) : null;
  const no = el('button', { className: 'btn no', type: 'button', textContent: 'Cancel' }), yes = el('button', { className: 'btn go', type: 'button', textContent: asking.text });
  no.onclick = () => close(asking);
  yes.onclick = act;
  let name = null;
  if (TYPED[asking.do]) {      // not a form: Enter does nothing, only the button does it
    name = el('input', { type: 'text', value: asking.to, maxLength: 31, autocomplete: 'off', spellcheck: false });
    name.setAttribute('autocapitalize', 'none');
    name.oninput = () => { asking.to = name.value; };
  }
  return el('div', { className: 'ask', role: 'group' }, el('p', { textContent: asking.sure }), name && el('label', {}, TYPED[asking.do], name), asking.error && el('p', { className: 'err', role: 'alert', textContent: asking.error }), el('div', { className: 'row' }, yes, no));
}

const STATUS = { queued: 'Waiting for its test', checking: 'Being tested', passed: 'Passed its test', failed: 'Failed its test', error: 'Couldn’t be tested', dropped: 'Replaced before its test', withdrawn: 'Withdrawn' };
function version(b, v) {
  const name = `${b.name} ${v.tag}`;
  const approval = v.approved ? `Approved for League games ${day(v.approved)}` : '';
  return el('div', { className: 'version' },
    el('div', { className: 'top' }, el('strong', {}, 'Version ', outside(`${v.repo}/releases/tag/${encodeURIComponent(v.tag)}`, v.tag)), tag(STATUS[v.status] ?? v.status, { passed: 'up', failed: 'bad', error: 'bad', withdrawn: 'bad' }[v.status]),
      approval && tag(approval), v.playing && tag('Current'), v.retired && tag('Retired'), v.kept_back && tag('Tag hidden from everyone else', 'bad'), fresh(v) && tag('New', 'new')),
    v.why ? el('p', { className: 'small', textContent: v.why }) : null,
    el('p', { className: 'small muted' }, `${v.file}, ${Math.ceil(v.size / 1024)} KB · ${v.license}${!v.found || v.found === v.license ? '' : ` (GitHub says ${v.found})`} · submitted ${day(v.at)} · `, outside(`${v.repo}/tree/${v.commit}`, `code at ${v.commit.slice(0, 7)}`)),
    row(v.id,
      v.status === 'error' && !v.retired ? action(b, v.id, 'retry', 'Test again', `Test ${b.name} again?`, name) : null,
      v.status !== 'withdrawn' ? action(b, v.id, 'withdraw', 'Withdraw', `Withdraw ${name}? It isn’t played, listed or served any more, and this module can’t be submitted again. This can’t be undone.`, name, 'danger') : null));
}

function seen(b) {
  if (b.module) return '';
  if (!b.seen) return `not seen since the server started, ${time(D.since)}`;
  const m = Math.floor((D.now - b.seen) / 60);
  return `last seen ${m < 1 ? 'just now' : m < 60 ? `${m} min ago` : time(b.seen)}`;
}

const RANKED = { received: 'waiting for its test', checking: 'being checked', testing: 'playing its test game', failed: 'failed' };
function ranked(r) {
  const at = (s, text) => el('div', { className: 'version' }, el('p', {}, el('strong', { textContent: `Version ${s.version}` }), ` ${text}, ${time(s.since)}`), s.reason && el('p', { className: 'small', textContent: `${s.code}: ${s.detail || s.reason}` }),
    el('p', { className: 'small muted', textContent: `Commitment ${s.verified.commitment}` }), s.launch && el('p', { className: 'small muted', textContent: `Where it is: ${s.launch.bundle} · ${s.launch.kms_key} · ${s.launch.wip}` }));
  return el('div', {}, el('p', {}, el('strong', { textContent: 'Ranked play' }), ` as ${r.id} `, tag(r.blocked ? 'Blocked' : r.held ? 'Held' : r.plays ? 'Entered' : r.off ? 'Paused' : r.in ? 'Not playing' : 'Not entered', r.blocked ? 'bad' : r.plays ? 'up' : '')),
    r.in && at(r.in, 'entered'), r.next && at(r.next, RANKED[r.next.state]),
    r.in && r.held && !r.blocked && el('p', { className: 'small', textContent: `${r.ask || 'Its author'} must agree before you let it into the league. Its games, results and rating are public there.` }),
    r.until_open && el('p', { className: 'small', textContent: 'It waits for the league to open: until then only listed bots get ranked games.' }));
}

/** Its games played with proofs (server/proof_games.py), and a way to ask for a proof of any of its turns. */
function proof(b, g) {
  const asked = Object.entries(g.asked).map(([k, a]) => `turn ${k} ${{ due: `asked for, due ${time(a.due)}`, proven: 'asked for and proven', missed: 'asked for and not proven' }[a.state]}`);
  const name = `${b.name}, ${g.game}`;
  return el('div', { className: 'version' },
    el('p', {}, el('a', { href: `/playtest/api/proof-games/${encodeURIComponent(g.game)}.json`, textContent: g.game }), ` ${g.result} against ${g.opponent}, ${time(g.at)} `, g.missed && tag('Missed', 'bad')),
    el('p', { className: 'small', textContent: [`${g.proven.length} of ${g.turns.length} turns proven`, g.drawn.length && `drawn: ${g.drawn.join(', ')}`, ...asked].filter(Boolean).join(' · ') }),
    g.state === 'done' && g.result !== 'void' && g.proven.length < g.turns.length ? row(g.game, action(b, g.game, 'ask-proof', 'Ask for a proof', `Ask for a proof of which turn? Its turns: ${g.turns.filter((k) => !g.proven.includes(k)).join(', ')}. Without it in 72 hours, ${b.name} loses its Proofs badge.`, name)) : null);
}

function card(b) {
  const source = b.source ?? b.versions[0]?.repo;
  const state = b.deleted ? 'Deleted' : !b.enabled ? (b.held ? 'Turned off by Battle Lab' : 'Off') : b.state === 'up' ? 'Online' : b.module ? 'Not playing' : b.key ? 'Offline' : 'No key';
  const by = b.account ? outside(`https://www.twitch.tv/${encodeURIComponent(b.owner)}`, b.owner) : `${b.owner || 'nobody'}, added by Battle Lab`;
  const head = el('h3', { textContent: b.name, tabIndex: -1 });
  head.dataset.bot = b.id;
  return el('div', { className: `bot ${fresh(b) ? 'new' : ''}` },
    el('div', { className: 'top' }, head, fresh(b) && tag('New', 'new'), tag(state, state === 'Online' ? 'up' : b.held ? 'bad' : ''), tag(b.module ? 'WebAssembly' : 'API'), b.hidden && tag('Hidden'), b.blocked && tag('Account blocked', 'bad')),
    el('p', { className: 'src' }, ...(source ? ['Source: ', outside(source)] : [el('span', { className: 'muted', textContent: 'No source link' })])),
    el('p', {}, 'By ', by, b.contact ? ` · Contact: ${b.contact}` : ''),
    b.description ? el('p', { textContent: `Description: ${b.description}` }) : null,
    ...(b.notes ?? []).flatMap((v) => [el('p', { textContent: `${v.label && v.name !== v.label ? `${v.label}, called ${v.name || 'nothing'}` : v.name || v.id || 'Its version'}${v.note ? `: ${v.note}` : ''}` }, v.kept_back?.length && tag(`Hidden from everyone else: ${v.kept_back.join(' and ')}`, 'bad')),
      b.deleted ? null : row(`${b.id} ${v.version}`, action(b, `${b.id} ${v.version}`, 'clear-note', 'Clear note', `Clear the note on ${v.name || v.label || 'this version'} of ${b.name}, and the name its author gave it?`, `${b.name} ${v.label || ''}`.trim()))]),
    b.picture ? el('p', { textContent: `Picture: ${b.picture}` }) : null,
    b.was.length ? el('p', { className: 'small', textContent: `Earlier names: ${b.was.join(', ')}` }) : null,
    el('p', { className: 'small muted', textContent: [`Added ${day(b.created)}`, b.deleted ? `deleted ${day(b.deleted)}` : seen(b), `${count(b.today, 'game')} today, ${b.played} in all`].filter(Boolean).join(' · ') }),
    b.playtests.length ? el('p', { className: 'small' }, 'Public playtests: ', ...b.playtests.flatMap((p, i) => [i ? ', ' : '', el('a', { href: `/maps/playtest?id=${encodeURIComponent(p.id)}`, textContent: p.map || p.id })])) : null,
    ...b.versions.map((v) => version(b, v)),
    b.ranked && ranked(b.ranked),
    ...(b.proofs ?? []).map((g) => proof(b, g)),
    row(b.id,
      b.deleted || b.blocked ? null : b.enabled ? action(b, b.id, 'off', 'Turn off', `Turn ${b.name} off? A game it’s playing ends, and its author can’t turn it back on.`, b.name) : action(b, b.id, 'on', 'Turn on', `Turn ${b.name} on?`, b.name),
      b.deleted ? null : b.hidden ? action(b, b.id, 'show', 'List it', `List ${b.name}? Anyone can pick it for a playtest.`, b.name) : action(b, b.id, 'hide', 'Hide it', `Hide ${b.name}? Only its author can pick it. They can list it again.`, b.name),
      ...(b.ranked?.in && !b.ranked.blocked ? [atOnce(b, 'league-on', 'Let into the league', b.ranked.held), atOnce(b, 'league-off', 'Hold out of the league', !b.ranked.held)] : []),
      !b.ranked ? null : b.ranked.blocked ? action(b, b.id, 'rank-unblock', 'Allow ranked play', `Let ${b.name} back into ranked play?`, b.name)
        : action(b, b.id, 'rank-block', 'Block from ranked play', `Take ${b.name} out of ranked play? A game it’s playing is finished. Its author can’t enter it again.`, b.name, 'danger'),
      b.description && !b.deleted ? action(b, b.id, 'clear-description', 'Clear description', `Clear ${b.name}’s description?`, b.name) : null,
      b.picture && !b.deleted ? action(b, b.id, 'clear-picture', 'Clear picture', `Clear ${b.name}’s picture?`, b.name) : null,
      !b.account ? null : b.unwritten ? action(b, b.id, 'profile-on', 'Allow descriptions and pictures', `Let ${b.owner} set descriptions and pictures again?`, b.name)
        : action(b, b.id, 'profile-off', 'Stop descriptions and pictures', `Stop ${b.owner} from setting a description, picture or version note, for all their bots? What they have now stays until you clear it.`, b.name),
      b.deleted ? null : action(b, b.id, 'rename', 'Rename', `Rename ${b.name}? Finished playtests keep the old name${b.account ? ', and only its author can use it again. Their bots page will say that Battle Lab renamed it' : ', and it stays reserved'}.`, b.name),
      !b.account ? null : b.blocked ? action(b, b.id, 'unblock', 'Unblock account', `Unblock ${b.owner}? Their bots stay off until they turn them on.`, b.name)
        : action(b, b.id, 'block', 'Block account', `Block ${b.owner}? All their bots go off, their API bots’ source links are hidden, and they can’t add or change any. Unblocking shows the links again.`, b.name, 'danger')));
}

const FILTERS = { all: ['All', () => true], new: ['New', (b) => fresh(b) || b.versions.some(fresh)], source: ['Source link', (b) => b.source || b.versions.length], module: ['WebAssembly', (b) => b.module], ranked: ['Ranked play', (b) => b.ranked] };
function draw() {
  const chips = Object.entries(FILTERS).map(([k, [text, is]]) => {
    const c = el('button', { className: 'btn', type: 'button', textContent: `${text} ${D.bots.filter(is).length}` });
    c.setAttribute('aria-pressed', only === k);
    c.dataset.only = k;
    c.onclick = () => { only = k; asking = null; draw(); document.querySelector(`[data-only="${k}"]`).focus(); };
    return c;
  });
  const bots = D.bots.filter(FILTERS[only][1]);
  $('app').replaceChildren(el('div', { className: 'chips', role: 'group', ariaLabel: 'Show' }, ...chips), ...(bots.length ? bots.map(card) : [el('p', { className: 'muted', textContent: 'None.' })]));
}

const first = await ask();
if (first.error) $('err').textContent = first.error;
else { D = first; visited(D.now); draw(); }
