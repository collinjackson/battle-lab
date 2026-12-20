"""The stream's tournament mode: a tournament's live AWBW games on the 24/7 stream.

On when stream-config.json in the store names one ({"tournament": "<slug>"}); removing the key turns it
off (the relay rereads the config each minute). GET /tournament-stream.json says what the stream's
tournament page (web/tourney-stream.html) shows:

  {"on": false}  no tournament named (or no such tournament): the stream stays on its usual rotation
  {"on": true, "slug", "name", "fog": true, "games": []}  a fog tournament: never shown live
  {"on": true, "slug", "name", "games": [game], "featured": AWBW game id or null}

game: {"awbw", "players": [{"name", "co"}], "tier", "map", "day", "status", "over", "followed",
"board": {player name: {"funds", "army", "units", "props", "co", "power"}} once followed, "odds": {player
name: chance} (the House model) once followed, "winner" once over}.

Only games the tournament's own state has in progress (its existing pacer polls AWBW for that) or just
over. Nothing here asks AWBW anything: a game's board comes from the live follow (server/live_games.py),
which the stream page opens itself through /awbw-live/<id> (one shared AWBW connection per game, closed
when nobody watches; fog refused), so a board is known here only while the stream (or anyone) watches.

featured: the game the stream should show: one that just ended (for JUST_ENDED s), else the closest odds
among followed games, then the latest day; a game nobody follows yet ranks after followed ones.
No delay: the tournament is between friends and its games are public on AWBW (Collin, 2026-12-20).
Battleground's segments, share and markets are untouched by any of this.
"""
import time

JUST_ENDED = 90          # s a finished game stays featured, for its result
ENDED_KEPT = 600         # s a finished game stays listed (not looped: the page shows its result once)


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return 0.0


def summary(sb, features=None, odds=None):
    """{name: figures} and {name: chance} for a turn storyboard (its start state), or ({}, {})."""
    if not isinstance(sb, dict):
        return {}, {}
    s = sb.get("start") or {}
    names = {str(k): v for k, v in (sb.get("names") or {}).items()}
    raw = {}
    if features:
        try:
            feats, _ = features(sb)
            raw = {k: f.get("_raw") or {} for k, f in feats.items()}
        except Exception:
            raw = {}
    board = {}
    for p in s.get("players") or []:
        pid = str(p.get("id"))
        name = names.get(pid, pid)
        r = raw.get(str(p.get("team") or pid)) or raw.get(pid) or {}
        meter, cop, scop = _num(p.get("meter")), _num(p.get("cop_cost")), _num(p.get("scop_cost"))
        power = ("super power on" if p.get("power") == "S" else "power on" if p.get("power") == "Y" else
                 "super power ready" if scop and meter >= scop else "power ready" if cop and meter >= cop else
                 f"meter {round(100 * meter / scop)}% to super" if scop else None)
        board[name] = {"funds": int(_num(p.get("funds"))), "army": int(r.get("army", 0)), "units": int(r.get("units", 0)),
                       "props": int(r.get("props", 0)), "co": p.get("co"), "power": power,
                       **({"eliminated": True} if p.get("eliminated") else {})}
    chances = {}
    if odds:
        try:
            pr = odds(sb)
            teams = {str(p.get("team") or p.get("id")): names.get(str(p.get("id")), str(p.get("id"))) for p in s.get("players") or []}
            chances = {teams[t]: round(v, 3) for t, v in pr.items() if t in teams}
        except Exception:
            chances = {}
    return board, chances


def last_turn(follow):
    """The newest turn storyboard of a live follow, or None."""
    sbs = getattr(follow, "sbs", None) or {}
    return sbs[max(sbs)] if sbs else None


class TournamentStream:
    def __init__(self, tournaments, live, features=None, odds=None, clock=time.time):
        """tournaments: tournament.Tournaments; live: live_games.LiveGames (read only: its followed games);
        features(board) -> house.team_features's (feats, out); odds(board) -> house.win_probs."""
        self.t, self.live, self.features, self.odds, self.clock = tournaments, live, features, odds, clock
        self.over_at = {}    # awbw id -> when this module first saw it over
        self.winner = {}     # awbw id -> winner name, as the live board said

    def doc(self, slug):
        if not slug:
            return {"on": False}
        d = self.t.doc(slug)
        if not d:
            return {"on": False}
        out = {"on": True, "slug": slug, "name": d.get("name") or slug}
        if (d.get("rules") or {}).get("fog"):
            return {**out, "fog": True, "games": [], "featured": None}
        now = self.clock()
        games = []
        for g in d.get("games") or []:
            gid = g.get("awbw")
            if not gid or g.get("status") in ("cancelled", "unset", "draw"):
                continue
            gid = str(gid)
            f = (getattr(self.live, "games", None) or {}).get(gid)
            sb = last_turn(f) if f else None
            # Seen over once (its live follow's last board), over for good: the follow stops at the end, and the
            # tournament's own state may say "in_progress" for a while yet.
            over = gid in self.over_at or bool(sb and sb.get("over")) or g.get("status") in ("finished", "finished_unknown")
            if over:
                self.over_at.setdefault(gid, now)
                if sb and sb.get("over"):
                    names = {str(k): v for k, v in (sb.get("names") or {}).items()}
                    w = [names.get(str(x), str(x)) for x in sb["over"].get("winners") or []]
                    if len(w) == 1:
                        self.winner[gid] = w[0]
                if now - self.over_at[gid] > ENDED_KEPT:
                    continue
            elif g.get("status") != "in_progress":
                continue
            board, chances = summary(sb, self.features, self.odds) if sb else ({}, {})
            cos = {str(p.get("name")).lower(): p.get("co") for p in g.get("awbw_players") or []}
            low = {str(k).lower(): v for k, v in board.items()}
            e = {"awbw": int(gid), "players": [{"name": n, "co": cos.get(str(n).lower()) or (low.get(str(n).lower()) or {}).get("co")}
                                               for n in g.get("players") or []],
                 "tier": g.get("tier"), "map": (g.get("map") or {}).get("name"), "day": (sb or {}).get("day") or g.get("day"),
                 "status": "over" if over else "live", "over": over, "followed": bool(sb)}
            if board:
                e["board"] = board
            if chances:
                e["odds"] = chances
            win = g.get("winner") or self.winner.get(gid)
            if over and win:
                e["winner"] = win
            if over:
                e["ended_ago"] = round(now - self.over_at[gid])
            games.append(e)
        out["games"] = games
        out["featured"] = self.featured(games)
        return out

    @staticmethod
    def featured(games):
        just = [g for g in games if g["over"] and g.get("ended_ago", 1e9) <= JUST_ENDED]
        if just:
            return min(just, key=lambda g: g["ended_ago"])["awbw"]
        live = [g for g in games if not g["over"]]
        if not live:
            return None
        def rank(g):
            o = sorted((g.get("odds") or {}).values())
            close = abs(o[-1] - 0.5) if o else 1.0
            return (0 if g["followed"] else 1, round(close, 2), -(g.get("day") or 0), g["awbw"])
        return min(live, key=rank)["awbw"]
