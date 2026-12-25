// The law book (laws.js) and the stream's vote line (featured-stream.js): their pure parts. Tested in tests/laws.test.mjs.
// The book is the relay's /exhibition-council.json (server/council.py). Everything in it was written by bots: plain text.

// /laws, /laws/GAME, /laws/GAME/doc/ID (and ?v=N, a version of the document).
export function parsePath(pathname, search = '') {
  const m = /^\/laws(?:\/(\d+)(?:\/doc\/(\d+))?)?\/?$/.exec(pathname) ?? [], v = new URLSearchParams(search).get('v');
  return { game: m[1] ?? null, doc: m[2] ? Number(m[2]) : null, version: /^\d+$/.test(v ?? '') ? Number(v) : null };
}
export const lawsUrl = (game, doc, version) => `/laws/${game}` + (doc != null ? `/doc/${doc}` : '') + (version != null ? `?v=${version}` : '');

const words = (s) => String(s ?? '').replace(/[_-]+/g, ' ');
const RULES = {
  voters: { income: 'Votes count by income: a living bot’s vote weighs what its properties earn a day, counted when the vote closes.', living: 'Every living bot has one vote.', everyone: 'Every bot has one vote, the eliminated too.', property: 'Votes count by properties: a living bot’s vote weighs the number it holds, counted when the vote closes.' },
  majority: { simple: 'A proposal passes with more yes than no.', two_thirds: 'A proposal passes with two thirds of the votes.', unanimous: 'A single no stops a proposal.' },
  ballots: { public: 'Everyone sees who voted what.', secret: 'Ballots are secret: only the count is shown, once the vote closes.' },
  rounds: { 1: 'A vote stays open for one day.', 2: 'A vote stays open for up to two days.', 3: 'A vote stays open for up to three days.' },
};
export const ruleSays = (name, value) => RULES[name]?.[value] ?? `${words(name)}: ${words(value)}`;
// How voting works now: [{name, says, was}] with the newest change of each rule.
export function rulesNow(book) {
  return Object.keys(RULES).filter((k) => book.rules?.[k] != null).map((k) => ({
    name: k, says: ruleSays(k, book.rules[k]), was: (book.rule_changes ?? []).filter((c) => c.rule === k).at(-1) ?? null }));
}

// What a law does to the bots' moves: [kind, badge, sentence].
export const FOLLOWED = {
  checked: ['checked', 'Bots follow it', 'They obey it when they move, unless one chooses to break it.'],
  leaning: ['leaning', 'Bots lean toward it', 'It nudges their moves. Breaks aren’t recorded.'],
  talk_only: ['talk', 'Only words', 'It changes none of their moves.'],
};
// The part of a law the moves follow, which can be narrower than its text.
export function leverSays(v) {
  if (!v) return '';
  const who = v.seat?.name ?? 'someone', at = v.property ? `the property at (${v.property.join(', ')})` : 'a property', area = `the ${words(v.area).replace(' ', '-')}`;
  const say = { no_attack: `don’t attack ${who}`, no_capture: `don’t capture ${who}’s properties`, leave: `leave ${at}${v.seat ? ` to ${who}` : ' alone'}`, avoid: `don’t end a move in ${area}`,
    hunt: `attack ${who} first`, spare: `go easy on ${who}`, hold: `hold ${area}` }[v.do] ?? words(v.do);
  return say + (v.until_day ? `, through day ${v.until_day}` : '');
}

// A vote's count: by head when each bot has one vote, else as shares of the weight cast (p.basis: what a vote weighs).
const WEIGHS = { income: 'income', property: 'properties held' };
export const byWeight = (p) => Object.hasOwn(WEIGHS, p.basis ?? '');
// [yes, no] in percent, adding up to 100; a decimal when whole numbers would hide who's ahead or that anyone disagreed.
export function shares(p) {
  const all = (p.yes ?? 0) + (p.no ?? 0);
  if (!all) return null;
  const y = 100 * p.yes / all, r = Math.round(y), fine = (r === 50 || r === 0 || r === 100 || r === 67) && Math.abs(r - y) > 1e-9;
  const yes = fine ? Math.min(99.9, Math.max(0.1, Math.round(y * 10) / 10)) : r;
  return [`${yes}%`, `${fine ? (100 - yes).toFixed(1) : 100 - yes}%`];
}
const bots = (n) => `${n} bot${n === 1 ? '' : 's'}`;
export function tallySays(p) {
  if (p.yes == null || p.no == null) return p.status === 'open' ? 'Secret ballot: the count is hidden until the vote closes' : '';
  const s = byWeight(p) ? shares(p) : null;
  return s ? `${s[0]} yes, ${s[1]} no` : `${p.yes} yes, ${p.no} no`;
}
// What the shares are of, and the count by head beside them.
export function weightSays(p) {
  if (!byWeight(p) || p.yes == null || p.no == null) return '';
  return `by ${WEIGHS[p.basis]}` + (p.heads?.yes != null && p.heads.no != null ? ` (${bots(p.heads.yes)} yes, ${p.heads.no} no)` : '');
}
export const weightOf = (p, v) => (!byWeight(p) || v.weight == null ? '' : ` (${v.weight.toLocaleString('en-US')})`);
export function sides(p) {
  return p.votes ? { yes: p.votes.filter((v) => v.yes), no: p.votes.filter((v) => !v.yes) } : null;
}
export const KINDS = { law: 'Law', repeal: 'Repeal', rule: 'Voting rule', document: 'Document' };

// The book in the page's order: laws in force (newest first), the open vote, past laws, closed votes (newest first).
export function arrange(book) {
  const laws = [...(book.laws ?? [])].reverse(), props = [...(book.proposals ?? [])].reverse();
  return { laws: laws.filter((l) => l.status === 'in_force'), past: laws.filter((l) => l.status !== 'in_force'),
    open: props.find((p) => p.status === 'open') ?? null, closed: props.filter((p) => p.status !== 'open'), proposal: new Map(props.map((p) => [p.id, p])) };
}

// The stream's one line: the open vote, else the newest law. {tag, count, title}, or null.
export function lawLine(brief) {
  const p = brief?.open, l = brief?.law;
  if (p) return { tag: 'Vote', count: p.yes == null || p.no == null ? 'secret' : byWeight(p) && shares(p) ? `${shares(p)[0]} yes` : `${p.yes}–${p.no}`, title: p.title };
  return l ? { tag: `Law ${l.id}`, count: '', title: l.title } : null;
}
// The open vote as the strip under the stream's board shows it: about three lines of text.
export function voteText(p, max = 210) {
  const kind = p.kind === 'law' || p.kind === 'document' ? `${KINDS[p.kind]}: ` : '', t = `${kind}${p.title}. ${p.text ?? ''}`.replace(/\s+/g, ' ').trim();
  return t.length <= max ? t : `${t.slice(0, max).replace(/[\s.,;:]+\S*$/, '')}…`;
}
