// Your bots (server/my_bots.py), for the signed-in Twitch account: the list (/bots), the form that adds one (/bots/new), and what its owner sees
// and does on a bot's own page (/bots/NAME), which bot.js asks this file for. Nobody else's page loads it.
// A new key is in the server's answer once. It is only ever in this page's memory: not in the address, not
// stored, and gone when it's dismissed, another change is made or the page is left.
import { BADGES, badgeIcon, badges, isVerified } from './badges.js';
import { picker, pictureBox } from './bot-picture.js';
import { codeId, copyButton } from './ladder.js';
import { markdown } from './markdown.js';
import { backText, needsText, noteInput, titleInput, updatesText, updateText, versionHistory, versionLabel, versionNow, warnText } from './versions.js';

const API = '/playtest/api/my-bots';
const $ = (id) => document.getElementById(id);
const el = (tag, props = {}, ...kids) => { const e = Object.assign(document.createElement(tag), props); e.append(...kids.filter((k) => k != null && k !== '')); return e; };
const when = (t) => new Date(t * 1000).toLocaleDateString([], { year: 'numeric', month: 'short', day: 'numeric' });
const by = (t) => new Date(t * 1000).toLocaleString([], { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' });
const at = (b, hash = '') => `/bots/${encodeURIComponent(b.name)}${hash}`;
const ERR = el('div', { id: 'err', className: 'err', role: 'alert' }), HOME = el('div', {}, ERR);   // HOME: where it stands, unless a form was refused
let ROOT = $('app');   // where this page's own part is drawn
let BOT = null, TAB = 'results', OPEN = false;   // a bot's own page: {name, d (what everyone sees, or null), and bot.js's parts}; its tab; whether the ways to be verified are open
let D = null, KEY = null, busy = false;   // the server's last answer; {name, key}, the key on show
let WHICH = 'version';   // of a bot that runs here: its version or its contact
let TRIED = null;   // what was asked for when a version wasn't taken, to change and send again
let EDIT = null, SAVED = null;   // the bot whose details are being changed; the one that just got a source link

async function ask(body) {
  try {
    const r = await fetch(API, { cache: 'no-store', credentials: 'same-origin', ...(body ? { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) } : {}) });
    const d = await r.json();
    return r.ok ? d : { error: d.error || 'That didn’t work. Try again.', signedOut: r.status === 401 };
  } catch { return { error: 'Battle Lab can’t be reached. Try again.' }; }
}

/** Asks for a change. Refused, the page stays as it was, with what was typed. */
async function change(body, sure) {
  if (busy || (sure && !window.confirm(sure))) return false;
  busy = true;
  const off = [...ROOT.querySelectorAll('button')].filter((b) => !b.disabled);
  off.forEach((b) => { b.disabled = true; });
  const d = await ask(body);
  busy = false;
  HOME.append(ERR);
  ERR.textContent = d.error || d.notice || '';
  if (d.error) {
    off.forEach((b) => { b.disabled = false; });
    if (d.signedOut) { D = { ...D, user: null }; draw(); }
    ERR.scrollIntoView({ block: 'nearest' });
    return false;
  }
  const { key, notice, ...rest } = d, name = body.to ?? body.name;
  D = rest; KEY = key && !body.private ? { name, key } : null; EDIT = null; SAVED = body.source ? name : null;
  if (notice) { EDIT = name; WHICH = 'version'; TRIED = body.module; }        // it's in, and its module wasn't taken
  if (body.do === 'add') ADDED = name;
  if (BOT && body.do === 'delete') { location.replace('/bots'); return true; }
  if (BOT && body.do === 'rename') { BOT.name = name; history.replaceState(null, '', at(BOT, location.hash)); }
  draw();
  if (notice) ROOT.querySelector('form.edit .row')?.before(ERR);
  if (KEY) document.querySelector('.key')?.scrollIntoView({ block: 'nearest' });
  if (BOT && body.do !== 'test') reload();
  return true;
}
/** A form that was refused: says why in it. */
const refused = (f, x) => { f.querySelector(':scope > .row').before(ERR); x?.focus(); };

function keyBox() {
  const code = el('code', { textContent: KEY.key }), copy = el('button', { className: 'btn go', type: 'button', textContent: 'Copy key' });
  copy.onclick = async () => {
    try { await navigator.clipboard.writeText(KEY.key); copy.textContent = 'Copied'; }
    catch { getSelection().selectAllChildren(code); copy.textContent = 'Selected: copy it'; }
  };
  const done = el('button', { className: 'btn', type: 'button', textContent: 'Done' });
  done.onclick = () => { KEY = null; draw(); };
  return el('div', { className: 'key', role: 'status' }, el('p', { textContent: `${KEY.name}’s key. It’s shown only now.` }), code, el('div', { className: 'row' }, copy, done));
}

const sourceField = (value = '') => {
  const x = el('input', { type: 'text', name: 'source', inputMode: 'url', maxLength: 200, placeholder: 'https://github.com/you/your-bot', autocomplete: 'off', spellcheck: false, value });
  x.setAttribute('autocapitalize', 'none');
  return x;
};
const nameField = (value = '') => {
  const x = el('input', { type: 'text', name: 'bot', required: true, minLength: 2, maxLength: 31, pattern: '[A-Za-z0-9][A-Za-z0-9\\-]+', title: 'Letters, digits and dashes', autocomplete: 'off', spellcheck: false, value });
  x.setAttribute('autocapitalize', 'none');
  return x;
};
const contactField = (value = '') => el('input', { type: 'text', name: 'contact', maxLength: 80, autocomplete: 'off', value });
const details = (source, contact) => [source && el('label', {}, 'Is your bot open source? Link to its code (optional)', source),
  el('label', {}, 'How can we reach you? Your Discord name or similar (optional)', contact, el('span', { className: 'muted', textContent: 'Only you and the people who run Battle Lab can see this.' }))].filter(Boolean);

// A bot that runs here: where its module is. The license is read from the repository; a relay that can't yet has a list to pick from.
const line = (name, text, value, more = {}) => { const x = el('input', { type: 'text', name, required: true, autocomplete: 'off', spellcheck: false, value: value ?? '', ...more }); x.setAttribute('autocapitalize', 'none'); return el('label', {}, text, x); };
const moduleFields = (m) => {
  const s = D.finds_license ? null : el('select', { name: 'license', required: true }, el('option', { value: '', textContent: 'Pick one' }), ...D.licenses.map((l) => el('option', { value: l, textContent: l })));
  if (s) s.value = m?.license ?? '';
  return [line('repo', 'Public GitHub repository', m?.repo, { inputMode: 'url', maxLength: 200, placeholder: 'https://github.com/you/your-bot' }),
    line('tag', 'Release tag', m?.tag, { maxLength: 80, placeholder: 'v1' }), line('file', 'The .wasm file in that release', m?.file, { maxLength: 110, placeholder: 'your-bot.wasm' }),
    ...(s ? [el('label', {}, 'License', s)] : []), el('p', { className: 'muted', textContent: `${s ? '' : 'The repository needs a license file at that release. '}We test it, then it can be picked for playtests${D.rated_modules ? ' and play rated games' : ', unranked'}. We run exactly this file, and don’t compare it with the source. A version that passes is listed publicly with its source and hash, and anyone can download it.` })];
};
const moduleOf = (f) => Object.fromEntries(['repo', 'tag', 'file', 'license'].filter((k) => f.elements[k]).map((k) => [k, f.elements[k].value]));

function versions({ playing, last }) {
  const code = (v) => el('a', { href: `${v.repo}/tree/${v.commit}`, target: '_blank', rel: 'nofollow ugc noopener', title: `sha256 ${v.sha256}`, textContent: `${v.tag} ↗` });
  const out = [];
  if (playing) out.push(el('p', {}, 'Plays version ', code(playing), playing.status === 'passed' ? ': passed its checks.' : '', playing.license ? ` License: ${playing.license}.` : ''));
  if (last && last.sha256 !== playing?.sha256) out.push(el('p', { role: 'status' }, 'Version ', code(last),
    { queued: last.ahead ? `: waiting for its checks, ${last.ahead} ahead of it.` : ': waiting for its checks.', checking: ': being checked. This takes up to 10 minutes.', failed: ` failed its checks. ${last.why}`, error: `: ${last.why}`, dropped: ' wasn’t checked.' }[last.status] ?? '', last.license ? ` License: ${last.license}.` : ''));
  return out;
}

// What changed in a version, and its name (server/version_notes.py): its author's own words, never needed.
function noteField(value = '') {
  return D.unwritten || !D.max_note ? '' : el('label', {}, 'What changed? (optional, public)', ...noteInput(value, D.max_note, { className: 'words' }));
}
const noteOf = (f) => (f.elements.note?.value.trim() ? { note: f.elements.note.value } : {});
function setNote(f, value) { const x = f.elements.note; if (x) { x.value = value ?? ''; x.oninput(); } }
/** The version a bot plays as, for its card. had: what it said it was. */
const playsAs = (b, had) => versionNow(b.notes?.find((x) => x.current), had) || 'version not given';
function noteBox(b, notes) {        // notes: of versions that the history doesn't have yet
  const v = notes[0];
  if (!v || D.unwritten || b.held) return null;
  if (EDIT === b.name && WHICH === 'note') return noteForm(b, notes);
  return el('div', {}, v.note ? el('div', { className: 'note' }, el('p', { textContent: `What changed in ${versionLabel(v)}:` }), ...markdown(v.note)) : null,
    EDIT === b.name ? null : edit(b, 'Edit version names and notes', 'note'));
}
function noteForm(b, notes) {
  const no = el('button', { className: 'btn', type: 'button', textContent: 'Cancel' });
  no.onclick = () => { EDIT = null; ERR.textContent = ''; draw(); };
  const pick = el('select', { name: 'version' }, ...notes.map((v) => el('option', { value: v.version, textContent: versionLabel(v) })));
  const named = (v) => D.max_title && 'name' in v ? el('label', {}, 'Name (optional, public)', titleInput(v.name, D.max_title)) : '', title = el('div', {}, named(notes[0]));
  const f = el('form', { className: 'f edit' }, notes.length > 1 ? el('label', {}, 'Version', pick) : '', title, noteField(notes[0].note ?? ''),
    el('div', { className: 'row' }, el('button', { className: 'btn go', type: 'submit', textContent: 'Save' }), no));
  pick.onchange = () => { const v = notes.find((x) => x.version === pick.value); setNote(f, v.note); title.replaceChildren(named(v)); };
  f.onsubmit = async (e) => {
    e.preventDefault();
    const version = pick.value, note = f.elements.note.value, t = f.elements.title?.value;
    if (!await change({ do: 'note', name: b.name, version, note, ...(t == null ? {} : { title: t }) })) refused(f, f.elements.note);
  };
  return f;
}

function versionForm(b) {
  const no = el('button', { className: 'btn', type: 'button', textContent: 'Cancel' });
  no.onclick = () => { EDIT = null; ERR.textContent = ''; draw(); };
  const f = el('form', { className: 'f edit' }, ...moduleFields(TRIED ?? b.module.last), noteField(TRIED?.note), b.practice?.rated ? before(b.practice) ?? '' : '', el('div', { className: 'row' }, el('button', { className: 'btn go', type: 'submit', textContent: 'Submit version' }), no));
  f.onsubmit = async (e) => {
    e.preventDefault();
    if (!await change({ do: 'version', name: b.name, module: moduleOf(f), ...noteOf(f) })) refused(f);
  };
  return f;
}

function nameForm(b) {
  const x = nameField(b.name), no = el('button', { className: 'btn', type: 'button', textContent: 'Cancel' });
  no.onclick = () => { EDIT = null; ERR.textContent = ''; draw(); };
  const f = el('form', { className: 'f edit' }, el('label', {}, 'New name (letters, digits and dashes)', x),
    el('p', { className: 'muted', textContent: `${b.module ? 'Its versions stay' : 'Its key keeps working'}. Finished playtests keep the old name, and only you can use that name again. You can change just its capitals at any time.` }),
    el('div', { className: 'row' }, el('button', { className: 'btn go', type: 'submit', textContent: 'Rename' }), no));
  f.onsubmit = async (e) => {
    e.preventDefault();
    if (!await change({ do: 'rename', name: b.name, to: x.value })) refused(f, x);
  };
  return f;
}

function detailsForm(b) {
  const x = b.module ? null : sourceField(b.source ?? ''), c = contactField(b.contact ?? ''), no = el('button', { className: 'btn', type: 'button', textContent: 'Cancel' });
  no.onclick = () => { EDIT = null; ERR.textContent = ''; draw(); };
  const f = el('form', { className: 'f edit' }, ...details(x, c), el('div', { className: 'row' }, el('button', { className: 'btn go', type: 'submit', textContent: 'Save' }), no));
  f.onsubmit = async (e) => {
    e.preventDefault();
    if (!await change({ do: 'details', name: b.name, ...(x ? { source: x.value } : {}), contact: c.value })) refused(f, c);
  };
  return f;
}

// What people see on the bot's page (server/profiles.py): a description and a picture from a fixed list.
function profileForm(b) {
  const x = el('textarea', { name: 'description', className: 'words', rows: 4, value: b.description ?? '' }), left = el('span', { className: 'muted' }), pic = picker(b.picture, b.name);
  const no = el('button', { className: 'btn', type: 'button', textContent: 'Cancel' }), go = el('button', { className: 'btn go', type: 'submit', textContent: 'Save' });
  const told = () => { const n = [...x.value.trim()].length; left.textContent = `${n} of ${D.max_description} characters`; go.disabled = n > D.max_description; };
  x.oninput = told;
  told();
  no.onclick = () => { EDIT = null; ERR.textContent = ''; draw(); };
  const f = el('form', { className: 'f edit' }, el('label', {}, 'Description', x, left), el('div', { className: 'pic-field', role: 'group', ariaLabel: 'Picture' }, el('strong', { textContent: 'Picture' }), pic), el('div', { className: 'row' }, go, no));
  f.onsubmit = async (e) => {
    e.preventDefault();
    if (!await change({ do: 'profile', name: b.name, description: x.value, ...(b.picture_drawn && !pic.chosen ? {} : { picture: pic.value }) })) refused(f, x);
  };
  return f;
}

// The order in which a bot that runs here takes COs in rated games (server/co_pick.py). Only its owner sees it.
const ownCos = (b) => D.co_tiers && (b.module || b.private || b.ranked?.in || b.ranked?.next);
const tierOf = (co) => D.co_tiers.find((r) => r.cos.includes(co))?.tier;
const CO_HELP = 'Each pair of rated games is for a tier, 1 or 2, drawn at random. In the first game your bot plays the first CO on this list from that tier or a weaker one. If there is none, we draw one from the strongest tier on offer. In the second game the bots swap seats and COs, so the other bot plays your pick.';
function cosForm(b) {
  let order = [...b.cos];
  const list = el('ol', { className: 'cos' }), add = el('div', { className: 'co-rows' });
  const no = el('button', { className: 'btn', type: 'button', textContent: 'Cancel' }), go = el('button', { className: 'btn go', type: 'submit', textContent: 'Save' });
  no.onclick = () => { EDIT = null; ERR.textContent = ''; draw(); };
  const f = el('form', { className: 'f edit' }, el('p', { textContent: CO_HELP }), list, add, el('div', { className: 'row' }, go, no));
  const set = (to, at, label) => { order = to; show(); (at.querySelector(`[aria-label="${label}"]:not(:disabled)`) ?? at.querySelector('button:not(:disabled)') ?? go).focus(); };
  function show() {
    const put = (text, label, off, work, cls = '') => { const x = el('button', { className: `btn ${cls}`, type: 'button', textContent: text, disabled: off }); x.setAttribute('aria-label', label); x.onclick = work; return x; };
    list.replaceChildren(...order.map((co, i) => el('li', {}, el('span', {}, co, tierOf(co) ? el('small', { textContent: ` Tier ${tierOf(co)}` }) : ''),
      put('↑', `Move ${co} up`, !i, () => set(order.with(i, order[i - 1]).with(i - 1, co), list, `Move ${co} up`)), put('✕', `Remove ${co}`, false, () => set(order.filter((x) => x !== co), add, `Add ${co}`)))));
    list.hidden = !order.length;
    add.replaceChildren(...D.co_tiers.map((r) => [r.tier, r.cos.filter((c) => !order.includes(c))]).filter(([, cos]) => cos.length).map(([tier, cos]) => el('div', {}, el('strong', { textContent: `Tier ${tier}` }),
      ...cos.map((co) => put(co, `Add ${co}`, false, () => set([...order, co], add, ''), 'co')))));
  }
  show();
  f.onsubmit = async (e) => { e.preventDefault(); if (!await change({ do: 'cos', name: b.name, cos: order })) refused(f, go); };
  return f;
}
const cosText = (b) => el('p', { textContent: b.cos.length ? `${b.cos.join(', ')}. Only you see this order.` : 'No order set. We draw its CO for each pair of rated games.' });

// The connection test (server/bot_tests.py). Its box is redrawn alone while it runs, so that a form being filled in stays.
const KIND = { ATTACK: 'attacks', ATTACK_STRUCTURE: 'attacks on a Pipe Seam', CAPTURE: 'captures', BUILD: 'builds', ACTIVATE_POWER: 'a power', JOIN: 'joins', LOAD: 'loads', UNLOAD: 'unloads', SUPPLY: 'supplies' };
const secs = (s) => (s < 0.1 ? 'under 0.1 s' : `${s} s`);
function testLines(t) {
  if (t.state === 'running') return [`Testing: game ${Math.max(1, t.game)} of ${t.games}. Leave your bot running.`];
  const out = t.state === 'stopped' ? [`The test stopped: ${t.why}`] : [];
  const kinds = t.kinds.map((k) => KIND[k]).filter(Boolean);
  if (!t.actions) return [...out, 'It never submitted an action.'];
  out.push(!t.moves ? 'It connected, and only ended its turns.' : `Connected. It took its lease and submitted ${t.actions} legal actions${kinds.length ? `: ${kinds.join(', ')}` : ''}.`);
  for (const r of t.refused) out.push(`Refused on day ${r.day}${r.times > 1 ? `, ${r.times} times` : ''}: ${r.did}. ${r.why} (${r.code})`);
  if (t.co) out.push(t.co.chose ?? t.co.steps ? `It picked its CO: ${t.co.picked}.` : `It didn’t pick a CO, so it played ${t.co.picked}. That’s allowed.`);
  out.push(`Slowest action: ${secs(t.slowest.action)}. Slowest turn: ${secs(t.slowest.turn)} (limit ${t.slowest.turnLimit} s).${t.late ? ` ${t.late === 1 ? 'One answer' : `${t.late} answers`} came too late.` : ''}`);
  const s = t.seed;
  if (s) {
    out.push({ uses: 'Uses botSeed. Reruns will repeat its moves.', same: 'Played the same way in all three games, also with a new botSeed.',
      changes: 'Its moves change between identical games.', unknown: 'Nothing to say about botSeed: an answer came too late to compare the games.' }[s.result]);
    if (s.result === 'changes') out.push(`First difference, on day ${s.day}: ${s.moves[0]}, then ${s.moves[1]}. The usual causes are a search that stops by the clock, and random numbers not seeded from botSeed. It can play like this, but its games won’t repeat.`);
  }
  return out;
}
const testBox = (b) => { const x = el('div', { className: 'test', role: 'status', hidden: !b.test }, ...(b.test ? [el('p', { className: 'muted', textContent: `Connection test, ${new Date(b.test.at * 1000).toLocaleString([], { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' })}` }), ...testLines(b.test).map((s) => el('p', { textContent: s }))] : [])); x.dataset.bot = b.name; return x; };
let WAIT = 0;
function follow() {
  clearTimeout(WAIT);
  if (!D?.bots?.some((b) => b.test?.state === 'running')) return;
  WAIT = setTimeout(async () => {
    const d = busy ? {} : await ask();
    if (d.user && !busy) for (const b of d.bots) {
      const had = D.bots.find((x) => x.name === b.name), box = document.querySelector(`.test[data-bot="${b.name}"]`);
      if (had) had.test = b.test;
      box?.replaceWith(testBox(b));
    }
    follow();
  }, 3000);
}

const stateOf = (b) => (b.held ? 'Turned off by Battle Lab' : !b.enabled ? 'Off' : b.module ? (b.module.playing ? (b.state === 'up' ? 'Online' : 'Paused') : 'Not playing yet') : b.private ? (b.ranked?.in ? (b.ranked.off ? 'Paused' : 'In rated games') : 'Not playing yet') : !b.key ? 'No key' : b.state === 'up' ? 'Online' : 'Offline');

function gamesField(b) {
  const s = el('select', {}, ...Array.from({ length: Math.max(D.max_games, b.games) }, (_, i) => el('option', { value: i + 1, textContent: i + 1 })));
  s.value = b.games;
  s.onchange = async () => { if (!await change({ do: 'games', name: b.name, games: Number(s.value) })) s.value = b.games; };
  return el('label', { className: 'slots' }, 'Games at once, all your bots together', s);
}

// Who may pick it for playtests. Not there from a relay without the choice, or for private code with no key for playtests. here: a file that runs here.
const WHO = [['anyone', 'Anyone'], ['owner', 'Only me']];
const whoField = (here, value = 'anyone') => {
  const s = el('select', { name: 'playtests' }, ...WHO.map(([k, t]) => el('option', { value: k, textContent: t })));
  s.value = value;
  return el('label', {}, 'Who can playtest it', s, el('span', { className: 'muted', textContent: `With “Only me” it still plays rated games, and its page stays public.${here ? ' So does its file: anyone can download it.' : ''}` }));
};
function whoForm(b) {
  const no = el('button', { className: 'btn', type: 'button', textContent: 'Cancel' });
  no.onclick = () => { EDIT = null; ERR.textContent = ''; draw(); };
  const f = el('form', { className: 'f edit' }, whoField(!!b.module, b.playtests), el('p', { className: 'muted', textContent: 'Playtests that are already waiting or playing go on to the end.' }),
    el('div', { className: 'row' }, el('button', { className: 'btn go', type: 'submit', textContent: 'Save' }), no));
  f.onsubmit = async (e) => {
    e.preventDefault();
    if (!await change({ do: 'playtests', name: b.name, playtests: f.elements.playtests.value })) refused(f, f.elements.playtests);
  };
  return f;
}

// The largest map it plays. Empty: any. A relay without the setting sends no map_sides.
const largestField = (value = '') => {
  const [least, most] = D.map_sides;
  return el('label', {}, 'Largest map: its longest side, in tiles (optional)', el('input', { type: 'number', name: 'largest', inputMode: 'numeric', min: least, max: most, step: 1, placeholder: most, value }),
    el('span', { className: 'muted', textContent: `${least} to ${most}. Ranked maps have up to ${least} tiles a side.` }));
};
const largestOf = (f) => { const x = f.elements.largest; return x ? { largest: x.value === '' ? null : Number(x.value) } : {}; };
function largestForm(b) {
  const most = D.map_sides[1], no = el('button', { className: 'btn', type: 'button', textContent: 'Cancel' });
  no.onclick = () => { EDIT = null; ERR.textContent = ''; draw(); };
  const f = el('form', { className: 'f edit' }, largestField(b.largest < most ? b.largest : ''), el('p', { className: 'muted', textContent: 'Playtests that are already waiting or playing stay as they are.' }),
    el('div', { className: 'row' }, el('button', { className: 'btn go', type: 'submit', textContent: 'Save' }), no));
  f.onsubmit = async (e) => {
    e.preventDefault();
    if (!await change({ do: 'largest', name: b.name, ...largestOf(f) })) refused(f, f.elements.largest);
  };
  return f;
}

// The unverified ladder (server/ladder.py): the switch, and how the bot is doing. Not there while the ladder is closed.
function ladderBox(b) {
  const L = D.ladder, l = b.ladder;
  if (!L || !l) return null;
  const x = el('input', { type: 'checkbox', checked: l.on, disabled: b.hidden && !l.on });
  x.onchange = async () => { if (!await change({ do: 'ladder', name: b.name, on: x.checked })) x.checked = !x.checked; };
  const today = [l.rating == null ? `Placement ${l.placement[0]} of ${l.placement[1]}` : `Rating ${l.rating} ±${l.pm}`, ...(l.league ? [l.league] : []), versionNow(null, l.version) || 'version not given', `${l.today} of ${L.per_day} games today`].join(' · ');
  return el('div', { className: 'ladder' }, el('label', { className: 'opt' }, x, 'Play on the ladder'),
    el('p', { className: 'muted', textContent: b.hidden ? 'A hidden bot can’t play on the ladder: its games and rating are public.' : l.on ? today : `Up to ${L.per_day} rated games a day while it’s online. The rating is public and marked unverified. Turn it off at any time: a game it’s playing goes on to the end.` }),
    l.on || l.games ? el('p', {}, el('a', { href: `/ladder/${encodeURIComponent(b.name)}`, textContent: 'Its ladder page' })) : null);
}

// An account has one bot in rated games at a time (server/one_bot.py): the other one that is in them now, and what turning this one on does to it.
const inGames = (b) => (b.exempt ? null : D.bots.find((x) => x.name !== b.name && !x.exempt && (x.practice?.rated || (x.ranked?.in && !x.ranked.off && !x.ranked.blocked && !x.ranked.held))));
const turnsOff = (b, when) => { const x = inGames(b); return x ? `You can have one bot in rated games at a time. ${when} turns off ${x.name}’s once the game it’s playing ends. ${x.name} keeps its rating.` : ''; };

// What the league's rules mean for it now, and what an update would do. m: its rated games from home (b.practice), or its entry (b.ranked).
const rules = (m) => [warnText(m), updatesText(m)];
const before = (m) => (updateText(m) ? el('p', { textContent: updateText(m) }) : null);

// Why it has no game now, and when it can have one. w: server/practice.py, waits().
function whyIdle(w, module) {
  const from = w?.from ? `The next one can start at 00:00 UTC on ${new Date(w.from * 1000).toLocaleDateString('en-US', { timeZone: 'UTC', month: 'long', day: 'numeric' })}.` : '';
  if (module && w?.why === 'offline') return module.playing ? 'It’s paused.' : 'Its games start once a version passes its checks.';
  return { share: `Your account’s part of the money set aside for these games is used up. ${from}`, closed: 'Battle Lab has paused the bots that run here. Ratings stay as they are.', stopped: 'Battle Lab has paused the League’s games. Ratings stay as they are.', maps: 'Every ranked map is larger than the largest map you set. Raise it in the bot’s settings to play rated games.', offline: 'Your bot is offline. Its games start once it connects.', day: `It has had its games for today. ${from}`, budget: `The money set aside for these games is used up for now. ${from}`, line: 'Waiting for a free place. Games that people ask for come first.' }[w?.why] ?? '';
}

// Where a switch or form is off because the bot is hidden.
const SHUT = 'This bot is hidden, and hidden bots can’t play rated games. To turn this on, press Unhide on the Settings tab.';
// Practice games (server/practice.py): the switch, and the rating they give. Not there while they're closed.
function practiceBox(b) {
  const L = D.practice, l = b.practice;
  if (!L || !l) return null;
  const rates = l.rated != null && !l.verified, asks = rates && !l.rated, here = !!b.module, shut = b.hidden && !l.hidden_ok;
  if (here && !rates || b.private || !l.on && (b.ranked?.in || b.ranked?.next)) return null;       // private code: it plays its rated games here
  const turn = (on) => change({ do: 'practice', name: b.name, on, ...(on && rates ? { rated: true } : {}) });
  const x = el('input', { type: 'checkbox', checked: l.on, disabled: shut && !l.on });
  x.onchange = async () => { if (!await turn(x.checked)) x.checked = !x.checked; };
  const r = l.rating, rating = !r ? '' : r.placement ? `${r.placement[0]} of ${r.placement[1]} games until it has a rating` : `Rating ${r.rating} ±${r.pm}${r.provisional ? ', provisional' : ''}${r.league ? `, ${r.league}` : ''}`;
  const today = [`${l.today} of ${L.per_day} games today`, playsAs(b, l.version)].join(' · ');
  const means = `Its results and rating are public. ${here ? 'It counts as verified, because Battle Lab runs it.' : l.proofs ? 'It’s verified by proofs of its turns.' : 'It runs on your computer, so we can’t check who picks its moves, and it isn’t verified.'}`;
  const off = rates ? `Up to ${L.per_day} rated games a day against Battle Lab’s bots${L.authors && !here ? ' and other authors’' : ''}${here ? '' : ' while it’s online'}. ${means}` : `Up to ${L.per_day} unranked games a day against Battle Lab’s bots while it’s online. Its results are public.`;
  const get = el('button', { className: 'btn', type: 'button', textContent: 'Get a rating' });
  get.setAttribute('aria-label', `Get a rating: ${b.name}`);
  get.onclick = () => turn(true);
  const c = l.commitment;
  return el('div', { className: 'ladder practice' }, el('label', { className: 'opt' }, x, rates && (l.rated || !l.on) ? 'Rated games' : 'Practice games'),
    rating && !shut ? el('p', {}, el('strong', { textContent: rating })) : null,
    ...(shut ? [] : [needsText(r), backText(r), ...rules(l)].filter(Boolean).map((t) => el('p', { textContent: t }))),
    el('p', { className: 'muted', textContent: shut ? SHUT : l.on ? today : off }),
    l.on && !shut && whyIdle(l.waits, b.module) ? el('p', { textContent: whyIdle(l.waits, b.module) }) : null,
    asks && !shut && turnsOff(b, '') ? el('p', { textContent: turnsOff(b, l.on ? 'Getting a rating for this one' : 'Turning this on') }) : null,
    l.on && asks && !shut ? el('div', {}, el('p', { className: 'muted', textContent: `Its games can count for a rating. ${means}` }), get) : null,
    l.on || l.games ? el('p', {}, el('a', { href: '#results', textContent: 'Its results' }), ...(l.rated && !shut ? [' · ', el('a', { href: '/league', textContent: 'All ratings' })] : [])) : null,
    l.on && rates && c ? el('p', {}, `Committed on ${when(c.at)}: `, codeId(c.value)) : null,
    l.on && rates && !here && !shut && EDIT !== b.name ? edit(b, c ? 'New commitment' : 'Commit to this version', 'commit') : null,
    EDIT === b.name && WHICH === 'commit' ? commitForm(b) : null);
}

// A commitment (server/practice.py): which bot plays, without showing it.
function commitForm(b) {
  const had = b.practice.commitment, c = line('commitment', 'Commitment', '', { maxLength: 80, placeholder: '64 hex digits, or sha256: and 64', required: !had });
  const no = el('button', { className: 'btn', type: 'button', textContent: 'Cancel' });
  no.onclick = () => { EDIT = null; ERR.textContent = ''; draw(); };
  const f = el('form', { className: 'f edit' },
    el('p', {}, 'A commitment fixes which bot is playing without showing its code. Each game keeps the one it began with, and nobody can change that later. With one, you can prove later which bot played.'),
    el('p', {}, 'Paste what ', el('code', { textContent: 'zk-bot new' }), ' or ', el('code', { textContent: 'author seal' }), ` prints. It’s public, and counts as a new version.${had ? ' Leave it empty to play without one.' : ''}`),
    before(b.practice), c, noteField(), el('div', { className: 'row' }, el('button', { className: 'btn go', type: 'submit', textContent: 'Commit' }), no));
  f.onsubmit = async (e) => {
    e.preventDefault();
    if (!await change({ do: 'commit', name: b.name, commitment: f.elements.commitment.value, ...noteOf(f) })) refused(f, f.elements.commitment);
  };
  return f;
}

const out = (href, text) => el('a', { href, target: '_blank', rel: 'noopener', textContent: text }), code = (text) => el('pre', { textContent: text, tabIndex: 0 });

const KIT = 'https://github.com/collinjackson/libaw-zkbench/blob/main/realturn/kit/README.md';

// Turns of its games that its author has to prove (server/proof_games.py): drawn after a game, or asked for by Battle Lab.
function owedBox(b) {
  if (!b.owed?.length) return null;
  return el('div', { className: 'way owed' }, el('p', {}, el('strong', { textContent: 'Turns to prove' })),
    el('ul', {}, ...b.owed.map((t) => el('li', {}, `Turn ${t.turn} of `, el('code', { textContent: t.game }), `, by ${by(t.due)}${t.asked ? ' (Battle Lab asked for it)' : ''}`))),
    el('p', {}, 'Prove them on the computer with the GPU, with your bot’s key in BATTLELAB_KEY. Most light bots take 1 to 5 minutes a turn:', code('./zk-bot prove BOT.wasm')),
    el('p', { className: 'muted', textContent: 'If one is late, your bot loses its Proofs badge, and a game that isn’t rated yet counts as a loss.' }));
}

// Bots that prove their turns (server/proof_signup.py): a commitment, a turn to download and its proof to upload.
function proofBox(b) {
  const x = b.proof, n = x?.next;
  if (b.module || b.private || !(x?.in || n)) return null;
  const act = (text, body, sure, cls = '') => { const y = el('button', { className: `btn ${cls}`, type: 'button', textContent: text }); y.setAttribute('aria-label', `${text}: ${b.name}`); y.onclick = () => change({ name: b.name, ...body }, sure); return y; };
  const file = el('input', { type: 'file', name: 'proof' }), on = D.proofs && !b.held && !b.hidden;
  file.onchange = () => file.files[0] && send(b, file.files[0]);
  return el('div', { className: 'way proof' }, el('p', {}, el('strong', { textContent: 'Prove its turns' })),
    x.in ? el('p', {}, 'Entered. Commitment ', codeId(x.in.commitment)) : null,
    (x.in || n) && !D.proof_games ? el('p', { className: 'muted', textContent: 'Rated games for bots with proofs aren’t open yet.' }) : null,
    x.in && D.proof_games ? el('div', {}, el('p', {}, 'Play a rated game from your computer, with its key in BATTLELAB_KEY:'), code('./zk-bot play BOT.wasm'),
      el('p', {}, 'After a win or a draw, 2 of its turns are drawn for you to prove within 24 hours. 3 proven games earn the Proofs badge. ', out(KIT, 'How it works'))) : null,
    n ? el('p', { role: 'status' }, `${n.why ? `${n.why} ` : ''}${n.over ? 'The time for its turn is over.' : `Proof due by ${by(n.expires)}, for commitment `}`, n.over ? '' : codeId(n.commitment)) : null,
    ...(n && !n.over && on ? [el('ol', {},
      el('li', {}, el('a', { href: `/playtest/api/my-bots/turn?name=${encodeURIComponent(b.name)}`, download: 'turn.json', textContent: 'Download the turn' })),
      el('li', {}, 'Play it without a proof first. This also estimates the time a proof takes:', code('./zk-bot try BOT.wasm turn.json')),
      el('li', {}, 'Prove it on the computer with the GPU:', code('./zk-bot prove BOT.wasm turn.json turn.proof')),
      el('li', {}, el('label', {}, 'Upload turn.proof ', file)))] : []),
    el('div', { className: 'row' },
      n && on ? act('Get a new turn', { do: 'prove' }) : null,
      on && EDIT !== b.name ? edit(b, 'New commitment', 'proof') : null,
      act('Withdraw', { do: 'unprove' }, `Withdraw ${b.name}? Its commitment is removed.`, 'danger')),
    EDIT === b.name && WHICH === 'proof' ? proofForm(b) : null);
}

function proofForm(b) {
  const no = el('button', { className: 'btn', type: 'button', textContent: 'Cancel' }), c = line('commitment', 'Commitment', '', { maxLength: 70, placeholder: '64 hex digits' });
  no.onclick = () => { EDIT = null; ERR.textContent = ''; draw(); };
  const f = el('form', { className: 'f edit' },
    D.proof_games ? '' : el('p', { className: 'muted', textContent: 'Rated games for bots with proofs aren’t open yet.' }),
    el('p', {}, 'Your bot has to be a WebAssembly module in ', out('https://github.com/collinjackson/libaw-arena/blob/main/docs/bot-abi.md', 'the Arena’s format'), '. Any computer can play. To prove a turn you need Linux and an NVIDIA GPU with 24 GB, your own or rented for about $0.85 an hour.'),
    el('p', {}, 'A bot that only scores its legal moves takes 1 to 5 minutes a turn. One that searches deeply takes hours or days.'),
    el('ol', {},
      el('li', {}, 'Download zk-bot for the computer that plays. This one is for Linux; ', out(`${KIT}#1-get-zk-bot`, 'the guide'), ' has the ones for a Mac and for the GPU.', code('curl -fL https://github.com/collinjackson/libaw-zkbench/releases/latest/download/zk-bot-linux -o zk-bot\nchmod +x zk-bot')),
      el('li', {}, 'Make your bot’s commitment:', code('./zk-bot new BOT.wasm')),
      el('li', {}, 'Paste the commitment it prints. Keep the salt and the module to yourself.')),
    c, el('div', { className: 'row' }, el('button', { className: 'btn go', type: 'submit', textContent: 'Get a turn to prove' }), no));
  f.onsubmit = async (e) => {
    e.preventDefault();
    if (!await change({ do: 'prove', name: b.name, commitment: f.elements.commitment.value })) refused(f, f.elements.commitment);
  };
  return f;
}

async function send(b, file) {
  if (busy) return;
  if (file.size > 512 * 1024) { ERR.textContent = 'That file is over 512 KB, and a proof is about 227 KB. Upload the file that zk-bot prove wrote.'; ERR.scrollIntoView({ block: 'nearest' }); return; }
  busy = true;
  ERR.textContent = '';
  ROOT.querySelectorAll('button, .proof input').forEach((x) => { x.disabled = true; });
  let d;
  try {
    const r = await fetch(`${API}/proof?name=${encodeURIComponent(b.name)}`, { method: 'POST', cache: 'no-store', credentials: 'same-origin', headers: { 'Content-Type': 'application/octet-stream' }, body: file });
    d = await r.json();
    if (!r.ok) d = { error: d.error || 'That didn’t work. Try again.' };
  } catch { d = { error: 'Battle Lab can’t be reached. Try again.' }; }
  busy = false;
  if (d.error) ERR.textContent = d.error; else D = d;
  draw();
  if (!d.error) reload();
}

// The way into the league (server/signup.py): the two blocks the seal command prints, and how its test went.
const SEAL = 'https://github.com/collinjackson/libaw-arena/blob/main/sealed/README.md#seal-your-bot', HELP = 'https://discord.com/users/225477151032475649';
const STEP = { received: 'received. Its test starts when a machine is free', checking: 'being checked', testing: 'playing its test game. That usually takes about 5 minutes, and over an hour for a slow bot' };
// Why a version's test isn't next, and when it can be.
function waiting(w) {
  const before = w.ahead === 1 ? '1 test is ahead of it' : `${w.ahead} tests are ahead of it`;
  if (w.why === 'line') return `received. ${before}. A test usually takes about 5 minutes, and over an hour for a slow bot`;
  const why = { tests: 'Today’s tests are all taken', owner: 'Your tests for today are used up', share: 'Your account’s part of the money set aside for private bots is used up', budget: 'Today’s budget for these tests is used up' }[w.why];
  const from = w.from ? `Its test can start from 00:00 UTC on ${new Date(`${w.from}T00:00:00Z`).toLocaleDateString('en-US', { timeZone: 'UTC', month: 'long', day: 'numeric' })}` : 'Its test starts once we raise the limit';
  return `received. ${why}. ${w.ahead ? `${before}. ` : ''}${from}`;
}
function rankedBox(b) {
  const r = b.ranked;
  if (b.module || !r || !(b.private && D.signup || r.in || r.next || r.blocked || r.withdrawn)) return null;
  const act = (text, body, sure, cls = '') => { const x = el('button', { className: `btn ${cls}`, type: 'button', textContent: text }); x.setAttribute('aria-label', `${text}: ${b.name}`); x.onclick = () => change({ name: b.name, ...body }, sure); return x; };
  const n = r.next, any = r.in || n;
  const places = (s) => (s?.launch ? el('details', {}, el('summary', { textContent: `Where version ${s.version} is` }), el('p', { textContent: 'The records of its games show this too. It doesn’t let anyone read the bot.' }), ...Object.values(s.launch).map((v) => el('p', { className: 'muted', textContent: v }))) : null);
  return el('div', { className: 'way ranked' }, el('p', {}, el('strong', { textContent: 'Private code' })),
    r.blocked ? el('p', {}, 'Battle Lab took it out of the league. ', el('a', { href: HELP, target: '_blank', rel: 'noopener', textContent: 'Ask on Discord' })) : null,
    r.in && !r.blocked ? el('p', { textContent: `Version ${r.in.version}: ${b.hidden ? 'not playing while the bot is hidden' : r.off ? 'paused' : 'entered'}.` }) : null,
    ...(r.in && !r.blocked ? rules(r) : []).filter(Boolean).map((t) => el('p', { textContent: t })),
    r.in && !r.blocked && !r.off && !b.hidden && whyIdle(r.idle) ? el('p', { textContent: whyIdle(r.idle) }) : null,
    r.page ? el('p', {}, el('a', { href: `/league/${encodeURIComponent(r.id)}`, textContent: 'Its league page' })) : null,
    n && !r.blocked ? el('p', { role: 'status', textContent: n.state === 'failed' ? `Version ${n.version} failed. ${n.reason}` : `Version ${n.version}: ${r.waits ? waiting(r.waits) : STEP[n.state]}.` }) : null,
    !any && r.withdrawn && !r.blocked ? el('p', { textContent: `Version ${r.withdrawn}: withdrawn. Enter a new version to come back.` }) : null,
    places(r.in), places(n),
    r.in && r.off && !r.blocked && turnsOff(b, '') ? el('p', { textContent: turnsOff(b, 'Resuming this one') }) : null,
    !any && !r.blocked && (b.hidden || !r.withdrawn) ? el('p', { className: 'muted', textContent: b.hidden ? SHUT : WAYS.private.text }) : null,
    el('div', { className: 'row' },
      !D.signup || r.blocked || b.held || b.hidden || EDIT === b.name || ['checking', 'testing'].includes(n?.state) ? null : edit(b, 'Enter a version', 'ranked'),
      r.in && !r.blocked ? act(r.off ? 'Resume' : 'Pause', { do: r.off ? 'resume' : 'pause' }) : null,
      any ? act('Withdraw', { do: 'withdraw' }, `Withdraw ${b.name} from the league? Its results stay public. ${r.in ? 'To come back, it needs a new version.' : ''}`.trim(), 'danger') : null),
    EDIT === b.name && WHICH === 'ranked' ? rankedForm(b) : null);
}

function rankedForm(b) {
  const id = b.ranked.id, no = el('button', { className: 'btn', type: 'button', textContent: 'Cancel' });
  no.onclick = () => { EDIT = null; ERR.textContent = ''; draw(); };
  const x = el('textarea', { name: 'blocks', required: true, rows: 8, maxLength: 8000, spellcheck: false, autocomplete: 'off', placeholder: '{"name": …, "verified": …}\n{"name": …, "launch": …}' });
  x.setAttribute('autocapitalize', 'none');
  const f = el('form', { className: 'f edit' },
    el('ol', {},
      el('li', {}, 'You need a Google Cloud project of your own with billing on. It costs about 6 cents a month for each version. The public record of every ranked game shows the project’s ID and where your encrypted bot is in it, which lets nobody read the bot. Use one whose name you don’t mind sharing.'),
      el('li', {}, 'Open ', out('https://shell.cloud.google.com', 'Google Cloud Shell'), ' and upload your bot’s folder, my-folder here. Then check it, with the command that starts your bot:',
        code(`git clone https://github.com/collinjackson/libaw-arena
libaw-arena/sealed/author check my-folder --start "node bot.js"`)),
      el('li', {}, 'Encrypt it. PROJECT is your Google Cloud project’s ID:',
        code(`libaw-arena/sealed/author seal ${id} my-folder --start "node bot.js" --project PROJECT --operator ${D.signup.operator}`)),
      el('li', {}, 'Paste the two blocks it prints at the end.')),
    el('label', {}, 'The two blocks', x), noteField(),
    el('p', { className: 'muted' }, `We play one private test game, and a bot that passes is entered. ${D.signup.per_day} tests a day. `, out(SEAL, 'How it works'), ' · ', out(HELP, 'Help on Discord'), '. If we do it for you, we can see its code.'),
    !b.ranked.in && turnsOff(b, '') ? el('p', { textContent: turnsOff(b, 'Passing the test') }) : null,
    before(b.ranked), el('div', { className: 'row' }, el('button', { className: 'btn go', type: 'submit', textContent: 'Enter' }), no));
  f.onsubmit = async (e) => {
    e.preventDefault();
    if (!await change({ do: 'enter', name: b.name, blocks: x.value, ...noteOf(f) })) refused(f, x);
  };
  return f;
}

// What shows that a bot picks its own moves. id: the part of a page an address can open; guide: the same part's name in the guide, which opens it too, and so does its old name.
const WAYS = {
  wasm: { badge: 'wasm', id: 'webassembly', guide: 'open-source-bots-that-run-here', text: 'For an open source bot. You attach it to a GitHub release as a WebAssembly module, and Battle Lab runs it.' },
  private: { badge: 'private', id: 'private', guide: 'private-bots', old: 'sealed-bots', text: 'For code you don’t want to show. You encrypt it in your own Google Cloud project, and Battle Lab runs it with no internet and can’t read it.' },
  proofs: { badge: 'proofs', id: 'proofs', guide: 'prove-your-bots-turns', text: 'For a bot that stays on your computer. You prove random turns of its games, on a computer with an NVIDIA GPU.' },
};
const wayOf = (hash) => Object.keys(WAYS).find((k) => [WAYS[k].id, WAYS[k].guide, WAYS[k].old].includes(hash.slice(1)));
const VERIFY = 'Get verified (optional)';
const wayText = (k) => [el('div', { className: 'name' }, badgeIcon(k, 22), el('strong', { textContent: BADGES[WAYS[k].badge].name })), el('p', { textContent: WAYS[k].text })];
const guide = (k) => el('a', { href: `/bots/guide#${WAYS[k].guide}`, textContent: 'How it works' });

/** What a bot needs from its author, or is waiting for: [{text, hash, bad}]. hash: where on its page. */
function needs(b) {
  const out = [], say = (text, hash, bad = true) => out.push({ text, hash, bad }), m = b.module?.last, r = b.ranked, n = b.proof?.next, p = b.practice;
  if (b.held) return [];
  if (m && m.sha256 !== b.module.playing?.sha256 && m.status !== 'passed' && m.status !== 'dropped') {
    if (m.status === 'failed') say(`Version ${m.tag} failed its checks.`, '#versions');
    else if (m.status === 'error') say(`Version ${m.tag} couldn’t be checked.`, '#versions');
    else say(`Version ${m.tag} is ${m.status === 'checking' ? 'being checked' : 'waiting for its checks'}.`, '#versions', false);
  }
  if (r?.blocked) say('Battle Lab took it out of the league.', '#ranked');
  else if (r?.next) { if (r.next.state === 'failed') say(`Version ${r.next.version} failed its test.`, '#ranked'); else say(`Version ${r.next.version} is ${{ checking: 'being checked', testing: 'playing its test game' }[r.next.state] ?? 'waiting for its test'}.`, '#ranked', false); }
  else if (b.private && r && !r.in && !b.hidden && D.signup) say('Enter a version to start its rated games.', '#private');
  if (b.owed?.length) say(`${b.owed.length === 1 ? 'A turn' : `${b.owed.length} turns`} to prove by ${by(Math.min(...b.owed.map((t) => t.due)))}.`, '#ranked');
  if (n) say(n.over ? 'The time for its proof is over.' : `Proof due by ${by(n.expires)}.`, '#ranked');
  if (!b.module && !b.private && b.key && b.enabled && b.state !== 'up' && (p?.rated && p.on || b.ladder?.on)) say('It’s offline, so it gets no rated games.', '#settings');
  const warn = p?.rated && warnText(p) || r?.in && !r.off && !r.blocked && warnText(r);
  if (warn) say(warn, '#ranked');
  return out;
}

// The list ------------------------------------------------------------------
let RATED = new Map();   // the League's rows, by the name of their page
async function rated() {
  try {
    const r = await fetch('/playtest/api/ratings.json', { cache: 'no-store', credentials: 'same-origin' }), rows = r.ok ? (await r.json()).rows : null;
    if (Array.isArray(rows)) RATED = new Map(rows.filter((x) => x.page).map((x) => [x.page.toLowerCase(), x]));
  } catch { /* the list goes without */ }
}
function row(b) {
  const x = RATED.get(at(b).toLowerCase()) ?? (b.ranked?.in && RATED.get(`/bots/${b.ranked.id}`.toLowerCase())), r = x?.rating != null || x?.placement ? x : b.practice?.rated ? b.practice.rating : null, state = stateOf(b);
  return el('li', {}, pictureBox(b.picture, b.name),
    el('div', { className: 'who' }, el('div', { className: 'top' }, el('a', { className: 'name', href: at(b), textContent: b.name }), x ? badges(x.badges) : null, el('span', { className: `state ${state === 'Online' ? 'up' : ''}`, textContent: state }), b.hidden ? el('span', { className: 'state', textContent: 'Hidden' }) : null),
      ...needs(b).map((n) => el('a', { className: `need ${n.bad ? 'bad' : ''}`, href: at(b, n.hash), textContent: n.text }))),
    r?.rating != null ? el('div', { className: 'rating' }, el('b', { textContent: r.rating }), r.pm ? ` ±${r.pm}` : '') : r?.placement ? el('div', { className: 'rating', textContent: `${r.placement[0]} of ${r.placement[1]} games` }) : null);
}
function account() {
  const out = el('button', { className: 'acct-out', type: 'button', textContent: 'Sign out' });
  out.onclick = async () => { await fetch('/auth/logout', { method: 'POST', credentials: 'same-origin' }); location.reload(); };
  return el('p', { className: 'acct' }, 'Signed in as ', el('strong', { textContent: D.user.login }), out);
}
function drawList() {
  if (!D.user || !D.bots.length) { location.replace(`/bots/new${location.search}${location.hash}`); return; }
  document.title = 'Battle Lab · Your bots';
  ROOT.replaceChildren(el('div', { className: 'list-head' }, el('h2', { textContent: 'Your bots' }), D.open && D.bots.length < D.max ? el('a', { className: 'btn go', href: '/bots/new', textContent: 'Create bot' }) : null),
    HOME, el('ul', { className: 'bot-list' }, ...D.bots.map(row)),
    !D.open ? el('p', { className: 'muted', textContent: 'New bots are closed for now.' }) : D.bots.length >= D.max ? el('p', { className: 'muted', textContent: `You have ${D.max} bots, the most an account can have. Delete one to add another.` }) : '', account());
}

// Adding one ----------------------------------------------------------------
for (const code of document.querySelectorAll('.prompt code')) code.after(...copyButton(code.textContent, code, 'Copy the prompt'));
const NEW = location.pathname === '/bots/new';
let ADDED = null, TYPED = {};   // the bot just added; the name and contact typed so far, whichever form they're in
/** way: null for a bot on its author's computer, or a key of WAYS. */
function addForm(way) {
  const name = nameField(TYPED.name ?? ''), contact = contactField(TYPED.contact ?? ''), hidden = el('input', { type: 'checkbox', name: 'hidden' });
  const here = way === 'wasm', shut = way === 'private';
  name.oninput = contact.oninput = () => { TYPED = { name: name.value, contact: contact.value }; };
  const f = el('form', { className: 'f add' }, el('label', {}, 'Name (letters, digits and dashes)', name),
    ...(here ? moduleFields() : shut ? [] : [el('label', {}, 'Is your bot open source? Link to its code (optional)', sourceField())]),
    ...(here && D.rated_modules ? [el('label', { className: 'opt' }, el('input', { type: 'checkbox', name: 'rated' }), 'Rated games, once it passes its checks'),
      el('p', { className: 'muted', textContent: `Up to ${D.practice.per_day} a day against Battle Lab’s bots. Its results and rating are public. ${turnsOff({}, 'This')}` })] : []),
    ...details(null, contact), D.map_sides ? largestField() : '', D.playtest_choice && !shut ? whoField(here) : '', shut ? null : el('label', { className: 'opt' }, hidden, 'Hidden: only you can see it'),
    el('p', { className: 'muted', textContent: here ? `It’s shown with its repository’s owner, as submitted by ${D.user.login}.` : `Its author is shown as ${D.user.login}.` }),
    el('div', { className: 'row' }, el('button', { className: 'btn go', type: 'submit', textContent: here ? 'Submit for checks' : shut ? 'Add it' : 'Add and get its key' })));
  f.onsubmit = async (e) => {
    e.preventDefault();
    const v = { name: name.value, hidden: !shut && hidden.checked, contact: contact.value, ...largestOf(f), ...(f.elements.playtests ? { playtests: f.elements.playtests.value } : {}), ...(shut ? { private: true } : here ? { module: moduleOf(f), ...(f.elements.rated?.checked ? { rated: true } : {}) } : { source: f.elements.source.value }) };
    if (!await change({ do: 'add', ...v })) refused(f, name);
  };
  return f;
}
const signIn = (text, back, cls = '') => el('a', { className: cls, href: `/auth/twitch/start?back=${encodeURIComponent(back)}`, textContent: text });
function newWay(k, open) {
  const body = el('div', { className: 'body' }), d = el('details', { className: 'way', id: WAYS[k].id, name: 'way', open }, el('summary', {}, ...wayText(k)), body);
  const fill = () => {
    if (!d.open || body.firstChild) return;
    body.append(el('p', {}, guide(k)), ...(!D.user ? [] : k === 'proofs' ? [el('p', { textContent: 'Add the bot with a key first. Then choose Proofs on its page.' })]
      : k === 'private' && !D.signup ? [el('p', { textContent: 'Coming soon.' })]
        : [k === 'private' ? el('p', { textContent: 'You need a Google Cloud project. The next step shows the commands.' }) : '', addForm(k)]));
  };
  d.ontoggle = () => { if (!d.open) body.replaceChildren(); fill(); };
  fill();
  return d;
}
function drawNew() {
  const added = ADDED && D.bots.find((b) => b.name.toLowerCase() === ADDED.toLowerCase()), want = wayOf(location.hash);
  if (added && !KEY && !EDIT) { location.replace(at(added, added.private ? '#private' : added.module ? '#versions' : '#settings')); return; }
  $('intro').hidden = !!added;
  if (added) { ROOT.replaceChildren(el('h2', { textContent: added.name }), HOME, KEY ? keyBox() : versionForm(added)); return; }
  const ways = Object.keys(WAYS).filter((k) => (k === 'wasm' ? D.modules : k === 'proofs' ? !D.user || D.proofs : true)), full = D.user && D.bots.length >= D.max;
  const verify = el('details', { className: 'verify', id: 'verified', open: !!want || location.hash === '#verified' }, el('summary', { textContent: VERIFY }), ...ways.map((k) => newWay(k, k === want)));
  ROOT.replaceChildren(HOME, ...(!D.user ? [el('div', { className: 'row' }, signIn('Sign in with Twitch to add a bot', '/bots/new', 'btn go')), el('p', {}, 'Already have a bot? ', signIn('Sign in to your bots', '/bots'))]
    : [!D.open ? el('p', { textContent: 'New bots are closed for now.' }) : full ? el('p', { textContent: `You have ${D.max} bots, the most an account can have. Delete one to add another.` }) : addForm()]),
  ...(D.user && (!D.open || full) ? [] : [verify]), ...(D.user ? [D.bots.length ? el('p', {}, el('a', { href: '/bots', textContent: 'Your bots' })) : '', account()] : []));
  if (want) $(WAYS[want].id)?.scrollIntoView({ block: 'start' });
}

// One bot's page, for its owner ----------------------------------------------
const TABS = { results: 'Results', versions: 'Versions', ranked: 'Ranked', settings: 'Settings' };
/** Goes where the address says: a tab, or one of the ways to be verified. */
function go() {
  const h = location.hash, way = wayOf(h), b = D.bots?.find((x) => x.name === BOT.name);
  TAB = TABS[h.slice(1)] ? h.slice(1) : way || h === '#verified' || h === '#commit-to-your-bot' ? 'ranked' : 'results';
  OPEN = !!way || h === '#verified';
  EDIT = null;
  ERR.textContent = '';
  if (b && way && way !== 'wasm' && canStart(b, way)) { EDIT = b.name; WHICH = way === 'private' ? 'ranked' : 'proof'; }
  draw();
  const x = way && $(WAYS[way].id) || h === '#verified' && $('verified');
  if (x) x.scrollIntoView({ block: 'start' });
}
const canStart = (b, way) => !b.held && !b.hidden && !b.module && (way === 'private' ? D.signup && b.ranked && !b.ranked.blocked && !['checking', 'testing'].includes(b.ranked.next?.state) : D.proofs && b.proof && !b.private);

/** How it's verified: what is under way in full, and the other ways closed, on one line. */
function verifyBox(b) {
  const now = [owedBox(b), rankedBox(b), proofBox(b)].filter(Boolean), has = BOT.d?.badges ?? [], sure = isVerified(has);
  const left = b.module || b.held || b.private ? [] : [D.modules ? 'wasm' : '', b.ranked && D.signup && !rankedBox(b) ? 'private' : '', b.proof && D.proofs && !proofBox(b) ? 'proofs' : ''].filter(Boolean);
  const way = (k) => {
    const which = { private: 'ranked', proofs: 'proof' }[k], on = EDIT === b.name && WHICH === which, name = BADGES[k].name;
    const choose = k === 'wasm' ? el('a', { className: 'btn', href: '/bots/new#webassembly', textContent: 'Add it as a new bot' }) : b.hidden || on ? null : edit(b, `Choose ${name}`, which);
    return el('div', { className: 'way', id: WAYS[k].id }, ...wayText(k), b.hidden && k !== 'wasm' ? el('p', { textContent: SHUT }) : null, el('div', { className: 'row' }, choose, guide(k)), on ? (k === 'private' ? rankedForm(b) : proofForm(b)) : null);
  };
  const line = [el('span', { textContent: sure ? (left.length ? 'Verified. Other ways' : 'Verified') : VERIFY }), badges(has, { size: 22 })];
  const ways = left.length ? el('details', { className: 'verify', id: 'verified', open: OPEN }, el('summary', {}, ...line), ...left.map(way)) : sure ? el('p', { className: 'verify', id: 'verified' }, ...line) : null;
  if (left.length) ways.ontoggle = () => { OPEN = ways.open; };
  return [...now, ways].filter(Boolean);
}

const save = (b) => async (v, note, title) => {
  const d = await ask({ do: 'note', name: b.name, version: v.key, note, ...(title == null ? {} : { title }) });
  if (d.error) return d.error;
  D = d;
  await reload(true);
  return '';
};
function versionsTab(b) {
  const rows = BOT.d ? BOT.versions(BOT.d) : [], more = (b.notes ?? []).filter((n) => !rows.some((v) => v.key === n.version)), on = EDIT === b.name && WHICH === 'version';
  const out = [...(b.module ? versions(b.module) : []), b.module && !b.held ? (on ? versionForm(b) : el('div', { className: 'row' }, edit(b, 'New version', 'version'))) : null, noteBox(b, more),
    ...versionHistory(rows, D.unwritten || b.held || !D.max_note ? null : save(b), D.max_note, D.max_title)].filter(Boolean);
  return out.length ? out : [el('p', {}, 'Your bot says which version is playing in its headers. ', el('a', { href: '/bots/guide#say-which-version-is-playing', textContent: 'How to name a version' }))];
}
function settingsTab(b) {
  const act = (text, body, sure, cls = '') => { const x = el('button', { className: `btn ${cls}`, type: 'button', textContent: text }); x.setAttribute('aria-label', `${text}: ${b.name}`); x.onclick = () => change({ name: b.name, ...body }, sure); return x; };
  const ends = b.module && b.practice?.rated ? 'A rated game it’s playing goes on to its end, and counts.' : 'A game it’s playing ends.', on = (...w) => EDIT === b.name && w.includes(WHICH), row = (...kids) => el('div', { className: 'row' }, ...kids), h = (t) => el('h3', { textContent: t });
  return [
    ...(b.module ? [] : [h('Key'), b.key ? el('p', { textContent: `Ends in ${b.key.hint}, made ${when(b.key.issued)}` }) : null, b.key ? gamesField(b) : null,
      b.held ? null : row(b.key && b.enabled ? act('Test connection', { do: 'test' }) : null, act(b.key ? 'Replace key' : b.private ? 'Get a key for playtests' : 'Get a key', { do: 'rotate' }, b.key ? `Replace ${b.name}’s key? The old one stops working at once.` : '')), testBox(b)]),
    ...(D.playtest_choice && (!b.private || b.key) ? [h('Playtests'), ...(on('playtests') ? [whoForm(b)] : [el('p', { textContent: b.hidden ? 'Only me, while it’s hidden' : WHO.find(([k]) => k === b.playtests)[1] }), b.held ? null : row(edit(b, 'Edit playtests', 'playtests'))])] : []),
    ...(D.map_sides ? [h('Largest map'), on('largest') ? largestForm(b) : el('p', { textContent: `Up to ${b.largest} tiles a side` }), on('largest') || b.held ? null : row(edit(b, 'Edit largest map', 'largest'))] : []),
    h('Profile'), b.description ? el('p', { className: 'about', textContent: b.description }) : null, D.unwritten ? el('p', { textContent: 'Battle Lab turned off descriptions and pictures for this account.' }) : on('profile') ? profileForm(b) : b.held ? null : row(edit(b, 'Edit profile', 'profile')),
    ...(ownCos(b) ? [h('COs in rated games'), ...(on('cos') ? [cosForm(b)] : [cosText(b), b.held ? null : row(edit(b, 'Edit COs', 'cos'))])] : []),
    h(b.module ? 'Contact' : 'Source and contact'), b.source ? el('p', {}, el('a', { href: b.source, target: '_blank', rel: 'nofollow ugc noopener', title: b.source, textContent: 'Source ↗' })) : null,
    b.contact ? el('p', { textContent: `We can reach you at: ${b.contact} (private)` }) : null,
    b.repo === 'none' ? el('p', { className: 'muted', textContent: 'GitHub shows no public repository at your source link, so your bot has no link to it beside its name. Once there is one, save the link again.' })
      : b.repo === 'waiting' ? el('p', { className: 'muted', textContent: 'GitHub didn’t answer when we checked your source link. We’ll try again, and then your bot gets a link to it beside its name.' }) : null,
    SAVED === b.name && b.source ? el('p', { role: 'status', textContent: b.contact ? 'Saved. We may want to ask you about your bot’s games.' : 'Saved. Tell us how to reach you: we may want to ask you about your bot’s games.' }) : null,
    on('', 'contact') ? detailsForm(b) : row(b.module ? edit(b, 'Edit contact', 'contact') : edit(b, 'Edit details')),
    h('Listing'), el('p', { textContent: b.hidden ? 'Hidden: only you can pick it, and it doesn’t play rated games' : b.private ? 'Private code: it plays rated games only' : b.playtests === 'owner' ? 'Listed' : b.module && !b.module.playing ? 'Anyone can pick it once it passes its checks' : 'Listed: anyone can pick it' }),
    on('name') ? nameForm(b) : null,
    row(act(b.hidden ? 'Unhide' : 'Hide', { do: b.hidden ? 'show' : 'hide' }),
      b.held ? null : act(b.enabled ? 'Turn off' : 'Turn on', { do: b.enabled ? 'off' : 'on' }, b.enabled && b.state === 'up' ? `Turn ${b.name} off? ${ends}` : ''), on('name') || b.held ? null : edit(b, 'Rename', 'name'),
      act('Delete', { do: 'delete' }, b.module ? `Delete ${b.name}? ${ends} Versions that passed their checks stay in the public record. Only you can use the name again.` : `Delete ${b.name}? Its key stops working and a game it’s playing ends. Only you can use the name again.`, 'danger')),
  ].filter(Boolean);
}
function edit(b, text, which = '') {
  const x = el('button', { className: 'btn', type: 'button', textContent: text });
  x.setAttribute('aria-label', `${x.textContent}: ${b.name}`);
  x.onclick = () => { EDIT = b.name; WHICH = which; TRIED = null; draw(); (document.querySelector('form.edit input, form.edit textarea') ?? document.querySelector('form.edit select'))?.focus(); };
  return x;
}
/** What everyone sees of its games. Kept while it's the same, so that a chosen version or an open table stays. */
function resultsTab() {
  const d = BOT.d, key = JSON.stringify(d && { ...d, state: null });
  if (BOT.key !== key) { const x = d ? BOT.results(d) : []; BOT.key = key; BOT.kept = x.length ? x : [el('p', { textContent: 'No games yet.' })]; }
  return BOT.kept;
}
/** To the picker, for a picture that we picked. */
function changeIt(b) {
  const a = el('a', { href: '#settings', textContent: 'Change it' });
  a.onclick = (e) => {
    e.preventDefault();
    if (location.hash !== '#settings') history.pushState(null, '', '#settings');
    go(); EDIT = b.name; WHICH = 'profile'; draw();
    const x = document.querySelector('.pic-field'); x.scrollIntoView({ block: 'start' }); x.querySelector('button').click();
  };
  return a;
}
function drawBot() {
  const b = D.bots?.find((x) => x.name.toLowerCase() === BOT.name.toLowerCase());
  if (!D.user || !b) { ROOT.replaceChildren(HOME, D.user ? el('p', {}, el('a', { href: '/bots', textContent: '← Your bots' })) : el('p', {}, signIn('Sign in with Twitch', '/bots', 'btn go'))); return; }
  document.title = `Battle Lab · ${b.name}`;
  const ranked = [ladderBox(b), practiceBox(b), ...verifyBox(b)].filter(Boolean), tabs = Object.keys(TABS).filter((k) => k !== 'ranked' || ranked.length);
  if (!tabs.includes(TAB)) TAB = 'results';
  const state = stateOf(b), shown = { '#private': 'ranked' };
  const head = BOT.d ? BOT.header(BOT.d) : [el('p', {}, el('a', { href: '/bots', textContent: '← Your bots' })), el('div', { className: 'head' }, pictureBox(b.picture, b.name, 96), el('div', { className: 'top' }, el('h2', { textContent: b.name }), el('span', { className: `state ${state === 'Online' ? 'up' : ''}`, textContent: state })))];
  ROOT.replaceChildren(...head.filter(Boolean), b.picture_drawn ? el('p', { className: 'drawn' }, 'We picked this portrait for you.', ...(D.unwritten || b.held ? [] : [' ', changeIt(b)])) : '', b.renamed ? el('p', { textContent: `Battle Lab renamed it from ${b.renamed.from} on ${when(b.renamed.at)}.` }) : '',
    ...needs(b).filter((n) => (shown[n.hash] ?? n.hash.slice(1)) !== TAB).map((n) => el('p', { className: `need ${n.bad ? 'bad' : ''}` }, el('a', { href: n.hash, textContent: n.text }))), HOME, KEY ? keyBox() : '',
    el('nav', { className: 'bot-tabs', ariaLabel: b.name }, ...tabs.map((k) => { const a = el('a', { href: `#${k}`, textContent: TABS[k] }); if (k === TAB) a.setAttribute('aria-current', 'page'); return a; })),
    el('div', { className: `own ${TAB}` }, ...(TAB === 'versions' ? versionsTab(b) : TAB === 'ranked' ? ranked : TAB === 'settings' ? settingsTab(b) : resultsTab())));
  follow();
}
/** What everyone sees of it, again after a change. */
async function reload(now) {
  const d = await BOT.load(BOT.name);
  if (d !== undefined) { BOT.d = d; if (now || !typing()) draw(); }
}

/** The owner's view of the bot at /bots/NAME, in root. page: {name, d: its public profile or null, load, header, results, versions}, bot.js's. Gives whether it's theirs, or 'out' if nobody is signed in. */
export async function own(root, page) {
  const d = await ask(), b = d.bots?.find((x) => x.name.toLowerCase() === page.name.toLowerCase());
  if (d.error || !d.user) return d.error ? false : 'out';
  if (!b) return false;
  ROOT = root; D = d; BOT = { ...page, name: b.name };
  go();
  addEventListener('hashchange', go);
  setInterval(look, 20000);
  return true;
}

function draw() { if (BOT) drawBot(); else if (NEW) drawNew(); else drawList(); }

const selecting = () => { const s = getSelection(); return !s.isCollapsed && ROOT.contains(s.anchorNode); };
const typing = () => EDIT || selecting() || ROOT.contains(document.activeElement) || ROOT.querySelector('.versions form');
async function look() {   // what changed on the server, while nothing is being typed, shown or changed
  if (NEW || !D?.user || busy || KEY || document.hidden || typing()) return;
  const d = await ask(), was = JSON.stringify(D);
  if (d.error || busy || KEY || typing() || JSON.stringify(d) === was) return;
  D = d;
  if (BOT) reload(); else { await rated(); if (!typing()) draw(); }
}

addEventListener('pagehide', () => { if (KEY) { KEY = null; document.querySelector('.key')?.remove(); } });
addEventListener('pageshow', (e) => { if (e.persisted && ADDED) draw(); });
if (ROOT) {
  ROOT.before(HOME);
  $('intro').hidden = !NEW;
  const [first] = await Promise.all([ask(), NEW ? null : rated()]);
  if (first.error) ERR.textContent = first.error;
  else { D = first; draw(); if (NEW) { addEventListener('hashchange', () => { const d = $(WAYS[wayOf(location.hash)]?.id); if (d) { $('verified').open = d.open = true; d.scrollIntoView({ block: 'start' }); } }); if (new URLSearchParams(location.search).get('signin') === 'failed') ERR.textContent = 'Twitch sign-in didn’t go through. Try again.'; } else setInterval(look, 20000); }
}
