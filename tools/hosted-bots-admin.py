#!/usr/bin/env python3
"""Open-source bots that run on Battle Lab (docs/hosted-bots-operator.md): what was submitted, and approval for ranked games.

    EXHIBITION_TOKEN=... tools/hosted-bots-admin.py list
    EXHIBITION_TOKEN=... tools/hosted-bots-admin.py approve NAME SHA256 --read-build --owner-checked
    EXHIBITION_TOKEN=... tools/hosted-bots-admin.py withdraw SHA256
    EXHIBITION_TOKEN=... tools/hosted-bots-admin.py retry NAME
    EXHIBITION_TOKEN=... tools/hosted-bots-admin.py submit NAME --owner WHO --repo URL --tag TAG --file FILE.wasm --license MIT [--hidden]

`approve` first checks, with GitHub's `gh attestation verify`, that the module was built from the commit it names by the
Arena's build workflow in its owner's repository. That proves which commit and build script made it, not what the
script does, so read build.sh and the source at that commit too, and say so with --read-build. Anyone can submit somebody
else's public bot: it shows who submitted it beside who owns the repository, so make sure they're the same person (ask, or
have them put their Twitch name in the repository), and say so with --owner-checked. It prints the bot's bots.json entry; a person commits it, between seasons. `withdraw` stops a module being played, listed or served.
`submit` adds a bot of Battle Lab's own, or a new version of it; everyone else uses /bots.
--relay URL or env RELAY. Needs gh for `approve`.
"""
import argparse, hashlib, json, os, subprocess, sys, tempfile, urllib.error, urllib.request

WORKFLOW = "collinjackson/libaw-arena/.github/workflows/build-bot.yml"
# As it is on main, exactly: a fork's commit can be named through this repository too (@refs/pull/N/head, or @SHA), and
# GitHub would sign for whatever build-bot.yml says there.
IDENTITY = f"https://github.com/{WORKFLOW}@refs/heads/main"


def attested(sub, wasm):
    """Whether GitHub signed that this file came from that commit through the Arena's workflow; (ok, what gh said)."""
    with tempfile.NamedTemporaryFile(suffix=".wasm") as f:
        f.write(wasm)
        f.flush()
        r = subprocess.run(["gh", "attestation", "verify", f.name, "--repo", sub["repo"].removeprefix("https://github.com/"), "--cert-identity", IDENTITY,
                            "--source-digest", sub["commit"], "--deny-self-hosted-runners"], capture_output=True, text=True)
    return r.returncode == 0, (r.stderr or r.stdout).strip()[-600:]


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("do", choices=("list", "approve", "withdraw", "retry", "submit"))
    ap.add_argument("name", nargs="?")
    ap.add_argument("sha256", nargs="?")
    ap.add_argument("--read-build", action="store_true", help="you read build.sh and the source at that commit")
    ap.add_argument("--owner-checked", action="store_true", help="you checked that whoever submitted it owns the repository")
    for k in ("owner", "repo", "tag", "file", "license"):
        ap.add_argument("--" + k)
    ap.add_argument("--hidden", action="store_true")
    ap.add_argument("--by", default=os.environ.get("USER", "operator"))
    ap.add_argument("--relay", default=os.environ.get("RELAY", "http://localhost:8796"))
    a = ap.parse_args()
    token, base = os.environ.get("EXHIBITION_TOKEN"), a.relay.rstrip("/")
    if not token:
        sys.exit("EXHIBITION_TOKEN isn't set in the environment.")

    def call(body=None):
        req = urllib.request.Request(base + "/playtest/admin/modules", data=None if body is None else json.dumps({**body, "by": a.by}).encode(),
                                     headers={"Authorization": "Bearer " + token, "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            sys.exit(f"HTTP {e.code}: {e.read(500).decode(errors='replace')}")
    if a.do == "list":
        return print(json.dumps(call(), indent=2))
    if a.do == "retry":
        return print(json.dumps(call({"do": "retry", "name": a.name})))
    if a.do == "submit":
        return print(json.dumps(call({"do": "submit", "name": a.name, "owner": a.owner, "hidden": a.hidden, "module": {k: getattr(a, k) for k in ("repo", "tag", "file", "license")}})))
    if a.do == "withdraw":
        return print(json.dumps(call({"do": "withdraw", "sha256": a.sha256 or a.name})))
    sub = next((s for s in call()["subs"] if s["bot"] == a.name and s["sha256"] == a.sha256 and s["status"] == "passed"), None)
    if not sub:
        sys.exit("no version of that bot with that sha256 passed its checks (see: list)")
    print(f"{a.name} {sub['tag']}: read {sub['repo']}/tree/{sub['commit']} (build.sh, the source, the license: {sub['license']}; GitHub sees {sub['found']})")
    with urllib.request.urlopen(f"{base}/playtest/api/hosted-bots/{a.sha256}.wasm", timeout=60) as r:
        wasm = r.read()
    if hashlib.sha256(wasm).hexdigest() != a.sha256:
        sys.exit("the stored module has another sha256")
    print(f"Submitted by {sub.get('twitch') or ('Battle Lab itself, nobody' if sub['account'] == 'operator' else '(unknown)')} on Twitch (contact: {sub.get('contact') or 'none given'}); the repository belongs to {sub['repo'].split('/')[3]} on GitHub.")
    ok, said = attested(sub, wasm)
    print(said)
    if not ok:
        sys.exit("Not approved: GitHub has no attestation that the Arena's workflow built this module from that commit.")
    if not a.read_build:
        sys.exit("Attested. Not approved yet: read the build script and source, then run this again with --read-build.")
    if not a.owner_checked:
        sys.exit("Not approved yet: make sure whoever submitted it owns the repository, then run this again with --owner-checked.")
    print(json.dumps(call({"do": "approve", "name": a.name, "sha256": a.sha256, "how": f"attested by {WORKFLOW}; build and source read; submitter owns the repository"})["entry"], indent=1))


if __name__ == "__main__":
    main()
