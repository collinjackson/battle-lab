// The Plan page (/plan): one turn of an AWBW game, from the moment the replay viewer showed (Plan
// this turn on the Spectate page), played with libaw's engine in the browser: the player to move
// acts, the others pass or libaw's greedy bot replies. A what-if: nothing is sent to AWBW.
import { mountControls, initTheme, setTheme, initLook, initMenu, initSound, playRotation } from './controls.js';
import { themeURL } from './sound.js';
import { planSrc, PLAN_KEY } from './plan-core.js';

const $ = (id) => document.getElementById(id);
mountControls();
initTheme();
const closeMenu = initMenu();
const look = initLook((k) => { if (k === 'art') frame?.contentWindow?.postMessage({ type: 'libaw-art', art: look.art }, location.origin); });
let plan = null;
try { plan = JSON.parse(localStorage.getItem(PLAN_KEY) || 'null'); } catch { /* none */ }
let frame = null;
if (!plan?.start) {
  $('pl-empty').hidden = false;
} else {
  document.title = `Plan · Day ${plan.day} · Battle Lab`;
  $('pl-what').textContent = `${plan.title || `AWBW game ${plan.game}`} · day ${plan.day}${plan.step ? `, after ${plan.step} actions` : ''}`;
  if (plan.game) $('pl-back').href = `/spectate?awbw=${encodeURIComponent(plan.game)}&turn=${plan.turn}&step=${plan.step}`;
  let theme = 'auto';
  try { theme = localStorage.getItem('battle-lab-theme') || 'auto'; } catch { /* private mode */ }
  frame = document.createElement('iframe');
  frame.title = 'Plan board';
  // libaw's greedy bot replies: Search AI plays only the campaign's own maps, so it can never be
  // asked about a real AWBW game.
  frame.src = planSrc({ theme, art: look.art, water: `${location.origin}/awbw-water.json` });
  // The planner asks for its turn once it's ready.
  addEventListener('message', (e) => {
    if (e.origin === location.origin && e.source === frame.contentWindow && e.data?.type === 'libaw-plan-ready') {
      frame.contentWindow.postMessage({ type: 'libaw-plan', plan }, location.origin);
    }
  });
  frame.addEventListener('load', () => frame.contentDocument?.addEventListener('pointerdown', closeMenu));
  document.querySelector('main.pr').append(frame);
}
// Sound: the theme of the CO whose turn is planned (no plan: the Endless soundtrack's themes in turn).
const planCO = plan?.start?.players?.find((p) => String(p.id) === String(plan.player))?.co;
const { sound, hearBoard } = initSound({ boardTheme: (force) => planCO ? sound.playTheme(themeURL(planCO, null, sound.game), force) : playRotation(sound, force) });
if (frame) hearBoard(frame);
addEventListener('storage', (e) => { if (e.key === 'battle-lab-theme') setTheme(e.newValue || 'auto'); });
