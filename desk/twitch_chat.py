#!/usr/bin/env python3
"""Twitch chat for the model desk: sign in once as the channel (device code), then send messages
through Helix (POST /helix/chat/messages). Each desk seat can post from its own bot account: sign that
account in with `auth --seat SEAT`; a seat that isn't signed in posts as the channel, prefixed
"[Name] ". Standard library only.

  TWITCH_CLIENT_ID, TWITCH_CLIENT_SECRET   the Twitch app (default: from Secret Manager, project
                                           comtower, market-twitch-client-id/-secret)
  Keychain item "battlelab-twitch-chat"    the channel's saved sign-in (refresh token), written by `auth`
  "battlelab-twitch-chat-SEAT"             a seat's own account, written by `auth --seat SEAT`

  python3 desk/twitch_chat.py auth                   sign in as the channel: open the link, approve, done
  python3 desk/twitch_chat.py auth --seat claude     sign in a seat's bot account (signed in to Twitch as it)
  python3 desk/twitch_chat.py say "text"             send one message to the channel's chat
  python3 desk/twitch_chat.py say --seat claude "text"   send as that seat (as the channel, prefixed, if not signed in)
"""
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

SCOPES = "user:read:chat user:write:chat user:bot"
ITEM = "battlelab-twitch-chat"          # the channel's own sign-in
_app = None
_toks = {}   # Keychain item -> {access, exp, user_id}


def seat_item(seat):
    return f"{ITEM}-{seat}"


def _gcloud_secret(name):
    env = dict(os.environ, CLOUDSDK_ACTIVE_CONFIG_NAME=os.environ.get("CLOUDSDK_ACTIVE_CONFIG_NAME", "com-tower"))
    r = subprocess.run(["gcloud", "secrets", "versions", "access", "latest", "--secret", name, "--project", "comtower"],
                       capture_output=True, text=True, timeout=60, env=env)
    return r.stdout.strip()


def app():
    global _app
    if _app is None:
        cid = os.environ.get("TWITCH_CLIENT_ID") or _gcloud_secret("market-twitch-client-id")
        sec = os.environ.get("TWITCH_CLIENT_SECRET") or _gcloud_secret("market-twitch-client-secret")
        _app = (cid, sec)
    return _app


def _keychain_get(item=None):
    r = subprocess.run(["security", "find-generic-password", "-s", item or ITEM, "-w"], capture_output=True, text=True)
    return json.loads(r.stdout) if r.returncode == 0 and r.stdout.strip() else None


def _keychain_put(d, item=None):
    subprocess.run(["security", "add-generic-password", "-U", "-a", os.environ.get("USER", "desk"), "-s", item or ITEM,
                    "-w", json.dumps(d)], check=True, capture_output=True)


_signed = {}   # item -> (whether it has a saved sign-in, when looked up): a new sign-in counts within 5 minutes


def signed_in(item):
    if item not in _signed or time.time() - _signed[item][1] > 300:
        _signed[item] = (_keychain_get(item) is not None, time.time())
    return _signed[item][0]


def _post_form(url, data):
    req = urllib.request.Request(url, data=urllib.parse.urlencode(data).encode(), method="POST")
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read())
        except ValueError:
            return e.code, {}


def _helix(method, path, body=None, item=None):
    cid, _ = app()
    h = {"Client-Id": cid, "Authorization": "Bearer " + access_token(item)}
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        h["Content-Type"] = "application/json"
    req = urllib.request.Request("https://api.twitch.tv/helix" + path, data=data, method=method, headers=h)
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read() or b"{}")
        except ValueError:
            return e.code, {}


def auth(item=None):
    item = item or ITEM
    cid, sec = app()
    s, d = _post_form("https://id.twitch.tv/oauth2/device", {"client_id": cid, "scopes": SCOPES})
    if s != 200:
        sys.exit(f"device code: HTTP {s}: {d}")
    who = "the channel" if item == ITEM else f"the account that should post as {item[len(ITEM) + 1:]}"
    print(f"Open {d['verification_uri']} while signed in to Twitch as {who}, and approve.", flush=True)
    deadline = time.time() + d["expires_in"]
    while time.time() < deadline:
        time.sleep(d.get("interval", 5))
        s, t = _post_form("https://id.twitch.tv/oauth2/token", {
            "client_id": cid, "client_secret": sec, "scopes": SCOPES, "device_code": d["device_code"],
            "grant_type": "urn:ietf:params:oauth:grant-type:device_code"})
        if s == 200:
            _toks[item] = dict(access=t["access_token"], exp=time.time() + t.get("expires_in", 3600) - 60)
            _, me = _helix("GET", "/users", item=item)
            u = me["data"][0]
            _keychain_put({"refresh_token": t["refresh_token"], "user_id": u["id"], "login": u["login"]}, item)
            _toks[item]["user_id"] = u["id"]
            print(f"Signed in as {u['login']}; saved to the Keychain as {item}.")
            return
        if t.get("message") not in ("authorization_pending", "slow_down"):
            sys.exit(f"sign-in: HTTP {s}: {t}")
    sys.exit("sign-in: the code expired")


def access_token(item=None):
    item = item or ITEM
    tok = _toks.setdefault(item, {})
    if tok.get("access") and time.time() < tok["exp"]:
        return tok["access"]
    saved = _keychain_get(item)
    if not saved:
        raise RuntimeError(f"{item}: not signed in: run `python3 desk/twitch_chat.py auth`")
    cid, sec = app()
    s, t = _post_form("https://id.twitch.tv/oauth2/token", {"client_id": cid, "client_secret": sec,
                                                           "grant_type": "refresh_token", "refresh_token": saved["refresh_token"]})
    if s != 200:
        raise RuntimeError(f"refresh: HTTP {s}: {t}")
    if t.get("refresh_token") and t["refresh_token"] != saved["refresh_token"]:
        saved["refresh_token"] = t["refresh_token"]
        _keychain_put(saved, item)
    tok.update(access=t["access_token"], exp=time.time() + t.get("expires_in", 3600) - 60, user_id=saved["user_id"])
    return tok["access"]


def say(text, seat=None, label=None, item=None):
    """Send one message (Twitch's limit is 500 characters) to the channel's chat: as the channel, or
    as a seat's own account when it's signed in (auth --seat SEAT), else as the channel prefixed
    "[label] " (label defaults to the seat). item: another signed-in account's Keychain item."""
    if seat and not item:
        if signed_in(seat_item(seat)):
            item = seat_item(seat)
        else:
            text = f"[{label or seat}] {text}"
    access_token()
    channel = _toks[ITEM]["user_id"]
    item = item or ITEM
    access_token(item)
    sender = _toks[item]["user_id"]
    s, r = _helix("POST", "/chat/messages", {"broadcaster_id": channel, "sender_id": sender, "message": text[:500]}, item=item)
    ok = s == 200 and r.get("data") and r["data"][0].get("is_sent")
    if not ok:
        raise RuntimeError(f"send: HTTP {s}: {r}")
    return True


if __name__ == "__main__":
    args = sys.argv[1:]
    seat = None
    if len(args) >= 3 and args[1] == "--seat":
        seat = args[2]
        args = args[:1] + args[3:]
    if args == ["auth"]:
        auth(seat_item(seat) if seat else None)
    elif len(args) >= 2 and args[0] == "say":
        say(" ".join(args[1:]), seat=seat)
        print("sent")
    else:
        sys.exit(__doc__)
