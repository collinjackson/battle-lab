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
/** bg: the page's board colour (any CSS color), for the frame around the board. */
export function viewerParams(look, game, bg = null) {
  const p = new URLSearchParams({ capture: '1', art: look.art, face: 'sides', pad: 'even', anim: look.anim ? '1' : '0', shoals: look.shoals,
    hp: look.hp ? 'bars' : '', camera: look.camera ? '1' : '', ghost: look.ghost ? '1' : '', wheel: 'zoom', water: `${location.origin}/awbw-water.json`,
    theme: document.documentElement.dataset.theme || 'auto', game });
  if (!look.tip) p.set('tip', '0');
  // Only the board, filling the frame (libaw's embed mode: its header, controls, timeline and Fit
  // never render; this page has its own), without the CO power banner. bg: the board colour.
  p.set('embed', '1'); p.set('power', '0');
  if (bg) p.set('bg', bg);
  p.set('fade', '1');   // units fade in as their sprites arrive on the first load (capture=1 alone wouldn't: it's for recordings)
  // Renderer (Settings, or ?render=canvas on the page): libaw's board draws its terrain and fog on
  // a canvas, far fewer elements on big maps. SVG by default.
  if (look.render === 'canvas') p.set('render', 'canvas');
  // Power animations: the reader's choice (Settings), else the viewer's default.
  if (['off', 'simple', 'aw2'].includes(look.powanim)) p.set('powanim', look.powanim);
  return p;
}


/** The replay page's "View as" choices, from libaw's viewers ({id, label, pid}; All has pid null).
 *  A fog game being played shows only each player's view: All would reveal hidden units. A
 *  finished fog game hides nothing any more, so All stays (first, the default with no &view=),
 *  labeled "All units" since it shows both sides' armies. The Arena's boards hold every unit,
 *  live or not, so its fog games keep All too. */
export function viewChoices(viewers, { fog = false, arena = false, live = false } = {}) {
  if (!fog) return viewers;
  if (live && !arena) return viewers.filter((v) => v.pid != null);
  return viewers.map((v) => (v.pid == null ? { ...v, label: 'All units' } : v));
}
