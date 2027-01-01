// A bot's picture (server/pictures.py): a CO portrait, unit, building or terrain tile of AWBW's, loaded from AWBW when it's shown, never copied here.
// A picture is {kind, name, army, set, label}; set: which of AWBW's two portraits of a CO ('aw2' or 'ds'), if it matters; label is its name in words ("Orange Star Tank").
const SITE = 'https://awbw.amarriner.com/terrain/';
const TILE = { Road: 'hroad', Bridge: 'hbridge', River: 'vriver', Shoal: 'hshoal', Pipe: 'hpipe', 'Pipe Seam': 'hpipeseam', 'Teleport Tile': 'teleporter' };
const SHIPS = new Set(['Battleship', 'Carrier', 'Cruiser', 'Sub', 'Lander', 'Black Boat']);
const flat = (s) => s.toLowerCase().replace(/\s+/g, '');

/** Where AWBW may have it, the first place first. */
export function sources(p) {
  if (p.kind === 'co') return (p.set === 'ds' ? ['ds', 'aw2'] : ['aw2', 'ds']).map((d) => `${SITE}co-portraits/${d}/${p.name.toLowerCase().replace(/[^a-z]/g, '')}.png`);
  return [`${SITE}aw2/${p.kind === 'unit' ? p.army + flat(p.name) : p.kind === 'building' ? flat(p.label) : TILE[p.name] ?? flat(p.name)}.gif`];
}
/** How many times its own size a picture is drawn in a box: a whole number, so that its pixels stay square. A tile is 16 wide, a building up to 32 tall, a portrait 48. */
export const scale = (w, h, box) => Math.max(1, Math.min(Math.floor(box / h), w > 16 ? Math.floor(box / w) : Math.floor((box * 0.84) / 16)));

/** A unit's picture as CSS background layers, the last one open for a color: the unit, width by height, on the tile it stands on, both drawn k times their size and
    their pixels in line. The tile repeats, for a box that isn't a whole number of tiles. If it can't load, the unit is there without it. */
export function standing(p, width, height, k) {
  const off = (n, down) => `calc(50% + ${n % 2 ? (down ? k : -k) / 2 : 0}px)`;
  return `url(${sources(p)[0]}) ${off(width)} ${off(height, height < 16)} / ${width * k}px ${height * k}px no-repeat, url(${sources({ kind: 'terrain', name: SHIPS.has(p.name) ? 'Sea' : 'Plain' })[0]}) 50% 50% / ${16 * k}px auto`;
}

/** The picture in a box of 32, 48 or 96 pixels. Until it loads, if it can't, and for a bot without one: the first letter of its name. */
export function pictureBox(p, name, box = 48) {
  const out = document.createElement('span');
  out.className = 'bot-pic';
  out.style.setProperty('--box', `${box}px`);
  out.textContent = [...name][0].toUpperCase();
  if (!p) { out.ariaHidden = 'true'; return out; }
  out.setAttribute('role', 'img');
  out.setAttribute('aria-label', p.label);
  out.title = p.label;
  const img = new Image(), from = sources(p);
  img.alt = '';
  img.onload = () => {
    if (p.kind === 'unit') { out.replaceChildren(); out.style.background = `${standing(p, img.naturalWidth, img.naturalHeight, box / 16)} var(--chip)`; return; }
    const k = scale(img.naturalWidth, img.naturalHeight, box); img.width = img.naturalWidth * k; img.height = img.naturalHeight * k; out.replaceChildren(img);
  };
  img.onerror = () => { if (from.length) img.src = from.shift(); };
  img.src = from.shift();
  return out;
}

const GROUPS = [['co', 'COs'], ['unit', 'Units'], ['building', 'Buildings'], ['terrain', 'Terrain']];
const el = (tag, props = {}, ...kids) => { const e = Object.assign(document.createElement(tag), props); e.append(...kids); return e; };
const same = (a, b) => (a?.kind === b?.kind && a?.name === b?.name && (a?.army ?? null) === (b?.army ?? null) && (a?.set ?? 'aw2') === (b?.set ?? 'aw2'));

/** The picker. had: the picture now. Its element has .value: {kind, name[, army][, set]}, or null for none. Nothing is loaded before it's opened. */
export function picker(had, name) {
  const root = el('div', { className: 'pic-pick' }), now = el('span', {}), panel = el('div', { className: 'pic-panel', hidden: true }), open = el('button', { className: 'btn', type: 'button', textContent: 'Choose a picture' });
  const none = el('button', { className: 'btn', type: 'button', textContent: 'No picture' }), words = el('span', { className: 'muted' });
  let C = null, group = had?.kind ?? 'co', army = had?.army ?? 'os', value = had ?? null;
  open.ariaExpanded = 'false';
  const show = () => { now.replaceChildren(pictureBox(value, name)); words.textContent = value?.label ?? ''; none.hidden = !value; root.value = value && { kind: value.kind, name: value.name, ...(value.army ? { army: value.army } : {}), ...(value.set ? { set: value.set } : {}) }; };
  const pick = (p) => { value = p; show(); for (const b of panel.querySelectorAll('.pic-grid button')) b.ariaPressed = String(!!p && same(b.picture, p)); };
  const draw = () => {
    const colored = group === 'unit' || group === 'building';
    const tabs = el('div', { className: 'row' }, ...GROUPS.map(([k, text]) => { const b = el('button', { className: 'btn', type: 'button', textContent: text, ariaPressed: String(k === group) }); b.onclick = () => { group = k; draw(); panel.querySelector('[aria-pressed=true]').focus(); }; return b; }));
    const which = el('select', {}, ...Object.entries(C.armies).map(([k, text]) => el('option', { value: k, textContent: text })));
    which.value = army;
    which.onchange = () => { army = which.value; draw(); panel.querySelector('select').focus(); };
    panel.replaceChildren(tabs, ...(colored ? [el('label', {}, 'Army', which)] : []), el('div', { className: 'pic-grid' }, ...C[group].flatMap((n) => (group === 'co' && C.two?.includes(n) ? [[n], [n, 'ds']] : [[n]])).map(([n, set]) => {
      const p = { kind: group, name: n, ...(colored ? { army } : {}), ...(set ? { set } : {}), label: colored ? `${C.armies[army]} ${n}` : n }, title = set ? `${n}, Dual Strike portrait` : p.label;
      const b = el('button', { type: 'button', title, ariaLabel: title, ariaPressed: String(same(p, value)) }, pictureBox(p, n));
      b.picture = p;
      b.firstChild.removeAttribute('role'); b.firstChild.removeAttribute('aria-label'); b.firstChild.ariaHidden = 'true';
      b.onclick = () => pick(p);
      return b;
    })));
  };
  open.onclick = async () => {
    if (!panel.hidden) { panel.hidden = true; open.ariaExpanded = 'false'; return; }
    if (!C) {
      open.disabled = true;
      try { const r = await fetch('/playtest/api/pictures'); C = r.ok ? await r.json() : null; } catch { C = null; }
      open.disabled = false;
      if (!C) { words.textContent = 'The pictures can’t be loaded. Try again.'; return; }
    }
    draw(); panel.hidden = false; open.ariaExpanded = 'true';
  };
  none.onclick = () => pick(null);
  show();
  root.append(el('div', { className: 'pic-now' }, now, words), el('div', { className: 'row' }, open, none), panel);
  return root;
}
