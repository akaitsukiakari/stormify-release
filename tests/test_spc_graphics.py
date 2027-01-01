import io

import pytest
from test_spc_swpc import FakeResp, FakeSession
from werkzeug.security import generate_password_hash

from stormify import engine as engine_mod
from stormify import spc_graphics
from stormify.engine import Engine
from stormify.sources.nws_products import parse_product
from stormify.sources.spc import parse_md
from stormify.web import create_app

PIL = pytest.importorskip("PIL.Image")

SEL = """000
WWUS20 KWNS 030130
SEL3

   URGENT - IMMEDIATE BROADCAST REQUESTED
   Tornado Watch Number 703
   NWS Storm Prediction Center Norman OK
"""
WWP = """000
WWUS40 KWNS 030130
WWP3

TORNADO WATCH PROBABILITIES FOR WT 0703
NWS STORM PREDICTION CENTER NORMAN OK

WT 0703
PROBABILITY TABLE:
"""


def product(awips, text, sent="2026-11-03T01:30:00+00:00", code=None):
    body = text if awips in text else f"000\nFNUS21 KWNS 111200\n{awips}\n\n{text}"
    return parse_product({"@id": f"https://api.weather.gov/products/{awips}-{sent}",
                          "productCode": code or awips[:3], "issuingOffice": "KWNS",
                          "issuanceTime": sent, "productText": body})


def gif(frames=1, size=(40, 30), repeat_first=False):
    imgs = [PIL.new("RGB", size, (i * 40, 100, 100)) for i in range(frames)]
    if repeat_first:
        imgs.insert(0, imgs[0])
    out = io.BytesIO()
    imgs[0].save(out, "GIF", save_all=frames > 1, append_images=imgs[1:])
    return out.getvalue()


def test_watch_number():
    assert spc_graphics.watch_number(SEL) == 703
    assert spc_graphics.watch_number(WWP) == 703
    assert spc_graphics.watch_number("Severe Thunderstorm Watch Number 12") == 12
    assert spc_graphics.watch_number("nothing here") is None


def test_sources():
    urls, latest = spc_graphics.source(product("SEL3", SEL))
    assert urls[0].endswith("/products/watch/ww0703_overview.gif") and not latest
    assert urls[1].endswith("/products/watch/2026/ww0703_overview.gif")
    assert spc_graphics.source(product("WWP3", WWP))[0][0].endswith("ww0703_overview.gif")
    assert spc_graphics.source(product("FWDDY1", "Day 1 fire"))[0][0].endswith("/fire_wx/day1otlk_fire.png")
    assert spc_graphics.source(product("FWDD38", "Day 3-8 fire"))[0][0].endswith("day38otlk_fire.gif")
    assert spc_graphics.source(product("SWOD48", "Day 4-8", code="SWO")) == (
        ["https://www.spc.noaa.gov/products/exper/day4-8/day48prob.gif"], True)
    # Not SPC, or SPC's other text: nothing.
    assert spc_graphics.source(product("PNSOAX", "hi", code="PNS")) is None
    # An MD gets SPC's graphic only when it has no polygon to draw.
    md = parse_md({"@id": "md1", "issuanceTime": "2026-11-03T01:30:00+00:00",
                   "productText": "Mesoscale Discussion 2440\nAreas affected...OK\n"})
    assert md.geometry is None
    assert spc_graphics.source(md)[0][0].endswith("/products/md/mcd2440.png")
    md.geometry = {"type": "Polygon", "coordinates": [[[-97, 35], [-96, 35], [-96, 36], [-97, 35]]]}
    assert spc_graphics.source(md) is None


def test_freshness():
    a = product("FWDDY1", "x", sent="2026-11-11T05:22:00+00:00")
    sent = spc_graphics._sent(a)
    assert spc_graphics._fits("Wed, 11 Nov 2026 05:24:06 GMT", sent, True)
    assert not spc_graphics._fits("Tue, 10 Nov 2026 20:00:00 GMT", sent, True)   # last issuance's
    assert not spc_graphics._fits("Wed, 11 Nov 2026 17:00:00 GMT", sent, True)   # next issuance's
    assert spc_graphics._fits("Wed, 11 Nov 2026 17:00:00 GMT", sent, False)      # redrawn watch map
    assert spc_graphics._fits(None, sent, True)


def test_animation_becomes_a_grid():
    png = spc_graphics.to_png(gif(frames=5, repeat_first=True))  # like day48prob.gif
    img = PIL.open(io.BytesIO(png))
    assert img.format == "PNG" and img.size == (80, 90)  # 2 columns, 3 rows
    big = spc_graphics.to_png(gif(size=(1630, 1110)))
    assert PIL.open(io.BytesIO(big)).width == spc_graphics.MAX_WIDTH


def test_fetch_waits_for_this_issuance_and_caches(tmp_path):
    a = product("SEL3", SEL)
    old = FakeResp(None, 200, {"Last-Modified": "Mon, 03 Nov 2025 01:41:05 GMT"})  # last year's 703
    old.content = gif()
    sess = FakeSession({"/watch/ww0703_overview.gif": old})
    assert spc_graphics.fetch(a, str(tmp_path), "ua", session=sess) is None
    new = FakeResp(None, 200, {"Last-Modified": "Tue, 03 Nov 2026 01:41:05 GMT"})
    new.content = gif()
    sess = FakeSession({"/watch/ww0703_overview.gif": new})
    data = spc_graphics.fetch(a, str(tmp_path), "ua", session=sess)
    assert data and data.startswith(b"\x89PNG")
    sess = FakeSession({})
    assert spc_graphics.fetch(a, str(tmp_path), "ua", session=sess) == data and sess.calls == []


def test_picture_follows_the_push(db, cfg, channels, sent, monkeypatch):
    cfg.public_url = "https://wx.example.com"
    uid = db.get_user(name="alex")["id"]
    db.replace_rules(uid, [{"name": "SPC products", "kinds": ["Product"], "scope": {"offices": ["SPC"]}}])
    ready = {"now": False}
    clock = {"t": 1000.0}
    monkeypatch.setattr(engine_mod.time, "time", lambda: clock["t"])
    eng = Engine(db, cfg, channel_factory=channels, picture_ready=lambda a: ready["now"])
    eng.process([product("SEL3", SEL)])
    # Goes out at once, without the picture, carrying the id the update will reuse.
    assert len(sent) == 1 and sent[0].image_url is None and sent[0].sequence_id
    assert len(db.list_followups()) == 1
    assert eng.release_followups() == 0 and len(sent) == 1   # SPC hasn't posted it yet
    ready["now"] = True
    assert eng.release_followups() == 1
    assert len(sent) == 2 and sent[1].sequence_id == sent[0].sequence_id
    assert sent[1].image_url.startswith("https://wx.example.com/img/") and sent[1].image_name == "spc.png"
    assert sent[1].title == sent[0].title and db.list_followups() == []

    # Never posted: stop checking after the window.
    ready["now"] = False
    eng.process([product("WWP3", WWP, sent="2026-11-03T01:31:00+00:00")])
    assert len(sent) == 3 and len(db.list_followups()) == 1
    clock["t"] += engine_mod.FOLLOWUP_SECONDS
    assert eng.release_followups() == 0 and db.list_followups() == [] and len(sent) == 3


def test_ready_picture_goes_out_with_the_push(db, cfg, channels, sent):
    cfg.public_url = "https://wx.example.com"
    uid = db.get_user(name="alex")["id"]
    db.replace_rules(uid, [{"name": "SPC products", "kinds": ["Product"], "scope": {"offices": ["SPC"]}}])
    eng = Engine(db, cfg, channel_factory=channels, picture_ready=lambda a: True)
    eng.process([product("SEL3", SEL)])
    assert sent[0].image_url and sent[0].sequence_id is None and db.list_followups() == []


def test_ntfy_payload_carries_sequence_id():
    from stormify.delivery.base import Notification
    from stormify.delivery.ntfy import NtfyChannel
    ch = NtfyChannel({"topic": "t"})
    assert "sequence_id" not in ch.payload(Notification(title="a", body="b"))
    assert ch.payload(Notification(title="a", body="b", sequence_id="s1"))["sequence_id"] == "s1"


def test_image_route_serves_spc_graphic(db, cfg, channels, sent, tmp_path, monkeypatch):
    cfg.public_url = "https://wx.example.com"
    cfg.cache_dir = str(tmp_path / "cache")
    uid = db.get_user(name="alex")["id"]
    db.replace_rules(uid, [{"name": "SPC products", "kinds": ["Product"], "scope": {"offices": ["SPC"]}}])
    a = product("FWDDY1", "Day 1 fire weather", sent="2026-11-11T05:22:00+00:00")
    Engine(db, cfg, channel_factory=channels, picture_ready=lambda a: True).process([a])
    token = sent[0].image_url.rsplit("/", 1)[-1]
    db.set_password(uid, generate_password_hash("pw"))
    app = create_app(cfg, db)
    app.testing = True
    c = app.test_client()
    monkeypatch.setattr(spc_graphics.requests, "Session", lambda: FakeSession({}))
    assert c.get("/img/" + token).status_code == 404  # SPC hasn't posted it
    resp = FakeResp(None, 200, {"Last-Modified": "Wed, 11 Nov 2026 05:24:06 GMT"})
    resp.content = gif()
    monkeypatch.setattr(spc_graphics.requests, "Session",
                        lambda: FakeSession({"/fire_wx/day1otlk_fire.png": resp}))
    r = c.get("/img/" + token)
    assert r.status_code == 200 and r.mimetype == "image/png"
