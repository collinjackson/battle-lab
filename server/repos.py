"""Whether the link an author gives is to a public repository on GitHub, for the link to it beside the bot's name (server/badges.py).

public(link) asks github.com once, what git asks before a clone. Only the status and the content type of the answer are looked at; nothing of it is read or kept.
The address is built from the link's checked parts, and one redirect is followed, to another repository on github.com (a renamed one)."""
import re

from aiohttp import ClientSession, ClientTimeout, DummyCookieJar

SITE, LIMIT_S = "https://github.com", 5
LINK = re.compile(r"https://github\.com/([A-Za-z0-9](?:[A-Za-z0-9-]{0,38})/[A-Za-z0-9_.-]{1,100})", re.A)
ASK, IS = ".git/info/refs?service=git-upload-pack", "application/x-git-upload-pack-advertisement"


def github(link):
    """"OWNER/REPO" of a plain link to a repository on GitHub, else None."""
    m = LINK.fullmatch(str(link or ""))
    return m[1] if m and m[1].split("/")[1].strip(".") and not m[1].endswith(".git") else None


async def public(link, site=SITE):
    """True; False if there is no public repository there; None if GitHub can't say now."""
    at = github(link)
    if not at:
        return False
    try:
        async with ClientSession(timeout=ClientTimeout(total=LIMIT_S), cookie_jar=DummyCookieJar(), trust_env=False) as http:
            for _ in range(2):
                async with http.get(f"{site}/{at}{ASK}", allow_redirects=False, headers={"User-Agent": "battlelab"}) as r:
                    if r.status == 200:
                        return r.content_type == IS
                    if r.status not in (301, 302, 307, 308):
                        return False if r.status in (401, 403, 404, 451) else None
                    to = r.headers.get("Location", "")
                    at = github(SITE + to[len(site):-len(ASK)]) if to.startswith(site + "/") and to.endswith(ASK) else None
                    if not at:
                        return False
            return False
    except Exception:
        return None
