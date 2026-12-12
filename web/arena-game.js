// The Arena game being played, every turn so far (the relay's /exhibition-game.json), on libaw's
// replay viewer in game mode. Shared by the replay page (?arena=live) and the Arena page's rewind
// bar (boardbar.js), so both read, extend and draw the game the same way.

/** The game so far: {meta, turns}. */
export async function fetchArenaGame(relay) {
  return fetch(`${relay}/exhibition-game.json`, { cache: 'no-store' }).then((r) => r.json());
}

/** The game with board b (a turn of it, as the relay's socket sends) in its place: that turn
 *  replaced, or a newer one added. null when b isn't a turn of this game, or is an older one. */
export function withTurn(doc, b) {
  if (!doc || !b || b.none || !Array.isArray(b.steps) || String(b.game) !== String(doc.meta?.game)) return null;
  const turns = doc.turns.slice(), i = turns.findIndex((t) => t.turn === b.turn);
  if (i >= 0) turns[i] = b;
  else if (!turns.length || b.turn > turns[turns.length - 1].turn) turns.push(b);
  else return null;
  return { ...doc, turns };
}

/** The viewer's settings for a game storyboard at URL game, with the page's look (Settings). */
export function viewerParams(look, game) {
  const p = new URLSearchParams({ capture: '1', art: look.art, face: 'sides', pad: 'even', anim: look.anim ? '1' : '0', shoals: look.shoals,
    hp: look.hp ? 'bars' : '', camera: look.camera ? '1' : '', ghost: look.ghost ? '1' : '', wheel: 'zoom', water: `${location.origin}/awbw-water.json`,
    theme: document.documentElement.dataset.theme || 'auto', game });
  if (!look.tip) p.set('tip', '0');
  p.set('fade', '1');   // units fade in as their sprites arrive on the first load (capture=1 alone wouldn't: it's for recordings)
  // Renderer (Settings, or ?render=canvas on the page): libaw's board draws its terrain and fog on
  // a canvas, far fewer elements on big maps. SVG by default.
  if (look.render === 'canvas') p.set('render', 'canvas');
  return p;
}

/** Calls dress(doc) once, as soon as the viewer's own document (not the iframe's first about:blank)
 *  has a <head>: before its body is drawn, so the viewer's native controls never flash. The iframe's
 *  load event comes too late for that (after the viewer has rendered its controls). */
export function dressEarly(f, dress) {
  let prev = null;   // the document showing now (before a new f.src takes over): not the one to wait for
  try { prev = f.contentDocument; } catch {}
  const once = (skipPrev) => {   // dresses the current viewer document if it isn't yet; true once dressed
    try {
      const d = f.contentDocument;
      if (!d?.head || f.contentWindow.location.href === 'about:blank' || (skipPrev === true && d === prev)) return false;
      if (!d.head.querySelector('style[data-dressed]')) {
        const mark = d.createElement('style'); mark.dataset.dressed = '1'; d.head.appendChild(mark);
        dress(d);
      }
      return true;
    } catch { return false; }
  };
  // Watch frame by frame for the next viewer document (call again before changing f.src).
  const start = Date.now();
  const tick = () => { if (f.isConnected && !once(true) && Date.now() - start < 30000) requestAnimationFrame(tick); };
  tick();
  // The load event backs it up (and dresses a document the frame loads later on its own).
  if (!f.dataset.dressLoad) { f.dataset.dressLoad = '1'; f.addEventListener('load', () => once()); }
}

/** CSS for the viewer in a page that has its own controls: its header, controls and Fit go, and
 *  the board fills the frame (the SVG keeps its shape) on the page's board colour. */
export const viewerCss = (bg) => `.screen svg{width:100vw;height:100vh}html,body,.screen{margin:0;overflow:hidden;background:${bg}}body{border:0!important;padding:0!important}.stage{margin:0;padding:0;max-width:none}.screen{border-radius:0}`
  + '#gamebar,#gamectl,#timeline,#days,.fit,.meta{display:none!important}.fx-power-bar,.fx-power{display:none}';
