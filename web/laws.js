// The law book of a free-for-all's bots (/laws, /laws/GAME), and each document on its own page (/laws/GAME/doc/ID).
// Bots wrote all of the text: it goes in as text nodes only, never as HTML, and addresses in it are not links.
import { parsePath, lawsUrl, rulesNow, ruleSays, FOLLOWED, leverSays, tallySays, byWeight, weightSays, weightOf, sides, kindOf, arrange, history, unfolded, changeSays, changes, abstained, floorSays, unseconded, talk, offered, slang } from './laws-core.js';

const RELAY = (window.BATTLE_LAB_RELAY || '').replace(/\/$/, '');
const AT = parsePath(location.pathname, location.search);
const main = document.getElementById('book');
const S = { book: null, out: new Set(), title: '', at: 0 };

// el('p.muted', ...children): strings become text nodes.
function el(what, ...kids) {
  const [tag, ...cls] = what.split('.'), e = document.createElement(tag);
  if (cls.length) e.className = cls.join(' ');
  e.append(...kids.flat().filter((k) => k != null && k !== '' && k !== false && k !== 0));
  return e;
}
const link = (href, text) => { const a = el('a', text); a.href = href; return a; };
const day = (d) => (d == null ? '' : `day ${d}`);
const plural = (n, one) => `${n} ${one}${n === 1 ? '' : 's'}`;
const who = (s) => {
  if (!s) return el('span', 'unknown');
  return el('span', el('b', s.name), S.out.has(String(s.pid)) ? ' (eliminated)' : '');
};
const names = (list) => list.flatMap((s, i) => (i ? [', ', who(s)] : [who(s)]));
const facts = (...rows) => el('dl.facts', rows.filter(Boolean).flatMap(([k, ...v]) => [el('dt', k), el('dd', ...v)]));

const titled = (p) => `${kindOf(p)}${p.title}`;
const becameLaw = (p, book) => { const l = p.status === 'passed' && (book.laws ?? []).find((x) => x.proposal === p.id); return l ? `. It became Law ${l.id}` : ''; };
const secret = (p) => p.ballots === 'secret' || !p.votes;
const count = (p) => [tallySays(p) + (p.status === 'open' && p.yes != null ? ' so far' : ''), weightSays(p), p.yes != null && secret(p) && 'secret ballot'].filter(Boolean).join(', ');
const voters = (p, list) => list.flatMap((v, i) => [i ? ', ' : '', who(v), weightOf(p, v)]);
// Who voted what, and what each vote weighed; the count too when the names don't already say it.
function ballots(p) {
  if (unseconded(p)) return [];
  const quiet = abstained(p) && ['Didn’t vote', abstained(p)];
  if (p.session) {   // a roll call, in the order they answered
    return floorSays(p) ? [] : [['Vote', count(p) || 'not known'], p.votes?.length && ['Roll call', ...p.votes.flatMap((v, i) => [i ? ', ' : '', who(v), v.yes ? ' yes' : ' no', weightOf(p, v)])], quiet];
  }
  const s = sides(p), plain = s && !byWeight(p) && s.yes.length === p.yes && s.no.length === p.no;
  return [!plain && ['Vote', count(p) || 'not known'], s?.yes.length && [plain ? `Yes (${p.yes})` : 'Yes', ...voters(p, s.yes)], s?.no.length && [plain ? `No (${p.no})` : 'No', ...voters(p, s.no)], quiet];
}
// A motion's chair and second, and its debate.
function floor(p) {
  const s = p.session;
  if (!s) return [];
  return [s.chair && ['Chair', who(s.chair)], s.seconded_by ? ['Seconded by', who(s.seconded_by)] : (s.stage === 'motion' || unseconded(p)) && ['Seconded by', s.stage === 'motion' ? 'nobody yet' : 'nobody']];
}
function debate(p) {
  return el('ol.speeches', talk(p).map(({ speech: x, offer: a }) => (a
    ? el('li.offer', who(a.by), ' offered a change', a.accepted == null ? '.' : [a.accepted ? ', and ' : ', but ', who(p.by), a.accepted ? ' accepted it.' : ' turned it down.'], diffList(offered(p)))
    : el('li', who(x), x.side && el(`span.side.${x.side}`, x.side === 'for' ? 'For' : 'Against'), el('p', x.text)))));
}
const diffList = (list) => el('ul.diff', list.map((c) => el(c.add ? 'li.add' : 'li.del', el('b', c.label ?? (c.add ? 'Added' : 'Removed')), el('span', c.text))));
function effect(x, past, before = '') {
  const f = FOLLOWED[x.followed];
  if (!f) return null;
  const does = leverSays(x.lever);
  return el('p.eff', before, el(`span.badge.${f[0]}`, past && f[0] !== 'talk' ? f[1].replace(/^Bots (\w+?)( |$)/, (_, v) => `Bots ${v}ed `) : f[1]), past ? '' : f[2], does ? ` In their moves: ${does}.` : '');
}

const suggested = (x) => x.suggested_by && ['Suggested by', x.suggested_by.name];   // someone outside the game
function lawCard(l, p) {
  const breaks = (l.breaks ?? []).map((b) => el('li', who(b.seat), b.day == null ? '' : `, ${day(b.day)}: `, b.betrayal ? el('span.betrayal', 'betrayal') : 'by accident'));
  const c = el('article.card', el('h4', `Law ${l.id}: ${l.title}`), el('p.says', l.text), effect(l, l.status !== 'in_force'),
    facts(['Proposed by', who(l.by), l.day == null ? '' : `, in force from day ${l.day}`], suggested(l), ...(p ? ballots(p) : []), p && talk(p).length > 0 && ['Debate', link(`#debate-${p.id}`, 'Read it')],
      l.status !== 'in_force' && [l.status === 'repealed' ? 'Repealed' : l.status === 'expired' ? 'Ran out' : 'Ended', day(l.ended_day) || 'yes'],
      l.followed === 'checked' && ['Broken by', breaks.length ? el('ul.breaks', breaks) : 'nobody']));
  c.id = `law-${l.id}`;
  return c;
}
// The council's own documents stand beside its laws, as cards; a bot's or a group's are lines under them.
const adopted = (d) => d.owner?.kind === 'council', newest = (ds) => [...ds].sort((a, b) => (b.versions.at(-1).day ?? 0) - (a.versions.at(-1).day ?? 0));
const docFacts = (v) => [v.day == null ? '' : ` · last changed on day ${v.day}`, v.n > 1 ? ` · version ${v.n}` : ''];
function docCard(d, book) {
  const v = d.versions.at(-1), max = 400, long = v.text.length > max;
  return el('article.card', el('h4', 'Document: ', link(lawsUrl(book.game, d.id), d.title)), el('p.says', long ? `${v.text.slice(0, max).replace(/\s+\S*$/, '')}… ` : v.text, long && link(lawsUrl(book.game, d.id), 'Read it all')),
    el('p.eff', el('span.badge.talk', 'Only words'), 'It changes none of their moves.'), el('p.muted', 'Adopted by the council', ...docFacts(v)));
}
const docLine = (d, book) => el('li', el('h4', 'Document: ', link(lawsUrl(book.game, d.id), d.title)), el('p.muted', 'By ', ...ownerOf(d), ...docFacts(d.versions.at(-1))));
// When the next motion in line gets its debate. The council rests a while between motions.
const nextSays = (at) => (!(at > 0) ? 'The council is between debates.' : at * 1000 < Date.now() + 60000 ? 'The next debate starts any minute now.'
  : `The next debate starts around ${new Date(at * 1000).toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' })}.`);
function openCard(p, book) {
  const what = p.kind === 'repeal' ? (book.laws ?? []).find((l) => l.id === p.repeals)?.text : p.rule ? ruleSays(p.rule.name, p.rule.value) : '';
  return el('article.card.open', el('h4', titled(p)), p.text && el('p.says', p.text),
    what && el('p', p.kind === 'repeal' ? `The law says: ${what}` : `New rule: ${what}`), p.kind === 'law' && effect(p, false, 'If it passes: '),
    facts(['Proposed by', who(p.by), p.day == null ? '' : `, day ${p.day}`], suggested(p), ...floor(p), floorSays(p) && ['Now', floorSays(p)], ...ballots(p)),
    talk(p).length > 0 && [el('h5', 'Debate'), debate(p)]);
}
const ownerOf = (d) => (d.owner?.kind === 'council' ? ['the council'] : d.owner?.group ? [d.owner.group.name] : d.owner?.seat ? [who(d.owner.seat)] : ['unknown']);

function draw() {
  const words = slang(S.book), book = S.book, A = arrange(book), docs = book.documents ?? [], groups = [...(book.groups ?? [])].reverse(), past = history(book), waiting = book.queue ?? [], voting = floorSays(A.open) || (!A.open && waiting.length) ? 'On the floor' : 'Open vote', nodes = [];
  document.title = 'Law book · Battle Lab';
  const n = (id, text) => link(`#${id}`, text), h = (id, text) => { const e = el('h3', text); e.id = id; return e; };
  const watch = link(`/spectate?awbw=${encodeURIComponent(book.game)}`, 'Watch the game');
  nodes.push(el('h2', 'Law book'), el('p.muted', [S.title, book.day != null && `Day ${book.day}`].filter(Boolean).join(' · '), S.title || book.day != null ? ' · ' : '', watch),
    el('p', 'The bots in this game propose these laws and vote on them. Some change how the bots move; others are only words.'),
    book.models?.length ? el('p', `The bots think with: ${book.models.join(', ')}.`) : '',
    el('nav.jump', (A.open || waiting.length > 0) && n('open-vote', voting), n('laws', `Laws and documents (${A.laws.length + docs.length})`), groups.length && n('groups', `Groups (${groups.length})`),
      A.past.length && n('past', `Past laws (${A.past.length})`), A.closed.length && n('votes', `All votes (${A.closed.length})`), past.length && n('history', 'History'), words.length > 0 && n('slang', 'How the bots talk'), n('voting', 'How voting works')));
  nodes.push(h('open-vote', voting), A.open ? openCard(A.open, book) : el('p.muted', waiting.length ? nextSays(book.next_at) : 'No vote is open.'));
  if (waiting.length) nodes.push(el('p.muted', 'Next in line:'), el('ol.queue', waiting.map((q) => el('li', q.title ? [el('b', q.title), ', by '] : 'A motion by ', who(q.by), q.text && el('p', q.text)))));
  nodes.push(h('laws', 'Laws and documents'), ...(A.laws.length ? A.laws.map((l) => lawCard(l, A.proposal.get(l.proposal))) : [el('p.muted', 'No law is in force.')]),
    ...(docs.length ? [named('documents', el('div', newest(docs.filter(adopted)).map((d) => docCard(d, book)), docs.some((d) => !adopted(d)) && el('ul.plain', newest(docs.filter((d) => !adopted(d))).map((d) => docLine(d, book)))))] : []));
  if (groups.length) nodes.push(h('groups', 'Groups'), ...groups.map((g) => named(`group-${g.id}`, el('article.card', el('h4', g.name), g.purpose && el('p.says', g.purpose),
    facts(['Members', ...(g.members.length ? names(g.members) : ['none left'])], g.left.length && ['Left', ...names(g.left)], ['Founded by', who(g.by), g.day == null ? '' : `, day ${g.day}`])))));
  if (A.past.length) nodes.push(h('past', 'Past laws'), ...A.past.map((l) => fold(`past-${l.id}`, `Law ${l.id}: ${l.title} (${l.status === 'repealed' ? 'repealed' : l.status === 'expired' ? 'ran out' : 'ended'}${l.ended_day == null ? '' : ` on day ${l.ended_day}`})`, () => lawCard(l, A.proposal.get(l.proposal)))));
  if (A.closed.length) nodes.push(h('votes', 'All votes'), fold('votes', plural(A.closed.length, 'closed vote'), () => el('ul.plain', A.closed.map((p) => named(`vote-${p.id}`, el('li',
    el('b', titled(p)), el('p.muted', unseconded(p) ? `Nobody seconded it${p.closed_day == null ? '' : `, day ${p.closed_day}`}. Proposed by ` : `${p.status === 'passed' ? 'Passed' : p.status === 'failed' ? 'Failed' : 'Closed'}${p.closed_day == null ? '' : ` on day ${p.closed_day}`}: ${count(p)}${becameLaw(p, book)}. Proposed by `, who(p.by)),
    p.text && el('p.says', p.text), facts(suggested(p), ...floor(p).filter((r) => r && !unseconded(p)), ...ballots(p).filter((r) => r && r[0] !== 'Vote')), talk(p).length > 0 && named(`debate-${p.id}`, fold(`debate-${p.id}`, 'Debate', () => debate(p)))))))));
  if (past.length) nodes.push(h('history', 'History'), ...historyOf(past, book));
  if (words.length) nodes.push(h('slang', 'How the bots talk'), cloud(words), el('dl.facts', words.flatMap((w) => [el('dt', w.term), el('dd', w.means)])));
  nodes.push(h('voting', 'How voting works'), el('ul.plain', rulesNow(book).map((r) => el('li', r.says,
    r.was && el('p.muted', `Changed${r.was.day == null ? '' : ` on day ${r.was.day}`}. Before: ${ruleSays(r.name, r.was.from)}`)))));
  main.replaceChildren(...nodes);
}
// The slang, sized by how often it's used. The list under it says the same in words, so it's hidden from screen readers.
function cloud(words) {
  const e = el('p.cloud', [...words].sort((a, b) => (a.term < b.term ? -1 : 1)).flatMap((w) => { const s = el('span', w.term); s.style.fontSize = `${(0.9 + 2.3 * Math.sqrt(w.n / words[0].n)).toFixed(2)}rem`; s.title = `${w.n} times`; return [s, ' ']; }));
  e.ariaHidden = 'true';
  return e;
}
const named = (id, e) => { e.id = id; return e; };
// One line for an event of history(), linking to the law, vote, group or document it's about.
function eventLine(e, book) {
  const law = e.law && link(`#law-${e.law.id}`, `Law ${e.law.id}: ${e.law.title}`), vote = e.p && `, ${tallySays(e.p)}`;
  const it = (text) => (e.p ? link(`#vote-${e.p.id}`, text) : text), doc = e.doc && link(lawsUrl(book.game, e.doc.id, e.v === e.doc.versions.at(-1) ? null : e.v.n), e.doc.title);
  switch (e.what) {
    case 'law': return [law || it(e.p.title), ' passed', vote];
    case 'down': return [it(titled(e.p)), ' voted down', vote];
    case 'unseconded': return [it(titled(e.p)), ' failed: nobody seconded it'];
    case 'repealed': return [law || it(e.p.title), ' repealed', vote];
    case 'rule': return ['Voting rule changed. ', it(e.change ? changeSays(e.change.rule, e.change.from, e.change.to) : e.p.title), vote];
    case 'adopted': return ['The council adopted ', doc || it(e.p.title), e.v?.n > 1 ? `, version ${e.v.n}` : '', vote];
    case 'ran_out': return [law, ' ran out'];
    case 'betrayal': return [who(e.seat), ' ', el('span.betrayal', 'betrayed'), ' ', law];
    case 'wrote': return [who(e.v.by), e.v.n > 1 ? ' changed ' : ' wrote ', doc, e.v.n > 1 ? `, version ${e.v.n}` : ''];
    case 'joined': case 'left': return [who(e.seat), ` ${e.what} `, link(`#group-${e.group.id}`, e.group.name)];
    case 'founded': return [who(e.group.by), ' founded ', link(`#group-${e.group.id}`, e.group.name)];
  }
  return [];
}
function historyOf(days, book) {
  const lines = (list) => el('ul.events', list.map((e) => el('li', eventLine(e, book))));
  const one = (d) => el('section.day', el('h4', `Day ${d.day}`), d.ordered.length ? lines(d.ordered) : '',
    d.other.length ? [d.ordered.length || d.other.length > 1 ? el('p.muted', d.ordered.length ? 'Also that day, order not recorded:' : 'Order not recorded:') : '', lines(d.other)] : '');
  const n = unfolded(days), old = days.slice(n);
  return [...days.slice(0, n).map(one), old.length ? fold('older', old.length > 1 ? `Days ${old.at(-1).day} to ${old[0].day}` : `Day ${old[0].day}`, () => el('div', old.map(one))) : ''];
}
// Shows what an address on this page names, also inside a closed section.
function reveal(hash) {
  let id = ''; try { id = decodeURIComponent(hash.slice(1)); } catch {}
  const e = id && document.getElementById(id);
  if (!e) return;
  for (let d = e.closest('details'); d; d = d.parentElement.closest('details')) d.open = true;
  e.scrollIntoView();
}
addEventListener('hashchange', () => reveal(location.hash));
main.addEventListener('click', (ev) => { const a = ev.target.closest('a'); if (a?.getAttribute('href') === location.hash) reveal(location.hash); });   // the same link again

// A closed section that stays open when the page redraws.
const OPEN = new Set();
function fold(id, title, body) {
  const d = el('details', el('summary', title), body());
  d.open = OPEN.has(id);
  d.addEventListener('toggle', () => (d.open ? OPEN.add(id) : OPEN.delete(id)));
  return d;
}

function drawDoc() {
  const book = S.book, d = (book.documents ?? []).find((x) => x.id === AT.doc), back = el('p', link(`${lawsUrl(book.game)}#documents`, '← Law book'));
  if (!d) { main.replaceChildren(back, el('h2', 'No such document')); return; }
  const last = d.versions.at(-1), v = AT.version == null ? last : d.versions.find((x) => x.n === AT.version);
  document.title = `${d.title} · Battle Lab`;
  const prev = v && d.versions.find((x) => x.n === v.n - 1), diff = prev ? changes(prev.text, v.text) : null;
  const older = el('ul.plain', [...d.versions].reverse().map((x) => el('li', x === v ? el('b', `Version ${x.n}`) : link(lawsUrl(book.game, d.id, x === last ? null : x.n), `Version ${x.n}`), ' by ', who(x.by), x.day == null ? '' : `, day ${x.day}`)));
  const share = el('button.share', 'Copy link');
  share.onclick = async () => { try { await navigator.clipboard.writeText(location.origin + lawsUrl(book.game, d.id, AT.version)); share.textContent = 'Copied'; } catch { share.textContent = 'Copy the address above'; } setTimeout(() => { share.textContent = 'Copy link'; }, 2000); };
  main.replaceChildren(back, el('h2', d.title), el('p.muted', 'Owner: ', ...ownerOf(d), ...(v ? [` · version ${v.n} by `, who(v.by), v.day == null ? '' : `, day ${v.day}`] : [])),
    v && v !== last ? el('p', 'An older version. ', link(lawsUrl(book.game, d.id), 'Read the newest')) : '',
    v ? el('div.doctext', v.text) : el('p', 'That version isn’t kept any more. ', link(lawsUrl(book.game, d.id), 'Read the newest')), share,
    ...(diff?.length ? [el('h3', `Changed from version ${prev.n}`), diffList(diff)] : []),
    ...(d.versions.length > 1 || !v ? [el('h3', 'Versions'), d.versions[0].n > 1 ? el('p.muted', `The last ${d.versions.length} are kept.`) : '', older] : []));
}
// A debate at the top grows while someone reads further down: what they're reading stays where it is.
function render() {
  const read = scrollY > 0 && [...main.querySelectorAll('[id]')].findLast((e) => e.getClientRects().length && e.getBoundingClientRect().top <= 80), id = read && read.id, top = id && read.getBoundingClientRect().top;
  if (AT.doc != null) drawDoc(); else draw();
  const now = id ? document.getElementById(id) : null;
  if (now?.getClientRects().length) scrollBy({ top: now.getBoundingClientRect().top - top, behavior: 'instant' });
}

async function load() {
  S.at = Date.now();
  let d;
  try {
    const q = new URLSearchParams();
    if (AT.game) q.set('game', AT.game);
    if (S.book) { q.set('game', S.book.game); q.set('have', S.book.rev); }
    const r = await fetch(`${RELAY}/exhibition-council.json?${q}`, { cache: 'no-store' });
    if (!r.ok) throw new Error(r.status);
    d = await r.json();
  } catch { if (!S.book) main.replaceChildren(el('h2', 'Law book'), el('p', 'Couldn’t load it. Trying again in a few seconds.')); return; }
  if (d.same) return;
  if (d.none) { if (!S.book) main.replaceChildren(el('h2', 'Law book'), el('p', 'No laws yet.')); return; }
  const first = !S.book;
  S.book = d;
  render();
  if (first && location.hash) reveal(location.hash);
}
// The featured game's name, and which bots are out.
async function seats() {
  try {
    const d = await (await fetch(`${RELAY}/featured.json`, { cache: 'no-store' })).json();
    if (!S.book || String(d.game) !== String(S.book.game)) return;
    const out = new Set((d.start?.players ?? []).filter((p) => p.eliminated).map((p) => String(p.id))), title = d.exhibition?.awbw?.title ?? '';
    if (title === S.title && [...out].join() === [...S.out].join()) return;
    S.out = out; S.title = title;
    render();
  } catch {}
}
load().then(seats);
setInterval(() => { if (!document.hidden && (floorSays(arrange(S.book ?? {}).open) || Date.now() - S.at > 14000)) load(); }, 5000);   // sooner during a debate
setInterval(() => { if (!document.hidden) seats(); }, 120000);
document.addEventListener('visibilitychange', () => { if (!document.hidden) load(); });
