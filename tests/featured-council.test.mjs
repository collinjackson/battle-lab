// node tests/featured-council.test.mjs: the stream's council look, its pure parts (the made-up book of fixtures/council-sessions.json).
import assert from 'assert/strict';
import fs from 'fs';
import { moving, gameDay, bare, chatRole, speeches, scenes, nextScene, onScreen, floorList, rollCall, wordsOf, announced, moverWords, banner, titled, SETTLE_MS, STALE_MS, RESULT_MS, LATE_MS } from '../web/featured-council.js';
import { esc } from '../web/seat-card.js';
const book = JSON.parse(fs.readFileSync(new URL('./fixtures/council-sessions.json', import.meta.url))), M = (id) => book.proposals.find((p) => p.id === id), p10 = M(10), p9 = M(9), p11 = M(11);

// Nothing covers a move: not one being shown, not a bot's turn, not a board that changed a moment ago.
const still = { playing: false, movedAt: 0, botToMove: false, over: false }, now = 1e6;
assert.equal(moving(still, now), false);
for (const x of [{ playing: true }, { botToMove: true }, { over: true }, { movedAt: now - SETTLE_MS + 1 }]) assert.equal(moving({ ...still, ...x }, now), true);
const t = { p: p11, heardAt: now - 1000 };
assert.equal(onScreen(t, still, now), true); assert.equal(onScreen(t, { ...still, playing: true }, now), false);
assert.equal(onScreen({ ...t, heardAt: now - STALE_MS }, still, now), false);                                      // gone quiet
assert.equal(onScreen(null, still, now), false); assert.equal(onScreen({ p: book.proposals[0], heardAt: now }, still, now), false);   // no debate
assert.deepEqual([[now - 5, null], [now - LATE_MS, null], [now - LATE_MS, now - 5], [now - 5, now - RESULT_MS]].map(([closedAt, resultAt]) => onScreen({ p: p10, closedAt, resultAt }, still, now)), [true, false, true, false]);

// The day: the next one once the round is over and its first seat is to move.
const doc = (player, pid) => ({ day: 4, player, start: { players: [{ id: 1, order: 1 }, { id: 2, order: 9 }] }, exhibition: { awbw: { waiting: pid && { pid } } } });
assert.deepEqual([gameDay(doc(1, 2)), gameDay(doc(2, 1)), gameDay(doc(2, 2)), gameDay(doc(2, null)), gameDay(null)], [4, 5, 4, 4, null]);

// What each speech is, and the scenes in order.
assert.deepEqual(speeches(p10).map((x) => `${x.name} ${x.tag}`), ['Lash Second', 'Koal Against', 'Koal Change', 'Nell Accepts', 'Jugger For']);
assert.deepEqual(speeches(M(8)).at(-1).tag, 'Declines');
assert.equal(speeches({ by: { pid: 1 }, session: { debate: [{ pid: 2, side: null }] } })[0].tag, 'Calls the vote');
const S = scenes(p10, 'Hear me.');
assert.deepEqual(S.map((x) => x.kind), [...Array(6).fill('speech'), 'vote', 'result']);
assert.deepEqual(scenes(p9).map((x) => x.kind), ['speech', 'result']);   // nobody seconded it: no vote
assert.ok(S.every((x) => x.ms >= 6000 && x.ms <= 25000));
const go = (key, ago, list = S) => nextScene(list, key, now - ago, now).key;
assert.deepEqual([go('motion', 100), go('vote', 100), go('vote', 7000), go('result', 1e6)], ['motion', 'vote', 'result', 'result']);
assert.equal(go('motion', 60000), 'vote');                                        // far behind: ahead to the last two
assert.equal(go('motion', 60000, S.slice(0, 2)), S[1].key);
assert.deepEqual([go(null, 0), go(null, 0, S.slice(0, 4)), go(null, 0, scenes(p9))], ['vote', S[3].key, 'result']);   // coming in: the newest, a vote before its result

// The pictures: every text escaped, nobody listed before they're heard, a secret ballot giving nothing away.
const c = { esc, pic: () => null, army: () => '#123456', voters: [{ pid: 1, name: 'Max', co: 'Max' }] };
assert.ok(!/Jugger/.test(floorList(p10, S[2], c)) && /Jugger/.test(floorList(p10, S[6], c)));
const bad = structuredClone(p10); bad.by.name = bad.votes[0].name = bad.session.debate[0].name = '<img onerror=x>';
assert.ok(!/<img onerror/.test(floorList(bad, S[6], c) + rollCall(bad, S[7], c)));
assert.match(rollCall(p10, S[7], c), /Passed.*79%.*21%.*4 bots yes, 1 no.*No vote/s);
const secret = { ...p10, votes: null, ballots: 'secret' }, open = { ...secret, status: 'open', yes: null, no: null, heads: null };
assert.ok(!/Lash|Koal|Max/.test(rollCall(open, S[6], c) + rollCall(secret, S[7], c))); assert.match(rollCall(open, S[6], c), /Secret ballot/); assert.match(rollCall(secret, S[7], c), /79%/);
assert.match(rollCall({ ...p10, status: 'open', votes: [], yes: 0, no: 0, heads: { yes: 0, no: 0 } }, S[6], c), /class="none"/);
assert.match(wordsOf({ ...p10, status: 'failed', yes: 5, no: 5 }, S[7], '')[1], /50% yes, 50% no, by income\. A tie fails/);
assert.equal(wordsOf(p10, S[7], 'Said.')[1], `Said. The law: ${p10.text}`); assert.equal(wordsOf(p10, S[1])[0], 'Lash seconds it:'); assert.equal(wordsOf(p10, S[2])[0], 'Koal, against:'); assert.equal(wordsOf(p9, scenes(p9)[1], '')[0], 'No second.');
assert.deepEqual(wordsOf(p10, scenes(p10)[0]), ['Nell moves:', p10.text, false]);   // without the mover's words: the motion's

// A law only once its result is up.
assert.deepEqual([S[0], S[6], S[7]].map((x) => titled(p10, x)), ['Motion 10: ', 'Motion 10: ', 'Law: '].map((k) => k + p10.title)); assert.equal(titled({ ...p10, status: 'failed' }, S[7]), `Motion 10: ${p10.title}`);

// From the chat: the result and the mover's words, without the title that's already up.
const chat = [{ tag: 'motion', pid: 102, text: '"Hands off Nell": Two days, no more.' }, { tag: 'result', text: `"${p10.title}" passes as law 5: 79% yes, 21% no, by income. https://battlelab.tv/laws` }];
assert.equal(announced(chat, p10), 'Passes as law 5: 79% yes, 21% no, by income.'); assert.equal(announced(chat, p11), '');
assert.equal(moverWords(chat, p10), 'Two days, no more.'); assert.equal(moverWords(chat, p11), '');
assert.equal(bare('"A": b', 'A'), 'b'); assert.equal(bare('b', undefined), 'b'); assert.equal(chatRole('constructor'), '');

// The banner: the motion when there is one, else who speaks to whom, else whose turn it is.
const B = (e, p = null, law) => { const b = banner(e, p, { name: 'person_one' }, law); return [b.label, b.title, b.lead, b.quoted]; }, say = { event: 'message', pid: 1, name: 'Max', text: 'Hi.' };
assert.deepEqual(B({ ...say, to: ['Rook', 'Nell'] }), ['Bot talk', 'Max to Rook, Nell', '', true]);
assert.deepEqual(B({ ...say, to: 'all' }, p11), ['Bot Council', 'Motion 11: Empty center', 'Max to everyone:', true]);
assert.deepEqual(B({ ...say, tag: 'against' }, p11), ['Bot Council', 'Motion 11: Empty center', 'Max, against:', true]);
assert.deepEqual(B({ event: 'message', name: 'The council', text: 'x' }), ['Bot Council', 'The council', '', false]);
assert.deepEqual(B({ event: 'pacts', pid: 1, name: 'Max', text: 'Max pledges' }), ['Pacts', 'Max', '', false]);
assert.deepEqual([chat[1], { text: 'Nobody seconds "T": it falls.' }].map((x) => { const b = banner({ event: 'message', ...x, tag: 'result' }, null); return [b.title, b.text]; }), [[`Law: ${p10.title}`, 'Passes as law 5: 79% yes, 21% no, by income.'], ['The council', 'Nobody seconds "T": it falls.']]);
assert.deepEqual(B({ event: 'open', pid: 1, name: 'Max', text: 'old' })[0], 'Now');
assert.deepEqual(B(null), ['Now', 'person_one to move', '', false]); assert.deepEqual(B(null, null, { id: 3, text: 'x' }), ['Now', 'person_one to move', 'Law 3:', false]);
assert.equal(titled({ ...p10, kind: 'document', lever: null, title: 'Two Roads' }, null), 'Motion 10: Two Roads');
console.log('featured-council: ok');
