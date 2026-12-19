#!/usr/bin/env python3
"""Twitch chat for the model desk: sign in once as the channel (device code), then send messages
through Helix (POST /helix/chat/messages). Standard library only.

  TWITCH_CLIENT_ID, TWITCH_CLIENT_SECRET   the Twitch app (default: from Secret Manager, project
                                           comtower, market-twitch-client-id/-secret)
  Keychain item "battlelab-twitch-chat"    the saved sign-in (refresh token), written by `auth`

  python3 desk/twitch_chat.py auth         sign in: open the link, approve, done
  python3 desk/twitch_chat.py say "text"   send one message to the channel's chat
  python3 desk/twitch_chat.py auth flakintelligence            sign in another account (AS_ITEMS)
  python3 desk/twitch_chat.py say-as flakintelligence "text"   send as that account, in the channel's chat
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
ITEM = "battlelab-twitch-chat"          # the channel's own sign-in (battlelabtv)
AS_ITEMS = {"flakintelligence": "flakintelligence-twitch-chat"}   # other accounts that post in the channel
_app = None
_toks = {}   # Keychain item -> {access, exp, user_id}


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
    print(f"Open {d['verification_uri']} while signed in to Twitch as the channel, and approve.", flush=True)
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
        raise RuntimeError("not signed in: run `python3 desk/twitch_chat.py auth`")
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


def say(text, as_user=None):
    """Send one message (Twitch's limit is 500 characters) to the channel's chat, as the channel or,
    with as_user (a key of AS_ITEMS, signed in with `auth AS_USER`), as that account."""
    access_token()
    channel = _toks[ITEM]["user_id"]
    item = AS_ITEMS[as_user] if as_user else ITEM
    access_token(item)
    sender = _toks[item]["user_id"]
    s, r = _helix("POST", "/chat/messages", {"broadcaster_id": channel, "sender_id": sender, "message": text[:500]}, item=item)
    ok = s == 200 and r.get("data") and r["data"][0].get("is_sent")
    if not ok:
        raise RuntimeError(f"send: HTTP {s}: {r}")
    return True


if __name__ == "__main__":
    if len(sys.argv) >= 2 and sys.argv[1] == "auth":
        auth(AS_ITEMS[sys.argv[2]] if len(sys.argv) >= 3 else None)
    elif len(sys.argv) >= 4 and sys.argv[1] == "say-as":
        say(" ".join(sys.argv[3:]), as_user=sys.argv[2])
        print("sent")
    elif len(sys.argv) >= 3 and sys.argv[1] == "say":
        say(" ".join(sys.argv[2:]))
        print("sent")
    else:
        sys.exit(__doc__)
