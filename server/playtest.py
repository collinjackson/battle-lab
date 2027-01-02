"""Map playtests (/maps/playtest): bots play a short mirrored set on an AWBW map, and the page shows a report.

Someone signed in with Twitch pastes an AWBW map link. The relay takes the map from its store
(playtest/maps/ID/V.json, AWBW's map_info by version V, a hash of it), fetching it again from AWBW
(politely, through the replay fetcher's pacer) when the copy is more than MAP_FRESH old: map makers
edit their maps between playtests. A playtest keeps the version it was asked on (its map's "v"). The
replay page's copy (awbw/maps/ID.json) is never replaced: old games were played on it. Then it checks the map with libaw
(`awbw-replay --map-check`): two armies (or more, in teams or free for all: TEAM_MAX_SIDE, TEAM_MAX_AREA,
MAX_ARMIES), each with an HQ, a Lab or units, at most MAX_SIDE tiles a side and MAX_AREA in all, and only terrain and units the engine knows. Then the playtest waits in a queue.

A playtest is GAMES games (2, 4, 6 or 8; 4 unless picked) of the same bot on both sides, the same CO for each seat (Andy
vs Andy unless picked), standard rules unless the requester picks High Funds (FUNDS: funds per property)
or fog, the same rules for both seats, the bots' seats swapped every other game (mirrored pairs). Games are played
off AWBW, by workers that ask this relay for work (bearer EXHIBITION_TOKEN, the Arena runner's
token; they hold no other key):

  POST /playtest/work/claim   {"worker": "offline"} or {"worker": "stream", "game": GID}, with "rules":
                              ["funds", "fog", "units"] from a worker that plays those options (a
                              playtest needing one the worker doesn't name is never handed to it; "teams":
                              maps of more than two armies, the offline worker's only), and
                              "bots": the in-house bots it plays (HOUSE_BOTS ids, and "outside" for a
                              worker that plays an outside seat through /playtest/work/act; none: "search")
        -> {"job": {"id", "n", "map": map_info, "name", "cos", "seed", "max_days", "swap",
           "featured", "funds", "fog", "banned", "lab_units", "lineup", "bot"}} or {"job": null}
        "teams" as well on a map of more than two armies: each player's side, "1", "2", ...
        The stream may add "arena": true (it also plays the Arena's scheduled sets, after any user's
        featured game: server/arena_schedule.py) and "avoid": [AWBW map ids it just played]; an Arena
        job carries "arena": true, "map_author" and the set's own "max_days". Or "idle": true: only
        the idle playtests (server/idle_playtests.py), when nothing else waits; such a job carries
        "idle": true, "no_train": true, "map_author", "map_credit" and "credits".
        lineup: bots A and B (A is player 1 unless swap; an in-house entry's "id" is the HOUSE_BOTS
        variant to play, its "label" the name shown); bot: that variant when one plays both seats. The lineup, claims, the act route and the report: docs/playtest-bots.md
  POST /playtest/work/act?id=ID&n=N      one decision of a game's outside seat, sent on to that bot
        funds: funds per property (starting funds stay 0; the first player gets day 1's income, as
        on AWBW); fog: fog of war (each bot sees only its own view; viewers and replays see all);
        banned: unit names nobody builds; lab_units: names buildable only while owning a Lab (default none)
  POST /playtest/work/result?id=ID&n=N   the game's libaw game storyboard (gzipped JSON body)
  POST /playtest/work/fail?id=ID&n=N     {"error": "..."}
  POST /playtest/work/progress?id=ID&n=N  the game so far (gzipped storyboard, meta.live): served as its
                                          replay (never cached) until the result replaces it
  POST /playtest/work/cancel?id=ID        the operator cancels a playtest (status "cancelled")
  POST /playtest/work/job?id=ID&n=N       the job of a game already claimed (as claim gave it), or
                                          {"job": null}: for a runner that plays a claimed game elsewhere
                                          (flakintelligence playtest_worker.py --task, in a container)

Where the offline games run (PLAYTEST_BACKEND): "vm" (the default), the bot VM's worker claims them
(worker "offline", PLAYTEST_PARALLEL at once); "cloudrun", this relay claims them itself (worker
"cloudrun", at most CLOUD_MAX in flight) and starts one execution of the Cloud Run Job CLOUDRUN_JOB per
playtest, a task per game, all at once (CloudRunner). Each task is a container that fetches its game
(POST /playtest/work/job) and reports like any worker. The VM worker's claims then get nothing; the
stream's game 0 is the Arena runner's either way. Back to the VM: PLAYTEST_BACKEND=vm (relay.sh).

Game 0 of each playtest is offered to the stream (the Arena runner asks between Arena games) for
FEATURE_WAIT s after the playtest starts; until then the offline worker plays the others, and after
it, game 0 too. Only the default bot (search) is featured: the stream plays nothing else.

In-house bots: the page offers FlakBot ("flakbot", the default), played by the variant FLAKBOT_VARIANT
names (PLAYTEST_FLAKBOT, default search); the operator (worker token) may also name the variants
themselves (HOUSE_BOTS: "search", "learned", "greedy") to compare them. Each plays only the options in
its "rules". The Cloud Run backend plays CLOUD_BOTS (PLAYTEST_CLOUD_BOTS, default search); with that
backend the VM worker still claims the in-house bots Cloud Run doesn't play. A claim not answered within CLAIM_TTL goes back in the queue (at most TRIES times).

Public, no sign-in:
  GET /playtest/api/p/ID.json        the playtest: status, queue place, each game, and the report
  GET /playtest/api/p/ID/game/N.json  game N's replay (a libaw game storyboard, gzipped)
  GET /playtest/api/recent           {"playtests": [...]}: the newest RECENT public ones (never unlisted or private)
Signed in (the session cookie, server/twitch_session.py):
  GET  /playtest/api/me             {"signin_ready", "user", "left_today", "waiting", "cap", "games",
                                     "game_minutes", "lanes"} (the page's expected duration)
  GET  /playtest/api/map?m=LINK     {"id", "name", "author", "lab"}: the map, fetched once (the form's Lab units)
                                    &rerun=ID adds "rerun": {"changed", "original": the same facts of the version
                                    that playtest had, or null when it isn't kept} if the map was edited since
  GET  /playtest/api/mine           {"playtests": [...]}: all of the user's, any visibility, newest first
  POST /playtest/api/new            {"map": link or id, "cos": [co, co], "games": 2|4|6|8, "feature": bool,
                                     "funds": 1000|2000|3000|5000|9000, "fog": bool, "banned": [unit],
                                     "lab_units": [unit] (used only on a map with a Lab),
                                     "visibility": "public"|"unlisted"|"private",
                                     "seeds": [luck, bot] (game n: + n) or [[luck, bot], ...] a game} -> {"id"}
                                    {"rerun": ID, "visibility"?, "map_version"?}: the finished playtest ID again (map, rules,
                                    lineup, each game's seeds), so its games replay move for move.
                                    "map_version": "original" (default: the map as that playtest had it, when
                                    it's still kept) or "latest" (as it is on AWBW now). A full body may name
                                    the playtest it repeats as "rerun_of": ID, with the same choice.
                                    Seeds: luck rolls the damage, bot picks among near-equal moves; a
                                    game's pair is in its public slot ("seeds") from the start, or only once
                                    it's done when a seat's bot is run by its author (self_run); never
                                    in Arena sets. Bots never see the luck seed; an outside bot's act
                                    "game" ends in "~" + a one-way hash of the bot seed (game_key).
                                    public (the default): may be featured on the stream, and listed;
                                    unlisted: never featured (feature state "off") or listed, open to
                                    anyone with the link; private: never featured or listed, and the
                                    playtest and its replays answer 404 to anyone but the requester
                                    (their Twitch session) and the operator (the worker token).
                                    The old "feature": false still means unlisted.
  POST /playtest/api/p/ID/cancel    its requester (or the worker token) stops a queued or running playtest: {"ok", "message"
                                    when there was nothing to stop}. GET p/ID.json says "can_cancel": true to the requester.
Playtest records and replays live only in the relay's private store (never a public bucket path):
these routes are the only way to them.

Outside bots, credits and the monthly compute cap: server/playtest_bots.py (docs/playtest-bots.md).
"bot": NAME in POST /playtest/api/new (a name that isn't a HOUSE_BOTS id) names a registered hosted bot for both seats (never featured on
the stream; played by the relay's HostedRunner, worker "hosted"); "games" may be 10 to 100 (even) for
a user with the credits (1 a game above 8). Big runs start games only while the month's compute
estimate is under its cap, and after every smaller playtest waiting. The report's "seats": each
seat's win rate with a 95% (Wilson) interval, and whether the sample separates the seats.

Limits: DAILY per Twitch account a UTC day (a set of more than 4 games counts as 2: cost()), IP_DAILY per address (a backstop), and at most
QUEUE_CAP playtests waiting to start. A cancelled playtest counts only for the games that were started (_uncount). Records: playtest/p/ID.json, replays playtest/g/ID-N.json.gz,
day counts playtest/limits/DAY.json. Only the requester's Twitch id and login are kept.

Strikes (a bot's reply refused: illegal, late or an error) are private; a replay's turn and the slot's
"cuts" say only which turns ended early and why, in plain words (turn_notes.py). Each is a line of playtest/strikes/ID.jsonl (strike_row), read only through
GET /playtest/admin/strikes?id=ID (the worker token). docs/playtest-bots.md has the format.
"""
import asyncio, collections, gzip, hashlib, hmac, json, math, os, re, secrets, subprocess, tempfile, time
from datetime import datetime, timezone
from pathlib import Path

from aiohttp import web

import co_pick, house_bots as HB, pictures, turn_notes, twitch_session, version_notes

GAMES = (2, 4, 6, 8)
# The page's expected duration: the worker's lanes (flakbot-playtest PLAYTEST_PARALLEL) play a set's games
# side by side, each about GAME_MINUTES (VM, 6 s a search: 9.5 to 21 min, 2026-12-20).
# PLAYTEST_LANES / PLAYTEST_GAME_MINUTES override them (a backend that plays every game at once: lanes 8).
LANES = int(os.environ.get("PLAYTEST_LANES", "2"))
GAME_MINUTES = int(os.environ.get("PLAYTEST_GAME_MINUTES", "15"))
FUNDS = (1000, 1500, 2000)   # standard, medium, high funds per property (old records may hold others)
# AWBW's units in its order (libaw data/units.json names). Bans and Lab units are game settings, as in
# AWBW's game creation. Default bans: Stealth and Black Bomb (libaw State::banned's default). Lab units
# (buildable only while owning a Lab): none unless picked, as AWBW's games and leagues default (libaw
# State::lab_units), and only on a map with a Lab.
UNITS = ("Infantry", "Mech", "Md.Tank", "Tank", "Recon", "APC", "Artillery", "Rocket", "Anti-Air", "Missile",
         "Fighter", "Bomber", "B-Copter", "T-Copter", "Battleship", "Cruiser", "Lander", "Sub", "Black Boat",
         "Carrier", "Stealth", "Neotank", "Piperunner", "Black Bomb", "Mega Tank")
DEFAULT_BANS = ["Stealth", "Black Bomb"]
DEFAULT_LAB = []   # funds per property: AWBW's standard 1000, and High Funds
DAILY = 10
IP_DAILY = 20
QUEUE_CAP = 12
# Bots that connect over the bot API run on their owners' computers: games of theirs the VM's worker plays
# at once (it has two lanes), sets of theirs waiting in the queue, and how long games wait for one offline.
SESSION_LANES, SESSION_QUEUE, SESSION_WAIT_S = 1, 12, 3600
MAX_SIDE = 40
MAX_AREA = 1000
MAX_DAYS = 30
RECENT = 20
# A user waits for game 0 only this long: the stream takes it if it is between games just then. It was 20 min, and
# with one long game on the stream (2026-12-25) a finished-looking set sat with its first game "Waiting".
FEATURE_WAIT = 2 * 60
# Playtests of more than two armies (in teams or free for all; record "teams", each player's side): the VM worker's, on bigger maps than 1v1, never on the stream.
MAX_ARMIES = int(os.environ.get("PLAYTEST_MAX_ARMIES", "12"))
TEAM_MAX_SIDE = int(os.environ.get("PLAYTEST_TEAM_MAX_SIDE", "50"))
TEAM_MAX_AREA = int(os.environ.get("PLAYTEST_TEAM_MAX_AREA", "2500"))
# The VM worker plays LONG_LANES long games at a time (LONG_MINUTES or more by long_game's guess), whoever's they are, so
# quick ones always have a lane; long sets take turns, a game each, after any quick set waiting.
LONG_LANES, LONG_MINUTES = 1, 8
SET_MINUTES = int(os.environ.get("PLAYTEST_SET_MINUTES", "240"))   # a set on more than two armies takes at most this long, by team_minutes
CLAIM_TTL = {"offline": 200 * 60, "cloudrun": 200 * 60, "stream": 3 * 3600, "hosted": 200 * 60}   # offline: past the worker's 180-min game timeout
# A worker's game with an outside bot asks the relay for that bot's every move, so one that has asked for and reported
# nothing this long is dead (its worker crashed): it goes back in the queue, and the bot has its place back.
# (Two days of games, 2026-12-30: under a minute between two signs of life, and up to 6 from the last move to the result.)
OUTSIDE_TTL = 20 * 60
# Longer on the stream, whose last turns are still being shown after the last move, and on more than two armies: a big
# one reports only every 10 minutes, and nobody asks an outside bot that is out of the game.
OUTSIDE_SLOW_TTL = 60 * 60
# A handover between two relays (server/lease.py): the new one takes nothing until the old one has stopped and it has read
# the records again. A request waits HOLD_S for that, then gets 503 (the workers ask again). A result is never refused:
# it is kept in INBOX first, and taken in by whichever relay leads.
HOLD_S = 45
INBOX = "playtest/inbox/"
HANDOVER = "the relay is being replaced: ask again"
SHUT = "this relay has been replaced"
# Oldest set first, whoever plays it: a free place of an outside bot is kept for the oldest set waiting for it while that
# set's own player is there, but at most this long at a time (its player may be busy with a long game).
KEEP_S = 15 * 60
TRIES = 3
BACKEND = os.environ.get("PLAYTEST_BACKEND", "vm")
CLOUDRUN_JOB = os.environ.get("PLAYTEST_CLOUDRUN_JOB", "projects/awbw-eval-1162/locations/us-central1/jobs/playtest-game")
CLOUD_MAX = int(os.environ.get("PLAYTEST_CLOUD_MAX", "8"))   # Cloud Run games in flight at once
CLOUD_TIMEOUT_S = 195 * 60   # a task's limit: the worker's 180-min game, start-up and upload; under CLAIM_TTL
# Games with an outside or an open bot on Cloud Run (PLAYTEST_CLOUD_OUTSIDE=1; the open ones also have to be in PLAYTEST_CLOUD_BOTS)
# have their own monthly limit: CLOUD_EXTRA_USD, at CLOUD_USD_S for a second of a task (2 vCPU and 1 GiB, us-central1's list
# price). A game starts only if it and all those being played could last CLOUD_EXTRA_S within it; past it the bot VM's worker plays them.
CLOUD_OUTSIDE = os.environ.get("PLAYTEST_CLOUD_OUTSIDE", "0") == "1"
CLOUD_EXTRA_USD, CLOUD_USD_S = float(os.environ.get("PLAYTEST_CLOUD_EXTRA_USD", "10")), float(os.environ.get("PLAYTEST_CLOUD_USD_S", "0.000038"))
LADDER_USD = float(os.environ.get("LADDER_USD", "5"))      # the ladder's part of it, so that the rest is there for playtests
HOME_USD = float(os.environ.get("PLAYTEST_HOME_USD", "5"))  # ... and the part of it for playtests with a home bot (HOME_BOTS), which nothing but Cloud Run plays
CLOUD_EXTRA_S = 90 * 60
CLOUD_START_S = 20          # a container's start and end, around the time its game is claimed
LIVE_SAVE_S = 10            # a playtest's record is written for its games' days at most this often
CLOUD_REST_S = 10 * 60      # after Cloud Run couldn't start a game, the VM's worker has them all for this long
ALL_RULES = ("funds", "fog", "units", "teams")   # teams: a map of more than two armies, in two teams or more
FFA = "ffa"   # and free for all: a bot's rule only (the worker's "teams" covers both)
# The public in-house bot is FlakBot ("flakbot"), our best bot: FLAKBOT_VARIANT (PLAYTEST_FLAKBOT,
# default search) says which variant plays it, so switching it is a config change. Records keep the
# variant that played ({"house": "flakbot", "variant": ID}). The variants themselves (HOUSE_BOTS) are
# for the operator only (the worker token), to compare our own bots; the page never offers them.
# label: the name shown for a variant picked by the operator; rules: the options it plays (the Learned AI refuses
# fog; Greedy and the Learned AI would see the whole board in fog, and the Learned AI plans with
# AWBW's default units, so custom bans or Lab units would cut its turns short); minutes and lanes: a
# game's usual length and how many play at once where it runs (search: the backend's LANES and
# GAME_MINUTES; the others on the bot VM's worker, 2 at once).
FLAKBOT = "flakbot"
DEFAULT_BOT = FLAKBOT
# ghosts False: not on a map with ghost units (below): the ported bots bring libaw's engine from before it knew
# them, count builds there as legal, and so name the wrong action. True again once they are rebuilt.
# team_minutes: a game of four players on 400 tiles, on the bot VM (the form scales it by armies and tiles);
# vm_minutes: a 1v1 game there. Both measured 2026-12-24 beside the Arena.
HOUSE_BOTS = {
    "search": {"team_minutes": 8, "vm_minutes": 24, "label": "Search AI", "rules": (*ALL_RULES, FFA), "minutes": None, "lanes": None,
               "note": "Plans each whole turn with a search over move sequences."},
    "learned": {"label": "Learned AI", "rules": ("funds", "teams", FFA), "team_minutes": 28, "vm_minutes": 10, "minutes": int(os.environ.get("PLAYTEST_LEARNED_MINUTES", "40")), "lanes": 2,
                "note": "A neural network trained on bot self-play and human games, with a short search each turn. No fog or unit changes."},
    # The open bots (libaw-arena's bots.json, named as there but "greedy"; the worker checks each module's
    # pinned sha256): anyone may pick them, while the bot VM's worker says it plays them (Playtests.plays).
    "greedy": {"team_minutes": 1, "label": "Greedy", "rules": (*ALL_RULES, FFA), "minutes": int(os.environ.get("PLAYTEST_GREEDY_MINUTES", "5")), "lanes": 2,
               "open": True, "author": "hevol-awbw", "link": "https://github.com/hevol-awbw/awbw-sim-greedy", "license": "MIT", "version": "v2-teams",
               "note": "Plays the best-scoring action one step ahead."},
    "jakeman": {"ghosts": False, "team_minutes": 2, "label": "JakeMan", "rules": (*ALL_RULES, FFA), "minutes": 1, "lanes": 2,
                "open": True, "author": "ThislsAUsername (DefendPeace), ported by collinjackson", "link": "https://github.com/collinjackson/defendpeace-rs",
                "license": "MIT", "version": "v1", "note": "Heuristics, no search. Never builds indirects, transports or ships."},
    "commanderwars-normal": {"ghosts": False, "team_minutes": 2, "label": "Commander Wars Normal", "rules": (*ALL_RULES, FFA), "minutes": 1, "lanes": 2,
                             "open": True, "author": "Robosturm (Commander Wars), ported by collinjackson", "link": "https://github.com/collinjackson/commanderwars-rs",
                             "license": "LGPL-3.0", "version": "v1", "note": "Commander Wars' Normal AI with its standard production."},
    "commanderwars-counterpoint": {"ghosts": False, "team_minutes": 3, "label": "Counterpoint", "rules": (*ALL_RULES, FFA), "minutes": 1, "lanes": 2,
                                   "open": True, "author": "Robosturm and TheMasterCreed (Commander Wars), ported by collinjackson",
                                   "link": "https://github.com/collinjackson/commanderwars-rs", "license": "LGPL-3.0", "version": "v4",
                                   "note": "Commander Wars' Normal AI with TheMasterCreed's production planner."},
    # Home bots: ours, private, and only in the image of the Cloud Run job. Anyone who may ask for a playtest may pick one, once the operator has turned it on
    # (POST /playtest/admin/home-bots). max_games: of a set.
    "tinker": {"home": True, "author": "claudepicks", "ghosts": False, "label": "Tinker", "rules": ("funds",), "minutes": 1, "lanes": 8, "max_games": 8, "version": "First version",
               "picture": {"kind": "co", "name": "Andy"}, "note": "Plays by weighted formulas and search, with no neural network."},
    # Twitch chat (server/chat_plays.py): no bot, and nobody can pick it. Only chat_plays.py makes and plays its games.
    "chat": {"label": "Chat", "rules": (), "minutes": 1, "lanes": 1, "note": "Twitch chat votes on every action."},
}
CHAT = "chat"
HOME_BOTS = tuple(b for b, h in HOUSE_BOTS.items() if h.get("home"))
OPEN_BOTS = tuple(b for b, h in HOUSE_BOTS.items() if h.get("open"))
WORKER_FRESH = 15 * 60   # the VM worker's bots are on offer this long after it last asked for a game or sent one's progress
FAULT_KINDS = {"illegal": "made an illegal move", "timeout": "ran out of compute", "crash": "crashed"}
OUTSIDE = "outside"   # in a claim's "bots": the worker plays an outside seat through POST /playtest/work/act
OUTSIDE2 = "outside2"   # ... and two of them in one game (it names the seat in the act route's "seat")
FLAKBOT_VARIANT = os.environ.get("PLAYTEST_FLAKBOT", "search")
if FLAKBOT_VARIANT not in HOUSE_BOTS:
    FLAKBOT_VARIANT = "search"
FLAKBOT_LABEL = "FlakBot"   # also of records from before there were two, which name none
# The two FlakBots anyone may pick: id -> name, the variant that plays it now, one line. The names stay as the
# bots improve; the build that played a game is in its slot ("builds", private), its date on the report. version: as people are told it, until the league tells its own.
FLAKBOT13 = "flakbot-13"
FLAKBOTS = {FLAKBOT: {"name": FLAKBOT_LABEL, "variant": FLAKBOT_VARIANT, "version": "53.1", "note": "Plans each whole turn with a search over move sequences."},
            FLAKBOT13: {"name": "FlakBot 13", "variant": "learned", "note": "Learned by playing itself and studying human games."}}
# What the first was called until January 2027. Records and replays kept from then say it, and are shown with its name now; none is written again.
FLAKBOT_WAS = "FlakBot 53"
FLAKBOT_AUTHOR = "flakintelligence"   # who both are by wherever a bot's author is shown: a Twitch name, as every author's. Shown only: who may do what never asks it
OUR_AUTHORS = (FLAKBOT_AUTHOR, *sorted({HOUSE_BOTS[b]["author"] for b in HOME_BOTS}))      # every such name of ours: a name that looks like one is refused, each itself is its own account's
# The two tables above are what the code says. What the operator's records change (server/house_bots.py) is in these same names once the relay has read them (use_records()).
CODE_BOTS, FORMER = (HOUSE_BOTS, FLAKBOTS), {FLAKBOT_WAS: FLAKBOT}     # FORMER: a name that one of ours had -> its id

# What a recap's or a board's "engine" says, in lower case, of who it was (web/recap-text.js has the same for a page that can't ask)
ENGINES = {"search ai": FLAKBOT, "search": FLAKBOT, "learned ai": FLAKBOT13, "learned": FLAKBOT13, "greedy ai": "greedy", "greedy": "greedy"}


def use_records(records):
    """Every table of our bots, anew: whoever holds an old one keeps a whole one."""
    global HOUSE_BOTS, FLAKBOTS, HOME_BOTS, OPEN_BOTS, OUR_AUTHORS, FORMER
    HOUSE_BOTS, FLAKBOTS = records.bots()
    HOME_BOTS, OPEN_BOTS = (tuple(b for b, h in HOUSE_BOTS.items() if h.get(k)) for k in ("home", "open"))
    OUR_AUTHORS = tuple(dict.fromkeys((FLAKBOT_AUTHOR, *(f["author"] for f in FLAKBOTS.values() if "author" in f), *sorted({HOUSE_BOTS[b]["author"] for b in HOME_BOTS}))))
    FORMER = records.former()


FLAKBOT_AWBW = "FlakBot"   # its AWBW username: reports link its profile
CLOUD_BOTS = tuple(b for b in re.split(r"[,+]", os.environ.get("PLAYTEST_CLOUD_BOTS", "search")) if b in HOUSE_BOTS)   # "+": gcloud splits its settings at commas
# The bots it plays besides in the matchmaker's own games (rec["ladder"]) only, as the build that the league rates: playtests people ask for stay with the VM's.
CLOUD_RATED = tuple(b for b in re.split(r"[,+]", os.environ.get("PLAYTEST_CLOUD_RATED", "")) if b in HOUSE_BOTS and b not in CLOUD_BOTS)
MAP_FAIL_FOR = 3600
NO_PLACE_FREE, HOLD_S = 5, 60
# Games between the open bots in the visitor's own browser (docs/local-playtest.md): 1 offers them, without an account on the maps we have.
LOCAL = os.environ.get("PLAYTEST_LOCAL") == "1"
MAP_FRESH = 600     # seconds a fetched map_info is reused before a new playtest fetches it again
CAVEAT = "Bots don't play like humans: treat this as a first look at balance, not a verdict."
MATCHUP_CAVEAT = "These wins compare the two bots, not the map's sides. To check balance, playtest one bot against itself."
INCOME = {"HQ", "City", "Base", "Airport", "Port"}
VISIBILITY = ("public", "unlisted", "private")
ID = re.compile(r"^[0-9a-f]{10}$")
STRIKE_STATES = 10   # strikes a game whose turn file is kept in the log; the rest refer to the stored game
STRIKE_KINDS = ("illegal", "late", "error")
STRIKE_DID = ("waited", "ignored", "ended")   # what the referee did about it (libaw's MATCH_ILLEGAL_WAITS)


def strike_kind(why):
    """A failed call's kind from the relay's reason (playtest_bots: "no answer in time" is late)."""
    return "late" if why == "no answer in time" else "error"


def strike_row(pid, n, bot, kind, message, seat=None, day=None, turn=None, step=None, action=None, legal=None, state=None, at=None,
               did=None, story_step=None):
    """One strike as playtest/strikes/ID.jsonl keeps it (docs/playtest-bots.md)."""
    return {"at": int(at or time.time()), "playtest": pid, "game": n, "day": day, "seat": seat, "bot": bot,
            "kind": kind if kind in STRIKE_KINDS else "error", "message": str(message or "")[:500], "action": action, "legal": legal,
            "ref": {"game": f"playtest/g/{pid}-{n}.json.gz", "turn": turn, "step": step},
            **({"did": did} if did in STRIKE_DID else {}), **({"story_step": story_step} if type(story_step) is int and story_step >= 0 else {}),
            **({"state": state} if state is not None else {})}


def no_train_of(rec):
    """Whether a set's games never go in training data: an idle playtest's, and every set with a bot whose
    author shared it on that promise (playtest_bots.NO_TRAIN), whoever it plays."""
    import playtest_bots
    return bool(rec.get("no_train")) or any(playtest_bots.NO_TRAIN.search(x) for x in outside_of(rec))


def no_train_doc(rec, data):
    """A game storyboard (gzipped) as kept: a no_train record's says so in its meta (meta.no_train, and
    meta.playtest_label), so a copy found anywhere is known never to go in training data."""
    if not no_train_of(rec):
        return data
    try:
        doc = json.loads(gzip.decompress(data))
    except (OSError, ValueError, EOFError):
        return data
    if isinstance(doc, dict):
        doc["meta"] = {**(doc.get("meta") or {}), "no_train": True, "playtest_label": IDLE_LABEL}
    return gzip.compress(json.dumps(doc, separators=(",", ":")).encode(), 6)


def without_strikes(data):
    """A gzipped game storyboard with no strike count in its meta (the stored game is public)."""
    try:
        doc = json.loads(gzip.decompress(data))
    except (OSError, ValueError, EOFError):
        return data
    meta = doc.get("meta") if isinstance(doc, dict) else None
    if not isinstance(meta, dict) or "strikes" not in meta:
        return data
    meta.pop("strikes")
    return gzip.compress(json.dumps(doc, separators=(",", ":")).encode(), 6)
MAP_ID = re.compile(r"(?:maps_id=|^)(\d{1,7})(?:\D|$)")


def today(now=None):
    return datetime.fromtimestamp(now if now is not None else time.time(), timezone.utc).strftime("%Y-%m-%d")


def cost(games):
    """What a playtest counts toward the daily limit: a set of more than 4 games counts as 2."""
    return 2 if games > 4 else 1


BIG_GAMES = tuple(range(10, 101, 2))   # with credits (server/playtest_bots.py)
FREE_GAMES = 8


def budget_open_now(pt):
    return pt.budget.open() if pt.budget else True


def big_run(rec):
    """Whether a set is past its free games (its bot's own "free_games", else FREE_GAMES): such runs
    wait behind smaller ones, and for the month's compute."""
    return rec.get("games", 0) > (rec.get("pricing") or {}).get("free_games", FREE_GAMES)


def wilson(k, n, z=1.96):
    """The 95% Wilson score interval of k successes in n, as (low, high)."""
    if not n:
        return (0.0, 1.0)
    p = k / n
    d = 1 + z * z / n
    mid = (p + z * z / (2 * n)) / d
    half = z * ((p * (1 - p) / n + z * z / (4 * n * n)) ** 0.5) / d
    return (round(max(0.0, mid - half), 3), round(min(1.0, mid + half), 3))


def seats_of(wins, n):
    """Each side's win rate over the games, with a 95% interval, and whether the sample separates the
    sides: with two, the first side's share of the decided games has an interval that leaves out 50%;
    with more, the leader has won more than an even split explains."""
    keys = [k for k in wins if k != "draw"]
    out = {}
    for k in keys:
        lo, hi = wilson(wins[k], n)
        out[k] = {"wins": wins[k], "rate": round(wins[k] / n, 3) if n else 0.0, "lo": lo, "hi": hi}
    decided = sum(wins[k] for k in keys)
    if len(keys) > 2:
        # The chance that some side of an even game wins at least as many as the leader did (each side's
        # binomial tail, times the sides), under 5%.
        top, p = max(wins[k] for k in keys), 1 / len(keys)
        tail = sum(math.comb(decided, i) * p**i * (1 - p) ** (decided - i) for i in range(top, decided + 1))
        return {**out, "draws": wins["draw"], "decided": decided, "separates": bool(decided) and tail * len(keys) < 0.05}
    lo, hi = wilson(wins["1"], decided)
    return {**out, "draws": wins["draw"], "decided": decided, "first_share": [lo, hi],
            "separates": bool(decided) and (lo > 0.5 or hi < 0.5)}


def map_id_of(text):
    """The AWBW map id in a link (…prevmaps.php?maps_id=N, …design.php?maps_id=N) or a bare number."""
    m = MAP_ID.search(str(text or "").strip())
    return int(m.group(1)) if m else None


def policy(check, teams=False):
    """Why the map can't be playtested (a sentence), or None. check: `awbw-replay --map-check`'s answer.
    teams: more than two armies are fine (a user's playtest; the Arena's and the idle sets are 1v1)."""
    if not check or check.get("errors"):
        return "The engine can't play this map yet: " + "; ".join((check or {}).get("errors") or ["it couldn't be read"]) + "."
    w, h = check.get("width", 0), check.get("height", 0)
    armies = check.get("armies") or []
    if len(armies) < 2 or (len(armies) > 2 and not teams):
        return f"This map has {len(armies)} player{'' if len(armies) == 1 else 's'}; playtests take 2-player maps{' and up' if teams else ' only for now'}."
    if len(armies) > MAX_ARMIES:
        return f"This map has {len(armies)} players; team playtests take up to {MAX_ARMIES}."
    side, area = (TEAM_MAX_SIDE, TEAM_MAX_AREA) if len(armies) > 2 else (MAX_SIDE, MAX_AREA)
    if max(w, h) > side or w * h > area:
        return f"This map is {w}x{h}; {'team ' if len(armies) > 2 else ''}playtests take up to {side} a side and {area:,} tiles."
    for a in armies:
        if not a.get("hq") and not a.get("labs") and not a.get("units"):
            return f"{a.get('country') or a.get('code')} has no HQ, no Lab and no units."
    return None


# ---------- the report ----------

def terrain_kinds(terrain):
    """terrain.json -> {id: building kind} for properties."""
    return {int(k): v.get("building") for k, v in terrain.items() if v.get("building")}


STATS_V = 3   # game_stats' version: 2 added army value to the series and a specific end reason; 3: resignations and the day limit named


def army_value(units, costs, pid):
    """A player's army value: each unit's cost times its displayed HP over 10 (as AWBW's and the
    replay page's), carried units included."""
    v = 0
    for u in (units.values() if isinstance(units, dict) else units or []):
        if isinstance(u, dict) and str(u.get("owner")) == pid:
            hp = (u.get("hp") or {}).get("hi", 100) if isinstance(u.get("hp"), dict) else (u.get("hp") or 100)
            v += (costs.get(u.get("kind")) or 0) * -(-int(hp) // 10) // 10
    return v


def end_reason(last, winners, kinds):
    """Why the game ended, short, from the engine's game-over info and the last turn: the action
    that ended it (libaw's storyboard ends on it) and the board it was taken on. The worker ends a
    decided game early by resigning for the losing bots, and a game at the day limit goes to the most
    properties: its messages say which. Any other win not by capture is a rout."""
    msg = str((last.get("over") or {}).get("message") or "")
    if not winners:
        return "day limit"
    if msg.startswith("Day limit"):
        return msg
    if re.search(r"\bresigns?$", msg):
        return "resignation"
    steps = [x for x in last.get("steps") or [] if isinstance(x, dict)]
    end = steps[-1] if steps else {}
    if end.get("type") == "capture" and end.get("done") and isinstance(end.get("at"), list):
        at = tuple(end["at"][:2])
        tid = next((b[2].get("terrain") for b in last["start"].get("buildings") or []
                    if len(b) >= 3 and isinstance(b[2], dict) and (b[0], b[1]) == at), None)
        kind = kinds.get(tid)
        if kind == "HQ":
            return "HQ captured"
        if kind == "Lab":
            return "last Lab captured"
        if kind == "Megabase":
            return "Megabase captured"
        if last["start"].get("capture_limit"):
            return "property count reached"
    return "all units destroyed"


def game_stats(doc, kinds, costs=None, teams=None):
    """What one finished game's storyboard says: winner (a player id, or None), day, reason, each
    player's properties, income and army value at the start of each day, and each tile's captures.
    teams (each player's side, in turn order): the winner and the series are the sides', and "players"
    has each player's own series, with "out" {player: the day it was gone} and, for more than two sides,
    "order": the sides from first to last (the winner, then those still there by properties, then the
    others, the last one gone first)."""
    side = {str(i + 1): t for i, t in enumerate(teams or [])}
    turns = [t for t in doc.get("turns") or [] if isinstance(t, dict) and isinstance(t.get("start"), dict)]
    if not turns:
        return None
    last = turns[-1]
    over = last.get("over") or {}
    winners = [str(w) for w in over.get("winners") or []]
    if teams:
        winners = sorted({side.get(w) for w in winners} - {None})
    own, out = {}, {}   # with teams: day -> {pid: [...]}, and the day each player was gone
    series = {}   # day -> {pid: [props, income, army value]}
    caps, prev = {}, None
    for t in turns:
        s = t["start"]
        fpp = s.get("funds_per_property") or 1000
        owners = {}
        for b in s.get("buildings") or []:
            if len(b) >= 3 and isinstance(b[2], dict):
                owners[(b[0], b[1])] = (b[2].get("owner"), b[2].get("terrain"))
        if prev is not None:
            for xy, (o, tid) in owners.items():
                if o is not None and prev.get(xy, (None,))[0] != o and kinds.get(tid) not in (None, "PipeSeam", "Missile"):
                    caps[xy] = caps.get(xy, 0) + 1
        prev = owners
        day = s.get("day")
        if day is not None and day not in series:
            row = {}
            for p in s.get("players") or []:
                pid = str(p.get("id"))
                props = sum(1 for o, tid in owners.values() if str(o) == pid and kinds.get(tid) in INCOME)
                allp = sum(1 for o, tid in owners.values() if str(o) == pid and kinds.get(tid) not in (None, "PipeSeam", "Missile"))
                row[pid] = [allp, props * fpp, army_value(s.get("units"), costs or {}, pid)]
            if teams:
                own[day] = row
                series[day] = {t: [sum(v[k] for p, v in row.items() if side.get(p) == t) for k in range(3)] for t in dict.fromkeys(teams)}
            else:
                series[day] = row
        for p in (s.get("players") or []) if teams else ():
            if p.get("eliminated"):
                out.setdefault(str(p.get("id")), day)
    order = finish_order(teams, own, out, winners) if teams and len(set(teams)) > 2 else None
    meta = doc.get("meta") or {}
    return {"winner": winners[0] if len(winners) == 1 else None, "day": last.get("day") or last["start"].get("day"),
            **({"strikes": int(meta["strikes"])} if isinstance(meta.get("strikes"), int) else {}),
            "reason": end_reason(last, winners, kinds) if over else None, "v": STATS_V,
            "series": {str(d): r for d, r in sorted(series.items())},
            **({"players": {str(d): r for d, r in sorted(own.items())}, "out": out, **({"order": order} if order else {})} if teams else {}),
            "captures": [[x, y, n, owners_tid(prev, (x, y))] for (x, y), n in sorted(caps.items())]}


def finish_order(teams, own, out, winners):
    """The sides from first to last. own: day -> {player: [properties, ...]}; out: {player: day gone}, in
    the order they went."""
    left = own[max(own)] if own else {}
    gone = list(out)
    def key(t):
        ps = [str(i + 1) for i, x in enumerate(teams) if x == t]
        there = [p for p in ps if p not in out]
        return (winners != [t], not there, -sum((left.get(p) or [0])[0] for p in there), -max((gone.index(p) for p in ps if p in out), default=0))
    return sorted(dict.fromkeys(teams), key=key)


def rules_of(rec):
    """A playtest's rules (a record from before the options: standard funds, no fog)."""
    r = rec.get("rules") or {}
    return {"funds": r.get("funds", 1000), "fog": bool(r.get("fog", False)),
            "banned": list(r.get("banned", DEFAULT_BANS)), "lab_units": list(r.get("lab_units") or [])}


def unit_list(v):
    """A list of unit names in AWBW's order, or None when it isn't one."""
    if not isinstance(v, list) or not all(isinstance(x, str) and x in UNITS for x in v):
        return None
    return [u for u in UNITS if u in v]


def has_lab(m, kinds):
    return any(kinds.get(t) == "Lab" for col in (m or {}).get("Terrain Map") or [] for t in col)


def needs(rec):
    """The options a worker must support to play this playtest."""
    r = rules_of(rec)
    units = r["banned"] != DEFAULT_BANS or bool(r["lab_units"])
    return {k for k, on in (("funds", r["funds"] != 1000), ("fog", r["fog"]), ("units", units), ("teams", bool(rec.get("teams")))) if on}


SEED_MAX = 2**31


def slot_seeds(s):
    """(luck seed, bot seed) of a slot. The luck seed rolls the damage; the bot seed picks among a bot's
    near-equal moves. A slot from before the split used one seed for both."""
    return s["seed"], s.get("bot_seed", s["seed"])


def bot_tag(bot_seed):
    """A one-way, domain-separated hash of a bot seed: what an outside bot gets for its own variety
    (inside the game key), never the seed itself, and never anything of the luck seed."""
    return hashlib.sha256(f"battle-lab playtest bot seed v1\x00{int(bot_seed)}".encode()).hexdigest()[:16]


def game_key(pid, n, s):
    """act v1's "game" for a playtest game: unique to the game, and ending in "~" + bot_tag, so a bot can
    seed its variety from the part after "~" and replay the same game from the same seeds."""
    return f"playtest-{pid}-{n}~{bot_tag(slot_seeds(s)[1])}"


def seeds_in(v, games):
    """A request's "seeds": [luck, bot] (game n plays luck + n, bot + n; either may be null: random) or
    one [luck, bot] per game.
    A list of (luck, bot) per game, None for none given, or a str: why it's refused."""
    if v is None or v == "" or v == [] or v == [None, None]:
        return None
    ok = lambda x: isinstance(x, int) and not isinstance(x, bool) and 0 <= x < SEED_MAX   # noqa: E731
    pair = lambda p: isinstance(p, list) and len(p) == 2 and all(ok(x) for x in p)   # noqa: E731
    if isinstance(v, list) and len(v) == 2 and all(x is None or ok(x) for x in v) and v != [None, None]:
        # The form's two fields; a blank one (None) is random.
        base = [secrets.randbelow(SEED_MAX) if x is None else x for x in v]
        return [((base[0] + n) % SEED_MAX, (base[1] + n) % SEED_MAX) for n in range(games)]
    if isinstance(v, list) and len(v) == games and all(pair(p) for p in v):
        return [tuple(p) for p in v]
    return f"Seeds are two whole numbers under {SEED_MAX:,} (luck, bot), or one pair for each game."


def background(rec):
    """Whether a record is one the relay queued itself (an Arena set, server/arena_schedule.py, an idle
    playtest, server/idle_playtests.py, or a ladder set, server/ladder.py), not a user's playtest."""
    return bool(rec.get("arena") or rec.get("idle") or rec.get("ladder"))


def place(rec):
    """Who plays first: users' playtests, the Arena's sets, idle ones, the ladder's."""
    return 3 if rec.get("ladder") else 2 if rec.get("idle") else 1 if rec.get("arena") else 0


IDLE_LABEL = "Map playtest"


def stream_tag_of(rec, n):
    """Playtests.stream_tag's answer for game n of this record."""
    credits = []
    for x in lineup_of(rec):
        sp = spec_public(x, credit_in(rec, x))
        who = sp.get("awbw") or sp["label"]
        credits.append(f"{who} by {sp['author']}" if sp.get("author") else who)
    m = rec.get("map") or {}
    out = {"label": IDLE_LABEL, "id": rec["id"], "n": n, "map": m.get("name"), "credits": credits}
    if m.get("credit"):
        out["map_credit"] = m["credit"]
    if rec.get("idle"):
        out["idle"] = True
    if no_train_of(rec):
        out["no_train"] = True
    return out


def lineup_of(rec):
    """The set's two bots, A then B: each {"house": "flakbot", "variant": HOUSE_BOTS id}, {"house":
    HOUSE_BOTS id} (the operator's pick of a variant) or {"outside": registered name}.
    Bot A plays player 1 (the first mover) in even games and player 2 in odd ones ("swap"), so each
    bot plays both sides. A record from before per-seat bots: its outside bot ("bot"), else its
    in-house bot ("brain"), else the search AI, on both seats."""
    lu = rec.get("lineup")
    if isinstance(lu, list) and len(lu) == 2 and all(isinstance(x, dict) for x in lu):
        return lu
    if rec.get("bot"):
        return [{"outside": rec["bot"]["name"]}] * 2
    b = rec.get("brain")
    return [{"house": FLAKBOT, "variant": b if b in HOUSE_BOTS else "search"}] * 2


def flakbot_id(spec):
    """The page's id of a FlakBot entry; its record names which ("name"), one from before the two doesn't."""
    n = spec.get("name")
    return next((i for i, f in FLAKBOTS.items() if f["name"] == n), FORMER[n] if FORMER.get(n) in FLAKBOTS else FLAKBOT)


def called(i):
    """The name of one of ours now, by its id."""
    return FLAKBOTS[i]["name"] if i in FLAKBOTS else HOUSE_BOTS[i]["label"]


def name_now(name):
    """A bot's name as it is now: another only for one of ours that had another (FORMER)."""
    i = FORMER.get(name) if isinstance(name, str) else None
    return called(i) if i in FLAKBOTS or i in HOUSE_BOTS else name


def names_now(rec, data):
    """A game storyboard (gzipped) of this record as served, with its bots' names as they are now."""
    ids = {flakbot_id(x) if x["house"] == FLAKBOT else x["house"] for x in lineup_of(rec) if "house" in x}
    was = {n: called(i) for n, i in FORMER.items() if i in ids and not any(x.get("house") == FLAKBOT and i in FLAKBOTS and x.get("name") == called(i) for x in lineup_of(rec))}
    if not was:
        return data
    try:
        text = gzip.decompress(data)
    except (OSError, EOFError):
        return data
    if not any(n.encode() in text for n in was):
        return data
    # Every name of ours counts, the longest first, so that one is never changed as a part of another.
    every = sorted({*was, *map(called, (*FLAKBOTS, *HOUSE_BOTS)), *FORMER}, key=lambda n: -len(n))
    one = re.compile(rb"(?<![\w-])(?:" + b"|".join(re.escape(n.encode()) for n in every) + rb")(?![\w-])")
    return gzip.compress(one.sub(lambda m: was.get(m[0].decode(), m[0].decode()).encode(), text), 6)


def variant_of(spec):
    """The HOUSE_BOTS variant an in-house lineup entry is played by, else None."""
    if "house" not in spec:
        return None
    return spec.get("variant") or FLAKBOT_VARIANT if spec["house"] == FLAKBOT else spec["house"]


def mirrored(rec):
    a, b = lineup_of(rec)
    return a == b


def brain_of(rec):
    """The in-house variant when one plays both seats (a HOUSE_BOTS id), else None."""
    return variant_of(lineup_of(rec)[0]) if mirrored(rec) else None


def home_of(lineup):
    """The home bots (HOME_BOTS) in a lineup."""
    return {v for v in map(variant_of, lineup) if v in HOME_BOTS}


def outside_of(rec):
    """The outside bots' names in the lineup."""
    return {x["outside"] for x in lineup_of(rec) if "outside" in x}


def outside_names(lineup):
    return [x["outside"] for x in lineup if "outside" in x]


def credit_in(rec, spec):
    """The credit a record kept for an outside lineup entry: "bot" (it plays both seats), "outside" (one
    of them) or "outside2" (the second of two different outside bots); None for an in-house entry."""
    for k in ("bot", "outside", "outside2"):
        c = rec.get(k)
        if c and c.get("name") == spec.get("outside"):
            return c
    return None


def seat_spec(rec, n, seat):
    """The lineup entry playing player `seat` (from 1) in game n: bot A has team 1 in even games."""
    return lineup_of(rec)[(teams_of(rec)[int(seat) - 1] == "2") ^ (n % 2)]


def bot_size(hb, players=2):
    """(side, tiles) of the biggest map an in-house or open bot plays: its own limit, else the tool's."""
    return ((hb.get("team_max_side", TEAM_MAX_SIDE), hb.get("team_max_area", TEAM_MAX_AREA)) if players > 2
            else (hb.get("max_side", MAX_SIDE), hb.get("max_area", MAX_AREA)))


def teams_of(rec):
    """Each player's side in turn order, "1", "2", ...: players with the same one are a team. Side 1 has the
    first player, side 2 the first player not on side 1, and so on. 1 against 1 without "teams"."""
    return list(rec.get("teams") or ("1", "2"))


def sides_of(rec):
    """The sides in order: ("1", "2") for 1v1 and two teams, more for a free-for-all."""
    return tuple(str(i + 1) for i in range(len(set(teams_of(rec)))))


def teams_in(v, n):
    """A request's sides for n armies (a number each, 1 to n, or the same as text), renumbered as teams_of
    says; None when it isn't one (a side for every army, two sides at least)."""
    if not isinstance(v, list) or len(v) != n or any(isinstance(x, bool) or str(x) not in {str(i + 1) for i in range(n)} for x in v):
        return None
    order = list(dict.fromkeys(str(x) for x in v))
    return [str(order.index(str(x)) + 1) for x in v] if len(order) > 1 else None


def suggest_teams(m, armies, terrain):
    """Sides for a map of more than two armies, for the form to start from (AWBW's map data has none): a
    free-for-all for an odd number of armies, else two teams, the two halves of the map. Each army is where its HQ is (else the middle of what it owns); of the lines
    through the middle of them all that leave equal teams, the one that passes
    farthest from any army. The armies in turn order, alternating, if no line does."""
    at = {}
    for x, col in enumerate(m.get("Terrain Map") or []):
        for y, tid in enumerate(col):
            t = terrain.get(str(tid)) or {}
            for a in armies:
                if t.get("building") and str(t.get("name") or "").startswith(a["country"]):
                    at.setdefault(a["country"], {}).setdefault(t["building"] == "HQ", []).append((x, y))
    for u in m.get("Predeployed Units") or []:
        for a in armies:
            if a["country"] not in at and u.get("Country Code") == a["code"]:
                at[a["country"]] = {False: [(int(u["Unit X"]), int(u["Unit Y"]))]}
    n = len(armies)
    if n % 2:
        return [str(i + 1) for i in range(n)]
    alternate = ["1" if i % 2 == 0 else "2" for i in range(n)]
    if any(a["country"] not in at for a in armies):
        return alternate
    mean = lambda ps: (sum(p[0] for p in ps) / len(ps), sum(p[1] for p in ps) / len(ps))
    pos = [mean(at[a["country"]].get(True) or at[a["country"]][False]) for a in armies]
    cx, cy = mean(pos)
    best = None
    for deg in range(0, 180, 3):
        c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
        side = [(x - cx) * c + (y - cy) * s for x, y in pos]
        gap = min(abs(v) for v in side)
        if gap < 0.5 or 2 * sum(v > 0 for v in side) != n:
            continue
        if best is None or gap > best[0] + 1e-9:
            best = (gap, [v > 0 for v in side])
    return ["1" if v == best[1][0] else "2" for v in best[1]] if best else alternate


def team_minutes(variants, players, area):
    """About how long a game on more than two armies takes the VM's worker (the form shows the same estimate)."""
    return max([HOUSE_BOTS[v].get("team_minutes", 0) for v in variants] or [0]) * players / 4 * max(0.5, area / 400)


def long_game(rec):
    """Whether a game of this set is a long one for the VM worker: a FlakBot plays, or the open bots on a big enough team map."""
    vs = [v for v in map(variant_of, lineup_of(rec)) if v]
    if not rec.get("teams") or {"search", "learned"} & set(vs):
        return bool({"search", "learned"} & set(vs))
    return team_minutes(vs, len(rec["teams"]), (rec["map"].get("width") or 20) * (rec["map"].get("height") or 20)) >= LONG_MINUTES


def ghosts(m, armies, kinds):
    """Whether the map has a ghost unit on a production tile: a predeployed unit of a country nobody plays,
    gone when the game starts, after which nothing can be built there (libaw's State::haunted)."""
    codes, grid = {a["code"] for a in armies}, m.get("Terrain Map") or []
    def kind(x, y):
        return kinds.get(grid[x][y]) if 0 <= x < len(grid) and 0 <= y < len(grid[x]) else None
    return any(u.get("Country Code") not in codes and kind(int(u["Unit X"]), int(u["Unit Y"])) in ("Base", "Airport", "Port")
               for u in m.get("Predeployed Units") or [])


def house_refusal(variant, rules, size=None, players=2, sides=2, ghost=False, name=None):
    """Why this in-house or open bot can't play these rules or this map size (a sentence), or None."""
    hb = HOUSE_BOTS[variant]
    nm, can = name or hb["label"], hb["rules"]
    if players > 2 and "teams" not in can:
        return f"{nm} plays 1v1 only; this map has {players} players."
    if sides > 2 and FFA not in can:
        return f"{nm} plays two teams only, not a free-for-all."
    if rules["fog"] and "fog" not in can:
        return f"{nm} doesn't play fog. Turn fog off or pick another bot."
    if rules["funds"] != 1000 and "funds" not in can:
        return f"{nm} plays standard funds only."
    if (rules["banned"] != DEFAULT_BANS or rules["lab_units"]) and "units" not in can:
        return f"{nm} plays only the default units (no bans changed, no Lab units)."
    if ghost and not hb.get("ghosts", True):
        return f"{nm} doesn't play maps with ghost units on a Base, Airport or Port."
    side, area = bot_size(hb, players)
    if size and (max(size) > side or size[0] * size[1] > area):
        return f"{nm} plays maps up to {side} a side and {area:,} tiles; this one is {size[0]}x{size[1]}."
    return None


# An outside bot's public name: its AWBW username when the registry has one (JuggerMaster_BOT),
# else its label, else its registry name. Kept current by playtest_bots.Registry.load/save, as is
# OPERATED: the connect-mode bots Battle Lab runs itself (a job's outside entry says "operated").
OUTSIDE_NAMES = {}
MODULES_CLOSED = "This month's games for bots that run on Battle Lab are used up. They start again on the 1st (UTC)."
SOURCES = {}     # a bot API bot -> its owner's source link now, so that one taken back or cleared is gone from old playtests too
OPERATED = set()


def label_of(spec):
    if "house" not in spec:
        return OUTSIDE_NAMES.get(str(spec.get("outside")), str(spec.get("outside")))
    return name_now(spec["name"]) if spec["house"] == FLAKBOT and spec.get("name") else FLAKBOTS[FLAKBOT]["name"] if spec["house"] == FLAKBOT else HOUSE_BOTS[spec["house"]]["label"]


OPEN_CREDIT = ("author", "link", "license", "version")


def spec_public(spec, credit=None, job=False):
    """A lineup entry as the page shows it, or as a job names it (job: the variant to play as "id";
    the page sees a FlakBot's own id)."""
    if "house" in spec:
        v = variant_of(spec)
        fb = spec["house"] == FLAKBOT
        return {"kind": "house", "id": v if job or not fb else flakbot_id(spec), "label": label_of(spec),
                "note": FLAKBOTS[flakbot_id(spec)]["note"] if fb and spec.get("name") else HOUSE_BOTS[v]["note"], **({"awbw": FLAKBOT_AWBW} if fb and not job else {}),
                **({k: HOUSE_BOTS[v][k] for k in OPEN_CREDIT} if v in OPEN_BOTS and not fb and not job else {"author": HOUSE_BOTS[v]["author"]} if v in HOME_BOTS and not job else {})}
    out = {"kind": "outside", "name": spec["outside"], "label": label_of(spec),
           **({"operated": True} if job and spec["outside"] in OPERATED else {})}
    if credit and credit.get("name") == spec["outside"]:
        out.update({k: credit.get(k) for k in ("author", "link")}, version=version_notes.fit(credit.get("version")))
        if credit.get("license"):
            out["license"] = credit["license"]
        if credit.get("session"):
            out.update(session=True, link=SOURCES.get(spec["outside"]))
        if credit.get("module"):
            out["module"] = credit["module"]
        if credit.get("awbw"):
            out["awbw"] = credit["awbw"]
    return out


def house_bots(lanes=None, minutes=None, plays=(), home=()):
    """The bots the page offers besides the registered ones (GET /playtest/api/me): FlakBot, FlakBot 13
    when the VM worker plays it, each with its options and a game's minutes and lanes, then the open bots among `plays` (the variants the VM worker plays now), each with its credit and rules, then the home bots in `home` (those that are on)."""
    def one(v, **kw):
        b = HOUSE_BOTS[v]
        return {**kw, "rules": {**{k: k in b["rules"] for k in (*ALL_RULES, FFA)}, "ghosts": b.get("ghosts", True), "max_side": bot_size(b)[0], "max_area": bot_size(b)[1], "team_max_side": bot_size(b, 3)[0], "team_max_area": bot_size(b, 3)[1]},
                "game_minutes": b["minutes"] or minutes or GAME_MINUTES, "lanes": b["lanes"] or lanes or LANES, "team_minutes": b.get("team_minutes"), "vm_minutes": b.get("vm_minutes")}
    return [one(f["variant"], id=i, label=f["name"], note=f["note"], awbw=FLAKBOT_AWBW, **({"default": True} if i == DEFAULT_BOT else {}))
            for i, f in FLAKBOTS.items() if i == FLAKBOT or f.get("on", True) and f["variant"] in plays] + [
        one(v, id=v, label=HOUSE_BOTS[v]["label"], note=HOUSE_BOTS[v]["note"], **{k: HOUSE_BOTS[v][k] for k in OPEN_CREDIT})
        for v in OPEN_BOTS if v in plays and HOUSE_BOTS[v].get("on", True)] + [
        one(v, id=v, **{k: HOUSE_BOTS[v][k] for k in ("label", "note", "author", "max_games")}) for v in HOME_BOTS if v in home]


def visibility_of(rec):
    """public, unlisted or private (a record from before the choice: unlisted if kept off the stream)."""
    v = rec.get("visibility")
    if v in VISIBILITY:
        return v
    return "unlisted" if (rec.get("feature") or {}).get("state") == "off" else "public"


def summary_of(rec):
    """What the playtest lists need of a record (kept in memory for every playtest)."""
    m = rec.get("map") or {}
    return {"id": rec["id"], "created": rec.get("created") or 0, "status": rec.get("status"), "games": rec.get("games"),
            "map": {"id": m.get("id"), "name": m.get("name"), "author": m.get("author")}, "cos": rec.get("cos"),
            "rules": rules_of(rec), "visibility": visibility_of(rec), "by": (rec.get("by") or {}).get("login"),
            "bot": (rec.get("bot") or {}).get("name"),
            "lineup": [label_of(x) for x in lineup_of(rec)],
            "twitch_id": str((rec.get("by") or {}).get("twitch_id"))}


def _short(x, by=True):
    out = {k: v for k, v in x.items() if k != "twitch_id"}
    if not by:
        out.pop("by", None)
    return out


def listed(rec):
    """Whether a playtest may appear in any public list (an index, a recent list, a sitemap)."""
    return visibility_of(rec) == "public"


def may_see(rec, user, operator=False):
    """Whether this viewer may see the playtest: anyone, unless it's private (then only its requester
    or the operator)."""
    if visibility_of(rec) != "private":
        return True
    return operator or bool(user) and str(user.get("id")) == str((rec.get("by") or {}).get("twitch_id"))


def owners_tid(owners, xy):
    return (owners or {}).get(xy, (None, None))[1]


PER_GAME = 8   # sets up to this many games: each game's own series too (the page draws a line per game)


def series_of(done, sides=("1", "2")):
    """The report's series. A game's day only counts while every game is still being played, so
    an average never turns into one game's numbers once the others have ended: days, properties,
    income and army value (each pid's average per day; army None for games kept from before it).
    Up to PER_GAME games, also each game's whole series ("games")."""
    rows = []   # per game: {day: {pid: [props, income, army or None]}}
    for s in done:
        g = {}
        for d, row in (s["stats"].get("series") or {}).items():
            g[int(d)] = {pid: (list(v) + [None])[:3] for pid, v in row.items()}
        rows.append(g)
    common = sorted(set.intersection(*(set(g) for g in rows))) if rows else []
    def avg(k, pid, d, nd):
        vals = [g[d][pid][k] for g in rows if pid in g[d]]
        return None if not vals or None in vals else round(sum(vals) / len(vals), nd)
    out = {"days": common, "all_days": max((max(g) for g in rows if g), default=0), "properties": {}, "income": {}, "army": {}}
    for pid in sides:
        out["properties"][pid] = [avg(0, pid, d, 1) for d in common]
        out["income"][pid] = [avg(1, pid, d, None) for d in common]
        out["army"][pid] = [avg(2, pid, d, None) for d in common]
    if not any(v is not None for a in out["army"].values() for v in a):
        out.pop("army")
    if len(done) <= PER_GAME:
        out["games"] = []
        for s, g in zip(done, rows):
            ds = sorted(g)
            one = {"n": s.get("n", 0), "days": ds,
                   "properties": {pid: [g[d][pid][0] if pid in g[d] else None for d in ds] for pid in sides}}
            if ds and all(g[d][pid][2] is not None for d in ds for pid in g[d]):
                one["army"] = {pid: [g[d][pid][2] if pid in g[d] else None for d in ds] for pid in sides}
            out["games"].append(one)
    return out


PLAYER_DAYS = (5, 10, 15, 20)


def players_of(rec, done):
    """The per-player figures of a set on a map of more than two armies: each player's average income and properties on a few days (over the
    games that reached them; a player knocked out counts as 0), and in how many games it was knocked out,
    first of all, and on what day on average; in a free-for-all, also its average place ("place")."""
    ts, out = teams_of(rec), []
    firsts = []   # per game: the players gone first
    for s in done:
        o = s["stats"].get("out") or {}
        firsts.append({p for p, d in o.items() if d == min(o.values())} if o else set())
    for i, t in enumerate(ts):
        pid = str(i + 1)
        rows = [s["stats"].get("players") or {} for s in done]
        def avg(k, d):
            v = [r[str(d)][pid][k] for r in rows if pid in (r.get(str(d)) or {})]
            return round(sum(v) / len(v), 1 if k == 0 else None) if v else None
        gone = [s["stats"]["out"][pid] for s in done if pid in (s["stats"].get("out") or {})]
        places = [s["stats"]["order"].index(t) + 1 for s in done if t in (s["stats"].get("order") or [])]
        out.append({"player": i + 1, "team": t, **({"place": round(sum(places) / len(places), 1)} if places else {}), "days": list(PLAYER_DAYS), "income": [avg(1, d) for d in PLAYER_DAYS],
                    "properties": [avg(0, d) for d in PLAYER_DAYS], "out": len(gone), "first_out": sum(pid in f for f in firsts),
                    "out_day": round(sum(gone) / len(gone), 1) if gone else None})
    return out


BUILD = re.compile(r"^([a-z-]{1,40}):([0-9a-f]{8,64}):(\d{4}-\d\d-\d\d)$")


def builds_in(text):
    """A worker's "builds" (VARIANT:ID:DATE,...) as {variant: [id, date]}; what doesn't read is left out."""
    ms = [BUILD.match(x) for x in str(text or "").split(",")[:8]]
    return {m[1]: [m[2], m[3]] for m in ms if m and m[1] in HOUSE_BOTS}


def one_build(done):
    """The games of the newest builds only: an update in the middle of a set starts its counts again. An id is a
    program's hash, so games are compared only within one kind of worker; one that sent none is kept."""
    ids = lambda s: {v: b[0] for v, b in (s.get("builds") or {}).items()}
    last = {}
    for s in sorted((s for s in done if s.get("builds")), key=lambda s: s.get("at") or 0):
        last[s.get("by")] = ids(s)
    return [s for s in done if not s.get("builds") or ids(s) == last[s.get("by")]]


def report(rec, terrain_names=None):
    """The set's report from its finished games' stats, all by the same builds of the bots (one_build)."""
    every = [s for s in rec["slots"] if s.get("state") == "done" and s.get("stats")]
    done = one_build(every)
    if not done:
        return None
    sides = sides_of(rec)
    wins = {**{k: 0 for k in sides}, "draw": 0}
    days = []
    caps = {}
    for s in done:
        st = s["stats"]
        wins[st["winner"] if st.get("winner") in sides else "draw"] += 1
        days.append(st.get("day") or 0)
        for x, y, n, tid in st.get("captures") or []:
            c = caps.setdefault((x, y), [0, tid])
            c[0] += n
    series = series_of(done, sides)
    ranked = sorted(caps.items(), key=lambda kv: (-kv[1][0], kv[0]))
    name = lambda tid: terrain_names.get(tid) if terrain_names else tid
    n = len(done)
    lu = lineup_of(rec)
    bots = None
    if lu[0] != lu[1]:   # two different bots: each bot's wins over both seats (A is player 1 in even games)
        bw = {"1": 0, "2": 0, "draw": 0}
        as_ = {k: {seat: {"wins": 0, "games": 0} for seat in ("1", "2")} for k in ("A", "B")}   # each bot's games and wins as each player
        for s in done:
            w, odd = s["stats"].get("winner"), s.get("n", 0) % 2
            for i, k in enumerate("AB"):
                seat = str((i ^ odd) + 1)
                as_[k][seat]["games"] += 1
                as_[k][seat]["wins"] += w == seat
            bw["draw" if w not in ("1", "2") else "1" if (w == "1") != (odd == 1) else "2"] += 1
        so = seats_of(bw, n)
        bots = {"A": {"label": label_of(lu[0]), **so["1"], "as": as_["A"]}, "B": {"label": label_of(lu[1]), **so["2"], "as": as_["B"]},
                "draws": so["draws"], "decided": so["decided"], "a_share": so["first_share"], "separates": so["separates"]}
    dates = {v: b[1] for s in done for v, b in (s.get("builds") or {}).items()}
    built = {k: dates[variant_of(x)] for k, x in zip("AB", lu) if variant_of(x) in dates}
    return {"games": n, **({"other_build": len(every) - n} if len(every) > n else {}), **({"built": built} if built else {}),
            "wins": wins, "first_player_wins": wins["1"], "first_player_rate": round(wins["1"] / n, 3),
            "seats": seats_of(wins, n), **({"bots": bots} if bots else {}),
            **({"players": players_of(rec, done)} if rec.get("teams") else {}),
            "avg_day": round(sum(days) / n, 1), "days": days, "series": series,
            # contested: the top 8 (older pages read it); captured: every property that changed owner.
            "contested": [{"x": x, "y": y, "captures": c, "terrain": name(tid)} for (x, y), (c, tid) in ranked[:8]],
            "captured": [{"x": x, "y": y, "captures": c, "terrain": name(tid)} for (x, y), (c, tid) in ranked]}


# ---------- the queue ----------

def same_board(a, b):
    """Whether two map_infos are the same board: their tiles and units (a new name or date alone is no edit)."""
    return all((a.get(k) or []) == (b.get(k) or []) for k in ("Terrain Map", "Predeployed Units"))


class Playtests:
    def __init__(self, store, bin_path, fetch_map=None, terrain=None, cos=None, clock=time.time, log=print, backend=None, units=None):
        self.terrain = {str(k): v for k, v in (terrain or {}).items()}
        self.store, self.bin, self.fetch_map, self.clock, self.log = store, bin_path, fetch_map, clock, log
        # Unit costs (libaw data/units.json), for the report's army value.
        self.costs = {k: v.get("cost") or 0 for k, v in (units or {}).items() if isinstance(v, dict)}
        self.restating = set()   # finished playtests whose games' stats are being made again (restat)
        self.backend = backend or BACKEND
        terrain = terrain or {}
        self.kinds = terrain_kinds(terrain)
        # A property by its kind ("City", "Base", "Com Tower"): its owner changes, its kind doesn't.
        self.tnames = {int(k): {"HQ": "HQ", "ComTower": "Com Tower", "PipeSeam": "Pipe Seam"}.get(v["building"], v["building"])
                       for k, v in terrain.items() if v.get("building")}
        # Every CO but No CO.
        self.cos = [c for c in (cos or ["Andy"]) if c != "No CO"]
        self.recs = {}          # active playtests (queued or running), by id
        self._landing = set()   # INBOX names of the results being recorded now
        self.done_cache = {}    # finished ones read back, by id (small)
        self.index = {}         # every playtest's summary (summary_of), by id: Your playtests, Recent
        self.map_fail = {}      # map id -> (until, message)
        self.checks = {}        # (map id, version) -> map_check's answer (the form's lookup; this engine build)
        self.sizes = {}         # map id -> (width, height), of the maps of the pools of rated games, once looked at
        self.map_lock = asyncio.Lock()   # one AWBW fetch of a map at a time
        self.lock = asyncio.Lock()
        self.strike_lock = asyncio.Lock()
        self.limits = None      # (day, {"user": {id: n}, "ip": {hash: n}})
        self.cloud = CloudExtra(self)
        self.bots = self.credits = self.budget = None   # server/playtest_bots.py's Registry, Credits, Budget (optional)
        self.ladder = self.practice = None      # server/ladder.py's Ladder, server/practice.py's Practice (optional)
        self.runner = None      # playtest_bots.HostedRunner: outside seats in games a worker plays (outside_act)
        # Closed while another relay may be writing the records (hold, reopen, close).
        self.on_turn = None     # (record, game, its newest turn) of a game being played, in a worker thread (server/league_live.py)
        self.opened = asyncio.Event()
        self.opened.set()
        self._reopening = False
        self.closing = asyncio.Event()  # set with closed: what waits for a bot that now talks to the next relay lets go
        self._replays, self._live_saved = {}, {}        # progress(): (playtest, game) -> its replay's lock; playtest -> when its record was last saved
        self.asks = {}          # (playtest, game, seat) -> (the id of its last decision, the task asking for it): outside_ask
        self.closed = False     # for good: this relay was deposed
        self.refresh = []       # what else to read again on reopen (the registry, the schedulers)
        self._kept = {}         # outside bot -> (the older set its free place is kept for, since when)
        self._stream_games = {} # Arena feed game id -> (playtest id, game n): the stream's playtest games (stream_tag)
        # Idle playtests (server/idle_playtests.py): an outside bot's games at once and a day kept free for users.
        self.idle_reserve = {"at_once": 1, "per_day": 10}
        # The in-house bots the stream's last idle claim said it plays (None: not asked yet): an idle set
        # of another (server/idle_playtests.py) would wait forever, holding up every idle set after it.
        self.stream_bots = None
        # The bots the VM worker said it plays, and when it last did (plays; kept in playtest/worker.json).
        self.worker = {"bots": [], "at": 0}
        self.records = HB.Records(store, CODE_BOTS, FLAKBOT, {FLAKBOT_WAS: FLAKBOT}, HOME_USD, lambda: self.clock(), log=lambda t: self.log(t), fixed=(CHAT,))      # what the operator says of our bots
        self.records.picture = lambda v: pictures.clean(v, self.cos)
        use_records(self.records)
        self.records_lock = asyncio.Lock()
        self.retitle = None     # async ({id: name}) -> what takes it back: the league's titles of ours (server/league.py)
        self.tiers = co_pick.load()     # AWBW's CO tier lists, for "Bot's choice"
        self._steps = {}                # (playtest, game) -> its CO step, until the game is handed to its player

    # store ---------------------------------------------------------------
    async def wait_open(self, timeout=None):
        """Whether this relay may change the records, waiting out a handover for up to `timeout` s (HOLD_S)."""
        if not self.closed and not self.opened.is_set():
            try:
                await asyncio.wait_for(self.opened.wait(), HOLD_S if timeout is None else timeout)
            except asyncio.TimeoutError:
                pass
        return self.opened.is_set()

    def _shut(self):
        return self.closed or not (self.opened.is_set() or self._reopening)

    def hold(self):
        """Nothing is changed from here on until reopen()."""
        self.opened.clear()

    async def close(self):
        """This relay is being replaced: changes under way are saved, and none starts after them."""
        self.closed = True
        self.closing.set()
        self.opened.clear()
        async with self.lock, self.strike_lock:
            pass

    async def reopen(self):
        """This relay leads now, and the one before it has stopped: read again what that one may have written since this
        one started, take in the results it left, and only then open."""
        loop = asyncio.get_running_loop()
        async with self.lock:
            await loop.run_in_executor(None, self.load)
            self.limits = None
            self.done_cache.clear()
            if self.budget:
                self.budget.cache = None
            for f in self.refresh:
                await loop.run_in_executor(None, f)
        self._reopening = True
        try:
            await self.take_inbox()
        finally:
            self._reopening = False
        if not self.closed:
            self.opened.set()

    async def run_open(self):
        """The leader's job (app.py): open while it leads."""
        try:
            await self.reopen()
            await asyncio.Event().wait()
        finally:
            self.hold()

    def _raw(self):
        return getattr(self.store, "_store", self.store)

    def _inbox_name(self, pid, n):
        return f"{INBOX}{int(self.clock() * 1000):014d}-{pid}-{n}-{secrets.token_hex(4)}.json"

    def _keep_result(self, name, pid, n, data, builds, strikes):
        """A result into INBOX, past a deposed relay's fence: each has a name of its own, so it overwrites nothing."""
        head = json.dumps({"id": pid, "n": n, "builds": builds, "strikes": strikes}, separators=(",", ":")).encode()
        self._raw().write_bytes(name, head + b"\n" + data)

    async def take_inbox(self):
        """The results that landed while no relay could record them, oldest first. One whose game already has a result is dropped."""
        loop = asyncio.get_running_loop()
        for name in await loop.run_in_executor(None, self.store.list, INBOX):
            if name in self._landing:
                continue    # this relay is recording it now
            try:
                raw = await loop.run_in_executor(None, self.store.read_bytes, name)
                if not raw:
                    continue
                head, _, data = raw.partition(b"\n")
                d = json.loads(head)
                pid, n = d["id"], int(d["n"])
                ok, msg = await self._result(pid, n, data, d.get("builds"), d.get("strikes"))
                if msg is SHUT:
                    return
                self.log(f"playtest {pid}: game {n}: a result kept over a handover: {'recorded' if ok else msg}")
                await loop.run_in_executor(None, self._raw().delete, name)
            except Exception as e:      # one bad file must not keep the relay closed; it is tried again
                self.log(f"playtest: {name}: {type(e).__name__}: {str(e)[:160]}")

    def load(self):
        """The active records, and every record's summary. Again (reopen): a record that was finished stays as it was read."""
        self.cloud.months = {}      # another relay may have counted since
        self.records.load()     # first: what follows calls our bots by their names now
        use_records(self.records)
        over = {k for k, x in self.index.items() if x["status"] not in ("queued", "running")}
        recs = {}
        for name in self.store.list("playtest/p/"):
            if name[len("playtest/p/"):-len(".json")] in over:
                continue
            try:
                r = json.loads(self.store.read(name) or "null")
            except ValueError:
                continue
            if not (isinstance(r, dict) and ID.match(str(r.get("id")))):
                continue
            if self.records.missing(x.get("house") for x in lineup_of(r)):
                use_records(self.records)
            self.index[r["id"]] = summary_of(r)
            if r.get("status") in ("queued", "running"):
                recs[r["id"]] = r
                for s in r["slots"]:    # "heard" is saved only now and then: a game being played has its whole time again
                    if s["state"] == "claimed" and outside_of(r):
                        s["heard"] = int(self.clock())
                        if s.get("step") and s.get("by") != "cloudrun":     # its job was never handed out (a Cloud Run task asks for its own)
                            s.update(state="pending", by=None, at=None)
        self.recs = recs
        try:
            w = json.loads(self.store.read("playtest/worker.json") or "null")
        except ValueError:
            w = None
        if isinstance(w, dict) and isinstance(w.get("bots"), list):
            self.worker = {"bots": w["bots"], "at": w.get("at") or 0}
        if self.recs:
            self.log(f"playtest: {len(self.recs)} active")

    def worker_seen(self, bots=None):
        """The VM worker asked for a game (bots: what it plays) or sent one's progress. True when the
        list changed or the kept copy is old, so the caller writes it."""
        old, now = self.worker, self.clock()
        self.worker = {"bots": sorted(bots) if bots is not None else old["bots"], "at": now}
        return self.worker["bots"] != old["bots"] or now - getattr(self, "_worker_kept", 0) > WORKER_FRESH / 3

    def _keep_worker(self):
        self._worker_kept = self.worker["at"]
        self.store.write("playtest/worker.json", json.dumps(self.worker))

    def plays(self, *want):
        """The bots the VM worker plays now (none when it hasn't been heard from for WORKER_FRESH), or
        whether it plays all of `want`."""
        up = set(self.worker["bots"]) if self.clock() - self.worker["at"] < WORKER_FRESH else set()
        return set(want) <= up if want else up

    @property
    def home(self):
        """The home bots that are on."""
        return {b for b in HOME_BOTS if HOUSE_BOTS[b].get("on")}

    def home_on(self):
        """The home bots that playtests may be asked for with now."""
        return self.home if self.backend == "cloudrun" else set()

    def change_bots(self, plan):
        """Our bots as records.plan() or unplan() has them: kept, and used at once. Playtests already asked for are still played. Blocking."""
        out = self.records.keep(*plan)
        use_records(self.records)
        for x in list(self.index.values()):
            x["lineup"] = [called(n) if n in self.records.lost else name_now(n) for n in x["lineup"]]
        if any(c["bot"] in HOME_BOTS for c in out):
            self.store.write("playtest/home-bots.json", json.dumps({b: b in self.home for b in HOME_BOTS if b in CODE_BOTS[0]}))       # for a relay from before the records, if one has to come back
        return out

    async def apply_bots(self, plan):
        """change_bots(), and the league's title of each bot with another name now: first there, so that nothing changes here if the league can't have it."""
        bots, was = plan[0]["bots"], {c["bot"]: self.records.called(c["bot"], c["was"] or {}) for c in plan[1]}
        titles = {i: self.records.called(i, bots[i]) for i, name in was.items() if self.records.called(i, bots[i]) != name}
        undo = await self.retitle(titles) if titles and self.retitle else None
        try:
            return await asyncio.get_running_loop().run_in_executor(None, self.change_bots, plan)
        except BaseException:
            if undo:
                await undo()
            raise

    def bots_as_kept(self):
        """For the operator: every bot of ours with all its fields, and the changes. Blocking: no."""
        kind = lambda i: "vm" if i in FLAKBOTS else HB.kind_of(HOUSE_BOTS[i])
        row = lambda i, h: {**{k: v for k, v in h.items() if k not in ("label", "home", "open", "added")}, "name": called(i), "kind": kind(i), "was": [n for n, w in FORMER.items() if w == i], "changed": sorted(set(self.records.doc["bots"].get(i) or {}) - {"was"})}
        return {"bots": {i: row(i, h) for i, h in [*FLAKBOTS.items(), *HOUSE_BOTS.items()] if i not in self.records.fixed}, "changes": self.records.doc["changes"][::-1]}

    def set_home(self, change):
        """Turns home bots on or off ({bot: true or false}). Blocking. ValueError: what is wrong."""
        if not isinstance(change, dict) or set(change) - set(HOME_BOTS) or any(not isinstance(v, bool) for v in change.values()):
            raise ValueError("a JSON object of true or false by bot: " + ", ".join(HOME_BOTS))
        if change:
            self.change_bots(self.records.plan({b: {"on": v} for b, v in change.items()}))

    def offers(self, v):
        """Whether anyone may pick this variant now."""
        return v in self.home_on() if v in HOME_BOTS else HOUSE_BOTS[v].get("on", True) and self.plays(v)

    def _save(self, rec):
        self.cloud.save()
        self.store.write(f"playtest/p/{rec['id']}.json", json.dumps(rec))
        self.index[rec["id"]] = summary_of(rec)

    def mine(self, user, limit=100):
        """The signed-in user's playtests, every visibility, newest first."""
        uid = str(user["id"])
        out = [x for x in self.index.values() if x["twitch_id"] == uid]
        return [_short(x, by=False) for x in sorted(out, key=lambda x: -x["created"])[:limit]]

    def recent(self, limit=RECENT):
        """Public playtests only (listed), newest first."""
        out = [x for x in self.index.values() if x["visibility"] == "public" and x["twitch_id"] != "operator"]   # never test runs
        return [_short(x) for x in sorted(out, key=lambda x: -x["created"])[:limit]]

    def get(self, pid):
        if pid in self.recs:
            return self.recs[pid]
        if pid in self.done_cache:
            return self.done_cache[pid]
        raw = self.store.read(f"playtest/p/{pid}.json")
        r = json.loads(raw) if raw else None
        if r:
            if len(self.done_cache) > 50:
                self.done_cache.pop(next(iter(self.done_cache)))
            self.done_cache[pid] = r
        return r

    def stale(self, rec):
        """A finished playtest whose games' stats predate STATS_V (no army value, the bot's "X wins"
        as the reason): restat makes them again from the stored games."""
        return (bool(self.costs) and rec.get("status") not in ("queued", "running") and rec.get("id") not in self.restating
                and any(sl.get("state") == "done" and sl.get("stats") and sl["stats"].get("v", 1) < STATS_V for sl in rec.get("slots") or []))

    def restat(self, rec):
        """Blocking (run it in an executor): each done game's stats made again from its stored
        storyboard (its strikes count kept), then the report, saved. A game that can't be read keeps
        its old stats, so the page shows what it can."""
        pid = rec["id"]
        self.restating.add(pid)
        try:
            for sl in rec["slots"]:
                st = sl.get("stats")
                if sl.get("state") != "done" or not st or st.get("v", 1) >= STATS_V:
                    continue
                try:
                    new = game_stats(json.loads(gzip.decompress(self.store.read_bytes(f"playtest/g/{pid}-{sl['n']}.json.gz") or b"")), self.kinds, self.costs, rec.get("teams"))
                except (OSError, ValueError, EOFError, TypeError):
                    new = None
                if new:
                    if "strikes" in st:
                        new["strikes"] = st["strikes"]
                    sl["stats"] = new
            rec["report"] = report(rec, self.tnames)
            self._save(rec)
            self.log(f"playtest {pid}: stats made again (v{STATS_V})")
        finally:
            self.restating.discard(pid)

    def _limits(self):
        d = today(self.clock())
        if not self.limits or self.limits[0] != d:
            raw = self.store.read(f"playtest/limits/{d}.json")
            self.limits = (d, json.loads(raw) if raw else {"user": {}, "ip": {}})
        return self.limits[1]

    @staticmethod
    def ip_key(ip):
        return hashlib.sha256(("playtest:" + (ip or "")).encode()).hexdigest()[:16]

    def left_today(self, user_id):
        return max(0, DAILY - self._limits()["user"].get(str(user_id), 0))

    def signin_flag(self):
        """Whether requests are open: the store's playtest/signin.json says {"open": true} (set once the
        Twitch app has the callback registered; kept across deploys). Reread at most once a minute."""
        now = self.clock()
        if not hasattr(self, "_flag") or now - self._flag[0] > 60:
            try:
                v = bool(json.loads(self.store.read("playtest/signin.json") or "{}").get("open"))
            except (ValueError, AttributeError, OSError):
                v = False
            self._flag = (now, v)
        return self._flag[1]

    def waiting(self):
        """Users' playtests waiting to start (the Arena's scheduled sets never fill the queue)."""
        return sum(1 for r in self.recs.values() if r["status"] == "queued" and not background(r) and not r.get("chat"))

    def user_pending(self):
        """Whether any user's playtest has a game waiting to be claimed (idle playtests wait for none)."""
        return any(r["status"] in ("queued", "running") and not background(r) and not r.get("chat") and any(s["state"] == "pending" for s in r["slots"])
                   for r in self.recs.values())

    def stream_tag(self, game):
        """What a board of the stream's game `game` (an Arena feed game id) is when it plays a playtest's
        game: {"label", "id", "n", "map", "credits", "map_credit"?, "no_train"?, "idle"?}, else None. A
        user's featured game and an idle playtest's are; an Arena set's isn't (it is an Arena game). The
        relay stamps it on the board (app.Hub.set_exhibition), so the page, the market and the recaps know
        whatever the runner sent."""
        if game is None:
            return None
        g = str(game)
        hit = self._stream_games.get(g)
        if hit is False:
            return None   # known not to be a playtest's game
        if hit is None:
            for rec in list(self.recs.values()) + list(self.done_cache.values()):
                if rec.get("arena"):
                    continue
                for s in rec["slots"]:
                    sg = s.get("game") if rec.get("idle") else (rec["feature"].get("game") if s["n"] == 0 else None)
                    if sg is not None and str(sg) == g:
                        hit = (rec["id"], s["n"])
            if len(self._stream_games) > 2000:
                self._stream_games = {k: v for k, v in self._stream_games.items() if v}
            self._stream_games[g] = hit if hit is not None else False
            if hit is None:
                return None
        rec = self.recs.get(hit[0]) or self.done_cache.get(hit[0]) or self.get(hit[0])
        return stream_tag_of(rec, hit[1]) if rec else None

    async def add(self, rec):
        """A record made elsewhere (the Arena's scheduler), into the queue."""
        async with self.lock:
            if self._shut():
                return
            self.recs[rec["id"]] = rec
            await asyncio.get_running_loop().run_in_executor(None, self._save, rec)

    def luck_secret(self, luck_seed):
        """awbw-replay's MATCH_SECRET for a game: HMAC of its luck seed under the relay's private luck key
        (store playtest/luck_key, made once), so the same luck seed rolls the same luck on every run, while
        a bot that sees the public seed still can't compute a roll."""
        return int.from_bytes(self._keyed(f"battle-lab playtest luck v1\x00{int(luck_seed)}")[:8], "big")

    def seat_seeds(self, s):
        """A bot API bot's "botSeed" in a slot's game, by player: from the bot seed's tag and the seat, so that a bot on both
        seats has two, and a rerun with the same seeds gives each seat the same one. Keyed, since a plain hash of so small
        a seed is undone by trying them all."""
        return {p: self._keyed(f"battle-lab bot api seat seed v1\x00{bot_tag(slot_seeds(s)[1])}\x00{p}").hex()[:16] for p in (1, 2)}

    def _keyed(self, text):
        if not getattr(self, "_luck_key", None):
            k = (self.store.read("playtest/luck_key") or "").strip()
            if not k:
                k = secrets.token_hex(32)
                self.store.write("playtest/luck_key", k)
            self._luck_key = k
        return hmac.new(bytes.fromhex(self._luck_key), text.encode(), hashlib.sha256).digest()

    def self_run(self, rec):
        """Whether a seat's bot runs on its author's machine (a connect-mode bot Battle Lab doesn't operate
        itself, a bot API bot, or one no longer registered): that author could read the page mid-game, so those games'
        seeds wait until each is done."""
        for x in lineup_of(rec):
            if "outside" in x:
                e = self.bots.get(x["outside"]) if self.bots else None
                if not e or (e.get("mode") in ("connect", "session") and not e.get("operated")):
                    return True
        return False

    def public(self, rec):
        out = {k: rec.get(k) for k in ("id", "created", "map", "cos", "games", "status", "started", "finished", "error", "feature", "report", "bot", "credits")}
        if rec.get("teams"):
            out["teams"] = teams_of(rec)
        if out["bot"] and self.bots:
            out["bot"] = {**out["bot"], "games": self.bots.doc["played"].get(out["bot"]["name"], 0)}
        if out["report"] and ("captured" not in out["report"] or "all_days" not in (out["report"].get("series") or {})):   # a report kept from before "captured": made again from the games' stats
            out["report"] = report(rec, self.tnames)
        if out["report"] and "as" not in ((out["report"].get("bots") or {}).get("A") or {"as": 1}):   # ... from before each bot's wins by seat
            out["report"] = report(rec, self.tnames)
        if out["report"] and "strikes" in out["report"]:   # a report kept from before strikes went private
            out["report"] = {k: v for k, v in out["report"].items() if k != "strikes"}
        if out["report"] and out["report"].get("bots"):       # ours have the name they have now, which a kept report may not
            two = {k: x for k, x in zip("AB", lineup_of(rec)) if "house" in x}
            out["report"] = {**out["report"], "bots": {k: {**b, "label": label_of(two[k])} if k in two else b for k, b in out["report"]["bots"].items()}}
        out["lineup"] = [spec_public(x, credit_in(rec, x)) for x in lineup_of(rec)]
        for x in out["lineup"]:   # the AWBW username as the registry has it now (records keep the credit from their time)
            e = self.bots.get(x["name"]) if self.bots and x["kind"] == "outside" else None
            if e and e.get("awbw"):
                x["awbw"] = e["awbw"]
        out["rules"] = rules_of(rec)
        out["visibility"] = visibility_of(rec)
        out["by"] = (rec.get("by") or {}).get("login")
        out["caveat"] = CAVEAT if mirrored(rec) else MATCHUP_CAVEAT
        if rec.get("arena"):
            out["arena"] = {"source": (rec["arena"] or {}).get("source") if isinstance(rec["arena"], dict) else None}
        if rec.get("idle"):
            out["idle"] = {"label": IDLE_LABEL, "source": (rec["idle"] or {}).get("source") if isinstance(rec["idle"], dict) else None}
        if no_train_of(rec):
            out["no_train"] = True
        if rec.get("chat"):      # one game, whose luck the stream's page rolled: no seeds and no rerun
            out["chat"] = True
        early = not self.self_run(rec)
        out["slots"] = [{"n": s["n"], "state": s["state"], "by": s.get("by"), "swap": s["n"] % 2 == 1,
                         **({"arena_game": s["game"]} if background(rec) and s.get("game") else {}),
                         **({"cos": s["cos"]} if s.get("cos") and not s.get("step") and co_pick.choices(rec["cos"]) else {}),   # what "Bot's choice" came to
                         **({"live_day": s.get("live_day"), "live_odds": s.get("live_odds")} if s["state"] == "claimed" and s.get("live_day") else {}),
                         **({k: s["stats"].get(k) for k in ("winner", "day", "reason")} if s.get("stats") else {}),
                         **({"cuts": s["cuts"]} if s.get("cuts") and s["state"] in ("claimed", "done", "fault") else {}),   # turns that ended early: [{turn, day, seat}]
                         **({"fault": {**s["fault"], "text": self.fault_text(rec, s)}} if s.get("fault") else {}),
                         # Only once the game is over: a bot in a game still playing could read its rolls ahead.
                         # From the start when every seat is a bot Battle Lab runs; with a bot its author runs
                         # (self_run) only once the game is over, since its author could read the rolls ahead.
                         **({"seeds": dict(zip(("luck", "bot"), slot_seeds(s)))} if not background(rec) and not rec.get("chat") and (early or s["state"] in ("done", "fault")) else {})}
                        for s in rec["slots"]]
        if rec["status"] in ("queued", "running") and self.runner:
            why = list(dict.fromkeys(s["why"] for s in rec["slots"] if s.get("why")))
            if any(s["state"] == "pending" for s in rec["slots"]):
                why += [f"{OUTSIDE_NAMES.get(o, o)} is offline. Games wait up to an hour for it to come back." for o in self.session_bots(rec) if not self.runner.api.online(o)]
                for o in sorted(outside_of(rec)):
                    e = self.bots.get(o) if self.bots else None
                    nm, rated = e and (e.get("awbw") or e.get("label") or o), self.practice if e and not background(rec) else None
                    if rated and rated.finishing(o):
                        why.append(f"{nm} is finishing a rated game. Yours starts after it.")
                    elif rated and rated.first((o,)) == o:
                        why.append(f"{nm} plays a rated game next. Yours starts after it.")
                    elif e and self.playing(o) >= self.at_once(e):
                        k = self.at_once(e)
                        why.append(f"{e.get('awbw') or e.get('label') or o} plays {k} game{'s' if k > 1 else ''} at a time on Battle Lab. The rest wait here until one ends.")
                if self.cloud.waits(rec):
                    why.append("Battle Lab is busy: games with this bot take turns until the 1st of next month. Yours will be played, but the wait may be long.")
            if why:
                out["notice"] = " ".join(why)
        if rec["status"] == "queued":
            ahead = [r for r in self.recs.values() if r["status"] in ("queued", "running") and r["created"] < rec["created"]
                     and (background(rec) or not background(r))]   # the relay's own sets never stand ahead of a user's
            out["queue_place"] = len(ahead) + 1
        if rec["status"] in ("queued", "running") and big_run(rec) and self.budget and not self.budget.open():
            out["budget_wait"] = self.budget.public()["resets"]   # big runs wait for next month's compute
        return out

    @staticmethod
    def _seat_ok(rec, seat):
        return str(seat) in {str(i + 1) for i in range(len(teams_of(rec or {})))}

    @staticmethod
    def fault_text(rec, s):
        """A stopped game's reason: "JakeMan made an illegal move on day 12"."""
        f = s["fault"]
        return f"{label_of(seat_spec(rec, s['n'], f['seat']))} {FAULT_KINDS[f['kind']]}" + (f" on day {f['day']}" if f.get("day") else "")

    # maps ----------------------------------------------------------------
    def measure(self, mid, m):
        """Keeps a map's size. Gives its longest side."""
        self.sizes[mid] = (len(m["Terrain Map"]), len(m["Terrain Map"][0]))
        return max(self.sizes[mid])

    def none_fits(self, pool, side, area=MAX_AREA):
        """Whether every map of a pool is too big for a bot that plays up to `side` tiles a side and `area` in all. Not while no size is known."""
        known = [self.sizes[i] for i in pool if i in self.sizes]
        return bool(known) and all(max(x) > side or x[0] * x[1] > area for x in known)

    @staticmethod
    def map_version(m):
        """A short hash of a map_info: the version a playtest keeps."""
        return hashlib.sha256(json.dumps(m, sort_keys=True, separators=(",", ":")).encode()).hexdigest()[:12]

    def kept_map(self, mid):
        """(map_info, version) of the newest copy kept for map mid, without asking AWBW: the playtests'
        copy, else the replay page's (version None). (None, None) if neither."""
        try:
            ptr = json.loads(self.store.read(f"playtest/maps/{mid}.json") or "null")
            raw = ptr and self.store.read(f"playtest/maps/{mid}/{ptr['v']}.json")
            if raw:
                return json.loads(raw), ptr["v"]
            raw = self.store.read(f"awbw/maps/{mid}.json")
            m = json.loads(raw) if raw else None
        except (ValueError, KeyError, TypeError):
            return None, None
        return (m, None) if isinstance(m, dict) and m.get("Terrain Map") else (None, None)

    def map_of(self, rec):
        """The map_info a playtest plays: the version it was asked on, else (older records) the kept copy."""
        mid, v = rec["map"]["id"], rec["map"].get("v")
        if rec["map"].get("gen"):   # a generated map (server/idle_playtests.py): no AWBW id
            raw = self.store.read(f"playtest/gen/{rec['map']['gen']}.json")
            return (json.loads(raw) or {}).get("map_info") if raw else None
        raw = (v and self.store.read(f"playtest/maps/{mid}/{v}.json")) or self.store.read(f"awbw/maps/{mid}.json")
        return json.loads(raw) if raw else None

    def original_map(self, src):
        """(map_info, version) playtest src was asked on; the map_info is None when that version isn't kept. Blocking."""
        mid, v = src["map"]["id"], src["map"].get("v")
        raw = v and self.store.read(f"playtest/maps/{mid}/{v}.json")
        if raw:
            return json.loads(raw), v
        raw = self.store.read(f"awbw/maps/{mid}.json")   # what a record without a version played (map_of)
        m = json.loads(raw) if raw else None
        have = self.map_version(m) if m else None
        return (m, have) if m and v in (None, have) else (None, v)

    def keep_version(self, mid, m, v):
        if not self.store.read(f"playtest/maps/{mid}/{v}.json"):
            self.store.write(f"playtest/maps/{mid}/{v}.json", json.dumps(m))

    def repeats(self, user, pid, mid):
        """The playtest `pid` a request for map mid repeats, if this user may see it. Blocking."""
        src = self.get(pid) if isinstance(pid, str) and ID.match(pid) else None
        ok = src and not src.get("arena") and may_see(src, user, operator=(user or {}).get("id") == "operator")
        return src if ok and src["map"].get("id") == mid else None

    def rerun_note(self, rec):
        """{"id"?} when a rerun played another version of the map than the playtest it repeats, else None.
        The id only of a public playtest: an unlisted one's is its link. Blocking."""
        src = self.get(rec["rerun_of"]) if rec.get("rerun_of") else None
        if not src or src["map"].get("id") != rec["map"].get("id"):
            return None
        (a, va), (b, vb) = self.original_map(src), self.original_map(rec)
        if same_board(a, b) if a and b else va == vb:
            return None
        return {"id": src["id"]} if visibility_of(src) == "public" else {}

    async def map_info(self, mid):
        """(map_info, version) of AWBW map mid, current to within MAP_FRESH: a copy that old is
        reused, an older one is fetched again (once; the copy stands in if AWBW doesn't answer)."""
        loop = asyncio.get_running_loop()
        async with self.map_lock:
            ptr = await loop.run_in_executor(None, self.store.read, f"playtest/maps/{mid}.json")
            try:
                at = float(json.loads(ptr)["at"]) if ptr else None
            except (ValueError, KeyError, TypeError):
                at = None
            kept, v = await loop.run_in_executor(None, self.kept_map, mid)
            if kept and at is not None and self.clock() - at < MAP_FRESH:
                return kept, v
            fail = self.map_fail.get(mid)
            if fail and fail[0] > self.clock():
                if kept:
                    return kept, v or self.map_version(kept)
                raise ValueError(fail[1])
            m = await self.fetch_map(mid) if self.fetch_map else None
            if not (m or {}).get("Terrain Map"):
                msg = "Battle Lab couldn't get that map from AWBW. Check the link, or try again later."
                self.map_fail[mid] = (self.clock() + MAP_FAIL_FOR, msg)
                if kept:
                    return kept, v or self.map_version(kept)
                raise ValueError(msg)
            v = self.map_version(m)
            def keep():
                self.keep_version(mid, m, v)
                if not self.store.read(f"awbw/maps/{mid}.json"):   # the replay page's copy: never replaced
                    self.store.write(f"awbw/maps/{mid}.json", json.dumps(m))
                self.store.write(f"playtest/maps/{mid}.json", json.dumps({"v": v, "at": self.clock()}))
            await loop.run_in_executor(None, keep)
            return m, v

    def map_check(self, m):
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
            json.dump(m, f)
            path = f.name
        try:
            out = subprocess.run([self.bin, "--map-check", path], capture_output=True, text=True, timeout=30)
            return json.loads(out.stdout) if out.returncode == 0 else None
        except (OSError, ValueError, subprocess.TimeoutExpired):
            return None
        finally:
            os.unlink(path)

    async def checked(self, mid, m, v=None):
        """map_check's answer for version v of map mid (its JSON m), kept for this process: the form asks on every edit."""
        key = (mid, v or self.map_version(m))
        if key not in self.checks:
            if len(self.checks) > 500:
                self.checks.clear()
            self.checks[key] = await asyncio.get_running_loop().run_in_executor(None, self.map_check, m)
        return self.checks[key]

    # requests ------------------------------------------------------------
    async def create(self, user, ip, body):
        """(record, None) or (None, (status, message))."""
        if not isinstance(body, dict):
            return None, (400, "Bad request.")
        if body.get("rerun"):
            body, why = self.rerun_body(user, body)
            if why:
                return None, (400 if why != "No such playtest." else 404, why)
        mid = map_id_of(body.get("map"))
        if not mid:
            return None, (400, "Paste an AWBW map link (prevmaps.php?maps_id=…) or a map number.")
        version = body.get("map_version") or "original"
        if version not in ("original", "latest"):
            return None, (400, 'map_version: "original" or "latest".')
        src = await asyncio.get_running_loop().run_in_executor(None, self.repeats, user, body.get("rerun") or body.get("rerun_of"), mid)
        # The two bots: "bots": [A, B] (each a HOUSE_BOTS id or a registered bot's name), or "bot": X
        # for X on both seats, or nothing: the search AI on both.
        pick = body.get("bots")
        if pick is None:
            pick = [body.get("bot") or DEFAULT_BOT] * 2
        if not (isinstance(pick, list) and len(pick) == 2 and all(isinstance(x, str) and x for x in pick)):
            return None, (400, "Pick a bot for each seat.")
        import bot_api, playtest_bots
        op = user["id"] == "operator"   # the operator's test playtests (worker token): any variant, no daily limits
        lineup = []
        for x in map(playtest_bots.bot_id, pick):
            if x in FLAKBOTS:
                f = FLAKBOTS[x]
                if x != FLAKBOT and not op and not (f.get("on", True) and self.plays(f["variant"])):
                    return None, (503, f"{f['name']} isn't available right now. Try again later.")
                lineup.append({"house": FLAKBOT, "variant": f["variant"], "name": f["name"]})
            elif x in OPEN_BOTS or x in HOME_BOTS or x in HOUSE_BOTS and x != CHAT and op:   # the other variants, and a home bot that is off: the operator only
                if not op and not self.offers(x):
                    return None, (503, f"{HOUSE_BOTS[x]['label']} isn't available right now. Try again later.")
                lineup.append({"house": x})
            elif self.bots and self.bots.get(x) and (not playtest_bots.closed(self.bots.get(x)) or op or self._owns(user, x)):
                lineup.append({"outside": x})
            elif self.bots and self.bots.get(x) and not self.bots.get(x).get("hidden"):
                e = self.bots.get(x)
                return None, (403, f"Only its author can playtest {e.get('awbw') or e.get('label') or x}.")
            else:
                return None, (400, "No such bot.")
        outs = sorted({x["outside"] for x in lineup if "outside" in x})
        unseen = any(self.bots.get(o).get("hidden") for o in outs)
        if len(outs) > 1 and not op and not self.plays(OUTSIDE, OUTSIDE2):
            return None, (503, "These two bots can't play each other right now. Try again later.")
        bot = outs[0] if outs and lineup[0] == lineup[1] else None   # an outside bot on both seats: the relay's HostedRunner
        # A run's free games and its price above them: an outside bot's own (its registry entry), else 8 and 1 a game.
        free, rate = playtest_bots.pricing([self.bots.get(o) if self.bots else None for o in outs])
        games = body.get("games", 4)
        if isinstance(games, str) and games.isdigit():
            games = int(games)
        big = not isinstance(games, bool) and games in BIG_GAMES and self.credits is not None
        if isinstance(games, bool) or (games not in GAMES and not big):
            return None, (400, "A playtest is 2, 4, 6 or 8 games" + (", or 10 to 100 (even) with credits." if self.credits else "."))
        charge = playtest_bots.credit_cost(games, free, rate) if big else 0
        seeds = seeds_in(body.get("seeds"), games)
        if isinstance(seeds, str):
            return None, (400, seeds)
        seeds = seeds or [(secrets.randbelow(SEED_MAX), secrets.randbelow(SEED_MAX)) for _ in range(games)]
        if charge and self.credits.balance(user["login"]) < charge and user["id"] != "operator":
            return None, (402, f"{games} games take {charge} credits ({playtest_bots.rate_text(rate)} above {free}); you have {self.credits.balance(user['login'])}.")
        houses = [variant_of(x) for x in lineup if "house" in x]
        for h in sorted(home_of(lineup)):
            most, nm = HOUSE_BOTS[h]["max_games"], HOUSE_BOTS[h]["label"]
            if games > most:
                return None, (400, f"{nm} plays up to {most} games a playtest.")
            if not self.cloud.can(lineup):
                return None, (400, f"{nm} can't play that bot right now.")
            if not self.cloud.home_room(games) or not self.cloud.bot_room(h, games):
                return None, (503, f"{nm}'s games for this month are used up. They start again on the 1st (UTC)." if self.cloud.home_spent(games) or self.cloud.bot_spent(h, games) else
                              f"{nm} has as many playtests waiting as it can take. Try again in a few minutes.")
        n = cost(games)
        cos = body.get("cos") or ["Andy", "Andy"]
        if not (isinstance(cos, str) and cos in self.cos) and not (isinstance(cos, list) and cos and all(isinstance(c, str) and (c in self.cos or co_pick.tier_of(c) is not None) for c in cos)):
            return None, (400, "Pick a CO for each side from the list.")
        picked = src and all(s.get("cos") for s in src["slots"])     # a rerun has the COs its games were played with
        if co_pick.choices(cos) and not self.tiers and not picked:
            return None, (400, "Bot's choice isn't available right now. Pick a CO for each side.")
        vis = body.get("visibility")
        if vis is None:   # the operator's test playtests default to unlisted
            vis = "unlisted" if body.get("feature", True) is False or user["id"] == "operator" else "public"
        if vis not in VISIBILITY:
            return None, (400, "Visibility is public, unlisted or private.")
        if unseen and vis == "public":
            vis = "unlisted"        # a hidden bot's name stays off the lists
        feature_ok = vis == "public"
        funds = body.get("funds", 1000)
        if isinstance(funds, str) and funds.isdigit():
            funds = int(funds)
        if isinstance(funds, bool) or funds not in FUNDS:
            return None, (400, "Funds per property is one of " + ", ".join(f"{f:,}" for f in FUNDS) + ".")
        fog = body.get("fog", False)
        if not isinstance(fog, bool):
            return None, (400, "Fog is on or off.")
        session = any((self.bots.get(o) or {}).get("mode") == "session" for o in outs)
        banned = unit_list(body.get("banned", list(bot_api.BANS) if session else DEFAULT_BANS))
        if session and banned is not None and not op:
            banned = unit_list([*banned, *bot_api.BANS])
        if banned is None:
            return None, (400, "Unknown unit in the bans.")
        if len(banned) == len(UNITS):
            return None, (400, "Leave at least one unit unbanned.")
        lab = body.get("lab_units")
        if lab is not None and unit_list(lab) is None:
            return None, (400, "Unknown unit in the Lab units.")
        named = {variant_of(x): label_of(x) for x in lineup if "house" in x}
        for h in houses:
            why = house_refusal(h, {"funds": funds, "fog": fog, "banned": DEFAULT_BANS, "lab_units": []}, name=named[h])
            if why:
                return None, (400, why)
        if not (len(houses) == 2 and set(houses) == {"search"} and lineup[0] == lineup[1]):
            feature_ok = False   # the stream plays the search AI on both seats only
        if body.get("seeds") not in (None, "", [], [None, None]):
            feature_ok = False   # the stream's game plays at its own pace and wouldn't replay: seeded runs stay offline
        async with self.lock:
            lim = self._limits()
            used = lim["user"].get(str(user["id"]), 0)
            if not op and used >= DAILY:
                return None, (429, f"You've asked for {DAILY} playtests today. Come back tomorrow (UTC).")
            if not op and used + n > DAILY:
                return None, (429, f"{games} games count as {n} playtests and you have {DAILY - used} left today. Pick 4 or fewer.")
            if not op and lim["ip"].get(self.ip_key(ip), 0) >= IP_DAILY:
                return None, (429, "Too many playtests from this address today. Come back tomorrow (UTC).")
            if self.waiting() >= QUEUE_CAP:
                return None, (503, f"The queue is full ({QUEUE_CAP}). Try again later.")
            why = None if op or not session else self.session_refusal(outs, games)
            if not why and any((self.bots.get(o) or {}).get("mode") == "module" for o in outs) and not (self.runner and self.runner.modules.open()):
                why = 503, MODULES_CLOSED
            if why:
                return None, why
        m = None
        if src and version == "original":   # the same map, whatever its author has done to it since
            m, mv = await asyncio.get_running_loop().run_in_executor(None, self.original_map, src)
            if m:
                await asyncio.get_running_loop().run_in_executor(None, self.keep_version, mid, m, mv)
        if not m:
            try:
                m, mv = await self.map_info(mid)
            except ValueError as e:
                return None, (502, str(e))
        check = await self.checked(mid, m, mv)
        why = policy(check, teams=op or self.plays("teams"))
        if why:
            return None, (422, why)
        players = len(check["armies"])
        if isinstance(cos, str) or (players > 2 and not body.get("cos")):
            cos = [cos if isinstance(cos, str) else cos[0]] * players
        if len(cos) != players:
            return None, (400, f"Pick a CO for each of the map's {players} players.")
        teams = None
        if players > 2:
            teams = suggest_teams(m, check["armies"], self.terrain) if body.get("teams") is None else teams_in(body["teams"], players)
            if not teams:
                return None, (400, f"Put each of the {players} players on a side, with two sides at least.")
            if len(set(teams)) > 2 and lineup[0] != lineup[1]:
                return None, (400, "With more than two sides, one bot plays them all.")
            for o in outs:   # the registered bots take 1v1 games only
                e = self.bots.get(o)
                return None, (422, f"{e.get('awbw') or e.get('label') or e['name']} plays 1v1 only; this map has {players} players.")
            if not op and not self.plays(*houses):   # FlakBot too: a team game is the VM worker's
                return None, (503, "Playtests of more than two players aren't available right now. Try again later.")
            feature_ok = False
        lab = unit_list(lab) if lab is not None and has_lab(m, self.kinds) else []   # only on a map with a Lab
        for h in houses:
            why = house_refusal(h, {"funds": funds, "fog": fog, "banned": banned, "lab_units": lab}, (check["width"], check["height"]), players, len(set(teams or "12")),
                                ghosts(m, check["armies"], self.kinds), named[h])
            if why:
                return None, (400, why)
        if teams and not op:
            each = team_minutes(houses, players, check["width"] * check["height"])
            if each * games > SET_MINUTES:
                fit = [g for g in GAMES if g * each <= SET_MINUTES]
                return None, (400, f"{games} games here would take about {each * games / 60:.0f} hours; the limit is {SET_MINUTES // 60}. "
                              + (f"Pick {fit[-1]} games or a faster bot." if fit else "Pick a faster bot."))
        entries = [self.bots.get(o) for o in outs]
        for entry in entries:
            why = playtest_bots.refusal(entry, {"funds": funds, "fog": fog}, (check["width"], check["height"]), [c for c in cos if co_pick.tier_of(c) is None])
            if why:
                return None, (422, why)
        why = None if picked else self.choice_refusal(cos, players, lineup, {"funds": funds, "fog": fog})
        if why:
            return None, (400, why)
        async with self.lock:
            if self._shut():
                return None, (503, "Battle Lab is restarting. Try again in a minute.")
            lim = self._limits()
            if (not op and lim["user"].get(str(user["id"]), 0) + n > DAILY) or self.waiting() >= QUEUE_CAP:
                return None, (429, "Limit reached. Try again later.")
            if charge and user["id"] != "operator" and self.credits.spend(user["login"], charge, f"{games} games on map {mid}") is None:
                return None, (402, f"{games} games take {charge} credits; you don't have enough.")
            lim["user"][str(user["id"])] = lim["user"].get(str(user["id"]), 0) + n
            k = self.ip_key(ip)
            lim["ip"][k] = lim["ip"].get(k, 0) + n
            now = int(self.clock())
            rec = {"id": secrets.token_hex(5), "created": now, "status": "queued", "games": games, "cos": cos,
                   "rules": {"funds": funds, "fog": fog, "banned": banned, "lab_units": lab}, "visibility": vis,
                   "map": {"id": mid, "v": mv, "name": str(m.get("Name") or f"Map {mid}")[:80], "author": str(m.get("Author") or "")[:40] or None,
                           "width": check["width"], "height": check["height"],
                           "armies": [{"code": a["code"], "country": a["country"]} for a in check["armies"]]},
                   "by": {"twitch_id": str(user["id"]), "login": str(user["login"])[:40]},
                   "slots": [{"n": n, "state": "pending", "by": None, "at": None, "tries": 0, "seed": seeds[n][0], "bot_seed": seeds[n][1]}
                             for n in range(games)],
                   "feature": {"state": "waiting" if feature_ok else "off", "game": None}, "started": None, "finished": None, "error": None, "report": None}
            # The requester's own choice (public), kept apart from whether this set's lineup can be
            # featured: the Arena's scheduler (server/arena_schedule.py) plays only maps marked so.
            rec["featurable"] = vis == "public" and not teams
            if teams:
                rec["teams"] = teams
            rec["lineup"] = lineup
            if src:
                rec["rerun_of"] = src["id"]
                for s, was in zip(rec["slots"], src["slots"]):
                    if was.get("cos"):
                        s["cos"] = list(was["cos"])
            for k, entry in zip(("bot",) if bot else ("outside", "outside2"), entries):
                rec[k] = playtest_bots.credit_of(entry)
            if no_train_of(rec):
                rec["no_train"] = True
            if charge and user["id"] != "operator":
                rec["credits"] = charge
            if free != FREE_GAMES or rate != 1:
                rec["pricing"] = {"free_games": free, "credit_per_game": rate}
            self.recs[rec["id"]] = rec
            loop = asyncio.get_running_loop()
            await loop.run_in_executor(None, self._save, rec)
            await loop.run_in_executor(None, self.store.write, f"playtest/limits/{self.limits[0]}.json", json.dumps(lim))
        self.log(f"playtest {rec['id']}: {rec['map']['name']} ({mid}) for {rec['by']['login']}, {games} games, {funds} funds{', fog' if fog else ''}"
                 + ", " + " vs ".join(label_of(x) for x in lineup) + (f", {charge} credits" if charge else ""))
        return rec, None

    def rerun_body(self, user, body):
        """POST /playtest/api/new {"rerun": ID}: a new playtest of a finished one's map, rules, lineup and
        every game's seeds (its games replay move for move); "visibility" may be given, else the source's.
        (body, None) or (None, why)."""
        src = self.recs.get(str(body["rerun"])) or self.get(str(body["rerun"]))
        if not src or not may_see(src, user, operator=user["id"] == "operator"):
            return None, "No such playtest."
        if src.get("arena"):
            return None, "Arena games can't be rerun with their seeds."
        if src.get("idle"):
            return None, "Idle playtests can't be rerun."
        if src.get("status") not in ("done", "failed") or any(s["state"] not in ("done", "failed", "fault") for s in src["slots"]):
            return None, "That playtest isn't finished yet."
        pick = []
        for x in lineup_of(src):
            pick.append(flakbot_id(x) if x.get("house") == FLAKBOT else x.get("house") or x.get("outside"))
        r = rules_of(src)
        return {"map": src["map"]["id"], "games": len(src["slots"]), "cos": src["cos"], "bots": pick, **({"teams": src["teams"]} if src.get("teams") else {}),
                "funds": r["funds"], "fog": r["fog"], "banned": r["banned"], "lab_units": r["lab_units"],
                "visibility": body.get("visibility") or visibility_of(src), "rerun": src["id"], "map_version": body.get("map_version"),
                "seeds": [list(slot_seeds(s)) for s in src["slots"]]}, None

    def _expire(self, now):
        for rec in self.recs.values():
            for s in rec["slots"]:
                ttl = CLAIM_TTL.get(s.get("by"), 5400)
                if s.get("by") in ("offline", "cloudrun", "stream", CHAT) and outside_of(rec):
                    ttl = min(ttl, OUTSIDE_SLOW_TTL if s["by"] == "stream" or rec.get("teams") else OUTSIDE_TTL)
                if s["state"] == "claimed" and now - max(s.get("at") or 0, s.get("heard") or 0) > ttl:
                    s["tries"] += 1
                    if s.get("by") == "stream" and not background(rec):
                        rec["feature"]["state"] = "offline"
                    self.cloud.ended(rec, s, failed=True)
                    s.update(state="pending" if s["tries"] < TRIES else "failed", by=None, at=None)
                    self._finish_if_done(rec)

    def _job(self, rec, s, featured):
        return {"id": rec["id"], "n": s["n"], "map": self.map_of(rec), "name": rec["map"]["name"],
                "maps_id": rec["map"]["id"], "cos": s.get("cos") or rec["cos"], "seed": s["seed"], "bot_seed": slot_seeds(s)[1], "max_days": rec.get("max_days") or MAX_DAYS,
                "swap": s["n"] % 2 == 1, "featured": featured, **rules_of(rec),
                **({"teams": teams_of(rec)} if rec.get("teams") else {}),
                **({"arena": True, "map_author": rec["map"].get("author")} if rec.get("arena") else {}),
                **({"no_train": True} if no_train_of(rec) else {}),
                **({"idle": True, "map_author": rec["map"].get("author"), "map_credit": rec["map"].get("credit"),
                    "map_gen": rec["map"].get("gen"),
                    "credits": stream_tag_of(rec, s["n"])["credits"]} if rec.get("idle") else {}),
                "lineup": [spec_public(x, job=True) for x in lineup_of(rec)],
                **({"bot": brain_of(rec)} if brain_of(rec) else {})}

    # COs a bot picks ------------------------------------------------------
    def _picks(self, rec, n, i):
        """Whether player i + 1 of game n is a bot of the bot API, which goes through the CO step."""
        o = seat_spec(rec, n, i + 1).get("outside") if len(teams_of(rec)) == 2 else None
        return bool(o) and ((self.bots.get(o) if self.bots else None) or {}).get("mode") == "session"     # None: deleted since

    def offer_of(self, co, rules, names):
        """The COs on offer for one of a playtest's "cos": those of a "Bot's choice" that each of these bots plays, else the CO itself."""
        tier = co_pick.tier_of(co)
        if tier is None:
            return [co]
        out = co_pick.offered(self.tiers, tier, rules, self.cos) if self.tiers else []
        for o in names:
            only = ((self.bots.get(o) if self.bots else None) or {}).get("rules", {}).get("cos")
            out = out if only is None else [c for c in out if c in only]
        return out

    def choice_refusal(self, cos, players, lineup, rules):
        """Why these COs' "Bot's choice" can't be played by this lineup, or None."""
        at = co_pick.choices(cos)
        if not at:
            return None
        api = [x["outside"] for x in lineup if "outside" in x and (self.bots.get(x["outside"]) or {}).get("mode") == "session"]
        if players != 2 or not api:
            return "Bot's choice is for 1v1 games with a bot that uses the bot API. Pick a CO for each side."
        if len(at) == 2 and len(api) < 2:
            return "With one bot API bot, only one side can be Bot's choice."
        for i in at:
            for o in dict.fromkeys(api):
                if not self.offer_of(cos[i], rules, [o] if len(api) == 2 else outside_names(lineup)):
                    return f"{label_of(next(x for x in lineup if x.get('outside') == o))} plays none of the COs in Tier {co_pick.tier_of(cos[i])} or weaker."
        return None

    def _waits_for_pick(self, rec, s):
        """Whether a game waits for the CO its pair's other game will have: ours, on a side left to the other bot. In a pair where both pick, the second waits for the first's."""
        if s.get("cos") or (s["n"] % 2 == 0 if self._each_picks(rec) else not any(not self._picks(rec, s["n"], i) for i in co_pick.choices(rec.get("cos") or []))):
            return False
        pair = next((x for x in rec["slots"] if x["n"] == s["n"] ^ 1), None)
        return bool(pair) and not pair.get("cos") and pair["state"] in ("pending", "claimed")

    @staticmethod
    def _each_picks(rec):
        """Whether both bots pick a CO, in the first game: a rated pair for a tier (server/practice.py). The second has the same COs by seat, so each bot plays the other's pick. Anywhere else, ours has the CO that the other bot picked on that side."""
        return bool((rec.get("ladder") or {}).get("picks"))

    def own_pick(self, rec, s, i):
        """(CO, offer) of player i + 1 in such a set, which takes no part in the CO step: one of ours picks by the operator's list, one that can't be asked by its owner's, and without either it's a drawn one."""
        offer = self.offer_of(rec["cos"][i], rules_of(rec), outside_names(lineup_of(rec))) or [co_pick.DEFAULT]       # in the second game the other bot plays it
        o = seat_spec(rec, s["n"], i + 1).get("outside")
        order = self.practice.order_of(o) if self.practice else []
        return co_pick.preferred(order, offer) or self.spare_of(rec, s, i, offer), offer

    def spare_of(self, rec, s, i, offer):
        return co_pick.drawn(self.tiers, rules_of(rec), offer, f"{s['seed']}/{i + 1}")

    def _begin_step(self, rec, s):
        """A game with a bot of the bot API was claimed: its CO step runs until the job is handed out (started)."""
        if not self.runner or not any(self._picks(rec, s["n"], i) for i in range(len(teams_of(rec)))):
            return
        s["step"] = 1       # not handed out yet: a relay that takes over puts it back in the queue
        self._steps[(rec["id"], s["n"])] = asyncio.ensure_future(self._co_step(rec, s, s["at"]))

    async def _co_step(self, rec, s, at):
        import playtest_bots
        pid, n, r, loop = rec["id"], s["n"], rules_of(rec), asyncio.get_running_loop()
        names = outside_names(lineup_of(rec))
        pair = next((x for x in rec["slots"] if x["n"] == n ^ 1), {})
        bots, cos, spare, hidden = {}, {}, {}, {}
        for i, co in enumerate(rec["cos"]):
            own = seat_spec(rec, n, i + 1).get("outside")
            offer = [s["cos"][i]] if s.get("cos") else self.offer_of(co, r, [own] if len(self.session_bots(rec)) == 2 and not self._each_picks(rec) else names) or [co_pick.DEFAULT]
            if self._picks(rec, n, i):
                bots[i + 1] = (self.bots.get(own), self.session_ctx(rec, s), offer)
                spare[i + 1] = self.spare_of(rec, s, i, offer)
            elif self._each_picks(rec) and not s.get("cos"):
                hidden[i + 1] = self.own_pick(rec, s, i)
            else:
                cos[i + 1] = offer[0] if len(offer) == 1 else (pair.get("cos") or {i: co_pick.default(offer)})[i]
        m = await loop.run_in_executor(None, self.map_of, rec)
        def position(got):
            return playtest_bots.start_turn(m, rec["map"].get("armies") or [], [got[1], got[2]], r["funds"], self.runner.terrain, self.runner.units, self.runner.co_table)
        got = await self.runner.api.setup(bots, cos, position, stop=self.closing.is_set, spare=spare, hidden=hidden)
        async with self.lock:
            if self.opened.is_set() and s["state"] == "claimed" and s.get("at") == at:
                s["cos"] = [got[1], got[2]]
                s.pop("step", None)
                await loop.run_in_executor(None, self._save, rec)

    async def started(self, pid, n):
        """Whether game n may be handed to its player: once its CO step, if it has one, is over."""
        step = self._steps.get((pid, n))
        if step:
            try:
                await asyncio.shield(step)
            except Exception as e:
                self.log(f"playtest {pid}: game {n}: the CO step failed: {type(e).__name__}: {str(e)[:200]}")
            if self._steps.get((pid, n)) is step:
                self._steps.pop((pid, n))
        rec = self.recs.get(pid)
        s = rec["slots"][n] if rec and 0 <= n < len(rec["slots"]) else {}
        if s.get("step") and s["state"] == "claimed" and self.opened.is_set():
            await self.hand_back(pid, [n])
        return s.get("state") == "claimed" and not s.get("step")

    async def handed(self, job):
        """A job claim() gave out, once its game may start: with the COs it is played with. None when it isn't to be played after all."""
        if not job or not self._steps.get((job["id"], job["n"])):
            return job
        return await self.job_of(job["id"], job["n"])

    async def job_of(self, pid, n):
        """The job of game n, if it is claimed (a runner elsewhere fetching what the dispatcher claimed)."""
        rec = self.recs.get(pid)
        if rec and 0 <= n < len(rec["slots"]) and rec["slots"][n].get("step") and (pid, n) not in self._steps:   # claimed by the relay before this one
            self._begin_step(rec, rec["slots"][n])
        if not await self.started(pid, n):
            return None
        async with self.lock:
            rec = self.recs.get(pid)
            s = rec["slots"][n] if rec and 0 <= n < len(rec["slots"]) else None
            if not s or s["state"] != "claimed":
                return None
            return await asyncio.get_running_loop().run_in_executor(None, self._job, rec, s, s.get("by") == "stream")

    def has_pending(self, bot=None):
        """Whether a game of a playtest for this bot (None: the built-in one) waits to be claimed."""
        return any((r.get("bot") or {}).get("name") == bot and any(s["state"] == "pending" for s in r["slots"])
                   for r in self.recs.values() if r["status"] in ("queued", "running"))

    async def hand_back(self, pid, ns):
        """Claimed games that never started go back in the queue, as if nobody had taken them."""
        async with self.lock:
            rec = self.recs.get(pid)
            if not rec or not self.opened.is_set():
                return
            for s in rec["slots"]:
                if s["n"] in ns and s["state"] == "claimed":
                    s.update(state="pending", by=None, at=None)
                    for o in outside_of(rec):
                        if self.bots and not rec.get("ladder"):
                            await asyncio.get_running_loop().run_in_executor(None, self.bots.uncount_game, o)
            await asyncio.get_running_loop().run_in_executor(None, self._save, rec)

    async def release(self, worker):
        """Games claimed by `worker` go back in the queue (a worker that restarted lost them)."""
        async with self.lock:
            if not self.opened.is_set():
                return
            for rec in list(self.recs.values()):
                changed = False
                for s in rec["slots"]:
                    if s["state"] == "claimed" and s.get("by") == worker:
                        s.update(state="pending", by=None, at=None)
                        changed = True
                if changed:
                    await asyncio.get_running_loop().run_in_executor(None, self._save, rec)

    def _uncount(self, rec, begun):
        """A cancelled playtest counts toward its requester's day as one of the games that were started (begun), or not at
        all. An account gets DAILY back a day at most, and the address's count (a backstop) stays, so that asking and
        cancelling can't go on without end. Whether the day's counts changed."""
        who = str((rec.get("by") or {}).get("twitch_id"))
        if background(rec) or who == "operator" or today(rec["created"]) != today(self.clock()):
            return False
        lim = self._limits()
        given = lim.setdefault("back", {})
        back = min(cost(rec["games"]) - (cost(begun) if begun else 0), DAILY - given.get(who, 0), lim["user"].get(who, 0))
        if back <= 0:
            return False
        lim["user"][who] -= back
        given[who] = given.get(who, 0) + back
        return True

    def _refund(self, rec, used=None):
        """Credits back for a big run's games that weren't played (at most what it cost). used: the games paid for, when
        not only those played to the end."""
        paid = rec.get("credits") or 0
        if not paid or rec.get("refunded") is not None or not self.credits:
            return
        rate = (rec.get("pricing") or {}).get("credit_per_game", 1)
        used = sum(1 for s in rec["slots"] if s["state"] == "done") if used is None else used
        back = min(paid, int((len(rec["slots"]) - used) * rate))
        rec["refunded"] = back
        if back:
            self.credits.refund((rec.get("by") or {}).get("login"), back, f"playtest {rec['id']}: {back} games not played")

    async def claim(self, worker, game=None, rules=(), bot=None, bots=None, arena=False, avoid=(), idle=False, save=True):
        """save: False when the caller claims several and then calls claimed(), which writes them down together.
        rules: the options the worker can play ("funds", "fog"); a playtest needing others waits for
        a worker that can (a worker from before the options sends none and gets standard ones only).
        bot: the hosted bot the worker plays (worker "hosted"); every other worker plays in-house bots,
        bots (HOUSE_BOTS variant ids; None: the search AI only, as workers from before the choice), and gets
        only playtests of one of them. Big runs come after every smaller playtest, and wait while the
        month's compute estimate is past its cap.
        arena: the stream (the Arena runner) also plays the Arena's scheduled sets (rec["arena"],
        server/arena_schedule.py), after every user's featured game; nobody else ever gets them, so
        they never hold up a user's playtest. avoid: AWBW map ids the Arena played just now.
        idle: the stream asks for an idle playtest's game (rec["idle"], server/idle_playtests.py) and
        nothing else: given only while no user's playtest has a game waiting, the month's compute
        lasts, and each outside seat's bot keeps idle_reserve free for users (games at once, games today)."""
        caps = set(bots if bots is not None else ("search",))
        house = caps & set(HOUSE_BOTS)
        can_outside = (2 if OUTSIDE2 in caps else 1) if OUTSIDE in caps and worker in ("offline", "cloudrun", "stream") else 0   # outside seats it plays in a game
        if worker == "offline" and bots is not None and self.worker_seen(caps | ({"teams"} & set(rules or ()))):
            await asyncio.get_running_loop().run_in_executor(None, self._keep_worker)
        avoid = {str(x) for x in avoid or ()}
        if idle and worker == "stream":
            self.stream_bots = set(house)
        async with self.lock:
            if not self.opened.is_set():
                return None
            now = int(self.clock())
            self._expire(now)
            order = sorted((r for r in self.recs.values() if r["status"] in ("queued", "running")),
                           key=lambda r: (place(r), big_run(r),
                                          sum(1 for s in r["slots"] if s["state"] != "pending") if worker == "offline" and self.held(r) else 0, r["created"]))
            idle_ok = idle and worker == "stream" and budget_open_now(self) and not self.user_pending()
            budget_open = self.budget.open() if self.budget else True
            pick = None
            for rec in order:
                if rec.get("chat"):
                    continue   # the stream's page plays it (server/chat_plays.py)
                if bool(rec.get("idle")) != bool(idle):
                    continue   # an idle claim gets idle playtests only, and nothing else ever gets one
                if rec.get("idle") and not (idle_ok and str(rec["map"].get("id") or rec["map"].get("gen")) not in avoid):
                    continue
                if rec.get("arena") and not (worker == "stream" and arena and budget_open and str(rec["map"]["id"]) not in avoid):
                    continue   # the Arena's sets: the stream only, while the month's compute lasts
                if rec.get("ladder") and not (worker == "cloudrun" and budget_open and self.ladder_of(rec) and self.ladder_of(rec).on):
                    continue   # the ladder's: Cloud Run only, while it's on
                if (rec.get("ladder") or {}).get("rated") and any(s["state"] == "claimed" for s in rec["slots"]):
                    continue   # a provisional rating's games are played one at a time (server/practice.py)
                if not needs(rec) <= set(rules or ()):
                    continue
                if rec.get("teams") and worker != "offline" or worker == "offline" and self.held(rec) and self.long_games() >= LONG_LANES:
                    continue
                if (rec.get("bot") or {}).get("name") != bot:
                    continue
                if worker != "hosted" and not self._fits(rec, worker, house, can_outside):
                    continue
                if worker == "hosted" and not self._outside_free(bot):
                    continue   # its games anywhere count, not only the relay's own (HostedRunner.tick counts those)
                if (rec.get("ladder") or {}).get("rated") and self.practice and any(self.practice.proving(w) or self.practice.away_game(w) for w in rec["ladder"]["who"]):
                    continue   # one rated game at a time
                if not background(rec) and self.practice and self.practice.first(outside_of(rec)):
                    continue   # its bot's rated game has waited long enough
                if any(self._kept_for_older(o, rec, now) for o in outside_of(rec)):
                    continue
                if big_run(rec) and not budget_open:
                    continue
                if worker == "cloudrun" and self.cloud.extra(rec) and not self.cloud.plays(rec):
                    continue
                for s in rec["slots"]:
                    if s["state"] != "pending" or self._waits_for_pick(rec, s) or s.get("hold", 0) > now:
                        continue
                    if worker == "stream" and background(rec):
                        pick = (rec, s)
                    elif worker == "stream":
                        if s["n"] == 0 and rec["feature"]["state"] == "waiting":
                            pick = (rec, s)
                    elif s["n"] != 0 or rec["feature"]["state"] != "waiting" or (
                            rec.get("started") and now - rec["started"] > FEATURE_WAIT
                            and all(x["state"] != "pending" for x in rec["slots"] if x["n"] != 0)):
                        pick = (rec, s)
                    if pick:
                        break
                if pick:
                    break
            if not pick:
                return None
            rec, s = pick
            for o in outside_of(rec):
                self._kept.pop(o, None)
            s.update(state="claimed", by=worker, at=now, begun=True)   # begun: kept if it goes back in the queue (_uncount)
            for k in ("cuts", "struck", "step", "sandbox_s"):   # an earlier try's
                s.pop(k, None)
            if self.ladder_of(rec):
                s["versions"] = self.ladder_of(rec).versions(rec)
            if self._each_picks(rec) and s["n"] % 2 and not s.get("cos"):
                s["cos"] = list(rec["slots"][s["n"] - 1]["cos"])      # the mirror: nobody picks
            self._begin_step(rec, s)
            if worker != "hosted" and self.bots and not rec.get("ladder"):
                for o in outside_of(rec):   # an outside seat played by this worker: the bot's daily count (the ladder's games and practice have their own)
                    await asyncio.get_running_loop().run_in_executor(None, self.bots.count_game, o, save)
            if background(rec):
                s["game"] = game   # the Arena game id it is played as
                if rec.get("idle") and game is not None:
                    self._stream_games[str(game)] = (rec["id"], s["n"])
            elif worker == "stream":
                rec["feature"] = {"state": "live", "game": game}
                if game is not None:
                    self._stream_games[str(game)] = (rec["id"], s["n"])
            elif s["n"] == 0 and rec["feature"]["state"] == "waiting":
                rec["feature"]["state"] = "offline"
            if rec["status"] == "queued":
                rec.update(status="running", started=now)
            if self.budget:
                await asyncio.get_running_loop().run_in_executor(None, self.budget.charge, "idle" if rec.get("idle") else "arena" if rec.get("arena") else "ladder" if rec.get("ladder") else worker, save)
            job = await asyncio.get_running_loop().run_in_executor(None, self._job, rec, s, worker == "stream")
            if save:
                await asyncio.get_running_loop().run_in_executor(None, self._save, rec)
        self.log(f"playtest {rec['id']}: game {s['n']} to {worker}")
        return job

    async def claimed(self, pids):
        """Writes down what claim(save=False) gave out of these playtests, each file once."""
        def work():
            for rec in recs:
                self._save(rec)
            if self.budget:
                self.budget.save()
            if self.bots and any(outside_of(r) for r in recs):
                self.bots.save()
        async with self.lock:
            recs = [self.recs[p] for p in pids if p in self.recs]
            if recs and self.opened.is_set():
                await asyncio.get_running_loop().run_in_executor(None, work)

    @staticmethod
    def turn_of(rec):
        """A set's place in line: users' before the relay's own (place), short before big runs, then the oldest."""
        return (place(rec), big_run(rec), rec["created"])

    def _kept_for_older(self, name, rec, now):
        """Whether this bot's free places all go to older users' sets waiting for it, which another player takes (the
        relay's own runner, the VM worker), so this set waits. KEEP_S at most, then one game passes."""
        if (rec.get("ladder") or {}).get("rated") and self.practice and self.practice.first((name,)):
            return False
        e = self.bots.get(name) if self.bots else None
        free = (self.at_once(e) if e else 0) - self.playing(name)
        older = sorted((r for r in self.recs.values() if r is not rec and not background(r) and name in outside_of(r) and self.turn_of(r) < self.turn_of(rec)),
                       key=self.turn_of)
        for r in older:
            k = self._startable(r, name)
            if k and k >= free:
                pid, since = self._kept.get(name) or (None, now)
                if pid is None:
                    self._kept[name] = (r["id"], now)
                return now - since < KEEP_S
            free -= k
        return False

    def _startable(self, rec, name):
        """How many of a set's waiting games could start now if `name` had places: its player is there (a VM worker not heard
        from in WORKER_FRESH is gone), and nothing else holds it back."""
        waiting = sum(s["state"] == "pending" and not self._waits_for_pick(rec, s) for s in rec["slots"])
        if not waiting or rec["status"] not in ("queued", "running") or big_run(rec) and self.budget and not self.budget.open():
            return 0
        if not all(self._outside_free(o, cap=o != name) for o in outside_of(rec)):
            return 0
        if rec.get("bot"):
            return waiting      # this relay's own runner
        if self.cloud.plays(rec):
            return min(waiting, max(0, CLOUD_MAX - self.cloud.in_flight()))
        outs = outside_of(rec)
        need = {variant_of(x) for x in lineup_of(rec) if "house" in x} | {OUTSIDE2 if len(outs) > 1 else OUTSIDE} | ({"teams"} if rec.get("teams") else set())
        if not self.plays(*need) or self.held(rec) and self.long_games() >= LONG_LANES:
            return 0
        return waiting if not self.session_bots(rec) else min(waiting, max(0, SESSION_LANES - self.session_games()))

    def session_games(self):
        """The VM worker's games now with a bot that connects over the bot API."""
        return sum(1 for r in self.recs.values() if self.session_bots(r) for s in r["slots"] if s["state"] == "claimed" and s.get("by") == "offline")

    def held(self, rec):
        """Whether LONG_LANES holds this set back. Not a 1v1 one with the VM backend, where that is every FlakBot set."""
        return long_game(rec) and (bool(rec.get("teams")) or self.backend == "cloudrun")

    def long_games(self):
        """The long games the VM worker is playing now."""
        return sum(1 for r in self.recs.values() if self.held(r) for s in r["slots"] if s["state"] == "claimed" and s.get("by") == "offline")

    def _fits(self, rec, worker, house, can_outside):
        """Whether a worker (not "hosted") that plays the in-house bots `house`, and can_outside different
        outside bots in a game (0, 1 or 2), may take this playtest's games."""
        if rec.get("bot"):
            return False   # an outside bot on both seats: the relay's HostedRunner
        lu = lineup_of(rec)
        import playtest_bots
        hs = {variant_of(x) for x in lu if "house" in x}
        outs = {x["outside"] for x in lu if "outside" in x}
        if not hs <= house or len(outs) > can_outside:
            return False
        if worker == "stream" and rec.get("idle"):
            # An idle playtest (a playtest, never an Arena game: no "arena" permission needed), with room
            # left for users in each outside bot's caps.
            return all(self._outside_free(o) and self._idle_room(o) for o in outs)
        if worker == "stream" and rec.get("arena"):
            # An outside bot plays in the Arena only with its registry's "arena": true (never by default).
            return all(playtest_bots.arena_ok(self.bots.get(o) if self.bots else None) and self._outside_free(o) for o in outs)
        if worker == "stream":
            return hs == {"search"} and not outs
        if not all(self._outside_free(o, asked=not (rec.get("ladder") or {}).get("rated")) for o in outs):
            return False
        if worker == "offline" and (self.cloud.plays(rec) or rec.get("ladder") and hs & set(CLOUD_RATED)):
            return False   # this relay runs those on Cloud Run (CloudRunner); the VM plays the rest, but never another build of a bot in a rated game
        if worker == "offline" and self.session_bots(rec) and self.session_games() >= SESSION_LANES:
            return False
        return True

    def _idle_room(self, name):
        """Whether an idle playtest may start a game of this outside bot and still leave idle_reserve of
        its caps (games at once, games today) to users' playtests."""
        e = self.bots.get(name) if self.bots else None
        if not e:
            return False
        r = self.idle_reserve
        return (self.playing(name) + 1 <= self.at_once(e) - r.get("at_once", 1)
                and self.bots.used_today(name) + 1 <= e["caps"]["per_day"] - r.get("per_day", 10))

    def session_bots(self, rec):
        """The bots of this playtest that connect over the bot API."""
        return sorted(o for o in outside_of(rec) if self.bots and (self.bots.get(o) or {}).get("mode") == "session")

    def ladder_of(self, rec):
        """Whose set this is: the ladder's or practice (None: neither, or it isn't there)."""
        x = rec.get("ladder")
        return (self.practice if x.get("practice") else self.ladder) if x else None

    def session_refusal(self, outs, games):
        """Why a set with these outside bots can't be asked for now, as (status, sentence), or None."""
        for o in outs:
            e = self.bots.get(o)
            if e.get("mode") != "session":
                continue
            if not (self.runner and self.runner.api.online(o)):
                return 503, f"{OUTSIDE_NAMES.get(o, o)} is offline right now. It runs on its owner's computer."
            waiting = sum(1 for r in self.recs.values() if o in outside_of(r) and not r.get("ladder") for s in r["slots"] if s["state"] == "pending")
            left = e["caps"]["per_day"] - self.bots.used_today(o) - waiting
            if games > left:
                return 429, f"{OUTSIDE_NAMES.get(o, o)} plays {e['caps']['per_day']} games a day and has {max(0, left)} left today (UTC)."
        if sum(1 for r in self.recs.values() if r["status"] == "queued" and not r.get("ladder") and self.session_bots(r)) >= SESSION_QUEUE:
            return 503, "Too many playtests are waiting for bots that run on their owners' computers. Try again later."
        return None

    async def give_up(self, pid, n, name):
        """A game whose bot is gone: it ends here and isn't played again."""
        async with self.lock:
            rec = self.recs.get(pid)
            s = rec["slots"][n] if rec and 0 <= n < len(rec["slots"]) else None
            if s and s["state"] == "claimed" and self.opened.is_set():
                if self.ladder_of(rec):
                    self.ladder_of(rec).left(rec, s, name)
                await self._drop(rec, [s], f"{OUTSIDE_NAMES.get(name, name)} went offline during a game.")

    async def no_place(self, pid, n):
        """A game whose bot's server had no place for it after all: it is played again from the start, in HOLD_S at the
        earliest (by then the worker that had it knows). No strike; it costs a try only after NO_PLACE_FREE times."""
        async with self.lock:
            rec = self.recs.get(pid)
            s = rec["slots"][n] if rec and 0 <= n < len(rec["slots"]) else None
            if not s or s["state"] != "claimed" or not self.opened.is_set():
                return
            s["no_place"] = s.get("no_place", 0) + 1
            if s["no_place"] > NO_PLACE_FREE:
                s["tries"] += 1
            self.cloud.ended(rec, s)
            s.update(state="pending" if s["tries"] < TRIES else "failed", by=None, at=None, last_error="no place", hold=int(self.clock()) + HOLD_S)
            fin = self._finish_if_done(rec)
            await asyncio.get_running_loop().run_in_executor(None, self._save, rec)
            if fin:
                self.recs.pop(pid, None)
        self.log(f"playtest {pid}: game {n}: its bot had no place for it")

    async def drop_waiting(self, pid, why):
        """Ends a playtest's games that aren't being played."""
        async with self.lock:
            rec = self.recs.get(pid)
            waiting = [s for s in rec["slots"] if s["state"] == "pending"] if rec else []
            if waiting and self.opened.is_set():
                await self._drop(rec, waiting, why)

    async def drop_offline(self):
        """Ends the waiting games of bots that have been offline for SESSION_WAIT_S, or are deleted."""
        api = self.runner.api if self.runner else None
        async with self.lock:
            for rec in list(self.recs.values()):
                waiting = [s for s in rec["slots"] if s["state"] == "pending"]
                if waiting and self.runner and not self.runner.modules.open() and any((self.bots.get(o) or {}).get("mode") == "module" for o in outside_of(rec)):
                    await self._drop(rec, waiting, MODULES_CLOSED)
                    continue
                away = [o for o in self.session_bots(rec) if not self.bots.get(o)["enabled"] or min(api.silent(o), self.clock() - rec["created"]) >= SESSION_WAIT_S] if api else []
                waiting = [s for s in rec["slots"] if s["state"] == "pending"]
                if away and waiting:
                    await self._drop(rec, waiting, f"{OUTSIDE_NAMES.get(away[0], away[0])} stayed offline." if self.bots.get(away[0])["enabled"] else
                                     f"{OUTSIDE_NAMES.get(away[0], away[0])} was {'renamed' if self.runner.api_bots.named_before(away[0]) else 'deleted'} by its owner.")

    async def _drop(self, rec, slots, why):
        for s in slots:
            self.cloud.ended(rec, s)
            s.update(state="failed", by=None, at=None, last_error=why, why=why)
        over = self._finish_if_done(rec)
        await asyncio.get_running_loop().run_in_executor(None, self._save, rec)
        if over:
            self.recs.pop(rec["id"], None)
        self.log(f"playtest {rec['id']}: games {[s['n'] for s in slots]} dropped: {why}")

    def _owns(self, user, name):
        return bool(self.runner and self.runner.api_bots.owns(user["id"], name))

    def account_free(self, name):
        """Whether the account a bot belongs to has room for another game: its bots together play as many at once
        as this one may alone."""
        e = self.bots.get(name) if self.bots else None
        if not e or e.get("mode") not in ("session", "module") or not self.runner:
            return True
        mates = self.runner.api_bots.housemates(name)
        if self.runner.tests.busy(mates):
            return False
        return sum(1 for r in self.recs.values() if mates & outside_of(r) for s in r["slots"] if s["state"] == "claimed") < e["caps"]["at_once"]

    def playing(self, name):
        """An outside bot's games being played now, in every playtest and by every worker: the claimed games of the
        records themselves, so nothing is left to give back when one ends or the relay restarts."""
        return sum(1 for r in self.recs.values() if name in outside_of(r) for s in r["slots"] if s["state"] == "claimed")

    def unfinished(self, name):
        """Whether an outside bot has a game being played or waiting, or a connection test."""
        return bool(self.runner) and self.runner.tests.busy((name,)) or any(name in outside_of(r) and any(s["state"] in ("claimed", "pending") for s in r["slots"]) for r in self.recs.values())

    def at_once(self, e):
        """How many games an outside bot may play at once now (HostedRunner.at_once)."""
        caps = e["caps"]
        return caps["at_once"] if "at_once_unsaid" not in caps else self.runner.at_once(e) if self.runner else caps["at_once_unsaid"]

    def _outside_free(self, name, cap=True, asked=True):
        """Whether an outside bot may start another game now: enabled, under its daily and at-once
        caps (cap=False: whatever it plays now; asked=False: for a rated game, whatever people have asked of it today), and not known to be down."""
        e = self.bots.get(name) if self.bots else None
        if not e or not e.get("enabled"):
            return False
        if asked and self.bots.used_today(name) >= e["caps"]["per_day"]:
            return False
        if cap and self.playing(name) >= self.at_once(e):
            return False
        if e.get("mode") == "session":
            return bool(self.runner and self.runner.api.online(name)) and (not cap or self.account_free(name))      # account_free: nor a test
        if e.get("mode") == "module":
            return bool(e.get("module") and self.runner and self.runner.modules.open()) and (not cap or self.account_free(name))
        h = self.bots.health.get(name)
        return not (h and not h[1] and self.clock() - h[0] < 120)

    async def outside_ask(self, pid, n, body, seat=None, ask=None, handed=None):
        """outside_act for a worker that names its decisions (ask, an id): asked for again, after an answer or a connection was
        lost, one gets the same answer and the bot isn't asked twice. handed: on another try, what the worker knows of the
        first (playtest_bots._ask_worker). None when this relay is being replaced and the bot already talks to the
        next one, with whether the bot has the question: (None, HANDOVER, True or False)."""
        key, old = (pid, n, seat), None
        if ask:
            old = self.asks.get(key)
            if old and old[0] != ask:
                old = None
        task = old[1] if old else asyncio.ensure_future(self.outside_act(pid, n, body, seat, ask, handed))
        if ask:
            if len(self.asks) > 200:
                self.asks = {k: v for k, v in self.asks.items() if not v[1].done()}
            self.asks[key] = (ask, task)
        gone = asyncio.ensure_future(self.closing.wait())
        await asyncio.wait({task, gone}, return_when=asyncio.FIRST_COMPLETED)
        gone.cancel()
        if not task.done():
            rec = self.recs.get(pid)
            names = outside_of(rec) if rec else set()
            name = next(iter(names), None) if len(names) < 2 or not self._seat_ok(rec, seat) else seat_spec(rec, n, seat).get("outside")
            if ((self.bots.get(name) if self.bots else None) or {}).get("mode") in ("connect", "session"):
                had = bool(ask and ask in self.runner.conn(name).taken)
                task.cancel()
                return None, HANDOVER, had
        try:
            return (*await asyncio.shield(task), None)
        except Exception:
            self.asks.pop(key, None)    # this relay's error: asked for again, it is asked again
            raise

    async def outside_act(self, pid, n, body, seat=None, ask=None, handed=None):
        """One decision of an outside seat (seat: the player, 1 or 2; needed only when both players are
        outside bots) in a game a worker plays (POST /playtest/work/act): the
        request goes to the bot as act v1, through the relay's hosted/connect path (self.runner,
        playtest_bots.HostedRunner.ask), with its token. (action, why): action None on a failure,
        which the worker's referee counts as a strike."""
        rec = self.recs.get(pid)
        s = rec["slots"][n] if rec and 0 <= n < len(rec["slots"]) else None
        if not s or s["state"] != "claimed" or not outside_of(rec) or not self.runner:
            return None, "no such game"
        import bot_api, modules, playtest_bots
        s["heard"] = int(self.clock())
        names = outside_of(rec)
        if len(names) > 1:
            if not self._seat_ok(rec, seat):
                return None, "no seat"
            names = {seat_spec(rec, n, seat).get("outside")}
        entry = self.bots.get(next(iter(names)))
        if not entry:
            return None, "no such bot"
        if rec.get("arena") and not playtest_bots.arena_ok(entry):
            return None, "not allowed in the Arena"
        if entry.get("mode") == "session":
            action, why = await self.runner.api.ask(entry, self.session_ctx(rec, s), body)
            if rec.get("chat") and action is None:
                return None, why    # the page waits for it (server/chat_plays.py)
            if why == bot_api.GONE:
                await self.give_up(pid, n, entry["name"])
            elif action is None and why == "asked again":
                return None, why    # its worker asked anew meanwhile: not the bot's doing
            if self.ladder_of(rec) and s["state"] == "claimed":
                self.ladder_of(rec).heard(rec, s, entry["name"], body, self.seat_seeds(s), action)
        elif entry.get("mode") == "module" and (rec.get("ladder") or {}).get("rated") and self.practice:
            action, why = await self.practice.ask_module(rec, s, modules.Modules.pinned(entry, rec), playtest_bots.act_body(body, game_key(pid, n, s), entry["think_ms"]))
        else:
            again = {"ask": ask, "handed": handed} if ask else {}
            action, why = await self.runner.ask(modules.Modules.pinned(entry, rec), playtest_bots.act_body(body, game_key(pid, n, s), entry["think_ms"]), **again)
        if why == playtest_bots.NO_PLACE:
            await self.no_place(pid, n)
            return None, "no such game"
        if s["state"] != "claimed":
            return None, why or "no such game"      # it ended or was cancelled meanwhile: nothing here is the bot's doing
        s["calls"], s["heard"] = s.get("calls", 0) + 1, int(self.clock())
        if action is None:
            s["strikes"] = s.get("strikes", 0) + 1
            st = body.get("state") if isinstance(body.get("state"), dict) else None
            day = ((st or {}).get("gameState") or {}).get("day")
            pl = body.get("player_id") if seat is None else seat
            await self.log_strikes(pid, n, [strike_row(pid, n, entry["name"], strike_kind(why), why,
                                                       seat=str(pl) if pl is not None else None, day=day,
                                                       state=st if s["strikes"] <= STRIKE_STATES else None, at=self.clock())])
        return action, why

    def session_ctx(self, rec, s):
        """BotApi.ask's ctx for a game that a worker plays."""
        r, api = rules_of(rec), self.runner.api
        return {"pid": rec["id"], "n": s["n"], "at": s["at"], "seeds": self.seat_seeds(s), "funds": r["funds"], "max_days": rec.get("max_days") or MAX_DAYS,
                "banned": r["banned"], "lab_units": r.get("lab_units") or [], "deletes": False, "turn_s": api.turn_s}

    async def log_strikes(self, pid, n, rows):
        """Strikes onto playtest/strikes/ID.jsonl (private: GET /playtest/admin/strikes only)."""
        if not rows:
            return
        rec = self.recs.get(pid)
        if rec and 0 <= n < len(rec["slots"]):
            rec["slots"][n]["struck"] = True   # progress reads the log only for these
        def add():
            old = self.store.read(f"playtest/strikes/{pid}.jsonl") or ""
            self.store.write(f"playtest/strikes/{pid}.jsonl", old + "".join(json.dumps(r, separators=(",", ":")) + "\n" for r in rows))
        async with self.strike_lock:
            try:
                await asyncio.get_running_loop().run_in_executor(None, add)
            except Exception as e:   # the log is for debugging: never stop a game over it
                self.log(f"playtest {pid}: game {n}: strike log: {type(e).__name__}: {str(e)[:120]}")

    def strikes_of(self, pid):
        """The strike log of a playtest, as rows."""
        raw = self.store.read(f"playtest/strikes/{pid}.jsonl") or ""
        out = []
        for line in raw.splitlines():
            try:
                out.append(json.loads(line))
            except ValueError:
                pass
        return out

    def struck_since(self, pid, n, since):
        """Blocking: game n's strikes logged since then (its claim, so not an earlier try's)."""
        return [x for x in self.strikes_of(pid) if x.get("game") == n and (x.get("at") or 0) >= int(since or 0)]

    def _old_strikes(self, rec, s, rows):
        """The strikes of a game that finished before replays had notes. The log doesn't say which try they're from:
        a hosted game's were logged as it finished; a worker's are used only if it was played once."""
        mine = [x for x in rows if x.get("game") == s["n"]]
        return [x for x in mine if (x.get("at") or 0) >= (s.get("at") or 0)] if s.get("by") == "hosted" else mine if not s.get("tries") else []

    async def old_cuts(self, rec):
        """The turns cut short in games that finished before replays had notes, worked out once and kept on the
        record. The stored games stay as they are: the route adds their notes (old_notes)."""
        def todo():
            return [s for s in rec["slots"] if s["state"] in ("done", "fault") and "cuts" not in s]
        if not outside_of(rec) or not todo():
            return
        def work():
            rows, out = self.strikes_of(rec["id"]), {}
            for s in todo():
                mine = self._old_strikes(rec, s, rows)
                out[s["n"]] = turn_notes.noted(self.store.read_bytes(f"playtest/g/{rec['id']}-{s['n']}.json.gz") or b"", mine)[1]
            return out
        try:
            found = await asyncio.get_running_loop().run_in_executor(None, work)
            async with self.lock:
                for s in todo():
                    if s["n"] in found:
                        s["cuts"] = found[s["n"]]
                        s["cuts_from_log"] = True
                await asyncio.get_running_loop().run_in_executor(None, self._save, rec)
        except Exception as e:   # the page shows what it can
            self.log(f"playtest {rec['id']}: turns cut short: {type(e).__name__}: {str(e)[:120]}")

    def old_notes(self, rec, s, data):
        """Blocking: such a game as served, with its notes."""
        if not s or s["state"] not in ("done", "fault") or not outside_of(rec) or ("cuts" in s and not s.get("cuts_from_log")):
            return data
        return turn_notes.noted(data, self._old_strikes(rec, s, self.strikes_of(rec["id"])))[0]

    def _unpicked(self, rec):
        """A pair whose first game ended before both had a CO never began: the second isn't played, and neither counts, for a loss or for the day (ladder.py, _settle())."""
        if self._each_picks(rec) and any(s["n"] % 2 == 0 and not s.get("cos") and s["state"] in ("failed", "fault") for s in rec["slots"]):
            for s in rec["slots"]:
                if s["state"] in ("pending", "failed", "fault") and not s.get("cos"):
                    s.pop("begun", None)
                    s.pop("gone", None)
                    s.update(state="failed", by=None, at=None, why=s.get("why") or "The pair ended before its COs were picked.")

    def _finish_if_done(self, rec):
        self._unpicked(rec)
        if all(s["state"] in ("done", "failed", "fault") for s in rec["slots"]):
            ok = [s for s in rec["slots"] if s["state"] == "done"]
            bad = [s for s in rec["slots"] if s["state"] == "fault"]
            rec.update(status="done" if ok else "failed", finished=int(self.clock()), report=report(rec, self.tnames))
            self._refund(rec)
            total, lost = len(rec["slots"]), len(rec["slots"]) - len(ok) - len(bad)
            gone = list(dict.fromkeys(s["why"] for s in rec["slots"] if s.get("why")))
            why = ([f"{len(bad)} of {total} games stopped because a bot failed, and {'counts' if len(bad) == 1 else 'count'} for neither side."] if bad else []) + (
                [f"{lost} of {total} games couldn't be played."] if lost else []) + gone
            if why:
                rec["error"] = " ".join(why)
            if rec["feature"]["state"] == "live":
                rec["feature"]["state"] = "done"
            return True
        return False

    async def result(self, pid, n, data, builds=None, strikes=None):
        """data: the game storyboard, gzipped. strikes: the game's, when they aren't in the log yet (a hosted game). builds: builds_in's, which build of each in-house bot played it
        (private; the report shows their dates). (ok, message)."""
        try:
            doc = await asyncio.get_running_loop().run_in_executor(None, lambda: json.loads(gzip.decompress(data)))   # tens of MB for a big team game
        except (OSError, ValueError, EOFError):
            return False, "a gzipped game storyboard is needed"
        if not await self.wait_open():
            await asyncio.get_running_loop().run_in_executor(None, self._keep_result, self._inbox_name(pid, n), pid, n, data, builds, strikes)
            self.log(f"playtest {pid}: game {n}: its result came during a handover: kept")
            return True, None
        rec = self.recs.get(pid)
        if not rec or not 0 <= n < len(rec["slots"]) or rec["slots"][n]["state"] in ("done", "fault"):
            return False, "no such game waiting"
        # Kept first, so that a relay stopped at any point of the recording leaves the result to the next one.
        name = self._inbox_name(pid, n)
        self._landing.add(name)
        try:
            await asyncio.get_running_loop().run_in_executor(None, self._keep_result, name, pid, n, data, builds, strikes)
            ok, msg = await self._result(pid, n, data, builds, strikes, doc)
            if msg is SHUT:
                return True, None   # the next relay takes it in
            await asyncio.get_running_loop().run_in_executor(None, self._raw().delete, name)
            return ok, msg
        finally:
            self._landing.discard(name)

    async def _result(self, pid, n, data, builds, strikes, doc=None):
        """result, on a relay that may write the records (or is about to: take_inbox)."""
        if doc is None:
            try:
                doc = await asyncio.get_running_loop().run_in_executor(None, lambda: json.loads(gzip.decompress(data)))
            except (OSError, ValueError, EOFError):
                return False, "a gzipped game storyboard is needed"
        fault = ((doc.get("meta") or {}) if isinstance(doc, dict) else {}).get("bot_fault")
        if fault is not None:
            return await self.fault(pid, n, fault, data if doc.get("turns") else None, builds)
        kept = self.recs.get(pid) or {}
        stats = await asyncio.get_running_loop().run_in_executor(None, game_stats, doc, self.kinds, self.costs, kept.get("teams"))
        if not stats:
            return False, "the storyboard has no turns"
        async with self._replay_lock(pid, n), self.lock:
            if self._shut():
                return False, SHUT
            rec = self.recs.get(pid)
            s = rec["slots"][n] if rec and 0 <= n < len(rec["slots"]) else None
            if not s or s["state"] in ("done", "fault"):
                return False, "no such game waiting"
            loop = asyncio.get_running_loop()
            data, cuts = await loop.run_in_executor(None, self._noted, rec, s, data, strikes)
            await loop.run_in_executor(None, self.store.write_bytes, f"playtest/g/{pid}-{n}.json.gz", no_train_doc(rec, without_strikes(data)))
            if s.get("calls"):   # an outside seat through outside_act: its strikes, and a game played
                stats["strikes"] = s.get("strikes", 0)
                if self.bots:
                    for o in outside_of(rec):
                        await loop.run_in_executor(None, self.bots.count_played, o)
            self.cloud.ended(rec, s)
            s.update(state="done", stats=stats, at=int(self.clock()), cuts=cuts, **({"builds": builds} if builds else {}))
            if n == 0 and rec["feature"]["state"] == "live":
                rec["feature"]["state"] = "done"
            fin = self._finish_if_done(rec)
            if not fin:
                rec["report"] = report(rec, self.tnames)
            await loop.run_in_executor(None, self._save, rec)
            if fin:
                self.recs.pop(pid, None)
                self.done_cache[pid] = rec
        self.log(f"playtest {pid}: game {n} done (day {stats['day']}, winner {stats['winner']})" + (" - set finished" if fin else ""))
        return True, None

    async def fault(self, pid, n, f, data, builds=None):
        """A game a bot's own failure stopped ({"seat", "kind", "day"}, from the worker): it ends there with
        that reason (state "fault"), its replay kept as far as it got. It never enters the report: no win for
        the other bot, nothing on the seats. Not played again: the same seeds would fail the same way."""
        seat, kind, day = (str(f.get("seat")), f.get("kind"), f.get("day")) if isinstance(f, dict) else (None, None, None)
        async with self._replay_lock(pid, n), self.lock:
            if self._shut():
                return False, SHUT
            rec = self.recs.get(pid)
            s = rec["slots"][n] if rec and 0 <= n < len(rec["slots"]) else None
            if kind not in FAULT_KINDS or not self._seat_ok(rec, seat):
                return False, "bot_fault: a seat and a kind"
            if not s or s["state"] != "claimed":
                return False, "no such game waiting"
            loop = asyncio.get_running_loop()
            if rec.get("ladder") and s["tries"] + 1 < TRIES:       # our bot's doing: the game is played again, from other seeds
                self.cloud.ended(rec, s)
                s.update(state="pending", by=None, at=None, tries=s["tries"] + 1, seed=secrets.randbelow(SEED_MAX), bot_seed=secrets.randbelow(SEED_MAX))
                await loop.run_in_executor(None, self._save, rec)
                self.log(f"playtest {pid}: game {n}: a bot's fault ({kind}): played again")
                return True, None
            cuts = []
            if data:
                data, cuts = await loop.run_in_executor(None, self._noted, rec, s, data, None)
                await loop.run_in_executor(None, self.store.write_bytes, f"playtest/g/{pid}-{n}.json.gz", no_train_doc(rec, without_strikes(data)))
            self.cloud.ended(rec, s)
            s.update(state="fault", at=int(self.clock()), cuts=cuts, fault={"seat": seat, "kind": kind, "day": day if isinstance(day, int) else None}, **({"builds": builds} if builds else {}))
            fin = self._finish_if_done(rec)
            text = self.fault_text(rec, s)
            await loop.run_in_executor(None, self._save, rec)
            if fin:
                self.recs.pop(pid, None)
                self.done_cache[pid] = rec
        self.log(f"playtest {pid}: game {n} stopped: {text}")
        return True, None

    def _noted(self, rec, s, data, strikes, live=False):
        """Blocking: (the game with a note on each turn cut short, those turns). strikes None: from the log."""
        if strikes is None:
            strikes = self.struck_since(rec["id"], s["n"], s.get("at")) if outside_of(rec) and (s.get("struck") or not live) else []
        try:
            return turn_notes.noted(data, strikes, live)
        except Exception as e:   # never lose a game over its notes
            self.log(f"playtest {rec['id']}: game {s['n']}: notes: {type(e).__name__}: {str(e)[:120]}")
            return data, []

    async def progress(self, pid, n, data, strikes=None):
        """A game still being played (gzipped storyboard, meta.live): kept at the game's replay path so
        the page can follow it, until the result replaces it. strikes: as in result. (ok, message)."""
        try:
            doc = await asyncio.get_running_loop().run_in_executor(None, lambda: json.loads(gzip.decompress(data)))   # tens of MB for a big team game
        except (OSError, ValueError, EOFError):
            return False, "a gzipped game storyboard is needed"
        turns = doc.get("turns") if isinstance(doc, dict) else None
        if not turns:
            return False, "the storyboard has no turns"
        day = (doc.get("meta") or {}).get("day") or (turns[-1].get("start") or {}).get("day")
        odds = (doc.get("meta") or {}).get("odds")   # the worker's win model output, {"1": p, "2": p}
        odds = {k: round(float(v), 3) for k, v in odds.items() if k in {str(i + 1) for i in range(MAX_ARMIES)} and isinstance(v, (int, float))} if isinstance(odds, dict) else None
        loop = asyncio.get_running_loop()
        async with self._replay_lock(pid, n):       # not self.lock: many games upload at once, and nothing else waits for them
            rec = self.recs.get(pid)
            s = rec["slots"][n] if rec and 0 <= n < len(rec["slots"]) else None
            if not s or s["state"] != "claimed" or not self.opened.is_set():
                return False, "no such game being played"
            if s.get("by") == "offline":
                self.worker_seen()
            s["heard"], claim = int(self.clock()), s.get("at")   # still played: a long game's claim lasts as long as its progress comes
            data, cuts = await loop.run_in_executor(None, self._noted, rec, s, data, strikes, True)
            await loop.run_in_executor(None, self.store.write_bytes, f"playtest/g/{pid}-{n}.json.gz", no_train_doc(rec, without_strikes(data)))
            if s["state"] != "claimed" or s.get("at") != claim:
                return False, "no such game being played"       # stopped meanwhile
            if self.on_turn:
                await loop.run_in_executor(None, self.on_turn, rec, n, turns[-1])
            new = s.get("live_day") != day or s.get("live_odds") != odds or s.get("cuts", []) != cuts
            s.update(live_day=day, live_odds=odds, cuts=cuts)
        # The page reads the record in memory; a new relay learns the day from the game's next progress.
        if new and self.clock() - self._live_saved.get(pid, 0) >= LIVE_SAVE_S:
            self._live_saved[pid] = self.clock()
            async with self.lock:
                if self.recs.get(pid) is rec and self.opened.is_set():
                    await loop.run_in_executor(None, self._save, rec)
        return True, None

    def _replay_lock(self, pid, n):
        """Held while a game's replay is written, so that a snapshot never lands on top of its result. Taken before self.lock."""
        self._live_saved = {p: t for p, t in self._live_saved.items() if p in self.recs}
        self._replays = {k: x for k, x in self._replays.items() if k[0] in self.recs or x.locked()}
        return self._replays.setdefault((pid, n), asyncio.Lock())

    async def cancel(self, pid, requester=False):
        """A playtest is stopped, by the operator or its requester: finished games stay as they are, the others are marked
        cancelled, and nothing more is handed out or taken for it. A game being played ends for its bots now if this relay
        plays it; a worker plays on, and its result is refused. Credits come back for games not finished; for a requester,
        not for one being played. False: nothing to stop."""
        async with self.lock:
            rec = self.recs.get(pid)
            if not rec or not self.opened.is_set():
                return False
            begun = sum(1 for s in rec["slots"] if s.get("begun") or s["state"] != "pending" or s.get("tries"))
            used = sum(1 for s in rec["slots"] if s["state"] in ("done", "claimed"))
            for s in rec["slots"]:
                if s["state"] in ("pending", "claimed"):
                    self.cloud.ended(rec, s)
                    s.update(state="cancelled", by=None, at=None)
            rec.update(status="cancelled", finished=int(self.clock()))
            self._refund(rec, used if requester else None)
            if rec["feature"]["state"] in ("waiting", "live"):
                rec["feature"]["state"] = "offline"
            loop = asyncio.get_running_loop()
            await loop.run_in_executor(None, self._save, rec)
            self.recs.pop(pid, None)
            self.done_cache[pid] = rec
            if self._uncount(rec, begun):
                try:
                    await loop.run_in_executor(None, self.store.write, f"playtest/limits/{self.limits[0]}.json", json.dumps(self.limits[1]))
                except Exception as e:      # it is cancelled all the same; the counts are written again with the next request
                    self.log(f"playtest {pid}: day counts: {type(e).__name__}: {str(e)[:120]}")
        if self.runner:
            self.runner.cancelled(pid)
        self.log(f"playtest {pid}: cancelled" + (" by its requester" if requester else ""))
        return True

    async def fail(self, pid, n, error):
        async with self.lock:
            rec = self.recs.get(pid)
            s = rec["slots"][n] if rec and 0 <= n < len(rec["slots"]) else None
            if not s or s["state"] != "claimed" or not self.opened.is_set():
                return False
            s["tries"] += 1
            if s.get("by") == "stream" and not background(rec):
                rec["feature"]["state"] = "offline"
            self.cloud.ended(rec, s, failed=True)
            s.update(state="pending" if s["tries"] < TRIES else "failed", by=None, at=None, last_error=str(error)[:200])
            fin = self._finish_if_done(rec)
            await asyncio.get_running_loop().run_in_executor(None, self._save, rec)
            if fin:
                self.recs.pop(pid, None)
        self.log(f"playtest {pid}: game {n} failed: {str(error)[:200]}")
        return True


# ---------- the Cloud Run backend ----------

class CloudExtra:
    """Which playtests Cloud Run plays, and the month's cost of those with an outside or an open bot (store
    playtest/compute/cloud-MONTH.json, by the time each took from its claim)."""

    def __init__(self, pt):
        self.pt, self.months, self.rest, self.unsaved = pt, {}, 0, False

    @staticmethod
    def extra(rec):
        return bool(outside_of(rec)) or any(variant_of(x) != "search" for x in lineup_of(rec) if "house" in x)

    @staticmethod
    def can(lineup, ladder=False):
        """Whether the job's image plays this lineup's bots. Against a home bot, which the VM doesn't have, it plays CLOUD_RATED's too."""
        home = home_of(lineup)
        return {variant_of(x) for x in lineup if "house" in x} <= {*CLOUD_BOTS, *home, *(CLOUD_RATED if ladder or home else ())} and (CLOUD_OUTSIDE or not outside_names(lineup))

    def plays(self, rec):
        """Whether this playtest's games go to Cloud Run now (else to the bot VM's worker)."""
        if self.pt.backend != "cloudrun" or rec.get("teams") or rec.get("bot") or background(rec) and not rec.get("ladder"):
            return False
        if not self.can(lineup_of(rec), rec.get("ladder")):
            return False
        if rec.get("ladder"):
            return self.pt.clock() >= self.rest and self.ladder_room()
        if home_of(lineup_of(rec)):        # the VM has no such bot, so a failed game is tried again here
            return self.pt.clock() >= self.rest and self.home_room() and all(self.bot_room(b, waiting=False) for b in home_of(lineup_of(rec)))
        return not self.extra(rec) or not rec.get("cloud_failed") and self.pt.clock() >= self.rest and self.room()

    def in_flight(self, extra=False):
        return sum(1 for r in self.pt.recs.values() if not extra or self.extra(r) for s in r["slots"] if s["state"] == "claimed" and s.get("by") == "cloudrun")

    def _month(self):
        m = time.strftime("%Y-%m", time.gmtime(self.pt.clock()))
        if m not in self.months:
            try:
                d = json.loads(self.pt.store.read(f"playtest/compute/cloud-{m}.json") or "{}")
            except Exception as e:      # not known: nothing more is spent, and it is read again next time
                self.pt.log(f"playtest: Cloud Run's cost this month: {type(e).__name__}: {str(e)[:120]}")
                return m, {"usd": math.inf, "games": 0, "seconds": 0}
            self.months = {m: {"usd": float(d.get("usd", 0)), "games": int(d.get("games", 0)), "seconds": int(d.get("seconds", 0)), **{k: float(d[k]) for k in ("ladder", "home") if d.get(k)}, **({"bots": {b: float(u) for b, u in d["bots"].items()}} if isinstance(d.get("bots"), dict) else {})}}
        return m, self.months[m]

    def room(self):
        """Whether one more such game fits under the month's limit, however long those being played and it take."""
        return self._month()[1]["usd"] + (self.in_flight(extra=True) + 1) * CLOUD_EXTRA_S * CLOUD_USD_S <= CLOUD_EXTRA_USD

    def ladder_usd(self):
        return self._month()[1].get("ladder", 0.0)

    def ladder_room(self):
        """Whether one more ladder game fits under the ladder's own part of the month's limit and under the whole of it."""
        playing = sum(1 for r in self.pt.recs.values() if r.get("ladder") for s in r["slots"] if s["state"] == "claimed")
        return self.room() and self.ladder_usd() + (playing + 1) * CLOUD_EXTRA_S * CLOUD_USD_S <= LADDER_USD

    def home_room(self, games=0):
        """Whether one more game with a home bot fits under those games' own part of the month's limit and under the whole of it; of a new playtest (games),
        whether all of it does beside every other that is waiting."""
        slots = [s for r in self.pt.recs.values() if home_of(lineup_of(r)) and not r.get("ladder") for s in r["slots"]]
        playing, waiting = (sum(1 for s in slots if s["state"] == x) for x in ("claimed", "pending"))
        each, d = CLOUD_EXTRA_S * CLOUD_USD_S, self._month()[1]
        more = (games + waiting if games else 1) * each
        return d.get("home", 0.0) + playing * each + more <= HOME_USD and d["usd"] + self.in_flight(extra=True) * each + more <= CLOUD_EXTRA_USD

    def bot_room(self, bot, games=1, waiting=True):
        """The same of one home bot's own limit (its record's "month_usd"), if it has one. waiting: beside what was asked for already."""
        most = HOUSE_BOTS[bot].get("month_usd")
        if most is None:
            return True
        slots = [s for r in self.pt.recs.values() if bot in home_of(lineup_of(r)) and not r.get("ladder") for s in r["slots"]]
        more = games + sum(1 for s in slots if s["state"] == "claimed" or waiting and s["state"] == "pending")
        return self._month()[1].get("bots", {}).get(bot, 0.0) + more * CLOUD_EXTRA_S * CLOUD_USD_S <= most

    def bot_spent(self, bot, games=1):
        most = HOUSE_BOTS[bot].get("month_usd")
        return most is not None and self._month()[1].get("bots", {}).get(bot, 0.0) + games * CLOUD_EXTRA_S * CLOUD_USD_S > most

    def home_spent(self, games):
        """Whether what was played this month alone leaves no room for `games` more with a home bot."""
        d, more = self._month()[1], games * CLOUD_EXTRA_S * CLOUD_USD_S
        return d.get("home", 0.0) + more > HOME_USD or d["usd"] + more > CLOUD_EXTRA_USD

    def full(self):
        """Whether the month's limit keeps such games off Cloud Run even with none being played."""
        return self._month()[1]["usd"] + CLOUD_EXTRA_S * CLOUD_USD_S > CLOUD_EXTRA_USD

    def waits(self, rec):
        """Whether a playtest would be on Cloud Run but for the month's limit."""
        if home_of(lineup_of(rec)) and not rec.get("ladder"):
            d = self._month()[1]
            return d.get("home", 0.0) + CLOUD_EXTRA_S * CLOUD_USD_S > HOME_USD or self.full() or any(self.bot_spent(b) for b in home_of(lineup_of(rec)))
        return (self.pt.backend == "cloudrun" and self.extra(rec) and not (rec.get("teams") or rec.get("bot") or background(rec))
                and (CLOUD_OUTSIDE or not outside_of(rec)) and {variant_of(x) for x in lineup_of(rec) if "house" in x} <= set(CLOUD_BOTS) and self.full())

    def ended(self, rec, s, failed=False):
        """A game stops being played (call before its slot changes): its time counts. After a failure the VM's worker plays the
        set's other tries. Then save()."""
        if s.get("by") != "cloudrun" or s.get("state") != "claimed" or not self.extra(rec):
            return
        if failed:
            rec["cloud_failed"] = True
        m, d = self._month()
        if d["usd"] == math.inf:
            return
        took = max(0, min(int(self.pt.clock()) - int(s.get("at") or 0), CLOUD_EXTRA_S)) + CLOUD_START_S
        d.update(usd=round(d["usd"] + took * CLOUD_USD_S, 6), games=d["games"] + 1, seconds=d["seconds"] + took)
        part = "ladder" if rec.get("ladder") else "home" if home_of(lineup_of(rec)) else None
        if part:
            d[part] = round(d.get(part, 0.0) + took * CLOUD_USD_S, 6)
        for b in home_of(lineup_of(rec)) if part == "home" else ():
            d.setdefault("bots", {})[b] = round(d.get("bots", {}).get(b, 0.0) + took * CLOUD_USD_S, 6)
        self.unsaved = True

    def save(self):
        """Writes the count down, if ended() changed it. Blocking."""
        if self.unsaved:
            self.unsaved = False
            m, d = self._month()
            self.pt.store.write(f"playtest/compute/cloud-{m}.json", json.dumps(d))


class CloudRunner:
    """PLAYTEST_BACKEND=cloudrun: claims games (worker "cloudrun") while fewer than max_games are in
    flight, and starts run_job(pid, [n, ...]) once per playtest. A game whose start fails goes back in
    the queue (fail: TRIES as for any worker). In flight: the claimed slots, so a restart loses nothing."""

    def __init__(self, pt, run_job, max_games=CLOUD_MAX, log=print):
        self.pt, self.run_job, self.max, self.log = pt, run_job, max_games, log

    def in_flight(self):
        return self.pt.cloud.in_flight()

    async def tick(self):
        got = []
        while self.in_flight() < self.max:
            j = await self.pt.claim("cloudrun", rules=ALL_RULES, bots=CLOUD_BOTS + CLOUD_RATED + HOME_BOTS + ((OUTSIDE, OUTSIDE2) if CLOUD_OUTSIDE else ()), save=False)
            if not j:
                break
            got.append((j["id"], j["n"]))
        by = {}
        for pid, n in got:
            by.setdefault(pid, []).append(n)
        if by:
            try:
                await self.pt.claimed(by)
            except Exception as e:   # the games still start; their next save writes the same
                self.log(f"playtests {list(by)}: claims not saved: {type(e).__name__}: {str(e)[:120]}")
        for pid, ns in by.items():
            try:
                rec = self.pt.recs.get(pid)
                name = await self.run_job(pid, ns, *((True,) if rec and self.pt.cloud.extra(rec) else ()))
                self.log(f"playtest {pid}: games {ns} on Cloud Run ({str(name).rsplit('/', 1)[-1]})")
            except Exception as e:
                self.log(f"playtest {pid}: Cloud Run start failed: {type(e).__name__}: {str(e)[:200]}")
                rec = self.pt.recs.get(pid)
                if rec and self.pt.cloud.extra(rec):    # not the games' fault: the VM's worker plays them
                    self.pt.cloud.rest = self.pt.clock() + CLOUD_REST_S
                    await self.pt.hand_back(pid, ns)
                    continue
                for n in ns:
                    await self.pt.fail(pid, n, f"Cloud Run start: {type(e).__name__}")

    async def loop(self, every=3):
        while True:
            await self.tick()
            await asyncio.sleep(every)


def cloud_run_job(http, job=CLOUDRUN_JOB):
    """run_job for CloudRunner: one execution of the job (Cloud Run Admin API v2, this relay's own
    service account from the metadata server; it holds only the run-with-overrides role on that job)."""
    async def run(pid, ns, extra=False):
        async with http.get("http://metadata.google.internal/computeMetadata/v1/instance/service-accounts/default/token",
                            headers={"Metadata-Flavor": "Google"}) as r:
            token = (await r.json())["access_token"]
        env = {"PLAYTEST_TASKS": f"{pid}:{','.join(map(str, ns))}", **({"PLAYTEST_GAME_TIMEOUT_S": str(CLOUD_EXTRA_S - 300)} if extra else {})}
        body = {"overrides": {"containerOverrides": [{"env": [{"name": k, "value": v} for k, v in env.items()]}],
                              "taskCount": len(ns), "timeout": f"{CLOUD_EXTRA_S if extra else CLOUD_TIMEOUT_S}s"}}
        async with http.post(f"https://run.googleapis.com/v2/{job}:run", json=body, headers={"Authorization": f"Bearer {token}"}) as r:
            out = await r.json(content_type=None)
            if r.status >= 300:
                raise RuntimeError(f"HTTP {r.status}: {str((out or {}).get('error', {}).get('message'))[:160]}")
        return ((out or {}).get("metadata") or {}).get("name") or (out or {}).get("name")
    return run


# ---------- routes ----------

def _json(doc, status=200):
    return web.json_response(doc, status=status, headers={"Cache-Control": "no-store"})


def client_ip(r):
    return (r.headers.get("X-Forwarded-For") or r.remote or "").split(",")[0].strip()


class GuestMaps:
    """The map lookups of people who aren't signed in, counted in memory before anything is read: each can read storage three times
    and start libaw's map check. Per address (which a visitor can make up: X-Forwarded-For) and for everyone together."""
    EACH, WINDOW, ALL, AT_ONCE, WAITING, ADDRESSES = 30, 600, 5, 2, 10, 2000

    def __init__(self, clock=time.monotonic):
        self.clock, self.by, self.last, self.waiting, self.slots = clock, collections.OrderedDict(), collections.deque(), 0, asyncio.Semaphore(self.AT_ONCE)

    def wait(self, ip):
        """Seconds to wait, or 0 when this request may go on (it's counted then)."""
        now = self.clock()
        while self.last and now - self.last[0] >= 1:
            self.last.popleft()
        mine = self.by.get(ip) or collections.deque()
        while mine and now - mine[0] >= self.WINDOW:
            mine.popleft()
        if len(mine) >= self.EACH:
            return max(1, math.ceil(self.WINDOW - (now - mine[0])))
        if len(self.last) >= self.ALL or self.waiting >= self.WAITING:
            return 1
        self.last.append(now)
        mine.append(now)
        self.by[ip] = mine
        self.by.move_to_end(ip)
        while len(self.by) > self.ADDRESSES:
            self.by.popitem(last=False)
        return 0


def routes(app, pt, session, worker_token=None, signin_ready=lambda: False):
    """session(r) -> {"id", "login"} or None (server/twitch_session.py); signin_ready() -> whether requests are open."""

    def worker_ok(r):
        got = r.headers.get("Authorization", "")
        return bool(worker_token) and hmac.compare_digest(got.encode(), f"Bearer {worker_token}".encode())

    def when_open(handler):
        """A route that changes the records: it waits out a handover between two relays, else 503 (ask again)."""
        async def held(r):
            if not await pt.wait_open():
                return _json({"error": "Battle Lab is restarting. Try again in a minute.", "asked": False}, 503)
            return await handler(r)
        return held

    async def me(r):
        u = session(r)
        return _json({"signin_ready": signin_ready(), "user": {"login": u["login"]} if u else None,
                      "left_today": pt.left_today(u["id"]) if u else None, "daily": DAILY,
                      "waiting": pt.waiting(), "cap": QUEUE_CAP, "cos": pt.cos, "games": list(GAMES), "set_minutes": SET_MINUTES, "game_minutes": GAME_MINUTES, "lanes": LANES, "funds": list(FUNDS),
                      **({"co_tiers": pt.tiers} if pt.tiers else {}),     # AWBW's, for "Bot's choice"
                      "units": list(UNITS), "default_bans": DEFAULT_BANS, "default_lab": DEFAULT_LAB,
                      "caveat": CAVEAT, "bots": house_bots(plays=pt.plays(), home=pt.home_on()),
                      "local_bots": [b for b in house_bots(plays=OPEN_BOTS) if b["id"] in OPEN_BOTS] if LOCAL else [],   # the open ones, playing here now or not: a browser can run them
                      "two_outside": pt.plays(OUTSIDE, OUTSIDE2), "teams": pt.plays("teams"), "default_bot": DEFAULT_BOT,
                      **({"credits": pt.credits.balance(u["login"]) if u else None, "big_games": list(BIG_GAMES), "free_games": FREE_GAMES}
                         if pt.credits else {}),
                      **({"budget": pt.budget.public()} if pt.budget else {})})

    async def new(r):
        u = session(r)
        if not u and worker_ok(r):
            u = {"id": "operator", "login": (r.query.get("as") or "battle-lab-test")[:40]}   # the operator's test playtests
        if not u or (u["id"] != "operator" and not signin_ready()):
            return _json({"error": "Sign in with Twitch first." if not u else "Requests aren't open yet."}, 401)
        try:
            body = await r.json()
        except Exception:
            body = None
        rec, err = await pt.create(u, client_ip(r), body)
        if err:
            return _json({"error": err[1]}, err[0])
        return _json({"id": rec["id"], "url": f"/maps/playtest?id={rec['id']}"})

    async def mine(r):
        u = session(r)
        if not u:
            return _json({"error": "Sign in with Twitch first."}, 401)
        return _json({"playtests": pt.mine(u)})

    guests = GuestMaps()

    async def map_(r):
        u = session(r)
        guest = not u and not worker_ok(r)
        if guest and not LOCAL:
            return _json({"error": "Sign in with Twitch first."}, 401)
        mid = map_id_of(r.query.get("m"))
        if not mid:
            return _json({"error": "Not a map link or number."}, 400)
        if not guest:
            return await map_answer(r, u, mid)
        wait = guests.wait(client_ip(r))
        if wait:
            text = f"Too many maps looked up. Try again in {math.ceil(wait / 60)} min, or sign in." if wait > 5 else "Many maps are being looked up right now. Try again in a few seconds."
            return web.json_response({"error": text}, status=429, headers={"Retry-After": str(wait), "Cache-Control": "no-store"})
        guests.waiting += 1
        try:
            async with guests.slots:
                return await map_answer(r, None, mid, guest=True)
        finally:
            guests.waiting -= 1

    async def map_answer(r, u, mid, guest=False):
        try:
            if guest:       # the copy we have: AWBW is asked only for people who are signed in
                m, mv = await asyncio.get_running_loop().run_in_executor(None, pt.kept_map, mid)
                if not m:
                    return _json({"error": "Battle Lab doesn't have this map yet. Sign in to load it from AWBW."}, 401)
                mv = mv or pt.map_version(m)
            else:
                m, mv = await pt.map_info(mid)
        except ValueError as e:
            return _json({"error": str(e)}, 502)
        src = await asyncio.get_running_loop().run_in_executor(None, pt.repeats, u or ({"id": "operator"} if worker_ok(r) else None), r.query.get("rerun"), mid)
        full = r.query.get("full") == "1" and LOCAL
        out = await facts(mid, m, mv, full)
        if src:
            om, ov = await asyncio.get_running_loop().run_in_executor(None, pt.original_map, src)
            if not (same_board(om, m) if om else ov == mv):
                out["rerun"] = {"changed": True, "original": await facts(mid, om, ov, full) if om else None}
        return _json(out)

    async def facts(mid, m, mv, full=False):
        # armies: the seats in order (code, country); problem: why the request route would refuse it, or None.
        check = await pt.checked(mid, m, mv)
        return {"id": mid, "name": str(m.get("Name") or "")[:80], "author": str(m.get("Author") or "")[:40] or None,
                      "lab": has_lab(m, pt.kinds), "width": len(m.get("Terrain Map") or []),
                      "height": max((len(c) for c in m.get("Terrain Map") or []), default=0),
                      "armies": [{"code": a.get("code"), "country": a.get("country")} for a in (check or {}).get("armies") or []],
                      **({"teams": suggest_teams(m, check["armies"], pt.terrain)} if check and len(check.get("armies") or []) > 2 else {}),
                      **({"ghosts": True} if check and ghosts(m, check.get("armies") or [], pt.kinds) else {}),
                      "problem": policy(check, teams=pt.plays("teams")),
                      # For games in the browser (docs/local-playtest.md): the map itself, and why they couldn't play it.
                      **({"local": {"v": mv, "problem": policy(check, teams=True), "map": {k: m[k] for k in ("Terrain Map", "Predeployed Units") if k in m}}} if full else {})}

    async def recent(r):
        return _json({"playtests": pt.recent()})

    async def get_one(r):
        pid = r.match_info["pid"]
        rec = pt.get(pid) if ID.match(pid) else None
        if not rec or not may_see(rec, session(r), worker_ok(r)):
            return _json({"error": "no such playtest"}, 404)
        if pt.stale(rec):   # kept from before army value and specific end reasons: made again, once, in the background
            pt.restating.add(rec["id"])
            asyncio.get_running_loop().run_in_executor(None, pt.restat, rec)
        await pt.old_cuts(rec)
        note = await asyncio.get_running_loop().run_in_executor(None, pt.rerun_note, rec)
        return _json({**pt.public(rec), **({"rerun_map_changed": note} if note is not None else {}),
                      **({"can_cancel": True} if asked_by(rec, session(r)) and rec["status"] in ("queued", "running") else {})})

    def asked_by(rec, user):
        return bool(user) and not background(rec) and str(user["id"]) == str((rec.get("by") or {}).get("twitch_id"))

    async def home_admin(r):
        """The operator (the worker token) turns home bots on and off: POST {bot: true or false}. Both answer which are on, and their cost this month."""
        if not worker_ok(r):
            return _json({"error": "unauthorized"}, 401)
        if r.method == "POST":
            try:
                change = await r.json()
                async with pt.records_lock:
                    await asyncio.get_running_loop().run_in_executor(None, pt.set_home, change)
            except ValueError as e:
                return _json({"error": str(e)}, 400)
            pt.log(f"playtest: home bots on: {', '.join(sorted(pt.home)) or 'none'}")
        elif r.method != "GET":
            return _json({"error": "GET or POST"}, 405)
        return _json({"bots": {b: b in pt.home for b in HOME_BOTS}, "month_usd": pt.cloud._month()[1].get("home", 0.0), "limit_usd": HOME_USD})

    async def our_names(r):
        """What the site calls our bots: {a name one had, or what an older recap calls it, in lower case: its name now}."""
        return _json({**{w.lower(): called(i) for w, i in FORMER.items()}, **{w: called(i) for w, i in ENGINES.items()}})

    async def house_admin(r):
        """The operator's records of our bots (server/house_bots.py says what GET and POST do)."""
        if not worker_ok(r):
            return _json({"error": "unauthorized"}, 401)
        rec, out = pt.records, None
        if r.method == "POST":
            try:
                body = await r.json()
                async with pt.records_lock:
                    if isinstance(body, dict) and "undo" in body:
                        n = body["undo"]
                        if len(body) > 1 or n is not True and (isinstance(n, bool) or not isinstance(n, int)):
                            raise ValueError("undo: true, or a change's number")
                        if n is True:
                            return _json({"would_undo": rec.last()})
                        plan = rec.unplan(n)
                    else:
                        plan = rec.plan(body)
                    out = await pt.apply_bots(plan)
            except HB.Changed as e:
                return _json({"error": str(e)}, 409)
            except ValueError as e:
                return _json({"error": str(e)}, 400)
        elif r.method != "GET":
            return _json({"error": "GET or POST"}, 405)
        return _json({**({"changed": out} if out is not None else {}), **pt.bots_as_kept()})

    async def cancel_own(r):
        op, u = worker_ok(r), session(r)
        if not op and not twitch_session.from_own_page(r):
            return _json({"error": "Use the playtest's page."}, 403)
        if not op and not u:
            return _json({"error": "Sign in with Twitch first."}, 401)
        pid = r.match_info["pid"]
        find = lambda: asyncio.get_running_loop().run_in_executor(None, pt.get, pid)   # noqa: E731
        rec = await find() if ID.match(pid) else None
        if not rec or not may_see(rec, u, op):
            return _json({"error": "no such playtest"}, 404)
        if not op and not asked_by(rec, u):
            return _json({"error": "Only the person who asked for this playtest can cancel it."}, 403)
        if await pt.cancel(pid, requester=not op):
            return _json({"ok": True})
        rec = await find()
        if not rec or rec["status"] in ("queued", "running"):   # a handover began meanwhile
            return _json({"error": "Battle Lab is restarting. Try again in a minute."}, 503)
        return _json({"ok": True, "message": "This playtest was already canceled." if rec["status"] == "cancelled" else "This playtest has already finished."})

    async def game(r):
        pid, n = r.match_info["pid"], r.match_info["n"]
        if not ID.match(pid) or not n.isdigit():
            raise web.HTTPNotFound()
        rec = await asyncio.get_running_loop().run_in_executor(None, pt.get, pid)
        if not rec or not may_see(rec, session(r), worker_ok(r)):
            raise web.HTTPNotFound()
        private = visibility_of(rec) == "private"
        sl = rec["slots"][int(n)] if int(n) < len(rec.get("slots") or []) else None
        if sl and sl.get("state") == "cancelled":
            return _json({"error": "This game was canceled."}, 410)     # as far as it got when it was stopped
        live = not sl or sl.get("state") not in ("done", "fault")   # a game in progress (or cut short): never cached
        data = await asyncio.get_running_loop().run_in_executor(None, pt.store.read_bytes, f"playtest/g/{pid}-{int(n)}.json.gz")
        if not data:
            raise web.HTTPNotFound()
        data = await asyncio.get_running_loop().run_in_executor(None, pt.old_notes, rec, sl, data)   # a game stored before replays had notes
        data = names_now(rec, no_train_doc(rec, without_strikes(data)))   # a game stored before strikes went private, or before the no-train label
        return web.Response(body=data, content_type="application/json",
                            headers={"Content-Encoding": "gzip", **({"Cache-Control": "private, no-store"} if private else
                                     {"Cache-Control": "no-store"} if live else
                                     {"Cache-Control": "public, max-age=86400", "Access-Control-Allow-Origin": "*"})})

    async def claim(r):
        if not worker_ok(r):
            return _json({"error": "unauthorized"}, 401)
        try:
            body = await r.json()
        except Exception:
            body = {}
        w = body.get("worker") if isinstance(body, dict) else None
        if w not in ("offline", "stream"):
            return _json({"error": "worker: offline or stream"}, 400)
        rules = body.get("rules") if isinstance(body.get("rules"), list) else ()
        bots = [x for x in body["bots"] if isinstance(x, str)] if isinstance(body.get("bots"), list) else None
        avoid = [x for x in body.get("avoid") or [] if isinstance(x, (str, int))] if isinstance(body.get("avoid"), list) else ()
        return _json({"job": await pt.handed(await pt.claim(w, body.get("game"), [x for x in rules if isinstance(x, str)], bots=bots,
                                                            arena=body.get("arena") is True and w == "stream", avoid=avoid,
                                                            idle=body.get("idle") is True and w == "stream"))})

    def slot(r):
        pid, n = r.query.get("id", ""), r.query.get("n", "")
        return (pid, int(n)) if ID.match(pid) and n.isdigit() else (None, None)

    async def result(r):
        if not worker_ok(r):
            return _json({"error": "unauthorized"}, 401)
        pid, n = slot(r)
        if pid is None:
            return _json({"error": "id and n"}, 400)
        ok, msg = await pt.result(pid, n, await r.read(), builds_in(r.query.get("builds")))
        return _json({"ok": ok, **({"error": msg} if msg else {})}, 200 if ok else 409)

    async def progress(r):
        if not worker_ok(r):
            return _json({"error": "unauthorized"}, 401)
        pid, n = slot(r)
        if pid is None:
            return _json({"error": "id and n"}, 400)
        ok, msg = await pt.progress(pid, n, await r.read())
        return _json({"ok": ok, **({"error": msg} if msg else {})}, 200 if ok else 409)

    async def job(r):
        if not worker_ok(r):
            return _json({"error": "unauthorized"}, 401)
        pid, n = slot(r)
        if pid is None:
            return _json({"error": "id and n"}, 400)
        j = await pt.job_of(pid, n)
        if not j and not pt.opened.is_set():
            return _json({"error": "Battle Lab is restarting. Try again in a minute."}, 503)
        return _json({"job": j})

    async def act(r):
        if not worker_ok(r):
            return _json({"error": "unauthorized"}, 401)
        pid, n = slot(r)
        try:
            body = await r.json()
        except Exception:
            body = None
        if pid is None or not isinstance(body, dict):
            return _json({"error": "id, n and a JSON body"}, 400)
        ask, handed = r.query.get("ask", ""), r.query.get("handed")
        action, why, had = await pt.outside_ask(pid, n, body, r.query.get("seat"), ask if re.fullmatch(r"[0-9a-f]{16,40}", ask) else None,
                                                handed if handed in ("0", "1", "?") else None)
        if why is HANDOVER:
            return _json({"error": why, "handed": had}, 503)
        return _json(action) if action else _json({"error": why or "no action"}, 502)

    async def strikes_admin(r):
        """GET ?id=ID[&states=0]: the playtest's strike log (operator only). POST ?id=&n=: strikes a
        worker's own referee refused, {"strikes": [{seat, day, turn, step, kind, message, action, legal, state, bot, did, story_step}]}."""
        if not worker_ok(r):
            return _json({"error": "unauthorized"}, 401)
        if r.method == "POST":
            pid, n = slot(r)
            try:
                body = await r.json()
            except Exception:
                body = None
            rows = (body or {}).get("strikes") if isinstance(body, dict) else None
            if pid is None or not isinstance(rows, list) or not all(isinstance(x, dict) for x in rows):
                return _json({"error": "id, n and {\"strikes\": [..]}"}, 400)
            keep = ("seat", "day", "turn", "step", "action", "legal", "state", "did", "story_step")
            await pt.log_strikes(pid, n, [strike_row(pid, n, str(x.get("bot") or "")[:80], x.get("kind"), x.get("message"),
                                                     **{k: x.get(k) for k in keep}, at=pt.clock()) for x in rows[:400]])
            return _json({"ok": True, "logged": min(len(rows), 400)})
        pid = r.query.get("id", "")
        if not ID.match(pid):
            return _json({"error": "id"}, 400)
        rows = await asyncio.get_running_loop().run_in_executor(None, pt.strikes_of, pid)
        if r.query.get("states") == "0":
            rows = [{k: v for k, v in x.items() if k != "state"} for x in rows]
        return _json({"id": pid, "strikes": rows})

    async def cancel(r):
        if not worker_ok(r):
            return _json({"error": "unauthorized"}, 401)
        pid = r.query.get("id", "")
        ok = bool(ID.match(pid)) and await pt.cancel(pid)
        return _json({"ok": ok}, 200 if ok else 409)

    async def fail(r):
        if not worker_ok(r):
            return _json({"error": "unauthorized"}, 401)
        pid, n = slot(r)
        try:
            body = await r.json()
        except Exception:
            body = {}
        ok = pid is not None and await pt.fail(pid, n, (body or {}).get("error", "unknown"))
        return _json({"ok": ok}, 200 if ok else 409)

    app.router.add_get("/playtest/api/me", me)
    app.router.add_post("/playtest/api/new", when_open(new))
    app.router.add_get("/playtest/api/mine", mine)
    app.router.add_get("/playtest/api/map", map_)
    app.router.add_get("/playtest/api/recent", recent)
    app.router.add_get("/playtest/api/p/{pid}.json", get_one)
    app.router.add_get("/playtest/api/p/{pid}/game/{n}.json", game)
    app.router.add_post("/playtest/api/p/{pid}/cancel", when_open(cancel_own))
    app.router.add_post("/playtest/work/claim", when_open(claim))
    app.router.add_post("/playtest/work/result", result)
    app.router.add_post("/playtest/work/fail", when_open(fail))
    app.router.add_post("/playtest/work/progress", when_open(progress))
    app.router.add_post("/playtest/work/cancel", when_open(cancel))
    app.router.add_post("/playtest/work/job", when_open(job))
    app.router.add_post("/playtest/work/act", when_open(act))
    app.router.add_route("*", "/playtest/admin/strikes", when_open(strikes_admin))
    app.router.add_route("*", "/playtest/admin/home-bots", when_open(home_admin))
    app.router.add_get("/playtest/api/our-names.json", our_names)
    app.router.add_route("*", "/playtest/admin/house-bots", when_open(house_admin))
