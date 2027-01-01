// The history of a bot's versions, for its page (server/ladder.py, profiles.py). Labels and notes are other people's words: they only ever become text.
import { codeId, count, day, el, versionText } from './ladder.js';

const SHOWN = 3;
/** What a version came to. v: one of a profile's "versions": "1771 ±74 after 50 rated games", "No rating: 2 rated games", or "" when the record doesn't say. */
export function ratingText(v) {
  const n = v.games == null ? '' : count(v.games, 'rated game');
  if (v.games === 0) return 'No rated games';
  if (v.rating) return `Rating ${v.rating[0]}${v.rating[1] ? ` ±${v.rating[1]}` : ''}${n ? ` after ${n}` : ''}`;
  return v.kept ? `No rating${n ? `: ${n}` : ''}` : n;
}
const name = (v) => (v.unnumbered ? (v.current ? 'Current version' : 'Earlier version') : v.label ? versionText(v.label) : 'Version not given');
function entry(v, save, most) {
  const box = el('div', {}), change = el('button', { type: 'button', className: 'link', textContent: v.note ? 'Edit' : 'Add a note', ariaLabel: `${v.note ? 'Edit the note' : 'Add a note'}: ${name(v)}` });
  const when = v.edited ? ['edited', v.edited] : v.written ? ['written', v.written] : null;
  const read = () => {
    box.replaceChildren(v.note ? el('p', { className: 'note' }, v.note, when ? el('small', { textContent: ` ${when[0]} ${day(when[1])}` }) : '') : '');
    change.hidden = false;
  };
  const write = () => {
    const x = el('textarea', { rows: 3, value: v.note ?? '' }), left = el('small', {}), wrong = el('p', { className: 'err', role: 'alert' });
    const no = el('button', { type: 'button', className: 'btn', textContent: 'Cancel' }), go = el('button', { type: 'submit', className: 'btn go', textContent: 'Save' });
    x.oninput = () => { const n = [...x.value.trim()].length; left.textContent = `${n} of ${most} characters`; go.disabled = n > most; };
    x.oninput();
    no.onclick = () => { read(); change.focus(); };
    const f = el('form', {}, el('label', {}, `What changed in ${v.label ? versionText(v.label) : 'this version'}? (public)`, x, left), wrong, el('div', { className: 'row' }, go, no));
    f.onsubmit = async (e) => {
      e.preventDefault();
      go.disabled = no.disabled = true;
      const why = await save(v, x.value);
      if (why) { wrong.textContent = why; go.disabled = no.disabled = false; x.focus(); }
    };
    box.replaceChildren(f);
    change.hidden = true;
    x.focus();
  };
  read();
  change.onclick = write;
  const facts = [v.at ? `${v.current ? 'since ' : ''}${day(v.at)}` : '', ratingText(v)].filter(Boolean).join(' · ');
  return el('li', {}, el('strong', { textContent: name(v) }), v.current && !v.unnumbered ? el('span', { className: 'tag now', textContent: 'Current' }) : '', el('span', { className: 'muted', textContent: facts ? ` ${facts}` : '' }), save && v.key ? change : '',
    v.id || v.release ? el('p', { className: 'muted' }, ...[v.release ? el('a', { href: v.release, target: '_blank', rel: 'nofollow ugc noopener', textContent: 'Release ↗' }) : '',
      v.id ? el('span', {}, v.kind === 'open' ? 'File ' : 'Commitment ', codeId(v.id)) : ''].filter(Boolean).flatMap((x, i) => (i ? [' · ', x] : [x]))) : '', box);
}

/** A bot's versions, the one that plays now first. save(v, text): for its author alone; gives what went wrong, or ''. most: a note's characters. */
export function versionHistory(versions, save = null, most = 300) {
  if (!versions?.length) return [];
  const rows = versions.map((v) => entry(v, save, most)), older = rows.slice(SHOWN);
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
