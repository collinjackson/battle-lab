// The history of a bot's versions, for its page (server/ladder.py, lines()). Labels and notes are other people's words: they only ever become text.
import { count, day, el, versionText } from './ladder.js';

const HOW = { sealed: 'Ran on Battle Lab’s machines, its code private', open: 'Ran on Battle Lab’s machines, open source', proven: 'Random turns proven' };
const MARK = { sealed: 'Commitment (sealed)', proof: 'Commitment (proofs)', open: 'Module' };
const points = (r) => `${r[0]} ±${r[1]}`;
/** "8-6", "8-6 (1 drawn, 2 unfinished)". */
export const score = (x) => { const more = [x.drawn && `${x.drawn} drawn`, x.unfinished && `${x.unfinished} unfinished`].filter(Boolean); return `${x.won}-${x.lost}${more.length ? ` (${more.join(', ')})` : ''}`; };
/** "Rating 1500 ±220 to 1612 ±180", or what of it there is. */
export const moved = (v) => (!v.end ? '' : `Rating ${v.start ? `${points(v.start)} to ` : ''}${points(v.end)}`);

/** One line for each version, the newest first, with what its games came to. Nothing of it is typed in but the label and the note. */
export function versionHistory(log) {
  if (!log?.length) return [];
  const n = (v) => v.won + v.lost + v.drawn + v.unfinished;
  return [el('h3', { textContent: 'Version history' }), el('ul', { className: 'versions' }, ...log.map((v) => el('li', {},
    el('strong', { textContent: v.label ? versionText(v.label) : 'Version not given' }), ` · ${day(v.at)}${day(v.to) === day(v.at) ? '' : ` to ${day(v.to)}`} · ${count(n(v), 'game')}, ${score(v)}`,
    v.note ? el('p', { textContent: v.note }) : '',
    moved(v) ? el('p', { textContent: moved(v) }) : '',
    el('p', { className: 'muted', textContent: v.against.map((x) => `${x.name} ${score(x)}`).join(', ') }),
    v.commitment ? el('p', { className: 'muted' }, `${MARK[v.commitment.kind] ?? 'Commitment'} `, el('code', { textContent: v.commitment.value })) : '',
    el('p', { className: 'muted', textContent: HOW[v.how] ?? 'Reported by its author' }))))];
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
