// A worker that plays a playtest's games in this browser, one at a time (docs/local-playtest.md).
import { referee, loadBot } from './workshop-run.js';
import { FUEL, playGame } from './local-playtest-game.js';
import { gameStats, tablesOf } from './local-playtest-report.js';

const get = (f) => fetch(f).then((r) => { if (!r.ok) throw new Error(`${f}: ${r.status}`); return r; });
const json = (f) => get(f).then((r) => r.json());
const load = (async () => {
  const [wasm, terrain, units] = await Promise.all([get('/workshop/referee.wasm').then((r) => r.arrayBuffer()), json('/libaw/data/terrain.json'), json('/libaw/data/units.json')]);
  return { module: await WebAssembly.compile(wasm), tables: tablesOf(terrain, units) };
})();
load.catch(() => {});   // each job says so
const bots = {}, EACH = 8;   // games for one referee: its memory never shrinks, and a new one for every game would pile up (meter.rs)
let table = null, played = 0, files = {};
/** module: the hash of a submitted bot's version, which the set keeps and the page downloads once for all its workers; the others are the site's own files. */
const bot = (ref, id, label, module) => (bots[module ?? id] ??= (module ? Promise.resolve(files[module]) : get(`/workshop/bots/${id}.wasm`).then((r) => r.arrayBuffer())).then((b) => loadBot(ref, label, new Uint8Array(b), FUEL)));

onmessage = async ({ data: job }) => {
  if (job.files) { files = job.files; return; }
  let step = 'load';
  try {
    const { module, tables } = await load;
    if (!table || played++ % EACH === 0) table = await referee(module);
    const ref = table;
    const two = [await bot(ref, job.bots[0], job.labels[0], job.modules?.[0]), await bot(ref, job.bots[1], job.labels[1], job.modules?.[1])];
    step = 'play';
    const doc = playGame(ref, job, two, ({ day, odds }) => postMessage({ n: job.n, day, odds })), fault = doc.meta.bot_fault ?? null;
    doc.meta.playtest = `local:${job.id}`;
    const stats = fault ? null : gameStats(doc, tables, job.teams.length > 2 ? job.teams : null);
    const game = await new Response(new Blob([JSON.stringify(doc)]).stream().pipeThrough(new CompressionStream('gzip'))).arrayBuffer();   // bytes: a private window in Safari keeps no Blobs
    postMessage({ n: job.n, done: true, stats, fault, game }, [game]);
  } catch (e) { postMessage({ n: job.n, error: e.message, step }); }
};
