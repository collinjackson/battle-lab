// "Bot's choice" on the playtest page: a side's CO left to its bot, from a tier of AWBW's tier list and every weaker one.
// The relay sends the lists (GET /playtest/api/me "co_tiers") and checks every request (server/co_pick.py).
export const TIERS_PAGE = 'https://awbw.amarriner.com/co_tiers.php';
export const TIERS = [0, 1, 2, 3, 4];
export const choiceOf = (tier) => `Bot's choice: Tier ${tier}`;
/** The tier of a "Bot's choice" value, else null. */
export const tierOf = (co) => { const m = /^Bot's choice: Tier ([0-4])$/.exec(co ?? ''); return m ? Number(m[1]) : null; };
/** The list for these rules, by its name on AWBW's page. */
export const listFor = (tiers, { funds, fog }) => (funds >= tiers.high_funds_min ? (fog ? 'High Funds Fog' : 'High Funds') : fog ? 'Fog of War' : 'Standard');
/** The COs a choice offers, a row a tier: [{tier, cos}]. limits: the CO lists of bots that don't play every CO. */
export function offered(tiers, tier, rules, limits = []) {
  const rows = tiers.lists[listFor(tiers, rules)];
  return TIERS.slice(tier).map((t) => ({ tier: t, cos: rows[t].filter((c) => limits.every((l) => l.includes(c))) })).filter((r) => r.cos.length);
}
/** Which sides may be a choice: both with two bot API bots, one at a time with one (ours plays the CO picked in the pair's other game), else none. */
export const openSides = (api, values) => (api === 2 ? [true, true] : api === 1 ? values.map((_, i) => tierOf(values[1 - i]) === null) : [false, false]);
