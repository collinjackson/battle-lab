// The Spectate replay page's "Plan this turn" (an AWBW game, finished or followed live; never fog):
// the turn at the moment the viewer shows goes to /plan, which plays it with libaw's engine in the
// browser. Nothing is sent to AWBW: the plan is kept in this browser (localStorage) for the new tab.
import { planAt, PLAN_KEY } from './plan-core.js';

const $ = (id) => document.getElementById(id);
const q = new URLSearchParams(location.search);
const btn = $('r-plan');
const viewer = () => document.querySelector('#rview iframe')?.contentWindow ?? null;
if (btn && q.get('awbw')) {
  // Shown once the viewer has the game, and only for a game without fog.
  const t = setInterval(() => {
    let G = null;
    try { G = viewer()?.__game; } catch { /* not loaded */ }
    if (!G?.game) return;
    clearInterval(t);
    if (!G.game.turns[0]?.start?.fog) btn.hidden = false;
  }, 500);
  btn.onclick = () => {
    try {
      const G = viewer().__game;
      const live = !$('r-live')?.hidden && $('r-live')?.dataset.state === 'live';
      const plan = planAt(G, { title: $('r-title')?.textContent?.trim() ?? '', game: q.get('awbw'), live });
      localStorage.setItem(PLAN_KEY, JSON.stringify(plan));
      window.open('/plan', '_blank', 'noopener');
    } catch (e) {
      alert(e.message === 'QuotaExceededError' ? 'This game is too big to plan here.' : e.message);
    }
  };
}
