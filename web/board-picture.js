// A small picture of a game's board in AWBW's art, drawn on one canvas (the League page's cards). The art is loaded from AWBW when the picture is near the screen, never copied here.
// Until it is there, and if any of it can't be had, the plain picture stays: a colored square a tile (server/previews.py).
// A scene is {turn, w, h, t: [terrain id a tile], o: [[tile, country]], u: [[tile, country, unit]]}; a tile is y * w + x (server/league_live.py).
const PX = 16;      // a tile of AWBW's
const images = new Map(), drawn = new Map();        // {address: its image}; {a game: {turn, canvas}}
let tables;

const json = (url) => fetch(url).then((r) => (r.ok ? r.json() : Promise.reject(new Error(`${url}: ${r.status}`))));
function image(url) {
  if (!images.has(url)) images.set(url, new Promise((ok, no) => { const i = new Image(); i.onload = () => ok(i); i.onerror = () => { images.delete(url); no(new Error(url)); }; i.src = url; }));
  return images.get(url);
}

/** What to draw, in order: [{name, x, y}] of tiles, then [{unit, x, y}]. names: libaw's terrain map; cells: the sheet's tiles; the rest: libaw's art.js. */
export function plan(s, names, cells, { awbwTileName, awbwUnitName, awbwWaterName }) {
  const owner = new Map(s.o), idAt = (x, y) => (x < 0 || y < 0 || x >= s.w || y >= s.h ? undefined : s.t[y * s.w + x]), out = [];
  for (let i = 0; i < s.t.length; i++) {
    const x = i % s.w, y = (i - x) / s.w, sea = awbwWaterName(idAt, x, y), name = sea && cells[sea] ? sea : awbwTileName(s.t[i], names[s.t[i]], owner.get(i));
    if (!cells[name]) throw new Error(`no tile ${s.t[i]}`);
    if (!/^(plain|sea|shoal|reef)|river|bridge|shoal/.test(name)) out.push({ name: 'plain', x, y });      // the rest is drawn over a plain
    out.push({ name, x, y });
  }
  return [...out, ...s.u.map(([i, code, kind]) => ({ unit: code + awbwUnitName(kind), x: i % s.w, y: Math.floor(i / s.w) }))];
}

async function draw(s) {
  const [art, names, water] = await (tables ??= Promise.all([import('/libaw/web/js/art.js'), json('/libaw/web/assets/terrain-map.json'), json('/awbw-water.json')]).catch((e) => { tables = null; throw e; }));
  const cells = water.tiles.clear, todo = plan(s, names, cells, art), sheet = await image(water.sheet);
  const units = new Map(await Promise.all([...new Set(todo.flatMap((d) => d.unit ?? []))].map(async (u) => [u, await image(`${art.AWBW_STILL_BASE}${u}.gif`)])));
  const c = Object.assign(document.createElement('canvas'), { width: s.w * PX, height: s.h * PX }), g = c.getContext('2d');
  for (const d of todo) {
    if (d.unit) { const i = units.get(d.unit); g.drawImage(i, d.x * PX, (d.y + 1) * PX - i.naturalHeight); continue; }
    const [x, y, w, h] = cells[d.name];
    g.drawImage(sheet, x, y, w, h, d.x * PX, (d.y + 1) * PX - h, PX, h);
  }
  return c;
}

/** A canvas at most px wide and high, half the size at a time: a browser that shrinks a board to a thumbnail in one step leaves out most of its pixels. */
function smaller(c, px) {
  while (Math.max(c.width, c.height) > px) {
    const by = Math.max(0.5, px / Math.max(c.width, c.height)), s = Object.assign(document.createElement('canvas'), { width: Math.round(c.width * by), height: Math.round(c.height * by) }), g = s.getContext('2d');
    g.imageSmoothingQuality = 'high';
    g.drawImage(c, 0, 0, s.width, s.height);
    c = s;
  }
  return c;
}

const wants = () => { try { return JSON.parse(localStorage.getItem('battle-lab-look') ?? '{}').art !== 'libaw'; } catch { return true; } };      // Settings' Tileset

/** The picture of a game: squares is the plain one's address. A card that is made again for the same turn takes the canvas there is. px: the most pixels it needs, for a thumbnail. */
export function boardPicture(key, scene, squares, px = Infinity) {
  const box = document.createElement('div'), put = (c) => { box.replaceChildren(c); box.classList.add('art'); };
  box.className = 'board';
  const had = drawn.get(key);
  if (had && scene && wants()) put(had.canvas);      // last turn's, until this one's is drawn
  else if (squares) box.append(Object.assign(new Image(), { src: squares, alt: '' }));
  if (!scene || !wants() || had?.turn === scene.turn) return box;
  const near = new IntersectionObserver((seen) => {
    if (!seen.some((e) => e.isIntersecting)) return;
    near.disconnect();
    draw(scene).then((c) => {
      const canvas = smaller(c, px);
      if (drawn.size > 40) drawn.clear();
      drawn.set(key, { turn: scene.turn, canvas });
      put(canvas);
    }).catch((e) => { console.warn('board picture', e.message); drawn.delete(key); if (squares) { box.replaceChildren(Object.assign(new Image(), { src: squares, alt: '' })); box.classList.remove('art'); } });
  }, { rootMargin: '200px' });
  near.observe(box);
  return box;
}
