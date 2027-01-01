// Your bots (/bots; server/my_bots.py): the signed-in Twitch account's bots for the bot API, and their keys.
// A new key is in the server's answer once. It is only ever in this page's memory: not in the address, not
// stored, and gone when it's dismissed, another change is made or the page is left.
import { picker, pictureBox } from './bot-picture.js';
import { codeId } from './ladder.js';
import { markdown } from './markdown.js';
import { backText, needsText, noteInput, titleInput, updatesText, updateText, versionLabel, warnText } from './versions.js';

const API = '/playtest/api/my-bots';
const $ = (id) => document.getElementById(id);
const el = (tag, props = {}, ...kids) => { const e = Object.assign(document.createElement(tag), props); e.append(...kids.filter((k) => k != null && k !== '')); return e; };
const when = (t) => new Date(t * 1000).toLocaleDateString([], { year: 'numeric', month: 'short', day: 'numeric' });
const ERR = $('err');   // above the bots, or in the form that was refused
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

async function change(body, sure) {
  if (busy || (sure && !window.confirm(sure))) return false;
  busy = true;
  document.querySelectorAll('#app button').forEach((b) => { b.disabled = true; });
  const d = await ask(body);
  busy = false;
  $('app').before(ERR);
  ERR.textContent = d.error || '';
  if (d.signedOut) D = { ...D, user: null };
  if (!d.error && NEW && body.do === 'add') { NEW = false; history.replaceState(null, '', '/bots'); }
  if (!d.error) { D = d; KEY = d.key ? { name: body.name, key: d.key } : null; delete D.key; EDIT = null; SAVED = body.source ? body.name : null; ERR.textContent = d.notice || ''; if (d.notice) { EDIT = body.name; WHICH = 'version'; TRIED = body.module; } delete D.notice; }
  draw();
  if (KEY) document.querySelector('.key')?.scrollIntoView({ block: 'nearest' });
  return !d.error;
}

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
const playsAs = (b, had) => { const v = b.notes?.find((x) => x.current), t = v ? versionLabel(v) : had; return !t ? 'version not given' : /^v\d/.test(t) ? t : `version ${t}`; };
function noteBox(b) {
  const v = b.notes?.[0];
  if (!v || D.unwritten || b.held) return null;
  return el('div', {}, v.note ? el('div', { className: 'note' }, el('p', { textContent: `What changed in ${versionLabel(v)}:` }), ...markdown(v.note)) : null,
    EDIT === b.name ? null : edit(b, 'Edit version names and notes', 'note'));
}
function noteForm(b) {
  const no = el('button', { className: 'btn', type: 'button', textContent: 'Cancel' });
  no.onclick = () => { EDIT = null; ERR.textContent = ''; draw(); };
  const pick = el('select', { name: 'version' }, ...b.notes.map((v) => el('option', { value: v.version, textContent: versionLabel(v) })));
  const named = (v) => D.max_title && 'name' in v ? el('label', {}, 'Name (optional, public)', titleInput(v.name, D.max_title)) : '', title = el('div', {}, named(b.notes[0]));
  const f = el('form', { className: 'f edit' }, b.notes.length > 1 ? el('label', {}, 'Version', pick) : '', title, noteField(b.notes[0].note ?? ''),
    el('div', { className: 'row' }, el('button', { className: 'btn go', type: 'submit', textContent: 'Save' }), no));
  pick.onchange = () => { const v = b.notes.find((x) => x.version === pick.value); setNote(f, v.note); title.replaceChildren(named(v)); };
  f.onsubmit = async (e) => {
    e.preventDefault();
    const version = pick.value, note = f.elements.note.value, t = f.elements.title?.value;
    if (await change({ do: 'note', name: b.name, version, note, ...(t == null ? {} : { title: t }) })) return;
    const g = document.querySelector('form.edit');
    if (g) { if (g.elements.version) { g.elements.version.value = version; g.elements.version.onchange(); } setNote(g, note); if (g.elements.title) g.elements.title.value = t; g.querySelector('.row').before(ERR); g.elements.note.focus(); }
  };
  return f;
}

function versionForm(b) {
  const no = el('button', { className: 'btn', type: 'button', textContent: 'Cancel' });
  no.onclick = () => { EDIT = null; ERR.textContent = ''; draw(); };
  const f = el('form', { className: 'f edit' }, ...moduleFields(TRIED ?? b.module.last), noteField(TRIED?.note), b.practice?.rated ? before(b.practice) ?? '' : '', el('div', { className: 'row' }, el('button', { className: 'btn go', type: 'submit', textContent: 'Submit version' }), no));
  f.onsubmit = async (e) => {
    e.preventDefault();
    TRIED = { ...moduleOf(f), ...noteOf(f) };
    await change({ do: 'version', name: b.name, module: moduleOf(f), ...noteOf(f) });
    if (EDIT) document.querySelector('form.edit .row')?.before(ERR);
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
    const to = x.value;
    if (await change({ do: 'rename', name: b.name, to })) return;
    const g = document.querySelector('form.edit');
    if (g) { g.elements.bot.value = to; g.querySelector('.row').before(ERR); g.elements.bot.focus(); }
  };
  return f;
}

function editForm(b) {
  if (WHICH === 'name') return nameForm(b);
  if (WHICH === 'profile') return profileForm(b);
  if (WHICH === 'ranked') return rankedForm(b);
  if (WHICH === 'proof') return proofForm(b);
  if (WHICH === 'commit') return commitForm(b);
  if (WHICH === 'note' && b.notes?.length) return noteForm(b);
  if (b.module && WHICH === 'version') return versionForm(b);
  const x = b.module ? null : sourceField(b.source ?? ''), c = contactField(b.contact ?? ''), no = el('button', { className: 'btn', type: 'button', textContent: 'Cancel' });
  no.onclick = () => { EDIT = null; draw(); };
  const f = el('form', { className: 'f edit' }, ...details(x, c), el('div', { className: 'row' }, el('button', { className: 'btn go', type: 'submit', textContent: 'Save' }), no));
  f.onsubmit = async (e) => {
    e.preventDefault();
    const v = { ...(x ? { source: x.value } : {}), contact: c.value };
    if (await change({ do: 'details', name: b.name, ...v })) return;
    const g = document.querySelector('form.edit');
    if (g) { if (x) g.elements.source.value = v.source; g.elements.contact.value = v.contact; g.querySelector('.row').before(ERR); g.elements.contact.focus(); }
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
    if (await change({ do: 'profile', name: b.name, description: x.value, picture: pic.value })) return;
    const g = document.querySelector('form.edit');      // refused: what was written and picked stays
    if (g) { g.replaceWith(f); go.disabled = no.disabled = false; f.querySelectorAll('button').forEach((y) => { y.disabled = false; }); f.querySelector('.row:last-child').before(ERR); x.focus(); }
  };
  return f;
}
const profileLine = (b) => el('p', {}, el('a', { href: `/bots/${encodeURIComponent(b.name)}`, textContent: 'Profile page' }), D.unwritten ? ' · Battle Lab turned off descriptions and pictures for this account.' : '');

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
  if (t.co) out.push(t.co.steps ? `It took part in picking its CO: ${t.co.picked}.` : `It didn’t pick a CO, so it played ${t.co.picked}. That’s allowed.`);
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
  s.onchange = () => change({ do: 'games', name: b.name, games: Number(s.value) });
  return el('label', { className: 'games' }, 'Games at once, all your bots together', s);
}

// The unverified ladder (server/ladder.py): the switch, and how the bot is doing. Not there while the ladder is closed.
function ladderBox(b) {
  const L = D.ladder, l = b.ladder;
  if (!L || !l) return null;
  const x = el('input', { type: 'checkbox', checked: l.on, disabled: b.hidden && !l.on });
  x.onchange = async () => { if (!await change({ do: 'ladder', name: b.name, on: x.checked })) x.checked = !x.checked; };
  const today = [l.rating == null ? `Placement ${l.placement[0]} of ${l.placement[1]}` : `Rating ${l.rating} ±${l.pm}`, ...(l.league ? [l.league] : []), !l.version ? 'version not given' : /^v\d/.test(l.version) ? l.version : `version ${l.version}`, `${l.today} of ${L.per_day} games today`].join(' · ');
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
  return { share: `Your account’s part of the money set aside for these games is used up. ${from}`, closed: 'Battle Lab has paused the bots that run here. Ratings stay as they are.', stopped: 'Battle Lab has paused the League’s games. Ratings stay as they are.', offline: 'Your bot is offline. Its games start once it connects.', day: `It has had its games for today. ${from}`, budget: `The money set aside for these games is used up for now. ${from}`, line: 'Waiting for a free place. Games that people ask for come first.' }[w?.why] ?? '';
}

// Practice games (server/practice.py): the switch, and the rating they give. Not there while they're closed.
function practiceBox(b) {
  const L = D.practice, l = b.practice;
  if (!L || !l) return null;
  const rates = l.rated != null && !l.verified, asks = rates && !l.rated, here = !!b.module, shut = b.hidden && !l.hidden_ok;
  if (here && !rates || b.private || !l.on && (b.ranked?.in || b.ranked?.next || EDIT === b.name && WHICH === 'ranked')) return null;       // sealed, it plays its rated games here
  const turn = (on) => change({ do: 'practice', name: b.name, on, ...(on && rates ? { rated: true } : {}) });
  const x = el('input', { type: 'checkbox', checked: l.on, disabled: shut && !l.on });
  x.onchange = async () => { if (!await turn(x.checked)) x.checked = !x.checked; };
  const r = l.rating, rating = !r ? '' : r.placement ? `${r.placement[0]} of ${r.placement[1]} games until it has a rating` : `Rating ${r.rating} ±${r.pm}${r.provisional ? ', provisional' : ''}${r.league ? `, ${r.league}` : ''}`;
  const today = [`${l.today} of ${L.per_day} games today`, playsAs(b, l.version)].join(' · ');
  const means = `Its results and rating are public. ${here ? 'It counts as verified, because Battle Lab runs it.' : l.proofs ? 'It’s verified by proofs of its turns.' : 'It runs on your computer, so we can’t check who picks its moves, and it isn’t verified.'}`;
  const off = rates ? `Up to ${L.per_day} rated games a day against Battle Lab’s bots${here ? '' : ' while it’s online'}. ${means}` : `Up to ${L.per_day} unranked games a day against Battle Lab’s bots while it’s online. Its results are public.`;
  const get = el('button', { className: 'btn', type: 'button', textContent: 'Get a rating' });
  get.setAttribute('aria-label', `Get a rating: ${b.name}`);
  get.onclick = () => turn(true);
  const c = l.commitment;
  return el('div', { className: 'ladder practice' }, el('label', { className: 'opt' }, x, rates && (l.rated || !l.on) ? 'Rated games' : 'Practice games'),
    rating && !shut ? el('p', {}, el('strong', { textContent: rating })) : null,
    ...(shut ? [] : [needsText(r), backText(r), ...rules(l)].filter(Boolean).map((t) => el('p', { textContent: t }))),
    el('p', { className: 'muted', textContent: shut ? 'List it first: its games and results are public.' : l.on ? today : off }),
    l.on && !shut && whyIdle(l.waits, b.module) ? el('p', { textContent: whyIdle(l.waits, b.module) }) : null,
    asks && !shut && turnsOff(b, '') ? el('p', { textContent: turnsOff(b, l.on ? 'Getting a rating for this one' : 'Turning this on') }) : null,
    l.on && asks && !shut ? el('div', {}, el('p', { className: 'muted', textContent: `Its games can count for a rating. ${means}` }), get) : null,
    l.on || l.games ? el('p', {}, el('a', { href: `/bots/${encodeURIComponent(b.name)}`, textContent: 'Its results' }), ...(l.rated ? [' · ', el('a', { href: '/league', textContent: 'All ratings' })] : [])) : null,
    l.on && rates && c ? el('p', {}, `Committed on ${when(c.at)}: `, codeId(c.value)) : null,
    l.on && rates && !here && !shut && EDIT !== b.name ? edit(b, c ? 'New commitment' : 'Commit to this version', 'commit') : null);
}

// A commitment (server/practice.py): which bot plays, without showing it.
function commitForm(b) {
  const had = b.practice.commitment, c = line('commitment', 'Commitment', '', { maxLength: 80, placeholder: '64 hex digits, or sha256: and 64', required: !had });
  const no = el('button', { className: 'btn', type: 'button', textContent: 'Cancel' });
  no.onclick = () => { EDIT = null; ERR.textContent = ''; draw(); };
  const f = el('form', { className: 'f edit' },
    el('p', {}, 'A commitment fixes which bot is playing without showing its code. Each game keeps the one it began with, and nobody can change that later. With one, you can prove later which bot played.'),
    el('p', {}, 'Paste what ', el('code', { textContent: 'zk-bot new' }), ` or the sealing tool prints. It’s public, and counts as a new version.${had ? ' Leave it empty to play without one.' : ''}`),
    before(b.practice), c, noteField(), el('div', { className: 'row' }, el('button', { className: 'btn go', type: 'submit', textContent: 'Commit' }), no));
  f.onsubmit = async (e) => {
    e.preventDefault();
    const commitment = f.elements.commitment.value, note = noteOf(f);
    if (await change({ do: 'commit', name: b.name, commitment, ...note })) return;
    const g = document.querySelector('form.edit');
    if (g) { setNote(g, note.note); g.elements.commitment.value = commitment; g.querySelector('.row').before(ERR); g.elements.commitment.focus(); }
  };
  return f;
}

const out = (href, text) => el('a', { href, target: '_blank', rel: 'noopener', textContent: text }), code = (text) => el('pre', { textContent: text, tabIndex: 0 });

const KIT = 'https://github.com/collinjackson/libaw-zkbench/blob/main/realturn/kit/README.md';

// Turns of its games that its author has to prove (server/proof_games.py): drawn after a game, or asked for by Battle Lab.
function owedBox(b) {
  if (!b.owed?.length) return null;
  const by = (t) => new Date(t * 1000).toLocaleString([], { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' });
  return el('div', { className: 'way' }, el('p', {}, el('strong', { textContent: 'Turns to prove' })),
    el('ul', {}, ...b.owed.map((t) => el('li', {}, `Turn ${t.turn} of `, el('code', { textContent: t.game }), `, by ${by(t.due)}${t.asked ? ' (Battle Lab asked for it)' : ''}`))),
    el('p', {}, 'Prove them on the computer with the GPU, with your bot’s key in BATTLELAB_KEY. Most light bots take 1 to 5 minutes a turn:', code('./zk-bot prove BOT.wasm')),
    el('p', { className: 'muted', textContent: 'If one is late, your bot loses its Proofs badge, and a game that isn’t rated yet counts as a loss.' }));
}

// Bots that prove their turns (server/proof_signup.py): a commitment, a turn to download and its proof to upload.
function proofBox(b) {
  const x = b.proof, n = x?.next;
  if (b.module || b.private || !x || !(D.proofs || x.in || n)) return null;
  const act = (text, body, sure, cls = '') => { const y = el('button', { className: `btn ${cls}`, type: 'button', textContent: text }); y.setAttribute('aria-label', `${text}: ${b.name}`); y.onclick = () => change({ name: b.name, ...body }, sure); return y; };
  const file = el('input', { type: 'file', name: 'proof' }), on = D.proofs && !b.held && !b.hidden;
  file.onchange = () => file.files[0] && send(b, file.files[0]);
  return el('div', { className: 'way proof' }, el('p', {}, el('strong', { textContent: 'Prove its turns' })),
    x.in ? el('p', {}, 'Entered. Commitment ', codeId(x.in.commitment)) : null,
    (x.in || n) && !D.proof_games ? el('p', { className: 'muted', textContent: 'Rated games for bots with proofs aren’t open yet.' }) : null,
    x.in && D.proof_games ? el('div', {}, el('p', {}, 'Play a rated game from your computer, with its key in BATTLELAB_KEY:'), code('./zk-bot play BOT.wasm'),
      el('p', {}, 'After a win or a draw, 2 of its turns are drawn for you to prove within 24 hours. 3 proven games earn the Proofs badge. ', out(KIT, 'How it works'))) : null,
    n ? el('p', { role: 'status' }, `${n.why ? `${n.why} ` : ''}${n.over ? 'The time for its turn is over.' : `Proof due by ${new Date(n.expires * 1000).toLocaleString([], { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' })}, for commitment `}`, n.over ? '' : codeId(n.commitment)) : null,
    ...(n && !n.over && on ? [el('ol', {},
      el('li', {}, el('a', { href: `/playtest/api/my-bots/turn?name=${encodeURIComponent(b.name)}`, download: 'turn.json', textContent: 'Download the turn' })),
      el('li', {}, 'Play it without a proof first. This also estimates the time a proof takes:', code('./zk-bot try BOT.wasm turn.json')),
      el('li', {}, 'Prove it on the computer with the GPU:', code('./zk-bot prove BOT.wasm turn.json turn.proof')),
      el('li', {}, el('label', {}, 'Upload turn.proof ', file)))] : []),
    !x.in && !n ? el('p', { className: 'muted', textContent: b.hidden ? 'List it first.' : `Your bot stays on your computer, and you prove turns that it played.${D.proof_games ? '' : ' Rated games for bots with proofs aren’t open yet.'}` }) : null,
    el('div', { className: 'row' },
      n && on ? act('Get a new turn', { do: 'prove' }) : null,
      on && EDIT !== b.name ? edit(b, x.in || n ? 'New commitment' : 'Enter with proofs', 'proof') : null,
      x.in || n ? act('Withdraw', { do: 'unprove' }, `Withdraw ${b.name}? Its commitment is removed.`, 'danger') : null));
}

function proofForm(b) {
  const no = el('button', { className: 'btn', type: 'button', textContent: 'Cancel' }), c = line('commitment', 'Commitment', '', { maxLength: 70, placeholder: '64 hex digits' });
  no.onclick = () => { EDIT = null; ERR.textContent = ''; draw(); };
  const f = el('form', { className: 'f edit' },
    el('p', {}, 'Your bot has to be a WebAssembly module in ', out('https://github.com/collinjackson/libaw-arena/blob/main/docs/bot-abi.md', 'the Arena’s format'), '. Any computer can play. To prove a turn you need Linux and an NVIDIA GPU with 24 GB, your own or rented for about $0.85 an hour.'),
    el('p', {}, 'A bot that only scores its legal moves takes 1 to 5 minutes a turn. One that searches deeply takes hours or days.'),
    el('ol', {},
      el('li', {}, 'Download zk-bot for the computer that plays. This one is for Linux; ', out(`${KIT}#1-get-zk-bot`, 'the guide'), ' has the ones for a Mac and for the GPU.', code('curl -fL https://github.com/collinjackson/libaw-zkbench/releases/latest/download/zk-bot-linux -o zk-bot\nchmod +x zk-bot')),
      el('li', {}, 'Make your bot’s commitment:', code('./zk-bot new BOT.wasm')),
      el('li', {}, 'Paste the commitment it prints. Keep the salt and the module to yourself.')),
    c, el('div', { className: 'row' }, el('button', { className: 'btn go', type: 'submit', textContent: 'Get a turn to prove' }), no));
  f.onsubmit = async (e) => {
    e.preventDefault();
    const commitment = f.elements.commitment.value;
    if (await change({ do: 'prove', name: b.name, commitment })) return;
    const g = document.querySelector('form.edit');
    if (g) { g.elements.commitment.value = commitment; g.querySelector('.row').before(ERR); g.elements.commitment.focus(); }
  };
  return f;
}

async function send(b, file) {
  if (busy) return;
  if (file.size > 512 * 1024) { ERR.textContent = 'That file is over 512 KB, and a proof is about 227 KB. Upload the file that zk-bot prove wrote.'; ERR.scrollIntoView({ block: 'nearest' }); return; }
  busy = true;
  ERR.textContent = '';
  document.querySelectorAll('#app button, .proof input').forEach((x) => { x.disabled = true; });
  let d;
  try {
    const r = await fetch(`${API}/proof?name=${encodeURIComponent(b.name)}`, { method: 'POST', cache: 'no-store', credentials: 'same-origin', headers: { 'Content-Type': 'application/octet-stream' }, body: file });
    d = await r.json();
    if (!r.ok) d = { error: d.error || 'That didn’t work. Try again.' };
  } catch { d = { error: 'Battle Lab can’t be reached. Try again.' }; }
  busy = false;
  if (d.error) ERR.textContent = d.error; else D = d;
  draw();
}

// The way into the league (server/signup.py): the two blocks the seal command prints, and how its test went.
const SEAL = 'https://github.com/collinjackson/libaw-arena/blob/main/sealed/README.md#seal-your-bot', HELP = 'https://discord.com/users/225477151032475649';
const STEP = { received: 'received. Its test starts when a machine is free', checking: 'being checked', testing: 'playing its test game. That usually takes about 5 minutes, and over an hour for a slow bot' };
// Why a version's test isn't next, and when it can be.
function waiting(w) {
  const before = w.ahead === 1 ? '1 test is ahead of it' : `${w.ahead} tests are ahead of it`;
  if (w.why === 'line') return `received. ${before}. A test usually takes about 5 minutes, and over an hour for a slow bot`;
  const why = { tests: 'Today’s tests are all taken', owner: 'Your tests for today are used up', share: 'Your account’s part of the money set aside for sealed bots is used up', budget: 'Today’s budget for these tests is used up' }[w.why];
  const from = w.from ? `Its test can start from 00:00 UTC on ${new Date(`${w.from}T00:00:00Z`).toLocaleDateString('en-US', { timeZone: 'UTC', month: 'long', day: 'numeric' })}` : 'Its test starts once we raise the limit';
  return `received. ${why}. ${w.ahead ? `${before}. ` : ''}${from}`;
}
// The two ways to be verified: it runs here, or it proves its turns.
function verifyBox(b) {
  const ways = [owedBox(b), rankedBox(b), proofBox(b)].filter(Boolean);
  return ways.length ? el('div', { className: 'ladder verify' }, el('p', {}, el('strong', { textContent: b.ranked?.in && !b.ranked.blocked ? 'Verified' : 'Get verified' })), ...ways) : null;
}
function rankedBox(b) {
  const r = b.ranked;
  if (b.module || !r || !(D.signup || r.in || r.next || r.blocked)) return null;
  const act = (text, body, sure, cls = '') => { const x = el('button', { className: `btn ${cls}`, type: 'button', textContent: text }); x.setAttribute('aria-label', `${text}: ${b.name}`); x.onclick = () => change({ name: b.name, ...body }, sure); return x; };
  const n = r.next, any = r.in || n;
  const places = (s) => (s?.launch ? el('details', {}, el('summary', { textContent: `Where version ${s.version} is` }), el('p', { textContent: 'The records of its games show this too. It doesn’t let anyone read the bot.' }), ...Object.values(s.launch).map((v) => el('p', { className: 'muted', textContent: v }))) : null);
  return el('div', { className: 'way ranked' }, el('p', {}, el('strong', { textContent: 'Run on our machines' })),
    r.blocked ? el('p', {}, 'Battle Lab took it out of the league. ', el('a', { href: HELP, target: '_blank', rel: 'noopener', textContent: 'Ask on Discord' })) : null,
    r.in && !r.blocked ? el('p', { textContent: `Version ${r.in.version}: ${b.hidden ? 'not playing while the bot is hidden' : r.off ? 'paused' : 'entered'}.` }) : null,
    ...(r.in && !r.blocked ? rules(r) : []).filter(Boolean).map((t) => el('p', { textContent: t })),
    r.in && !r.blocked && !r.off && !b.hidden && whyIdle(r.idle) ? el('p', { textContent: whyIdle(r.idle) }) : null,
    r.page ? el('p', {}, el('a', { href: `/league/${encodeURIComponent(r.id)}`, textContent: 'Its league page' })) : null,
    n && !r.blocked ? el('p', { role: 'status', textContent: n.state === 'failed' ? `Version ${n.version} failed. ${n.reason}` : `Version ${n.version}: ${r.waits ? waiting(r.waits) : STEP[n.state]}.` }) : null,
    !any && r.withdrawn && !r.blocked ? el('p', { textContent: `Version ${r.withdrawn}: withdrawn. Seal a new version to come back.` }) : null,
    places(r.in), places(n),
    r.in && r.off && !r.blocked && turnsOff(b, '') ? el('p', { textContent: turnsOff(b, 'Resuming this one') }) : null,
    !any && !r.blocked && (b.hidden || !r.withdrawn) ? el('p', { className: 'muted', textContent: b.hidden ? 'List it first: its games and rating are public.' : 'Your bot plays on Battle Lab’s machines with no internet. You seal it first, so we can’t read it.' }) : null,
    el('div', { className: 'row' },
      !D.signup || r.blocked || b.held || b.hidden || EDIT === b.name || ['checking', 'testing'].includes(n?.state) ? null : edit(b, any || r.withdrawn ? 'Enter a version' : 'Seal it', 'ranked'),
      r.in && !r.blocked ? act(r.off ? 'Resume' : 'Pause', { do: r.off ? 'resume' : 'pause' }) : null,
      any ? act('Withdraw', { do: 'withdraw' }, `Withdraw ${b.name} from the league? Its results stay public. ${r.in ? 'To come back, it needs a new version.' : ''}`.trim(), 'danger') : null));
}

function rankedForm(b) {
  const id = b.ranked.id, no = el('button', { className: 'btn', type: 'button', textContent: 'Cancel' });
  no.onclick = () => { EDIT = null; ERR.textContent = ''; draw(); };
  const x = el('textarea', { name: 'blocks', required: true, rows: 8, maxLength: 8000, spellcheck: false, autocomplete: 'off', placeholder: '{"name": …, "verified": …}\n{"name": …, "launch": …}' });
  x.setAttribute('autocapitalize', 'none');
  const f = el('form', { className: 'f edit' },
    el('ol', {},
      el('li', {}, 'You need a Google Cloud project of your own with billing on. Sealing costs about 6 cents a month for each version. The public record of every ranked game shows the project’s ID and where your sealed bot is in it, which lets nobody read the bot. Use one whose name you don’t mind sharing.'),
      el('li', {}, 'Open ', out('https://shell.cloud.google.com', 'Google Cloud Shell'), ' and upload your bot’s folder, my-folder here. Then check it, with the command that starts your bot:',
        code(`git clone https://github.com/collinjackson/libaw-arena
libaw-arena/sealed/author check my-folder --start "node bot.js"`)),
      el('li', {}, 'Seal it. PROJECT is your Google Cloud project’s ID:',
        code(`libaw-arena/sealed/author seal ${id} my-folder --start "node bot.js" --project PROJECT --operator ${D.signup.operator}`)),
      el('li', {}, 'Paste the two blocks it prints at the end.')),
    el('label', {}, 'The two blocks', x), noteField(),
    el('p', { className: 'muted' }, `We play one private test game, and a bot that passes is entered. ${D.signup.per_day} tests a day. `, out(SEAL, 'How sealing works'), ' · ', out(HELP, 'Help on Discord'), '. If we seal it for you, we can see its code.'),
    !b.ranked.in && turnsOff(b, '') ? el('p', { textContent: turnsOff(b, 'Passing the test') }) : null,
    before(b.ranked), el('div', { className: 'row' }, el('button', { className: 'btn go', type: 'submit', textContent: 'Enter' }), no));
  f.onsubmit = async (e) => {
    e.preventDefault();
    const blocks = x.value, note = noteOf(f);
    if (await change({ do: 'enter', name: b.name, blocks, ...note })) return;
    const g = document.querySelector('form.edit');      // refused: what was pasted stays
    if (g) { g.elements.blocks.value = blocks; setNote(g, note.note); g.querySelector('.row').before(ERR); g.elements.blocks.focus(); }
  };
  return f;
}

function card(b) {
  const act = (text, body, sure, cls = '') => { const x = el('button', { className: `btn ${cls}`, type: 'button', textContent: text }); x.setAttribute('aria-label', `${text}: ${b.name}`); x.onclick = () => change({ name: b.name, ...body }, sure); return x; };
  const ends = b.module && b.practice?.rated ? 'A rated game it’s playing goes on to its end, and counts.' : 'A game it’s playing ends.';
  return el('div', { className: 'card' },
    el('div', { className: 'top' }, b.picture ? pictureBox(b.picture, b.name) : null, el('h3', { textContent: b.name }), el('span', { className: `state ${stateOf(b) === 'Online' ? 'up' : ''}`, textContent: stateOf(b) })),
    el('p', { className: 'muted', textContent: [b.hidden ? 'Hidden: only you can pick it' : b.private ? 'Private code: it plays rated games only' : b.module && !b.module.playing ? 'Anyone can pick it once it passes its checks' : 'Listed: anyone can pick it', b.key ? `key ending ${b.key.hint}, made ${when(b.key.issued)}` : ''].filter(Boolean).join(' · ') }),
    b.description ? el('p', { className: 'about', textContent: b.description }) : null,
    profileLine(b),
    b.renamed ? el('p', { textContent: `Battle Lab renamed it from ${b.renamed.from} on ${when(b.renamed.at)}.` }) : null,
    ...(b.module ? versions(b.module) : []),
    noteBox(b),
    b.source ? el('p', { className: 'src' }, el('a', { href: b.source, target: '_blank', rel: 'nofollow ugc noopener', title: b.source, textContent: 'Source ↗' })) : null,
    KEY?.name === b.name ? keyBox() : null,
    b.contact ? el('p', { className: 'muted', textContent: `We can reach you at: ${b.contact} (private)` }) : null,
    b.repo === 'none' ? el('p', { className: 'muted', textContent: 'GitHub shows no public repository at your source link, so your bot has no link to it beside its name. Once there is one, save the link again.' })
      : b.repo === 'waiting' ? el('p', { className: 'muted', textContent: 'GitHub didn’t answer when we checked your source link. We’ll try again, and then your bot gets a link to it beside its name.' }) : null,
    SAVED === b.name && b.source ? el('p', { role: 'status', textContent: b.contact ? 'Saved. We may want to ask you about your bot’s games.' : 'Saved. Tell us how to reach you: we may want to ask you about your bot’s games.' }) : null,
    b.module || !b.key ? null : gamesField(b),
    ladderBox(b),
    practiceBox(b),
    verifyBox(b),
    b.module || b.private ? null : testBox(b),
    EDIT === b.name ? editForm(b) : null,
    el('div', { className: 'row' },
      b.held || b.module || !b.key || !b.enabled ? null : act('Test connection', { do: 'test' }),
      b.held || b.module ? null : act(b.private ? 'Get a key for playtests' : 'Replace key', { do: 'rotate' }, b.key ? `Replace ${b.name}’s key? The old one stops working at once.` : ''),
      act(b.hidden ? 'List it' : 'Hide it', { do: b.hidden ? 'show' : 'hide' }),
      b.held ? null : act(b.enabled ? 'Turn off' : 'Turn on', { do: b.enabled ? 'off' : 'on' }, b.enabled && b.state === 'up' ? `Turn ${b.name} off? ${ends}` : ''),
      ...(EDIT === b.name ? [] : b.module ? [b.held ? null : edit(b, 'New version', 'version'), edit(b, 'Edit contact', 'contact')] : [edit(b, 'Edit details')]),
      EDIT === b.name || b.held || D.unwritten ? null : edit(b, 'Edit profile', 'profile'),
      EDIT === b.name || b.held ? null : edit(b, 'Rename', 'name'),
      act('Delete', { do: 'delete' }, b.module ? `Delete ${b.name}? ${ends} Versions that passed their checks stay in the public record. Only you can use the name again.` : `Delete ${b.name}? Its key stops working and a game it’s playing ends. Only you can use the name again.`, 'danger')));
}

function edit(b, text, which = '') {
  const x = el('button', { className: 'btn', type: 'button', textContent: text });
  x.setAttribute('aria-label', `${x.textContent}: ${b.name}`);
  x.onclick = () => { EDIT = b.name; WHICH = which; TRIED = null; draw(); document.querySelector('form.edit input, form.edit textarea')?.focus(); };
  return x;
}

function addForm() {
  if (!D.open) return el('div', { className: 'card' }, el('p', { textContent: 'New bots are closed for now.' }));
  if (D.bots.length >= D.max) return el('p', { className: 'muted', textContent: `You have ${D.max} bots, the most an account can have. Delete one to add another.` });
  const name = nameField();
  const hidden = el('input', { type: 'checkbox', name: 'hidden' });
  const contact = contactField(), go = el('button', { className: 'btn go', type: 'submit' });
  const reach = el('label', {}, 'How can we reach you? Your Discord name or similar (optional)', contact, el('span', { className: 'muted', textContent: 'Only you and the people who run Battle Lab can see this.' }));
  const mine = el('div', {}, el('label', {}, 'Is your bot open source? Link to its code (optional)', sourceField())), here = el('div', {});
  const shown = el('p', { className: 'muted' }), secret = el('label', { className: 'opt' }, hidden, 'Hidden: only you can pick it');
  const where = (value, text, disabled = false) => el('label', { className: 'opt' }, el('input', { type: 'radio', name: 'where', value, disabled, checked: value === 'mine' }), text);
  const f = el('form', { className: 'card f add' }, el('h3', { textContent: 'Add a bot' }),
    shown,
    el('label', {}, 'Name (letters, digits and dashes)', name),
    D.modules ? el('fieldset', {}, el('legend', { textContent: 'Where it runs' }), where('mine', 'On my computer, with an API key'), where('here', 'On Battle Lab: open source, as a WebAssembly module'), D.signup ? where('sealed', 'On Battle Lab: private code, sealed so that we can’t read it') : where('sealed', 'On Battle Lab: private code (coming soon)', true)) : null,
    mine, here, reach,
    secret,
    el('div', { className: 'row' }, go));
  const seals = () => f.elements.where?.value === 'sealed';
  const runs = () => f.elements.where?.value === 'here';
  const rated = () => [el('label', { className: 'opt' }, el('input', { type: 'checkbox', name: 'rated' }), 'Rated games, once it passes its checks'),
    el('p', { className: 'muted', textContent: `Up to ${D.practice.per_day} a day against Battle Lab’s bots. Its results and rating are public. It counts as verified, because Battle Lab runs it. ${turnsOff({}, 'This')}` })];
  const pick = () => { mine.hidden = runs() || seals(); secret.style.display = seals() ? 'none' : ''; shown.textContent = runs() ? `It’s shown with its repository’s owner, as submitted by ${D.user.login}.` : `Its author is shown as ${D.user.login}.`; here.replaceChildren(...(runs() ? [...moduleFields(), ...(D.rated_modules ? rated() : [])] : seals() ? [el('p', { className: 'muted', textContent: 'We run it for rated games, with no internet. You need a Google Cloud project, and the next step shows the commands.' })] : [])); go.textContent = runs() ? 'Submit for checks' : seals() ? 'Add and seal it' : 'Add and get its key'; };
  f.onchange = (e) => { if (e.target.name === 'where') pick(); };
  pick();
  f.onsubmit = async (e) => {
    e.preventDefault();
    const sealed = seals(), v = { name: name.value, hidden: !sealed && hidden.checked, contact: contact.value, ...(sealed ? { private: true } : runs() ? { module: moduleOf(f), ...(f.elements.rated?.checked ? { rated: true } : {}) } : { source: f.elements.source.value }) };
    if (await change({ do: 'add', ...v })) {
      if (sealed && D.bots.some((b) => b.name === v.name && b.ranked)) { KEY = null; EDIT = v.name; WHICH = 'ranked'; draw(); document.querySelector('form.edit textarea')?.closest('.bot, .card')?.scrollIntoView({ block: 'nearest' }); }     // straight to sealing: it needs no key for that
      if (EDIT) document.querySelector('form.edit .row')?.before(ERR); return; }
    const g = document.querySelector('form.add');   // refused: what was typed stays
    if (!g) return;
    if (v.module) { g.elements.where.value = 'here'; g.querySelector('[value=here]').dispatchEvent(new Event('change', { bubbles: true })); for (const k in v.module) if (g.elements[k]) g.elements[k].value = v.module[k]; if (v.rated) g.elements.rated.checked = true; }
    else if (sealed) { g.elements.where.value = 'sealed'; g.querySelector('[value=sealed]').dispatchEvent(new Event('change', { bubbles: true })); }
    else g.elements.source.value = v.source;
    g.querySelector('.row').before(ERR); g.elements.bot.value = v.name; g.elements.hidden.checked = v.hidden; g.elements.contact.value = v.contact; g.elements.bot.focus();
  };
  return f;
}

function account() {
  const out = el('button', { className: 'acct-out', type: 'button', textContent: 'Sign out' });
  out.onclick = async () => { await fetch('/auth/logout', { method: 'POST', credentials: 'same-origin' }); location.reload(); };
  return el('p', { className: 'acct' }, 'Signed in as ', el('strong', { textContent: D.user.login }), out);
}

let CARDS = new Map();   // by name: the card on the page
let NEW = location.pathname === '/bots/new';   // the add form alone, until a bot is added
function draw() {
  CARDS = new Map(D.user && !NEW ? D.bots.map((b) => [b.name, card(b)]) : []);
  $('app').replaceChildren(...(D.user ? [account(), ...CARDS.values(), addForm(), ...(NEW && D.bots.length ? [el('p', {}, el('a', { href: '/bots', textContent: 'Your bots' }))] : [])]
    : [el('p', {}, el('a', { className: 'btn go', href: `/auth/twitch/start?back=${NEW ? '%2Fbots%2Fnew' : '%2Fbots'}`, textContent: 'Sign in with Twitch' }))]));
  if (D.rated_modules) $('here-plays').textContent = 'Once it passes its checks, it can play rated games, and it counts as verified.';
  follow();
}

/** A new answer that nobody asked for: only the cards of bots that changed are replaced, so that a click or an open detail elsewhere isn't lost. */
function refresh(d) {
  const was = D, rest = (x) => JSON.stringify({ ...x, bots: x.bots?.map((b) => b.name) });
  D = d;
  if (!d.user || rest(was) !== rest(d)) { draw(); return; }
  d.bots.forEach((b, i) => {
    if (JSON.stringify(b) === JSON.stringify(was.bots[i])) return;
    const now = card(b);
    CARDS.get(b.name)?.replaceWith(now);
    CARDS.set(b.name, now);
  });
  follow();
}

const selecting = () => { const s = getSelection(); return !s.isCollapsed && $('app').contains(s.anchorNode); };
const typing = () => EDIT || selecting() || document.activeElement?.closest('#app') || [...document.querySelectorAll('form.add input[type=text]')].some((x) => x.value);
async function look() {   // online or offline, while nothing is being typed, shown or changed
  if (!D?.user || busy || KEY || document.hidden || typing()) return;
  const d = await ask();
  if (!d.error && !busy && !KEY && !typing()) refresh(d);
}

addEventListener('pagehide', () => { if (KEY) { KEY = null; draw(); } });
if (new URLSearchParams(location.search).get('signin') === 'failed') ERR.textContent = 'Twitch sign-in didn’t go through. Try again.';
const first = await ask();
if (first.error) ERR.textContent = first.error;
else { D = first; draw(); setInterval(look, 20000); }
