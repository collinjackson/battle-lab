// Your bots (/bots; server/my_bots.py): the signed-in Twitch account's bots for the bot API, and their keys.
// A new key is in the server's answer once. It is only ever in this page's memory: not in the address, not
// stored, and gone when it's dismissed, another change is made or the page is left.
const API = '/playtest/api/my-bots';
const $ = (id) => document.getElementById(id);
const el = (tag, props = {}, ...kids) => { const e = Object.assign(document.createElement(tag), props); e.append(...kids.filter((k) => k != null && k !== '')); return e; };
const when = (t) => new Date(t * 1000).toLocaleDateString([], { year: 'numeric', month: 'short', day: 'numeric' });
const ERR = $('err');   // above the bots, or in the form that was refused
let D = null, KEY = null, busy = false;   // the server's last answer; {name, key}, the key on show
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
  if (!d.error) { D = d; KEY = d.key ? { name: body.name, key: d.key } : null; delete D.key; EDIT = null; SAVED = body.source ? body.name : null; }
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
const contactField = (value = '') => el('input', { type: 'text', name: 'contact', maxLength: 80, autocomplete: 'off', value });
const details = (source, contact) => [el('label', {}, 'Is your bot open source? Link to its code (optional)', source),
  el('label', {}, 'How can we reach you? Your Discord name or similar (optional)', contact, el('span', { className: 'muted', textContent: 'Only you and the people who run Battle Lab can see this.' }))];

function editForm(b) {
  const x = sourceField(b.source ?? ''), c = contactField(b.contact ?? ''), no = el('button', { className: 'btn', type: 'button', textContent: 'Cancel' });
  no.onclick = () => { EDIT = null; draw(); };
  const f = el('form', { className: 'f edit' }, ...details(x, c), el('div', { className: 'row' }, el('button', { className: 'btn go', type: 'submit', textContent: 'Save' }), no));
  f.onsubmit = async (e) => {
    e.preventDefault();
    const v = { source: x.value, contact: c.value };
    if (await change({ do: 'details', name: b.name, ...v })) return;
    const g = document.querySelector('form.edit');
    if (g) { g.elements.source.value = v.source; g.elements.contact.value = v.contact; g.querySelector('.row').before(ERR); g.elements.source.focus(); }
  };
  return f;
}

const stateOf = (b) => (b.held ? 'Turned off by Battle Lab' : !b.enabled ? 'Off' : !b.key ? 'No key' : b.state === 'up' ? 'Online' : 'Offline');

function card(b) {
  const act = (text, body, sure, cls = '') => { const x = el('button', { className: `btn ${cls}`, type: 'button', textContent: text }); x.setAttribute('aria-label', `${text}: ${b.name}`); x.onclick = () => change({ name: b.name, ...body }, sure); return x; };
  return el('div', { className: 'card' },
    el('div', { className: 'top' }, el('h3', { textContent: b.name }), el('span', { className: `state ${stateOf(b) === 'Online' ? 'up' : ''}`, textContent: stateOf(b) })),
    el('p', { className: 'muted', textContent: [b.hidden ? 'Hidden: only you can pick it' : 'Listed: anyone can pick it', b.key ? `key ending ${b.key.hint}, made ${when(b.key.issued)}` : ''].filter(Boolean).join(' · ') }),
    b.source ? el('p', { className: 'src' }, el('a', { href: b.source, target: '_blank', rel: 'nofollow ugc noopener', title: b.source, textContent: 'Source ↗' })) : null,
    KEY?.name === b.name ? keyBox() : null,
    b.contact ? el('p', { className: 'muted', textContent: `We can reach you at: ${b.contact} (private)` }) : null,
    SAVED === b.name && b.source ? el('p', { role: 'status', textContent: b.contact ? 'We’ll contact you about ranked games.' : 'Tell us how to reach you, and we’ll contact you about ranked games.' }) : null,
    EDIT === b.name ? editForm(b) : null,
    el('div', { className: 'row' },
      b.held ? null : act('Replace key', { do: 'rotate' }, b.key ? `Replace ${b.name}’s key? The old one stops working at once.` : ''),
      act(b.hidden ? 'List it' : 'Hide it', { do: b.hidden ? 'show' : 'hide' }),
      b.held ? null : act(b.enabled ? 'Turn off' : 'Turn on', { do: b.enabled ? 'off' : 'on' }, b.enabled && b.state === 'up' ? `Turn ${b.name} off? A game it’s playing ends.` : ''),
      EDIT === b.name ? null : edit(b),
      act('Delete', { do: 'delete' }, `Delete ${b.name}? Its key stops working and a game it’s playing ends. Only you can use the name again.`, 'danger')));
}

function edit(b) {
  const x = el('button', { className: 'btn', type: 'button', textContent: 'Edit details' });
  x.setAttribute('aria-label', `${x.textContent}: ${b.name}`);
  x.onclick = () => { EDIT = b.name; draw(); document.querySelector('form.edit input')?.focus(); };
  return x;
}

function addForm() {
  if (!D.open) return el('div', { className: 'card' }, el('p', { textContent: 'New bots are closed for now.' }));
  if (D.bots.length >= D.max) return el('p', { className: 'muted', textContent: `You have ${D.max} bots, the most an account can have. Delete one to add another.` });
  const name = el('input', { type: 'text', name: 'bot', required: true, minLength: 2, maxLength: 31, pattern: '[a-z0-9][a-z0-9\\-]+', title: 'Lower-case letters, digits and dashes', autocomplete: 'off', spellcheck: false });
  name.setAttribute('autocapitalize', 'none');
  const hidden = el('input', { type: 'checkbox', name: 'hidden' });
  const source = sourceField(), contact = contactField();
  const f = el('form', { className: 'card f add' }, el('h3', { textContent: 'Add a bot' }),
    el('p', { className: 'muted', textContent: `Its author is shown as ${D.user.login}.` }),
    el('label', {}, 'Name (lower-case letters, digits and dashes)', name),
    ...details(source, contact),
    el('label', { className: 'opt' }, hidden, 'Hidden: only you can pick it'),
    el('div', { className: 'row' }, el('button', { className: 'btn go', type: 'submit', textContent: 'Add and get its key' })));
  f.onsubmit = async (e) => {
    e.preventDefault();
    const v = { name: name.value, hidden: hidden.checked, source: source.value, contact: contact.value };
    if (await change({ do: 'add', ...v })) return;
    const g = document.querySelector('form.add');   // refused: what was typed stays
    if (g) { g.querySelector('.row').before(ERR); g.elements.bot.value = v.name; g.elements.hidden.checked = v.hidden; g.elements.source.value = v.source; g.elements.contact.value = v.contact; g.elements.bot.focus(); }
  };
  return f;
}

function account() {
  const out = el('button', { className: 'acct-out', type: 'button', textContent: 'Sign out' });
  out.onclick = async () => { await fetch('/auth/logout', { method: 'POST', credentials: 'same-origin' }); location.reload(); };
  return el('p', { className: 'acct' }, 'Signed in as ', el('strong', { textContent: D.user.login }), out);
}

function draw() {
  $('app').replaceChildren(...(D.user ? [account(), ...D.bots.map(card), addForm()]
    : [el('p', {}, el('a', { className: 'btn go', href: '/auth/twitch/start?back=%2Fbots', textContent: 'Sign in with Twitch' }))]));
}

const typing = () => EDIT || document.activeElement?.closest('#app') || [...document.querySelectorAll('form.add input[type=text]')].some((x) => x.value);
async function look() {   // online or offline, while nothing is being typed, shown or changed
  if (!D?.user || busy || KEY || document.hidden || typing()) return;
  const d = await ask();
  if (!d.error && !busy && !KEY && !typing()) { D = d; draw(); }
}

addEventListener('pagehide', () => { if (KEY) { KEY = null; draw(); } });
if (new URLSearchParams(location.search).get('signin') === 'failed') ERR.textContent = 'Twitch sign-in didn’t go through. Try again.';
const first = await ask();
if (first.error) ERR.textContent = first.error;
else { D = first; draw(); setInterval(look, 20000); }
