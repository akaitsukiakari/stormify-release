"""`stormify demo`: the dashboard with made-up alerts, so you can look around without any setup.

Runs the bundled sample alerts through the real engine and the example rules, into a throwaway
database that is deleted when you stop it. Nothing is polled and nothing leaves the machine except
the browser's own requests for map tiles and radar; pushes are printed here instead of being sent.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from importlib import resources
from zoneinfo import ZoneInfo

from werkzeug.security import generate_password_hash

from .config import Config
from .db import Database
from .delivery import Notification
from .engine import Engine
from .sources.nws import parse_collection

USER = PASSWORD = "demo"
TIMEZONE = "America/Chicago"
HOME_VIEW = [40.9, -95.9, 7]  # eastern Nebraska, where most of the sample alerts are


class PrintChannel:
    name = "print"

    def send(self, n: Notification) -> None:
        print(f"\n[push, priority {n.priority}] {n.title}\n    " + n.body.replace("\n", "\n    "))


def sample_alerts(now: datetime | None = None) -> dict:
    """The bundled alerts, with every time moved so they were issued in the last few hours."""
    data = json.loads(resources.files("stormify").joinpath("sample/alerts.json").read_text())
    shift = (now or datetime.now(timezone.utc)) - datetime.fromisoformat(data["sample_time"])

    zone = ZoneInfo(TIMEZONE)  # NWS times carry the issuing office's offset

    def move(iso: str) -> str:
        return (datetime.fromisoformat(iso) + shift).astimezone(zone).isoformat(timespec="seconds")

    for f in data["features"]:
        p = f["properties"]
        for key in ("sent", "effective", "onset", "expires", "ends"):
            p[key] = move(p[key])
        for ref in p["references"]:
            ref["sent"] = move(ref["sent"])
    return data


def load_demo(db: Database, cfg: Config, rules: list[dict], channel=None) -> None:
    """A demo user with the example rules, and the sample alerts run through them one at a time."""
    cfg.demo, cfg.quiet_first_run = True, False
    uid = db.create_user(USER, generate_password_hash(PASSWORD),
                         {"timezone": TIMEZONE, "time_display": ["local", "zulu"],
                          "home_view": HOME_VIEW})
    db.replace_rules(uid, rules)
    engine = Engine(db, cfg, channel_factory=lambda settings: [channel or PrintChannel()])
    alerts = sorted(parse_collection(sample_alerts()), key=lambda a: datetime.fromisoformat(a.sent))
    for a in alerts:
        engine.process([a])
    db.set_active([a.id for a in alerts])
