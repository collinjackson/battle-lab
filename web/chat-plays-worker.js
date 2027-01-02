// The rules and the bots of "Chat plays" (docs/chat-plays.md), in one worker: it answers one request after another.
import { referee, loadBot } from './workshop-run.js';
import { ChatGame, browserBot, nextOf, mapInfo } from './chat-plays-core.js';
import { applyStep } from '/libaw/web/js/story.js';

const FUEL = 20_000_000_000;   // a decision's limit, as in playtests
const get = (f) => fetch(f).then((r) => { if (!r.ok) throw new Error(`${f}: ${r.status}`); return r; });
const ref = get('/workshop/referee.wasm').then((r) => r.arrayBuffer()).then((b) => WebAssembly.compile(b)).then(referee), units = get('/libaw/data/units.json').then((r) => r.json());
const bots = {};
let game = null, opponent = null;
const loaded = async (id) => { bots[id] ??= await loadBot(await ref, id, new Uint8Array(await (await get(`/workshop/bots/${id}.wasm`)).arrayBuffer()), FUEL); };
const state = () => ({ position: game.position(), turn: game.story, still: { ...game.story, start: game.state, steps: [] }, keys: game.keys.length });   // still: the board now, without how it came about

const DO = {
  async start({ map, title, seat, names, seed, keys, bots: ids, opponent: them }) {
    for (const id of new Set([...ids, them])) await loaded(id);
    game = new ChatGame(await ref, bots, applyStep, { info: mapInfo(await (await get(`/workshop/maps/${map}.json`)).text(), await units), title, seat, names, seed }, keys);
    opponent = browserBot(them, names[2 - seat]);
    return state();
  },
  state,
  hints: ({ ids }) => ids.map((id) => [id, game.hint(id)]),
  play: ({ key }) => { const r = game.play(key); return { ...r, ...state(), turn: r.turn }; },
  /** The opponent's next action, played. */
  async reply() { const key = await nextOf(opponent, game); return { key, ...DO.play({ key }) }; },
};
let last = Promise.resolve();
onmessage = ({ data }) => {
  last = last.then(async () => {
    try { postMessage({ id: data.id, ok: await DO[data.do](data) }); } catch (e) { postMessage({ id: data.id, error: e.message }); }
  });
};
