// The Campaign page (/campaign; /practice and /custom?practice=1 redirect here): one escalating
// game for learning AWBW, from libaw (web/practice.html in libaw, vendored at /libaw/): Orange Star
// against Sturm's Black Hole, Black Hole played by Search AI through the relay (libaw's greedy bot
// when it's down). The engine runs in the frame; this page adds
// Battle Lab's header and Settings (theme, tileset, dim).
import { mountControls, initTheme, setTheme, initLook, initMenu, initSound } from './controls.js';
import { themeURL, stepSounds } from './sound.js';
import { practiceSrc, searchAiRoute } from './practice-frame.js';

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
// reports (libaw-turn, libaw-sfx).
let co = 'Andy';
const { sound, hearBoard } = initSound({ boardTheme: (force) => sound.playTheme(themeURL(co, null, sound.game), force) });
hearBoard(frame);
addEventListener('message', (e) => {
  if (e.origin !== location.origin || e.source !== frame.contentWindow) return;
  if (e.data?.type === 'libaw-turn' && e.data.co) { co = e.data.co; if (sound.enabled) sound.playTheme(themeURL(co, null, sound.game), true); }   // a new turn: its CO's theme at once (as AWBW)
  if (e.data?.type === 'libaw-sfx' && sound.enabled) {
    for (const s of e.data.steps ?? []) for (const fx of stepSounds(s.step, { kind: s.kind, seconds: s.seconds ?? 0 }))
      setTimeout(() => sound.play(fx.name, fx.stop), fx.at * 1000);
  }
});
frame.addEventListener('load', () => frame.contentDocument?.addEventListener('pointerdown', closeMenu));
document.querySelector('main.pr').append(frame);
// The theme changed on another Battle Lab page: follow it (setTheme passes it on to the frame).
addEventListener('storage', (e) => {
  if (e.key === 'battle-lab-theme') setTheme(e.newValue || 'auto');
});
