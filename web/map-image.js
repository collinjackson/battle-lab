// Image to map (web/editor.js). The image is first reduced to its few dominant colors (k-means in
// OKLab, a perceptual color space; transparent is a color of its own), and each color is given ONE
// terrain, so a color with no close terrain can't come out as a checkerboard of two. Each tile then
// takes one color: "Keep lines" (the default, for logos and text) lets a thin stroke win a tile it
// covers a good share of; "Most common" and "Average" are the plain votes. Dither instead takes each
// tile's average color to the nearest terrain with error diffusion (Floyd–Steinberg), for photos.
// A topology check counts the enclosed shapes (letters and their holes) before and after, and the
// size suggestion is the smallest map that keeps them all. The image never leaves the browser: the
// page reads its pixels from a canvas and hands them here. Pure: node tests/map-editor.test.mjs.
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
  const push = (key, colors, id = idFor(key), label = key) => { if (id != null && cat.has(id)) for (const c of colors) out.push({ id, key, label, hex: c, lab: hexToOklab(c) }); };
  for (const t of TERRAIN_COLORS) if (!allowed || allowed.has(t.key)) push(t.key, t.colors, undefined, t.label);
  if (funny) {
    for (const t of FUNNY_COLORS) push(t.key, t.colors, undefined, t.label);
    for (const c of armies ?? Object.keys(countryColors)) {
      const hex = countryColors[c], nm = cat.names[c];
      if (!hex || !nm) continue;
      push(`${c}-city`, [hex], buildingId(cat, 'City', c), `${nm} city`);
      push(`${c}-base`, [mix(hex, '#000000', 0.3)], buildingId(cat, 'Base', c), `${nm} base`);
      push(`${c}-airport`, [mix(hex, '#ffffff', 0.35)], buildingId(cat, 'Airport', c), `${nm} airport`);
      push(`${c}-hq`, [mix(hex, '#000000', 0.55)], buildingId(cat, 'HQ', c), `${nm} HQ`);
      push(`${c}-port`, [mix(hex, '#2357c6', 0.4)], buildingId(cat, 'Port', c), `${nm} port`);
    }
  }
  if (!out.length) push('plain', TERRAIN_COLORS[0].colors, undefined, 'Plain');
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

// ---- dominant colors ----
// Opaque pixels go into a 5-bit-a-channel histogram, and k-means runs on its bins (weighted by
// count) for k = 1, 2, ... up to maxK; k is the elbow: the first k whose error is small next to
// k = 1's, or past which one more color gains little. Colors with under 0.3% of the pixels (an
// edge's anti-aliasing) join their nearest. Transparent pixels (alpha < 128) are a color of their own.
const ALPHA_MIN = 128;

function kmeans(P, W, k) {
  const B = W.length, C = [], asg = new Int32Array(B);
  let first = 0;
  for (let b = 1; b < B; b++) if (W[b] > W[first]) first = b;
  C.push(P[first].slice());
  const dmin = Float64Array.from(P, (p) => dist2(p, C[0]));
  while (C.length < k) {   // farthest-weighted seeding (deterministic k-means++)
    let best = -1, bv = 0;
    for (let b = 0; b < B; b++) { const v = W[b] * dmin[b]; if (v > bv) { bv = v; best = b; } }
    if (best < 0) break;
    C.push(P[best].slice());
    for (let b = 0; b < B; b++) dmin[b] = Math.min(dmin[b], dist2(P[b], C[C.length - 1]));
  }
  let sse = 0;
  for (let it = 0; it < 30; it++) {
    let moved = false;
    sse = 0;
    for (let b = 0; b < B; b++) {
      let bi = 0, bd = Infinity;
      for (let c = 0; c < C.length; c++) { const d = dist2(P[b], C[c]); if (d < bd) { bd = d; bi = c; } }
      if (asg[b] !== bi) { asg[b] = bi; moved = true; }
      sse += W[b] * bd;
    }
    if (!moved && it) break;
    const acc = C.map(() => [0, 0, 0, 0]);
    for (let b = 0; b < B; b++) { const a = acc[asg[b]], w = W[b]; a[0] += P[b][0] * w; a[1] += P[b][1] * w; a[2] += P[b][2] * w; a[3] += w; }
    acc.forEach((a, c) => { if (a[3]) C[c] = [a[0] / a[3], a[1] / a[3], a[2] / a[3]]; });
  }
  return { C, asg, sse };
}

/** The elbow: the first k (1-based, sse[k-1]) whose error is under 6% of one color's, whose colors
 *  are all within ~0.03 of their center on average, or after which one more color gains under 2%. */
export function pickK(sse, total) {
  const s1 = sse[0] || 0;
  for (let k = 1; k <= sse.length; k++) {
    const e = sse[k - 1];
    if (e <= 0.06 * s1 || e / total < 0.03 ** 2) return k;
    if (k < sse.length && e - sse[k] < 0.02 * s1) return k;
  }
  return sse.length;
}

const toHex = (r, g, b) => `#${((1 << 24) | (Math.round(r) << 16) | (Math.round(g) << 8) | Math.round(b)).toString(16).slice(1)}`;

/** The image's dominant colors: {clusters: [{lab, hex, count, share, transparent}] (most pixels
 *  first), labels: Uint8Array (each pixel's cluster)}. k is chosen by pickK, at most maxK opaque
 *  colors plus transparent. */
export function clusterColors(rgba, w, h, { maxK = 8 } = {}) {
  const n = w * h, bins = new Map(), binOf = new Int32Array(n).fill(-1), acc = [];
  let clear = 0;
  for (let i = 0; i < n; i++) {
    const p = i * 4;
    if (rgba[p + 3] < ALPHA_MIN) { clear++; continue; }
    const key = ((rgba[p] >> 3) << 10) | ((rgba[p + 1] >> 3) << 5) | (rgba[p + 2] >> 3);
    let b = bins.get(key);
    if (b === undefined) { b = acc.length; bins.set(key, b); acc.push([0, 0, 0, 0]); }
    binOf[i] = b;
    const a = acc[b]; a[0] += rgba[p]; a[1] += rgba[p + 1]; a[2] += rgba[p + 2]; a[3]++;
  }
  const W = acc.map((a) => a[3]), RGB = acc.map((a) => [a[0] / a[3], a[1] / a[3], a[2] / a[3]]);
  const P = RGB.map((c) => linearToOklab(toLinear(...c)));
  const opaque = n - clear;
  let C = [], asg = new Int32Array(P.length);
  if (P.length) {
    const runs = [], sse = [];
    for (let k = 1; k <= Math.min(maxK, P.length); k++) { const r = kmeans(P, W, k); runs.push(r); sse.push(r.sse); }
    ({ C, asg } = runs[pickK(sse, opaque) - 1]);
    // Fold slivers (under 0.3% of the opaque pixels) into their nearest color.
    for (;;) {
      const cnt = new Float64Array(C.length);
      for (let b = 0; b < P.length; b++) cnt[asg[b]] += W[b];
      let small = -1;
      for (let c = 0; c < C.length; c++) if (C.length > 1 && cnt[c] < 0.003 * opaque && (small < 0 || cnt[c] < cnt[small])) small = c;
      if (small < 0) break;
      C.splice(small, 1);
      for (let b = 0; b < P.length; b++) { let bi = 0, bd = Infinity; for (let c = 0; c < C.length; c++) { const d = dist2(P[b], C[c]); if (d < bd) { bd = d; bi = c; } } asg[b] = bi; }
    }
  }
  // Each cluster's color: its pixels' mean (sRGB, for the swatch) and OKLab center.
  const stat = C.map(() => ({ r: 0, g: 0, b: 0, n: 0 }));
  for (let b = 0; b < P.length; b++) { const s = stat[asg[b]], w0 = W[b]; s.r += RGB[b][0] * w0; s.g += RGB[b][1] * w0; s.b += RGB[b][2] * w0; s.n += w0; }
  let clusters = C.map((lab, c) => ({ lab, hex: toHex(stat[c].r / stat[c].n, stat[c].g / stat[c].n, stat[c].b / stat[c].n), count: stat[c].n, transparent: false, src: c }));
  if (clear) clusters.push({ lab: null, hex: null, count: clear, transparent: true, src: -1 });
  clusters.sort((a, b) => b.count - a.count);
  const rank = new Int32Array(C.length + 1);
  clusters.forEach((c, i) => { rank[c.src < 0 ? C.length : c.src] = i; c.share = c.count / n; delete c.src; });
  const labels = new Uint8Array(n);
  for (let i = 0; i < n; i++) labels[i] = rank[binOf[i] < 0 ? C.length : asg[binOf[i]]];
  return { clusters, labels };
}

// ---- default terrain for each color ----
const oklch = ([L, a, b]) => [L, Math.hypot(a, b), ((Math.atan2(b, a) * 180) / Math.PI + 360) % 360];

/** The terrains a color suggests, best first: transparent the sea around it, white or light a
 *  plain, grey a road, black or a strong red, orange or purple a mountain (strokes), blue the sea,
 *  green plains (light) or woods (dark), sand and pale yellow a shoal. */
export function terrainPrefs(c) {
  if (c.transparent) return ['sea', 'plain'];
  const [L, C, h] = oklch(c.lab);
  if (C < 0.035) return L > 0.82 ? ['plain', 'shoal', 'city'] : L < 0.32 ? ['mountain', 'wood', 'teleport'] : ['road', 'mountain', 'plain'];
  if (h >= 225 && h < 300) return L > 0.78 ? ['shoal', 'river', 'sea'] : ['sea', 'river', 'reef'];
  if (h >= 175 && h < 225) return L > 0.75 ? ['shoal', 'river', 'sea'] : ['reef', 'sea', 'river'];
  if (h >= 125 && h < 175) return L > 0.62 ? ['plain', 'wood'] : ['wood', 'plain', 'mountain'];
  if (h >= 90 && h < 125) return L > 0.7 ? ['shoal', 'plain'] : ['wood', 'mountain'];
  if (h >= 45 && h < 90) return L > 0.75 ? ['shoal', 'plain'] : ['mountain', 'wood'];
  return L > 0.8 ? ['plain', 'shoal'] : ['mountain', 'wood', 'teleport'];
}

/** One terrain key per cluster (choices: buildPalette's entries). The biggest colors choose first
 *  and no two share a terrain while another of their choices is free, so colors stay apart; the
 *  two biggest get clearly different terrains. funny: each color its nearest choice (buildings!). */
export function defaultMapping(clusters, choices, { funny = false } = {}) {
  const lab = new Map();
  for (const p of choices) if (!lab.has(p.key)) lab.set(p.key, p.lab);
  const keys = [...lab.keys()];
  const byColor = (c) => (c.transparent ? [] : keys.slice().sort((a, b) => dist2(lab.get(a), c.lab) - dist2(lab.get(b), c.lab)));
  const used = new Set(), out = [];
  for (const c of clusters) {
    const prefs = funny && !c.transparent ? byColor(c) : terrainPrefs(c).filter((k) => lab.has(k));
    const near = byColor(c);
    const pick = prefs.find((k) => !used.has(k)) ?? near.find((k) => !used.has(k)) ?? prefs[0] ?? near[0] ?? keys[0];
    used.add(pick);
    out.push(pick);
  }
  if (out.length > 1 && dist2(lab.get(out[0]), lab.get(out[1])) < 0.1 ** 2) {
    const alt = keys.filter((k) => !out.includes(k)).sort((a, b) => dist2(lab.get(b), lab.get(out[0])) - dist2(lab.get(a), lab.get(out[0])))[0];
    if (alt) out[1] = alt;
  }
  return out;
}

// ---- shapes: distances, thin parts, enclosed regions ----

// Squared Euclidean distance transform (Felzenszwalb and Huttenlocher): seed cells 0, others INF.
const INF = 1e20;
function edt(f, w, h) {
  const n = Math.max(w, h), d = new Float64Array(n), v = new Int32Array(n), z = new Float64Array(n + 1), g = new Float64Array(n);
  const pass = (len, get, set) => {
    for (let q = 0; q < len; q++) g[q] = get(q);
    let k = 0; v[0] = 0; z[0] = -INF; z[1] = INF;
    for (let q = 1; q < len; q++) {
      const cut = (p) => (g[q] + q * q - (g[p] + p * p)) / (2 * q - 2 * p);
      let s = cut(v[k]);
      while (s <= z[k]) { k--; s = cut(v[k]); }
      k++; v[k] = q; z[k] = s; z[k + 1] = INF;
    }
    k = 0;
    for (let q = 0; q < len; q++) { while (z[k + 1] < q) k++; d[q] = (q - v[k]) ** 2 + g[v[k]]; }
    for (let q = 0; q < len; q++) set(q, d[q]);
  };
  for (let x = 0; x < w; x++) pass(h, (y) => f[y * w + x], (y, val) => { f[y * w + x] = val; });
  for (let y = 0; y < h; y++) pass(w, (x) => f[y * w + x], (x, val) => { f[y * w + x] = val; });
  return f;
}

/** Each pixel's distance to the nearest edge between two colors (pixels on an edge are 0; the
 *  image's own border is not an edge). */
export function edgeDistance(labels, w, h) {
  const f = new Float64Array(w * h);
  for (let y = 0; y < h; y++)
    for (let x = 0; x < w; x++) {
      const i = y * w + x, l = labels[i];
      const edge = (x > 0 && labels[i - 1] !== l) || (x < w - 1 && labels[i + 1] !== l) || (y > 0 && labels[i - w] !== l) || (y < h - 1 && labels[i + w] !== l);
      f[i] = edge ? 0 : INF;
    }
  edt(f, w, h);
  for (let i = 0; i < f.length; i++) f[i] = Math.sqrt(f[i]);
  return f;
}

/** 1 where a pixel is in a thin part of its color's region: narrower than about 2r + 1 pixels (the
 *  region minus its opening by a disc of radius r). D: edgeDistance. */
export function thinMask(D, w, h, r) {
  const f = new Float64Array(w * h);
  for (let i = 0; i < f.length; i++) f[i] = D[i] >= r ? 0 : INF;
  edt(f, w, h);
  const out = new Uint8Array(w * h), r2 = (r + 0.5) ** 2;
  for (let i = 0; i < f.length; i++) out[i] = f[i] > r2 ? 1 : 0;
  return out;
}

/** The 4-connected regions of one color each: {comp: Int32Array (each pixel's region), regions:
 *  [{label, area, border (touches the edge of the image), x0, y0, x1, y1 (its bounds)}]}. */
export function regions(labels, w, h) {
  const comp = new Int32Array(w * h).fill(-1), out = [], stack = [];
  for (let s = 0; s < w * h; s++) {
    if (comp[s] >= 0) continue;
    const id = out.length, l = labels[s], r = { label: l, area: 0, border: false, x0: w, y0: h, x1: 0, y1: 0 };
    out.push(r);
    comp[s] = id; stack.push(s);
    while (stack.length) {
      const i = stack.pop(), x = i % w, y = (i / w) | 0;
      r.area++;
      if (x < r.x0) r.x0 = x; if (x > r.x1) r.x1 = x; if (y < r.y0) r.y0 = y; if (y > r.y1) r.y1 = y;
      if (x === 0 || y === 0 || x === w - 1 || y === h - 1) r.border = true;
      if (x > 0 && comp[i - 1] < 0 && labels[i - 1] === l) { comp[i - 1] = id; stack.push(i - 1); }
      if (x < w - 1 && comp[i + 1] < 0 && labels[i + 1] === l) { comp[i + 1] = id; stack.push(i + 1); }
      if (y > 0 && comp[i - w] < 0 && labels[i - w] === l) { comp[i - w] = id; stack.push(i - w); }
      if (y < h - 1 && comp[i + w] < 0 && labels[i + w] === l) { comp[i + w] = id; stack.push(i + w); }
    }
  }
  return { comp, regions: out };
}

/** How many enclosed shapes each color has: regions not touching the image's edge, of at least
 *  minArea pixels. A letter on a sign is one, and so is each hole in it (the counters of o, e, a). */
export function enclosedCounts(labels, w, h, nLabels, minArea = 1) {
  const out = new Int32Array(nLabels);
  for (const r of regions(labels, w, h).regions) if (!r.border && r.area >= minArea) out[r.label]++;
  return out;
}

/** The smallest shape that matters, in pixels: over the enclosed regions of minArea or more, the
 *  narrowest typical width (twice the median distance to an edge along the region's ridge, plus
 *  one). null if the image has no enclosed region (a photo, a plain field). */
export function featureSize(labels, D, w, h, minArea) {
  const { comp, regions: R } = regions(labels, w, h), ridge = R.map(() => []);
  for (let y = 0; y < h; y++)
    for (let x = 0; x < w; x++) {
      const i = y * w + x, r = R[comp[i]];
      if (r.border || r.area < minArea) continue;
      let top = true;
      for (let dy = -1; dy <= 1 && top; dy++)
        for (let dx = -1; dx <= 1; dx++) {
          const xx = x + dx, yy = y + dy;
          if ((dx || dy) && xx >= 0 && yy >= 0 && xx < w && yy < h && comp[yy * w + xx] === comp[i] && D[yy * w + xx] > D[i]) { top = false; break; }
        }
      if (top) ridge[comp[i]].push(D[i]);
    }
  let best = null;
  for (const v of ridge) {
    if (!v.length) continue;
    v.sort((a, b) => a - b);
    const width = 2 * v[v.length >> 1] + 1;
    if (best == null || width < best) best = width;
  }
  return best;
}

// ---- analysis, tiling, the check, the size ----

/** Everything image to map needs about an image, worked out once: its colors, each pixel's color
 *  (labels), distances to edges, the enclosed shapes, the smallest feature. */
export function analyzeImage(rgba, w, h, { maxK = 8 } = {}) {
  const { clusters, labels } = clusterColors(rgba, w, h, { maxK });
  const D = edgeDistance(labels, w, h);
  const minArea = Math.max(6, Math.round(0.0002 * w * h));
  return { rgba, w, h, clusters, labels, D, minArea, enclosed: enclosedCounts(labels, w, h, clusters.length, minArea), feature: featureSize(labels, D, w, h, minArea), thin: new Map() };
}

/** Each tile's color (a cluster index) for an outW x outH map. mode: 'lines' (Keep lines: a
 *  pixel in a thin part, a stroke or a gap narrower than about 1.5 tiles, counts double, so a stroke
 *  covering a third of a tile wins it), 'majority' (the most pixels) or 'average' (the tile's
 *  average color, then its nearest cluster). Keep lines then repairs lost shapes (repairShapes). */
export function tileLabels(an, outW, outH, mode = 'lines', { repair = true } = {}) {
  const { w, h, labels, clusters } = an, n = clusters.length, out = new Uint8Array(outW * outH);
  let thin = null;
  if (mode === 'lines') {
    const r = Math.max(0.5, 0.75 * Math.max(w / outW, h / outH) - 0.5), key = r.toFixed(2);
    thin = an.thin.get(key);
    if (!thin) { thin = thinMask(an.D, w, h, r); an.thin.set(key, thin); }
  }
  const clearIdx = clusters.findIndex((c) => c.transparent), all = new Float64Array(outW * outH * n);
  for (let cy = 0; cy < outH; cy++) {
    const y0 = Math.floor((cy * h) / outH), y1 = Math.max(y0 + 1, Math.floor(((cy + 1) * h) / outH));
    for (let cx = 0; cx < outW; cx++) {
      const x0 = Math.floor((cx * w) / outW), x1 = Math.max(x0 + 1, Math.floor(((cx + 1) * w) / outW));
      let best = 0;
      if (mode === 'average') {
        let r = 0, g = 0, b = 0, a = 0, m = 0;
        for (let y = y0; y < y1; y++) for (let x = x0; x < x1; x++) { const p = (y * w + x) * 4, al = an.rgba[p + 3] / 255; r += LIN[an.rgba[p]] * al; g += LIN[an.rgba[p + 1]] * al; b += LIN[an.rgba[p + 2]] * al; a += al; m++; }
        if (clearIdx >= 0 && a / m < 0.5) best = clearIdx;
        else {
          const lab = linearToOklab([r / a, g / a, b / a]);
          let bd = Infinity;
          clusters.forEach((c, i) => { if (!c.transparent) { const d = dist2(c.lab, lab); if (d < bd) { bd = d; best = i; } } });
        }
      } else {
        const cnt = all.subarray((cy * outW + cx) * n, (cy * outW + cx + 1) * n);
        for (let y = y0; y < y1; y++) for (let x = x0; x < x1; x++) { const i = y * w + x; cnt[labels[i]] += thin && thin[i] ? 2 : 1; }
        for (let c = 1; c < n; c++) if (cnt[c] > cnt[best]) best = c;
      }
      out[cy * outW + cx] = best;
    }
  }
  if (mode === 'lines' && repair) repairShapes(an, out, outW, outH, all);
  return out;
}

/** Keep lines' last step: for each shape the check finds lost (a hole filled in, two letters run
 *  together), try giving one of the tiles around it the color that covers the next most of that
 *  tile (a quarter or more), and keep the change if fewer shapes are lost. A few tries a shape. */
function repairShapes(an, out, outW, outH, all) {
  const { w, h } = an, n = an.clusters.length;
  let chk = shapeCheck(an, out, outW, outH);
  for (let pass = 0; pass < 2 && chk.lost; pass++)
    for (const m of chk.missing) {
      const tx0 = Math.max(0, Math.floor((m.x * outW) / w) - 1), tx1 = Math.min(outW - 1, Math.floor((m.x1 * outW) / w) + 1);
      const ty0 = Math.max(0, Math.floor((m.y * outH) / h) - 1), ty1 = Math.min(outH - 1, Math.floor((m.y1 * outH) / h) + 1);
      const cand = [];
      for (let ty = ty0; ty <= ty1; ty++)
        for (let tx = tx0; tx <= tx1; tx++) {
          const t = ty * outW + tx, cnt = all.subarray(t * n, (t + 1) * n);
          let tot = 0; for (let c = 0; c < n; c++) tot += cnt[c];
          for (let c = 0; c < n; c++) if (c !== out[t] && cnt[c] >= 0.25 * tot) cand.push([cnt[c] / tot + (c === m.label ? 0.5 : 0), t, c]);
        }
      cand.sort((a, b) => b[0] - a[0]);
      for (const [, t, c] of cand.slice(0, 6)) {
        const old = out[t];
        out[t] = c;
        const c2 = shapeCheck(an, out, outW, outH);
        if (c2.lost < chk.lost) { chk = c2; break; }
        out[t] = old;
      }
    }
}

/** The topology check: is each enclosed shape of the image (a letter, a hole in a letter, a ring)
 *  still its own enclosed region on the map? Each enclosed region of the map is matched to the
 *  image's region most of its pixels come from; a shape no map region matches merged into another
 *  or vanished. {want, got, lost, missing: [{label, area, x, y}] (a pixel of each lost shape)}. */
export function shapeCheck(an, tiles, outW, outH) {
  const { w, h, labels } = an, full = an.shapes ??= regions(labels, w, h);
  const { comp: tc, regions: TR } = regions(tiles, outW, outH);
  const votes = TR.map(() => new Map());
  for (let cy = 0; cy < outH; cy++) {
    const y0 = Math.floor((cy * h) / outH), y1 = Math.max(y0 + 1, Math.floor(((cy + 1) * h) / outH));
    for (let cx = 0; cx < outW; cx++) {
      const t = tc[cy * outW + cx];
      if (TR[t].border) continue;
      const x0 = Math.floor((cx * w) / outW), x1 = Math.max(x0 + 1, Math.floor(((cx + 1) * w) / outW)), v = votes[t], l = tiles[cy * outW + cx];
      for (let y = y0; y < y1; y++) for (let x = x0; x < x1; x++) { const i = y * w + x; if (labels[i] === l) v.set(full.comp[i], (v.get(full.comp[i]) ?? 0) + 1); }
    }
  }
  const kept = new Set();
  for (const v of votes) { let best = -1, n = 0; for (const [r, c] of v) if (c > n) { n = c; best = r; } if (best >= 0) kept.add(best); }
  const want = [], missing = [];
  full.regions.forEach((r, id) => { if (!r.border && r.area >= an.minArea) { want.push(id); if (!kept.has(id)) missing.push(id); } });
  const where = missing.map((id) => { const r = full.regions[id]; return { id, label: r.label, area: r.area, x: r.x0, y: r.y0, x1: r.x1, y1: r.y1 }; });
  return { want: want.length, got: want.length - missing.length, lost: missing.length, missing: where };
}

/** The suggested longest side: at least the image's longest side over its smallest feature (so
 *  strokes and holes are a tile or more), then up until the check loses nothing. {size, feature,
 *  lost, over}: over when even maxSide loses shapes (size is then maxSide); null for an image
 *  with no enclosed shapes. */
export function suggestSize(an, maxSide = 100, mode = 'lines') {
  if (an.feature == null || !an.enclosed.some((c) => c)) return null;
  const L = Math.max(an.w, an.h), base = Math.max(4, Math.ceil(L / Math.max(1, an.feature)));
  const at = (side) => { const [w, h] = fitSize(an.w, an.h, side); return shapeCheck(an, tileLabels(an, w, h, mode), w, h).lost; };
  for (let side = Math.min(base, maxSide), tries = 0; tries < 40; tries++) {
    const lost = at(side);
    if (!lost) return { size: side, feature: an.feature, lost: 0, over: false };
    if (side >= maxSide) return { size: maxSide, feature: an.feature, lost, over: true };
    side = Math.min(maxSide, side + Math.max(1, Math.round(side * 0.03)));
  }
  return { size: maxSide, feature: an.feature, lost: at(maxSide), over: true };
}

/** The image cropped to its opaque pixels (alpha >= 128): {rgba, w, h}; as is if nothing to trim. */
export function trimClear(rgba, w, h) {
  let x0 = w, y0 = h, x1 = -1, y1 = -1;
  for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) if (rgba[(y * w + x) * 4 + 3] >= ALPHA_MIN) { if (x < x0) x0 = x; if (x > x1) x1 = x; if (y < y0) y0 = y; if (y > y1) y1 = y; }
  if (x1 < 0 || (x0 === 0 && y0 === 0 && x1 === w - 1 && y1 === h - 1)) return { rgba, w, h };
  const W = x1 - x0 + 1, H = y1 - y0 + 1, out = new Uint8ClampedArray(W * H * 4);
  for (let y = 0; y < H; y++) out.set(rgba.subarray(((y + y0) * w + x0) * 4, ((y + y0) * w + x0 + W) * 4), y * W * 4);
  return { rgba: out, w: W, h: H };
}

/** A map from an image's pixels: size [w, h] tiles, then roads, rivers, shoals and pipes joined.
 *  With analysis (analyzeImage) and mapping (a terrain id per cluster): each tile's cluster by
 *  sample ('lines', 'majority' or 'average', tileLabels), then that cluster's one terrain.
 *  Without: each tile the terrain nearest its pixels ('majority') or its average ('average').
 *  dither: average colors to the nearest terrain in the palette with error diffusion (photos). */
export function imageToMap(cat, rgba, imgW, imgH, { size, palette, dither = false, sample = 'majority', name = '', analysis = null, mapping = null }) {
  const [w, h] = size;
  const ids = analysis && mapping && !dither ? Array.from(tileLabels(analysis, w, h, sample), (l) => mapping[l])
    : sample === 'majority' && !dither ? quantizeMajority(rgba, imgW, imgH, w, h, palette)
    : quantize(sampleCells(rgba, imgW, imgH, w, h), w, palette, { dither });
  const m = newMap(w, h, ID.plain, name);
  m.terrain = ids;
  return autotile(cat, m);
}
