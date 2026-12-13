// A flat picture of a map (web/editor.js): the PNG preview export and the image-to-map preview.
// Each tile a block of its terrain's color, roads, rivers and pipes as lines toward their arms,
// buildings as squares in their army's color, units as dots. Drawn into an RGBA buffer, so it
// needs no canvas (node tests/map-png.test.mjs) and no AWBW art (which can't be read back from a
// canvas: AWBW's images carry no CORS headers).
import { idAt } from './map-core.js';

const C = {
  plain: '#8fcf5c', wood: '#2f7a35', mountain: '#8b5a2b', sea: '#2357c6', shoal: '#e9d89e', reef: '#2a7a86', river: '#4fa3e6',
  road: '#a3a3a3', bridge: '#b8a07a', pipe: '#5d6878', seam: '#8a94a4', rubble: '#a08a70', silo: '#7a7f3a', 'silo-empty': '#9a9a6a',
  teleport: '#000000', neutral: '#ececec', outline: '#1f2430',
};
const rgb = (hex) => { const n = parseInt(hex.slice(1), 16); return [n >> 16, (n >> 8) & 255, n & 255]; };

/** {width, height, data: Uint8ClampedArray RGBA} of m at tile pixels a tile. countryColors:
 *  {code: '#rrggbb'}. units: draw the units (default true). */
export function renderMap(cat, m, { tile = 12, countryColors = {}, units = true } = {}) {
  const W = m.width * tile, H = m.height * tile, data = new Uint8ClampedArray(W * H * 4);
  const rect = (x0, y0, w, h, hex) => {
    const [r, g, b] = rgb(hex);
    for (let y = Math.max(0, y0 | 0); y < Math.min(H, (y0 + h) | 0); y++)
      for (let x = Math.max(0, x0 | 0); x < Math.min(W, (x0 + w) | 0); x++) { const p = (y * W + x) * 4; data[p] = r; data[p + 1] = g; data[p + 2] = b; data[p + 3] = 255; }
  };
  const disc = (cx, cy, rad, hex) => {
    const [r, g, b] = rgb(hex);
    for (let y = Math.floor(cy - rad); y <= cy + rad; y++)
      for (let x = Math.floor(cx - rad); x <= cx + rad; x++) {
        if (x < 0 || y < 0 || x >= W || y >= H || (x + 0.5 - cx) ** 2 + (y + 0.5 - cy) ** 2 > rad * rad) continue;
        const p = (y * W + x) * 4; data[p] = r; data[p + 1] = g; data[p + 2] = b; data[p + 3] = 255;
      }
  };
  const tri = (x0, y0, s, hex) => {   // a mountain: a triangle on the tile's lower part
    for (let row = 0; row < s; row++) { const half = (row * 0.5) | 0; rect(x0 + s / 2 - half - 1, y0 + row, 2 * half + 2, 1, hex); }
  };
  const t = tile, lw = Math.max(2, Math.round(t / 3));
  for (let y = 0; y < m.height; y++)
    for (let x = 0; x < m.width; x++) {
      const e = cat.byId.get(idAt(m, x, y)), X = x * t, Y = y * t;
      const k = e?.kind ?? 'plain';
      const base = { building: 'plain', road: 'plain', river: 'plain', pipe: 'plain', seam: 'plain', rubble: 'plain', silo: 'plain', 'silo-empty': 'plain', bridge: 'sea' }[k] ?? k;
      rect(X, Y, t, t, C[base] ?? C.plain);
      if (k === 'wood') { rect(X + t * 0.2, Y + t * 0.2, t * 0.25, t * 0.25, '#1f5a28'); rect(X + t * 0.55, Y + t * 0.5, t * 0.25, t * 0.25, '#1f5a28'); }
      // A mountain: a triangle on plain; under 8 px a tile, a solid block (a triangle that small
      // reads as noise, and a field of them hides the shape a map draws).
      if (k === 'mountain' && t >= 8) { rect(X, Y, t, t, C.plain); tri(X + t * 0.1, Y + t * 0.15, Math.round(t * 0.8), C.mountain); }
      if (k === 'road' || k === 'river' || k === 'pipe') {
        const hex = C[k], o = (t - lw) / 2;
        rect(X + o, Y + o, lw, lw, hex);
        for (const s of e.arms ?? '') {
          if (s === 'n') rect(X + o, Y, lw, o + 1, hex);
          if (s === 's') rect(X + o, Y + o + lw - 1, lw, t - o - lw + 1, hex);
          if (s === 'w') rect(X, Y + o, o + 1, lw, hex);
          if (s === 'e') rect(X + o + lw - 1, Y + o, t - o - lw + 1, lw, hex);
        }
      }
      if (k === 'bridge' || k === 'seam' || k === 'rubble') {
        const o = (t - lw) / 2;
        if (e.axis === 'h') rect(X, Y + o, t, lw, C[k]); else rect(X + o, Y, lw, t, C[k]);
      }
      if (k === 'silo' || k === 'silo-empty') disc(X + t / 2, Y + t / 2, t * 0.3, C[k]);
      if (k === 'building') {
        const hex = e.country ? countryColors[e.country] ?? '#888888' : C.neutral, m1 = Math.max(1, Math.round(t * 0.12));
        rect(X + m1, Y + m1, t - 2 * m1, t - 2 * m1, C.outline);
        rect(X + m1 + 1, Y + m1 + 1, t - 2 * m1 - 2, t - 2 * m1 - 2, hex);
        if (e.building === 'HQ') rect(X + t * 0.35, Y + t * 0.35, t * 0.3, t * 0.3, C.outline);
        if (e.building === 'Base') rect(X + m1 + 1, Y + t * 0.6, t - 2 * m1 - 2, Math.max(1, t * 0.12), C.outline);
        if (e.building === 'Airport') rect(X + t * 0.45, Y + m1 + 1, Math.max(1, t * 0.12), t - 2 * m1 - 2, C.outline);
        if (e.building === 'Port') rect(X + m1 + 1, Y + t * 0.3, t - 2 * m1 - 2, Math.max(1, t * 0.12), '#2357c6');
      }
    }
  if (units)
    for (const u of m.units) {
      const cx = u.x * t + t / 2, cy = u.y * t + t / 2;
      disc(cx, cy, t * 0.34, '#ffffff');
      disc(cx, cy, t * 0.26, countryColors[u.country] ?? '#888888');
    }
  return { width: W, height: H, data };
}
