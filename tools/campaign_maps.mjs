// The campaign's maps as the practice page sends them to the relay's Search AI route (libaw's
// hostedView: the area in play before the map event, the whole map after, and the free game's
// map), written for server/hosted_bot.py's allowlist (it hashes the terrain). Run at deploy
// (deploy/relay.sh) and by the tests:   node tools/campaign_maps.mjs LIBAW OUT.json
import { readFileSync, writeFileSync } from 'node:fs';
import { pathToFileURL } from 'node:url';
const [libaw, out] = process.argv.slice(2);
const E = await import(pathToFileURL(`${libaw}/web/pkg/libaw_wasm.js`).href);
await E.default({ module_or_path: readFileSync(`${libaw}/web/pkg/libaw_wasm_bg.wasm`) });
const { hostedView } = await import(pathToFileURL(`${libaw}/web/js/local.js`).href);
const camp = JSON.parse(E.practice_start(JSON.stringify({ campaign: true }))).state;
// The bonus mission (libaw's takeover): the whole map from the start, with the megabase tiles like Hard Rain's.
const bonus = JSON.parse(E.practice_start(JSON.stringify({ mission: 'takeover' }))).state;
const states = [hostedView(camp).state, hostedView({ ...camp, campaign: { ...camp.campaign, region: null } }).state,
  JSON.parse(E.practice_start('{}')).state, hostedView(bonus).state];
const maps = states.map((s) => { const gs = JSON.parse(E.turn_file(JSON.stringify(s), '{}')).gameState; return { terrain: gs.terrain, buildings: gs.buildings }; });
writeFileSync(out, JSON.stringify({ format: 'battle-lab-campaign-maps', version: 1, maps }));
console.log(`${out}: ${maps.length} campaign maps`);
