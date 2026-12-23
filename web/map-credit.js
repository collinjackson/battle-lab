// Credit for the AWBW map a board was made from: its name, its author and a link to its page on
// AWBW. The relay knows them (GET /map-credit.json?id=N or ?name=X, server/map_credit.py); this asks
// once a map and remembers. A map that isn't AWBW's (libaw's skirmish) comes back empty: nothing shown.
const memo = new Map();

export function mapKey(ref) { return ref?.id ? `i${ref.id}` : ref?.name ? `n${ref.name}` : ''; }

/** {id, name, author, url} for {id, name} (an id when the game has one), or null. */
export async function lookup(relay, ref) {
  const key = mapKey(ref);
  if (!key) return null;
  if (!memo.has(key)) {
    memo.set(key, fetch(`${relay}/map-credit.json?${ref.id ? `id=${encodeURIComponent(ref.id)}` : `name=${encodeURIComponent(ref.name)}`}`, { credentials: 'omit' })
      .then((r) => (r.ok ? r.json() : null)).then((c) => (c?.url ? c : null)).catch(() => null)
      .then((c) => { if (!c) memo.delete(key); return c; }));
  }
  return memo.get(key);
}

const link = (c, text, title) => {
  const a = document.createElement('a');
  a.href = c.url; a.target = '_blank'; a.rel = 'noopener'; a.textContent = text; if (title) a.title = title;
  return a;
};

/** A generated map's credit (the board's exhibition.map_credit: {text, url, seed}) as nodes:
 * the credit text linked to the generator, the seed in its tooltip. */
export function generatedCredit(c) {
  const a = document.createElement('a');
  a.href = c.url; a.target = '_blank'; a.rel = 'noopener'; a.textContent = c.text;
  if (c.seed != null) a.title = `Seed ${c.seed}`;
  return a;
}

/** Fill host (a <p class="map-credit">) with "Map: NAME by AUTHOR · view on AWBW"; hide it with no credit.
 * ref.credit (a generated map's {text, url, seed}): "Map: NAME · <credit>", no AWBW lookup. */
export async function showCredit(relay, host, ref) {
  if (!host) return;
  const gen = ref?.credit?.text && ref.credit.url ? ref.credit : null;
  const key = gen ? `g${ref?.name ?? ''}|${gen.seed ?? ''}` : mapKey(ref);
  if (host.dataset.key === key) return;
  host.dataset.key = key;
  if (gen) {
    host.replaceChildren('Map: ', ref?.name ?? '', ref?.name ? ' · ' : '', generatedCredit(gen));
    host.hidden = false;
    return;
  }
  const c = await lookup(relay, ref);
  if (host.dataset.key !== key) return;   // the game changed meanwhile
  if (!c) { host.hidden = true; host.replaceChildren(); return; }
  host.replaceChildren('Map: ', link(c, c.name), ...(c.author ? [` by ${c.author}`] : []), ' · ', link(c, 'view on AWBW'));
  host.hidden = false;
}

/** In root, each [data-map] (a map's name, with data-map-id when known) becomes "NAME by AUTHOR", the name a link. */
export function hydrateMaps(relay, root) {
  for (const el of root?.querySelectorAll?.('[data-map]') ?? []) {
    if (el.dataset.credit) {   // a generated map: its own credit, never an AWBW lookup by name
      if (el.dataset.done) continue;
      el.dataset.done = '1';
      try { el.replaceChildren(el.dataset.map, ' · ', generatedCredit(JSON.parse(el.dataset.credit))); } catch { /* keep the name */ }
      continue;
    }
    const ref = { id: el.dataset.mapId, name: el.dataset.map };
    lookup(relay, ref).then((c) => {
      if (!c || el.dataset.done) return;
      el.dataset.done = '1';
      el.replaceChildren(link(c, c.name, 'View on AWBW'), ...(c.author ? [` by ${c.author}`] : []));
    });
  }
}

/** The stream's map line (host: a <p class="sx-map">), under the link and day: "NAME by AUTHOR", or a
 * generated map's "NAME · <credit>". The name is trimmed with an ellipsis before the author is. No name: hidden. */
export async function streamMapLine(relay, host, ref) {
  if (!host) return;
  const gen = ref?.credit?.text ? ref.credit : null;
  const name = ref?.name ?? '';
  const key = `${name}|${ref?.id ?? ''}|${gen?.text ?? ''}|${gen?.seed ?? ''}`;
  if (host.dataset.key === key) return;
  host.dataset.key = key;
  host.title = gen?.seed != null ? `Seed ${gen.seed}` : '';
  const span = (cls, text) => { const s = document.createElement('span'); s.className = cls; s.textContent = text; return s; };
  const fill = (by) => { host.replaceChildren(span('sx-map-name', name), ...(by ? [span('sx-map-by', by)] : [])); host.hidden = !name; };
  if (gen || !name) { fill(gen ? (/^by /i.test(gen.text) ? gen.text : `· ${gen.text}`) : ''); return; }
  fill('');
  const c = await lookup(relay, ref);
  if (host.dataset.key !== key || !c?.author) return;   // the game changed meanwhile, or no author known
  fill(`by ${c.author}`);
}
