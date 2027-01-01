import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))

from stormify.cli import example_rules  # noqa: E402
from stormify.config import Config  # noqa: E402
from stormify.db import Database  # noqa: E402


class FakeChannel:
    name = "fake"

    def __init__(self, sink):
        self.sink = sink

    def send(self, n):
        self.sink.append(n)


@pytest.fixture
def cfg(tmp_path):
    return Config(db_path=str(tmp_path / "t.db"), quiet_first_run=False, secret_key="test")


@pytest.fixture
def db(cfg):
    d = Database(cfg.db_path)
    uid = d.create_user("alex", None, {"timezone": "America/Chicago",
                                        "channels": {"ntfy": {"topic": "x"}}})
    d.replace_rules(uid, example_rules())
    return d


@pytest.fixture
def sent():
    return []


@pytest.fixture
def channels(sent):
    return lambda settings: [FakeChannel(sent)]


@pytest.fixture(autouse=True)
def no_prerender(request, monkeypatch):
    """Engines don't draw maps ahead of pushes in tests (that would fetch map tiles), except in
    tests that ask for it with the `prerender` marker."""
    if request.node.get_closest_marker("prerender"):
        return
    from stormify.engine import Engine
    monkeypatch.setattr(Engine, "_prerender", lambda self, a, n: None)
