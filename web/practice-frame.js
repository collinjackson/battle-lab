// The practice page's frame address (web/practice.js): libaw's practice page (the engine running in
// the page; every rule is libaw's) with the Battle Lab Settings it reads: the theme's light or dark
// scheme and the tileset, plus the page's own ?co= and ?target_co= (CO names) when given. No DOM here,
// so tests/practice.test.mjs runs it.
export const PRACTICE_PAGE = '/libaw/web/practice.html';
const SCHEMES = { light: 'light', dark: 'dark', os: 'light', yc: 'light', bm: 'dark', ge: 'dark', bh: 'dark', nord: 'dark', tokyo: 'dark' };

/** theme: Battle Lab's theme choice ('auto', 'light', 'dark', a palette, 'army'); art: 'awbw' | 'libaw';
 *  search: the page's location.search. */
export function practiceSrc({ theme = 'auto', art = 'awbw', search = '', water = '', anim = true } = {}) {
  const p = new URLSearchParams({ host: '1', theme: SCHEMES[theme] ?? 'auto', art: art === 'libaw' ? 'libaw' : 'awbw', anim: anim ? '1' : '0' });
  if (water) p.set('water', water);   // AWBW's sea and shoal tiles (awbw-water.json): seas joined as on AWBW
  const q = new URLSearchParams(search);
  for (const k of ['co', 'target_co']) {
    const v = q.get(k);
    if (v && /^[A-Za-z .'-]{1,24}$/.test(v)) p.set(k, v);
  }
  // ?map=editor: the frame waits for the map editor's map (practice.js posts it).
  if (q.get('map') === 'editor') p.set('map', 'editor');
  return `${PRACTICE_PAGE}?${p}`;
}
