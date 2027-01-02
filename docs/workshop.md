# The bot editor: write a bot in the browser (experiment)

`/bots/tutorial` has six lessons and then free play: an editor with a small bot, a board, and open-source bots to play against.
`/bots/write` opens free play. The bot is compiled, played and saved in the browser. There's no account, and the code is sent nowhere.
It's linked from `/bots/new` and the bot guide, and `deploy/web.sh` copies its files by name.

    tools/workshop.sh        # http://localhost:8770/bots/tutorial

The first run builds libaw's board, the referee and the example bots and downloads the compiler, which takes a few minutes.
It needs git, curl, Python 3, Node, Rust (rustup) and `wasm-bindgen`, and a libaw checkout next to this repo (or `LIBAW`).

## What runs where

| File | What it does |
|---|---|
| `web/workshop.html`, `web/workshop.js` | The page: editor, board, results, saving |
| `web/workshop-lessons.js` | The lessons: their text, the code before and after, and the game that decides |
| `web/workshop-store.js` | What's kept in `localStorage`, and what happens when it's full or blocked |
| `web/workshop-foes.js` | The opponents and maps in the menus. The open bots' credits are `web/workshop-bots.js`'s, which playtests use too |
| `web/workshop-maps.js` | AWBW maps and the map editor's draft as starts |
| `web/workshop-answer.js`, `web/workshop-compare.js`, `web/workshop-report.js` | Copy for AI, and old code against new |
| `web/workshop-editor.js` | The editor, and the list under it. `web/workshop-names.js` works out what to complete and explain |
| `web/workshop-compile.js` | A worker with [AssemblyScript](https://www.assemblyscript.org/)'s compiler. A compile that takes over 30 seconds is stopped |
| `web/workshop-build.js` | How a bot is compiled: for that worker and for the folder below |
| `web/workshop-play.js` | A worker that plays one game or twenty. Stop ends the worker |
| `web/workshop-run.js` | Loading a module, playing a game, explaining a problem. No DOM, so Node runs it in the tests. Playtests use it too |
| `workshop/referee/` | The referee, as WebAssembly: libaw's rules, libaw-arena's questions and answers (`arena-abi`), and the fuel meter |
| `workshop/lib/` | What a bot's code can use (`battlelab.ts`), the entry points (`main.ts`), and the unit and damage tables, which `tables.mjs` makes from libaw's data |
| `tools/vendor_workshop.sh` | Makes `vendor/workshop`, served at `/workshop/` |

The code is in `localStorage` under `battle-lab-workshop`: free play's, each lesson's, and the last 30 versions that were
replaced by something other than typing ("Earlier versions"). When storage is full, the oldest versions go first. Other scripts of this site could
read it there, so don't add third-party scripts to this origin.

The page counts as a visit in the site's anonymous count (`web/visit.js`), at this address through `deploy/web.sh`'s rewrite, because the page may only
connect to its own site. Nothing about the code is in it.

## What a bot can reach

The code may be an AI's, or a backup from somebody else, and the page has the address that the sign-in cookie belongs to. What keeps them apart:

- **A bot is WebAssembly with one import**, `libaw.ask`, the game's own question, and a memory. It gets no function of the page, no network, no storage and no clock.
  The compiler's result with any other import is refused, and a module made by hand with one doesn't load.
- **It runs in a worker.** Fuel ends a loop, 64 MB is all its memory, and **Stop** ends the worker.
- **Its words are text.** Logs, crash messages, compiler errors, file names and map names are put in the page as text, never as markup.
- **If something did slip through**, the page's policy runs no inline script and connects only to this site. The two workers have a policy of their own (`deploy/web.sh`), because a worker doesn't
  have its page's. The sign-in cookie is `HttpOnly`.

`tests/workshop-hostile.test.mjs` tries all of that: a backup and an AI's answer full of markup, code that declares imports, and modules made by hand.
An earlier plan had the editor at an address of its own. That was for an AI chat, sign-in keys and games on our servers, none of which are here. Think of it again before adding
one of them, a third-party script, or bots shared by link. Saved code doesn't move between addresses.

With AWBW's tileset, the site's default, the board loads its pictures from AWBW and GitHub, as on every page. Those requests
name pictures, never the code.

## Lessons

A lesson starts from fixed code, fixes the opponent, the map and one game, and is done when the bot wins that game (the
first: when it has played). The page never looks at what was typed. Each lesson's answer wins all twenty games, and the
code it starts from doesn't win the lesson's own: `tests/workshop-lessons.test.mjs` plays them, so a change to the rules,
a helper, a map or an opponent that breaks a lesson fails there.

**The library has facts and rules, the bot has the judgment.** `battlelab.ts` gives the units, buildings, terrain, legal actions, the damage table
(`baseDamage`) and who could attack a tile next turn (`canAttack`). Every estimate (`gain`, `damage`, `danger`, `safer`, `matchup`, the distances) is
ordinary code in the learner's `bot.ts`. A lesson that needs a new one has it written already (`fresh` in `web/workshop-lessons.js`), marked in the editor.
Free play and the prompt's example start from the last lesson's bot.

The library used to have those estimates (`a.gain`, `a.safer`, `matchup()`...). Bots that people saved or downloaded use them, so they stay and mustn't change what they
return. A comment that starts with "Old." keeps a name out of the lists, completion and the prompt; **Copy for AI** explains the ones that a bot uses. A lesson whose saved
code is from before this starts again, with the old code under "Earlier versions".

## Copy for AI

In free play, **Copy for AI** copies one prompt: the rules and the helpers' declarations (`workshop/ai/prompt.mjs`, from the
library itself), the code, and the last test with a lost game in a few lines. No AI is called. A whole bot that's pasted
takes the place of the code; the old code is kept, both play the same games (`web/workshop-compare.js`), and the author
keeps the new one or goes back. `tryCode(code, why)` in `workshop.js` takes new code from anywhere.

When the new code did worse, **Go back** is the main button, and **Copy the result for AI** copies the old code, the change, the numbers
and a game it lost, and puts the old code back.

## Use your own coding agent

`web/workshop-kit.js` makes `battle-lab-bot.zip` in the page: `bot.ts`, `battlelab.ts` to read, `AGENTS.md` (the commands and the rules,
made by `workshop/kit/agents.mjs` from the prompt above, with a `CLAUDE.md` that points to it), `lab.mjs`, and the map if it isn't one of ours.
`node lab.mjs build`, `test` and `play N` use the page's own compiler, referee and opponents, downloaded once from the
page's address into `.lab/`, so a build is the same file and the games end the same way. **Open bot.ts** brings the file back and
plays it against the code in the editor. `tests/workshop-kit.test.mjs` goes there and back.

## The editor

A plain textarea works at once. [CodeMirror](https://codemirror.net/) (MIT, 161 KB compressed) takes its place when it's loaded, with the text,
cursor and undo kept. The change waits while a letter is being composed or text is being selected, and on a phone until the
keyboard is down. If the file can't be loaded, the textarea stays.

`workshop/lib/names.mjs` makes `names.json` from `battlelab.ts`: every exported name with its type and its `/** comment */`, in the
groups that the `// Group:` lines name. Completion, hover and **What score() can use** all read that file. A new helper
without a comment stops the build, and `tests/workshop-names.test.mjs` compiles every name that's offered.

Mistakes are underlined by AssemblyScript's compiler, 0.6 s after typing stops. Play then uses that module if nothing changed.

Why not Monaco, VS Code's editor (measured 2027-01-01, headless Chrome): it's 2.2 MB compressed with only what we need, and on a simulated phone
(a CPU 4 times slower, 10 Mbit/s) typing works after 1.7 s, against 0.5 s. Its checker is TypeScript's. Given AssemblyScript's own type
definitions, it underlined 6 of 25 correct programs (`a.isAttack * 500`, `@operator`, `@inline`) and said nothing about 10 of 15
that don't compile (`const n: i32 = a.gain * 1.5`, closures, `try`).

CodeMirror adds `<style>` elements. If the page's policy ever gets a `style-src`, it needs `'unsafe-inline'` or a nonce (`EditorView.cspNonce`).

## The module

**Download .wasm** gives a module in [libaw-arena's format](https://github.com/collinjackson/libaw-arena/blob/main/docs/bot-abi.md),
the one that hosted bots use. It imports only `libaw.ask` and exports `memory`, `arena_alloc` and `arena_pick`. It also
exports `arena_error` and `arena_log`, which only this page reads.

`score(a)` is called once for each legal action. The highest score above 0 is played. When there's none, the turn ends.
Every decision starts with a fresh copy of the module, as in the Arena, so nothing is remembered in between.

## Fuel

A browser can't count instructions, so the referee rewrites the module before it runs (`workshop/referee/src/meter.rs`). It
adds a counter that goes up as wasmtime's does, and stops the bot at the Arena's 2 billion. The download is the module as
compiled, without the counter.

`tests/workshop-parity.test.mjs` plays the same games here and in the `arena` program, and compares every action, every
decision's fuel, the strikes and the final hash. The counting copies wasmtime 50.0.1's rules. When libaw-arena changes its
wasmtime, run this test again.

Known differences: a browser's stack for calls isn't the same size as wasmtime's, so very deep recursion can crash in one
and not in the other. Browsers may also give other bits for a NaN, which matters only to a bot that reads them.

## The games

The bots are deterministic, and luck rarely changes a result, so 20 games from one position would be the same game again. There are ten starts, each played from both seats: the map as it is, and nine with the same
extra units for both sides, mirrored (`gameSetup`). The same code always gets the same result.

Moving first is a big advantage on Skirmish and Airfield, so there the side that moves second has one more Infantry
(`workshop/maps/make.mjs` has the numbers). When twenty games would take more than about a minute, the button tests fewer
and says how many.

## Maps

Skirmish (libaw-arena's), and Airfield and Long Valley (`workshop/maps/make.mjs`), which only the lessons use, are CC0. The other maps are AWBW's:

- Five of AWBW's, by number in `web/workshop-foes.js`.
- Any other, by link or number. `GET /playtest/api/map?m=ID&full=1` gives the map, and the browser keeps it for a day. One that Battle Lab doesn't have yet has to be loaded once under Playtest, signed in.
- The draft in this browser's map editor.

`web/workshop-maps.js` turns one into a start: the first army in AWBW's order becomes Orange Star and the second Blue Moon, both with Andy, and
it must have two armies, 40 tiles a side and 1,000 in all at most, and an HQ, a Lab or units for each. The extra units go
to matching places when the map is symmetric, and near each HQ when it isn't. Pipe Seams can't be attacked, as in the arena
version the referee follows.

No AWBW map is in this repo. `tools/workshop_serve.py` reads them from `var/maps/ID.json` (AWBW's map_info, ignored by git), and from
a second folder in `WORKSHOP_MAPS`.

The referee also plays whole map playtests (`playtest.rs`, its `pt_` exports): [local-playtest.md](local-playtest.md).

## Adding a bot to Battle Lab

**Add it to Battle Lab**, in the lessons' row and after a won test, gives three steps: download the .wasm and bot.ts, put them in a GitHub repository with a license and a release, and fill in
the form at `/bots/new#webassembly`. The module passes the checks that hosted bots get ([hosted-bots-operator.md](hosted-bots-operator.md)).

## Messages

A crash in optimized code often can't name its line, because the function was merged into another one. The page then
compiles again without optimizing and plays the same game up to the crash. Safari's errors have no code offsets, so there a crash
may come without a line.

## Tests

    PLAYWRIGHT=/path/to/playwright-core node --test tests/workshop.test.mjs tests/workshop-lessons.test.mjs tests/workshop-maps.test.mjs tests/workshop-answer.test.mjs tests/workshop-kit.test.mjs tests/workshop-hostile.test.mjs   # the page, in headless Chrome
    node --test tests/workshop-names.test.mjs                                   # completion and help, without a browser
    PLAYWRIGHT=/path/to/playwright-core node --test tests/workshop-editor.test.mjs   # the editor, by typing
    ARENA=/path/to/libaw-arena node --test tests/workshop-parity.test.mjs       # against the arena (cargo build --release)

Without these variables, or without `vendor/workshop`, they're skipped.
