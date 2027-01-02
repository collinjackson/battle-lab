#!/usr/bin/env node
// Makes the playtest that "Chat plays" plays against a bot of the bot API (docs/chat-plays.md), and prints the controls to write for it.
//   EXHIBITION_TOKEN=... node tools/chat_plays_game.mjs --relay URL --bot NAME --map airfield --agreed [--game 2]
// --agreed: the bot's author said yes. Needs vendor/ (tools/vendor_workshop.sh, tools/vendor_libaw.sh).
import { readFileSync } from 'node:fs';
import { parseArgs } from 'node:util';
import { mapInfo } from '../web/chat-plays-core.js';

const MAPS = { skirmish: 'Skirmish', airfield: 'Airfield', valley: 'Long Valley' }, V = new URL('../vendor/', import.meta.url);
const { values: a } = parseArgs({ options: { relay: { type: 'string' }, bot: { type: 'string' }, map: { type: 'string', default: 'airfield' }, agreed: { type: 'boolean', default: false }, game: { type: 'string', default: '1' } } });
const token = process.env.EXHIBITION_TOKEN;
if (!token || !a.relay || !a.bot || !Object.hasOwn(MAPS, a.map) || !(Number(a.game) >= 1)) { console.error('EXHIBITION_TOKEN=... node tools/chat_plays_game.mjs --relay URL --bot NAME --map skirmish|airfield|valley --agreed [--game N]'); process.exit(2); }
const info = mapInfo(readFileSync(new URL(`workshop/maps/${a.map}.json`, V), 'utf8'), JSON.parse(readFileSync(new URL('libaw/data/units.json', V))));
const r = await fetch(new URL('/playtest/chat/new', a.relay), { method: 'POST', headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' }, body: JSON.stringify({ bot: a.bot, agreed: a.agreed, map: { key: a.map, name: MAPS[a.map], map_info: info } }) });
const d = await r.json().catch(() => ({}));
if (!r.ok) { console.error(`HTTP ${r.status}: ${d.error ?? 'no answer'}`); process.exit(1); }
console.log(`Page: ${d.url}\nControls: ${JSON.stringify({ game: Number(a.game), paused: false, ended: false, opponent: 'api', name: d.name, playtest: d.id, map: a.map })}`);
