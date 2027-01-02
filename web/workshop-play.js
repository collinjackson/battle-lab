// A worker that plays games for the page (docs/workshop.md): one game to watch, or all twenty.
import { OPPONENTS } from './workshop-foes.js';
import { referee, loadBot, playGame, gameSetup, readMap, explain, GAMES } from './workshop-run.js';

const get = (f) => fetch(f).then((r) => { if (!r.ok) throw new Error(`${f}: ${r.status}`); return r; });
const [ref, units] = await Promise.all([
  get('/workshop/referee.wasm').then((r) => r.arrayBuffer()).then((b) => WebAssembly.compile(b)).then(referee),
  get('/libaw/data/units.json').then((r) => r.json())]);
// Opponents and maps are loaded when they're first played; one that fails to load is asked for again the next time.
const opponents = {}, maps = {};
const keep = (all, id, load) => (all[id] ??= load().catch((e) => { delete all[id]; throw e; }));
const mapOf = (id) => keep(maps, id, () => get(`/workshop/maps/${id}.json`).then((r) => r.text()));

function one(me, other, lines, map, n, story) {
  const s = gameSetup(map, units, n), bots = s.seat ? [other, me] : [me, other];
  const g = playGame(ref, s.map, bots, s.seed, { story, watch: s.seat, stopAt: 'fuel' });
  const w = g.result?.winner, mine = ['101', '102'][s.seat];
  return { n, seat: s.seat, extra: s.extra, even: s.even, day: g.result?.day ?? null, reason: g.result?.reason ?? null, stopped: g.stopped,
    outcome: g.stopped ? 'stopped' : w == null ? 'draw' : String(w) === mine ? 'win' : 'loss',
    problems: g.strikes.filter((x) => x.seat === s.seat).map((x) => ({ day: x.day, kind: x.kind, ...explain(ref, x, lines) })),
    logs: g.logs, most: g.most[s.seat], fuel: g.fuel[s.seat], moves: g.moves[s.seat], story: g.story };
}

onmessage = async ({ data }) => {
  const { id, job } = data;
  try {
    const map = data.mapText ?? await mapOf(data.on);   // ours by name; others come with the message
    if (job === 'start') { ref.start(map, 1, true); const story = ref.story({}); postMessage({ id, story }, [story.buffer]); return; }
    const { id: file, name } = OPPONENTS.find((o) => o.id === data.opponent);
    const other = await keep(opponents, file, async () => loadBot(ref, name, new Uint8Array(await (await get(`/workshop/bots/${file}.wasm`)).arrayBuffer()))), t = performance.now();
    const me = await loadBot(ref, data.name, data.wasm);   // after the opponent: ref.w.place answers for the last one metered
    const lines = readMap(data.map);
    if (job === 'play') {
      const g = one(me, other, lines, map, data.n, true);
      postMessage({ id, game: g, ms: performance.now() - t }, [g.story.buffer]);
    } else if (job === 'where') {
      // The same game on an unoptimized build, to its first problem: which line?
      const s = gameSetup(map, units, data.n), g = playGame(ref, s.map, s.seat ? [other, me] : [me, other], s.seed, { watch: s.seat, stopAt: 'strike' });
      const x = g.strikes.find((k) => k.seat === s.seat);
      postMessage({ id, line: x ? explain(ref, x, lines).line : null });
    } else if (job === 'test') {
      const games = [];
      // Its share of the games: the page splits a long test over a few of these workers.
      for (let n = data.from ?? 0; n < (data.games ?? GAMES); n += data.by ?? 1) {
        const g = one(me, other, lines, map, n, false);
        games.push(g); postMessage({ id, progress: g });
        if (g.stopped) break;
      }
      postMessage({ id, games, ms: performance.now() - t });
    }
  } catch (e) { postMessage({ id, error: e.message }); }
};
postMessage({ ready: true });
