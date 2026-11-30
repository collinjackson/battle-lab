# Sources

Other people's work Battle Lab reads or uses, with its license, checked before reading.

| What | Where | License | How we use it |
|---|---|---|---|
| Improved AWBW Music Player (DeveloperJose, _twiggy), v5.29.1 | https://greasyfork.org/en/scripts/518170-improved-awbw-music-player, source https://github.com/DeveloperJose/JS-AWBW-User-Scripts | MIT (Greasy Fork listing and `@license` header, checked 2026-11-26) | Its theme and sound-effect choices (which CO plays which theme, which unit makes which sound) inform `web/sound.js`, credited on the page. The audio files are not in this repo: like the script, the page loads them from the script author's server (josegperez.com/music/). The audio itself is game audio, not covered by the script's MIT license; if Battle Lab grows past a handful of viewers, confirm with the author (Collin, 2026-11-26). |
| AWBW Battleground API | https://api.awbwbg.otw.gg/ | Public API (Brent) | Market feed, read in the browser. |
| libaw | https://github.com/collinjackson/libaw | MIT OR Apache-2.0 | Board, replay viewer, CO table (vendored at deploy). |
| Kenney's sound packs: Impact Sounds, Sci-Fi Sounds, Interface Sounds, Digital Audio | https://kenney.nl/assets?category=Audio | CC0 1.0 (each pack's License.txt, checked 2026-11-27) | The "CC0" choice of sound effects: trimmed and re-encoded copies in `web/sfx/cc0/` (its README lists each file's source). Two (`rotor`, `sub`) are made here with ffmpeg, also CC0. |
| CC0 music from OpenGameArt: Toy Soldiers (Zane Little), 5 Chiptunes (Action) Level 1 (Juhani Junkala), 8-bit Battle Loop (Wolfgang) | https://opengameart.org/content/toy-soldiers, /content/5-chiptunes-action, /content/8-bit-battle-loop | CC0 1.0 (each page's license field, checked 2026-11-27; Junkala's pack INFO.txt also says CC0) | The "CC0: March" and "CC0: Retro" soundtracks: re-encoded copies in `web/music/cc0/` (see its README). |
| AWBW Replay Player (DeamonHunter) | https://github.com/DeamonHunter/AWBW-Replay-Player | MIT (GitHub license field, checked 2026-11-30) | README and release notes read for ideas on what replay casters want. No code or assets used. |
