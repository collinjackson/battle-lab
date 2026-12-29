#!/usr/bin/env python3
"""Every name the pages import from libaw's viewer (/libaw/web/js/*.js) is exported by the vendored copy.
A browser drops the whole module when one is missing, so the page never loads: stop the deploy instead."""
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
IMPORT = re.compile(r"import\s*\{([^}]*)\}\s*from\s*['\"]/libaw/(web/js/[\w./-]+\.js)['\"]")


def exports(js):
    names = set(re.findall(r"^export\s+(?:async\s+)?(?:const|let|var|function\*?|class)\s+([\w$]+)", js, re.M))
    for group in re.findall(r"^export\s*\{([^}]*)\}", js, re.M):
        names |= {x.split(" as ")[-1].strip() for x in group.split(",") if x.strip()}
    return names


def missing(web, vendor):
    out = []
    for page in sorted([*web.glob("*.js"), *web.glob("*.html")]):
        for names, src in IMPORT.findall(page.read_text()):
            f = vendor / src
            have = exports(f.read_text()) if f.exists() else set()
            out += [f"{page.name}: {n} from {src}" for n in (re.split(r"\s+as\s+", x.strip())[0] for x in names.split(",")) if n and n not in have]
    return out


if __name__ == "__main__":
    bad = missing(ROOT / "web", ROOT / "vendor/libaw")
    if bad:
        sys.exit("The vendored libaw lacks what these pages import (is LIBAW the right checkout?):\n  " + "\n  ".join(bad))
