// The live commentary pane, shared by Battleground and the Arena. Two parts, always moving:
// - a highlight reel (libaw's reel.html in a small board of its own, labelled with its day and
//   player): the newest worthwhile turn's picked moments with their captions, from when the live
//   board has played them; with nothing newer it loops the last few worthwhile ones (or the last
//   turn of all), a brief cut between clips, so the pane is never black or empty;
// - under it, the turn on the live board: a lower third (day, player, CO), then each line as the
//   board reaches its moment (the step it was written for), with a brief mark on that tile of the
//   live board, and the turn's headline to close it.
//   const cast = commentary({ prefix, sub, lines, armyOfPid, reel: {doc(card) -> Promise<storyboard|null>, worth(card),
//                             soFar?(card, upto) -> Promise<storyboard|null>: the turn on the board up to the step it has reached} })
// With nothing finished to show yet (Battleground's turns run for minutes), the reel plays the turn
// on the board so far, never ahead of it.
//   cast.card(card)        a turn's card ({game, turn, day, pid, name, co, headline, speaker, final?, steps?})
//   cast.redraw(turn)      that turn's lines changed (lines(card) gives them now)
//   cast.newGame(game); cast.progress({game, turn, done})   (lab.js's lab:progress)
// lines(card) -> [{at: step, text, co, tile}] or null while they load. A card with final: false is
// a turn still being played: its end waits for final.
import { esc } from './lab.js';

export const tileOf = (st) => {
  if (!st) return null;
  const at = st.type === 'fire' ? st.defender?.at : st.type === 'move' ? st.path?.at(-1) : st.at ?? (st.unit ? [st.unit.x, st.unit.y] : null);
  return Array.isArray(at) && at.length === 2 && at.every(Number.isFinite) ? at : null;
};
// {step: text} and {step: CO} as lines, in step order (tiles from the turn's steps).
export const linesFrom = (captions, speakers, steps) => Object.keys(captions ?? {}).map(Number).filter((k) => k >= 0).sort((a, b) => a - b)
  .map((k) => ({ at: k, text: captions[k], co: speakers?.[k] ?? null, tile: tileOf(steps?.[k]) }));

export function commentary({ prefix, sub, lines: linesOf, armyOfPid, max = 40, reel = null }) {
  const $ = (id) => document.getElementById(prefix + id);
  const C = { game: null, cards: new Map(), on: null, done: 0, said: new Set(), fading: null, swap: false };
  const still = matchMedia('(prefers-reduced-motion: reduce)');
  const cast = $('cast');
  // The live board's frame (lab.js keeps the newest last): a soft ring on a tile for a moment.
  function markTile(at) {
    if (!at || still.matches) return;
    const f = [...document.querySelectorAll('#view-board iframe')].filter((x) => !x.classList.contains('leaving')).at(-1);
    const svg = f?.contentDocument?.querySelector('.screen svg');
    if (!svg) return;
    const T = 40, NS = 'http://www.w3.org/2000/svg', r = f.contentDocument.createElementNS(NS, 'rect');
    for (const [k, v] of Object.entries({ x: at[0] * T + 2, y: at[1] * T + 2, width: T - 4, height: T - 4, rx: 6, fill: 'none', stroke: '#ffd34d', 'stroke-width': 4, 'pointer-events': 'none' })) r.setAttribute(k, v);
    r.animate?.([{ opacity: 0 }, { opacity: 1, offset: 0.15 }, { opacity: 1, offset: 0.7 }, { opacity: 0 }], { duration: 2200, easing: 'ease-out' });
    svg.appendChild(r);
    setTimeout(() => r.remove(), 2300);
  }
  // A CO's line in the acting army's colour (another side's CO: plain), the commentator's plain.
  function lineHtml(l, card, cls = '') {
    const army = l.co && l.co === card.co ? armyOfPid(card.pid) : null;
    return `<li class="${cls}${l.co ? ' co' : ''}"${army ? ` style="--army:${army}"` : ''}>${l.co ? `<span class="who">${esc(l.co)}</span>` : ''}${esc(l.text)}</li>`;
  }
  // Only whole lines under the title: the oldest that no longer fit go (newest kept), never one cut in half.
  function fit(ol) {
    const lis = [...ol.children];
    for (let i = 0; i < lis.length - 1 && ol.scrollHeight > ol.clientHeight + 1; i++) lis[i].hidden = true;
    ol.scrollTop = ol.scrollHeight;
  }
  addEventListener('resize', () => { const ol = $('lines'); if (ol) { for (const li of ol.children) li.hidden = false; fit(ol); } });
  // Everything for the turn now on the board, drawn from scratch (cheap: a few lines).
  function draw() {
    if (C.swap) return;   // swapping turns: the new one is drawn once the old has faded
    const card = C.cards.get(C.on);
    const any = !!card || C.cards.size > 0 || P.on != null;
    $('empty').hidden = any;
    cast.hidden = !any;
    if (!card) { $('lt').hidden = true; $('lines').innerHTML = ''; return; }
    const lt = $('lt');
    lt.hidden = false;
    lt.style.setProperty('--army', armyOfPid(card.pid));
    $('lt-day').textContent = `Day ${card.day}`;
    $('lt-who').textContent = card.name ?? '';
    $('lt-sub').textContent = sub(card);
    // The turn's end: the board done with it (Arena), or a live turn's final card with the board at its last step.
    const end = card.final !== false && (C.done === Infinity || (card.steps != null && C.done >= card.steps)), lines = linesOf(card) ?? [];
    const html = [], fresh = [];
    for (const l of lines) {
      if (!(end || C.done >= l.at)) break;
      const k = `${C.game}:${C.on}:${l.at}`;
      if (!C.said.has(k)) { C.said.add(k); fresh.push(l); }
      html.push(lineHtml(l, card, fresh.includes(l) ? 'new' : ''));
    }
    // The headline closes the turn, unless it was one of the lines (then that line is the headline).
    if (end && card.headline && !lines.some((l) => l.text === card.headline)) html.push(lineHtml({ text: card.headline, co: card.speaker }, card, 'wrap'));
    const ol = $('lines');
    ol.innerHTML = html.join('');
    fit(ol);
    // Only lines reached live get a mark on the board (not a backlog drawn at once on opening).
    if (fresh.length === 1 && C.done !== Infinity) markTile(fresh[0].tile);
    lt.setAttribute('aria-label', `Now: Day ${card.day}, ${card.name}${sub(card) ? `, ${sub(card)}` : ''}`);
    // Its highlight goes to the reel once the board has played its moments (never ahead of the board).
    if (end || (card.final !== false && lines.length && C.done >= lines.at(-1).at)) offer(card, true);
    if (P.on == null && !P.busy && C.done > 0) next();
  }
  // A new turn on the board: its lower third replaces the last turn's lines (a quick cross-fade).
  function onTurn(turn) {
    if (turn === C.on) return;
    const first = C.on == null;
    const prev = C.on;
    C.on = turn; C.done = 0; C.swap = false;
    clearTimeout(C.fading);
    // Turns already played (a page just opened, or one missed): their highlights for the loop.
    const older = [...C.cards.values()].filter((c) => c.turn < turn && c.turn !== prev).sort((a, b) => a.turn - b.turn);
    for (const c of older.slice(-LOOP)) offer(c, false);
    if (prev != null && C.cards.has(prev)) offer(C.cards.get(prev), true);
    if (first || still.matches) { draw(); return; }
    $('text').classList.add('swap');
    C.swap = true;
    C.fading = setTimeout(() => { C.swap = false; draw(); $('text').classList.remove('swap'); }, 250);
  }

  // The highlight reel ------------------------------------------------------------------------
  const LOOP = 3;   // the loop goes round the last few worthwhile turns
  const P = { docs: new Map(), ring: [], fresh: [], last: null, on: null, replay: false, kind: '', blob: null, want: false, asked: new Set(), inView: true, busy: false };
  const box = $('reel'), frame = box?.querySelector('iframe');
  const key = (c) => `${c.game}:${c.turn}`;
  // A turn's highlight, made ready: fresh (just played on the board) plays next; older ones join the loop.
  function offer(card, fresh) {
    if (!reel || !box) return;
    const k = key(card);
    if (P.asked.has(k)) return;
    P.asked.add(k);
    Promise.resolve(reel.doc(card)).then((doc) => {
      if (!doc) { P.asked.delete(k); return; }
      P.docs.set(k, { doc, card });
      for (const old of [...P.docs.keys()].slice(0, -12)) if (old !== P.on && !P.ring.includes(old)) P.docs.delete(old);
      P.last = k;
      if (reel.worth(card)) {
        if (fresh) P.fresh.push(k);
        else if (!P.ring.includes(k)) { P.ring.push(k); P.ring.sort((a, b) => P.docs.get(a).card.turn - P.docs.get(b).card.turn); P.ring.splice(0, P.ring.length - LOOP); }
      }
      // Idle, or going round the loop: a fresh one plays now; anything beats nothing.
      if (P.on == null || (P.replay && P.fresh.length)) next();
      draw();
    }).catch(() => P.asked.delete(k));
  }
  function next() {
    let k = null, replay = false;
    if (P.fresh.length) { k = P.fresh.at(-1); P.fresh = []; }   // the newest (older fresh ones go round the loop)
    else if (P.ring.length) { const i = P.ring.indexOf(P.on); k = P.ring[(i + 1) % P.ring.length]; replay = true; }
    else if (soFar()) return;
    else if (P.last) { k = P.last; replay = true; }
    if (!k || !P.docs.has(k)) return;
    if (!P.ring.includes(k) && reel.worth(P.docs.get(k).card)) { P.ring.push(k); P.ring.splice(0, P.ring.length - LOOP); }
    play(k, replay);
  }
  // The turn on the board so far, as a clip (only up to the step the board has reached).
  function soFar() {
    const card = C.cards.get(C.on);
    if (!reel?.soFar || !card || !(C.done > 0)) return false;
    const upto = C.done === Infinity ? null : C.done, k = `${key(card)}@${upto}`;
    P.busy = true;
    Promise.resolve(reel.soFar(card, upto)).then((doc) => {
      P.busy = false;
      if (!doc?.steps?.length) { if (P.last && P.docs.has(P.last)) play(P.last, true); return; }
      for (const old of [...P.docs.keys()]) if (old.includes('@') && old !== P.on) P.docs.delete(old);
      P.docs.set(k, { doc, card });
      play(k, true, 'so far');
    }).catch(() => { P.busy = false; });
    return true;
  }
  function play(k, replay, kind = replay ? 'replay' : 'highlight') {
    const { doc, card } = P.docs.get(k);
    P.on = k; P.replay = replay; P.kind = kind;
    box.hidden = false;
    box.style.setProperty('--army', armyOfPid(card.pid));
    // The reel's own tag names its day and player; this says what kind of clip it is.
    $('rlabel').textContent = kind;
    if (!shown()) { P.want = true; return; }   // loaded when its pane or the tab is shown (off screen is fine: it pauses)
    P.want = false;
    if (P.blob) URL.revokeObjectURL(P.blob);
    P.blob = URL.createObjectURL(new Blob([JSON.stringify(doc)], { type: 'application/json' }));
    let art = 'awbw';
    try { art = JSON.parse(localStorage.getItem('battle-lab-look') || '{}').art || 'awbw'; } catch {}
    box.classList.add('cut');
    frame.src = `/libaw/web/reel.html?${still.matches ? '' : 'autoplay=1&'}loop=1&fill=1&face=sides&art=${art}&water=/awbw-water.json&sb=` + encodeURIComponent(P.blob);
  }
  if (frame) {
    frame.addEventListener('load', () => {
      box.classList.remove('cut'); setTimeout(wake, 300);
      // The reel's box takes its board's shape (libaw sets it on the SVG), so no black band above it.
      const svg = frame.contentDocument?.getElementById('board');
      const shape = () => { const ar = svg?.style.aspectRatio; if (ar) box.style.setProperty('--reel-ar', ar); };
      if (svg) { shape(); new MutationObserver(shape).observe(svg, { attributes: true, attributeFilter: ['style'] }); }
    });
    addEventListener('message', (e) => {
      if (e.data?.type !== 'libaw:reel' || e.data.state !== 'end' || e.source !== frame.contentWindow) return;
      // A brief cut to black (under a second), then the next clip. Reduced motion: a still frame, held longer.
      setTimeout(() => { box.classList.add('cut'); setTimeout(next, 350); }, still.matches ? 8000 : 900);
    });
    // Light on a phone: the reel pauses while it's off screen or the tab or pane is hidden.
    new IntersectionObserver((es) => { P.inView = es[0].isIntersecting; wake(); }).observe(box);
    document.addEventListener('visibilitychange', wake);
  }
  // Loaded whenever its pane is shown (a phone opens with the pane below the board); played only on screen.
  function shown() { return !document.hidden && !!box?.offsetParent; }
  function visible() { return shown() && P.inView; }
  function wake() {
    const w = frame?.contentWindow?.__reel;
    if (P.want && P.on && P.docs.has(P.on) && shown()) return play(P.on, P.replay, P.kind);
    if (!visible()) { w?.pause(); return; }
    else if (w && !w.playing && !box.classList.contains('cut')) w.play();
  }
  return {
    get game() { return C.game; },
    has: (turn) => C.cards.has(turn),
    on: () => C.on,
    newGame(game) {
      if (String(game) === String(C.game)) return false;
      C.game = game; C.cards = new Map(); C.on = null; C.said = new Set();
      // The reel keeps showing what it has (labelled with its day and player) until the new game's first.
      P.fresh = []; P.ring = []; P.asked = new Set();
      draw();
      return true;
    },
    card(card) {
      if (String(card.game) !== String(C.game)) return;
      C.cards.set(card.turn, card);
      for (const t of [...C.cards.keys()].sort((a, b) => a - b).slice(0, -max)) C.cards.delete(t);
      if (card.turn === C.on) draw();
      else if (C.on != null && card.turn < C.on) offer(card, false);
    },
    wake,
    redraw(turn) { if (turn === C.on) draw(); },
    progress({ game, turn, done }) {
      if (String(game) !== String(C.game)) return;
      if (turn !== C.on) { onTurn(turn); C.done = done; if (!C.swap) draw(); return; }
      if (done === C.done) return;
      C.done = done;
      draw();
    },
  };
}
