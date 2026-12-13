// Plan this turn, without the DOM (tests/plan.test.mjs runs it): the turn the replay viewer shows,
// as libaw's planner takes it (practice.html?plan=1, postMessage libaw-plan), and the planner's
// frame address. The planner plays it with libaw's engine in the browser: nothing goes to AWBW.
export const PLAN_KEY = 'battle-lab-plan';
export const PLAN_PAGE = '/libaw/web/practice.html';
const SCHEMES = { light: 'light', dark: 'dark', os: 'light', yc: 'light', bm: 'dark', ge: 'dark', bh: 'dark', nord: 'dark', tokyo: 'dark' };

/** The plan at the viewer's place: G is libaw's viewer (window.__game: game, at). The turn's start
 *  and the steps already played up to the place shown. Throws for a fog game (Battle Lab never
 *  shows those while they're played, and a plan would need what the player can't see). */
export function planAt(G, { title = '', game = '', live = false } = {}) {
  const { turn, k } = G.game.clamp(G.at);
  const sb = G.game.turns[turn];
  if (!sb?.start) throw new Error('no turn to plan');
  if (sb.start.fog) throw new Error("Fog games can't be planned here.");
  const n = G.game.stepIndex(turn, k);
  return { start: sb.start, steps: sb.steps.slice(0, n).filter((s) => s.type !== 'end'), names: sb.names ?? {}, countries: sb.countries ?? {},
    title, game: String(game), live: !!live, turn: turn + 1, step: k, day: sb.day, player: sb.player };
}

/** The planner frame's address with Battle Lab's theme scheme and tileset. */
export function planSrc({ theme = 'auto', art = 'awbw', water = '', bot = '' } = {}) {
  const p = new URLSearchParams({ host: '1', plan: '1', theme: SCHEMES[theme] ?? 'auto', art: art === 'libaw' ? 'libaw' : 'awbw' });
  // The other side's reply: Search AI (finished games only; the caller decides), else the greedy bot.
  if (bot) { p.set('bot', bot); p.set('botname', 'Search AI'); }
  if (water) p.set('water', water);
  return `${PLAN_PAGE}?${p}`;
}
