// Map previews for game lists (the Spectate page's recaps), in JS for tools/preview-bench.html: a
// plain colored box per tile, as AWBW's own game and map lists show them. No sprites, no animation.
// The relay (server/previews.py, the same colors) makes each from a game's day-1 board as
//   {w, h, t: one character a tile, row by row (TERRAIN below), b: [[tile index, country code], ...]
//    (owned buildings), u: [[tile index, country code], ...] (units on the board at the start)}
// and draws it as a PNG, one pixel a tile (/recap-preview/ID.png), which the page shows scaled up
// without smoothing; the page shows that. pixels() here is the same drawing in the browser.

/** Terrain colors by the preview's tile character. */
export const TERRAIN = {
  p: [156, 204, 101],   // plain
  f: [79, 138, 58],     // wood
  m: [160, 120, 80],    // mountain
  r: [185, 178, 163],   // road, bridge
  w: [111, 183, 232],   // river
  s: [60, 120, 200],    // sea
  h: [230, 211, 138],   // shoal
  e: [47, 95, 154],     // reef
  i: [107, 111, 120],   // pipe, pipe seam
  x: [140, 132, 120],   // rubble, silo, anything else
  b: [216, 216, 216],   // a neutral building
};
/** Army colors by AWBW country code (libaw's COUNTRY_COLOURS). */
export const ARMY = {
  os: [240, 90, 40], bm: [58, 111, 224], ge: [58, 168, 74], yc: [232, 192, 32], bh: [106, 90, 138], rf: [176, 42, 42], gs: [122, 138, 138],
  bd: [154, 106, 58], ab: [240, 144, 64], js: [160, 192, 64], ci: [58, 144, 192], pc: [240, 128, 176], tg: [64, 192, 176], pl: [144, 80, 208],
  ar: [128, 192, 32], wn: [224, 224, 224], aa: [64, 144, 240], ne: [48, 48, 64], sc: [160, 160, 176], uw: [128, 96, 64],
};

/** The preview as RGBA pixels, one a tile (units drawn as their army's color darkened). */
export function pixels(p) {
  const px = new Uint8ClampedArray(p.w * p.h * 4);
  for (let i = 0; i < p.w * p.h; i++) px.set([...(TERRAIN[p.t[i]] ?? TERRAIN.x), 255], i * 4);
  for (const [i, c] of p.b ?? []) px.set([...(ARMY[c] ?? TERRAIN.b), 255], i * 4);
  for (const [i, c] of p.u ?? []) px.set([...(ARMY[c] ?? [40, 40, 40]).map((v) => v * 0.55), 255], i * 4);
  return px;
}

/** A short description for a screen reader: size, and how much is sea and how many buildings. */
export function describe(p, map) {
  const sea = [...p.t].filter((c) => c === 's' || c === 'e').length / (p.w * p.h);
  const blds = [...p.t].filter((c) => c === 'b').length + (p.b?.length ?? 0);
  return `Map preview${map ? ` of ${map}` : ''}: ${p.w} by ${p.h} tiles, ${blds} buildings${sea > 0.15 ? `, ${Math.round(sea * 100)}% sea` : ''}`;
}
