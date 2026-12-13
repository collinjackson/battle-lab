// The Plan page (/plan): one turn of an AWBW game, from the moment the replay viewer showed (Plan
// this turn on the Custom page), played with libaw's engine in the browser: the player to move
// acts, the others pass or libaw's greedy bot replies. A what-if: nothing is sent to AWBW.
import { mountControls, initTheme, setTheme, initLook, initMenu } from './controls.js';
import { planSrc, PLAN_KEY } from './plan-core.js';
import { searchAiRoute } from './practice-frame.js';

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
  if (plan.game) $('pl-back').href = `/custom?awbw=${encodeURIComponent(plan.game)}&turn=${plan.turn}&step=${plan.step}`;
  let theme = 'auto';
  try { theme = localStorage.getItem('battle-lab-theme') || 'auto'; } catch { /* private mode */ }
  frame = document.createElement('iframe');
  frame.title = 'Plan board';
  // Search AI replies only in finished games (a live game's plan never asks a bot that could help).
  frame.src = planSrc({ theme, art: look.art, water: `${location.origin}/awbw-water.json`,
    bot: plan.live ? '' : searchAiRoute(window.BATTLE_LAB_RELAY, location.origin) });
  // The planner asks for its turn once it's ready.
  addEventListener('message', (e) => {
    if (e.origin === location.origin && e.source === frame.contentWindow && e.data?.type === 'libaw-plan-ready') {
      frame.contentWindow.postMessage({ type: 'libaw-plan', plan }, location.origin);
    }
  });
  frame.addEventListener('load', () => frame.contentDocument?.addEventListener('pointerdown', closeMenu));
  document.querySelector('main.pr').append(frame);
}
addEventListener('storage', (e) => { if (e.key === 'battle-lab-theme') setTheme(e.newValue || 'auto'); });
