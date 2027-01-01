from datetime import datetime, timezone

from stormify.cli import example_rules
from stormify.config import Config
from stormify.db import Database
from stormify.demo import load_demo, sample_alerts
from stormify.sources.nws import parse_collection
from stormify.web import create_app


def test_sample_alerts_are_current_and_marked():
    now = datetime.now(timezone.utc)
    alerts = parse_collection(sample_alerts(now))
    assert len(alerts) >= 10
    for a in alerts:
        assert a.geometry and a.description.startswith("SAMPLE DATA") and a.headline.startswith("SAMPLE: ")
        assert datetime.fromisoformat(a.sent) < now < datetime.fromisoformat(a.expires)


def test_demo_dashboard(tmp_path, sent):
    class Sink:
        name = "sink"

        def send(self, n):
            sent.append(n)

    cfg = Config(db_path=str(tmp_path / "demo.db"), secret_key="test")
    db = Database(cfg.db_path)
    load_demo(db, cfg, example_rules(), Sink())
    titles = [n.title for n in sent]
    assert any(t.startswith("EMERGENCY") for t in titles)
    assert any(t.startswith("UPDATE") and "Tornado Warning" in t for t in titles)
    assert not any("Wind Advisory" in t for t in titles)  # a dashboard-only rule
    c = create_app(cfg, db).test_client()
    assert c.get("/api/health").json["demo"] is True
    assert c.post("/login", data={"username": "demo", "password": "demo"}).status_code == 302
    assert len(c.get("/api/alerts?active=1").json["alerts"]) == len(sample_alerts()["features"])
