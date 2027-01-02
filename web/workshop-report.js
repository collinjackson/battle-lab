// What happened in a bot's games, as text for an AI (docs/workshop.md). No DOM: the page, the folder and the tests use it.
const count = (list) => { const n = new Map(); for (const x of list) n.set(x, (n.get(x) ?? 0) + 1); return [...n].sort((a, b) => b[1] - a[1]).map(([k, c]) => (c > 1 ? `${c} ${k}` : k)).join(', ') || 'nothing'; };
const COST = { Infantry: 1000, Mech: 3000, Recon: 4000, Tank: 7000, 'Md.Tank': 16000, Neotank: 22000, 'Mega Tank': 28000, APC: 5000, Artillery: 6000, Rocket: 15000, 'Anti-Air': 8000, Missile: 12000, 'B-Copter': 9000, 'T-Copter': 5000, Fighter: 20000, Bomber: 22000, Stealth: 24000, Battleship: 28000, Cruiser: 18000, Lander: 12000, Sub: 20000, 'Black Boat': 7500, Carrier: 30000, Piperunner: 20000, 'Black Bomb': 25000 };

/** A watched game's story (workshop-run.js) as counts: by day and side, what was built, lost (and to what) and captured; and what each side's attacks did, in funds. */
export function follow(story, seat) {
  const turns = JSON.parse(typeof story === 'string' ? story : new TextDecoder().decode(story)).turns, me = [101, 102][seat], days = [];
  const who = (id) => (Number(id) === me ? 'me' : 'they'), sides = (f) => ({ me: f(), they: f() }), fights = sides(() => ({ n: 0, destroyed: 0, lost: 0 }));
  for (const t of turns) {
    const k = who(t.player), units = new Map(Object.values(t.start.units).map((u) => [u.id, { kind: u.kind, owner: u.owner, hp: u.hp.hi }]));
    let d = days.at(-1);
    if (!d || d.day !== t.day) days.push(d = { day: t.day, ...sides(() => ({ units: [], buildings: 0, built: [], lost: [], took: 0, stole: 0 })) });
    for (const side of ['me', 'they']) { d[side].units = [...units.values()].filter((u) => who(u.owner) === side).map((u) => u.kind); d[side].buildings = t.start.buildings.filter((b) => b[2].owner && who(b[2].owner) === side).length; }
    for (const s of t.steps) {
      if (s.type === 'build') { d[k].built.push(s.unit.kind); units.set(s.unit.id, { kind: s.unit.kind, owner: s.unit.owner, hp: 100 }); }
      if (s.type === 'capture' && s.done) { const b = t.start.buildings.find((x) => x[0] === s.at[0] && x[1] === s.at[1]); d[k].took++; if (b?.[2].owner) d[k].stole++; }
      if (s.type === 'fire' && s.attacker && s.defender) {
        const a = units.get(s.attacker.unit_id), v = units.get(s.defender.unit_id);
        if (!a || !v) continue;
        const hurt = (u, x) => { const was = u.hp; u.hp = x.hp.hi; return (COST[u.kind] ?? 0) * Math.max(0, was - u.hp) / 100; }, f = fights[k];
        f.n++; f.destroyed += hurt(v, s.defender); f.lost += hurt(a, s.attacker);
        for (const [u, by] of [[v, a], [a, v]]) if (u.hp <= 0) d[who(u.owner)].lost.push(`${u.kind} (to ${by.kind})`);
      }
    }
  }
  return { days, fights };
}

const k = (n) => `${(n / 1000).toFixed(0)},000`.replace(/^0,000$/, '0');
const fightText = (f) => `${f.n} attacks destroyed ${k(f.destroyed)} funds of units and cost ${k(f.lost)} in return`;
/** The days' lines, two days in one when there are many. */
export function digest({ days, fights }) {
  const step = days.length > 16 ? 2 : 1, lines = [];
  for (let i = 0; i < days.length; i += step) {
    const d = days.slice(i, i + step), all = (side, what) => d.flatMap((x) => x[side][what]), sum = (side, what) => d.reduce((s, x) => s + x[side][what], 0);
    const side = (s, name) => [`${name} has ${count(d[0][s].units)}, ${d[0][s].buildings} buildings`, all(s, 'built').length && `built ${count(all(s, 'built'))}`, all(s, 'lost').length && `lost ${count(all(s, 'lost'))}`, sum(s, 'took') && `captured ${sum(s, 'took')}${sum(s, 'stole') ? ` (${sum(s, 'stole')} from the other side)` : ''}`].filter(Boolean).join('; ');
    lines.push(`Day ${d[0].day}${step > 1 && d.length > 1 ? `-${d.at(-1).day}` : ''}. ${side('me', 'Bot')}. ${side('they', 'Opponent')}.`);
  }
  return [...lines, `The bot's ${fightText(fights.me)}. The opponent's ${fightText(fights.they)}.`].join('\n');
}
const total = ({ days, fights }) => { const all = (s, w) => days.flatMap((d) => d[s][w]), end = days.at(-1); return `The bot built ${count(all('me', 'built'))}; the opponent built ${count(all('they', 'built'))}. Buildings at the end: ${end.me.buildings} against ${end.they.buildings}. The bot's ${fightText(fights.me)}; the opponent's ${fightText(fights.they)}.`; };

const END = { last_standing: 'by destroying the army or taking the HQ', day_limit: 'nobody won by day 30' };
const head = (s) => `Game ${s.n + 1}, which the bot ${{ win: 'won', loss: 'lost', draw: 'drew' }[s.outcome] ?? 'stopped'} on day ${s.day} (${END[s.reason] ?? s.reason})`;
/** The games and up to three watched ones (usually lost): the first by days, the others as totals. */
export function testReport({ games, opponent, map, story = null, stories = story ? [story] : [] }) {
  const n = (x) => games.filter((g) => g.outcome === x).length, bad = new Map();
  for (const g of games) for (const p of g.problems) { const t = `${p.line ? `Line ${p.line}: ` : ''}${p.text}`; bad.set(t, (bad.get(t) ?? 0) + 1); }
  return [`Against ${opponent} on ${map}: won ${n('win')}, lost ${n('loss')}, drew ${n('draw')} of ${games.length}.`,
    ...[...bad].slice(0, 5).map(([t, c]) => `Problem (${c} times; the bot's turn ended there): ${t}`),
    ...stories.map((s, i) => (i ? `${head(s)}: ${total(follow(s.story, s.seat))}` : `${head(s)}:\n${digest(follow(s.story, s.seat))}`))].join('\n').slice(0, 6000);
}
/** The games worth watching: lost ones, spread out, then drawn ones. */
export const toWatch = (games, n = 3) => { const bad = [...games.filter((g) => g.outcome === 'loss'), ...games.filter((g) => g.outcome === 'draw' || g.outcome === 'stopped')]; return bad.filter((_, i) => i % Math.max(1, Math.ceil(bad.length / n)) === 0).slice(0, n).map((g) => g.n); };
