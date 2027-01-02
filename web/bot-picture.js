// A bot's picture (server/pictures.py): a CO portrait, unit, building or terrain tile of AWBW's, loaded from AWBW when it's shown, never copied here.
// A picture is {kind, name, army, set, on, label}; set: which of AWBW's two portraits of a CO ('aw2' or 'ds'), if it matters; on: the terrain a unit stands on, if it isn't usualOn();
// label is its name in words ("Orange Star Tank on a Road").
const SITE = 'https://awbw.amarriner.com/terrain/';
const TILE = { Road: 'hroad', Bridge: 'hbridge', River: 'vriver', Shoal: 'hshoal', Pipe: 'hpipe', 'Pipe Seam': 'hpipeseam', 'Teleport Tile': 'teleporter' };
const SHIPS = new Set(['Battleship', 'Carrier', 'Cruiser', 'Sub', 'Lander', 'Black Boat']);
const GAPS = new Set(['Wood', 'Mountain', 'Missile Silo']);       // tiles that one sees Plain through
const usualOn = (name) => (SHIPS.has(name) ? 'Sea' : 'Plain');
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
  const on = p.on ?? usualOn(p.name), tile = (name) => `url(${sources({ kind: 'terrain', name })[0]})`, size = `${16 * k}px auto`;
  return `url(${sources(p)[0]}) ${off(width)} ${off(height, height < 16)} / ${width * k}px ${height * k}px no-repeat, ${GAPS.has(on) ? `${tile(on)} 50% 100% / ${size} no-repeat, ${tile('Plain')}` : tile(on)} 50% 50% / ${size}`;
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

/** The picker. had: the picture now. Its element has .value: {kind, name[, army][, set][, on]}, or null for none, and .chosen once one is picked here. Nothing is loaded before it's opened. */
export function picker(had, name) {
  const root = el('div', { className: 'pic-pick' }), now = el('span', {}), panel = el('div', { className: 'pic-panel', hidden: true }), open = el('button', { className: 'btn', type: 'button', textContent: 'Choose a picture' });
  const none = el('button', { className: 'btn', type: 'button', textContent: 'No picture' }), words = el('span', { className: 'muted' });
  const under = el('div', { role: 'group', ariaLabel: 'Terrain', hidden: true }, el('strong', { textContent: 'Terrain' }), el('div', { className: 'pic-on' }));
  let C = null, group = had?.kind ?? 'co', army = had?.army ?? 'os', value = had ?? null;
  open.ariaExpanded = 'false';
  /** The other listed bots with this portrait. A relay from before it has no C.used. */
  const users = (p) => (p?.kind === 'co' ? C?.used?.[p.set === 'ds' && C.two?.includes(p.name) ? `${p.name}/ds` : p.name] ?? [] : []).filter((x) => x !== name);
  const show = () => { const by = users(value); now.replaceChildren(pictureBox(value, name)); words.textContent = `${value?.label ?? ''}${by.length ? `. Used by ${by.join(', ')}` : ''}`; none.hidden = !value; root.value = value && { kind: value.kind, name: value.name, ...(value.army ? { army: value.army } : {}), ...(value.set ? { set: value.set } : {}), ...(value.on ? { on: value.on } : {}) }; };
  const pick = (p) => { value = p; root.chosen = true; show(); for (const b of panel.querySelectorAll('.pic-grid button')) b.ariaPressed = String(!!p && same(b.picture, p)); ground(); };
  const button = (p, title, on, go) => {
    const b = el('button', { type: 'button', title, ariaLabel: title, ariaPressed: String(on) }, pictureBox(p, p.name));
    b.firstChild.removeAttribute('role'); b.firstChild.removeAttribute('aria-label'); b.firstChild.removeAttribute('title'); b.firstChild.ariaHidden = 'true';
    b.onclick = go;
    return b;
  };
  /** The unit p on this terrain. */
  const put = (p, on) => { const { on: _, ...bare } = p, label = `${C.armies[p.army]} ${p.name}`; return on === usualOn(p.name) ? { ...bare, label } : { ...bare, on, label: `${label} on ${on === 'Sea' ? 'the' : 'a'} ${on}` }; };
  /** The row of terrain for the unit that is chosen. A relay from before it has no C.on. */
  const ground = () => {
    const list = group === 'unit' && value?.kind === 'unit' ? C?.on?.[value.name] ?? [] : [];
    under.hidden = !list.length;
    under.lastChild.replaceChildren(...list.map((on) => button(put(value, on), on, on === (value.on ?? usualOn(value.name)), (e) => {
      value = put(value, on); root.chosen = true; show();
      for (const b of under.querySelectorAll('button')) b.ariaPressed = String(b === e.currentTarget);
    })));
  };
  const draw = () => {
    const colored = group === 'unit' || group === 'building';
    const tabs = el('div', { className: 'row' }, ...GROUPS.map(([k, text]) => { const b = el('button', { className: 'btn', type: 'button', textContent: text, ariaPressed: String(k === group) }); b.onclick = () => { group = k; draw(); panel.querySelector('[aria-pressed=true]').focus(); }; return b; }));
    const which = el('select', {}, ...Object.entries(C.armies).map(([k, text]) => el('option', { value: k, textContent: text })));
    which.value = army;
    which.onchange = () => { army = which.value; draw(); panel.querySelector('select').focus(); };
    panel.replaceChildren(tabs, ...(colored ? [el('label', {}, 'Army', which)] : []), el('div', { className: 'pic-grid' }, ...C[group].flatMap((n) => (group === 'co' && C.two?.includes(n) ? [[n], [n, 'ds']] : [[n]])).map(([n, set]) => {
      const p = { kind: group, name: n, ...(colored ? { army } : {}), ...(set ? { set } : {}), label: colored ? `${C.armies[army]} ${n}` : n }, by = users(p), title = `${set ? `${n}, Dual Strike portrait` : p.label}${by.length ? `. Used by ${by.join(', ')}` : ''}`;
      const b = button(p, title, same(p, value), () => pick(group === 'unit' && C.on?.[n]?.includes(value?.on) ? put(p, value.on) : p));        // the next unit keeps the terrain, where it can be
      b.picture = p;
      b.classList.toggle('used', !!by.length);
      return b;
    })), ...(group === 'co' && Object.keys(C.used ?? {}).length ? [el('p', { className: 'muted pic-used', textContent: 'Used by another bot' })] : []), under);
    ground();
  };
  open.onclick = async () => {
    if (!panel.hidden) { panel.hidden = true; open.ariaExpanded = 'false'; return; }
    if (!C) {
      open.disabled = true;
      try { const r = await fetch('/playtest/api/pictures'); C = r.ok ? await r.json() : null; } catch { C = null; }
      open.disabled = false;
      if (!C) { words.textContent = 'The pictures can’t be loaded. Try again.'; return; }
    }
    draw(); show(); panel.hidden = false; open.ariaExpanded = 'true';
  };
  none.onclick = () => pick(null);
  show();
  root.append(el('div', { className: 'pic-now' }, now, words), el('div', { className: 'row' }, open, none), panel);
  return root;
}
