// Image to map (web/editor.js): each cell of the map takes the terrain whose color is nearest to
// the image's average color there, by distance in OKLab (a perceptual color space), optionally
// with error diffusion (Floyd–Steinberg) for gradients. The image never leaves the browser: the
// page reads its pixels from a canvas and hands them here. Pure: node tests/map-image.test.mjs.
import { ID, buildingId, kindRep, newMap, autotile } from './map-core.js';

// ---- color ----
const lin = (c) => { c /= 255; return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4; };
const LIN = Float64Array.from({ length: 256 }, (_, i) => lin(i));

/** sRGB (0..255 each) to linear light. */
export const toLinear = (r, g, b) => [LIN[r | 0], LIN[g | 0], LIN[b | 0]];

/** Linear sRGB to OKLab [L, a, b] (Björn Ottosson's matrices). */
export function linearToOklab([r, g, b]) {
  const l = Math.cbrt(0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b);
  const m = Math.cbrt(0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b);
  const s = Math.cbrt(0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b);
  return [0.2104542553 * l + 0.7936177850 * m - 0.0040720468 * s, 1.9779984951 * l - 2.4285922050 * m + 0.4505937099 * s, 0.0259040371 * l + 0.7827717662 * m - 0.8086757660 * s];
}
export const hexToOklab = (hex) => { const n = parseInt(hex.slice(1), 16); return linearToOklab(toLinear(n >> 16, (n >> 8) & 255, n & 255)); };
const dist2 = (p, q) => (p[0] - q[0]) ** 2 + (p[1] - q[1]) ** 2 + (p[2] - q[2]) ** 2;

// ---- the palette: each terrain's representative colors ----
// What a color "means" on a map: black is a teleport tile (it looks like a hole), blue the sea,
// light blue or sand a shoal, greens plains and woods, browns mountains, greys roads, white a
// city. Several colors may stand for one terrain.
export const TERRAIN_COLORS = [
  { key: 'plain', label: 'Plain', colors: ['#8fcf5c', '#b5d96a', '#6fbf4a'] },
  { key: 'wood', label: 'Wood', colors: ['#2f7a35', '#1f5a28'] },
  { key: 'mountain', label: 'Mountain', colors: ['#8b5a2b', '#a87443', '#5e3b1c'] },
  { key: 'sea', label: 'Sea', colors: ['#2357c6', '#16357f', '#3a6fe0'] },
  { key: 'shoal', label: 'Shoal', colors: ['#a7dcf4', '#e9d89e'] },
  { key: 'river', label: 'River', colors: ['#4fa3e6'] },
  { key: 'reef', label: 'Reef', colors: ['#2a7a86'] },
  { key: 'road', label: 'Road', colors: ['#9c9c9c', '#6e6e6e'] },
  { key: 'teleport', label: 'Teleport', colors: ['#000000', '#1a1424'] },
  { key: 'city', label: 'City (neutral)', colors: ['#f2f2f2', '#d8d8d8'] },
];
// "Funny" mode: everything else too. Each army's buildings in its colors (city as is, base
// darker, airport lighter, HQ darkest, port toward blue), pipes, silos and bridges.
export const FUNNY_COLORS = [
  { key: 'pipe', label: 'Pipe', colors: ['#5d6878'] },
  { key: 'silo', label: 'Missile silo', colors: ['#7a7f3a'] },
  { key: 'bridge', label: 'Bridge', colors: ['#b8a07a'] },
  { key: 'neutral-base', label: 'Base (neutral)', colors: ['#bdbdbd'] },
];

const mix = (hex, to, t) => {
  const a = parseInt(hex.slice(1), 16), b = parseInt(to.slice(1), 16);
  const ch = (s) => Math.round(((a >> s) & 255) * (1 - t) + ((b >> s) & 255) * t);
  return `#${((ch(16) << 16) | (ch(8) << 8) | ch(0)).toString(16).padStart(6, '0')}`;
};

/** The palette: [{id, lab, key}]. allowed: the TERRAIN_COLORS keys to use (default all); funny:
 *  every army's buildings, pipes and silos too. countryColors: {code: '#rrggbb'} (libaw game.js
 *  COUNTRY_COLOURS); armies: which countries funny mode may use (default all in countryColors). */
export function buildPalette(cat, { allowed = null, funny = false, countryColors = {}, armies = null } = {}) {
  const out = [];
  const idFor = (key) => ({ plain: ID.plain, wood: ID.wood, mountain: ID.mountain, sea: ID.sea, reef: ID.reef, teleport: ID.teleport,
    city: buildingId(cat, 'City', ''), 'neutral-base': buildingId(cat, 'Base', ''), silo: [...cat.byId.values()].find((e) => e.kind === 'silo')?.id,
  })[key] ?? kindRep(cat, key);
  const push = (key, colors, id = idFor(key)) => { if (id != null && cat.has(id)) for (const c of colors) out.push({ id, key, hex: c, lab: hexToOklab(c) }); };
  for (const t of TERRAIN_COLORS) if (!allowed || allowed.has(t.key)) push(t.key, t.colors);
  if (funny) {
    for (const t of FUNNY_COLORS) push(t.key, t.colors);
    for (const c of armies ?? Object.keys(countryColors)) {
      const hex = countryColors[c];
      if (!hex || !cat.names[c]) continue;
      push(`${c}-city`, [hex], buildingId(cat, 'City', c));
      push(`${c}-base`, [mix(hex, '#000000', 0.3)], buildingId(cat, 'Base', c));
      push(`${c}-airport`, [mix(hex, '#ffffff', 0.35)], buildingId(cat, 'Airport', c));
      push(`${c}-hq`, [mix(hex, '#000000', 0.55)], buildingId(cat, 'HQ', c));
      push(`${c}-port`, [mix(hex, '#2357c6', 0.4)], buildingId(cat, 'Port', c));
    }
  }
  if (!out.length) push('plain', TERRAIN_COLORS[0].colors);
  return out;
}

// ---- size and sampling ----

/** The map size for an image of w x h keeping its aspect, the longer side max tiles. */
export function fitSize(w, h, max = 50) {
  if (!(w > 0 && h > 0)) return [1, 1];
  const s = max / Math.max(w, h);
  return [Math.max(1, Math.round(w * s)), Math.max(1, Math.round(h * s))];
}

/** The image's average color over each cell of an outW x outH grid (box filter in linear light,
 *  weighted by alpha; a fully transparent cell is null). rgba: the pixels (w x h x 4). */
export function sampleCells(rgba, w, h, outW, outH) {
  const sum = new Float64Array(outW * outH * 4);
  for (let y = 0; y < h; y++) {
    const cy = Math.min(outH - 1, Math.floor((y * outH) / h));
    for (let x = 0; x < w; x++) {
      const cx = Math.min(outW - 1, Math.floor((x * outW) / w)), p = (y * w + x) * 4, a = rgba[p + 3] / 255, c = (cy * outW + cx) * 4;
      sum[c] += LIN[rgba[p]] * a; sum[c + 1] += LIN[rgba[p + 1]] * a; sum[c + 2] += LIN[rgba[p + 2]] * a; sum[c + 3] += a;
    }
  }
  const out = [];
  for (let i = 0; i < outW * outH; i++) {
    const a = sum[i * 4 + 3];
    out.push(a > 1e-6 ? [sum[i * 4] / a, sum[i * 4 + 1] / a, sum[i * 4 + 2] / a] : null);
  }
  return out;
}

/** The nearest palette entry to lab. */
export function nearest(palette, lab) {
  let best = palette[0], bd = Infinity;
  for (const p of palette) { const d = dist2(p.lab, lab); if (d < bd) { bd = d; best = p; } }
  return best;
}

/** Terrain ids for cells (sampleCells' output, outW wide), nearest by OKLab; with dither, each
 *  cell's error spreads to the cells not yet chosen (Floyd–Steinberg, in OKLab). Empty cells
 *  (transparent) take empty (default plain). */
export function quantize(cells, outW, palette, { dither = false, empty = ID.plain } = {}) {
  const outH = Math.ceil(cells.length / outW);
  const lab = cells.map((c) => (c ? linearToOklab(c) : null));
  const ids = new Array(cells.length);
  const spread = (x, y, e, f) => { if (x < 0 || x >= outW || y >= outH) return; const q = lab[y * outW + x]; if (q) for (let k = 0; k < 3; k++) q[k] += e[k] * f; };
  for (let y = 0; y < outH; y++)
    for (let x = 0; x < outW; x++) {
      const i = y * outW + x, c = lab[i];
      if (i >= cells.length) break;
      if (!c) { ids[i] = empty; continue; }
      const p = nearest(palette, c);
      ids[i] = p.id;
      if (dither) {
        const e = [c[0] - p.lab[0], c[1] - p.lab[1], c[2] - p.lab[2]];
        spread(x + 1, y, e, 7 / 16); spread(x - 1, y + 1, e, 3 / 16); spread(x, y + 1, e, 5 / 16); spread(x + 1, y + 1, e, 1 / 16);
      }
    }
  return ids;
}

/** Terrain ids for an outW x outH grid by vote: each pixel takes its nearest terrain and each cell
 *  the one most of its pixels took. Crisp for drawings (an anti-aliased edge between sand and
 *  grass doesn't average into a road); cells with no opaque pixel take empty. */
export function quantizeMajority(rgba, w, h, outW, outH, palette, { empty = ID.plain } = {}) {
  const near = new Map(), votes = Array.from({ length: outW * outH }, () => new Map());
  for (let y = 0; y < h; y++) {
    const cy = Math.min(outH - 1, Math.floor((y * outH) / h));
    for (let x = 0; x < w; x++) {
      const p = (y * w + x) * 4;
      if (rgba[p + 3] < 128) continue;
      const key = (rgba[p] << 16) | (rgba[p + 1] << 8) | rgba[p + 2];
      let id = near.get(key);
      if (id === undefined) { id = nearest(palette, linearToOklab(toLinear(rgba[p], rgba[p + 1], rgba[p + 2]))).id; near.set(key, id); }
      const v = votes[cy * outW + Math.min(outW - 1, Math.floor((x * outW) / w))];
      v.set(id, (v.get(id) ?? 0) + 1);
    }
  }
  return votes.map((v) => { let best = empty, n = 0; for (const [id, c] of v) if (c > n) { n = c; best = id; } return best; });
}

/** A map from an image's pixels: size [w, h] tiles, then roads, rivers, shoals and pipes joined.
 *  sample: 'majority' (each tile the terrain most of its pixels are nearest; the default) or
 *  'average' (the tile's average color; for photos). Dithering works on averages. */
export function imageToMap(cat, rgba, imgW, imgH, { size, palette, dither = false, sample = 'majority', name = '' }) {
  const [w, h] = size;
  const ids = sample === 'majority' && !dither ? quantizeMajority(rgba, imgW, imgH, w, h, palette)
    : quantize(sampleCells(rgba, imgW, imgH, w, h), w, palette, { dither });
  const m = newMap(w, h, ID.plain, name);
  m.terrain = ids;
  return autotile(cat, m);
}
