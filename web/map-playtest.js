import { choiceOf, listFor, offered, openSides, TIERS, TIERS_PAGE, tierOf } from './co-choice.js';
import { portrait } from './co-portrait.js';
import * as local from './local-playtest.js';
import { baseOf, botName, CW, CW_LABEL, formatNote, formatOf, formatsFor, lineupName, sidesAndBots, startTeams, styleOf } from './playtest-format.js';
// The map playtest page (/maps/playtest; server/playtest.py). Without ?id: the request form (Twitch
// sign-in needed to play on our servers; the open bots also play in the browser, docs/local-playtest.md,
// and ?local=ID shows such a set). With ?id=ID: that playtest, queued, running or finished, with its report. The API
// is on this site's own address (/playtest/api/..., passed to the relay), so the sign-in cookie is ours.
// "Read this first": dismissible, remembered on this device.
const CAVEAT_KEY = 'playtest-caveat-dismissed';
function caveatBox(box) {
  if (!box) return box;
  if (localStorage.getItem(CAVEAT_KEY)) { box.hidden = true; return box; }
  if (!box.querySelector('.x')) {
    const x = document.createElement('button');
    x.type = 'button'; x.className = 'x'; x.textContent = '×'; x.setAttribute('aria-label', 'Dismiss');
    x.onclick = () => { localStorage.setItem(CAVEAT_KEY, '1'); document.querySelectorAll('.caveat').forEach((c) => { c.hidden = true; }); };
    box.append(x);
  }
  return box;
}

const $ = (id) => document.getElementById(id);
const el = (tag, props = {}, ...kids) => { const e = Object.assign(document.createElement(tag), props); e.append(...kids.filter((k) => k != null && k !== '')); return e; };
const q = new URLSearchParams(location.search);
const API = '/playtest/api';
const NS = 'http://www.w3.org/2000/svg';
const svg = (tag, attrs = {}) => { const e = document.createElementNS(NS, tag); for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v); return e; };
const num = (n) => Math.round(n).toLocaleString();
const pct = (x) => `${Math.round(x * 100)}%`;
const when = (t) => (t ? new Date(t * 1000).toLocaleString([], { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' }) : '');

async function getJSON(url, opts) {
  const r = await fetch(url, { cache: 'no-store', credentials: 'same-origin', ...opts });
  let d = null; try { d = await r.json(); } catch {}
  return { ok: r.ok, status: r.status, d: d ?? {} };
}

// ---------- the request form ----------
const byName = (a, b) => a.localeCompare(b, 'en', { sensitivity: 'base' });
async function requestPage() {
  $('request').hidden = false;
  enterKey();
  const { d: me } = await getJSON(`${API}/me`);
  document.querySelector('.caveat-text').textContent = me.caveat || "Bots don't play like humans: treat this as a first look at balance, not a verdict.";
  caveatBox(document.querySelector('.caveat'));
  COS = [...(me.cos ?? ['Andy'])].sort(byName);
  formatChoice();
  const back = encodeURIComponent('/maps/playtest');
  const fs = $('fs'), who = $('who'), note = $('formnote');
  if (q.get('signin') === 'failed') $('formerr').textContent = 'Twitch sign-in didn’t go through. Try again.';
  LOCAL = local.canPlay() ? local.localBots(me) : [];
  if (!me.signin_ready) {
    fs.disabled = !LOCAL.length; SERVERS.why = 'Requests open soon.';
    who.textContent = '';
  } else if (!me.user) {
    fs.disabled = !LOCAL.length; SERVERS.signin = `/auth/twitch/start?back=${back}`;
    who.replaceChildren(el('a', { className: 'btn', href: SERVERS.signin, textContent: 'Sign in with Twitch' }), ...(LOCAL.length ? [' for more bots and our servers'] : []));
  } else {
    // The account sits in the header, beside sound and settings: the name, and a small Sign out.
    const out = el('button', { className: 'acct-out', type: 'button', textContent: 'Sign out' });
    out.onclick = async () => { await fetch('/auth/logout', { method: 'POST', credentials: 'same-origin' }); location.reload(); };
    await import('./page-sound.js').catch(() => {});   // it fills the header's controls only while they're empty
    document.querySelector('header .controls')?.prepend(el('span', { className: 'acct', title: `Signed in with Twitch as ${me.user.login}` }, el('span', { className: 'acct-name', textContent: me.user.login }),
      ...(me.credits ? [el('span', { className: 'acct-credits', title: 'Playtest credits: 1 a game above 8 in a run, or the bot\'s own price', textContent: `${num(me.credits)} credits` })] : []), out));
    who.replaceChildren();
    who.hidden = true;
    $('left').textContent = `${me.left_today} of ${me.daily} left today · queue ${me.waiting}/${me.cap}${me.credits ? ` · ${me.credits} credits` : ''}`;
    if (!me.left_today) { fs.disabled = !LOCAL.length; SERVERS.why = 'No playtests left today. More at 00:00 UTC.'; }
  }
  if (fs.disabled && SERVERS.why) { note.hidden = false; note.textContent = SERVERS.why; }
  HOUSE = me.bots?.length ? me.bots : HOUSE_FALLBACK;
  SERVERS.bots = new Set(HOUSE.map((b) => b.id));
  const mix = local.mixOf(LOCAL);
  if (mix) LOCAL = [...LOCAL, mix];
  HOUSE = [...HOUSE, ...LOCAL.filter((b) => !SERVERS.bots.has(b.id))];   // ours may not be playing one right now
  const registered = getJSON(`${API}/bots`).then(({ ok, d }) => {
    OUTSIDE = (ok ? d.bots || [] : []).filter((b) => !b.hidden || b.up !== false);      // a hidden bot, which only its owner sees, is offered while it can play
    if (LOCAL.length) for (const b of local.submitted(OUTSIDE)) { LOCAL.push(b); if (b.up) SERVERS.bots.add(b.id); }
  });
  registered.then(() => lists(!!(me.signin_ready && me.user)));   // the lists name bots as the form does
  units(me);
  const seeds = seedRows();
  const mine = /^local:([0-9a-f]{10})$/.exec(q.get('rerun') ?? '')?.[1];
  const src = mine ? local.load(mine).then((r) => ({ ok: !!r, d: r ? local.shown(r) : {} }), () => ({ ok: false, d: {} })) : q.get('rerun') ? getJSON(`${API}/p/${encodeURIComponent(q.get('rerun'))}.json`) : null;
  await registered;
  bots(me);
  bigGames(me);
  eta(me);
  if (src) { const { ok, d } = await src; if (ok && d.local) RERUN_OF = d.map; if (ok && d.slots) prefill(d, seeds); else $('formerr').textContent = 'Couldn’t load that playtest to rerun.'; }
  // Only the button starts a playtest: it isn't a submit button, so Enter in a field sends nothing (enterKey).
  $('go').onclick = async () => {
    if (PLACE === 'servers' && SERVERS.signin) { location.href = SERVERS.signin; return; }
    if (!$('form').reportValidity()) return;
    if (PLACE === 'here') { await startHere(me, seeds); return; }
    const f = new FormData($('form'));
    const picked = seeds.get(), sides = sidesAndBots(FORMAT, ROWS.slice(0, ARMIES).map((r) => r.team), pickedBots());
    $('formerr').textContent = ''; $('go').disabled = true; $('go').textContent = 'Checking the map…';
    const { ok, d } = await getJSON(`${API}/new`, { method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ map: f.get('map'), cos: ROWS.slice(0, ARMIES).map((r) => r.co.value), ...(sides.teams ? { teams: sides.teams } : {}), games: Number(f.get('games')), visibility: f.get('visibility') || 'public',
        funds: Number(f.get('funds')), fog: f.get('fog') === 'on', banned: f.getAll('ban'), bots: sides.bots,
        ...(picked ? { seeds: picked } : {}),
        ...(q.get('rerun') && !mine ? { rerun_of: q.get('rerun'), map_version: document.querySelector('input[name=map_version]:checked')?.value ?? 'original' } : {}),
        ...($('labs').hidden ? {} : { lab_units: f.getAll('lab') }) }) });
    if (ok && d.id) { location.href = `/maps/playtest?id=${d.id}&new=1`; return; }
    $('formerr').textContent = d.error || 'Something went wrong. Try again.';
    canGo(); $('go').textContent = 'Start playtest';
  };
}

// ---------- where the games are played ----------
// The open bots are WebAssembly, so the browser can play them itself: free, with no account (docs/local-playtest.md).
let LOCAL = [];   // GET /playtest/api/me "local_bots" that this browser can play
const SERVERS = { bots: new Set(), signin: null, why: '', map: '' };   // signin: where to sign in first; why, map: why ours can't play now, or this map
let PLACE = 'servers', WANT_PLACE = 'here', HERE_MAP = null, RERUN_OF = null;   // HERE_MAP: the map lookup's facts with the map itself
/** Why ours can't play what's picked, or ''. Signing in isn't a reason: Start asks for it. */
const serversCant = () => SERVERS.why || SERVERS.map || (pickedBots().some((id) => !SERVERS.bots.has(id) && LOCAL.some((b) => b.id === id)) ? 'Our servers aren’t playing this bot right now.' : '');
function drawPlace(me) {
  const here = pickedBots().every((id) => LOCAL.some((b) => b.id === id)), cant = serversCant();
  PLACE = here && (WANT_PLACE === 'here' || cant) ? 'here' : 'servers';
  $('place').hidden = !here;
  for (const i of document.querySelectorAll('input[name=place]')) { i.checked = i.value === PLACE; i.disabled = i.value === 'servers' && !!cant; }
  const at = PLACE === 'here', note = !here ? (cant || (SERVERS.signin && LOCAL.length ? 'Needs a sign-in. Counterpoint, Commander Wars Normal, Greedy and JakeMan play in this browser without one.' : ''))
    : at ? 'Needs no account and uses none of your allowance. Keep the page open while it plays. Only you can see the report, in this browser.' : '';
  $('place-note').textContent = note; $('place-note').hidden = !note;
  $('vis').hidden = at; $('left').hidden = at;
  $('seed-rows').classList.toggle('luck-only', at);
  // Only when it differs: a click on Start leaves the map field, which draws this again, and Safari drops a click whose text is replaced under it.
  const text = !at && SERVERS.signin ? 'Sign in with Twitch' : 'Start playtest';
  if ($('go').textContent !== text) $('go').textContent = text;
  canGo('place', !at && cant);
}
async function startHere(me, seeds) {
  const f = new FormData($('form')), go = $('go'), err = (t) => { $('formerr').textContent = t; go.textContent = 'Start playtest'; canGo(); };
  $('formerr').textContent = ''; go.disabled = true; go.textContent = 'Checking the map…';
  await lookUpMap();
  const map = HERE_MAP;
  if (!map) return err($('map-facts').textContent || 'Couldn’t look up this map. Try again.');
  if (BLOCKED.map || BLOCKED.bots) return err('');
  const sides = sidesAndBots(FORMAT, ROWS.slice(0, ARMIES).map((r) => r.team), pickedBots());
  try {
    const rec = await local.create({ map, cos: ROWS.slice(0, ARMIES).map((r) => r.co.value), teams: sides.teams ?? null, lineup: sides.bots.map((id) => LOCAL.find((b) => b.id === id)), games: Number(f.get('games')),
      rules: { funds: Number(f.get('funds')), fog: f.get('fog') === 'on', banned: f.getAll('ban'), lab_units: $('labs').hidden ? [] : f.getAll('lab') }, seeds: seeds.get()?.map((s) => s[0]), caveat: me.caveat });
    sessionStorage.setItem(PLAYING, rec.id);
    location.href = `/maps/playtest?local=${rec.id}`;
  } catch { err('This browser isn’t letting Battle Lab keep anything (a private window, or its storage is full), so the games can’t be played here.'); }
}
const PLAYING = 'battle-lab-playtest-here';   // the set this tab plays: a reload goes on with it

// Enter in a field (a phone keyboard's Done too) never starts a playtest. In a field you type in it closes the
// keyboard, and in the map's it looks the map up at once.
const KEEP_MAP = 'battle-lab-playtest-map';   // the map that was being asked for when its visitor went to sign in
let lookUpMap = () => {};   // set by units()
function enterKey() {
  const form = $('form');
  form.addEventListener('submit', (e) => e.preventDefault());
  form.addEventListener('keydown', (e) => {
    if (e.key !== 'Enter' || e.isComposing || e.target.tagName !== 'INPUT') return;
    e.preventDefault();
    if (e.target === mapField()) lookUpMap();
    if (['text', 'number'].includes(e.target.type)) e.target.blur();
  });
}

// ---------- the format and the players ----------
// The map decides how many players there are, so also which formats can be picked. In 1v1 each player's
// row has its bot; a team shares one, on its heading; a free-for-all has one for every player.
let KEEP_SPLIT = false;   // a rerun's own sides stay when its map is looked up
let COS = ['Andy'], SPLIT = null;   // SPLIT: the map's sides last filled in
let MAP_ARMIES = null;   // the map's armies in turn order ({code, country}), once looked up
let ARMIES = 2, FORMAT = '1v1', WANTED = null;   // WANTED: the format someone picked, kept for a map that can play it
const TEAM_MAP = { id: 182230, name: 'Golden Eye 4p' };   // offered when a format needs a map
const ROWS = [];   // a row a player, kept (its CO and team with it) when the map changes
const ffa = () => FORMAT === 'ffa';
const mapField = () => document.querySelector('input[name=map]');
function addRow() {
  const k = ROWS.length + 1;
  const label = el('span', { className: 'p-label' });
  const img = el('img', { className: 'co-face', alt: '', width: 48, height: 48 });
  const co = el('select', { name: `co${k}` }, ...COS.map((c) => el('option', { value: c, textContent: c, selected: c === 'Andy' })));
  // The CO's portrait beside its dropdown (AWBW's art, loaded at view time).
  const face = () => { const c = co.value; img.title = c; portrait(c).then((src) => { if (co.value !== c) return; if (src) img.src = src; else img.removeAttribute('src'); }); };
  co.addEventListener('change', face); face();
  const move = el('button', { type: 'button', className: 'btn move' });
  const row = { box: el('div', { className: 'player' }), label, img, co, face, move, team: k % 2 ? '1' : '2' };
  move.onclick = () => { row.team = row.team === '1' ? '2' : '1'; playersChanged(); move.focus(); };
  ROWS.push(row);
}
// "Bot's choice", under the COs of a 1v1 with a bot that connects over the bot API, and what each one picked offers.
function coChoices(tiers, labelOf) {
  const ids = pickedBots(), bots = ids.map((id) => OUTSIDE.find((b) => b.name === id)), api = bots.filter((b) => b?.picks_co);
  const rows = ROWS.slice(0, ARMIES), rules = { funds: Number(field('funds')?.value || 1000), fog: !!document.querySelector('[name=fog]')?.checked };
  const can = tiers && FORMAT === '1v1' ? api.length : 0;
  const limitsOf = (bs) => bs.map((b) => b?.rules?.cos).filter(Boolean);
  const open = openSides(can, rows.map((r) => r.co.value));
  rows.forEach((r, i) => {
    const g = r.co.querySelector('optgroup');
    if (!open[i]) {
      if (tierOf(r.co.value) !== null) { r.co.value = 'Andy'; r.face(); }
      g?.remove();
      return;
    }
    if (!g) r.co.prepend(el('optgroup', { label: 'Bot’s choice' }, ...TIERS.map((n) => el('option', { value: choiceOf(n), textContent: `Bot’s choice: Tier ${n}` }))));
  });
  rows.forEach((r) => r.box.classList.toggle('picks', !!can && tierOf(r.co.value) !== null));     // no portrait: on a phone its place goes to the menu
  // With one such bot, ours plays its pick in the other game, so the COs are those both play.
  $('co-choice').replaceChildren(...rows.flatMap((r, i) => {
    const tier = can ? tierOf(r.co.value) : null;
    if (tier === null) return [];
    const list = offered(tiers, tier, rules, limitsOf(can === 2 ? [bots[0]] : bots));
    return [el('div', { className: 'choice' }, el('b', { textContent: `Player ${i + 1} picks from` }),
      ...list.map((x) => el('div', { className: 'tier' }, el('span', { className: 'tn', textContent: `Tier ${x.tier}` }), el('span', { textContent: x.cos.join(', ') }))),
      ...(list.length ? [] : [el('div', { textContent: 'No CO that the bot plays. Pick a stronger tier.' })]))];
  }), ...(rows.some((r) => can && tierOf(r.co.value) !== null) ? [el('a', { href: TIERS_PAGE, target: '_blank', rel: 'noopener', textContent: `AWBW’s ${listFor(tiers, rules)} tier list ↗` })] : []));
  if (!rows.some((r) => can && tierOf(r.co.value) !== null) || ids[0] === ids[1]) return;
  const mine = bots.findIndex((b) => b?.picks_co);
  $('swap-note').textContent = can === 2 ? 'The bots swap sides in even games.'
    : `The bots swap sides every other game, and ${labelOf(ids[1 - mine])} then plays the CO ${labelOf(ids[mine])} picked. So only one side can be Bot’s choice.`;
}
// A bot's selects, in the place the format has for them. name: whose bot it is, for a screen reader.
let BOT_SELS = null;   // kept: a select is out of the page while its row is redrawn
// What the picked bot is and where to find it, behind an ⓘ beside its select. Filled by bots().
const BOT_INFO = [0, 1].map(() => {
  const d = el('details', { className: 'bot-info', hidden: true }, el('summary', { title: 'About this bot' }, '\u24d8'), el('div', { className: 'bot-about' }));
  d.firstChild.setAttribute('aria-label', 'About this bot');
  return d;
});
document.addEventListener('click', (e) => BOT_INFO.forEach((d) => { if (!d.contains(e.target)) d.open = false; }));
document.addEventListener('keydown', (e) => { if (e.key === 'Escape') BOT_INFO.forEach((d) => { if (d.open) { d.open = false; d.firstChild.focus(); } }); });
function botCell(i, name) {
  BOT_SELS ??= ['', '2'].map((x) => [field(`bot${x}`), field(`botstyle${x}`), BOT_INFO[+!!x]]);
  const [bot, style, info] = BOT_SELS[i];
  bot.setAttribute('aria-label', `${name} bot`); style.setAttribute('aria-label', `${name} bot style`);
  return [el('div', { className: 'bot-pick' }, bot, info), style];
}
function drawPlayers() {
  const rows = ROWS.slice(0, ARMIES);
  rows.forEach((r, i) => {
    // No country in a 1v1: the games are seat-swapped pairs, so a bot beside one would be true of half of them.
    const country = FORMAT === '1v1' ? null : MAP_ARMIES?.[i]?.country, who = country ? `Player ${i + 1} (${country})` : `Player ${i + 1}`;
    r.label.replaceChildren(...(country ? [seatBadge({ map: { armies: MAP_ARMIES } }, i), country] : [`Player ${i + 1}`]));
    r.label.title = `Player ${i + 1}`;
    r.co.setAttribute('aria-label', `${who} CO`);
    const to = `Move to Team ${r.team === '1' ? 2 : 1}`;
    r.move.textContent = to; r.move.setAttribute('aria-label', `${to}: ${who}`);
    r.box.replaceChildren(r.label, r.img, r.co, ...(FORMAT === 'teams' ? [r.move] : FORMAT === '1v1' ? botCell(i, who) : []));
  });
  const spare = $('spare-bots');   // the second bot's selects wait here in a free-for-all
  if (ffa()) spare.append(...botCell(1, 'Second'));
  const group = (name, i, members, title = name) => {
    const g = el('div', { className: 'side' }, el('div', { className: 'side-head' }, el('span', { className: 'side-name', textContent: title }), ...botCell(i, name)), ...members.map((r) => r.box));
    g.setAttribute('role', 'group'); g.setAttribute('aria-label', name);
    return g;
  };
  $('players').replaceChildren(...(FORMAT === '1v1' ? rows.map((r) => r.box)
    : ffa() ? [group('Every player', 0, rows)]
      : ['1', '2'].map((t, i) => group(`Team ${t}`, i, rows.filter((r) => r.team === t)))));
}
const playersChanged = () => { drawPlayers(); document.dispatchEvent(new Event('playtest-map')); };
// Fit the form to the map (its armies; null: none yet) and the format picked. teams: the sides to start from.
function setPlayers(armies, teams) {
  const n = armies?.length ?? null;
  MAP_ARMIES = armies;
  FORMAT = formatOf(n, WANTED);
  ARMIES = n ?? (FORMAT === '1v1' ? 2 : Math.max(4, ARMIES));
  while (ROWS.length < ARMIES) addRow();
  const key = JSON.stringify([n, teams]);
  if (n > 2 && SPLIT !== key) {
    SPLIT = key;
    startTeams(n, teams).forEach((t, i) => { ROWS[i].team = t; });
  }
  const can = formatsFor(n);
  document.querySelectorAll('input[name=format]').forEach((i) => { i.checked = i.value === FORMAT; i.disabled = !can.includes(i.value); });
  drawPlayers();
  drawFormatNote();
}
function drawFormatNote() {
  const box = $('format-note'), n = MAP_ARMIES?.length ?? null, ask = n == null && FORMAT !== '1v1' && !mapField().value.trim();
  const use = el('button', { type: 'button', className: 'btn', textContent: `Use ${TEAM_MAP.name}` });
  use.onclick = () => { mapField().value = String(TEAM_MAP.id); mapField().dispatchEvent(new Event('input', { bubbles: true })); mapField().focus(); };
  box.replaceChildren(...(ask ? [el('span', { textContent: FORMAT === 'teams' ? 'Needs a map with 3 or more players (4 for 2v2).' : 'Needs a map with 3 or more players.' }), use] : [formatNote(n)]));
  box.hidden = !ask && n == null;
}
function formatChoice() {
  setPlayers(null);
  document.querySelectorAll('input[name=format]').forEach((i) => i.addEventListener('change', () => { WANTED = i.value; setPlayers(MAP_ARMIES, SPLIT && JSON.parse(SPLIT)[1]); }));
  mapField().addEventListener('input', drawFormatNote);
}

// Start is off while the map or a picked bot can't be played (each says why).
const BLOCKED = { map: false, bots: false, place: false };
const canGo = (part, bad) => { if (part) BLOCKED[part] = !!bad; $('go').disabled = BLOCKED.map || BLOCKED.bots || BLOCKED.place; };

// Seeds: a Luck and a Bot field for each game, as many rows as the Games select (rows past it keep
// their values, hidden). get(): one [luck, bot] per game, a blank one filled at random (the server
// takes per-game pairs only as whole numbers), or null when all are blank (the server picks).
const SEED_MAX = 2 ** 31;
function seedRows() {
  const box = $('seed-rows'), sel = document.querySelector('select[name=games]'), rows = [], MOST = 100;
  let rest = [];   // a rerun's seeds past the last row
  const field = (n, k) => { const i = el('input', { type: 'number', min: 0, max: SEED_MAX - 1, step: 1, inputMode: 'numeric', enterKeyHint: 'done', placeholder: 'random' }); i.setAttribute('aria-label', `Game ${n + 1} ${k} seed`); return i; };
  const sync = () => {
    const games = Number(sel.value) || 0, n = Math.min(games, MOST);
    while (rows.length < n) { const i = rows.length; const r = [el('span', { className: 'gn', textContent: `Game ${i + 1}` }), field(i, 'luck'), field(i, 'bot')]; r[2].classList.add('bot-seed'); rows.push(r); box.append(...r); }
    rows.forEach((r, i) => r.forEach((e) => { e.hidden = i >= n; e.disabled = i >= n; }));
    const set = rows.slice(0, n).filter((r) => r[1].value !== '' || r[2].value !== '').length + Math.min(rest.length, games - n);
    $('seeds-sum').textContent = set ? `· ${num(set)} of ${num(games)} games set` : games > n ? `· the first ${MOST} games` : '';
  };
  sel.addEventListener('change', sync);
  box.addEventListener('input', sync);
  sync();
  const rand = () => crypto.getRandomValues(new Uint32Array(1))[0] % SEED_MAX;
  return {
    get() {
      const games = Number(sel.value) || 0, live = rows.slice(0, games).map((r) => [r[1].value, r[2].value].map((v) => (v.trim() === '' ? null : Number(v))));
      for (let i = rows.length; i < games; i++) live.push(rest[i - rows.length] ?? [null, null]);
      return live.some((p) => p.some((x) => x !== null)) ? live.map((p) => p.map((x) => x ?? rand())) : null;
    },
    set(pairs) { rest = pairs.slice(MOST).map((p) => p ?? [null, null]); sync(); pairs.forEach((p, i) => { if (rows[i] && p) { rows[i][1].value = p[0] ?? ''; rows[i][2].value = p[1] ?? ''; } }); sync(); },
  };
}

// /maps/playtest?rerun=ID: the form filled in from that playtest (map, COs, bots, games, funds, units,
// visibility, each game's seeds), to edit and start as usual.
function prefill(p, seeds) {
  const set = (name, v) => {
    const s = document.querySelector(`select[name=${name}]`);
    if (!s || v == null) return;
    if (name === 'funds' && ![...s.options].some((o) => o.value === String(v))) s.append(el('option', { value: v, textContent: num(v) }));
    s.value = String(v); s.dispatchEvent(new Event('change', { bubbles: true }));
  };
  const mapIn = document.querySelector('input[name=map]');
  if (p.map?.id) { mapIn.value = String(p.map.id); mapIn.dispatchEvent(new Event('input')); }
  if (p.map?.armies?.length >= 2) {
    const n = p.teams?.length ?? 0;
    if (n > 2) WANTED = new Set(p.teams).size > 2 ? 'ffa' : 'teams';
    setPlayers(p.map.armies, p.teams);
    KEEP_SPLIT = n > 2;
  }
  const ids = (p.lineup ?? []).map((b) => (b.kind === 'outside' ? b.name : b.id));
  if (ids.length === 2) pickBots(ids);   // before the COs: they decide whether a side can be Bot's choice
  (p.cos ?? []).forEach((c, i) => set(`co${i + 1}`, c));
  const games = document.querySelector('select[name=games]');
  if ([...games.options].some((o) => o.value === String(p.games) && !o.disabled)) set('games', p.games);
  set('funds', p.rules?.funds);
  const banned = p.rules?.banned, lab = p.rules?.lab_units ?? [];
  if (banned) document.querySelectorAll('input[name=ban]').forEach((i) => { i.checked = banned.includes(i.value); });
  document.querySelectorAll('input[name=lab]').forEach((i) => { i.checked = lab.includes(i.value); });
  $('bans').dispatchEvent(new Event('change', { bubbles: true }));
  const vis = document.querySelector(`input[name=visibility][value=${p.visibility || 'public'}]`);
  if (vis) vis.checked = true;
  seeds.set([...p.slots].sort((a, b) => a.n - b.n).map((s) => (s.seeds ? [s.seeds.luck, s.seeds.bot] : null)));
  $('seeds').open = true;
}

// The expected duration once the set starts: the relay's lanes play games side by side, each about
// game_minutes (me.game_minutes, me.lanes). "about 45 min", "about 1 h 20 min".
const dur = (m) => (m < 60 ? `${m} min` : `${Math.floor(m / 60)} h${m % 60 ? ` ${m % 60} min` : ''}`);
const roundMin = (m) => (m < 10 ? Math.max(1, Math.ceil(m)) : Math.ceil(m / 5) * 5);
// A bot's minutes for a game of the map entered: team_minutes is a 4-player, 400-tile game's; the time
// grows with the armies and, a little less, with the tiles.
const teamMinutes = (h) => h.team_minutes * (ARMIES / 4) * Math.max(0.5, (MAP_SIZE[0] * MAP_SIZE[1]) / 400);
function eta(me) {
  const sel = document.querySelector('select[name=games]');
  const show = () => {
    if (PLACE === 'here') {
      const s = HERE_MAP && hereSeconds(Number(sel.value));
      $('eta').textContent = s ? `About ${s < 50 ? `${Math.max(10, Math.ceil(s / 10) * 10)} seconds` : dur(roundMin(s / 60))} for ${num(sel.value)} games on a laptop, longer on a phone.${s > 300 && sel.value <= 100 && !serversCant() ? ' Our servers play on without this page open.' : ''}` : '';
      return;
    }
    const h = pace();
    const mirror = new Set(pickedBots()).size === 1;
    const vm = Math.max(0, ...pickedBots().map((id) => HOUSE.find((b) => b.id === id)?.vm_minutes ?? 0)) * (mirror && h?.lanes > 2 ? 0 : 1);
    const n = Number(sel.value), per = h?.game_minutes ?? me.game_minutes ?? 20, lanes = h?.lanes ?? me.lanes ?? 2;
    // The balance, once a big run is picked (the option itself says what it costs).
    const free = price(me).free;
    const credits = me.credits && n > free ? `; ${num(me.credits)} credits in your balance` : '';
    const wait = n > free && me.budget && !me.budget.open ? `; this month's compute is used up, so it starts ${new Date(me.budget.resets * 1000).toLocaleDateString([], { month: 'short', day: 'numeric' })}` : '';
    // Only for big runs: the balance, and a wait when the month's compute is used up.
    const text = [credits || wait ? `${(credits + wait).replace(/^; /, '')}.`.replace(/^./, (c) => c.toUpperCase()) : '',
      // The bot VM's sets (a map of more than two armies, a FlakBot against another bot) take long, one game at a time.
      ARMIES > 2 && MAP_SIZE && h?.team_minutes ? `About ${dur(roundMin(teamMinutes(h) * n))} for ${n} games once it starts${me.set_minutes && teamMinutes(h) * n > me.set_minutes ? `, over the ${dur(me.set_minutes)} limit` : ''}.`
        : ARMIES <= 2 && MAP_SIZE && vm ? `About ${dur(roundMin(vm * Math.max(0.4, (MAP_SIZE[0] * MAP_SIZE[1]) / 400) * n))} for ${n} games once it starts.` : ''];
    const os = $('onstream');   // only a 1v1 between FlakBot and itself is ever shown
    if (os) os.hidden = ARMIES > 2 || new Set(pickedBots()).size > 1 || pickedBots()[0] !== 'flakbot';
    $('eta').textContent = text.filter(Boolean).join(' ');
  };
  sel.addEventListener('change', show);
  document.addEventListener('playtest-bot', show);
  document.addEventListener('playtest-map', show);
  show();
}

// About how long a set takes in this browser, from games timed on an Apple laptop (docs/local-playtest.md): a bot's seconds for a
// 400-tile, 1v1 game, growing with the armies and the square of the tiles.
const HERE_S = { greedy: 0.5, jakeman: 4, 'commanderwars-normal': 8, 'commanderwars-counterpoint': 13 };
function hereSeconds(n) {
  const { mix } = LOCAL.find((b) => b.id === pickedBots()[0]) ?? {}, ids = mix ? mix.map((b) => b.id) : pickedBots();
  const each = ids.reduce((t, id) => t + (HERE_S[id] ?? 8) / ids.length, 0) * (MAP_SIZE[0] * MAP_SIZE[1] / 400) ** 2 * (ARMIES / 2), at = Math.min(n, local.lanes());
  return Math.ceil(n / at) * each;
}

// Runs past the free 8: free up to a bot's own "free_games" (an outside bot in the lineup may allow
// more), then credits ("credit_per_game" each above them, else 1). Redrawn when the bots change.
const ASK_URL = 'https://discord.com/users/225477151032475649';   // where to ask for big-run access (the maintainer's Discord profile)
const BIG_SHOWN = [10, 20, 30, 50, 100];
function bigGames(me) {
  const sel = document.querySelector('select[name=games]');
  const base = [...sel.options].filter((o) => Number(o.value) > 0 && Number(o.value) <= 8);
  let ask = null;
  const draw = () => {
    const { free, rate } = price(me), keep = sel.value;
    const mix = pickedBots()[0] === 'mix' && LOCAL.find((b) => b.id === 'mix').mix, plain = (n) => el('option', { value: n, textContent: num(n) });
    const opts = mix ? [...(sel.form.dataset.mixed ? base : []), ...local.mixSizes(mix).map(plain)] : PLACE === 'here' ? [...base, ...BIG_SHOWN.map(plain), ...[200, 500, 1000].map(plain)] : [...base];
    if (ask) ask.hidden = PLACE === 'here';
    for (let n = 10; PLACE !== 'here' && n <= free; n += 2) opts.push(el('option', { value: n, textContent: `${n} (free with this bot)` }));
    if (PLACE === 'here') { /* as many as you like */ } else if (me.credits && me.big_games) {
      for (const n of BIG_SHOWN) {
        if (n <= free || !me.big_games.includes(n)) continue;
        const c = Math.ceil((n - free) * rate - 1e-9);
        opts.push(el('option', { value: n, textContent: `${n} (${c} credit${c === 1 ? '' : 's'})`, disabled: c > me.credits }));
      }
    } else {
      // Without credits: show that bigger runs exist, and where to ask.
      opts.push(el('option', { value: '', disabled: true, textContent: 'Up to 100 (needs approval)' }));
      if (!ask) { ask = el('a', { className: 'ask-big muted', href: ASK_URL, target: '_blank', rel: 'noopener', textContent: 'Ask for up to 100 games ↗' }); sel.closest('label').after(ask); }
    }
    sel.replaceChildren(...opts);
    const fit = opts.filter((o) => !o.disabled), near = PLACE === 'here' && Number(keep) > 8 && fit.reduce((a, b) => (Math.abs(b.value - keep) < Math.abs(a.value - keep) ? b : a)).value;
    sel.value = fit.some((o) => o.value === keep) ? keep : near || (mix ? fit.at(-1).value : '4');
    sel.dispatchEvent(new Event('change', { bubbles: true }));
  };
  document.addEventListener('playtest-bot', draw);
  draw();
}

// ---------- the bots: player 1's (or team 1's) and player 2's, the same until it's changed ----------
let MAP_GHOSTS = false;   // it has a predeployed unit of a country nobody plays on a production tile
let MAP_SIZE = null;   // [width, height] of the map entered, once looked up
// FlakBot and the open bots the worker plays now (GET /playtest/api/me "bots", each with its rules, credit
// and pace); a relay from before the choice sends none.
const HOUSE_FALLBACK = [{ id: 'flakbot', label: 'FlakBot', awbw: 'FlakBot', default: true, rules: { fog: true, funds: true, units: true } }];
let HOUSE = HOUSE_FALLBACK;
// Shown, never selectable: not registered yet.
const SOON = ['JuggerMaster_BOT'];
let OUTSIDE = [];   // GET /playtest/api/bots: the registered bots on offer
// The lineup's free games and credits a game above them: its outside bot's own (the dearer of two), else 8 and 1.
const price = (me) => {
  const os = [...new Set(pickedBots())].map((id) => OUTSIDE.find((b) => b.name === id)).filter(Boolean);
  if (!os.length) return { free: me.free_games ?? 8, rate: 1 };
  return { free: Math.min(...os.map((o) => o.free_games ?? 8)), rate: Math.max(...os.map((o) => o.credit_per_game ?? 1)) };
};
const field = (name) => document.querySelector(`select[name=${name}]`);
const pickedBots = () => {
  // The bot select names a family (families()); its style select, shown only when there's a choice, the bot played.
  const one = (n) => field(`botstyle${n}`)?.value || field(`bot${n}`)?.value;
  const a = one('') || 'flakbot';
  return [a, ffa() ? a : one('2') || a];   // a free-for-all: one bot in every seat
};
let pickBots = () => {};   // set by bots(): puts two bots in the selects (a rerun's)
// The slower in-house bot's pace sets the set's (another machine may play it); null: the relay's own.
const pace = () => {
  const hs = pickedBots().map((id) => HOUSE.find((b) => b.id === id)).filter(Boolean);
  return hs.length ? hs.reduce((x, y) => ((y.game_minutes ?? 0) > (x.game_minutes ?? 0) ? y : x)) : null;
};
const houseLabel = (id) => (HOUSE.find((b) => b.id === id) ?? {}).label ?? id;
// A list row's bots, named as the form names them.
const botOf = (x) => lineupName(x, HOUSE, OUTSIDE);
function bots(me) {
  const list = OUTSIDE;
  const form = $('form'), sels = [field('bot'), field('bot2')], styles = [field('botstyle'), field('botstyle2')];
  const nameOf = (id) => botName(id, HOUSE, list);
  const labelOf = (id) => { const o = list.find((b) => b.name === id); return o ? o.awbw || o.label || o.name : houseLabel(id); };
  const unitsChanged = () => {
    const b = [...document.querySelectorAll('input[name=ban]:checked')].map((i) => i.value).join(',');
    const lab = !$('labs').hidden && document.querySelector('input[name=lab]:checked');
    return b !== (me.default_bans ?? DEFAULT_BANS).join(',') || !!lab;
  };
  // Why a bot can't play what the form asks for, short, or ''. The relay checks the same on Start.
  const rulesOf = (id) => (list.find((b) => b.name === id) || HOUSE.find((b) => b.id === id))?.rules;
  const formatWhy = (id) => { const r = rulesOf(id); return !r ? '' : ARMIES > 2 && !r.teams ? '1v1 only' : ffa() && !r.ffa ? 'teams only' : ''; };
  const why = (id) => {
    const o = list.find((b) => b.name === id), h = HOUSE.find((b) => b.id === id), r = rulesOf(id);
    if (!o && !h) return 'not available right now';
    if (o?.up === false) return 'offline';
    if (formatWhy(id)) return formatWhy(id);
    // The selects themselves: a signed-out form is disabled, and FormData skips disabled fields.
    const fog = !!form.querySelector('[name=fog]')?.checked, funds = Number(field('funds')?.value || 1000);
    if (fog && !r.fog) return 'no fog';
    if (o ? !r.funds.includes(funds) : !r.funds && funds !== 1000) return o ? `funds ${r.funds.map(num).join('/')} only` : 'standard funds only';
    if (h && !r.units && unitsChanged()) return 'default units only';
    if (h?.max_games && Number(field('games')?.value) > h.max_games) return `up to ${h.max_games} games`;
    if (o && r.cos && !ROWS.slice(0, ARMIES).map((x) => x.co.value).every((c) => tierOf(c) !== null || r.cos.includes(c))) return 'other COs';
    if (MAP_GHOSTS && r.ghosts === false) return 'no maps with ghost units on a Base, Airport or Port';
    const [side, area] = ARMIES > 2 && r.team_max_side ? [r.team_max_side, r.team_max_area] : [r.max_side, r.max_area];
    if (MAP_SIZE && side && (Math.max(...MAP_SIZE) > side || MAP_SIZE[0] * MAP_SIZE[1] > area)) return `maps up to ${side} a side and ${num(area)} tiles`;
    return '';
  };
  // A bot's page links here with the bot picked (?bot=NAME); signing in first leaves the address, so it's kept for the tab.
  const KEEP = 'battle-lab-playtest-bot';
  let asked = q.get('bot');
  try { if (asked && !me.user) sessionStorage.setItem(KEEP, asked); else { asked ??= sessionStorage.getItem(KEEP); sessionStorage.removeItem(KEEP); } } catch { /* no storage */ }
  const houseDef = (HOUSE.find((b) => b.default) ?? HOUSE[0]).id;
  // The default for now: JuggerMaster_BOT when it can play the request, else FlakBot.
  const DEFAULT_OUTSIDE = 'JuggerMaster_BOT';
  // A big set signed out is a mix: one bot against itself shows how that bot plays the map more than what the map is like.
  const bigMix = () => !me.user && ARMIES === 2 && Number(field('games')?.value) > 8 && LOCAL.some((b) => b.id === 'mix') && !why('mix');
  const pick = () => { if (bigMix()) return 'mix'; if (!me.user && LOCAL.length) return (LOCAL.find((b) => b.id === FIRST[0] && !why(b.id)) ?? LOCAL.find((b) => !why(b.id)) ?? LOCAL[0]).id; const j = list.find((b) => b.awbw === DEFAULT_OUTSIDE); return j && !why(j.name) ? j.name : houseDef; };
  // Bots that are one bot in several styles are one entry in the Bot select: {key, label, ids (the first is its default)}.
  const FIRST = ['commanderwars-counterpoint', 'commanderwars-normal'];
  const families = () => {
    const out = new Map(), rank = (id) => (FIRST.indexOf(id) + 1) || FIRST.length + 1;
    for (const id of [...HOUSE.map((b) => b.id), ...list.map((b) => b.name)]) {
      const key = baseOf(id);
      if (!out.has(key)) out.set(key, { key, ids: [] });
      if (!out.get(key).ids.includes(id)) out.get(key).ids.push(id);
    }
    // The hosted commanderwars is Counterpoint again, slower: offered only without the port.
    const cw = out.get(CW);
    if (cw?.ids.includes(FIRST[0])) cw.ids = cw.ids.filter((id) => id !== CW);
    for (const f of out.values()) {
      f.ids.sort((a, b) => rank(a) - rank(b));
      f.label = f.key === CW ? CW_LABEL : labelOf(f.ids[0]);
    }
    return [...out.values()];
  };
  // Who runs a family of bots: an author (it connects with a key), else anyone (its code is open), else Battle Lab.
  const GROUPS = ['Open source', 'Run by Battle Lab', 'Run by their authors'];
  const groupOf = (id) => { const o = list.find((b) => b.name === id), b = o ?? LOCAL.find((x) => x.id === id) ?? HOUSE.find((x) => x.id === id); return o?.session ? 2 : b?.license || b?.mix ? 0 : 1; };
  const isOut = (id) => list.some((b) => b.name === id);
  const cant = (id, a) => why(id) || (a && !me.two_outside && isOut(a) && isOut(id) && a !== id ? `not against ${labelOf(a)} right now` : '');
  const options = (a) => {
    // a: the first bot, for the second's list. Two different registered bots need a worker that plays both (me.two_outside).
    const opts = families().filter((f) => !a || f.key !== 'mix' || a === 'mix').map((f) => {
      const ws = f.ids.map((id) => cant(id, a)), w = ws.every(Boolean) ? ws[0] : '';
      return [groupOf(f.ids[0]), el('option', { value: f.key, disabled: !!w, textContent: `${f.label}${w ? ` (${w})` : list.some((b) => b.hidden && b.name === f.key) ? ' (hidden)' : list.some((b) => b.playtests === 'owner' && b.name === f.key) ? ' (only you)' : ''}` })];
    });
    const soon = SOON.filter((n) => !list.some((b) => b.awbw === n)).map((n) => [1, el('option', { value: `soon:${n}`, disabled: true, textContent: `${n} (coming soon)` })]);
    const all = [...opts.sort((x, y) => byName(x[1].textContent, y[1].textContent)), ...soon];
    return GROUPS.map((label, g) => [label, all.filter((x) => x[0] === g).map((x) => x[1])]).filter(([, os]) => os.length).map(([label, os]) => el('optgroup', { label }, ...os));
  };
  // A bot's note and where to find it: its AWBW profile (JuggerMaster_BOT, FlakBot), else its source and license.
  const about = (id) => {
    const o = (PLACE === 'here' && LOCAL.find((b) => b.id === id)) || (list.find((b) => b.name === id) ?? HOUSE.find((x) => x.id === id));
    if (!o) return [];
    if (o.mix) return [el('div', {}, `${o.note} Source: `, ...o.mix.flatMap((b, i) => [i ? ', ' : '', el('a', { href: b.link, target: '_blank', rel: 'noopener', textContent: `${b.label} (${b.license})` })]))];
    const by = o.author && !o.note?.includes(o.author) ? `${o.module ? 'submitted ' : ''}by ${o.author}` : '';
    const link = o.awbw ? el('a', { href: AWBW_PROFILE + encodeURIComponent(o.awbw), target: '_blank', rel: 'noopener', textContent: 'AWBW profile ↗' })
      : o.link ? el('a', { href: o.link, target: '_blank', rel: relOf(o), textContent: `${o.license ? `${o.license} source` : 'Source'} ↗` }) : null;
    return [o.note, by && by[0].toUpperCase() + by.slice(1), link].filter(Boolean).map((x) => el('div', {}, x));
  };
  // What someone picked for each side: {key: a family, id: its style, or null for the first that can play}, or
  // null. A pick stays when the form asks for something it can't play (Start says why), except a format: that
  // shows the default, and the pick again once the format allows it. The second bot follows the first until picked.
  const chosen = [asked && rulesOf(asked) ? { key: baseOf(asked), id: asked } : null, null];
  const effective = (i, a) => {
    if (i && (a === 'mix' || chosen[1]?.key === 'mix')) return { key: baseOf(a), id: a };
    const c = chosen[i], f = c && families().find((x) => x.key === c.key), ids = f?.ids ?? (c?.id ? [c.id] : []);
    if (c?.id && !formatWhy(c.id)) return { key: c.key, id: c.id };
    const open = ids.filter((id) => !formatWhy(id));
    if (open.length) return { key: c.key, id: open.find((id) => !cant(id, a)) ?? open[0] };
    const id = i ? a : pick();
    return { key: baseOf(id), id };
  };
  const show = () => {
    let a;
    sels.forEach((s, i) => {
      const { key, id } = effective(i, a), f = families().find((x) => x.key === key);
      s.replaceChildren(...options(a));
      if (![...s.options].some((o) => o.value === key)) s.append(el('option', { value: key, textContent: labelOf(id) }));   // a rerun's bot that isn't offered any more
      s.value = key;
      // The family's styles that can play this, and the one picked even if it can't.
      const ids = (f?.ids ?? []).filter((x) => x === id || !cant(x, a));
      if (!ids.includes(id)) ids.unshift(id);
      styles[i].replaceChildren(...ids.map((x) => el('option', { value: x, textContent: styleOf(x, labelOf(x)) })));
      styles[i].value = id;
      styles[i].hidden = ids.length < 2;
      a ??= id;
    });
    sels[1].hidden = a === 'mix'; form.dataset.mixed = a === 'mix' && !chosen[0] ? '1' : '';
    const ab = pickedBots(), differ = ab[0] !== ab[1];
    $('swap-note').hidden = !differ;
    $('swap-note').textContent = FORMAT === '1v1' ? 'The bots trade sides and COs in even games.' : 'The bots swap sides in even games.';
    coChoices(me.co_tiers, labelOf);
    const bad = [...new Set(ab)].map((id) => [id, why(id)]).filter(([, w]) => w).map(([id, w]) => `${labelOf(id)} can’t play this: ${w}.`);
    if (FORMAT === 'teams' && new Set(ROWS.slice(0, ARMIES).map((r) => r.team)).size < 2) bad.push('Put at least one player on each team.');
    if (!bad.length && differ && cant(ab[1], ab[0])) bad.push(`${labelOf(ab[1])} can’t play this: ${cant(ab[1], ab[0])}.`);
    $('bot-err').textContent = bad.join(' '); $('bot-err').hidden = !bad.length;
    canGo('bots', bad.length);
    drawPlace(me);
    ab.forEach((id, i) => {
      const t = about(id), d = BOT_INFO[i];
      d.hidden = !t.length || (i > 0 && a === 'mix'); d.open &&= !d.hidden;
      d.lastChild.replaceChildren(el('b', { textContent: nameOf(id) }), ...t);
    });
    const now = String([ab, ARMIES, PLACE]);
    if (form.dataset.botsShown !== now) { form.dataset.botsShown = now; document.dispatchEvent(new Event('playtest-bot')); }
  };
  sels.forEach((s, i) => s.addEventListener('change', () => { chosen[i] = { key: s.value, id: null }; }));
  styles.forEach((s, i) => s.addEventListener('change', () => { chosen[i] = { key: baseOf(s.value), id: s.value }; }));
  pickBots = ([a, b]) => {
    [a, b].forEach((id, i) => { chosen[i] = i && a === b ? null : { key: baseOf(id), id }; });
    show();
  };
  form.addEventListener('change', (e) => { if (e.target.name === 'place') WANT_PLACE = e.target.value; show(); });
  document.addEventListener('playtest-map', show);
  show();
}

// ---------- units: bans and Lab units ----------
const DEFAULT_BANS = ['Stealth', 'Black Bomb'];
function units(me) {
  const all = me.units ?? [], bans = me.default_bans ?? DEFAULT_BANS, lab = me.default_lab ?? [];
  // Each unit's AWBW sprite beside its name (AWBW's art, loaded at view time; hidden if it doesn't load).
  const icon = (u) => { const i = el('img', { className: 'u-icon', alt: '', width: 16, height: 16, src: `https://awbw.amarriner.com/terrain/aw2/os${u.toLowerCase().replace(/\s+/g, '')}.gif` }); i.onerror = () => i.remove(); return i; };
  const box = (name, u, on) => el('label', { className: 'opt' }, el('input', { type: 'checkbox', name, value: u, checked: on }), icon(u), el('span', { textContent: u }));
  $('bans').replaceChildren(...all.map((u) => box('ban', u, bans.includes(u))));
  $('labs').replaceChildren(...all.map((u) => box('lab', u, lab.includes(u))));
  const sum = () => {
    const b = [...document.querySelectorAll('input[name=ban]:checked')].map((i) => i.value);
    $('units-sum').textContent = b.join(',') === bans.join(',') ? '' : `· ${b.length} banned`;
  };
  $('bans').onchange = sum;
  let timer = null, last = '';
  const look = async () => {
    const m = document.querySelector('input[name=map]').value.trim();
    if (m === last) return;
    last = m;
    if (!MAP_ID.test(m)) {
      MAP_GHOSTS = false; MAP_SIZE = null; HERE_MAP = null; SERVERS.map = '';
      mapVersion(null);
      mapFacts(m ? { error: 'Not an AWBW map link or number.' } : null);
      document.dispatchEvent(new Event('playtest-map'));
      return;
    }
    const { ok, status, d } = await getJSON(`${API}/map?m=${encodeURIComponent(m)}&full=1${q.get('rerun') && !q.get('rerun').startsWith('local:') ? `&rerun=${encodeURIComponent(q.get('rerun'))}` : ''}`);
    if (m !== last) return;
    if (!ok) last = '';   // asked again at Start
    if (ok && RERUN_OF?.id === d.id && RERUN_OF.v !== d.local?.v) d.rerun = { changed: true, original: null };
    mapVersion(ok ? d.rerun : null, (v) => show(ok, status, v === 'original' ? d.rerun.original : d));
    show(ok, status, ok && d.rerun?.original ? d.rerun.original : d);
  };
  const show = (ok, status, d) => {
    // The lookup is advice: when it's unavailable (relay down) the form still submits. Our servers may not take a map that the browser can play.
    const here = ok && LOCAL.length && d.local && !d.local.problem;
    HERE_MAP = here ? d : null; SERVERS.map = here ? d.problem ?? '' : '';
    if (here) d = { ...d, problem: null };
    mapFacts(ok ? d : status === 401 ? (LOCAL.length ? { error: d.error, signin: true } : null) : { error: d.error || 'Couldn’t look up this map; the request checks it again.' });
    MAP_GHOSTS = ok && !!d.ghosts;
    MAP_SIZE = ok && d.width ? [d.width, d.height] : null;
    document.dispatchEvent(new Event('playtest-map'));
    $('labs').hidden = !(ok && d.lab);
    $('lab-note').hidden = !!(ok && d.lab);
    $('lab-note').textContent = ok ? `${d.name || 'This map'} has no Lab.` : 'Enter a map to set them.';
  };
  mapField().addEventListener('input', () => { clearTimeout(timer); timer = setTimeout(look, 400); });
  lookUpMap = () => { clearTimeout(timer); return look(); };
  if (me.user) try { const kept = sessionStorage.getItem(KEEP_MAP); sessionStorage.removeItem(KEEP_MAP); if (kept && !mapField().value) { mapField().value = kept; lookUpMap(); } } catch { /* no storage */ }
}
// A rerun whose map was edited since: which version to play, the original first. When the original isn't
// kept, only a note. r: the map lookup's "rerun"; pick(version) shows that version's facts.
function mapVersion(r, pick) {
  const box = $('map-version');
  box.hidden = !r?.changed;
  if (box.hidden) return box.replaceChildren();
  const choice = (value, text) => el('label', {}, el('input', { type: 'radio', name: 'map_version', value, checked: value === 'original', onchange: () => pick(value) }), text);
  box.replaceChildren(el('legend', { textContent: `The map has changed since that playtest.${r.original ? '' : ' This plays the latest version.'}` }),
    ...(r.original ? [choice('original', 'Original version'), choice('latest', 'Latest version')] : []));
}
// The map field's id (as server/playtest.py's MAP_ID: …maps_id=N or a bare number).
const MAP_ID = /(?:maps_id=|^)(\d{1,7})(?:\D|$)/;
// Under the map field: its name and author (linked to AWBW), or why it can't be played; the player rows
// take the map's countries in seat order. d: GET /playtest/api/map's answer, { error }, or null to clear.
function mapFacts(d) {
  const box = $('map-facts');
  const armies = d && !d.error && !d.problem && d.armies?.length >= 2 ? d.armies : null;
  // A rerun's sides stay: its map's suggestion counts as already filled in.
  if (KEEP_SPLIT && armies && ARMIES === armies.length) SPLIT = JSON.stringify([armies.length, d.teams]);
  KEEP_SPLIT = false;
  setPlayers(armies, d?.teams);
  canGo('map', d?.problem);
  box.classList.toggle('bad', !!(d?.problem || d?.error));
  box.hidden = !d;
  if (!d) return box.replaceChildren();
  if (d.error) return box.replaceChildren(d.error, ...(d.signin && SERVERS.signin ? [' ', el('a', { href: SERVERS.signin, textContent: 'Sign in with Twitch', onclick: () => { try { sessionStorage.setItem(KEEP_MAP, mapField().value); } catch { /* no storage */ } } })] : []));
  const name = el('a', { href: `https://awbw.amarriner.com/prevmaps.php?maps_id=${d.id}`, target: '_blank', rel: 'noopener', textContent: d.name || `Map ${d.id}` });
  box.replaceChildren(name, d.author ? ` by ${d.author}` : '', ` · ${d.width}×${d.height}`, ...(d.problem ? [el('div', { textContent: d.problem })] : []));
}
const unitsText = (r) => [
  r?.banned && r.banned.join(',') !== DEFAULT_BANS.join(',') ? `banned: ${r.banned.join(', ') || 'none'}` : null,
  r?.lab_units?.length ? `Lab units: ${r.lab_units.join(', ')}` : null].filter(Boolean).join(' · ');

// The win model's lead in a game being played ("Grey Sky 64%"), from the worker's live upload.
const oddsText = (o, names) => {
  if (!o) return '';
  const k = Object.keys(o).filter((x) => names[Number(x) - 1]).sort((a, b) => o[b] - o[a])[0];
  return k ? ` · ${names[Number(k) - 1]} ${Math.round(o[k] * 100)}% (win model)` : '';
};

// ---------- the lists ----------
const STATUS = { queued: 'Queued', running: 'Running', done: 'Finished', failed: 'Failed', cancelled: 'Canceled', stopped: 'Stopped' };
const visPill = (v) => el('span', { className: 'pill', textContent: (v || 'public')[0].toUpperCase() + (v || 'public').slice(1) });
function listCard(id, title, rows, head) {
  if (!rows.length) return;
  const tb = el('table', { className: 't' }, el('tr', {}, ...head.map((h) => el('th', { textContent: h }))));
  for (const r of rows) tb.append(el('tr', {}, ...r.map((c) => el('td', {}, c))));
  $(id).replaceChildren(el('div', { className: 'card' }, el('h3', { textContent: title, style: 'margin:0 0 6px;font-size:1rem' }), tb));
  $(id).hidden = false;
}
/** Where a playtest's game n is, for the replay page and the map's picture. */
const gameAt = (p, n) => (p.local ? `local:${p.id}/${n}` : `/playtest/api/p/${p.id}/game/${n}.json`);
const mapLink = (x) => el('a', { href: `/maps/playtest?id=${encodeURIComponent(x.id)}`, textContent: x.map?.name || `Map ${x.map?.id ?? ''}` });
async function lists(signedIn) {
  const kept = LOCAL.length ? await local.all().catch(() => []) : [];
  listCard('here', 'Played in this browser', kept.map((x) => [el('a', { href: `/maps/playtest?local=${x.id}`, textContent: x.map.name || `Map ${x.map.id}` }), botOf({ lineup: x.lineup.map((b) => b.label) }), STATUS[x.status] || x.status, rulesText(x.rules), when(x.created)]),
    ['Map', 'Bots', 'Status', 'Rules', 'When']);
  if (signedIn) {
    const { ok, d } = await getJSON(`${API}/mine`);
    if (ok) listCard('mine', 'Your playtests', (d.playtests || []).map((x) => [mapLink(x), botOf(x), STATUS[x.status] || x.status, rulesText(x.rules), visPill(x.visibility), when(x.created)]),
      ['Map', 'Bots', 'Status', 'Rules', '', 'Requested']);
  }
  const { ok, d } = await getJSON(`${API}/recent`);
  if (ok) listCard('recent', 'Recent playtests', (d.playtests || []).map((x) => [mapLink(x), x.map?.author || '', x.by || '', botOf(x), STATUS[x.status] || x.status, when(x.created)]),
    ['Map', 'Author', 'Requested by', 'Bots', 'Status', 'When']);
}

// ---------- a playtest ----------
// The set's rules (a playtest from before the options has none: standard funds, no fog).
const rulesText = (r) => {
  const funds = r?.funds ?? 1000, fog = !!r?.fog;
  const u = unitsText(r);
  return `${funds === 1000 ? 'Standard funds' : funds === 1500 ? 'Medium funds' : `High Funds ${num(funds)}`}${fog ? ' · fog' : ''}${u ? ` · ${u}` : ''}`;
};
const seatName = (p, i) => p.map?.armies?.[i]?.country || `Seat ${i + 1}`;
// AWBW's army colors (as lab.js's ARMY): each seat's lines and marks wear its country's color.
const ARMY = { os: '#e8582c', bm: '#3a73e0', ge: '#38a84a', yc: '#d9b21c', bh: '#7a5aa6', rf: '#c02f32', gs: '#7f8996', bd: '#a5794a',
  ab: '#f09a3a', js: '#5fbf7a', ci: '#3f93c6', pc: '#e06fb2', tg: '#33b9ad', pl: '#8d52d6', ar: '#9cc93a', wn: '#e4e6ee', aa: '#4b9be6' };
function seatColors(p) {
  for (const k of sidesOf(p)) { const c = ARMY[p.map?.armies?.[membersOf(p, k)[0]]?.code]; if (c) document.documentElement.style.setProperty(`--seat${k}`, c); }
}
// The sides: teams (p.teams: each player's, in turn order), or one player each. Winners, colors and series are by side.
const teamsOf = (p) => p.teams ?? ['1', '2'];
const sidesOf = (p) => [...new Set(teamsOf(p))];
const membersOf = (p, k) => teamsOf(p).flatMap((t, i) => (t === k ? [i] : []));
const teamGame = (p) => teamsOf(p).length > sidesOf(p).length;
// A 1v1's sides go by their COs (a CO stays with its side while the bots swap), or by country when both have one CO.
const duel = (p) => !teamGame(p) && sidesOf(p).length === 2, sameCo = (p) => duel(p) && p.cos?.[0] === p.cos?.[1] && tierOf(p.cos?.[0]) === null;
const sideName = (p, k) => (teamGame(p) ? `Team ${k}` : duel(p) && p.cos?.length === 2 && !sameCo(p) ? (tierOf(p.cos[membersOf(p, k)[0]]) === null ? p.cos[membersOf(p, k)[0]] : p.cos.every((c) => tierOf(c) !== null) ? `Player ${k}` : 'Bot’s choice') : seatName(p, membersOf(p, k)[0]));
const sideBadge = (p, k) => el('span', { className: 'side-inf' }, ...membersOf(p, k).map((i) => seatBadge(p, i)));
/** A seat's badge: its country's Infantry (AWBW's image, loaded from AWBW when shown), else a color dot. */
function seatBadge(p, i) {
  const code = p.map?.armies?.[i]?.code, name = seatName(p, i);
  const dot = () => el('i', { className: 'seat-dot', title: name, style: `background:${ARMY[code] ?? `var(--seat${i + 1}, #888)`}` });
  if (!code) return dot();
  const img = el('img', { className: 'seat-inf', src: `https://awbw.amarriner.com/terrain/aw2/${code}infantry.gif`, alt: name, title: name, width: 24, height: 24 });
  img.onerror = () => img.replaceWith(dot());
  return img;
}

// A line chart over days. lines: [{vals (one per day, null where none), seat (1 or 2: the army's
// color), dash (an SVG dasharray, '' for solid), label (the tooltip's and table's name)}]; legend:
// [{seat?, dash?, text}], the keys shown under the title. One y axis; a crosshair and tooltip on hover.
function lineChart(title, days, lines, fmt, legend, note) {
  const W = 400, H = 190, L = 44, R = 14, T = 10, B = 26;
  const key = (seat, dash) => {
    const k = svg('svg', { class: 'key', width: 22, height: 8, 'aria-hidden': 'true' });
    k.append(svg('line', { x1: 1, x2: 21, y1: 4, y2: 4, stroke: seat ? `var(--seat${seat})` : 'var(--muted)', 'stroke-width': 2, 'stroke-dasharray': dash || '', 'stroke-linecap': 'round' }));
    return k;
  };
  const box = el('div', { className: 'chart' }, el('h4', { textContent: title }),
    el('div', { className: 'legend' }, ...legend.map((k) => el('span', {}, key(k.seat, k.dash), k.text))),
    note ? el('div', { className: 'chart-note', textContent: note }) : null);
  const all = lines.flatMap((l) => l.vals).filter((v) => v != null);
  // A round top and step for the axis: 1, 2 or 5 times a power of ten, four or five steps.
  const raw = Math.max(1, ...all) / 4, mag = 10 ** Math.floor(Math.log10(raw));
  const tick = [1, 2, 5, 10].map((m) => m * mag).find((t) => t >= raw);
  const max = Math.ceil(Math.max(1, ...all) / tick) * tick;
  const x = (i) => L + (days.length < 2 ? 0 : (i / (days.length - 1)) * (W - L - R));
  const y = (v) => T + (1 - v / max) * (H - T - B);
  const s = svg('svg', { viewBox: `0 0 ${W} ${H}`, role: 'img', 'aria-label': `${title} by day: ${lines.map((l) => l.label).join(', ')}` });
  for (let v = 0; v <= max + 1e-9; v += tick) {
    const yy = y(v);
    s.append(svg('line', { x1: L, x2: W - R, y1: yy, y2: yy, class: 'grid' }));
    const t = svg('text', { x: L - 6, y: yy + 4, 'text-anchor': 'end' }); t.textContent = fmt(v); s.append(t);
  }
  const step = Math.max(1, Math.ceil(days.length / 8));
  const last = days.length - 1;
  days.forEach((d, i) => { if ((i % step === 0 && last - i >= step / 2) || i === last) { const t = svg('text', { x: x(i), y: H - 8, 'text-anchor': 'middle' }); t.textContent = `Day ${d}`; s.append(t); } });
  lines.forEach((l) => {
    const pts = l.vals.map((v, i) => (v == null ? null : `${x(i)},${y(v)}`)).filter(Boolean);
    s.append(svg('polyline', { points: pts.join(' '), fill: 'none', stroke: `var(--seat${l.seat})`, 'stroke-width': 2, 'stroke-dasharray': l.dash || '', 'stroke-linejoin': 'round', 'stroke-linecap': 'round' }));
    // A game that ended before the chart's last day: a dot where its line stops.
    const end = l.vals.findLastIndex((v) => v != null);
    if (end >= 0 && end < last) s.append(svg('circle', { cx: x(end), cy: y(l.vals[end]), r: 4, fill: `var(--seat${l.seat})`, stroke: 'var(--panel)', 'stroke-width': 2 }));
  });
  const cross = svg('line', { y1: T, y2: H - B, stroke: 'var(--muted)', 'stroke-width': 1, visibility: 'hidden' });
  const dots = lines.map((l) => svg('circle', { r: 4, fill: `var(--seat${l.seat})`, stroke: 'var(--panel)', 'stroke-width': 2, visibility: 'hidden' }));
  s.append(cross, ...dots);
  const tip = el('div', { className: 'tip', hidden: true });
  const hit = svg('rect', { x: L, y: T, width: W - L - R, height: H - T - B, fill: 'transparent' });
  hit.addEventListener('pointermove', (e) => {
    const r = s.getBoundingClientRect(), px = ((e.clientX - r.left) / r.width) * W;
    const i = Math.max(0, Math.min(days.length - 1, Math.round(((px - L) / (W - L - R)) * (days.length - 1))));
    cross.setAttribute('x1', x(i)); cross.setAttribute('x2', x(i)); cross.setAttribute('visibility', 'visible');
    lines.forEach((l, si) => { const v = l.vals[i]; dots[si].setAttribute('visibility', v == null ? 'hidden' : 'visible'); if (v != null) { dots[si].setAttribute('cx', x(i)); dots[si].setAttribute('cy', y(v)); } });
    tip.replaceChildren(el('b', { textContent: `Day ${days[i]}` }), ...lines.map((l) => el('div', {}, key(l.seat, l.dash), ` ${l.label}: ${l.vals[i] == null ? (l.ended ? `ended day ${l.ended}` : '–') : fmt(l.vals[i])}`)));
    tip.hidden = false;
    const bx = box.getBoundingClientRect();
    tip.style.left = `${Math.max(0, Math.min(e.clientX - bx.left + 12, bx.width - tip.offsetWidth - 4))}px`; tip.style.top = `${e.clientY - bx.top + 12}px`;
  });
  hit.addEventListener('pointerleave', () => { tip.hidden = true; cross.setAttribute('visibility', 'hidden'); dots.forEach((d) => d.setAttribute('visibility', 'hidden')); });
  s.append(hit);
  box.append(s, tip);
  // The same numbers as a table.
  const tb = el('table', { className: 't' }, el('tr', {}, el('th', { textContent: 'Day' }), ...lines.map((l) => el('th', { textContent: l.label }))));
  days.forEach((d, i) => tb.append(el('tr', {}, el('td', { textContent: d }), ...lines.map((l) => el('td', { textContent: l.vals[i] == null ? '–' : fmt(l.vals[i]) })))));
  box.append(el('details', {}, el('summary', { textContent: 'Table' }), tb));
  return box;
}

// The report's charts: properties and army value by day, colored by army. Up to 8 games, a line per
// game and army (games told apart by dash); a bigger set, the average over the days every game was
// still being played. A report from an older relay (no all_days): its income and properties averages.
const DASH = ['', '6 4', '2 3', '10 3 2 3', '1 5', '8 6', '4 2 1 2', '12 4'];
const tenth = (v) => (Math.round(v * 10) / 10).toString();
function charts(r, names) {
  const sr = r.series, sides = names.map((_, i) => i + 1), armies = sides.map((seat) => ({ seat, text: names[seat - 1] }));
  if (sr.all_days == null) {
    const two = (k) => sides.map((seat) => ({ vals: sr[k][String(seat)], seat, label: names[seat - 1] }));
    return [lineChart('Income (average)', sr.days, two('income'), num, armies), lineChart('Properties (average)', sr.days, two('properties'), tenth, armies)];
  }
  if (sr.games?.length) {
    const days = Array.from({ length: sr.all_days }, (_, i) => i + 1), many = sr.games.length > 1;
    const legend = [...armies, ...(many ? sr.games.map((g, k) => ({ dash: DASH[k % DASH.length], text: `Game ${g.n + 1}` })) : [])];
    const per = (k) => sr.games.flatMap((g, gi) => (g[k] ? sides.map((seat) => {
      const at = new Map(g.days.map((d, i) => [d, g[k][String(seat)][i]]));
      return { vals: days.map((d) => at.get(d) ?? null), seat, dash: DASH[gi % DASH.length], ended: g.days.at(-1),
               label: many ? `${names[seat - 1]}, game ${g.n + 1}` : names[seat - 1] };
    }) : []));
    const out = [lineChart('Properties', days, per('properties'), tenth, legend)];
    const army = per('army');
    if (army.length) out.push(lineChart('Army value', days, army, num, legend));
    return out;
  }
  // A big set: averages, only over the days every game was still being played.
  const short = sr.days.length < sr.all_days;
  const note = short ? `Days 1–${sr.days.at(-1)} only: the shortest game ended on day ${sr.days.at(-1)}.` : '';
  const two = (k) => sides.map((seat) => ({ vals: sr[k][String(seat)], seat, label: names[seat - 1] }));
  const out = [lineChart(`Properties (average of ${r.games} games)`, sr.days, two('properties'), tenth, armies, note)];
  if (sr.army) out.push(lineChart(`Army value (average of ${r.games} games)`, sr.days, two('army'), num, armies, note));
  return out;
}

// ---------- the contested properties as a heatmap over the map ----------
// The map is the first game's start, drawn by libaw's board (served at /libaw/), without units;
// each property that changed owner gets a square, light to dark by its count over all games.
const HEAT = ['#fde0d9', '#f9b3a4', '#f2806b', '#e04f3a', '#bf2a1d', '#8c1410'];
const heatColor = (t) => HEAT[Math.min(HEAT.length - 1, Math.floor(t * HEAT.length))];
const MAPS = new Map();   // playtest id -> Promise of {start, tmap, Board, TILE} (once a page)
function mapOf(p) {
  if (!MAPS.has(p.id)) {
    const n = p.slots.find((s) => s.state === 'done')?.n ?? 0;
    MAPS.set(p.id, (async () => {
      const [game, tmap, sprites, mod, look, water] = await Promise.all([
        p.local ? local.gameOf(`${p.id}/${n}`).then((d) => d ?? Promise.reject(new Error('no game'))) : fetch(gameAt(p, n), { credentials: 'same-origin' }).then((x) => (x.ok ? x.json() : Promise.reject(new Error('no game')))),
        fetch('/libaw/web/assets/terrain-map.json').then((x) => x.json()),
        fetch('/libaw/web/assets/sprites.svg').then((x) => x.text()),
        import('/libaw/web/js/board.js'), import('/libaw/web/js/look.js'),
        fetch('/awbw-water.json').then((x) => (x.ok ? x.json() : null)).catch(() => null)]);
      if (!document.getElementById('libaw-sprites')) document.body.append(Object.assign(el('div', { id: 'libaw-sprites', hidden: true }), { innerHTML: sprites }));
      const start = game.turns?.find((t) => t?.start)?.start;
      if (!start) throw new Error('no start');
      return { start, tmap, Board: mod.Board, TILE: mod.TILE, look, water };
    })());
    MAPS.get(p.id).catch(() => MAPS.delete(p.id));
  }
  return MAPS.get(p.id);
}

function heatCard(p, caps) {
  const max = Math.max(...caps.map((c) => c.captures));
  const label = (c) => `${c.terrain} (${c.x}, ${c.y}): ${c.captures} owner change${c.captures === 1 ? '' : 's'}`;
  const wrap = el('div', { className: 'heat' });
  const tip = el('div', { className: 'tip', hidden: true });
  // Legend: the ramp from 1 to the most.
  const steps = Math.min(HEAT.length, max);
  const legend = el('div', { className: 'heat-legend' }, el('span', { textContent: 'Owner changes, all games' }),
    el('span', { className: 'ramp' }, el('span', { textContent: '1' }),
      ...Array.from({ length: steps }, (_, i) => Object.assign(el('i'), { style: `background:${HEAT[steps === 1 ? HEAT.length - 1 : Math.round((i / (steps - 1)) * (HEAT.length - 1))]}` })),
      el('span', { textContent: String(max) })));
  const tb = el('table', { className: 't' }, el('tr', {}, el('th', { textContent: 'Property' }), el('th', { textContent: 'Tile (x, y)' }), el('th', { textContent: 'Owner changes' })));
  for (const c of caps) tb.append(el('tr', {}, el('td', { textContent: c.terrain }), el('td', { textContent: `${c.x}, ${c.y}` }), el('td', { textContent: c.captures })));
  const card = el('div', { className: 'card heat-card' }, el('h3', { textContent: 'Most contested properties', style: 'margin:0 0 6px;font-size:1rem' }),
    legend, wrap, tip, el('details', {}, el('summary', { textContent: 'Table' }), tb));
  mapOf(p).then(({ start, tmap, Board, TILE, look, water }) => {
    const s = svg('svg', { class: 'heat-map', role: 'img', 'aria-label': `Map with ${caps.length} properties shaded by owner changes over all games` });
    wrap.append(s);
    const order = (start.players || []).slice().sort((a, c) => (a.order ?? 0) - (c.order ?? 0)).map((x) => x.id);
    // AWBW's tiles (loaded from AWBW when shown), each seat's buildings in its country's colors.
    const countries = Object.fromEntries(order.map((id, i) => [id, p.map?.armies?.[i]?.code]).filter(([, c]) => c));
    const b = new Board(s, tmap, { art: look.awbwLook({ start: { ...start, weather: 'C' }, countries }, { animate: false, water }), capCounts: false, weatherBadge: false, weatherMotion: false });
    b.draw({ ...start, units: {}, weather: 'C' }, { order });
    b.destroy();   // a picture: no cursor or clicks of its own
    // The map in grey (an SVG filter: CSS filters on SVG groups aren't reliable in Safari), so the heat is the only color.
    const defs = svg('defs'), flt = svg('filter', { id: 'heat-grey' });
    flt.append(svg('feColorMatrix', { type: 'saturate', values: '0' })); defs.append(flt);
    const base = svg('g', { filter: 'url(#heat-grey)', class: 'heat-base' });
    base.append(...[...s.childNodes]);
    s.append(defs, base);
    const g = svg('g', { class: 'heat-layer' });
    g.append(svg('rect', { x: 0, y: 0, width: start.width * TILE, height: start.height * TILE, class: 'heat-veil' }));
    let picked = null;
    const show = (c, sq, e) => {
      if (picked) picked.classList.remove('on');
      picked = sq; sq?.classList.add('on');
      if (!c) { tip.hidden = true; return; }
      tip.textContent = label(c); tip.hidden = false;
      const bx = card.getBoundingClientRect(), r = sq.getBoundingClientRect();
      const x = e?.clientX ?? r.left + r.width / 2, y = e?.clientY ?? r.top;
      tip.style.left = `${Math.max(4, Math.min(x - bx.left + 12, bx.width - tip.offsetWidth - 4))}px`;
      tip.style.top = `${y - bx.top + 14}px`;
    };
    for (const c of caps.slice().reverse()) {   // the darkest last, on top
      const fill = heatColor(max <= 1 ? 1 : (c.captures - 1) / (max - 1) * 0.9999);
      const sq = svg('rect', { x: c.x * TILE, y: c.y * TILE, width: TILE, height: TILE, rx: 4, fill, class: 'heat-sq', tabindex: 0 });
      const t = svg('title'); t.textContent = label(c); sq.append(t);
      sq.addEventListener('pointerenter', (e) => show(c, sq, e));
      sq.addEventListener('pointermove', (e) => { if (e.pointerType === 'mouse') show(c, sq, e); });
      sq.addEventListener('pointerleave', (e) => { if (e.pointerType === 'mouse') show(null, null); });
      sq.addEventListener('click', (e) => show(c, sq, e));
      sq.addEventListener('focus', () => show(c, sq));
      sq.addEventListener('blur', () => show(null, null));
      g.append(sq);
    }
    s.append(g);
  }).catch(() => { wrap.remove(); card.querySelector('details').open = true; });
  return card;
}

function stat(k, v, s) { return el('div', { className: 'stat' }, el('div', { className: 'k', textContent: k }), el('div', { className: 'v', textContent: v }), s ? el('div', { className: 's', textContent: s }) : null); }

// Two different bots: each bot's wins as each player (the seats swap every game) and in all, with a 95%
// interval, then the seats' totals: a map that favors a side shows in the columns, a stronger bot in the rows.
function botsCard(p, r, names, partial) {
  const b = r.bots, of = (x) => (x.games ? `${x.wins} of ${x.games}` : '–');
  const tb = el('table', { className: 't bots' }, el('tr', {}, el('th', { textContent: 'Wins' }), el('th', { textContent: 'Total' }), ...[0, 1].map((i) => el('th', {}, sideBadge(p, String(i + 1)), ` ${names[i]}`)),
    el('th', { textContent: alike(p) ? 'Win rate' : 'Win rate (95% interval)' })));
  const n = { 1: 0, 2: 0 };
  for (const k of ['A', 'B']) {
    for (const s of ['1', '2']) n[s] += b[k].as[s].games;
    tb.append(el('tr', {}, el('td', { textContent: b[k].label }), el('td', { textContent: `${b[k].wins} of ${r.games}` }), el('td', { textContent: of(b[k].as['1']) }), el('td', { textContent: of(b[k].as['2']) }),
      el('td', { textContent: alike(p) ? pct(b[k].rate) : `${pct(b[k].rate)} (${pct(b[k].lo)}–${pct(b[k].hi)})` })));
  }
  tb.append(el('tr', { className: 'sum' }, el('td', { textContent: 'Either bot' }), el('td'), el('td', { textContent: `${r.wins['1']} of ${n[1]}` }), el('td', { textContent: `${r.wins['2']} of ${n[2]}` }), el('td')));
  const lead = b.a_share[0] > 0.5 ? b.A : b.B;
  const verdict = !b.decided ? 'No game was decided.' : alike(p) ? NO_RANGE
    : b.separates ? `${lead.label} won ${lead.wins} of ${b.decided} decided games, more than chance explains.`
    : `${b.decided} decided game${b.decided === 1 ? ' is' : 's are'} too few to say which bot is stronger.`;
  return el('div', { className: 'card', style: 'margin-top:12px' }, el('h3', { textContent: `${b.A.label} vs ${b.B.label}${partial ? ', so far' : ''}`, style: 'margin:0 0 6px;font-size:1rem' }),
    tb, el('p', { className: 'note', textContent: [verdict, b.draws ? `${b.draws} drawn.` : '', p.caveat].filter(Boolean).join(' ') }));
}

// A map of more than two armies, player by player: average income and properties early on, how often it
// was knocked out and first of all, and in a free-for-all its average place.
function playersCard(p, r, partial) {
  const places = r.players.some((x) => x.place != null), days = r.players[0].days.map((d, i) => [d, i]).filter(([, i]) => r.players.some((x) => x.income[i] != null));
  const tb = el('table', { className: 't by-player' }, el('tr', {}, ...['Player', ...(places ? ['Average place'] : []), 'Knocked out', 'Out first', ...days.map(([d]) => `Day ${d} income`)].map((h) => el('th', { textContent: h }))));
  const order = teamGame(p) ? sidesOf(p).flatMap((k) => membersOf(p, k)) : r.players.map((_, i) => i);
  for (const i of order) {
    const x = r.players[i];
    tb.append(el('tr', {}, el('td', {}, seatBadge(p, i), ` ${seatName(p, i)}`, teamGame(p) ? el('span', { className: 's', textContent: `Team ${x.team}` }) : null),
      ...(places ? [el('td', { textContent: x.place ?? '–' })] : []),
      el('td', {}, `${x.out} of ${r.games}`, x.out_day ? el('span', { className: 's', textContent: `day ${x.out_day}${x.out > 1 ? ' on average' : ''}` }) : null), el('td', { textContent: `${x.first_out} of ${r.games}` }),
      ...days.map(([, k]) => el('td', {}, x.income[k] == null ? '–' : num(x.income[k]), x.properties[k] == null ? null : el('span', { className: 's', textContent: `${x.properties[k]} properties` })))));
  }
  return el('div', { className: 'card', style: 'margin-top:12px' }, el('h3', { textContent: partial ? 'Players so far' : 'Players', style: 'margin:0 0 6px;font-size:1rem' }), tb);
}

// Big runs of one bot: each seat's win rate with its 95% interval, and whether the sample can tell the seats apart.
function seatsCard(r, names, partial, bare) {
  const s = r.seats;
  const tb = el('table', { className: 't' }, el('tr', {}, ...['Seat', 'Wins', 'Win rate', ...(bare ? [] : ['95% interval'])].map((h) => el('th', { textContent: h }))));
  for (const [i, k] of names.map((_, j) => [j, String(j + 1)])) tb.append(el('tr', {}, el('td', { textContent: names[i] }), el('td', { textContent: s[k].wins }), el('td', { textContent: pct(s[k].rate) }), bare ? null : el('td', { textContent: `${pct(s[k].lo)}–${pct(s[k].hi)}` })));
  const verdict = bare ? NO_RANGE : !s.decided ? 'No game was decided, so the seats can’t be compared.'
    : !s.first_share ? (s.separates ? 'The seats’ wins differ by more than chance explains.' : 'The sample can’t separate the seats.')
    : s.separates ? `${names[s.first_share[0] > 0.5 ? 0 : 1]} wins more often than chance explains: of ${s.decided} decided games, the first seat's share is ${pct(s.first_share[0])}–${pct(s.first_share[1])} (95%).`
    : `The sample can’t separate the seats: of ${s.decided} decided games, the first seat's share is ${pct(s.first_share[0])}–${pct(s.first_share[1])} (95%), which includes 50%.`;
  return el('div', { className: 'card', style: 'margin-top:12px' }, el('h3', { textContent: partial ? 'Seats so far' : 'Seats', style: 'margin:0 0 6px;font-size:1rem' }),
    tb, el('p', { className: 'note', textContent: verdict + (s.draws ? ` ${s.draws} drawn.` : '') }));
}

// The open bots play much alike from game to game, so an interval that takes each game as a new one would be far too narrow.
const NO_RANGE = 'No 95% interval: these bots play alike from game to game, so it would look surer than it is.';
const alike = (p) => p.local || !!p.lineup?.length && p.lineup.every((b) => (b.kind === 'outside' ? /^commanderwars/.test(b.name) : b.id in HERE_S));
// A mix: the first player's wins for each pairing. A map that favors a side shows in most of them, a bot's habit in a row or a column.
function pairingsCard({ pairings: { bots, wins } }) {
  const same = bots.map((b, i) => [b, ...wins[i][i]]).filter(([, , n]) => n), total = (k) => same.reduce((t, x) => t + x[k], 0);
  return el('div', { className: 'card', style: 'margin-top:12px' }, el('h3', { textContent: 'First player’s wins by pairing', style: 'margin:0 0 6px;font-size:1rem' }),
    same.length ? el('p', { className: 'note mirrors', textContent: `Same bot on both sides: first player won ${num(total(1))} of ${num(total(2))} (${same.map(([b, w, n]) => `${b} ${w} of ${n}`).join(', ')}). A strong bot beats a weak one from either side, so those pairings say little about the map.` }) : null,
    el('div', { style: 'overflow-x:auto' }, el('table', { className: 't pairings' }, el('tr', {}, ...['First player', ...bots.map((b) => `vs ${b}`)].map((h) => el('th', { textContent: h }))),
      ...bots.map((b, i) => el('tr', {}, el('td', { textContent: b }), ...wins[i].map(([w, n]) => el('td', { textContent: n ? `${w} of ${n}` : '–' })))))));
}

// Who played. One bot: each player's CO portrait, CO and bot, as on the request form. Two different
// bots swap sides every game while a CO stays with its side, so the bots and the sides are shown
// apart, and the games' table says who had which side.
// The link a bot API bot's owner gave as its source is theirs, not ours to vouch for.
const relOf = (b) => (b.session || b.module ? 'nofollow ugc noopener' : 'noopener');
const AWBW_PROFILE = 'https://awbw.amarriner.com/profile.php?username=';
function botLink(b) {
  const href = b.awbw ? AWBW_PROFILE + encodeURIComponent(b.awbw) : b.session ? null : b.link;
  const title = [b.author && `${b.module ? 'submitted ' : ''}by ${b.author}`, b.version && `version ${b.version}`].filter(Boolean).join(', ') || b.note || '';
  return href ? el('a', { href, target: '_blank', rel: 'noopener', textContent: b.label, title }) : el('span', { textContent: b.label, title });
}
// A bot's note and credit: "Commander Wars AI: <note> By Robosturm · LGPL-3.0 · Source ↗".
function botCredit(b) {
  const name = b.awbw || b.label || b.name;
  const by = [b.author && `By ${b.author}`, b.license].filter(Boolean).join(' · ');
  if (b.session || b.module || !b.link) return [el('strong', { textContent: name }), `${b.module ? ', submitted' : ''} by ${b.author}`, b.session ? '. Runs on its owner’s computer, unranked.' : b.module ? `. Open source (${b.license}), version ${b.version}. Runs on Battle Lab.` : '',
    ...(b.link ? [' ', el('a', { href: b.link, target: '_blank', rel: relOf(b), textContent: 'Source ↗' })] : [])];
  return [el('strong', { textContent: `${name}: ` }), b.note ? `${b.note} ` : '', by,
    b.link ? el('span', {}, by ? ' · ' : '', el('a', { href: b.link, target: '_blank', rel: 'noopener', textContent: 'Source ↗' })) : ''];
}
const buildDate = (d) => new Date(`${d}T12:00:00Z`).toLocaleDateString([], { month: 'short', day: 'numeric', year: 'numeric' });
/** Text that may wrap after an underscore (AWBW names have no spaces). */
const breakable = (t) => t.split(/(?<=_)/).flatMap((x, i) => (i ? [el('wbr'), x] : [x]));
const twoBots = (p) => !!p.mix || (p.lineup?.length === 2 && p.lineup[0].label !== p.lineup[1].label);
/** Which of two different bots has side k ('1' or '2') in a game: bot A has side 1 unless it's swapped. */
const botOn = (p, s, k) => s.bots?.[k - 1] ?? p.lineup[(k === '1') !== !!s.swap ? 0 : 1];
function playersHead(p) {
  const l = p.lineup?.length === 2 ? p.lineup : null;
  if (!l || !p.cos) return null;
  const two = twoBots(p) && !p.mix, team = teamGame(p);
  const label = (i) => (duel(p) ? [sameCo(p) ? 'Both players' : `Player ${i + 1}`] : [seatBadge(p, i), p.map?.armies?.[i]?.country || `Player ${i + 1}`]);
  const row = (i) => {
    const co = p.cos[i], img = el('img', { className: 'co-face', alt: co, title: co, width: 48, height: 48 });
    portrait(co).then((src) => { if (src) img.src = src; });
    return el('div', { className: 'player' }, el('span', { className: 'p-label' }, ...label(i)), img,
      el('span', { className: 'p-co', textContent: co }), el('span', { className: 'p-bot' }, ...(team || two ? [] : [botLink(l[0])])));
  };
  const vs = two ? [el('div', { className: 'p-vs' }, botLink(l[0]), ' vs ', botLink(l[1]), ...(p.chat ? [] : [el('span', { className: 'p-bot' }, 'Bots swap sides every game')]))] : [];
  return el('div', { className: 'players-head' }, ...vs, ...(team
    ? sidesOf(p).flatMap((k) => [el('div', { className: 'p-team' }, `Team ${k}`, ...(two ? [] : [' · ', el('span', { className: 'p-bot' }, botLink(l[0]))])), ...membersOf(p, k).map(row)])
    : sameCo(p) ? [row(0)] : teamsOf(p).map((_, i) => row(i))));
}

// Cancel playtest, for the person who asked for it, while it's queued or being played (p.can_cancel): a button, then a
// question in its place. One element, kept while the page is drawn again, so an open question stays open.
const CANCEL = { box: el('div', { className: 'cancel' }), p: null, asking: false, busy: false, said: '' };
let refresh = async () => {};   // set by playtestPage(): asks for the playtest again and draws it
function cancelBox(p) {
  const { box } = CANCEL, live = p.can_cancel;
  CANCEL.p = p;
  if (!live) CANCEL.asking = false;
  const button = (text, onclick, go) => el('button', { type: 'button', className: `btn${go ? ' go' : ''}`, textContent: text, onclick, disabled: CANCEL.busy });
  const ask = (on) => { CANCEL.asking = on; CANCEL.said = ''; cancelBox(CANCEL.p); box.querySelector('button')?.focus(); };
  const playing = p.slots.filter((s) => s.state === 'claimed').length;
  const kids = !live ? [] : !CANCEL.asking ? [button('Cancel playtest', () => ask(true))]
    : [el('span', { textContent: `Cancel this playtest?${playing ? ` The ${playing === 1 ? 'game' : `${playing} games`} being played won’t count.` : ''}` }),
      button('Keep it', () => ask(false)), button(CANCEL.busy ? 'Canceling…' : 'Yes, cancel it', stop, true)];
  if (CANCEL.said) kids.push(el('span', { role: 'status', textContent: CANCEL.said }));
  const had = [...box.querySelectorAll('button')].indexOf(document.activeElement);
  box.replaceChildren(...kids);
  if (had >= 0) box.querySelectorAll('button')[had]?.focus();
  box.hidden = !kids.length;
  return box;
}
async function stop() {
  CANCEL.busy = true; cancelBox(CANCEL.p);
  const { ok, d } = CANCEL.p.local ? { ok: true, d: await HERE.game.cancel() ?? {} } : await getJSON(`${API}/p/${encodeURIComponent(CANCEL.p.id)}/cancel`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}' }).catch(() => ({ ok: false, d: {} }));
  CANCEL.busy = false; CANCEL.asking = !ok;
  CANCEL.said = ok ? d.message ?? '' : d.error || 'That didn’t work. Try again.';
  cancelBox(CANCEL.p);
  if (ok) await refresh().catch(() => {});
}

function render(p) {
  const out = $('result');
  out.hidden = false;
  const names = sidesOf(p).map((k) => sideName(p, k));   // by side: 1, 2, ...
  seatColors(p);
  document.title = `${p.map?.name ?? 'Map'} playtest · Battle Lab`;
  const head = el('div', {},
    el('h2', { textContent: `${p.map?.name ?? 'Map'} playtest` }),
    el('p', { className: 'lead' },
      // A generated map (an idle playtest's): its generator credited and linked, not an AWBW map.
      p.map?.credit?.text ? el('a', { href: p.map.credit.url, target: '_blank', rel: 'noopener', textContent: `${p.map.credit.text} ↗` })
        : `${p.map?.author ? `Map by ${p.map.author}` : ''}`,
      p.map?.id && (p.map?.credit?.text || p.map?.author) ? ' · ' : '',
      p.map?.id ? el('a', { href: `https://awbw.amarriner.com/prevmaps.php?maps_id=${p.map.id}`, target: '_blank', rel: 'noopener', textContent: `AWBW map ${p.map.id} ↗` }) : null,
      ` · ${p.map?.width}x${p.map?.height} · ${p.games} ${p.games === 1 ? 'game' : 'games'} · ${rulesText(p.rules)} · `
      + (p.local ? 'played in this browser' : p.idle ? 'shown on stream between games' : `requested by ${p.by ?? 'someone'}`) + ` · ${when(p.created)}`),
    ...(p.rerun_map_changed ? [el('p', { className: 'muted', id: 'map-changed' }, 'Rerun of ', p.rerun_map_changed.id
      ? el('a', { href: `/maps/playtest?id=${encodeURIComponent(p.rerun_map_changed.id)}`, textContent: 'an earlier playtest' }) : 'an earlier playtest', ', on a different version of the map.')] : []),
    playersHead(p),
    ...[...new Map((p.mix ?? p.lineup ?? []).filter((b) => b.author && (b.link || b.awbw || b.session || b.module)).map((b) => [b.label, b])).values()]
      .map((b) => el('p', { className: 'muted bot-credit' }, ...botCredit(b))),
    // Which build of our own bots played, by its date; an update during the set starts the counts again.
    ...(p.report?.built ? [el('p', { className: 'muted bot-credit', textContent: [[...new Map(Object.entries(p.report.built).map(([k, d]) => [p.lineup['AB'.indexOf(k)].label, d]))].map(([l, d]) => `${l}: ${buildDate(d)} build`).join(' · '),
      p.report.other_build ? `${p.report.other_build} game${p.report.other_build === 1 ? '' : 's'} by an earlier build not counted` : ''].filter(Boolean).join('. ') })] : []),
    p.openings ? el('p', { className: 'muted', textContent: 'On days 1 and 2, one action in ten is random, so that the games differ.' }) : null,
    p.report?.bots || !p.caveat ? null : caveatBox(el('div', { className: 'caveat' }, p.caveat)));
  const done = p.slots.filter((s) => s.state === 'done').length;
  // Status: the first card in the row of headline numbers.
  const vis = p.local ? 'here' : p.visibility || 'public';
  const visText = { here: 'Kept in this browser', public: 'Public', unlisted: 'Unlisted', private: 'Private' }[vis] || vis;
  const [sv, ss] = p.budget_wait ? [p.status === 'queued' ? 'Queued' : 'Paused', `this month's compute is used up; resumes ${when(p.budget_wait)}`]
    : p.status === 'queued' ? ['Queued', p.queue_place ? `number ${p.queue_place} in line` : '']
    : p.status === 'running' ? ['Playing', `${done} of ${p.games} games done`]
    : p.status === 'done' ? ['Finished', `${done} of ${p.games} games${p.finished ? ` · ${when(p.finished)}` : ''}`]
    : p.status === 'stopped' ? ['Stopped', `${done} of ${p.games} games played`]
    : p.status === 'cancelled' ? ['Canceled', `${done} of ${p.games} games played`]
    : ['Failed', p.error || 'The games couldn’t be played'];
  const statusStat = el('div', { className: `stat status-stat${p.status === 'running' ? ' running' : ''}` },
    el('div', { className: 'k', textContent: 'Status' }),
    el('div', { className: 'v' }, p.status === 'running' ? el('span', { className: 'dot-live' }) : null, sv),
    el('div', { className: 's', textContent: [ss, visText].filter(Boolean).join(' · '), title: { public: 'Listed; may be shown on stream', unlisted: 'Anyone with the link', private: 'Only the requester', here: 'Nobody else can open it, and it counts in no statistics or ratings' }[vis] || '' }));
  const extra = [];
  if (p.feature?.state === 'live') extra.push(el('p', { className: 'note' }, el('span', { className: 'pill live', textContent: 'Live' }), ' ', el('a', { className: 'btn', href: '/arena', textContent: 'Watch in the Arena' })));
  if (p.notice) extra.push(el('p', { className: 'note', textContent: p.notice }));
  if (p.error && (p.status === 'done' || p.local)) extra.push(el('p', { className: 'err', textContent: p.error }));
  const parts = [head];
  if (q.get('new')) parts.push(el('p', { className: 'note' }, 'Find it later under ', el('a', { href: '/maps/playtest', textContent: 'Your playtests' }), '.'));
  const r = p.report;
  const partial = ['running', 'queued', 'stopped'].includes(p.status);
  const row = el('div', { className: partial && r ? 'stats provisional-box' : 'stats' }, statusStat);
  if (r) {
    const dr = r.wins.draw, b = r.bots;
    row.append(
      // Two different bots: their wins, not the seats' (those are in the bots' table).
      b ? stat(partial ? 'Wins so far' : 'Wins', `${b.A.wins}–${b.B.wins}`, `${b.A.label} – ${b.B.label}${dr ? `, ${dr} drawn` : ''}`) : el('div', { className: 'stat' }, el('div', { className: 'k', textContent: partial ? 'Wins so far' : 'Wins' }),
        el('div', { className: 'v wins' }, ...sidesOf(p).flatMap((k, i) => [i ? el('span', { className: 'sep', textContent: '–' }) : null, el('span', {}, sideBadge(p, k), `${r.wins[k]}`)]).filter(Boolean)),
        dr ? el('div', { className: 's', textContent: `${dr} drawn` }) : null),
      stat('Average ending day', String(r.avg_day), p.local && r.days.length > 16 ? `from day ${Math.min(...r.days)} to day ${Math.max(...r.days)}` : `days: ${r.days.join(', ')}`));
  }
  parts.push(row, ...extra, cancelBox(p), ...(p.local ? [hereBox(p)] : []));
  if (r?.bots) parts.push(botsCard(p, r, names, partial));
  if (r?.players) parts.push(playersCard(p, r, partial));
  if (r?.seats && !r.bots && (p.games > 8 || r.games > 8)) parts.push(seatsCard(r, names, partial, alike(p)));
  if (r?.pairings) parts.push(pairingsCard(r));
  let gamesAt = parts.length;   // the Games card goes right under the headline numbers
  if (r) {
    gamesAt = parts.length;
    parts.push(el('div', { className: 'charts', style: 'margin-top:12px' }, ...charts(r, names)));
    const caps = r.captured ?? r.contested;
    if (caps?.length) parts.push(heatCard(p, caps));
  }
  // Two different bots: a column per side, saying which bot had it in each game.
  const two = twoBots(p), sides = two ? sidesOf(p) : [], picked = p.slots.some((s) => s.cos);   // the COs a "Bot's choice" came to
  const games = el('table', { className: 't' }, el('tr', {}, el('th', { textContent: 'Game' }), ...sides.map((k, i) => el('th', { className: 'on-side' }, sideBadge(p, k), ` ${names[i]}`)), ...(picked ? [el('th', { className: 'cos', textContent: 'COs' })] : []), el('th', { className: 'res', textContent: 'Status' }), el('th', { className: 'day', textContent: 'Day' }),
    el('th', { className: 'seed', textContent: 'Luck seed' }), ...(p.local ? [] : [el('th', { className: 'seed', textContent: 'Bot seed' })]), el('th', { className: 'go', 'aria-label': 'Replay' })));
  games.classList.add('games');
  if (two) games.classList.add('two-bots');
  const pages = p.local ? Math.ceil(p.slots.length / PAGE) : 1;
  GAMES_PAGE = Math.min(GAMES_PAGE, pages - 1);
  for (const s of pages > 1 ? p.slots.slice(GAMES_PAGE * PAGE, (GAMES_PAGE + 1) * PAGE) : p.slots) {
    // Two different bots: a result names the bot, whose side is in its own column.
    const who = two ? sides.map((k) => botOn(p, s, k).label) : names;
    // The reason only when it adds something (a day limit, say), not "X wins" or a bot's seat name.
    // "Day limit (30): most properties" reads "day 30 limit, most properties"; "…: a draw" just "day 30 limit".
    const tidy = (r) => r.replace(/^Day limit \((\d+)\):?\s*/i, (_, d) => `day ${d} limit, `).replace(/,?\s*(a )?draw$/i, '').replace(/,\s*$/, '');
    const why = s.reason && !/\bwins$|\([AB]\)|\bresigns?$/i.test(s.reason) ? ` · ${tidy(s.reason)}` : '';
    const res = s.state === 'done' ? (s.winner ? `${who[Number(s.winner) - 1]} wins${why}` : `Draw${why}`)
      : s.state === 'claimed' ? (s.by === 'stream' ? 'Playing live in the Arena' : `Playing${oddsText(s.live_odds, who)}`) : s.state === 'fault' ? `${s.fault.text}: game stopped, not counted` : s.state === 'failed' ? 'Couldn’t be played' : s.state === 'cancelled' ? 'Canceled' : 'Waiting';
    const replay = `/replay?game=${encodeURIComponent(gameAt(p, s.n))}&kind=arena`;
    const link = p.local ? (s.kept ? el('a', { href: replay, textContent: 'Replay', ...(p.status === 'running' ? { target: '_blank' } : {}) }) : '') : s.state === 'done' || (s.state === 'fault' && s.fault.day) ? el('a', { href: replay, textContent: 'Replay' })
      : s.state === 'claimed' && s.by === 'stream' ? el('a', { href: '/arena', textContent: 'Watch live' })
      : s.state === 'claimed' && s.live_day ? el('a', { href: replay, textContent: 'Watch live' }) : '';
    games.append(el('tr', { id: `game-${s.n}` }, el('td', { textContent: `${s.n + 1}` }), ...sides.map((k) => el('td', { className: `on-side${s.state === 'done' && String(s.winner) === k ? ' won' : ''}` }, ...breakable(botOn(p, s, k).label))), ...(picked ? [el('td', { className: 'cos', textContent: s.cos ? s.cos.join(' – ') : '' })] : []), el('td', { className: 'res' }, ...breakable(res)), el('td', { className: 'day', textContent: s.day ?? s.fault?.day ?? (s.state === 'claimed' ? s.live_day ?? '' : '') }),
      el('td', { className: 'seed', textContent: s.seeds ? String(s.seeds.luck) : '' }), ...(p.local ? [] : [el('td', { className: 'seed', textContent: s.seeds ? String(s.seeds.bot) : '' })]), el('td', { className: 'go' }, link)));
  }
  // Turns that ended early (a refused action, no answer, an error): each opens the replay at that turn's end, where it says why.
  const cut = p.slots.filter((s) => s.cuts?.length), cuts = cut.reduce((n, s) => n + s.cuts.length, 0);
  const cutLine = cuts ? el('div', { className: 'cuts' }, el('b', { textContent: `${cuts} turn${cuts === 1 ? '' : 's'} ended early` }), ...cut.map((s) => el('p', {}, `Game ${s.n + 1}: `,
    ...s.cuts.flatMap((c, k) => [k ? ', ' : '', el('a', { href: `/replay?game=${encodeURIComponent(gameAt(p, s.n))}&kind=arena&turn=${c.turn + 1}&step=99999`, textContent: `day ${c.day}` })])))) : null;
  // The games' heading; a run with any seeds (queued and running too) gets "Rerun" at its right.
  const gamesHead = el('div', { style: 'display:flex;align-items:center;justify-content:space-between;gap:8px;margin:0 0 6px' }, el('h3', { textContent: 'Games', style: 'margin:0;font-size:1rem' }));
  if (!p.arena && p.slots.some((s) => s.seeds) && !(p.local && p.status === 'running')) {
    // The form filled in from this run (map, rules, bots, every game's seeds), to edit and start.
    gamesHead.append(el('a', { className: 'btn', href: `/maps/playtest?rerun=${p.local ? `local:${p.id}` : encodeURIComponent(p.id)}`, textContent: 'Rerun', style: 'font-size:.8rem;padding:4px 10px' }));
  }
  parts.splice(gamesAt, 0, el('div', { className: 'card', style: 'margin-top:12px' }, gamesHead, games, pages > 1 ? gamesPager(p, pages) : null, ...(cutLine ? [cutLine] : [])));
  parts.push(el('p', { className: 'muted pt-foot' }, el('a', { href: '/maps/playtest', textContent: 'Playtest another map' })));
  const focused = CANCEL.box.contains(document.activeElement) ? document.activeElement : null;   // moving it loses that
  out.replaceChildren(...parts);
  focused?.focus();
}

// ---------- a set played in this browser ----------
const PAGE = 100;   // games in the table at once
let GAMES_PAGE = 0;
function gamesPager(p, pages) {
  const show = (to) => { GAMES_PAGE = to; render(HERE.rec ? local.shown(HERE.rec) : p); if (p.status !== 'running') document.querySelector('.games-pager select').focus(); };
  const go = (to, text, label) => {
    const b = el('button', { type: 'button', className: 'btn', textContent: text, disabled: to < 0 || to >= pages, onclick: () => show(to) });
    b.setAttribute('aria-label', label); return b;
  };
  const sel = el('select', { onchange: (e) => show(Number(e.target.value)) },
    ...Array.from({ length: pages }, (_, i) => el('option', { value: i, selected: i === GAMES_PAGE, textContent: `Games ${num(i * PAGE + 1)} to ${num(Math.min(p.slots.length, (i + 1) * PAGE))}` })));
  sel.setAttribute('aria-label', 'Games shown');
  return el('div', { className: 'games-pager', style: 'display:flex;gap:8px;justify-content:center;margin-top:10px' }, go(GAMES_PAGE - 1, '←', 'Earlier games'), sel, go(GAMES_PAGE + 1, '→', 'Later games'));
}
const HERE = { rec: null, game: null, elsewhere: false };   // game: this tab's, from local.play
/** What can be done with it: play the rest, download the report, delete it. */
function hereBox(p) {
  const button = (text, onclick, go) => el('button', { type: 'button', className: `btn${go ? ' go' : ''}`, textContent: text, onclick });
  const running = p.status === 'running';
  const gone = async () => { if (!confirm('Delete this playtest and its replays from this browser?')) return; await local.remove(p.id); location.href = '/maps/playtest'; };
  const save = () => {
    const a = el('a', { href: URL.createObjectURL(new Blob([JSON.stringify({ played: 'in a browser, not by Battle Lab', ...p, can_cancel: undefined, local: undefined }, null, 1)], { type: 'application/json' })), download: `playtest-${p.map.id}-${p.id}.json` });
    a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 10000);
  };
  return el('div', { className: 'cancel' }, ...(running ? [el('span', { className: 'muted', textContent: HERE.elsewhere ? 'Another tab is playing it.' : 'Keep this page open. A game cut off by closing it starts over.' })]
    : [...(p.status === 'stopped' ? [button('Play the rest', () => playHere(), true)] : []), ...(p.report ? [button('Download report', save)] : []), button('Delete', gone)]));
}
/** A game's day and odds, without drawing the page again (an open table or tooltip stays). */
function drawDay(rec, game) {
  const tr = document.getElementById(`game-${game.n}`);
  if (!tr) return;
  const p = { ...rec, slots: [] }, s = local.shownGame(rec, game), who = twoBots(p) ? sidesOf(p).map((k) => botOn(p, s, k).label) : sidesOf(p).map((k) => sideName(p, k));
  tr.querySelector('.res').textContent = `Playing${oddsText(s.live_odds, who)}`; tr.querySelector('.day').textContent = s.live_day ?? '';
}
const warn = (e) => { e.preventDefault(); e.returnValue = ''; };
async function playHere() {
  const { rec } = HERE;
  sessionStorage.setItem(PLAYING, rec.id);
  addEventListener('beforeunload', warn);
  // While it plays, the page is drawn again at most every 2 seconds: on a small map games end faster than anyone can click.
  let drawn = 0, timer = null;
  const draw = () => {
    clearTimeout(timer); timer = null;
    if (rec.status === 'running' && document.activeElement?.closest('.games-pager select')) { timer = setTimeout(draw, 2000); return; }   // its list may be open
    drawn = Date.now(); render(local.shown(local.reported(rec))); };
  HERE.game = await local.play(rec, (r, game) => {
    if (r.status !== 'running') draw();
    else if (game) { if (!timer) drawDay(r, game); } else timer ??= setTimeout(draw, Math.max(0, drawn + 2000 - Date.now()));
  });
  if (!HERE.game) { removeEventListener('beforeunload', warn); return watchHere(); }
  await HERE.game.over;
  removeEventListener('beforeunload', warn);
  sessionStorage.removeItem(PLAYING);
}
/** Another tab plays it: its games show here as they end. */
async function watchHere() {
  HERE.elsewhere = true;
  for (let last = ''; await local.playing(HERE.rec.id); await new Promise((ok) => setTimeout(ok, 3000))) {
    HERE.rec = await local.load(HERE.rec.id) ?? HERE.rec;
    const p = { ...local.shown(HERE.rec), can_cancel: false }, now = JSON.stringify(p);
    if (now !== last) { last = now; render(p); }
  }
  HERE.elsewhere = false;
  await localPage(HERE.rec.id);
}
async function localPage(id) {
  const rec = HERE.rec = await local.load(id).catch(() => null);
  if (!rec) {
    $('result').hidden = false;
    $('result').replaceChildren(el('h2', { textContent: 'No such playtest in this browser' }), el('p', { className: 'muted', textContent: 'A playtest played in a browser opens only there.' }), el('p', {}, el('a', { href: '/maps/playtest', textContent: 'Playtest a map' })));
    return;
  }
  if (await local.playing(id)) return watchHere();
  if (rec.status === 'running') rec.status = 'stopped';   // its tab was closed
  if (rec.status === 'stopped') for (const s of rec.slots) if (s.state === 'claimed') s.state = 'pending';
  render(local.shown(rec));
  if (rec.status === 'stopped' && sessionStorage.getItem(PLAYING) === id) await playHere();
}

async function playtestPage(id) {
  let last = '', over = false;
  const ask = () => getJSON(`${API}/p/${encodeURIComponent(id)}.json`);
  const ENDED = ['done', 'failed', 'cancelled'];
  refresh = async () => {
    const { ok, d } = await ask();
    if (!ok) return;
    over = ENDED.includes(d.status); last = JSON.stringify(d); render(d);
  };
  for (;;) {
    const { ok, status, d } = await ask();
    if (over) return;   // cancelled here while this was asked for
    if (!ok) { $('result').hidden = false; $('result').replaceChildren(el('h2', { textContent: status === 404 ? 'No such playtest' : 'Couldn’t load this playtest' }), status === 404 ? el('p', { className: 'muted', textContent: 'Private playtests open only for the account that requested them.' }) : '', el('p', {}, el('a', { href: '/maps/playtest', textContent: 'Playtest a map' }))); if (status === 404) return; }
    else {
      const key = JSON.stringify(d);
      if (key !== last) { last = key; render(d); }
      if (ENDED.includes(d.status)) return;
    }
    await new Promise((ok2) => setTimeout(ok2, d?.slots?.some((s) => s.state === 'claimed') ? 10000 : 15000));
  }
}

if (q.get('local')) localPage(q.get('local')); else if (q.get('id')) playtestPage(q.get('id')); else requestPage();
