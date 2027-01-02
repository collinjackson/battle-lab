// A bot's versions: what each is called, and their history for its page (server/version_notes.py, profiles.py). Names and notes are other people's words: they only ever
// become text, and a note's simple markdown (markdown.js).
import { codeId, count, day, el, shortId } from './ladder.js';
import { markdown } from './markdown.js';

const SHOWN = 3;
/** What a version came to. v: one of a profile's "versions": "1771 ±74 after 50 rated games", "No rating: 2 rated games", or "" when the record doesn't say. */
export function ratingText(v) {
  const n = v.games == null ? '' : count(v.games, 'rated game');
  if (v.games === 0) return 'No rated games';
  if (v.rating) return `Rating ${v.rating[0]}${v.rating[1] ? ` ±${v.rating[1]}` : ''}${n ? ` after ${n}` : ''}`;
  return v.kept ? `No rating${n ? `: ${n}` : ''}` : n;
}
// A version is its ID, unless its author named it. One without an ID is what the bot said it was, or its date. A relay that doesn't send names yet has only labels.
const given = (v) => ('name' in v ? v.name : v.label) || '';
/** Its name, or else its ID, in a few letters: for the chart. */
export const versionShort = (v) => given(v) || (v.id ? shortId(v.id) || v.id : v.label || (v.at ? `Version of ${day(v.at)}` : 'Version not given'));
/** The same with its ID beside a name, which two versions may share: "v0.4.1 (f2948…cf823)". */
export const versionLabel = (v) => (given(v) && v.id ? `${given(v)} (${shortId(v.id) || v.id})` : versionShort(v));
/** The version that plays now, in a line about its bot: as its author named it, "version" before a bare number or ID, "" when all we know is its date.
 * v: its entry in the history, if any; said: what the bot says it is. */
export const versionNow = (v, said) => { const t = v ? (given(v) || v.id || v.label ? versionLabel(v) : '') : said || ''; return /^([\d.]+|[0-9a-f]{7,}|\w{5}…\w{5})$/.test(t) ? `version ${t}` : t; };
const what = (v) => (v.kind === 'open' ? 'SHA-256 of its file' : 'commitment');

/** A note's text, and how much of it is left. most: its longest. The browser won't send one that is longer. */
export function noteInput(value, most, more = {}) {
  const x = el('textarea', { name: 'note', rows: 3, value: value ?? '', ...more }), left = el('span', { className: 'muted' });
  x.oninput = () => { const n = [...x.value.trim()].length; left.textContent = `Markdown works. ${n} of ${most} characters`; x.setCustomValidity(n > most ? `Keep it to ${most} characters.` : ''); };
  x.oninput();
  return [x, left];
}
/** The name's box. One from a release may be longer than an author may type. */
export const titleInput = (value, most) => el('input', { type: 'text', name: 'title', value: value ?? '', maxLength: Math.max(most, (value ?? '').length), autocomplete: 'off' });

function entry(v, save, most, longest) {
  const called = versionLabel(v), box = el('div', {}), change = el('button', { type: 'button', className: 'link', textContent: 'Edit', ariaLabel: `Edit ${called}` });
  const when = v.edited ? ['edited', v.edited] : v.written ? ['written', v.written] : null;
  const read = () => {
    const note = v.note ? markdown(v.note) : [];
    if (note.length && when) { if (note.at(-1).tagName !== 'P') note.push(el('p')); note.at(-1).append(el('small', { textContent: ` ${when[0]} ${day(when[1])}` })); }
    box.replaceChildren(note.length ? el('div', { className: 'note' }, ...note) : '');
    change.hidden = false;
  };
  const write = () => {
    const title = 'name' in v ? titleInput(v.name, longest) : null, [x, left] = noteInput(v.note, most), wrong = el('p', { className: 'err', role: 'alert' });
    const no = el('button', { type: 'button', className: 'btn', textContent: 'Cancel' }), go = el('button', { type: 'submit', className: 'btn go', textContent: 'Save' });
    no.onclick = () => { read(); change.focus(); };
    const f = el('form', {}, title ? el('label', {}, 'Name (optional, public)', title) : '', el('label', {}, 'What changed? (optional, public)', x, left), wrong, el('div', { className: 'row' }, go, no));
    f.onsubmit = async (e) => {
      e.preventDefault();
      go.disabled = no.disabled = true;
      const why = await save(v, x.value, title?.value);
      if (why) { wrong.textContent = why; go.disabled = no.disabled = false; (title ?? x).focus(); }
    };
    box.replaceChildren(f);
    change.hidden = true;
    (title ?? x).focus();
  };
  read();
  change.onclick = write;
  const facts = [v.at ? `${v.current ? 'since ' : ''}${day(v.at)}` : '', ratingText(v)].filter(Boolean).join(' · ');
  return el('li', {}, given(v) || !v.id ? el('strong', { textContent: versionShort(v) }) : '', v.id ? el(given(v) ? 'span' : 'strong', { className: 'which' }, codeId(v.id, what(v))) : '',
    v.current ? el('span', { className: 'tag now', textContent: 'Current' }) : '', save && v.key ? change : '',
    facts || v.source ? el('p', { className: 'muted' }, facts, v.source ? [facts ? ' · ' : '', el('a', { href: v.source, target: '_blank', rel: 'nofollow ugc noopener', textContent: 'Source ↗' })] : '') : '', box);
}

/** A bot's versions, the one that plays now first. save(v, note, name): for its author alone; gives what went wrong, or ''.
 * most, longest: the characters of a note and of a name. */
export function versionHistory(versions, save = null, most = 300, longest = 30) {
  if (!versions?.length) return [];
  const rows = versions.map((v) => entry(v, save, most, longest)), older = rows.slice(SHOWN);
  return [el('h3', { textContent: 'Version history' }), el('ul', { className: 'versions' }, ...rows.slice(0, SHOWN)),
    older.length ? el('details', { className: 'older' }, el('summary', { textContent: `${older.length} older` }), el('ul', { className: 'versions' }, ...older)) : ''].filter(Boolean);
}

// What the league's rules (server/league_needs.py) come to for one bot. r: its rating or its league page; m: what only its author is told ("updates", "warn").
/** "A League: 8 more rated games, then get verified.", or "". */
export const needsText = (r) => (r?.needs ? `${r.needs.league}: ${r.needs.steps.join(', then ')}.` : '');
/** How a bot that played too little gets its league back, or "". */
export const backText = (r) => (r?.back ? `Inactive. After ${r.back} more rated game${r.back > 1 ? 's' : ''} it has a league again.` : '');
export const warnText = (m) => (m?.warn ? `Keep it online: without ${m.warn[0]} more rated game${m.warn[0] > 1 ? 's' : ''} in the next ${m.warn[1]} days it becomes inactive and loses its league.` : '');
/** "A League: 1 of 2 updates left this season.", or "". */
export const updatesText = (m) => {
  const u = m?.updates;
  if (!u) return '';
  return u.per === 'week' ? `${u.league}: one update every 7 days${u.left ? '' : ', and it had one'}.` : `${u.league}: ${u.left} of ${u.most} update${u.most > 1 ? 's' : ''} left this season.`;
};
/** What an update does, to read before confirming it. */
export const updateText = (m) => (m?.updates ? `${updatesText(m)} ${m.updates.left ? '' : 'Another one now moves it down a league until next season. '}After an update it plays 6 placement games.` : '');
