// The bar under the live board (Battleground and the Arena): zoom (−, +, Fit), and on the Arena a
// rewind, collapsed to one button. Opened, it lays the game so far (the relay's
// /exhibition-game.json, as the replay page's ?arena=live) over the live board in libaw's viewer
// in game mode, with a scrubber, steps back and forward and Live. The live board keeps playing
// underneath, and its turns keep coming into the rewound game; Live closes it and shows the live
// board again. Nothing here sits on the board.
import { fetchArenaGame, withTurn, viewerParams, viewerCss, dressEarly } from './arena-game.js';

const ICON_REWIND = '<svg width="16" height="16" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M3 12a9 9 0 1 0 3-6.7"/><path d="M3 4v5h5"/><path d="M12 8v4l3 2"/></svg>';
const ICON_FIT = '<svg width="14" height="14" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5"/></svg>';

const BAR = (rewind) => `<div class="bbar" id="bbar">
  ${rewind ? `<button type="button" class="bb-rew" id="bb-rew" title="Rewind this game" aria-label="Rewind" aria-expanded="false">${ICON_REWIND}<span>Rewind</span></button>
  <div class="bb-tl" id="bb-tl" hidden>
    <button type="button" class="bb-live" id="bb-live" title="Jump to the latest move"><span class="dot"></span>Latest</button>
    <button type="button" id="bb-pt" title="Previous turn" aria-label="Previous turn">«</button>
    <button type="button" id="bb-p" title="Back one action" aria-label="Back one action">‹</button>
    <input type="range" id="bb-scrub" min="0" max="0" value="0" aria-label="Turn and action" disabled>
    <button type="button" id="bb-n" title="Next action" aria-label="Next action">›</button>
    <button type="button" id="bb-nt" title="Next turn" aria-label="Next turn">»</button>
    <span class="bb-at" id="bb-at"></span>
  </div>` : ''}
  <span class="bb-grow"></span>
  <span class="bb-zoom"><button type="button" id="bb-zout" title="Zoom out" aria-label="Zoom out">−</button><button type="button" id="bb-zin" title="Zoom in" aria-label="Zoom in">+</button><button type="button" id="bb-fit" title="Whole board" aria-label="Whole board">${ICON_FIT}</button></span>
</div>`;

/**
 * stage: the board's section; rewind: offer the rewind (the Arena); relay: its address;
 * look: the page's settings; liveFrame(): the live board's iframe; bg(): the board colour;
 * onFrame(f): for each frame it adds (the page's own listeners).
 */
export function initBoardBar({ stage, rewind, relay, look, liveFrame, bg, onFrame }) {
  stage.insertAdjacentHTML('beforeend', BAR(rewind));
  stage.classList.add('with-bar');
  const $ = (id) => document.getElementById(id);
  const H = { open: false, doc: null, f: null, G: null, blob: null, applying: Promise.resolve(), want: null, seq: 0 };
  const shown = () => (H.f && H.G ? H.f : liveFrame());
  const rp = () => shown()?.contentWindow?.__replay;

  function zoomUi() {
    const z = (rp()?.zoom ?? 1) > 1;
    $('bb-zout').disabled = $('bb-fit').disabled = !z;
  }
  $('bb-zin').onclick = () => { rp()?.zoomBy?.(1.5); zoomUi(); };
  $('bb-zout').onclick = () => { rp()?.zoomBy?.(1 / 1.5); zoomUi(); };
  $('bb-fit').onclick = () => { rp()?.fit?.(); zoomUi(); };
  zoomUi();

  if (!rewind) return { take() {}, zoomUi, hook: (f) => f.contentWindow?.addEventListener('libaw-zoom', zoomUi) };

  function ui() {
    const G = H.G;
    if (!G) return;
    const i = G.info(), s = $('bb-scrub');
    s.max = String(G.game.total - 1);
    if (H.want == null) s.value = String(i.index);
    $('bb-at').textContent = `Day ${i.day}`;
    $('bb-at').title = `${i.name}: turn ${i.turn + 1} of ${i.turns}, action ${i.k} of ${i.actions}`;
    s.title = `Day ${i.day}, ${i.name}`;
  }

  async function open() {
    if (H.open) return;
    H.open = true;
    const seq = ++H.seq;
    $('bb-rew').hidden = true; $('bb-rew').setAttribute('aria-expanded', 'true');
    $('bb-tl').hidden = false;
    $('bb-scrub').disabled = true;
    $('bb-at').textContent = '…';
    let doc;
    try { doc = await fetchArenaGame(relay); } catch { doc = null; }
    if (seq !== H.seq) return;
    if (!doc?.turns?.length) { close(); $('bb-rew').title = 'Nothing to rewind yet'; return; }
    // Turns that came in on the socket while it loaded.
    for (const b of H.pending ?? []) doc = withTurn(doc, b) ?? doc;
    H.pending = null;
    H.doc = doc;
    H.blob = URL.createObjectURL(new Blob([JSON.stringify(doc)], { type: 'application/json' }));
    const p = viewerParams({ ...look, ghost: false }, H.blob);
    p.set('turn', '99999'); p.set('step', '99999');   // opens at the newest moment
    const box = document.createElement('div');
    box.className = 'view bb-hist';
    const f = H.f = document.createElement('iframe');
    f.title = 'This game, rewound';
    f.src = `/libaw/web/replay.html?${p}`;
    box.appendChild(f);
    stage.appendChild(box);
    dressEarly(f, (d) => { const css = d.createElement('style'); css.textContent = viewerCss(bg()); d.head.appendChild(css); });
    f.addEventListener('load', () => {
      const d = f.contentDocument;
      if (!d) return;
      d.addEventListener('keydown', keys);
      onFrame?.(f);
    });
    const t0 = Date.now();
    const wait = setInterval(() => {
      const w = f.contentWindow;
      if (seq !== H.seq) return clearInterval(wait);
      if (w?.__game?.info && w.__replay?.ready) {
        clearInterval(wait);
        H.G = w.__game;
        w.addEventListener('libaw-game', ui);
        w.addEventListener('libaw-zoom', zoomUi);
        $('bb-scrub').disabled = false;
        if (H.doc !== doc) apply();   // turns that came in while it loaded
        ui(); zoomUi();
      } else if (Date.now() - t0 > 30000) { clearInterval(wait); close(); }
    }, 100);
  }

  function close() {
    H.seq++;
    H.open = false;
    H.G = null;
    H.f?.parentElement?.remove();
    H.f = null; H.doc = null; H.pending = null;
    if (H.blob) URL.revokeObjectURL(H.blob);
    H.blob = null;
    $('bb-tl').hidden = true;
    $('bb-rew').hidden = false; $('bb-rew').setAttribute('aria-expanded', 'false');
    zoomUi();
    liveFrame()?.focus?.();
  }

  // The live game's newest turns go into the rewound one (libaw's __game.update, in place).
  function apply() {
    const G = H.G, doc = H.doc;
    if (!G || !doc) return;
    H.applying = H.applying.then(() => G.update(doc)).then(ui).catch((e) => console.warn('rewind update', e));
  }
  function take(b) {
    if (!H.open) return;
    if (!H.doc) { (H.pending ||= []).push(b); return; }
    const doc = withTurn(H.doc, b);
    if (!doc) return;
    H.doc = doc;
    apply();
  }

  const go = (fn) => () => { const G = H.G; if (G) { G.stop?.(); fn(G); } };
  $('bb-rew').onclick = open;
  $('bb-live').onclick = close;
  $('bb-pt').onclick = go((G) => G.go(G.game.prevTurn(G.at)));
  $('bb-p').onclick = go((G) => G.prev());
  $('bb-n').onclick = go((G) => G.next());
  $('bb-nt').onclick = go((G) => (G.nextTurn ? G.nextTurn() : G.go(G.game.nextTurn(G.at))));
  $('bb-scrub').oninput = () => {
    const G = H.G;
    if (!G) return;
    if (H.want == null) requestAnimationFrame(() => { const v = H.want; H.want = null; G.stop?.(); G.go(G.game.at(v)); });
    H.want = Number($('bb-scrub').value);
  };
  // While rewound: ← → step, Shift for a turn, Escape back to live.
  function keys(e) {
    if (!H.open || e.altKey || e.ctrlKey || e.metaKey) return;
    if (e.target?.closest?.('input, select, textarea')) return;
    const k = e.key;
    if (k === 'Escape') close();
    else if (k === 'ArrowLeft') (e.shiftKey ? $('bb-pt') : $('bb-p')).click();
    else if (k === 'ArrowRight') (e.shiftKey ? $('bb-nt') : $('bb-n')).click();
    else return;
    e.preventDefault();
  }
  addEventListener('keydown', keys);

  return { take, zoomUi, hook: (f) => f.contentWindow?.addEventListener('libaw-zoom', zoomUi), get rewound() { return H.open; } };
}
