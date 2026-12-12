// The Practice page (/practice, and /custom?practice=1): a shooting gallery for learning AWBW's
// units, from libaw (web/practice.html in libaw, vendored at /libaw/): your units and factories,
// targets in reach that never move, End turn straight back to you. The engine runs in the frame;
// this page adds Battle Lab's header and Settings (theme and tileset).
import { mountControls, initTheme, setTheme, initLook, initMenu } from './controls.js';
import { practiceSrc } from './practice-frame.js';

mountControls();
initTheme();
const closeMenu = initMenu();
const look = initLook((k) => {
  // The tileset switches in place (the game goes on); the frame reads the other settings only as it loads.
  if (k === 'art') frame.contentWindow?.postMessage({ type: 'libaw-art', art: look.art }, location.origin);
});
let theme = 'auto';
try { theme = localStorage.getItem('battle-lab-theme') || 'auto'; } catch { /* private mode */ }
const frame = document.createElement('iframe');
frame.title = 'Practice board';
frame.src = practiceSrc({ theme, art: look.art, search: location.search });
frame.addEventListener('load', () => frame.contentDocument?.addEventListener('pointerdown', closeMenu));
document.querySelector('main.pr').append(frame);
// The theme changed on another Battle Lab page: follow it (setTheme passes it on to the frame).
addEventListener('storage', (e) => {
  if (e.key === 'battle-lab-theme') setTheme(e.newValue || 'auto');
});
