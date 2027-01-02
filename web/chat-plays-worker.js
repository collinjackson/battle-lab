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
  async start({ map, title, seat, names, seed, keys, bots: ids, opponent: them, banned = [] }) {
    for (const id of new Set([...ids, ...(them ? [them] : [])])) await loaded(id);
    game = new ChatGame(await ref, bots, applyStep, { info: mapInfo(await (await get(`/workshop/maps/${map}.json`)).text(), await units), title, seat, names, seed, banned }, keys);
    opponent = them && browserBot(them, names[2 - seat]);
    return state();
  },
  state,
  hints: ({ ids }) => ids.map((id) => [id, game.hint(id)]),
  play: ({ key }) => { const r = game.play(key); return { ...r, ...state(), turn: r.turn }; },
  /** The opponent's next action, played. */
  async reply() { const key = await nextOf(opponent, game); return { key, ...DO.play({ key }) }; },
  /** An opponent over the bot API: what it's asked, and its answer played. One that isn't legal, or none, ends its turn. */
  question: () => game.question(),
  answer({ action }) { const key = (action && game.answer(action)) ?? 'end'; return { key, ...DO.play({ key }) }; },
  /** The game's storyboard, gzipped, in base64. */
  async whole() {
    const b = new Uint8Array(await new Response(new Blob([JSON.stringify(game.whole)]).stream().pipeThrough(new CompressionStream('gzip'))).arrayBuffer());
    let s = ''; for (let i = 0; i < b.length; i += 8192) s += String.fromCharCode(...b.subarray(i, i + 8192));
    return btoa(s);
  },
};
let last = Promise.resolve();
onmessage = ({ data }) => {
  last = last.then(async () => {
    try { postMessage({ id: data.id, ok: await DO[data.do](data) }); } catch (e) { postMessage({ id: data.id, error: e.message }); }
  });
};
