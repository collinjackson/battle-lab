# Sources

Other people's work Battle Lab reads or uses, with its license, checked before reading.

| What | Where | License | How we use it |
|---|---|---|---|
| Improved AWBW Music Player (DeveloperJose, _twiggy), v5.29.1 | https://greasyfork.org/en/scripts/518170-improved-awbw-music-player, source https://github.com/DeveloperJose/JS-AWBW-User-Scripts | MIT (Greasy Fork listing and `@license` header, checked 2026-11-26) | Its theme and sound-effect choices (which CO plays which theme, which unit makes which sound) inform `web/sound.js`, credited on the page. The audio files are not in this repo: like the script, the page loads them from the script author's server (josegperez.com/music/). The audio itself is game audio, not covered by the script's MIT license; if Battle Lab grows past a handful of viewers, confirm with the author (Collin, 2026-11-26). |
| AWBW Colorschemes & Themes (TheFineMelody), v1.1.2 | https://greasyfork.org/en/scripts/608154-awbw-colorschemes-themes | MIT (Greasy Fork listing and `@license` header, checked 2026-12-05) | The five army themes' and the Nord and Tokyo Night colors (`web/lab.css`, data-palette), mapped onto Battle Lab's tokens, and the Dim map idea (the script dims AWBW's map for dark themes; ours is a CSS filter). Credited in Settings; MIT notice below. |
| AWBW Battleground API | https://api.awbwbg.otw.gg/ | Public API (Brent) | Market feed, read in the browser. |
| libaw | https://github.com/collinjackson/libaw | MIT OR Apache-2.0 | Board, replay viewer, CO table (vendored at deploy). |
| Kenney's sound packs: Impact Sounds, Sci-Fi Sounds, Interface Sounds, Digital Audio | https://kenney.nl/assets?category=Audio | CC0 1.0 (each pack's License.txt, checked 2026-11-27) | The "CC0" choice of sound effects: trimmed and re-encoded copies in `web/sfx/cc0/` (its README lists each file's source). Two (`rotor`, `sub`) are made here with ffmpeg, also CC0. |
| CC0 music from OpenGameArt: Toy Soldiers (Zane Little), 5 Chiptunes (Action) Level 1 (Juhani Junkala), 8-bit Battle Loop (Wolfgang) | https://opengameart.org/content/toy-soldiers, /content/5-chiptunes-action, /content/8-bit-battle-loop | CC0 1.0 (each page's license field, checked 2026-11-27; Junkala's pack INFO.txt also says CC0) | The "CC0: March" and "CC0: Retro" soundtracks: re-encoded copies in `web/music/cc0/` (see its README). |
| Strudel (the "CC0: Endless" soundtrack was written in it) | https://strudel.cc | AGPL-3.0-or-later | Not used by the page or this repo. The tracks were rendered from Strudel patterns elsewhere, and only the MP3s are here; the program's license does not cover its output. The tracks are CC0 (`web/music/cc0/README.md`). |
| AWBW Power Animation (agm, Jargon on AWBW) and its sprites | https://github.com/agmccar/AWBW-Power-Animation, https://github.com/agmccar/AWBW-Power-Animation-Sprites | MIT for the script (checked 2026-12-22); the art and sounds are Nintendo's | libaw's viewer adapts the script's timings (libaw `web/js/powanim.js`, its MIT notice there). With Settings' Power animations: AWBW Power Animation (the default with AWBW's art), the viewer loads the sprites and `web/sound.js` the sounds from the sprite repository at view time; none are in this repo or the deploy. Credited in Settings. |
| AWBW Replay Player (DeamonHunter) | https://github.com/DeamonHunter/AWBW-Replay-Player | MIT (GitHub license field, checked 2026-11-30) | README and release notes read for ideas on what replay casters want. No code or assets used. |
| GitHub's mark, the Invertocat (`web/github-mark-black.svg`, `web/github-mark-white.svg`) | https://brand.github.com/foundations/logo (`GitHub_Logos.zip`, downloaded 2027-01-01) | A trademark of GitHub, Inc., not covered by this repo's licenses | GitHub's files unmodified (renamed only), shown beside a bot's name as the link to its repository on GitHub. GitHub's rules: don't redraw or recolor it, don't put it in a badge or another logo, and don't use the Octocat |
| AssemblyScript 0.28.21 (The AssemblyScript Authors) | https://github.com/AssemblyScript/assemblyscript, from npm | Apache-2.0 (its package's LICENSE and NOTICE, checked 2027-01-01; the NOTICE lists parts from TypeScript, Apache-2.0, and musl, V8 and others under MIT and BSD licenses) | The compiler for bots written at `/bots/tutorial` and `/bots/write` ([workshop.md](workshop.md)), and its standard library, which is compiled into them. `tools/vendor_workshop.sh` downloads it and changes only its import paths; its LICENSE and NOTICE are served beside it |
| binaryen.js 131.0.0-nightly.20260721 | https://github.com/AssemblyScript/binaryen.js, from npm | Apache-2.0 (its package's LICENSE, checked 2027-01-01) | AssemblyScript's code generator, vendored the same way |
| long.js 5.3.2 | https://github.com/dcodeIO/long.js, from npm | Apache-2.0 (its package's LICENSE, checked 2027-01-01) | Used by AssemblyScript, vendored the same way |
| CodeMirror 6 (Marijn Haverbeke and others): `@codemirror/*`, `@lezer/*`, `@marijn/find-cluster-break`, crelt, style-mod, w3c-keyname; versions in `tools/vendor_workshop.sh` | https://codemirror.net, from npm | MIT (each package's LICENSE, checked 2027-01-01) | The code editor at `/bots/tutorial` and `/bots/write`. `tools/vendor_workshop.sh` downloads the packages, each checked against its hash, and bundles them unchanged; the licenses are served beside the file |
| esbuild-wasm 0.28.2 (Evan Wallace) | https://github.com/evanw/esbuild, from npm | MIT (its package's LICENSE.md, checked 2027-01-01) | Bundles CodeMirror when the page is built. Nothing of it is served |
| libaw-arena's example bots Random and Hinted, commit 5be02ed | https://github.com/collinjackson/libaw-arena | MIT OR Apache-2.0 | Opponents in the bot editor, built by `tools/vendor_workshop.sh`; their licenses are served beside them |
| libaw-arena's ABI (`arena-abi`) | https://github.com/collinjackson/libaw-arena | MIT OR Apache-2.0 | Playtests in the browser ([local-playtest.md](local-playtest.md)): the referee in `workshop/referee/` builds on it |
| Greedy's module, 1d86536 | https://github.com/hevol-awbw/awbw-sim-greedy | MIT | Plays in the visitor's browser. `tools/vendor_workshop.sh` downloads it; its license is served beside it |
| JakeMan's module, v1 | https://github.com/collinjackson/defendpeace-rs | MIT | The same |
| Commander Wars Normal (v1) and Counterpoint (v4), their modules | https://github.com/collinjackson/commanderwars-rs | LGPL-3.0 | The same. Each is a file of its own that only talks to the referee through the bot interface; the page links its source |

## MIT notice: AWBW Colorschemes & Themes

The palettes in `web/lab.css` marked as adapted from "AWBW Colorschemes & Themes" by TheFineMelody
are used under its MIT license:

> Copyright (c) TheFineMelody
>
> Permission is hereby granted, free of charge, to any person obtaining a copy of this software and
> associated documentation files (the "Software"), to deal in the Software without restriction,
> including without limitation the rights to use, copy, modify, merge, publish, distribute,
> sublicense, and/or sell copies of the Software, and to permit persons to whom the Software is
> furnished to do so, subject to the following conditions:
>
> The above copyright notice and this permission notice shall be included in all copies or
> substantial portions of the Software.
>
> THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT
> NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND
> NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES
> OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM, OUT OF OR IN
> CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.
