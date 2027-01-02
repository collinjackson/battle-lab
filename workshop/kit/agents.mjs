// AGENTS.md of the folder that /bots/write gives for a coding agent (web/workshop-kit.js): the commands, then the rules of "Copy for AI".
//   node workshop/kit/agents.mjs vendor/workshop/lib > AGENTS.md
import { readFileSync } from 'node:fs';
import { prompt } from '../ai/prompt.mjs';
const f = (n) => readFileSync(`${process.argv[2]}/${n}`, 'utf8'), rules = prompt(f('battlelab.ts'), f('main.ts'), f('starter.ts')), at = rules.indexOf('# How the bot runs');
if (at < 0) throw new Error('agents.mjs: the prompt has no "# How the bot runs"');
process.stdout.write(`# A bot for Battle Lab

bot.ts is the bot, written in AssemblyScript. It plays an Advance Wars-style game. Change only bot.ts.

- battlelab.ts is what bot.ts can use. It's here to read: a build uses its own copy, so changes to it do nothing.
- lab.mjs builds and tests. It needs Node 22 or later and nothing else. Don't install AssemblyScript or other packages: another version makes another module.

# Commands

    node lab.mjs build                      compile bot.ts to bot.wasm, or say which lines are wrong
    node lab.mjs test [OPPONENT] [MAP]      20 games. The same code always gets the same result
    node lab.mjs play N [OPPONENT] [MAP]    what happened in game N
    node lab.mjs list                       the opponents, weakest first, and the maps

Without names, the games are the ones picked on the page. The first run downloads the compiler, the rules, the opponents and the maps
from the page's site into .lab/. No command sends the code anywhere.

# How to work

1. Run the test before changing anything, and note the result.
2. Look at games that were lost with \`play N\`. Change one thing for a reason you saw there.
3. Test again. Keep the change only if it wins more. Undo it if it doesn't.
4. Before you finish, test on a second map and against a second opponent: a change can win in one place and lose in others.

# When the bot is ready

The author opens bot.ts on the page this folder came from ("Open bot.ts" under "Use your own coding agent"). "Add it to Battle Lab" there says how it joins the site's bots.

${rules.slice(at)}`);
