"""No test asks GitHub about a source link: to them it never answers. test_repos.py has its own GitHub."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
import repos  # noqa: E402


@pytest.fixture(autouse=True)
def no_github(monkeypatch):
    async def silent(link):
        return None
    monkeypatch.setattr(repos, "public", silent)
