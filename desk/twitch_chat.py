#!/usr/bin/env python3
"""Twitch chat for the model desk: sign in once as the channel (device code), then send messages
through Helix (POST /helix/chat/messages). Standard library only.

  TWITCH_CLIENT_ID, TWITCH_CLIENT_SECRET   the Twitch app (default: from Secret Manager, project
                                           comtower, market-twitch-client-id/-secret)
  Keychain item "battlelab-twitch-chat"    the saved sign-in (refresh token), written by `auth`

  python3 desk/twitch_chat.py auth         sign in: open the link, approve, done
  python3 desk/twitch_chat.py say "text"   send one message to the channel's chat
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
ITEM = "battlelab-twitch-chat"
_app = None
_tok = {}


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


def _keychain_get():
    r = subprocess.run(["security", "find-generic-password", "-s", ITEM, "-w"], capture_output=True, text=True)
    return json.loads(r.stdout) if r.returncode == 0 and r.stdout.strip() else None


def _keychain_put(d):
    subprocess.run(["security", "add-generic-password", "-U", "-a", os.environ.get("USER", "desk"), "-s", ITEM,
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


def _helix(method, path, body=None):
    cid, _ = app()
    h = {"Client-Id": cid, "Authorization": "Bearer " + access_token()}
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


def auth():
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
            _tok.update(access=t["access_token"], exp=time.time() + t.get("expires_in", 3600) - 60)
            _, me = _helix("GET", "/users")
            u = me["data"][0]
            _keychain_put({"refresh_token": t["refresh_token"], "user_id": u["id"], "login": u["login"]})
            print(f"Signed in as {u['login']}; saved to the Keychain as {ITEM}.")
            return
        if t.get("message") not in ("authorization_pending", "slow_down"):
            sys.exit(f"sign-in: HTTP {s}: {t}")
    sys.exit("sign-in: the code expired")


def access_token():
    if _tok.get("access") and time.time() < _tok["exp"]:
        return _tok["access"]
    saved = _keychain_get()
    if not saved:
        raise RuntimeError("not signed in: run `python3 desk/twitch_chat.py auth`")
    cid, sec = app()
    s, t = _post_form("https://id.twitch.tv/oauth2/token", {"client_id": cid, "client_secret": sec,
                                                           "grant_type": "refresh_token", "refresh_token": saved["refresh_token"]})
    if s != 200:
        raise RuntimeError(f"refresh: HTTP {s}: {t}")
    if t.get("refresh_token") and t["refresh_token"] != saved["refresh_token"]:
        saved["refresh_token"] = t["refresh_token"]
        _keychain_put(saved)
    _tok.update(access=t["access_token"], exp=time.time() + t.get("expires_in", 3600) - 60, user_id=saved["user_id"])
    return _tok["access"]


def say(text):
    """Send one message (Twitch's limit is 500 characters) to the channel's own chat."""
    access_token()
    uid = _tok["user_id"]
    s, r = _helix("POST", "/chat/messages", {"broadcaster_id": uid, "sender_id": uid, "message": text[:500]})
    ok = s == 200 and r.get("data") and r["data"][0].get("is_sent")
    if not ok:
        raise RuntimeError(f"send: HTTP {s}: {r}")
    return True


if __name__ == "__main__":
    if len(sys.argv) >= 2 and sys.argv[1] == "auth":
        auth()
    elif len(sys.argv) >= 3 and sys.argv[1] == "say":
        say(" ".join(sys.argv[2:]))
        print("sent")
    else:
        sys.exit(__doc__)
