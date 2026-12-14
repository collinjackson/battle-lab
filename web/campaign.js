// The Campaign page (/campaign; /practice and /custom?practice=1 redirect here): one escalating
// game for learning AWBW, from libaw (web/practice.html in libaw, vendored at /libaw/): Orange Star
// against Sturm's Black Hole, Black Hole played by Search AI through the relay (libaw's greedy bot
// when it's down). The engine runs in the frame; this page adds
// Battle Lab's header and Settings (theme, tileset, dim).
import { mountControls, initTheme, setTheme, initLook, initMenu, initSound } from './controls.js';
import { themeURL, stepSounds } from './sound.js';
import { practiceSrc, searchAiRoute } from './practice-frame.js';
import { offerBoard } from './board.js';

mountControls();
initTheme();
const closeMenu = initMenu();
const look = initLook((k) => {
  // The tileset switches in place (the game goes on); the frame reads the other settings only as it loads.
  if (k === 'art') frame.contentWindow?.postMessage({ type: 'libaw-art', art: look.art }, location.origin);
  if (k === 'anim') frame.contentWindow?.postMessage({ type: 'libaw-anim', anim: look.anim }, location.origin);
});
let theme = 'auto';
try { theme = localStorage.getItem('battle-lab-theme') || 'auto'; } catch { /* private mode */ }
const frame = document.createElement('iframe');
frame.title = 'Practice board';
// Search AI plays the campaign only (the relay accepts nothing else); an editor map gets libaw's greedy bot.
const editorMap = new URLSearchParams(location.search).get('map') === 'editor';
// ?playtest=1 (from /campaign/playtest): a playtest run. Not counted, never offered the leaderboard, and said on the page.
const playtest = new URLSearchParams(location.search).get('playtest') === '1';
if (playtest) {
  const foot = document.querySelector('footer.pr-foot');
  if (foot) foot.innerHTML = 'Playtest view: saved apart from your own run, not counted, not on the leaderboard. <a href="/campaign/playtest">All missions</a>';
}
frame.src = practiceSrc({ theme, art: look.art, anim: look.anim, search: location.search, water: `${location.origin}/awbw-water.json`,
  bot: editorMap ? '' : searchAiRoute(window.BATTLE_LAB_RELAY, location.origin) });
// The map editor's Play this map (?map=editor): its map, kept in this tab's sessionStorage, goes to
// the frame when it asks (libaw-map-ready). The frame plays it with libaw's engine: nothing leaves.
const PLAY_KEY = 'battle-lab-play-map';
if (new URLSearchParams(location.search).get('map') === 'editor') {
  let doc = null;
  try { doc = JSON.parse(sessionStorage.getItem(PLAY_KEY) || 'null'); } catch { /* none */ }
  addEventListener('message', (e) => {
    if (e.origin !== location.origin || e.source !== frame.contentWindow || e.data?.type !== 'libaw-map-ready') return;
    if (doc?.format === 'battle-lab-play' && doc.turnFile) {
      frame.contentWindow.postMessage({ type: 'libaw-map', map: { turnFile: doc.turnFile, name: doc.map?.name ?? doc.name ?? '' } }, location.origin);
    } else {
      location.replace('/campaign');   // nothing to play: the sandbox
    }
  });
}
// Sound (Settings and the speaker, off until turned on, as on the other pages): Andy's theme on
// Orange Star's turn, Sturm's on Black Hole's, and the game's effects for each action the frame
// reports (libaw-turn, libaw-sfx). Music never changes mid-track here: a new turn's theme waits
// for the end of the track playing (turns are short); only a change in Settings cuts in.
let co = 'Andy';
const { sound, hearBoard } = initSound({ boardTheme: (force) => sound.playTheme(themeURL(co, null, sound.game), force) });
sound.wholeTracks = true;
hearBoard(frame);
addEventListener('message', (e) => {
  if (e.origin !== location.origin || e.source !== frame.contentWindow) return;
  if (e.data?.type === 'libaw-turn' && e.data.co) { co = e.data.co; if (sound.enabled) sound.playTheme(themeURL(co, null, sound.game)); }   // a new turn: its CO's theme once the track playing ends
  if (e.data?.type === 'libaw-sfx' && sound.enabled) {
    for (const s of e.data.steps ?? []) for (const fx of stepSounds(s.step, { kind: s.kind, seconds: s.seconds ?? 0 }))
      setTimeout(() => sound.play(fx.name, fx.stop), fx.at * 1000);
  }
});
// Anonymous play counts (server/campaign_stats.py): daily totals of page loads, games started,
// days reached, wins and losses, and Black Hole's turns by Search AI or greedy, with the link's
// ?ref= source. No cookies, nothing about the visitor. Not for editor maps.
const countURL = `${(window.BATTLE_LAB_RELAY || location.origin).replace(/\/$/, '')}/practice/count`;
const refParam = (new URLSearchParams(location.search).get('ref') || '').toLowerCase();
const ref = /^[a-z0-9-]{1,20}$/.test(refParam) ? refParam : refParam ? 'other' : '';
function count(e) {
  if (editorMap || playtest) return;
  const body = JSON.stringify(ref ? { e, ref } : { e });
  try { if (navigator.sendBeacon?.(countURL, new Blob([body], { type: 'text/plain' }))) return; } catch { /* fall through */ }
  fetch(countURL, { method: 'POST', body, headers: { 'Content-Type': 'text/plain' }, keepalive: true, mode: 'no-cors' }).catch(() => {});
}
count('load');
const counted = new Set();   // once a game: started, days, the result (Undo and Redo don't count twice)
addEventListener('message', (e) => {
  if (e.origin !== location.origin || e.source !== frame.contentWindow || e.data?.type !== 'libaw-play') return;
  // The bonus mission's starts and results are counted apart ("bonus-start", "bonus-win", "bonus-loss"); the rest as always.
  const m = e.data, bonus = m.mission === 'takeover', once = (k) => { const key = `${m.game}:${k}`; if (counted.has(key)) return; counted.add(key); count(bonus && ['start', 'win', 'loss'].includes(k) ? `bonus-${k}` : k); };
  // A new end card (or a new game) never shows an earlier win's leaderboard panel: only this win's, added below.
  if (m.event === 'over' || m.event === 'start') frame.contentDocument?.getElementById('lb-panel')?.remove();
  if (m.event === 'start') once('start');
  if (m.event === 'day' && [3, 6, 10].includes(m.day)) once(`day${m.day}`);
  if (m.event === 'over') {
    if (!m.restored) once(m.won ? 'win' : 'loss');   // restored: an end counted before a reload, shown again from the saved run
    // A verified win may go on the leaderboard (the relay replays the run; nothing is sent until the player submits).
    if (m.won && m.run && !editorMap && !playtest && !m.playtest) offerBoard(frame.contentDocument, { relay: window.BATTLE_LAB_RELAY, origin: location.origin, run: m.run, day: m.day, mission: m.run.mission });
  }
  if (m.event === 'turn') count(m.bot === 'search-ai' ? 'turn-search-ai' : 'turn-greedy');
});
frame.addEventListener('load', () => frame.contentDocument?.addEventListener('pointerdown', closeMenu));
document.querySelector('main.pr').append(frame);
// The theme changed on another Battle Lab page: follow it (setTheme passes it on to the frame).
addEventListener('storage', (e) => {
  if (e.key === 'battle-lab-theme') setTheme(e.newValue || 'auto');
});
