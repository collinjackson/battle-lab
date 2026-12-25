"""The featured game: one live AWBW game the 24/7 stream shows for as long as it runs, instead of the
Arena (whose games go on behind it, recorded as always).

The game's own bots push it here (POST /featured/ingest, the exhibition feed's token), so following it
costs AWBW nothing. One JSON event a line:
    {"type": "game", "game", "map", "maps_id", "title", "names": {pid: name}}    also the heartbeat
    {"type": "turn", "game", "turn", "record": <AWBW replay-API turn>}     its start and its actions
    {"type": "acts", "game", "turn", "actions": [...]}                     the turn in progress, whole
    {"type": "next", "game", "turn", "pid", "at"}                          whose turn began, start not in yet
    {"type": "over", "game", "over": {"winners", "losers", "message"}}
    {"type": "off"}
The answer says what the relay has ({"have": {"game", "turns": {turn: actions}}}), so a feed sends
again what a restarted relay lost.

It ends by itself: OVER_S after the game's end, or with no word from the feed for QUIET_S. Fog games are
refused. No market, no recap: the board says exhibition.no_market and no_recap.

    GET /featured.json        the board now ({"none": true} when off)
    GET /featured-turns.json  the last round's finished turns, to replay while a player thinks
    GET /ws?feature=1         only this game: {"type": "featured", "board"}
"""
import json
import time

import relay

QUIET_S = 600.0      # no heartbeat for this long: back to the Arena
OVER_S = 180.0       # the final board stays this long
KEPT = 33            # turns kept (two rounds of 16 seats, and the one in progress)
ANIM_SPEED = 2.5


class Featured:
    def __init__(self, build, send=None, clock=time.time):
        self.build = build       # an AWBW turn record -> storyboard (blocking)
        self.send = send         # async: a message to the feature's viewers
        self.clock = clock
        self.clear()

    def clear(self):
        self.game, self.meta, self.recs, self.sbs = None, {}, {}, {}
        self.heard, self.over, self.over_at, self.next, self.board = 0.0, None, None, None, {"none": True}

    def on(self):
        """The featured game's id, or None."""
        now = self.clock()
        if self.game is None or now - self.heard > QUIET_S or self.board.get("none"):
            return None
        return None if self.over_at and now - self.over_at > OVER_S else self.game

    def have(self):
        return {"game": self.game, "turns": {str(t): len(r.get("actions") or []) for t, r in self.recs.items()}}

    def doc(self):
        return self.board if self.on() else {"none": True}

    def last_round(self):
        """The finished turns of the last round (as many as there are seats), oldest first."""
        if not self.on():
            return []
        done = [t for t in sorted(self.sbs) if t < max(self.sbs) or self.over]
        n = sum(1 for p in (self.board.get("start") or {}).get("players") or [] if not p.get("eliminated"))
        return [self._board(t) for t in done[-max(n, 1):]]

    async def take(self, m, run):
        """One feed event; `run` runs a blocking call off the loop. True if it was used."""
        k, gid = m.get("type"), m.get("game")
        if k == "off":
            self.clear()
            return True
        if not isinstance(gid, int):
            return False
        if gid != self.game:
            if k != "game":
                return False      # its names come first
            self.clear()
            self.game = gid
        self.heard = self.clock()
        if k == "game":
            meta = {x: str(m[x])[:80] for x in ("map", "title") if m.get(x)}
            if isinstance(m.get("maps_id"), int):
                meta["maps_id"] = m["maps_id"]
            meta["names"] = {str(p): str(n)[:40] for p, n in (m.get("names") or {}).items()}
            fresh, self.meta = meta != self.meta, meta
            if not fresh or not self.sbs:
                return True
        elif k == "over":
            if self.over:
                return True
            self.over, self.over_at = m.get("over") or {}, self.clock()
        elif k == "next":
            self.next = {x: m.get(x) for x in ("turn", "pid", "at")}
        elif k in ("turn", "acts"):
            t = m.get("turn")
            if not isinstance(t, int):
                return False
            if k == "turn":
                rec = m.get("record")
                if not isinstance(rec, dict) or not isinstance(rec.get("gameState"), dict):
                    return False
                if rec["gameState"].get("fog_array") not in ("", None, [], {}):
                    self.clear()
                    return False
            else:
                if t not in self.recs or not isinstance(m.get("actions"), list):
                    return False
                rec = {**self.recs[t], "actions": m["actions"]}
            sb = await run(self.build, rec)
            if (sb.get("start") or {}).get("fog") or gid != self.game:
                return False
            self.recs[t], self.sbs[t] = rec, sb
            for old in sorted(self.sbs)[:-KEPT]:
                del self.sbs[old], self.recs[old]
            if t != max(self.sbs):
                return True          # an earlier turn, completed: only the replay shows it
        else:
            return False
        if self.sbs:
            self.board = self._board(max(self.sbs))
            if self.send:
                await self.send(json.dumps({"type": "featured", "board": self.board}))
        return True

    def _board(self, t):
        sb, last = self.sbs[t], t == max(self.sbs)
        clock = relay.turn_clock(self.recs[t])
        wait = {"pid": sb.get("player"), "at": clock[1] if clock else None}
        if last and self.next and isinstance(self.next.get("turn"), int) and self.next["turn"] > t:
            wait = {"pid": self.next.get("pid"), "at": self.next.get("at")}
        names = {**(sb.get("names") or {}), **self.meta.get("names", {})}
        out = {**sb, "game": self.game, "turn": t, "live": last and not self.over, "names": names,
               "exhibition": {"kind": "awbw", "map": self.meta.get("map"), "maps_id": self.meta.get("maps_id"), "seats": {},
                              "anim_speed": ANIM_SPEED, "no_market": True, "no_recap": True,
                              "awbw": {"title": self.meta.get("title"), "waiting": wait if last and not self.over else None}}}
        if last and self.over:
            out["over"] = {k: self.over.get(k) or d for k, d in (("winners", []), ("losers", []), ("message", ""))}
        return out
