// The map editor page (/editor): paint an AWBW map on libaw's board, in AWBW's art or libaw's.
// The model and every rule are in map-core.js (the map, joining, symmetry, AWBW's map text),
// map-image.js (image to map), map-check.js (hints) and map-png.js (the PNG); this file is the
// page: the board, tools, palette, panes, keys and touch. Everything stays in the browser: the
// draft is kept in localStorage (one map), and export is how a map is kept or taken to AWBW.
import { mountControls, initTheme, initLook, initMenu, initSound } from './controls.js';
import { Board, TILE } from '/libaw/web/js/board.js';
import { awbwArt, awbwWaterName, awbwUnitName, spriteId, AWBW_COUNTRIES, AWBW_BASE, AWBW_STILL_BASE } from '/libaw/web/js/art.js';
import { COUNTRY_COLOURS } from '/libaw/web/js/game.js';
import * as M from './map-core.js';
import { buildPalette, fitSize, imageToMap, TERRAIN_COLORS, analyzeImage, defaultMapping, suggestSize, shapeCheck, tileLabels, trimClear } from './map-image.js';
import { checkMap, armies } from './map-check.js';
import { renderMap } from './map-png.js';

const $ = (id) => document.getElementById(id);
const SVGNS = 'http://www.w3.org/2000/svg';
const RELAY = (window.BATTLE_LAB_RELAY || '').replace(/\/$/, '');
const STORE = 'battle-lab-editor';
export const PLAY_KEY = 'battle-lab-play-map';   // sessionStorage: the map for the Campaign page (see playMap)
const NEUTRAL = { team: '#c9ccd3', dark: '#7c818d', light: '#eef0f3' };

mountControls();
initTheme();
initMenu();
initSound();   // no game here: the Endless soundtrack's themes in turn
const look = initLook((k) => { if (['art', 'anim', 'shoals'].includes(k)) { newBoard(); drawPalettes(); } });

// ---------------------------------------------------------------------------------------------
// Data: libaw's tables (vendored at /libaw/), its sprites, AWBW's sprite-sheet table.
const [terrainT, tmap, unitT, sprites, water] = await Promise.all([
  fetch('/libaw/data/terrain.json').then((r) => r.json()),
  fetch('/libaw/web/assets/terrain-map.json').then((r) => r.json()),
  fetch('/libaw/data/units.json').then((r) => r.json()),
  fetch('/libaw/web/assets/sprites.svg').then((r) => r.text()),
  fetch('/awbw-water.json').then((r) => (r.ok ? r.json() : null)).catch(() => null),
]);
$('sprites').innerHTML = sprites;
const cat = M.makeCatalog(terrainT, tmap, AWBW_COUNTRIES);
const KINDS = Object.keys(unitT);

// ---------------------------------------------------------------------------------------------
// State
const ui = {
  tool: 'brush', size: 1, mode: 'none', join: true, swap: true,
  brush: { type: 'terrain', id: M.ID.plain },
  bcountry: 'os', ucountry: 'os', sides: ['os', 'bm', 'ge', 'yc'],
  zoom: 0, hl: null, pane: 'terrain',
};
let map = M.newMap(20, 15, M.ID.plain);
const undo = [], redo = [];
let dirty = false;   // edited since New map / import (New map asks first)

function load() {
  try {
    const s = JSON.parse(localStorage.getItem(STORE) || 'null');
    if (!s) return;
    map = M.fromJson(cat, s.map, KINDS).map;
    Object.assign(ui, { ...s.ui, brush: s.ui?.brush ?? ui.brush, zoom: 0, hl: null });
    dirty = !!s.dirty;
  } catch { /* a broken draft: start fresh */ }
}
let saveT = 0;
function save() {
  clearTimeout(saveT);
  saveT = setTimeout(() => {
    try {
      const { tool, size, mode, join, swap, brush, bcountry, ucountry, sides, pane } = ui;
      localStorage.setItem(STORE, JSON.stringify({ map: M.toJson(map), dirty, ui: { tool, size, mode, join, swap, brush, bcountry, ucountry, sides, pane } }));
    } catch { toast('Couldn’t keep the draft in this browser (storage full or private mode): export to keep it.'); }
  }, 400);
}
load();

const snap = () => M.cloneMap(map);
function pushUndo(before) { undo.push(before); if (undo.length > 200) undo.shift(); redo.length = 0; dirty = true; changed(); }
function doUndo() { if (!undo.length) return; redo.push(snap()); setMap(undo.pop()); }
function doRedo() { if (!redo.length) return; undo.push(snap()); setMap(redo.pop()); }
function setMap(m, { fit = false } = {}) {
  const resized = m.width !== map.width || m.height !== map.height;
  map = m;
  $('name').value = map.name || '';
  changed({ full: true });
  if (resized || fit) fitZoom();
}

// ---------------------------------------------------------------------------------------------
// The board
const svg = $('board');
let board = null;
function makeArt() {
  if (look.art === 'libaw') return null;
  const base = look.anim ? AWBW_BASE : AWBW_STILL_BASE;
  const countries = Object.fromEntries(cat.order.map((c) => [c, c]));
  if (!water) return awbwArt(countries, { base });
  const sheet = { url: water.sheet, width: water.width, height: water.height, weathers: water.tiles ?? {} };
  if (look.shoals !== 'custom') return awbwArt(countries, { base, sheet });
  const tiles = water.tiles?.clear ?? {};
  const idAt = (x, y) => M.idAt(map, x, y);
  return awbwArt(countries, { base, sheet, nameAt: (id, x, y) => {
    if (id !== M.ID.sea && M.kindOf(cat, id) !== 'shoal') return null;
    const n = awbwWaterName(idAt, x, y);
    return n && tiles[n] ? n : null;
  } });
}
function newBoard() {
  board?.destroy();
  board = new Board(svg, tmap, { art: makeArt(), capCounts: false, weatherBadge: false });
  board.onHover = (t) => status(t);
  changed({ full: true, quiet: true });
}

// Each army's colors on the board (libaw's art reads --team, --team-dark, --team-light by .p0 ...
// in the order the board is given): AWBW's army colors, not libaw's seat colors.
const teamStyle = document.head.appendChild(document.createElement('style'));
const shade = (hex, to, t) => `color-mix(in srgb, ${hex} ${100 - t}%, ${to})`;
const teamVars = (c) => (c ? `--team:${COUNTRY_COLOURS[c]};--team-dark:${shade(COUNTRY_COLOURS[c], 'black', 40)};--team-light:${shade(COUNTRY_COLOURS[c], 'white', 60)};` : `--team:${NEUTRAL.team};--team-dark:${NEUTRAL.dark};--team-light:${NEUTRAL.light};`);
function setTeams(order) {
  teamStyle.textContent = order.map((c, i) => `#board .p${i}{${teamVars(c)}}`).join('') + `#board .pn{${teamVars(null)}}`;
}

let raf = 0, pending = { full: false };
/** The map changed: redraw (once a frame), keep the draft, refresh the panes. */
function changed({ full = false, quiet = false } = {}) {
  pending.full ||= full;
  if (!raf) raf = requestAnimationFrame(() => { raf = 0; const p = pending; pending = { full: false }; draw(p); });
  if (!quiet) save();
  refreshPanes();
}
let lastBld = null, lastHead = null;
function draw({ full }) {
  if (!board) return;
  const st = M.boardState(cat, map);
  const order = M.countriesOf(cat, map).slice(0, 8);
  setTeams(order);
  // A building that came or went changes its neighbors' joins (seas, shoals): draw every tile.
  const bsig = st.buildings.map(([x, y, b]) => `${x},${y}`).join('|');
  if (full || bsig !== lastBld) board._look = [];
  lastBld = bsig;
  const marks = {};
  if (ui.hl?.length) marks.pick = new Set(ui.hl.map(([x, y]) => `${x},${y}`));
  if (preview?.length) marks.sel = new Set(preview.map(([x, y]) => `${x},${y}`));
  board.draw(st, { order, marks });
  overlay();
  // Tall sprites (an HQ on the top row) give the board headroom: size its element again.
  if (!ui.zoom || board.headroom !== lastHead) { lastHead = board.headroom; ui.fitted !== false ? fitZoom() : setZoom(ui.zoom); }
}

/** Over the board: libaw's art has no teleport tile (it draws a plain), so mark them; and the
 *  symmetry's axes. */
function overlay() {
  const L = board.layers;
  if (!L) return;
  L.fx.replaceChildren();
  const el = (n, a, p) => { const e = document.createElementNS(SVGNS, n); for (const [k, v] of Object.entries(a)) e.setAttribute(k, v); p.appendChild(e); return e; };
  if (look.art === 'libaw')
    map.terrain.forEach((id, i) => {
      if (id !== M.ID.teleport) return;
      const x = (i % map.width) * TILE, y = ((i / map.width) | 0) * TILE;
      el('rect', { x, y, width: TILE, height: TILE, fill: '#0b0a12' }, L.under);
      el('circle', { cx: x + TILE / 2, cy: y + TILE / 2, r: TILE * 0.3, fill: 'none', stroke: '#8e5ad6', 'stroke-width': 3 }, L.under);
    });
  const W = map.width * TILE, H = map.height * TILE, line = { stroke: '#ffcf3a', 'stroke-width': 2, 'stroke-dasharray': '6 5', opacity: 0.8, 'pointer-events': 'none' };
  const mode = ui.mode === 'rot90' && map.width !== map.height ? 'rot180' : ui.mode;
  if (mode === 'x' || mode === 'xy') el('line', { x1: W / 2, y1: 0, x2: W / 2, y2: H, ...line }, L.fx);
  if (mode === 'y' || mode === 'xy') el('line', { x1: 0, y1: H / 2, x2: W, y2: H / 2, ...line }, L.fx);
  if (mode === 'rot180' || mode === 'rot90') el('circle', { cx: W / 2, cy: H / 2, r: 6, fill: '#ffcf3a', opacity: 0.85, 'pointer-events': 'none' }, L.fx);
}

// ---------------------------------------------------------------------------------------------
// Zoom and pan: the board's element is sized to the zoom (px a tile) inside a scrolling frame.
const wrap = $('wrap');
const ZMIN = 6, ZMAX = 96;
function setZoom(z, at = null) {
  const head = board?.headroom ?? 1;
  z = Math.max(ZMIN, Math.min(ZMAX, z));
  const r = wrap.getBoundingClientRect(), sr = svg.getBoundingClientRect();
  // Keep the map point under `at` (client coordinates; default the frame's middle) where it is.
  const ax = at ? at[0] : r.left + r.width / 2, ay = at ? at[1] : r.top + r.height / 2;
  const fx = sr.width ? (ax - sr.left) / sr.width : 0.5, fy = sr.height ? (ay - sr.top) / sr.height : 0.5;
  ui.zoom = z;
  svg.style.width = `${Math.round(map.width * z)}px`;
  svg.style.height = `${Math.round((map.height + head) * z)}px`;
  placeBoard();
  const nr = svg.getBoundingClientRect();
  wrap.scrollLeft += nr.left + fx * nr.width - ax;
  wrap.scrollTop += nr.top + fy * nr.height - ay;
}
/** Centers the board in its frame, on whole pixels: the board puts its tiles' edges on pixel
 *  edges from where its element is, and a fractional position (the frame's own, or half the
 *  room left over) showed as a seam between every row. */
function placeBoard() {
  const r = wrap.getBoundingClientRect(), w = parseFloat(svg.style.width) || 0, h = parseFloat(svg.style.height) || 0;
  const frac = (v) => { const f = v - Math.floor(v); return f ? 1 - f : 0; };
  const mx = Math.max(12, Math.floor((wrap.clientWidth - w) / 2)), my = Math.max(12, Math.floor((wrap.clientHeight - h) / 2));
  svg.style.margin = `${my + frac(r.top + wrap.clientTop)}px 0 0 ${mx + frac(r.left + wrap.clientLeft)}px`;
}
function fitZoom() {
  const r = wrap.getBoundingClientRect(), head = board?.headroom ?? 1;
  if (!r.width) return;
  setZoom(Math.floor(Math.min((r.width - 24) / map.width, (r.height - 24) / (map.height + head))));
  ui.zoom = ui.zoom || 1;
}
new ResizeObserver(() => { if (ui.fitted !== false) fitZoom(); else placeBoard(); }).observe(wrap);
$('zin').onclick = () => { ui.fitted = false; setZoom(ui.zoom * 1.25); };
$('zout').onclick = () => { ui.fitted = false; setZoom(ui.zoom / 1.25); };
$('zfit').onclick = () => { ui.fitted = true; fitZoom(); };
wrap.addEventListener('wheel', (e) => {
  if (!(e.ctrlKey || e.metaKey)) return;   // a trackpad pinch (or Ctrl+wheel) zooms; a plain wheel scrolls
  e.preventDefault();
  ui.fitted = false;
  setZoom(ui.zoom * Math.exp(-e.deltaY * 0.01), [e.clientX, e.clientY]);
}, { passive: false });

// ---------------------------------------------------------------------------------------------
// Painting: pointers on the board. One finger or the mouse paints; two fingers pinch and pan; the
// middle button, right button or Space + drag pans. A touch waits a moment before painting, so
// a second finger landing turns it into a pinch with nothing painted.
const touches = new Map();
let stroke = null, gesture = null, panDrag = null, spaceDown = false, preview = null;
const tileAt = (e) => board?.tileOf(e) ?? null;

function sides() {
  if (!ui.swap) return [];
  const four = ui.mode === 'xy' || (ui.mode === 'rot90' && map.width === map.height);
  return ui.sides.slice(0, four ? 4 : 2);
}
const opts = () => ({ mode: ui.mode, sides: sides(), join: ui.join });

function beginStroke(t, e) {
  if (e?.altKey || ui.tool === 'pick') { pick(t); return; }
  stroke = { before: snap(), start: t, last: null, did: false };
  if (ui.tool === 'rect') { preview = M.rectCells(map, t, t); changed({ quiet: true }); return; }
  if (ui.tool === 'fill') { applyFill(t); return; }
  strokeTo(t);
}
function strokeTo(t) {
  if (!stroke || !t) return;
  if (ui.tool === 'rect') { preview = M.rectCells(map, stroke.start, t); stroke.last = t; changed({ quiet: true }); return; }
  if (ui.tool !== 'brush' && ui.tool !== 'erase') return;
  // Every tile on the way from the last one (a fast drag skips tiles).
  const pts = stroke.last ? lineCells(stroke.last, t) : [t];
  stroke.last = t;
  for (const [x, y] of pts) applyAt(x, y);
}
function applyAt(x, y) {
  const b = ui.brush;
  if (ui.tool === 'erase') { M.placeUnits(map, M.brushCells(map, x, y, ui.size), null, null, opts()); stroke.did = true; changed({ quiet: true }); return; }
  if (b.type === 'unit') M.placeUnits(map, [[x, y]], b.kind, b.country, opts());
  else M.paint(cat, map, M.brushCells(map, x, y, ui.size), b.id, opts());
  stroke.did = true;
  changed({ quiet: true });
}
function applyFill(t) {
  if (ui.brush.type !== 'terrain') { toast('Fill paints terrain: pick a terrain or building first.'); stroke = null; return; }
  M.paint(cat, map, M.fillCells(cat, map, t[0], t[1]), ui.brush.id, opts());
  stroke.did = true;
  endStroke(true);
}
function endStroke(commit) {
  if (!stroke) return;
  const s = stroke;
  stroke = null;
  if (ui.tool === 'rect' && commit && preview) {
    const cells = preview;
    preview = null;
    if (ui.brush.type === 'unit') M.placeUnits(map, cells, ui.brush.kind, ui.brush.country, opts());
    else M.paint(cat, map, cells, ui.brush.id, opts());
    s.did = true;
  }
  preview = null;
  if (!commit) { map = s.before; changed({ full: true, quiet: true }); return; }
  if (s.did) pushUndo(s.before); else changed({ quiet: true });
}
function lineCells([x0, y0], [x1, y1]) {
  const out = [], dx = Math.abs(x1 - x0), dy = -Math.abs(y1 - y0), sx = x0 < x1 ? 1 : -1, sy = y0 < y1 ? 1 : -1;
  let err = dx + dy;
  for (;;) {
    out.push([x0, y0]);
    if (x0 === x1 && y0 === y1) return out;
    const e2 = 2 * err;
    if (e2 >= dy) { err += dy; x0 += sx; }
    if (e2 <= dx) { err += dx; y0 += sy; }
  }
}

svg.addEventListener('contextmenu', (e) => e.preventDefault());
svg.addEventListener('pointerdown', (e) => {
  if (!board) return;
  svg.setPointerCapture?.(e.pointerId);
  if (e.pointerType === 'touch') {
    touches.set(e.pointerId, [e.clientX, e.clientY]);
    if (touches.size === 2) {
      // A second finger: undo whatever the first started, and pinch.
      if (stroke) endStroke(false);
      clearTimeout(gesture?.wait);
      const [a, b] = [...touches.values()];
      gesture = { d: Math.hypot(a[0] - b[0], a[1] - b[1]), z: ui.zoom, mid: [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2] };
      return;
    }
    if (touches.size > 2) return;
    const t = tileAt(e);
    if (!t) return;
    // Wait a moment for a second finger before painting.
    gesture = { wait: setTimeout(() => { if (touches.size === 1 && !stroke) { beginStroke(t, e); if (gesture?.move) strokeTo(gesture.move); } gesture = null; }, 90) };
    return;
  }
  if (e.button === 1 || e.button === 2 || spaceDown) {
    panDrag = { x: e.clientX, y: e.clientY, sl: wrap.scrollLeft, st: wrap.scrollTop };
    svg.classList.add('panning');
    return;
  }
  if (e.button !== 0) return;
  const t = tileAt(e);
  if (t) beginStroke(t, e);
});
svg.addEventListener('pointermove', (e) => {
  if (e.pointerType === 'touch' && touches.has(e.pointerId)) {
    touches.set(e.pointerId, [e.clientX, e.clientY]);
    if (touches.size === 2 && gesture?.d) {
      const [a, b] = [...touches.values()];
      const d = Math.hypot(a[0] - b[0], a[1] - b[1]), mid = [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2];
      ui.fitted = false;
      setZoom(gesture.z * (d / gesture.d), mid);
      wrap.scrollLeft -= mid[0] - gesture.mid[0];
      wrap.scrollTop -= mid[1] - gesture.mid[1];
      gesture.mid = mid;
      return;
    }
    if (gesture?.wait) { gesture.move = tileAt(e); return; }
  }
  if (panDrag) { wrap.scrollLeft = panDrag.sl - (e.clientX - panDrag.x); wrap.scrollTop = panDrag.st - (e.clientY - panDrag.y); return; }
  const t = tileAt(e);
  if (stroke) { strokeTo(t); status(t); }
});
const up = (e) => {
  if (e.pointerType === 'touch') {
    touches.delete(e.pointerId);
    if (gesture?.wait) {
      // A tap: paint it now.
      clearTimeout(gesture.wait); gesture = null;
      const t = tileAt(e);
      if (t && e.type === 'pointerup') { beginStroke(t, e); endStroke(true); status(t); }
      return;
    }
    if (touches.size < 2 && gesture?.d) { if (!touches.size) gesture = null; return; }
  }
  if (panDrag) { panDrag = null; svg.classList.remove('panning'); return; }
  if (stroke) endStroke(e.type === 'pointerup');
};
svg.addEventListener('pointerup', up);
svg.addEventListener('pointercancel', up);

/** The eyedropper: the tile's terrain (or, on the Units pane, its unit) becomes the brush. */
function pick([x, y]) {
  const u = M.unitAt(map, x, y);
  if (u && (ui.pane === 'units' || ui.brush.type === 'unit')) {
    ui.brush = { type: 'unit', kind: u.kind, country: u.country };
    ui.ucountry = u.country;
    showPane('units');
  } else {
    const id = M.idAt(map, x, y), e = cat.get(id);
    const k = e?.kind;
    ui.brush = { type: 'terrain', id: ui.join && M.JOINED.has(k) ? M.kindRep(cat, k) : id };
    if (e?.kind === 'building') ui.bcountry = e.country ?? '';
    showPane('terrain');
  }
  setTool('brush');
  drawPalettes();
  toast(`Picked ${brushName()}`);
}

// ---------------------------------------------------------------------------------------------
// Tools and the toolbar
function setTool(t) {
  ui.tool = t;
  for (const b of document.querySelectorAll('.tbar .tool')) b.setAttribute('aria-pressed', String(b.dataset.tool === t));
  save();
}
for (const b of document.querySelectorAll('.tbar .tool')) b.onclick = () => setTool(b.dataset.tool);
$('size').value = String(ui.size);
$('size').onchange = () => { ui.size = Number($('size').value); save(); };
// Short names in the toolbar's select (its tooltip and the hints use the long ones).
const SYM_SHORT = { none: 'No symmetry', x: 'Mirror ↔', y: 'Mirror ↕', rot180: 'Rotate 180°', xy: 'Mirror 4-way', rot90: 'Rotate 90°' };
$('sym').innerHTML = Object.entries(M.SYMMETRY).map(([k, v]) => `<option value="${k}" title="${v}">${SYM_SHORT[k] ?? v}</option>`).join('');
$('sym').value = ui.mode;
$('sym').onchange = () => { ui.mode = $('sym').value; drawSides(); changed({ quiet: true }); save(); };
$('undo').onclick = doUndo;
$('redo').onclick = doRedo;
$('join').checked = ui.join;
$('join').onchange = () => { ui.join = $('join').checked; drawPalettes(); save(); };
$('swap').checked = ui.swap;
$('swap').onchange = () => { ui.swap = $('swap').checked; save(); };

// ---------------------------------------------------------------------------------------------
// The palette. Each swatch is the tile drawn as the board draws it (a hidden board's
// drawTileAlone), in the art chosen; units are their sprites.
const TERRAIN_SWATCHES = [
  ['Plain', M.ID.plain], ['Wood', M.ID.wood], ['Mountain', M.ID.mountain], ['Road', 'road'], ['Bridge', 'bridge'], ['River', 'river'],
  ['Sea', M.ID.sea], ['Shoal', 'shoal'], ['Reef', M.ID.reef], ['Pipe', 'pipe'], ['Pipe seam', 'seam'], ['Pipe rubble', 'rubble'],
  ['Missile silo', 111], ['Empty silo', 112], ['Teleport', M.ID.teleport],
];
const BUILDINGS = [['City', 'City'], ['Base', 'Base'], ['Airport', 'Airport'], ['Port', 'Port'], ['HQ', 'HQ'], ['Com Tower', 'ComTower'], ['Lab', 'Lab']];
const hidden = document.body.appendChild(document.createElementNS(SVGNS, 'svg'));
hidden.setAttribute('width', 0); hidden.setAttribute('height', 0); hidden.style.position = 'absolute';
let swBoard = null;
function tileSwatch(id, owner) {
  const s = document.createElementNS(SVGNS, 'svg');
  s.setAttribute('viewBox', `0 ${-TILE * 0.8} ${TILE} ${TILE * 1.8}`);
  s.setAttribute('aria-hidden', 'true');
  s.style.cssText = teamVars(owner) + '--ink:#1f2430';
  const st = { width: 1, height: 1, terrain: [id], buildings: cat.get(id)?.kind === 'building' ? [[0, 0, { terrain: id, owner: owner ?? null, capture: 20 }]] : [], units: {}, players: [] };
  swBoard.drawTileAlone(st, 0, 0, s);
  if (id === M.ID.teleport && look.art === 'libaw') {
    s.insertAdjacentHTML('beforeend', `<rect x="0" y="0" width="${TILE}" height="${TILE}" fill="#0b0a12"/><circle cx="${TILE / 2}" cy="${TILE / 2}" r="${TILE * 0.3}" fill="none" stroke="#8e5ad6" stroke-width="3"/>`);
  }
  return s;
}
function unitSwatch(kind, country) {
  if (look.art !== 'libaw') {
    const img = new Image();
    img.alt = '';
    img.src = `${look.anim ? AWBW_BASE : AWBW_STILL_BASE}${country}${awbwUnitName(kind)}.gif`;
    img.onerror = () => img.replaceWith(libawUnit(kind, country));
    return img;
  }
  return libawUnit(kind, country);
}
function libawUnit(kind, country) {
  const s = document.createElementNS(SVGNS, 'svg');
  s.setAttribute('viewBox', `0 0 ${TILE} ${TILE}`);
  s.style.cssText = teamVars(country) + '--ink:#1f2430';
  s.innerHTML = `<g class="unit"><use href="#${spriteId(kind)}" width="${TILE}" height="${TILE}"/></g>`;
  return s;
}
const sameBrush = (b) => JSON.stringify(b) === JSON.stringify(ui.brush);
function swatchButton(label, art, brush, { title = label, cls = '', disabled = false } = {}) {
  const b = document.createElement('button');
  b.type = 'button'; b.title = title; if (cls) b.className = cls;
  b.append(art, Object.assign(document.createElement('span'), { textContent: label }));
  b.setAttribute('aria-pressed', String(sameBrush(brush)));
  b.disabled = disabled;
  b.onclick = () => { ui.brush = brush; if (ui.tool === 'erase' || ui.tool === 'pick') setTool('brush'); drawPalettes(); save(); };
  return b;
}
function countryOptions(sel, withNeutral) {
  sel.innerHTML = (withNeutral ? '<option value="">Neutral</option>' : '') + cat.order.map((c) => `<option value="${c}">${cat.names[c]}</option>`).join('');
}
countryOptions($('bcountry'), true);
countryOptions($('ucountry'), false);
$('bcountry').onchange = () => {
  ui.bcountry = $('bcountry').value;
  // Keep painting the same building type, for the new army.
  const e = cat.get(ui.brush.id);
  if (ui.brush.type === 'terrain' && e?.kind === 'building') ui.brush = { type: 'terrain', id: M.buildingId(cat, e.building, ui.bcountry) ?? M.buildingId(cat, 'City', ui.bcountry) };
  drawPalettes(); save();
};
$('ucountry').onchange = () => {
  ui.ucountry = $('ucountry').value;
  if (ui.brush.type === 'unit') ui.brush = { ...ui.brush, country: ui.ucountry };
  drawPalettes(); save();
};
function drawPalettes() {
  swBoard?.destroy();
  swBoard = new Board(hidden, tmap, { art: look.art === 'libaw' ? null : awbwArt(Object.fromEntries(cat.order.map((c) => [c, c])), { base: look.anim ? AWBW_BASE : AWBW_STILL_BASE }) });
  $('bcountry').value = ui.bcountry; $('ucountry').value = ui.ucountry;
  $('bdot').style.background = ui.bcountry ? COUNTRY_COLOURS[ui.bcountry] : NEUTRAL.team;
  $('udot').style.background = COUNTRY_COLOURS[ui.ucountry];
  const terr = $('sw-terrain');
  terr.replaceChildren();
  if (ui.join) {
    for (const [label, v] of TERRAIN_SWATCHES) {
      const id = typeof v === 'string' ? M.kindRep(cat, v) : v;
      if (!cat.has(id)) continue;
      terr.append(swatchButton(label, tileSwatch(id, null), { type: 'terrain', id }));
    }
  } else {
    // Every piece, for placing one exactly (joining off).
    for (const e of cat.byId.values()) if (e.kind !== 'building') terr.append(swatchButton(e.name.replace(/([a-z])([A-Z])/g, '$1 $2'), tileSwatch(e.id, null), { type: 'terrain', id: e.id }, { title: `${e.name} (${e.id})` }));
  }
  const blds = $('sw-buildings');
  blds.replaceChildren();
  for (const [label, type] of BUILDINGS) {
    const id = M.buildingId(cat, type, ui.bcountry);
    if (id == null) { blds.append(swatchButton(label, tileSwatch(M.buildingId(cat, 'City', ''), null), { type: 'none' }, { disabled: true, title: 'No neutral HQ on AWBW' })); continue; }
    blds.append(swatchButton(label, tileSwatch(id, ui.bcountry || null), { type: 'terrain', id }, { title: `${cat.get(id).name} (${id})` }));
  }
  const us = $('sw-units');
  us.replaceChildren();
  for (const kind of KINDS) us.append(swatchButton(kind, unitSwatch(kind, ui.ucountry), { type: 'unit', kind, country: ui.ucountry }, { cls: 'u', title: `${cat.names[ui.ucountry]} ${kind} (${unitT[kind].cost.toLocaleString()} G)` }));
  drawSides();
  status(null);
}
function drawSides() {
  const four = ui.mode === 'xy' || ui.mode === 'rot90';
  const row = $('sides');
  row.replaceChildren();
  ui.sides.slice(0, four ? 4 : 2).forEach((c, i) => {
    const sel = document.createElement('select');
    sel.setAttribute('aria-label', `Army ${i + 1}`);
    countryOptions(sel, false);
    sel.value = c;
    sel.onchange = () => { ui.sides[i] = sel.value; save(); };
    if (i) row.append(Object.assign(document.createElement('span'), { textContent: '→', className: 'hint' }));
    row.append(sel);
  });
}
const brushName = () => {
  const b = ui.brush;
  if (b.type === 'unit') return `${cat.names[b.country]} ${b.kind}`;
  const e = cat.get(b.id);
  if (!e) return '';
  return ui.join && M.JOINED.has(e.kind) ? { road: 'Road', river: 'River', pipe: 'Pipe', shoal: 'Shoal', bridge: 'Bridge', seam: 'Pipe seam', rubble: 'Pipe rubble' }[e.kind] : e.name;
};

// ---------------------------------------------------------------------------------------------
// Panes
function showPane(p) {
  ui.pane = p;
  for (const b of document.querySelectorAll('.seg [data-pane]')) b.setAttribute('aria-pressed', String(b.dataset.pane === p));
  for (const d of document.querySelectorAll('.ed-side .pane')) d.hidden = d.dataset.pane !== p;
  if (p === 'map') { $('rs-w').value = map.width; $('rs-h').value = map.height; }
  if (p !== 'check' && ui.hl) { ui.hl = null; changed({ quiet: true }); }
  save();
}
for (const b of document.querySelectorAll('.seg [data-pane]')) b.onclick = () => showPane(b.dataset.pane);

let paneT = 0;
function refreshPanes() {
  $('undo').disabled = !undo.length; $('redo').disabled = !redo.length;
  $('dims').textContent = `${map.width}×${map.height}`;
  clearTimeout(paneT);
  paneT = setTimeout(() => {
    // Armies: units and buildings each.
    const A = armies(cat, map);
    const t = $('counts');
    t.innerHTML = '<tr><th>Army</th><th>Units</th><th>HQ</th><th>Cities</th><th>Bases</th><th>Air</th><th>Ports</th></tr>' +
      (A.length ? A.map((a) => `<tr><td><span class="cdot" style="background:${COUNTRY_COLOURS[a.code]}"></span> ${a.name}</td><td>${a.units}</td><td>${a.hq}</td><td>${a.props.City ?? 0}</td><td>${a.props.Base ?? 0}</td><td>${a.props.Airport ?? 0}</td><td>${a.props.Port ?? 0}</td></tr>`).join('')
        : '<tr><td colspan="7" class="hint">No armies yet</td></tr>');
    // Hints.
    const hints = checkMap(cat, map, { unitTable: unitT });
    const n = hints.filter((h) => h.level === 'warn').length;
    $('warn-n').textContent = n ? `(${n})` : '';
    const ul = $('hints');
    ul.replaceChildren(...hints.map((h) => {
      const li = document.createElement('li');
      li.className = `${h.level}${h.cells.length ? ' has' : ''}`;
      li.textContent = h.text;
      if (h.cells.length) li.onclick = () => {
        const on = li.classList.toggle('on');
        for (const o of ul.children) if (o !== li) o.classList.remove('on');
        ui.hl = on ? h.cells : null;
        changed({ quiet: true });
      };
      return li;
    }));
  }, 150);
}

function status(t) {
  const s = $('status');
  if (!t) { s.textContent = `${brushName()} · ${{ brush: 'Brush', fill: 'Fill', rect: 'Rectangle', pick: 'Eyedropper', erase: 'Erase units' }[ui.tool]}${ui.mode !== 'none' ? ` · ${M.SYMMETRY[ui.mode]}` : ''}`; return; }
  const [x, y] = t, e = cat.get(M.idAt(map, x, y)), u = M.unitAt(map, x, y);
  s.textContent = `(${x}, ${y}) ${e?.name ?? '?'}${u ? ` · ${cat.names[u.country]} ${u.kind}` : ''}`;
}

// ---------------------------------------------------------------------------------------------
// The Map pane: name, new, resize, import, export, play.
$('name').value = map.name || '';
$('name').oninput = () => { map.name = $('name').value; save(); };
const ANCH = ['nw', 'n', 'ne', 'w', 'c', 'e', 'sw', 's', 'se'];
$('anchor').innerHTML = ANCH.map((a) => `<label title="${a}"><input type="radio" name="anchor" value="${a}"${a === 'nw' ? ' checked' : ''}></label>`).join('');
$('new').onclick = () => {
  if (dirty && !confirm('Start a new map? This clears the map you have here. Export it first to keep it.')) return;
  const w = M.clampSide($('new-w').value), h = M.clampSide($('new-h').value);
  const before = snap();
  setMap(M.newMap(w, h, Number($('new-fill').value)), { fit: true });
  undo.push(before); redo.length = 0; dirty = false; save();
};
$('resize').onclick = () => {
  const w = M.clampSide($('rs-w').value), h = M.clampSide($('rs-h').value);
  const a = document.querySelector('input[name=anchor]:checked')?.value ?? 'nw';
  const before = snap();
  setMap(M.resize(cat, map, w, h, { ...M.anchorOffset(a, map, { width: w, height: h }), fill: Number($('rs-fill').value) }), { fit: true });
  pushUndo(before);
};

/** Reads text as the editor's JSON, a libaw game, a units list or AWBW's map text. */
function importText(text, name = '') {
  text = String(text ?? '').trim();
  if (!text) return;
  try {
    if (text.startsWith('{') || text.startsWith('[')) return useMap(M.fromJson(cat, text, KINDS), name);
    const us = M.parseUnitsText(cat, text, KINDS);
    if (us.length && !/^\s*-?\d+\s*[,;\s]/.test(text.split(/\n/).find((l) => l.trim() && !l.startsWith('#')) ?? '')) {
      const before = snap();
      let off = 0;
      for (const u of us) { if (M.inMap(map, u.x, u.y)) M.setUnit(map, u.x, u.y, u.kind, u.country); else off++; }
      pushUndo(before);
      toast(`Added ${us.length - off} unit${us.length - off === 1 ? '' : 's'}${off ? ` (${off} off the map)` : ''}.`);
      return;
    }
    useMap(M.fromCsv(cat, text, name), name);
  } catch (err) { toast(err.message || String(err), 6000); }
}
function useMap({ map: m, warnings }, name) {
  if (name && !m.name) m.name = name;
  const before = snap();
  setMap(m, { fit: true });
  pushUndo(before);
  toast(warnings.length ? warnings.join(' ') : `Opened ${m.width}×${m.height}${m.name ? ` “${m.name}”` : ''}.`, warnings.length ? 7000 : 3000);
}
$('i-go').onclick = () => importText($('i-text').value);
$('i-file').onchange = async () => {
  const f = $('i-file').files?.[0];
  if (!f) return;
  importText(await f.text(), f.name.replace(/\.(txt|csv|json)$/i, ''));
  $('i-file').value = '';
};
// Drop a map file or an image on the board.
wrap.addEventListener('dragover', (e) => { e.preventDefault(); });
wrap.addEventListener('drop', async (e) => {
  e.preventDefault();
  const f = e.dataTransfer?.files?.[0];
  if (!f) return;
  if (f.type.startsWith('image/')) { openImageDialog(); loadImage(f); } else importText(await f.text(), f.name.replace(/\.(txt|csv|json)$/i, ''));
});

// A finished AWBW game's map, from the relay (the same replay the Spectate page shows).
$('i-game-go').onclick = async () => {
  const raw = $('i-game').value.trim();
  const id = /games_id=(\d+)/.exec(raw)?.[1] ?? /^\d+$/.exec(raw)?.[0];
  if (!id) { toast('Type an AWBW game number, or paste the game’s link.'); return; }
  const btn = $('i-game-go');
  btn.disabled = true;
  try {
    const t0 = Date.now();
    for (;;) {
      const r = await fetch(`${RELAY}/awbw-replay/${id}.json`);
      if (r.status === 200) {
        const doc = await r.json();
        const got = M.fromJson(cat, doc, KINDS);
        useMap(got, doc.meta?.map || doc.meta?.map_name || `AWBW game ${id}`);
        return;
      }
      if (r.status !== 202 || Date.now() - t0 > 120e3) {
        toast(r.status === 404 || r.status === 409 ? 'That game isn’t on the replay mirror yet (games being played, or just finished, aren’t). Try a finished game.' : 'Battle Lab couldn’t load that game. Try again later.', 6000);
        return;
      }
      toast('Fetching the game (Battle Lab asks slowly, to be kind to AWBW)…', 3500);
      await new Promise((ok) => setTimeout(ok, 3000));
    }
  } catch { toast('Couldn’t reach Battle Lab’s server.'); } finally { btn.disabled = false; }
};

// Export
const fileName = (ext) => `${(map.name || 'awbw-map').replace(/[^\w.-]+/g, '-').replace(/^-|-$/g, '').slice(0, 60) || 'awbw-map'}${ext}`;
function download(name, blob) {
  const a = Object.assign(document.createElement('a'), { href: URL.createObjectURL(blob), download: name });
  document.body.append(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(a.href), 5000);
}
async function copy(text, what) {
  try { await navigator.clipboard.writeText(text); toast(`Copied ${what}.`); }
  catch { $('i-text').value = text; showPane('map'); $('i-text').select(); toast(`Couldn’t use the clipboard: ${what} is in the box under Import, selected.`, 5000); }
}
$('x-csv-copy').onclick = () => copy(M.toCsv(map), 'the AWBW map text');
$('x-csv').onclick = () => download(fileName('.txt'), new Blob([M.toCsv(map)], { type: 'text/plain' }));
$('x-units-copy').onclick = () => copy(M.unitsText(cat, map), 'the units list');
$('x-units').onclick = () => download(fileName('-units.txt'), new Blob([M.unitsText(cat, map)], { type: 'text/plain' }));
$('x-json').onclick = () => download(fileName('.json'), new Blob([JSON.stringify(M.toJson(map))], { type: 'application/json' }));
function mapCanvas(m, tile) {
  const p = renderMap(cat, m, { tile, countryColors: COUNTRY_COLOURS });
  const c = document.createElement('canvas');
  c.width = p.width; c.height = p.height;
  c.getContext('2d').putImageData(new ImageData(p.data, p.width, p.height), 0, 0);
  return c;
}
$('x-png').onclick = () => {
  const tile = Math.max(4, Math.min(16, Math.floor(1600 / Math.max(map.width, map.height))));
  mapCanvas(map, tile).toBlob((b) => b && download(fileName('.png'), b), 'image/png');
};

// "Play this map": the map goes to the Campaign page (/campaign?map=editor) in sessionStorage,
// under PLAY_KEY: {format: 'battle-lab-play', map: <the editor's JSON>, turnFile: <an AWBW turn
// file of day 1, which libaw's engine starts from: wasm start / start_with>}. The sandbox reads it
// when the address has map=editor.
function playMap() {
  const A = armies(cat, map);
  if (A.length < 2) { toast('Give the map at least two armies (an HQ each) to play it.'); return; }
  try {
    sessionStorage.setItem(PLAY_KEY, JSON.stringify({ format: 'battle-lab-play', version: 1, map: M.toJson(map), turnFile: M.toTurnFile(cat, map, { units: unitT }) }));
  } catch { toast('This browser won’t hold the map for the Campaign page (storage full?).'); return; }
  location.assign('/campaign?map=editor');
}
$('play').onclick = playMap;

// ---------------------------------------------------------------------------------------------
// Image to map: read in the page from a canvas, never uploaded. The image's dominant colors each
// get one terrain (a table the user can change); "Keep lines" keeps strokes and letter holes; the
// size is suggested from the thinnest stroke and the shape check; three candidates side by side.
const dlg = $('img-dlg');
let img = null, an = null, imgResult = null, sug = null;
const override = new Map();   // cluster index -> terrain key the user chose
const allowed = new Set(TERRAIN_COLORS.map((t) => t.key));
$('img-terr').innerHTML = TERRAIN_COLORS.map((t) => `<label><input type="checkbox" value="${t.key}" checked> <span class="sw0" style="background:${t.colors[0]}"></span> ${t.label}</label>`).join('');
for (const c of $('img-terr').querySelectorAll('input')) c.onchange = () => { c.checked ? allowed.add(c.value) : allowed.delete(c.value); renderImage(); };
for (const id of ['img-max', 'img-dither', 'img-funny', 'img-sample']) $(id).addEventListener('input', () => renderImage());
$('img-trim').addEventListener('input', () => analyze());
function openImageDialog() { if (!dlg.open) dlg.showModal(); }
$('img-open').onclick = openImageDialog;
$('img-cancel').onclick = () => dlg.close();
$('img-file').onchange = () => { const f = $('img-file').files?.[0]; if (f) loadImage(f); };
function loadImage(file) {
  const url = URL.createObjectURL(file);
  const im = new Image();
  im.onload = () => {
    // Read its pixels at up to 400 px a side: plenty for a 100-tile map's averages.
    const s = Math.min(1, 400 / Math.max(im.naturalWidth, im.naturalHeight));
    const c = document.createElement('canvas');
    c.width = Math.max(1, Math.round(im.naturalWidth * s)); c.height = Math.max(1, Math.round(im.naturalHeight * s));
    const g = c.getContext('2d', { willReadFrequently: true });
    g.imageSmoothingEnabled = s < 1;
    g.drawImage(im, 0, 0, c.width, c.height);
    img = { w: c.width, h: c.height, data: g.getImageData(0, 0, c.width, c.height).data, name: file.name.replace(/\.[a-z0-9]+$/i, '') };
    $('img-src').src = url; $('img-src').hidden = false;
    analyze({ fresh: true });
  };
  im.onerror = () => toast('Couldn’t read that image.');
  im.src = url;
}
// Colors, shapes and the suggested size: once an image (and when Trim changes).
function analyze({ fresh = false } = {}) {
  if (!img) return;
  const t = $('img-trim').checked ? trimClear(img.data, img.w, img.h) : { rgba: img.data, w: img.w, h: img.h };
  an = analyzeImage(t.rgba, t.w, t.h);
  override.clear();
  sug = suggestSize(an, M.MAX_SIDE);
  // A drawing (a few flat colors) is bumped up to its suggested size, and pixel art goes to one
  // tile a pixel; otherwise the size set stays.
  const graphic = an.clusters.filter((c) => !c.transparent).length <= 6;
  if (fresh && sug && !sug.over && graphic && (sug.size > M.clampSide($('img-max').value) || pixelArt())) $('img-max').value = String(Math.max(2, sug.size));
  renderImage();
}
const pixelArt = () => !!sug && an.feature <= 1.5 && sug.size === Math.max(an.w, an.h);
function paletteNow() { return buildPalette(cat, { allowed, funny: $('img-funny').checked, countryColors: COUNTRY_COLOURS }); }
function mappingNow(palette) {
  const keys = defaultMapping(an.clusters, palette, { funny: $('img-funny').checked });
  const have = new Set(palette.map((p) => p.key));
  return keys.map((k, i) => (have.has(override.get(i)) ? override.get(i) : k));
}
function drawCanvas(cv, m, fit) {
  const tile = Math.max(1, Math.min(12, Math.floor(fit / Math.max(m.width, m.height))));
  const c = mapCanvas(m, tile);
  cv.width = c.width; cv.height = c.height;
  cv.getContext('2d').drawImage(c, 0, 0);
}
const CANDS = [
  { key: 'lines', label: 'Keep lines', opts: { sample: 'lines', dither: false } },
  { key: 'majority', label: 'Most common', opts: { sample: 'majority', dither: false } },
  { key: 'dither', label: 'Dither', opts: { sample: 'average', dither: true } },
];
function renderImage() {
  if (!img || !an) return;
  const max = M.clampSide($('img-max').value);
  const size = fitSize(an.w, an.h, max);
  const palette = paletteNow(), keys = mappingNow(palette);
  const idOf = new Map(palette.map((p) => [p.key, p.id])), hexOf = new Map(palette.map((p) => [p.key, p.hex]));
  const mapping = keys.map((k) => idOf.get(k));
  const dither = $('img-dither').checked, sample = $('img-sample').value;
  const make = (o) => imageToMap(cat, an.rgba, an.w, an.h, { size, palette, analysis: an, mapping, name: img.name, ...o });
  imgResult = make({ sample, dither });
  drawCanvas($('img-pv'), imgResult, 360);
  $('img-pv').hidden = false;
  $('img-size').textContent = `${size[0]}×${size[1]} tiles (preview colors, not the art)`;
  $('img-apply').disabled = false;
  // The color table: swatch, share, terrain.
  const choices = [...new Map(palette.map((p) => [p.key, p])).values()];
  $('img-cmap-h').hidden = false;
  $('img-cmap').innerHTML = an.clusters.map((c, i) => `<span class="sw0${c.transparent ? ' clear' : ''}" style="${c.transparent ? '' : `background:${c.hex}`}" title="${c.transparent ? 'Transparent' : c.hex}"></span>`
    + `<span class="pct">${c.share < 0.01 ? '<1' : Math.round(c.share * 100)}%</span>`
    + `<select data-i="${i}" aria-label="Terrain for ${c.transparent ? 'transparent' : c.hex}" ${dither ? 'disabled title="Dither uses every allowed terrain"' : ''}>${choices.map((p) => `<option value="${p.key}"${p.key === keys[i] ? ' selected' : ''}>${p.label}</option>`).join('')}</select>`).join('');
  for (const sel of $('img-cmap').querySelectorAll('select')) {
    sel.style.boxShadow = `inset 4px 0 0 ${hexOf.get(sel.value)}`;
    sel.onchange = () => { override.set(Number(sel.dataset.i), sel.value); renderImage(); };
  }
  // The size suggestion, and the shape check at this size.
  const sg = $('img-suggest');
  sg.hidden = !sug;
  if (sug) {
    sg.innerHTML = sug.over
      ? `Crisp letters and lines need more than ${M.MAX_SIDE} tiles, the editor’s limit: crop the image to fewer letters before loading it (Trim margins helps too), or accept some merged.${max < M.MAX_SIDE ? ` <button type="button" id="img-use" data-n="${M.MAX_SIDE}">Use ${M.MAX_SIDE}</button>` : ''}`
      : pixelArt() ? `Suggested: ${sug.size} tiles, one a pixel${sug.size === max ? ' ✓' : ` <button type="button" id="img-use" data-n="${sug.size}">Use ${sug.size}</button>`}`
      : max >= sug.size ? `Suggested: at least ${sug.size} tiles ✓`
      : `Suggested: ${sug.size} tiles for crisp letters and lines <button type="button" id="img-use" data-n="${sug.size}">Use ${sug.size}</button>`;
    const b = $('img-use');
    if (b) b.onclick = () => { $('img-max').value = b.dataset.n; renderImage(); };
  }
  const warn = $('img-warn');
  warn.hidden = true;
  if (!dither && an.enclosed.some((c) => c)) {
    const chk = shapeCheck(an, tileLabels(an, size[0], size[1], sample), size[0], size[1]);
    if (chk.lost) {
      warn.hidden = false;
      warn.textContent = `${chk.lost} of ${chk.want} enclosed shapes (letters, holes in letters) merge or vanish at this size.`;
    }
  }
  // Three candidates at this size: click one to choose it.
  const cands = $('img-cands');
  cands.hidden = false;
  const on = dither ? 'dither' : sample;
  cands.innerHTML = CANDS.map((c) => `<button type="button" data-k="${c.key}" class="${c.key === on ? 'on' : ''}" aria-pressed="${c.key === on}"><canvas></canvas>${c.label}</button>`).join('');
  for (const btn of cands.querySelectorAll('button')) {
    const c = CANDS.find((x) => x.key === btn.dataset.k);
    drawCanvas(btn.querySelector('canvas'), c.key === on ? imgResult : make(c.opts), 120);
    btn.onclick = () => { $('img-sample').value = c.opts.sample; $('img-dither').checked = c.opts.dither; renderImage(); };
  }
}
$('img-apply').onclick = () => {
  if (!imgResult) return;
  useMap({ map: M.cloneMap(imgResult), warnings: [] });
  dlg.close();
};

// ---------------------------------------------------------------------------------------------
// Keys
addEventListener('keydown', (e) => {
  if (e.target.closest?.('input, textarea, select, dialog') || e.defaultPrevented) return;
  const k = e.key, mod = e.ctrlKey || e.metaKey;
  if (mod && (k === 'z' || k === 'Z')) { e.preventDefault(); e.shiftKey ? doRedo() : doUndo(); return; }
  if (mod && (k === 'y' || k === 'Y')) { e.preventDefault(); doRedo(); return; }
  if (mod || e.altKey) return;
  const tools = { b: 'brush', f: 'fill', g: 'fill', r: 'rect', i: 'pick', e: 'erase' };
  if (tools[k.toLowerCase()]) { setTool(tools[k.toLowerCase()]); status(null); return; }
  const sizes = [1, 2, 3, 5, 7];
  if (k === '[' || k === ']') { const i = sizes.indexOf(ui.size); ui.size = sizes[Math.max(0, Math.min(sizes.length - 1, (i < 0 ? 0 : i) + (k === ']' ? 1 : -1)))]; $('size').value = String(ui.size); save(); return; }
  if (k === 'm' || k === 'M') { const ks = Object.keys(M.SYMMETRY); ui.mode = ks[(ks.indexOf(ui.mode) + 1) % ks.length]; $('sym').value = ui.mode; drawSides(); changed({ quiet: true }); status(null); save(); return; }
  if (k === 'j' || k === 'J') { $('join').click(); return; }
  if (k === '+' || k === '=') { $('zin').click(); return; }
  if (k === '-' || k === '_') { $('zout').click(); return; }
  if (k === '0') { $('zfit').click(); return; }
  if (k === ' ') { e.preventDefault(); spaceDown = true; svg.classList.add('pan'); }
  if (k === 'Escape' && stroke) endStroke(false);
});
addEventListener('keyup', (e) => { if (e.key === ' ') { spaceDown = false; svg.classList.remove('pan'); } });

let toastT = 0;
function toast(text, ms = 3000) {
  const t = $('toast');
  t.textContent = text; t.hidden = false;
  clearTimeout(toastT);
  toastT = setTimeout(() => { t.hidden = true; }, ms);
}

// ---------------------------------------------------------------------------------------------
setTool(ui.tool);
$('sym').value = ui.mode;
newBoard();
drawPalettes();
showPane(ui.pane || 'terrain');
ui.fitted = true;
requestAnimationFrame(() => fitZoom());
window.__editor = { get map() { return map; }, ui, cat, M, importText, setMap, fitZoom };
