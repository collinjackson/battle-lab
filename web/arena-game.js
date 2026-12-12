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
  if (renderParam()) p.set('render', renderParam());
  return p;
}

/** ?render=canvas on the page: libaw's board draws its terrain and fog on a canvas (far fewer
 *  elements on big maps). Off by default; passed on to the viewer. */
export const renderParam = () => (new URLSearchParams(globalThis.location?.search ?? '').get('render') === 'canvas' ? 'canvas' : '');

/** CSS for the viewer in a page that has its own controls: its header, controls and Fit go, and
 *  the board fills the frame (the SVG keeps its shape) on the page's board colour. */
export const viewerCss = (bg) => `.screen svg{width:100vw;height:100vh}html,body,.screen{margin:0;overflow:hidden;background:${bg}}body{border:0!important;padding:0!important}.stage{margin:0;padding:0;max-width:none}.screen{border-radius:0}`
  + '#gamebar,#gamectl,#timeline,#days,.fit,.meta{display:none!important}.fx-power-bar,.fx-power{display:none}';
