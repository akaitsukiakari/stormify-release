import gzip
import json

import pytest
from fixtures import collection
from werkzeug.security import generate_password_hash

from stormify.config import Config
from stormify.db import utcnow
from stormify.engine import Engine
from stormify.models import Alert
from stormify.sources.nws import parse_collection
from stormify.web import create_app


@pytest.fixture
def client(db, cfg, channels):
    u = db.get_user(name="alex")
    db.set_password(u["id"], generate_password_hash("pw"))
    Engine(db, cfg, channel_factory=channels).process(parse_collection(collection()))
    app = create_app(cfg, db)
    app.testing = True
    return app.test_client()


def login(c):
    return c.post("/login", data={"username": "alex", "password": "pw"})


def test_requires_login(client):
    assert client.get("/").status_code == 302
    assert client.get("/api/alerts").status_code == 401


def test_bad_password(client):
    r = client.post("/login", data={"username": "alex", "password": "nope"})
    assert b"Wrong username or password" in r.data


def test_health_is_public_and_reports_staleness(client, db):
    r = client.get("/api/health")
    assert r.status_code == 503 and r.json["status"] == "stale"
    db.update_heartbeat(last_success_at=utcnow())
    r = client.get("/api/health")
    assert r.status_code == 200 and r.json["status"] == "ok"


def test_feed_and_filters(client):
    login(client)
    assert client.get("/").status_code == 200
    all_ = client.get("/api/alerts?hours=0").json["alerts"]
    assert len(all_) == len(collection()["features"])
    pushed = client.get("/api/alerts?hours=0&action=push").json["alerts"]
    assert len(pushed) == 6
    oax = client.get("/api/alerts?hours=0&office=oax").json["alerts"]
    assert oax and all(a["office"] == "OAX" for a in oax)
    # The dashboard's multi-select sends each pick as its own parameter.
    two = client.get("/api/alerts?hours=0&office=OAX&office=OUN").json["alerts"]
    assert {a["office"] for a in two} == {"OAX", "OUN"}
    q = client.get("/api/alerts?hours=0&q=baseball").json["alerts"]
    assert len(q) == 1 and q[0]["office"] == "OUN"
    meta = client.get("/api/meta").json
    assert "OAX" in meta["offices"] and meta["time_display"] == ["local", "event", "zulu"]


def test_rules_roundtrip_and_validation(client):
    login(client)
    rules = client.get("/api/rules").json["rules"]
    assert rules
    assert client.put("/api/rules", json={"rules": rules}).json["count"] == len(rules)
    bad = client.put("/api/rules", json={"rules": [{"name": "x", "filters": {"include_regex": ["("]}}]})
    assert bad.status_code == 400
    dl = client.get("/api/rules?download=1")
    assert "attachment" in dl.headers["Content-Disposition"]


def test_settings_masks_token(client):
    login(client)
    r = client.put("/api/settings", json={"channels": {"ntfy": {"topic": "t", "token": "secret"}},
                                          "time_display": ["zulu", "bogus"]})
    s = r.json["settings"]
    assert s["channels"]["ntfy"]["token"] == "********"
    assert s["time_display"] == ["zulu"]


def test_map_key_reaches_dashboard(client, cfg):
    login(client)
    assert b'data-map-key=""' in client.get("/").data
    cfg.map_key = "abc123"
    assert b'data-map-key="abc123"' in client.get("/").data


def test_favicon_served_and_linked(client):
    assert b"favicon.svg" in client.get("/login").data
    r = client.get("/static/favicon.svg")
    assert r.status_code == 200 and b"<svg" in r.data


def test_feed_total_lite_and_single_alert(client):
    login(client)
    n = len(collection()["features"])
    full = client.get("/api/alerts?hours=0").json
    assert full["total"] == n and any(a.get("description") for a in full["alerts"])
    # A limit below the match count still reports how many matched.
    capped = client.get("/api/alerts?hours=0&limit=2").json
    assert len(capped["alerts"]) == 2 and capped["total"] == n
    pushed = client.get("/api/alerts?hours=0&action=push&limit=1").json
    assert pushed["total"] == 6
    lite = client.get("/api/alerts?hours=0&lite=1").json["alerts"]
    assert len(lite) == n
    assert all("description" not in a and "zones" not in a for a in lite)
    assert all("geometry" in a and "area_desc" in a for a in lite)
    one = client.get("/api/alert", query_string={"id": lite[0]["id"]}).json["alert"]
    assert one["id"] == lite[0]["id"] and "description" in one
    assert client.get("/api/alert?id=nope").status_code == 404


def _add_nhc(db):
    db.insert_alert(Alert(id="nhc1", source="nhc", event="Tropical Cyclone Public Advisory", kind="Advisory",
                          office="NHC", headline="Hurricane Test Public Advisory Number 4",
                          sent="2026-10-01T21:00:00-04:00", description="long text",
                          params={"storm": "Hurricane Test", "atcf": "AL092026"}))


def test_lite_feed_matches_full_feed_without_the_bulk(client, db):
    _add_nhc(db)
    login(client)
    full = client.get("/api/alerts?hours=0").json
    lite = client.get("/api/alerts?hours=0&lite=1").json
    assert [a["id"] for a in lite["alerts"]] == [a["id"] for a in full["alerts"]]
    assert lite["total"] == full["total"]
    for f, a in zip(full["alerts"], lite["alerts"]):
        for k in ("event", "office", "kind", "tags", "geometry", "area_desc", "sent", "expires", "action", "reason"):
            assert a[k] == f[k], k
    nws = next(a for a in lite["alerts"] if a["source"] == "nws")
    assert nws["params"] == {} and "headline" not in nws
    nhc = next(a for a in lite["alerts"] if a["id"] == "nhc1")
    assert nhc["params"] == {"storm": "Hurricane Test"}
    assert nhc["headline"] == "Hurricane Test Public Advisory Number 4"


def test_lite_feed_answers_304_when_nothing_changed(client):
    login(client)
    r = client.get("/api/alerts?hours=0&lite=1")
    assert r.headers["ETag"]
    again = client.get("/api/alerts?hours=0&lite=1", headers={"If-None-Match": r.headers["ETag"]})
    assert again.status_code == 304 and again.data == b""


def test_selected_alert_outside_the_filters_is_added_trimmed(client, db):
    _add_nhc(db)
    login(client)
    first = client.get("/api/alerts?hours=0&lite=1&kind=Watch&id=nhc1").json["alerts"][0]
    assert first["id"] == "nhc1" and "description" not in first
    assert first["params"] == {"storm": "Hurricane Test"}


def test_offices_script_loads_before_the_dashboard(client):
    login(client)
    page = client.get("/").data
    assert page.index(b"offices.js") < page.index(b"app.js")
    assert b"OAX:" in client.get("/static/offices.js").data


def test_rules_page_groups_and_preview(client, db):
    login(client)
    page = client.get("/rules")
    assert page.status_code == 200 and b"rules.js" in page.data
    assert client.put("/api/settings", json={"office_groups": {"home": "OAX"}}).status_code == 400
    r = client.put("/api/settings", json={"office_groups": {"home": ["oax", "KLZK"]}})
    assert r.json["settings"]["office_groups"] == {"home": ["LZK", "OAX"]}
    rules = [{"name": "Home warnings", "kinds": ["Warning"], "scope": {"groups": ["home"]}},
             {"name": "Logged watches", "kinds": ["Watch"], "scope": {"nationwide": True}, "action": "log"}]
    p = client.post("/api/rules/preview", json={"rules": rules}).json
    assert p["alerts"] == len(collection()["features"])
    home, watches = p["rules"]
    assert home["push"] >= 2 and dict(home["events"])["Tornado Warning"] >= 2
    assert watches["push"] == 0 and watches["log"] == 1
    assert client.post("/api/rules/preview", json={"rules": [{"name": "x", "bogus": 1}]}).status_code == 400
    # The engine honors the saved group too.
    assert client.put("/api/rules", json={"rules": rules}).json["ok"]
    u = db.get_user(name="alex")
    eng = Engine(db, Config(db_path=db.path), channel_factory=lambda s: [])
    assert eng._rules_for(u)[0].group_offices == frozenset({"OAX", "LZK"})


def test_dashboard_links_to_rules(client):
    login(client)
    assert b'href="/rules"' in client.get("/").data


def test_zone_built_shapes_come_from_api_zones_not_the_feed(client, db):
    login(client)
    watch = next(a for a in client.get("/api/alerts?hours=0&lite=1").json["alerts"] if a["event"] == "Tornado Watch")
    square = [[[[-97, 37], [-96, 37], [-96, 38], [-97, 37]]]]
    db.set_zone_shape("KSC173", square)
    db.set_zone_shape("KSC015", None)
    db.set_alert_geometry(watch["id"], {"type": "MultiPolygon", "coordinates": square}, "zones")
    lite = client.get("/api/alerts?hours=0&lite=1").json["alerts"]
    w = next(a for a in lite if a["id"] == watch["id"])
    assert "geometry" not in w and w["zones"] == ["KSC173", "KSC015"]
    assert w["params"] == {"geometry_source": "zones"}
    assert all("zones" not in a for a in lite if a["id"] != watch["id"])
    # Updates of one alert share a thread, so the map can draw just the latest.
    assert all("thread_key" in a for a in lite) and w["thread_key"] == "KICT.TO.A.0412.2026"
    # The selected-alert path trims the same way.
    extra = client.get(f"/api/alerts?hours=0&lite=1&kind=Outlook&id={watch['id']}").json["alerts"][0]
    assert "geometry" not in extra and extra["zones"] == ["KSC173", "KSC015"]
    # The full alert still carries its shape (the sheet and notification pictures use it).
    assert client.get("/api/alert", query_string={"id": watch["id"]}).json["alert"]["geometry"]["coordinates"] == square

    r = client.get("/api/zones/KSC")
    assert r.json == {"KSC015": None, "KSC173": square}
    assert "max-age" in r.headers["Cache-Control"]
    assert client.get("/api/zones/KSC", headers={"If-None-Match": r.headers["ETag"]}).status_code == 304
    packed = client.get("/api/zones/KSC", headers={"Accept-Encoding": "gzip"})
    assert packed.headers["Content-Encoding"] == "gzip" and packed.headers["ETag"] == r.headers["ETag"]
    assert json.loads(gzip.decompress(packed.data)) == r.json
    db.set_zone_shape("KSC015", square)  # a new lookup changes the answer
    assert client.get("/api/zones/KSC").json["KSC015"] == square
    assert client.get("/api/zones/KSZ").json == {}
    assert client.get("/api/zones/ks").status_code == 400


def test_older_database_reads_the_slow_way_until_backfilled(cfg):
    from stormify.db import Database
    db = Database(cfg.db_path)
    uid = db.create_user("alex", None, {})
    Engine(db, cfg, channel_factory=lambda s: []).process(parse_collection(collection()))
    before = db.query_feed_json(uid, limit=2000)
    # As if these were archived before alert_lite existed.
    db.conn.execute("DELETE FROM alert_lite")
    db.conn.execute("PRAGMA user_version=0")
    assert not Database(cfg.db_path).lite_ready()
    assert db.query_feed_json(uid, limit=2000) == before
    while db.backfill_lite(batch=3):
        assert db.query_feed_json(uid, limit=2000) == before
    assert db.lite_ready() and db.query_feed_json(uid, limit=2000) == before
    db.conn.execute("UPDATE alerts SET first_seen='2000-01-01T00:00:00Z'")
    db.prune(30)
    assert db.conn.execute("SELECT COUNT(*) FROM alert_lite").fetchone()[0] == 0


def test_rule_matches_and_test_push(client, monkeypatch):
    import stormify.web.app as webapp
    from conftest import FakeChannel
    got = []
    monkeypatch.setattr(webapp, "channels_for_user", lambda s: [FakeChannel(got)])
    login(client)
    rule = {"name": "OAX warnings", "kinds": ["Warning"], "scope": {"offices": ["OAX"]}, "priority": 4,
            "enabled": False}
    m = client.post("/api/rules/matches", json={"rule": rule}).json
    assert m["matches"] and all(x["office"] == "OAX" and x["kind"] in ("Warning", "Emergency") for x in m["matches"])
    first = m["matches"][0]
    assert first["title"] and "TEST" not in first["title"]
    # Newest match by default, marked TEST, at the rule's loudness.
    r = client.post("/api/rules/test-push", json={"rule": rule}).json
    assert r["ok"] and not r["sample"] and r["alert_id"] == first["id"]
    assert got[-1].title.startswith("TEST ") and got[-1].is_test and got[-1].priority == 4
    # A chosen match.
    other = m["matches"][-1]
    r = client.post("/api/rules/test-push", json={"rule": rule, "alert_id": other["id"]}).json
    assert r["alert_id"] == other["id"]
    # Nothing matches yet: a made-up sample, still in the rule's format.
    none = {"name": "Tsunami", "events": ["Tsunami Warning"], "scope": {"offices": ["JAN"]}}
    assert client.post("/api/rules/matches", json={"rule": none}).json["matches"] == []
    r = client.post("/api/rules/test-push", json={"rule": none}).json
    assert r["sample"] and got[-1].title == "TEST Tsunami Warning · JAN"
    assert client.post("/api/rules/test-push", json={"rule": {"name": "x", "bogus": 1}}).status_code == 400


def test_delete_all_rules(client, db):
    login(client)
    assert client.get("/api/rules").json["rules"]
    assert client.put("/api/rules", json={"rules": []}).json["count"] == 0
    assert client.get("/api/rules").json["rules"] == []


def test_active_only_still_includes_the_opened_alert(client):
    login(client)
    every = client.get("/api/alerts?hours=0&lite=1").json["alerts"]
    active = {a["id"] for a in client.get("/api/alerts?hours=0&lite=1&active=1").json["alerts"]}
    expired = next(a["id"] for a in every if a["id"] not in active)
    got = client.get(f"/api/alerts?hours=0&lite=1&active=1&id={expired}").json["alerts"]
    assert got[0]["id"] == expired


def test_catch_all_matches_skip_what_other_rules_cover(client):
    login(client)
    rest = {"name": "Everything else, OAX", "scope": {"offices": ["OAX"]}, "action": "log", "fallback": True}
    warnings = {"name": "OAX warnings", "kinds": ["Warning"], "scope": {"offices": ["OAX"]}}
    alone = client.post("/api/rules/matches", json={"rule": rest}).json["matches"]
    assert any(m["kind"] == "Warning" for m in alone)
    left = client.post("/api/rules/matches", json={"rule": rest, "others": [warnings]}).json["matches"]
    assert left and all(m["office"] == "OAX" and m["kind"] not in ("Warning", "Emergency") for m in left)
    # A turned-off rule leaves its alerts to the catch-all.
    off = client.post("/api/rules/matches", json={"rule": rest, "others": [{**warnings, "enabled": False}]}).json
    assert len(off["matches"]) == len(alone)


def test_remove_alert_from_its_rule_and_undo(client):
    from fixtures import by_id
    from stormify.sources.nws import parse_feature
    login(client)
    rules = [{"name": "OAX all", "scope": {"offices": ["OAX"]}},
             {"name": "Tornadoes", "events": ["Tornado Warning"], "scope": {"nationwide": True}, "enabled": False}]
    assert client.put("/api/rules", json={"rules": rules}).status_code == 200
    aid = parse_feature(by_id("tor1")).id
    opts = client.get("/api/alert?id=" + aid).json["remove"]
    assert [o["name"] for o in opts] == ["OAX all"]
    stale = client.post("/api/alert/remove", json={"id": aid, "index": 0, "name": "Renamed", "how": "event"})
    assert stale.status_code == 409
    r = client.post("/api/alert/remove", json={"id": aid, "index": 0, "name": "OAX all", "how": "event"}).json
    assert r["change"] == "excluded" and r["still"] == []
    saved = client.get("/api/rules").json["rules"]
    assert saved[0]["exclude_events"] == ["Tornado Warning"]
    assert client.get("/api/alert?id=" + aid).json["remove"] == []
    assert client.put("/api/rules", json={"rules": r["undo"]}).status_code == 200
    assert "exclude_events" not in client.get("/api/rules").json["rules"][0]


def test_home_view_and_my_offices(client, db):
    login(client)
    m = client.get("/api/meta").json
    assert m["home_view"] is None and isinstance(m["my_offices"], list)
    assert m["office_points"]["GRB"] == [44.50, -88.11] or len(m["office_points"]["GRB"]) == 2
    u = db.get_user(name="alex")
    db.replace_rules(u["id"], [{"name": "home", "scope": {"offices": ["koax", "GID"], "groups": ["south"]}},
                               {"name": "off", "enabled": False, "scope": {"offices": ["LBF"]}}])
    client.put("/api/settings", json={"office_groups": {"south": ["LZK"]}})
    assert client.get("/api/meta").json["my_offices"] == ["GID", "LZK", "OAX"]
    assert client.put("/api/settings", json={"home_view": [40.81, -96.70, 8]}).status_code == 200
    assert client.get("/api/meta").json["home_view"] == [40.81, -96.70, 8.0]
    for bad in ([1, 2], [95, -97, 8], [41, -97, 40], "here"):
        assert client.put("/api/settings", json={"home_view": bad}).status_code == 400
    assert client.put("/api/settings", json={"home_view": None}).status_code == 200
    assert client.get("/api/meta").json["home_view"] is None


def test_dashboard_has_the_layers_panel_and_phone_sheet(client):
    login(client)
    html = client.get("/").data
    for piece in (b'id="layers"', b'data-preset="warnings"', b'data-preset="nomarine"', b'data-preset="mine"',
                  b'id="lp-outlooks"', b'id="lp-radar"', b'id="feed-head"', b'id="sheet-head"', b'id="menu-btn"',
                  b'id="s-home-here"', b'id="s-home-gps"'):
        assert piece in html, piece


# ---- search index and retention -------------------------------------------------------------------
def _old(db, alert_id, days):
    from datetime import datetime, timedelta, timezone
    when = (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")
    db.conn.execute("UPDATE alerts SET first_seen=? WHERE id=?", (when, alert_id))


def test_search_uses_the_index_and_matches_word_starts(client, db):
    from stormify.db import fts_query
    login(client)
    assert db.fts and db.fts_ready()
    find = lambda q: {a["event"] for a in client.get("/api/alerts", query_string={"hours": 0, "lite": 1, "q": q}).json["alerts"]}
    assert find("baseball") == {"Severe Thunderstorm Warning"}
    assert find("torn emerg") == {"Tornado Warning"}          # both words, each as a word start
    assert find("OUN") == {"Severe Thunderstorm Warning"}     # the office is searchable
    assert find("zzzz") == set()
    assert fts_query('2" hail') == '"2"""* AND "hail"*' and fts_query(' " ') is None
    assert find('"') == find("")                              # nothing to look for: no filter, no error


def test_search_scans_until_an_older_database_is_indexed(cfg):
    from stormify.db import Database
    db = Database(cfg.db_path)
    uid = db.create_user("u")
    for a in parse_collection(collection()):
        db.insert_alert(a)
    # As if these were archived before the index existed.
    db.conn.execute("DELETE FROM alert_fts")
    db.conn.execute("DELETE FROM alert_fts_map")
    db.conn.execute("DELETE FROM flags")
    db = Database(cfg.db_path)
    assert not db.fts_ready()
    assert len(db.query_feed_json(uid, q="baseball")) == 1    # the slow way still answers
    while db.backfill_fts(batch=4):
        pass
    assert db.fts_ready() and len(db.query_feed_json(uid, q="baseball")) == 1
    assert db.backfill_fts() == 0


def test_text_products_are_pruned_sooner_unless_pushed(db):
    uid = db.get_user(name="alex")["id"]
    mk = lambda i, source: Alert(id=i, source=source, event="Area Forecast Discussion" if source != "nws" else "Flood Warning",
                                 kind="Product" if source != "nws" else "Warning", description=f"words {i}")
    for i, source in (("afd-old", "nws-product"), ("afd-pushed", "nws-product"), ("afd-new", "nws-product"),
                      ("flw-old", "nws"), ("flw-ancient", "nws")):
        db.insert_alert(mk(i, source))
    with db.tx() as c:
        db.record_decision(c, "afd-pushed", uid, "push", "matched", ["r"])
        db.record_decision(c, "afd-old", uid, "log", "no rule matched", [])
    for i, days in (("afd-old", 20), ("afd-pushed", 20), ("afd-new", 3), ("flw-old", 20), ("flw-ancient", 90)):
        _old(db, i, days)
    assert db.prune(60, 14) == 2
    assert db.known_alert_ids(["afd-old", "afd-pushed", "afd-new", "flw-old", "flw-ancient"]) == {"afd-pushed", "afd-new", "flw-old"}
    # Gone from the search index too.
    assert [i for i, _ in db.query_feed_json(uid, q="words")] and "afd-old" not in {i for i, _ in db.query_feed_json(uid, q="words")}
    assert db.conn.execute("SELECT COUNT(*) FROM alert_fts_map").fetchone()[0] == 3
    # 0 for products means they live as long as alerts; a limit stops a pass early.
    assert db.prune(60, 0) == 0
    _old(db, "afd-new", 30)
    _old(db, "afd-pushed", 30)
    assert db.prune(0, 14) == 1 and db.known_alert_ids(["afd-pushed"]) == {"afd-pushed"}


def test_installable_as_an_app(client):
    m = client.get("/manifest.webmanifest")      # no login: the browser asks on its own
    assert m.status_code == 200 and m.json["display"] == "standalone" and m.json["start_url"] == "/"
    sizes = {i["sizes"] for i in m.json["icons"]}
    assert sizes == {"192x192", "512x512"}
    for i in m.json["icons"]:
        assert client.get(i["src"]).status_code == 200
    sw = client.get("/sw.js")
    assert sw.status_code == 200 and b"fetch" not in sw.data and "javascript" in sw.headers["Content-Type"]
    login(client)
    assert b'rel="manifest"' in client.get("/").data


def test_storm_reports_endpoint(client, db):
    from test_lsr import LSR
    login(client)
    assert client.get("/api/reports").json["reports"] == []
    db.insert_alert(Alert(id="lsr1", source="nws-product", event="Local Storm Report", kind="Product", office="OAX",
                          description=LSR.replace("06/01/2026", utc_date(0)).replace("06/02/2026", utc_date(0)),
                          params={"productCode": "LSR"}))
    got = client.get("/api/reports?hours=72").json
    assert {r["group"] for r in got["reports"]} == {"hail", "wind", "tornado"} and got["hours"] == 72
    assert client.get("/api/reports?hours=0").json["hours"] == 72     # "all time" is capped


def utc_date(days_ago):
    from datetime import datetime, timedelta, timezone
    return (datetime.now(timezone.utc) - timedelta(days=days_ago, hours=12)).strftime("%m/%d/%Y")


def test_remove_choices_exceptions_mutes_and_undo(client, db):
    from fixtures import by_id
    from stormify.sources.nws import parse_feature
    login(client)
    rules = [{"name": "OAX all", "scope": {"offices": ["OAX", "GID"]}}]
    assert client.put("/api/rules", json={"rules": rules}).status_code == 200
    a = parse_feature(by_id("wwy1"))
    got = client.get("/api/alert?id=" + a.id).json
    assert got["about"]["event"] == "Winter Weather Advisory" and got["about"]["muted"] is None and got["about"]["zones"]
    post = lambda **kw: client.post("/api/alert/remove", json={"id": a.id, **kw})
    r = post(index=0, name="OAX all", how="event_office", then="quiet").json
    assert r["change"] == "exception" and r["then"] == "quiet" and r["what"] == "Winter Weather Advisory from OAX"
    assert client.get("/api/rules").json["rules"][0]["exceptions"][0]["then"] == "quiet"
    assert client.get("/api/alert?id=" + a.id).json["remove"][0]["now"] == "quiet"
    assert post(index=0, name="OAX all", how="phrase", text="zz").status_code == 400
    # Account-wide: no rule index needed, and the undo hands the mutes back.
    m = post(how="mute_event_office").json
    assert m["change"] == "muted" and m["undo_mutes"] == []
    assert client.get("/api/alert?id=" + a.id).json["about"]["muted"] == "Winter Weather Advisory from OAX"
    s = post(how="snooze", hours=6).json
    assert s["until"] > utcnow() and len(client.get("/api/settings").json["settings"]["mutes"]) == 2
    t = post(how="mute_thread").json
    assert t["change"] == "muted" and len(t["undo_mutes"]) == 2
    assert client.put("/api/settings", json={"mutes": m["undo_mutes"]}).status_code == 200
    assert client.get("/api/settings").json["settings"].get("mutes") == []
    assert client.put("/api/settings", json={"mutes": [{"note": "nothing"}]}).status_code == 400
    emergency = parse_feature(by_id("tor2"))
    assert client.post("/api/alert/remove", json={"id": emergency.id, "how": "mute_event"}).status_code == 400


def test_what_i_got_counts_pushes_and_what_a_draft_would_stop(client, db):
    login(client)
    rules = client.get("/api/rules").json["rules"]
    got = client.post("/api/rules/stats", json={"rules": rules, "days": 30}).json
    assert got["total"] > 0 and got["still"] == got["total"]
    top = got["rows"][0]
    assert {"event", "office", "rules", "count", "still", "quiet", "sample"} <= set(top) and top["rules"]
    events = sorted({g["event"] for g in got["rows"]})
    muted = client.post("/api/rules/stats", json={"rules": rules, "mutes": [{"events": events}]}).json
    stopped = [g for g in muted["rows"] if not g["still"]]
    assert stopped and muted["still"] < muted["total"] and all(g["why"].startswith("muted") for g in stopped)
    top = stopped[0]
    for r in rules:
        if r["name"] in top["rules"]:
            r["exceptions"] = [{"events": [top["event"]], "then": "quiet"}]
    quiet = client.post("/api/rules/stats", json={"rules": rules}).json
    assert quiet["still"] == quiet["total"] and sum(g["quiet"] for g in quiet["rows"]) > 0
    assert client.post("/api/rules/stats", json={"rules": [{"name": "x", "exceptions": [{}]}]}).status_code == 400
