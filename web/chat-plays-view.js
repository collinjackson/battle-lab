// "Chat plays" for viewers (docs/chat-plays.md): the live game on a board to pick a move on, and the line to paste in Twitch's chat. It reads a small public file
// that the stream's page is the source of, and sends nothing. Picking needs no account: the chat beside it, or Twitch's own page, is where people are signed in.
import { $, el, showTurn, shown, newBoard, clear, header, list, clock, history } from './chat-plays-screen.js';
import { Picker, hand, say } from './chat-plays-pick.js';
import { keyOf } from './chat-plays-notation.js';

const EVERY = 2500, OLD = 60_000, CHANNEL = 'battlelabtv';
let D = null, drawn = null, picked = null, off = 0, showing = '';
/** The time on the stream machine's clock, near enough: this machine's, put right when it is far off. */
const now = () => Date.now() + off;

const picker = new Picker({ onLine: (t) => take(t, t) });
/** A line for chat. means: the action, when the line is a letter. */
function take(t, means) { picked = { line: t, means }; hand(t); }
/** Whether what was picked still counts. */
function check() {
  if (!picked || !D) return;
  const mine = D.phase === 'vote', letter = picked.line !== picked.means;
  const ok = mine && (picked.means === 'finish' || (D.position.actions.some((a) => keyOf(a) === picked.means) && (!letter || !D.options.length || D.options.some((o) => o.letter === picked.line && o.key === picked.means))));
  if (ok) return;
  $('line').classList.add('old'); $('copy').disabled = true; picked = null;
  say(mine ? 'Out of date: the position moved on.' : 'Out of date: Chat’s turn is over.');
}
function ending(r) { return r?.winner === 1 ? `${D.names[0]} wins` : r?.winner === 2 ? `${D.names[1]} wins` : r ? 'A draw' : 'Game ended'; }
// Twitch's chat beside the board where there is room; on a phone its own app or page, where people are signed in.
function chat() {
  if (!$('chat').hidden || !matchMedia('(min-width: 1100px)').matches) return;
  $('chat').hidden = false;
  $('chat').replaceChildren(el('iframe', { title: 'Twitch chat', src: `https://www.twitch.tv/embed/${CHANNEL}/chat?darkpopout&parent=${location.hostname}` }));
}
async function show(d) {
  const moved = !drawn || drawn.game !== d.game || drawn.n !== d.n || drawn.phase !== d.phase;
  if (drawn && drawn.game !== d.game) { newBoard(); picker.set(null); picked = null; }
  D = d;
  header(d.names, d.position);
  if (moved) { clear(); await showTurn(d.turn, 1e9); }
  const actions = new Map(d.position.actions.map((a) => [keyOf(a), a]));
  const options = d.options.map((o) => ({ ...o, action: actions.get(o.key) ?? null })), sig = JSON.stringify([d.n, d.phase, d.options]);
  if (moved || sig !== showing) { showing = sig; list(options, d.phase === 'vote' ? d.position : null, (o) => take(o.letter, o.key)); }
  if (moved) picker.set(d.phase === 'vote' ? d.position : null); else picker.again();
  history(d.past.map((x) => ({ ...x, who: x.bot ? 'Bot' : 'Chat' })));
  drawn = { game: d.game, n: d.n, phase: d.phase };
  $('over').hidden = d.phase !== 'over';
  if (d.phase === 'over') $('over').replaceChildren(el('b', { textContent: ending(d.result) }), ...(d.left ? [`${d.names[1]} went offline`] : []));
  check(); tick();
}
function tick() {
  if (!D) return;
  const old = now() - D.at > OLD, left = D.closes && (D.closes - now()) / 1000;
  if (old) { clock('No live game'); picker.set(null); drawn = null; D = null; return; }
  if (D.phase === 'over') clock('Game over'); else if (D.paused) clock('Paused'); else if (D.phase === 'them') clock(D.away ? `${D.names[1]} is offline` : `${D.names[1]}’s turn`);
  else if (left > 0) clock(D.options.some((o) => o.votes) ? 'Votes close' : 'Chat’s move', left, left / 45); else clock('Chat’s move');
}
let busy = false, tag = '';
async function read() {
  if (busy || document.hidden) return;
  busy = true;
  try {
    const r = await fetch('/chat-plays/live.json', { cache: 'no-cache', signal: AbortSignal.timeout(8000) });
    if (r.ok) {
      const body = await r.text(), d = JSON.parse(body), there = Date.parse(r.headers.get('date') ?? '') + 1000 * Number(r.headers.get('age') ?? 0);
      if (Math.abs(there - Date.now()) > 5000) off = there - Date.now(); else off = 0;
      if (d?.v === 1 && d.turn && d.position && now() - d.at < OLD) { $('about').hidden = true; $('host').hidden = false; chat(); if (body !== tag || !drawn) { tag = body; await show(d); } }
    }
  } catch (e) { console.warn('chat plays', e.message); } finally { busy = false; }
  if (!shown()) { $('about').hidden = false; $('host').hidden = true; }
}
document.documentElement.classList.add('viewing');
$('pick').hidden = false; $('how').hidden = true;
$('open-chat').hidden = false;
setInterval(tick, 250); setInterval(read, EVERY);
document.addEventListener('visibilitychange', read);
read();
