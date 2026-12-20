// The practice page's frame address (web/practice.js): libaw's practice page (the engine running in
// the page; every rule is libaw's) with the Battle Lab Settings it reads: the theme's light or dark
// scheme and the tileset, plus the page's own ?co= and ?target_co= (CO names) when given. No DOM here,
// so tests/practice.test.mjs runs it.
export const PRACTICE_PAGE = '/libaw/web/practice.html';
const SCHEMES = { light: 'light', dark: 'dark', os: 'light', yc: 'light', bm: 'dark', ge: 'dark', bh: 'dark', nord: 'dark', tokyo: 'dark', classic: 'light' };

/** theme: Battle Lab's theme choice ('auto', 'light', 'dark', a palette, 'army'); art: 'awbw' | 'libaw';
 *  search: the page's location.search; bot: the relay's Search AI route (searchAiRoute). */
export function practiceSrc({ theme = 'auto', art = 'awbw', search = '', water = '', anim = true, bot = '' } = {}) {
  const p = new URLSearchParams({ host: '1', theme: SCHEMES[theme] ?? 'auto', art: art === 'libaw' ? 'libaw' : 'awbw', anim: anim ? '1' : '0' });
  // Black Hole: Search AI through the relay (which holds its token), the greedy bot if it's down.
  if (bot) { p.set('bot', bot); p.set('botname', 'Search AI'); }
  if (water) p.set('water', water);   // AWBW's sea and shoal tiles (awbw-water.json): seas joined as on AWBW
  const q = new URLSearchParams(search);
  for (const k of ['co', 'target_co']) {
    const v = q.get(k);
    if (v && /^[A-Za-z .'-]{1,24}$/.test(v)) p.set(k, v);
  }
  // ?mission=takeover: the bonus mission (the frame plays it only once Operation Hard Rain is won in this browser).
  if (q.get('mission') === 'takeover') p.set('mission', 'takeover');
  // ?playtest=1 (the hidden mission list, /campaign/playtest): any mission the frame knows, whatever is unlocked;
  // the frame saves such a run apart from the player's own and says "playtest" in its messages.
  if (q.get('playtest') === '1') {
    p.set('playtest', '1');
    if (/^[a-z0-9-]{1,40}$/.test(q.get('mission') ?? '')) p.set('mission', q.get('mission'));
  }
  // ?map=editor: the frame waits for the map editor's map (practice.js posts it).
  if (q.get('map') === 'editor') p.set('map', 'editor');
  return `${PRACTICE_PAGE}?${p}`;
}

/** The relay's Search AI route (server/hosted_bot.py) for the relay's address (config.js's
 *  BATTLE_LAB_RELAY, '' when the relay serves the page itself). */
export const searchAiRoute = (relay = '', origin = '') => `${(relay || origin).replace(/\/$/, '')}/practice/bot/search-ai`;
