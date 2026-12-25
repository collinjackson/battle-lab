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

// ---------- the book's history ----------
const SHORT = {
  voters: ['Votes count', { income: 'by income', property: 'by properties held', living: 'one each', everyone: 'one each, the eliminated too' }],
  majority: ['To pass', { simple: 'more yes than no', two_thirds: 'two thirds yes', unanimous: 'nobody against' }],
  ballots: ['Ballots', { public: 'public', secret: 'secret' }],
  rounds: ['A vote stays open', { 1: 'one day', 2: 'two days', 3: 'three days' }],
};
const short = (rule, v) => SHORT[rule]?.[1][v] ?? words(v);
export const changeSays = (rule, from, to) => `${SHORT[rule]?.[0] ?? words(rule)}: ${from == null ? '' : `${short(rule, from)} → `}${short(rule, to)}`;

// What happened, by day, the newest first: [{day, votes, other}]. Only what the book gives a day for: who joined or left a
// group, for one, has none. votes: one is open at a time, so their ids are the order they closed in (newest first).
// other: the rest of the day; the book doesn't say in what order.
// An event: {what, ...}: law, down, repealed, rule and adopted come from a vote (p); the others are ran_out, betrayal, wrote,
// founded, and law, repealed and rule again when the book lacks their vote.
export function history(book) {
  const days = new Map(), laws = book.laws ?? [], docs = book.documents ?? [], told = new Set();
  const add = (day, list, e) => { if (day == null) return; if (!days.has(day)) days.set(day, { day, votes: [], other: [] }); days.get(day)[list].push(e); };
  for (const p of [...(book.proposals ?? [])].sort((a, b) => a.id - b.id)) {
    const say = (what, x, thing) => { add(p.closed_day, 'votes', { what, p, ...x }); if (thing) told.add(thing); };
    if (p.status === 'failed') say('down');
    else if (p.status !== 'passed') continue;
    else if (p.kind === 'law') { const law = laws.find((l) => l.proposal === p.id); say('law', { law }, law && `law ${law.id}`); }
    else if (p.kind === 'repeal') { const law = laws.find((l) => l.id === p.repeals); say('repealed', { law }, law && `end ${law.id}`); }
    else if (p.kind === 'rule') { const c = (book.rule_changes ?? []).find((x) => x.proposal === p.id); say('rule', { change: c ?? (p.rule && { rule: p.rule.name, to: p.rule.value }) }, c); }
    else if (p.kind === 'document') {
      const doc = docs.find((d) => d.owner?.kind === 'council' && d.title === p.title), v = doc?.versions.find((x) => x.day === p.closed_day && !told.has(x));
      say('adopted', { doc: v && doc, v }, v);
    }
  }
  for (const l of laws) {
    if (!told.has(`law ${l.id}`)) add(l.day, 'other', { what: 'law', law: l });
    if (l.status === 'expired') add(l.ended_day, 'other', { what: 'ran_out', law: l });
    if (l.status === 'repealed' && !told.has(`end ${l.id}`)) add(l.ended_day, 'other', { what: 'repealed', law: l });
    for (const b of l.breaks ?? []) if (b.betrayal) add(b.day, 'other', { what: 'betrayal', law: l, seat: b.seat });
  }
  for (const c of book.rule_changes ?? []) if (!told.has(c)) add(c.day, 'other', { what: 'rule', change: c });
  for (const doc of docs) for (const v of doc.versions) if (!told.has(v)) add(v.day, 'other', { what: 'wrote', doc, v });
  for (const g of book.groups ?? []) add(g.day, 'other', { what: 'founded', group: g });
  for (const d of days.values()) d.votes.reverse();
  return [...days.values()].sort((a, b) => b.day - a.day);
}
// How many of the days to show before folding the rest: whole days, about `lines` events.
export function unfolded(days, lines = 12) {
  let n = 0, seen = 0;
  while (n < days.length && (n === 0 || seen + days[n].votes.length + days[n].other.length <= lines)) { seen += days[n].votes.length + days[n].other.length; n++; }
  return n;
}

// The lines a new version adds and removes, in the text's order: [{add, text}]. null when it's too much to compare.
export function changes(before, after, max = 1e6) {
  const lines = (t) => String(t ?? '').split('\n').map((l) => l.trimEnd()).filter(Boolean);
  let a = lines(before), b = lines(after);
  let s = 0, e = 0;
  while (s < Math.min(a.length, b.length) && a[s] === b[s]) s++;
  while (e < Math.min(a.length, b.length) - s && a.at(-1 - e) === b.at(-1 - e)) e++;
  a = a.slice(s, a.length - e); b = b.slice(s, b.length - e);
  if (a.length * b.length > max) return null;
  const n = Array.from({ length: a.length + 1 }, () => new Uint32Array(b.length + 1)), out = [];   // the longest run of lines in both, from each place on
  for (let i = a.length - 1; i >= 0; i--) for (let j = b.length - 1; j >= 0; j--) n[i][j] = a[i] === b[j] ? n[i + 1][j + 1] + 1 : Math.max(n[i + 1][j], n[i][j + 1]);
  for (let i = 0, j = 0; i < a.length || j < b.length;) {
    if (i < a.length && j < b.length && a[i] === b[j]) { i++; j++; }
    else if (j >= b.length || (i < a.length && n[i + 1][j] >= n[i][j + 1])) out.push({ add: false, text: a[i++] });
    else out.push({ add: true, text: b[j++] });
  }
  return out;
}
