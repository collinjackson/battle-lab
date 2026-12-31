#!/usr/bin/env python3
"""Bots that connect over the bot API (docs/bot-api-operator.md): register one, turn it on or off, change its key.

    EXHIBITION_TOKEN=... tools/bot-api-admin.py list
    EXHIBITION_TOKEN=... tools/bot-api-admin.py add NAME --owner "WHO MADE IT" [--source LINK] [--hidden] [--at-once 1] [--per-day 20]
    EXHIBITION_TOKEN=... tools/bot-api-admin.py on|off|hide|show|rotate|revoke|delete NAME
    EXHIBITION_TOKEN=... tools/bot-api-admin.py source|contact NAME [TEXT]     (no TEXT: clears it)
    EXHIBITION_TOKEN=... tools/bot-api-admin.py rename NAME NEW_NAME     (not while it has a game being played or waiting, unless only its capitals change)
    EXHIBITION_TOKEN=... tools/bot-api-admin.py ladder|practice NAME on|off     (docs/bot-api-operator.md, "The ladder", "Practice games"; a hidden bot plays only in a trial)
    EXHIBITION_TOKEN=... tools/bot-api-admin.py block|unblock NAME | --account TWITCH_ID
    EXHIBITION_TOKEN=... tools/bot-api-admin.py close|open

People add their own bots at /bots. `close` stops new ones there (bots already added go on); `open` allows them again.
A bot turned off or revoked here stays off until `on` here: its owner can't turn it on. `block` turns off
every bot of the Twitch account a bot belongs to, and that account can change nothing until `unblock`.

Capitals in a NAME are shown as typed, and make no difference otherwise: RoboBot and robobot are one bot.
Anyone can pick a new bot for a playtest while it is online; a hidden one plays only the operator's.
`add` and `rotate` print a new key, this once: only its hash is kept. `rotate` ends the old key at once;
`revoke` leaves the bot without one. --key-file PATH puts a new key in a new file only you can read, instead of on the screen. --by WHO goes in the change log. --relay URL or env RELAY. Standard library only.
"""
import argparse, json, os, sys, urllib.error, urllib.request


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("do", choices=("list", "add", "on", "off", "hide", "show", "rotate", "revoke", "delete", "source", "contact", "rename", "block", "unblock", "close", "open", "ladder", "practice"))
    ap.add_argument("name", nargs="?")
    ap.add_argument("text", nargs="?", help="for source, contact, rename, ladder and practice")
    ap.add_argument("--source", help="a new bot's repository")
    ap.add_argument("--owner")
    ap.add_argument("--account", help="a Twitch id, for block and unblock")
    ap.add_argument("--at-once", type=int, default=1)
    ap.add_argument("--per-day", type=int, default=20)
    ap.add_argument("--key-file")
    ap.add_argument("--hidden", action="store_true")
    ap.add_argument("--by", default=os.environ.get("USER", "operator"))
    ap.add_argument("--relay", default=os.environ.get("RELAY", "http://localhost:8796"), help="the relay's origin (env RELAY)")
    a = ap.parse_args()
    token = os.environ.get("EXHIBITION_TOKEN")
    if not token:
        sys.exit("EXHIBITION_TOKEN isn't set in the environment.")
    if a.do not in ("list", "close", "open") and not a.name and not (a.account and a.do in ("block", "unblock")) or a.do == "add" and not a.owner or a.do == "rename" and not a.text or a.do in ("ladder", "practice") and a.text not in ("on", "off"):
        ap.error("a bot's name is needed, --owner to add one, and the new name to rename one")
    out = os.open(a.key_file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600) if a.key_file and a.do in ("add", "rotate") else None
    body = None if a.do == "list" else {"do": "details" if a.do in ("source", "contact") else a.do, "name": a.name, "by": a.by, **({"to": a.text} if a.do == "rename" else {"on": a.text == "on"} if a.do in ("ladder", "practice") else {}), **({"account": a.account} if a.account else {}), **({"source": a.source or ""} if a.do == "add" else {a.do: a.text or ""} if a.do in ("source", "contact") else {}), **({"owner": a.owner, "hidden": a.hidden, "caps": {"at_once": a.at_once, "per_day": a.per_day}} if a.do == "add" else {})}
    req = urllib.request.Request(a.relay.rstrip("/") + "/playtest/admin/api-bots", data=None if body is None else json.dumps(body).encode(),
                                 headers={"Authorization": "Bearer " + token, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            doc = json.load(r)
        if out is not None:
            os.write(out, (doc.pop("key") + "\n").encode())
        print(json.dumps(doc, indent=2))
    except urllib.error.HTTPError as e:
        sys.exit(f"HTTP {e.code}: {e.read(500).decode(errors='replace')}")


main()
