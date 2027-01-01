"""Sign in with Twitch for the site's own pages (first: map playtests), as a signed session cookie.

  GET  /auth/twitch/start?back=/maps/playtest   to Twitch's authorize page (authorization-code flow, no scopes)
  GET  /auth/twitch/callback                    Twitch sends the browser back here: the code is traded for a
                                                token, GET /helix/users says who it is, and the session cookie is set
  POST /auth/logout                             the cookie is cleared

The pages reach these on battlelab.tv itself (Vercel passes /auth/* to this relay), so the cookie is
the site's own: HttpOnly, Secure, SameSite=Lax, SESSION_DAYS long, holding only the Twitch user id
and login, signed with MARKET_SECRET (HMAC-SHA256). The token from Twitch is used once and dropped.
The callback address is fixed, ORIGIN + /auth/twitch/callback (PLAYTEST_ORIGIN, default
https://battlelab.tv): it must be registered in the Twitch app's settings. Until it is, the
store's playtest/signin.json stays unset and the page keeps its form off (server/playtest.py).
"""
import base64, hashlib, hmac, json, os, secrets, time, urllib.parse

from aiohttp import ClientSession, ClientTimeout, web

COOKIE = "bl_session"
STATE_COOKIE = "bl_oauth"
SESSION_DAYS = 30
STATE_TTL = 600
BACKS = ("/maps/playtest", "/predict", "/bots", "/bots/new")


def _b64(b):
    return base64.urlsafe_b64encode(b).decode().rstrip("=")


def _unb64(s):
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def _mac(secret, text):
    return hmac.new(secret.encode(), text.encode(), hashlib.sha256).hexdigest()[:40]


def make_cookie(secret, uid, login, now=None):
    body = _b64(json.dumps({"id": str(uid), "login": str(login), "exp": int((now or time.time()) + SESSION_DAYS * 86400)}).encode())
    return f"{body}.{_mac(secret, 'session:' + body)}"


def read_cookie(secret, value, now=None):
    """{"id", "login"} from a valid, unexpired cookie value, else None."""
    try:
        body, mac = (value or "").rsplit(".", 1)
        if not hmac.compare_digest(_mac(secret, "session:" + body), mac):
            return None
        d = json.loads(_unb64(body))
        return {"id": d["id"], "login": d["login"]} if d.get("exp", 0) > (now or time.time()) else None
    except (ValueError, KeyError, TypeError):
        return None


def back_of(text):
    """A safe place to return to: one of BACKS, with its own query (e.g. ?id=…), else the first."""
    p = urllib.parse.urlsplit(text or "")
    if p.scheme or p.netloc or p.path not in BACKS:
        return BACKS[0]
    return p.path + (f"?{p.query}" if p.query else "")


def own_origin():
    return (os.environ.get("PLAYTEST_ORIGIN") or "https://battlelab.tv").rstrip("/")


def from_own_page(r, kind="application/json"):
    """Whether a change was sent by this site's own pages. The cookie is host-only and SameSite=Lax, which leaves two ways for
    another page to send it with a change: a page on a subdomain (the same site), and a future change of the cookie. So a
    change must also carry this site's own Origin, which no other page can send, and a body that no plain form can send (JSON, or kind)."""
    return r.headers.get("Origin") == own_origin() and r.headers.get("Sec-Fetch-Site", "same-origin") == "same-origin" and r.content_type == kind


def setup(app, secret, client_id=None, client_secret=None, origin=None, log=print):
    """Adds the routes; returns session(request) -> {"id", "login"} or None."""
    origin = (origin or own_origin()).rstrip("/")
    redirect = origin + "/auth/twitch/callback"
    secure = origin.startswith("https://")

    def session(r):
        return read_cookie(secret, r.cookies.get(COOKIE))

    async def start(r):
        if not (client_id and client_secret):
            return web.Response(status=503, text="Twitch sign-in isn't set up on this server.")
        nonce = secrets.token_hex(12)
        payload = f"{int(time.time())}.{nonce}.{_b64(back_of(r.query.get('back')).encode())}"
        state = f"{payload}.{_mac(secret, 'state:' + payload)}"
        q = urllib.parse.urlencode({"client_id": client_id, "redirect_uri": redirect, "response_type": "code", "scope": "", "state": state})
        resp = web.HTTPFound("https://id.twitch.tv/oauth2/authorize?" + q)
        resp.set_cookie(STATE_COOKIE, nonce, max_age=STATE_TTL, httponly=True, secure=secure, samesite="Lax", path="/auth/")
        raise resp

    async def callback(r):
        st = r.query.get("state", "")
        try:
            payload, mac = st.rsplit(".", 1)
            t, nonce, back = payload.split(".")
            ok = (hmac.compare_digest(_mac(secret, "state:" + payload), mac) and time.time() - int(t) < STATE_TTL
                  and hmac.compare_digest(nonce, r.cookies.get(STATE_COOKIE, "")))
            back = back_of(_unb64(back).decode())
        except (ValueError, UnicodeDecodeError):
            ok, back = False, BACKS[0]
        sep = "&" if "?" in back else "?"
        if not ok or not r.query.get("code") or not (client_id and client_secret):
            raise web.HTTPFound(back + sep + "signin=failed")
        async with ClientSession(timeout=ClientTimeout(total=15)) as http:
            async with http.post("https://id.twitch.tv/oauth2/token", data={
                    "client_id": client_id, "client_secret": client_secret, "code": r.query["code"],
                    "grant_type": "authorization_code", "redirect_uri": redirect}) as resp:
                tok = await resp.json() if resp.status == 200 else None
            if not tok or "access_token" not in tok:
                raise web.HTTPFound(back + sep + "signin=failed")
            async with http.get("https://api.twitch.tv/helix/users", headers={
                    "Authorization": f"Bearer {tok['access_token']}", "Client-Id": client_id}) as resp:
                users = (await resp.json()).get("data") if resp.status == 200 else None
        if not users:
            raise web.HTTPFound(back + sep + "signin=failed")
        u = users[0]
        log(f"auth: {u.get('login')} signed in")
        resp = web.HTTPFound(back)
        resp.set_cookie(COOKIE, make_cookie(secret, u["id"], u.get("login") or u.get("display_name")),
                        max_age=SESSION_DAYS * 86400, httponly=True, secure=secure, samesite="Lax", path="/")
        resp.del_cookie(STATE_COOKIE, path="/auth/")
        raise resp

    async def logout(r):
        resp = web.json_response({"ok": True}, headers={"Cache-Control": "no-store"})
        resp.del_cookie(COOKIE, path="/")
        return resp

    app.router.add_get("/auth/twitch/start", start)
    app.router.add_get("/auth/twitch/callback", callback)
    app.router.add_post("/auth/logout", logout)
    return session
