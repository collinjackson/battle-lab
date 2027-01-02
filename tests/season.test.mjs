// node --test tests/season.test.mjs: the Arena's Season tab (web/season.js): standings rows and game
// lines, the Verified badge on sealed seats, and links only to https URLs.
import test from 'node:test';
import assert from 'node:assert/strict';
import { standingsRows, gameLine } from '../web/season.js';

const DOC = { rows: [
  { rank: 1, name: 'search-ai', title: 'Search AI', kind: 'verified', rating: 1712, pm: 180, games: 10, wins: 9, draws: 1, losses: 0, forfeits: 0 },
  { rank: 2, name: 'random', title: 'Random <b>', kind: 'open', rating: 1288, pm: 210, games: 10, wins: 0, draws: 1, losses: 9, forfeits: 1 },
] };

test('standings: rating with its uncertainty, record, Verified only on sealed seats, names escaped', () => {
  const h = standingsRows(DOC);
  assert.match(h, /FlakBot<\/b> <span class="verified"/);
  assert.match(h, /1712<small class="pm"> ±180/);
  assert.match(h, /9-1-0/);
  assert.match(h, /Random &lt;b&gt;/);
  assert.equal((h.match(/class="verified"/g) || []).length, 1);
  assert.match(standingsRows({ rows: [] }), /No games yet/);
});

test('game lines: result, replay and transcript links, voids with their reason', () => {
  const titles = { 'search-ai': 'Search AI', random: 'Random' };
  const g = { map: 'Celeste', status: 'played', winner: '1', days: 14, ranked: true, replay: 'https://x/replay?game=1',
    seats: { 1: { bot: 'search-ai', co: 'Sami' }, 2: { bot: 'random', co: 'Max' } }, transcripts: { 1: 'https://r/t/1-1.json', 2: 'javascript:alert(1)' } };
  const h = gameLine(g, titles);
  assert.match(h, /FlakBot won/);
  assert.match(h, /href="https:\/\/x\/replay\?game=1"/);
  assert.equal((h.match(/transcript</g) || []).length, 1);
  assert.doesNotMatch(h, /javascript:/);
  const v = gameLine({ ...g, status: 'void', winner: null, reason: 'died: seat VM lost', transcripts: {} }, titles);
  assert.match(v, /class="void" title="died: seat VM lost"/);
  assert.match(gameLine({ ...g, winner: null }, titles), /: draw/);
  assert.match(gameLine({ ...g, status: 'forfeit', winner: '2' }, titles), /Random won \(forfeit\)/);
});

test('a seat\'s CO with the barred name is shown; the word anywhere else is not', () => {
  const word = 'Fl' + 'ak';
  const g = { map: 'Celeste', status: 'played', winner: '1', days: 14, seats: { 1: { bot: 'a', co: word }, 2: { bot: 'b', co: word + 'Bot' } } };
  const h = gameLine(g, { a: 'Alpha', b: word + ' Beta' });
  assert.match(h, new RegExp(`<small class="co">${word}</small>`));
  assert.equal((h.match(new RegExp(word, 'gi')) || []).length, 1);
});

test('a title kept from when FlakBot was FlakBot 53 says its name now, and FlakBot 13 is another bot', () => {
  const rows = (title) => standingsRows({ rows: [{ rank: 1, name: 'x', title, kind: 'open', rating: 1, pm: 1, games: 1, wins: 1, draws: 0, losses: 0 }] });
  for (const t of ['FlakBot 53', 'FlakBot', 'Search AI']) assert.match(rows(t), /<b>FlakBot<\/b>/, t);
  assert.match(rows('FlakBot 13'), /<b>FlakBot 13<\/b>/);
  for (const t of ['FlakBot 530', 'FlakBot Pro', 'FlakIntelligence']) assert.match(rows(t), /<b><\/b>/, t);
});
