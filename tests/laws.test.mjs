// node tests/laws.test.mjs: the law book's pure parts (the made-up book of fixtures/council-book.json).
import assert from 'assert/strict';
import { slang } from '../web/laws-core.js';
import fs from 'fs';
import { parsePath, lawsUrl, rulesNow, ruleSays, leverSays, tallySays, byWeight, shares, weightSays, weightOf, sides, arrange, lawLine, voteText, history, unfolded, changeSays, changes, abstained, floorSays, unseconded, talk, offered } from '../web/laws-core.js';
import { EVENT_TAG, tagOf } from '../web/featured-core.js';
const book = JSON.parse(fs.readFileSync(new URL('./fixtures/council-book.json', import.meta.url)));
assert.deepEqual(parsePath('/laws'), { game: null, doc: null, version: null });
assert.deepEqual(parsePath('/laws/7/doc/2', '?v=1'), { game: '7', doc: 2, version: 1 });
assert.deepEqual(parsePath('/laws/7/doc/x', '?v=<b>'), { game: null, doc: null, version: null });
assert.equal(lawsUrl(7, 2, 1), '/laws/7/doc/2?v=1'); assert.equal(lawsUrl(7), '/laws/7'); assert.equal(lawsUrl(7, 2, null), '/laws/7/doc/2');
const A = arrange(book);
assert.deepEqual([A.laws.map((l) => l.id), A.past.map((l) => l.id), A.open.id, A.closed.length], [[4, 3, 2], [1], 8, 7]);
assert.deepEqual(arrange({}).laws, []);
const R = rulesNow(book);
assert.equal(R.length, 4); assert.equal(R[0].was.from, 'living'); assert.match(R[0].says, /^Votes count by income/); assert.equal(R[1].was, null);
assert.equal(ruleSays('voters', 'coin_flip'), 'voters: coin flip');   // a rule this page doesn't know
assert.equal(leverSays(book.laws[0].lever), 'don’t end a move in the center, through day 6');
assert.equal(leverSays(A.open.lever), 'leave the property at (4, 17) alone');
assert.equal(leverSays({ do: 'sing_songs' }), 'sing songs'); assert.equal(leverSays(null), '');
assert.equal(tallySays(A.open), '47% yes, 53% no'); assert.equal(weightSays(A.open), 'by income (2 bots yes, 1 no)'); assert.equal(weightOf(A.open, A.open.votes[0]), ' (12,000)'); assert.match(tallySays({ status: 'open', yes: null, no: null }), /^Secret/);
const one = A.proposal.get(1);   // one vote each
assert.deepEqual([byWeight(A.open), byWeight(one), byWeight({ basis: 'toString' }), tallySays(one), weightSays(one), weightOf(one, one.votes[0])], [true, false, false, '3 yes, 1 no', '', '']);
const sh = (yes, no) => shares({ yes, no })?.join();
assert.deepEqual([sh(50, 50), sh(5010, 4990), sh(9999, 1), sh(1, 99999), sh(5, 0), sh(0, 0), sh(664, 336), sh(666, 334), sh(2, 1)], ['50%,50%', '50.1%,49.9%', '99.9%,0.1%', '0.1%,99.9%', '100%,0%', undefined, '66%,34%', '66.6%,33.4%', '66.7%,33.3%']);
const sec = A.proposal.get(6);   // closed and secret: totals only
assert.deepEqual([tallySays(sec), weightSays(sec), sides(sec)], ['64% yes, 36% no', 'by income (3 bots yes, 1 no)', null]);
assert.equal(weightSays({ basis: 'income', status: 'open', yes: null, no: null, heads: null }), '');
assert.deepEqual(sides(A.open).no.map((v) => v.name), ['Jugger']); assert.equal(sides({ votes: null }), null);
assert.deepEqual(lawLine({ open: A.open }), { tag: 'Vote', count: '47% yes', title: 'Leave the island City alone' });
assert.equal(lawLine({ open: { ...one, status: 'open' } }).count, '3–1');
assert.equal(lawLine({ open: { ...A.open, yes: null } }).count, 'secret');
assert.deepEqual(lawLine({ open: null, law: A.laws[0] }), { tag: 'Law 4', count: '', title: 'Press person_one' });
assert.equal(lawLine(null), null); assert.equal(lawLine({ open: null, law: null }), null);
assert.ok(voteText({ kind: 'document', title: 'T', text: 'word\n'.repeat(400) }).length <= 211);
assert.equal(voteText({ kind: 'rule', title: 'Two thirds', text: '' }), 'Motion: Two thirds.');
assert.deepEqual(['vote', 'group', 'doc', 'other'].map((e) => EVENT_TAG[e]), ['vote', 'group', 'document', undefined]);
assert.deepEqual([{ event: 'message', tag: 'taken' }, { event: 'message', tag: 'toString' }, { event: 'message' }, { event: 'vote' }, { event: 'open', tag: 'motion' }].map(tagOf), ['accepts the change', undefined, undefined, 'vote', 'motion']);
// History: what has a day, once each, the newest first; votes in the order they closed.
const what = (days) => days.map((d) => [d.day, d.ordered.map((e) => `${e.what} ${e.p.id}`), d.other.map((e) => e.what).sort()]);
assert.deepEqual(what(history(book)), [[8, ['rule 7'], ['wrote']], [7, ['law 6'], ['ran_out', 'wrote']], [6, ['rule 5'], ['betrayal', 'wrote', 'wrote']],
  [5, ['law 4'], ['betrayal']], [4, ['rule 3'], ['founded', 'wrote']], [3, ['law 2'], []], [2, ['law 1'], []]]);
const more = structuredClone(book), P = (id, kind, status, x) => ({ id, kind, status, title: `T${id}`, closed_day: 9, yes: 2, no: 1, ...x });
more.proposals = [P(11, 'document', 'passed', { title: 'Table manners', closed_day: 7 }), P(10, 'repeal', 'passed', { repeals: 2 }), P(9, 'law', 'failed'), P(12, 'law', 'failed', { closed_day: null }), P(13, 'law', 'open', { closed_day: null }), ...more.proposals];
Object.assign(more.laws[1], { status: 'repealed', ended_day: 9 }); more.laws[2].breaks.push({ day: null, seat: null, betrayal: true }, { day: 9, seat: null, betrayal: false });
const H = history(more);
assert.deepEqual(what(H).slice(0, 3), [[9, ['repealed 10', 'down 9'], []], [8, ['rule 7'], ['wrote']], [7, ['adopted 11', 'law 6'], ['ran_out']]]);   // told once; no day, no event
assert.equal(H[2].ordered[0].v.n, 1);
assert.deepEqual(what(history({ ...book, proposals: [], documents: [], groups: [] })).map((d) => d[2]), [['rule'], ['law', 'ran_out'], ['betrayal', 'rule'], ['betrayal', 'law'], ['rule'], ['law'], ['law']]);   // the votes are missing
assert.deepEqual(history({}), []);
const dn = (n) => ({ ordered: Array(n).fill({}), other: [] });
assert.deepEqual([unfolded([]), unfolded([dn(50), dn(1)]), unfolded([dn(6), dn(6), dn(1)]), unfolded([dn(3)])], [0, 1, 2, 1]);
assert.equal(changeSays('voters', 'living', 'income'), 'Votes count: one each → by income'); assert.equal(changeSays('rounds', 1, 3), 'A vote stays open: one day → three days');
assert.equal(changeSays('mood', null, 'very_good'), 'mood: very good');
const df = (a, b) => changes(a, b)?.map((c) => (c.add ? '+' : '-') + c.text);
assert.deepEqual(df('a\nb\nc', 'a\nx\nc\nd'), ['-b', '+x', '+d']); assert.deepEqual(df('a\n\nb', 'a\nb  '), []); assert.deepEqual(df('', '<b>x</b>'), ['+<b>x</b>']);
assert.deepEqual(df('a\na', 'a\na\na'), ['+a']); assert.deepEqual(df('b\na', 'a\nb'), ['-b', '+b']); assert.equal(changes('a\n'.repeat(2000), 'b\n'.repeat(2000)), null);
// Motions debated live (the made-up book of fixtures/council-sessions.json: numbered from day 9 on).
const live = JSON.parse(fs.readFileSync(new URL('./fixtures/council-sessions.json', import.meta.url))), M = (id) => live.proposals.find((p) => p.id === id);
assert.deepEqual(rulesNow(live).map((r) => r.name), ['voters', 'majority', 'ballots', 'second', 'debate', 'amend', 'chair']);   // no "rounds"
assert.equal(changeSays('chair', 'order', 'veto'), 'The chair: only names the speakers → can veto');
assert.deepEqual([floorSays(M(11)), floorSays(M(10)), floorSays({ status: 'open' }), floorSays({ status: 'open', session: { stage: 'vote' } }), floorSays({ status: 'open', session: { stage: 'motion' } }), floorSays(null)], ['in debate', '', '', '', 'waiting for a second', '']);
assert.deepEqual([unseconded(M(9)), unseconded(M(8)), unseconded(book.proposals[0])], [true, false, false]);
const said = (p) => talk(p).map((x) => (x.offer ? 'offer' : `${x.speech.name} ${x.speech.side}`));
assert.deepEqual(said(M(10)), ['Lash for', 'Koal against', 'offer', 'Koal null', 'Nell null', 'Jugger for']);
assert.deepEqual(talk({ session: { debate: [{ side: 'for' }, { side: null }], amendment: {} } }).map((x) => !!x.offer), [false, true, false]);   // unnumbered: before the first who took no side
assert.deepEqual([talk(book.proposals[0]), offered(book.proposals[0]), offered(M(9))], [[], [], []]);
assert.deepEqual(offered(M(10)).map((c) => `${c.label} ${c.text}`), ['Before Hands off Nell: Nobody attacks Nell before day 15.', 'After Hands off Nell until day 12: Nobody attacks Nell before day 12.', 'Before In their moves: don’t attack Nell, through day 15', 'After In their moves: don’t attack Nell, through day 12']);
assert.deepEqual(offered(M(8)).map((c) => c.label), ['Motion', 'Offer']);
assert.deepEqual(offered({ kind: 'document', title: 'T', text: 'a\nb', session: { amendment: { title: 'T', text: 'a\nc', accepted: null } } }).map((c) => c.label + c.text), ['Removedb', 'Addedc']);
assert.deepEqual([abstained(M(10)), abstained(M(8)), abstained(M(9)), abstained(M(11)), abstained({ basis: 'income', status: 'passed', yes: 5, no: 1, could_vote: 9 }), abstained({ status: 'passed', yes: 2, no: 1, could_vote: 4 })], ['1 bot', '2 bots', '', '', '', '1 bot']);
const line = (e) => e.what + (e.p ? ` ${e.p.id}` : e.seat ? ` ${e.seat.name}` : ''), HL = history(live);
assert.deepEqual(HL.slice(0, 2).map((d) => [d.day, d.ordered.map(line), d.other]), [[10, ['wrote', 'betrayal Andy', 'joined Sami', 'law 10', 'unseconded 9'], []], [9, ['left Andy', 'down 8'], []]]);
assert.deepEqual(what(HL.slice(2)), what(history(book)));   // the older days as before
const mixed = history({ proposals: [{ id: 1, kind: 'law', status: 'failed', closed_day: 3 }, { id: 2, kind: 'law', status: 'failed', closed_day: 3, closed_seq: 9 }], groups: [{ id: 1, day: 3, by: { pid: 1 }, history: [{ seat: { pid: 1 }, what: 'joined', day: 3, seq: 4 }] }] })[0];
assert.deepEqual([mixed.ordered.map(line), mixed.other.map(line)], [['down 2', 'down 1'], ['founded']]);   // a day partly numbered: only the votes' order is sure
assert.deepEqual([lawLine({ open: M(11) }), lawLine({ open: { ...M(11), session: { stage: 'motion' } } }).tag, lawLine({ open: { ...M(11), session: { stage: 'vote' } } }).tag], [{ tag: 'Debate', count: '', title: 'Empty center' }, 'Motion', 'Vote']);
console.log('laws: ok');
// Slang: counted over laws, votes and documents, a repeated text once; a term used less than 3 times is left out.
const speech = 'The wolf burned my boots; its guns, guns and more guns.', cant = slang({ laws: [{ text: speech }], proposals: [{ text: speech }, { text: 'Boots stay home, and boots stay off the ground here.' }], documents: [], groups: [{ purpose: 'guns guns guns guns guns guns guns guns' }] });
assert.deepEqual(cant.map((w) => [w.term, w.n]), [['guns', 3], ['boots', 3]]);
assert.deepEqual(slang({}), []); assert.deepEqual(slang({ laws: [{ text: 'onetrickwolf onetrickwolf onetrickwolf holds.' }] }), []);
