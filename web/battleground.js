// Battleground's live commentary (commentary.js): the relay captions the stream game's turn as it's
// played and sends each chunk's lines ahead of the board, so each appears as the board reaches its
// move. Never in a fog game.
import { ARMY, codeOf, RELAY } from './lab.js';
import { commentary, linesFrom } from './commentary.js';

const $ = (id) => document.getElementById(id);
const B = { countries: {}, steps: new Map(), docs: new Map() };   // the stream game's armies; each turn's steps (for the tiles) and boards (for the reel)
const armyOfPid = (pid) => ARMY[codeOf(pid, B.countries?.[pid])] ?? 'var(--muted)';
// The reel: the turn's own board with the relay's lines on it as captions, the shots they were
// written for picked (libaw's story.js), else the turn's last few notable moves.
let story = null;
const shotsOf = (doc) => (story ??= import('/libaw/web/js/story.js')).then((m) => m.shots(doc));
async function reelDoc(card) {
  const doc = B.docs.get(card.turn);
  if (!doc || String(doc.game ?? card.game) !== String(card.game)) return null;
  const captions = Object.fromEntries(Object.entries(card.lines ?? {}).filter(([, v]) => typeof v === 'string'));
  let pick = [];
  try { pick = (await shotsOf(doc)).filter((sh) => (sh.to - 1) in captions).map((sh) => sh.from); } catch {}
  return { ...doc, captions, speakers: card.speakers ?? {}, pick };
}
// The turn on the board so far: its steps up to where the board is, and the lines said by then.
async function soFar(card, upto) {
  const doc = B.docs.get(card.turn) ?? (B.live?.turn === card.turn ? B.live : null);
  if (!doc?.start || !doc.steps?.length) return null;
  const steps = upto == null ? doc.steps : doc.steps.slice(0, upto);
  if (!steps.length) return null;
  const captions = Object.fromEntries(Object.entries(card.lines ?? {}).filter(([k, v]) => typeof v === 'string' && Number(k) < steps.length));
  const cut = { ...doc, steps, captions, speakers: card.speakers ?? {} };
  let pick = [];
  try { pick = (await shotsOf(cut)).filter((sh) => (sh.to - 1) in captions).map((sh) => sh.from); } catch {}
  return { ...cut, pick };
}
const worth = (c) => Object.keys(c.lines ?? {}).length > 0
  && (B.docs.get(c.turn)?.steps ?? []).some((st) => st.type === 'fire' || st.type === 'power');
const cast = commentary({ prefix: 'b', sub: (c) => c.co ?? '', lines: (c) => linesFrom(c.lines, c.speakers, B.steps.get(c.turn)), armyOfPid,
  reel: { doc: reelDoc, worth, soFar } });
const empty = (text) => { $('bempty').textContent = text; };
function onBoard(b) {
  if (!b || b.none) return;
  if (b.fog) { cast.newGame(`fog-${b.game}`); empty('No commentary in fog of war: the board stays hidden while the game is on.'); return; }
  empty('The commentary starts with the next turn.');
  B.countries = b.countries ?? B.countries;
  if (cast.newGame(b.game)) { B.steps.clear(); B.docs.clear(); load(); }
  if (Number.isInteger(b.turn)) {
    B.steps.set(b.turn, b.steps ?? []);
    B.live = b;
    if (b.start && b.steps?.length) B.docs.set(b.turn, b);
    for (const t of [...B.docs.keys()].sort((x, y) => x - y).slice(0, -8)) B.docs.delete(t);
    // A turn just begun has no card from the relay yet: its lower third from the board meanwhile.
    if (!cast.has(b.turn) && b.player != null) {
      const co = b.start?.players?.find((p) => String(p.id) === String(b.player))?.co;
      cast.card({ game: b.game, turn: b.turn, day: b.day, pid: b.player, name: b.names?.[b.player], co: /^fl\u0061k$/i.test(co ?? '') ? null : co, final: false, lines: {} });
    }
    for (const t of [...B.steps.keys()].sort((x, y) => x - y).slice(0, -40)) B.steps.delete(t);
    cast.redraw(b.turn);
  }
}
function load() {
  fetch(RELAY + '/commentary.json', { cache: 'no-store' }).then((r) => r.json()).then((d) => {
    if (String(d.game) !== String(cast.game)) return;
    for (const c of d.cards ?? []) cast.card(c);
  }).catch(() => {});
}
addEventListener('lab:relay', (e) => {
  const d = e.detail;
  if (d.type === 'board') onBoard(d.board);
  if (d.type === 'commentary' && d.card) cast.card(d.card);
});
addEventListener('lab:progress', (e) => cast.progress(e.detail));
fetch(RELAY + '/board.json', { cache: 'no-store' }).then((r) => r.json()).then(onBoard).catch(() => {});
