// The playtest form's rules, apart from its page (map-playtest.js): which formats a map can play, the
// sides and bots a request names, and what a bot is called (node tests/playtest-format.test.mjs).

export const FORMATS = ['1v1', 'teams', 'ffa'];
/** The formats a map of n armies can play (n null: no map yet). */
export const formatsFor = (n) => (n == null ? FORMATS : n > 2 ? ['teams', 'ffa'] : ['1v1']);
/** The format to show: the one picked when the map can play it, else teams from 4 armies, a free-for-all for 3. */
export function formatOf(n, picked) {
  if (picked && formatsFor(n).includes(picked)) return picked;
  return n == null || n === 2 ? '1v1' : n > 3 ? 'teams' : 'ffa';
}
/** Why a format can't be picked, or ''. */
export const formatNote = (n) => (n == null ? '' : n > 2 ? `This map has ${n} players; 1v1 needs a 2-player map.`
  : 'This map has 2 players; Teams and Free-for-all need 3 or more.');
/** Two teams to start from: the relay's suggestion, else (it suggests a free-for-all) alternating. */
export const startTeams = (n, suggested) => (suggested?.length === n && new Set(suggested).size === 2 ? [...suggested]
  : Array.from({ length: n }, (_, i) => (i % 2 ? '2' : '1')));
/** A request's sides and bots. The relay calls player 1's side team 1 and gives it the first bot, so
 *  when the form has player 1 on Team 2 both are turned around here. */
export function sidesAndBots(format, teams, bots) {
  if (format === '1v1') return { bots };
  if (format === 'ffa') return { teams: teams.map((_, i) => String(i + 1)), bots: [bots[0], bots[0]] };
  const flip = teams[0] === '2';
  return { teams: flip ? teams.map((t) => (t === '2' ? '1' : '2')) : [...teams], bots: flip ? [bots[1], bots[0]] : [...bots] };
}

// Commander Wars is one entry in the bot select, with a style each.
export const CW = 'commanderwars', CW_LABEL = 'Commander Wars';
export const baseOf = (id) => (id === CW || id?.startsWith(`${CW}-`) ? CW : id);
const CW_STYLE = { [CW]: 'Counterpoint', [`${CW}-counterpoint`]: 'Counterpoint', [`${CW}-normal`]: 'Normal', [`${CW}-offensive`]: 'Offensive', [`${CW}-veryeasy`]: 'Very Easy' };
export const styleOf = (id, label = id) => CW_STYLE[id] ?? /\(([^)]+)\)\s*$/.exec(label)?.[1] ?? label;
/** A list row's bot (the relay names an in-house one by its label, a registered one by its id) as the form names it. */
export function botName(raw, house = [], outside = []) {
  const b = outside.find((x) => x.name === raw) ?? house.find((x) => x.id === raw || x.label === raw);
  const id = b?.name ?? b?.id ?? raw;
  if (baseOf(id) === CW) return `${CW_LABEL} ${styleOf(id, b?.label)}`;
  if (b) return (b.name ? b.awbw : null) || b.label || id;
  return { juggermaster: 'JuggerMaster_BOT', Counterpoint: `${CW_LABEL} Counterpoint` }[raw] ?? raw;
}
/** "A", or "A vs B" when they differ. */
export function lineupName(x, house, outside) {
  const [a, b] = (x.lineup?.length === 2 ? x.lineup : [x.bot || 'FlakBot']).map((r) => botName(r, house, outside));
  return !b || a === b ? a : `${a} vs ${b}`;
}
