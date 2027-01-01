import io
import re

import pytest
from fixtures import collection
from werkzeug.security import generate_password_hash

from stormify import images
from stormify.engine import Engine
from stormify.models import Alert
from stormify.share import share_blocks
from stormify.sources.nws import parse_collection
from stormify.web import create_app

AFD = """
000
FXUS63 KOAX 231200
AFDOAX

Area Forecast Discussion
National Weather Service Omaha NE
512 AM CST Mon Nov 23 2026

.KEY MESSAGES...

- Snow in the river valley through
this evening.
- Dry and warmer Tuesday.

&&

.SHORT TERM /Through Tuesday/...
Issued at 400 AM CST Mon Nov 23 2026

Snow continues
over the eastern counties.

NEZ031-033-231800-
/O.NEW.KOAX.WW.Y.0012.261123T1200Z-261124T0600Z/
LAT...LON 4060 9580 4070 9590
      4080 9600
ATTN...WFO...OAX...LBF...

Location     Temp    Wind
Lincoln       34      NW 10

$$
"""


def texts(a):
    return [b["text"] for b in share_blocks(a)]


def test_codes_are_dropped_and_lines_joined():
    a = Alert(id="x", source="nws-product", event="Area Forecast Discussion", kind="Product", description=AFD)
    blocks = share_blocks(a)
    joined = "\n".join(b["text"] for b in blocks)
    for code in ("FXUS63", "AFDOAX", "NEZ031", "/O.NEW", "LAT...LON", "4080 9600", "ATTN", "$$", "&&", "000"):
        assert code not in joined
    assert "- Snow in the river valley through this evening." in texts(a)
    assert "Snow continues over the eastern counties." in texts(a)
    assert {"text": "Key messages", "pre": False, "head": True} in blocks
    assert {"text": "Short term (Through Tuesday)", "pre": False, "head": True} in blocks
    # A table keeps its columns.
    assert {"text": "Location     Temp    Wind\nLincoln       34      NW 10", "pre": True} in blocks


def test_nws_bullets_read_as_labels():
    a = Alert(id="y", source="nws", event="Winter Weather Advisory", kind="Advisory",
              nws_headline="WINTER WEATHER ADVISORY IN EFFECT UNTIL 11 PM CST THIS\nEVENING",
              description="* WHAT...Snow expected. Total snow accumulations of 2\nto 4 inches.\n\n"
                          "* WHERE...The rolling hills of Saunders County, the Platte valley, and the\nSandhills.",
              instruction="PRECAUTIONARY/PREPAREDNESS ACTIONS...\n\nSlow down and use caution\nwhile traveling.")
    assert texts(a) == [
        "WINTER WEATHER ADVISORY IN EFFECT UNTIL 11 PM CST THIS EVENING",
        "What: Snow expected. Total snow accumulations of 2 to 4 inches.",
        "Where: The rolling hills of Saunders County, the Platte valley, and the Sandhills.",
        "Precautionary/preparedness actions",
        "Slow down and use caution while traveling.",
    ]


def test_dotted_headline_inside_a_paragraph():
    a = next(x for x in parse_collection(collection()) if "emergency" in x.tags)
    assert texts(a)[0].startswith("TORNADO EMERGENCY FOR LITTLE ROCK. This is")


@pytest.fixture
def client(db, cfg, channels, tmp_path, monkeypatch):
    cfg.cache_dir = str(tmp_path / "cache")
    u = db.get_user(name="alex")
    db.set_password(u["id"], generate_password_hash("pw"))
    Engine(db, cfg, channel_factory=channels).process(parse_collection(collection()))
    app = create_app(cfg, db)
    app.testing = True
    c = app.test_client()
    c.post("/login", data={"username": "alex", "password": "pw"})
    return c


def test_alert_carries_share_info_and_themed_map(client, monkeypatch):
    pytest.importorskip("PIL.Image")
    from PIL import Image
    monkeypatch.setattr(images.Renderer, "_tile", lambda self, z, x, y: Image.new("RGB", (256, 256), (200, 200, 200)))
    lite = client.get("/api/alerts?hours=0&lite=1").json["alerts"]
    a = next(x for x in lite if x["event"] == "Tornado Warning" and x.get("geometry"))
    info = client.get("/api/alert", query_string={"id": a["id"]}).json["share"]
    assert info["themed"] and info["image"].startswith("/api/alert/share-map.png?id=")
    assert info["blocks"] and all("text" in b for b in info["blocks"])
    for theme in ("light", "dark"):
        r = client.get(info["image"] + "&theme=" + theme)
        assert r.status_code == 200 and r.mimetype == "image/png"
        img = Image.open(io.BytesIO(r.data))
        assert img.size == (images.SHARE_W, images.SHARE_H)
        corner = img.convert("RGB").getpixel((images.SHARE_W - 2, images.SHARE_H - 2))  # behind the attribution
        assert (sum(corner) > 400) == (theme == "light")
    assert client.get("/api/alert/share-map.png?id=nope").status_code == 404


def test_share_theme_setting(client):
    assert client.get("/api/meta").json["share_theme"] == "auto"
    assert client.put("/api/settings", json={"share_theme": "purple"}).status_code == 400
    assert client.put("/api/settings", json={"share_theme": "light"}).status_code == 200
    assert client.get("/api/meta").json["share_theme"] == "light"


def test_dashboard_has_share_and_settings(client):
    html = client.get("/").data
    assert b'id="settings-btn"' in html and b'id="s-share-theme"' in html and b'id="share-preview"' in html


def test_old_share_maps_are_deleted(tmp_path):
    import os
    import time
    r = images.Renderer(str(tmp_path), "ua")
    old = tmp_path / "share" / "dark" / "ab" / "old.png"
    new = tmp_path / "share" / "light" / "cd" / "new.png"
    for f in (old, new):
        f.parent.mkdir(parents=True)
        f.write_bytes(b"png")
    two_days = time.time() - 2 * 86400
    os.utime(old, (two_days, two_days))
    assert r.prune_share_maps() == 1
    assert not old.exists() and new.exists()


class WxSession:
    """Basemap tiles in gray, radar and precip type as solid colors, NOAA's legend as JSON."""
    def __init__(self, fail=False):
        self.headers, self.calls, self.fail = {}, [], fail

    def get(self, url, headers=None, timeout=None):
        from PIL import Image
        from test_spc_swpc import FakeResp
        self.calls.append(url)
        if self.fail and ("iastate" in url or "ncep" in url):
            return FakeResp(None, 503)
        if "GetLegendGraphic" in url:
            return FakeResp({"Legend": [{"rules": [{"symbolizers": [{"Raster": {"colormap": {"entries": [
                {"label": "S", "color": "#00ffff", "opacity": "1.0"},
                {"label": "H", "color": "#ff00ff", "opacity": "1.0"},
                {"label": "none", "color": "#000000", "opacity": "0"}]}}}]}]}]})
        if "GetMap" in url:
            w = int(re.search(r"width=(\d+)", url).group(1))
            h = int(re.search(r"height=(\d+)", url).group(1))
            img = Image.new("RGBA", (w, h), (0, 0, 255, 255))
        elif "iastate" in url:
            img = Image.new("RGBA", (256, 256), (0, 255, 0, 255))
        else:
            img = Image.new("RGB", (256, 256), (128, 128, 128))
        out = io.BytesIO()
        img.save(out, "PNG")
        resp = FakeResp(None)
        resp.content = out.getvalue()
        return resp


def test_share_map_carries_the_weather_layer(tmp_path):
    pytest.importorskip("PIL.Image")
    from PIL import Image
    a = next(x for x in parse_collection(collection()) if x.event == "Tornado Warning")
    sess = WxSession()
    r = images.Renderer(str(tmp_path), "ua", session=sess)
    corner = (300, 5)  # outside the shape, clear of the key and the attribution

    plain = Image.open(io.BytesIO(r.share_map(a, a.geometry))).convert("RGB")
    assert plain.getpixel(corner) == (128, 128, 128)
    assert not any("iastate" in u or "ncep" in u for u in sess.calls)

    radar = Image.open(io.BytesIO(r.share_map(a, a.geometry, layer="radar", opacity=1.0))).convert("RGB")
    assert radar.size == (images.SHARE_W, images.SHARE_H)
    assert radar.getpixel(corner) == (0, 255, 0)
    half = Image.open(io.BytesIO(r.share_map(a, a.geometry, layer="radar", opacity=0.5))).convert("RGB")
    g = half.getpixel(corner)
    assert 60 < g[0] < 70 and 185 < g[1] < 195

    ptype = Image.open(io.BytesIO(r.share_map(a, a.geometry, layer="ptype", opacity=1.0))).convert("RGB")
    assert ptype.getpixel(corner) == (0, 0, 255)
    assert r.ptype_legend() == [("Snow", "#00ffff"), ("Hail", "#ff00ff")]
    # The key's swatches are in the bottom-left corner.
    px = {ptype.getpixel((x, y)) for x in range(0, 300) for y in range(images.SHARE_H - 60, images.SHARE_H)}
    assert (0, 255, 255) in px and (255, 0, 255) in px

    # If the layer doesn't load, the map is still drawn.
    r2 = images.Renderer(str(tmp_path / "b"), "ua", session=WxSession(fail=True))
    down = Image.open(io.BytesIO(r2.share_map(a, a.geometry, layer="ptype"))).convert("RGB")
    assert down.getpixel(corner) == (128, 128, 128)


def test_share_map_endpoint_layer(client, monkeypatch):
    pytest.importorskip("PIL.Image")
    asked = []
    real = images.Renderer.share_map
    monkeypatch.setattr(images.Renderer, "_tile", lambda self, z, x, y: None)
    monkeypatch.setattr(images.Renderer, "_weather", lambda self, layer, *a: asked.append(layer))
    monkeypatch.setattr(images.Renderer, "share_map", lambda self, *a, **k: asked.append(k) or real(self, *a, **k))
    lite = client.get("/api/alerts?hours=0&lite=1").json["alerts"]
    a = next(x for x in lite if x["event"] == "Tornado Warning" and x.get("geometry"))
    url = client.get("/api/alert", query_string={"id": a["id"]}).json["share"]["image"]
    r = client.get(url + "&theme=dark&layer=radar&opacity=0.8")
    assert r.status_code == 200 and r.headers["Cache-Control"] == "no-cache"
    assert any(isinstance(k, dict) and k["layer"] == "radar" and k["opacity"] == 0.8 and k["others"] == []
               for k in asked) and "radar" in asked
    asked.clear()
    r = client.get(url + "&theme=dark&layer=bogus")
    assert "private" in r.headers["Cache-Control"] and not any(x in ("radar", "ptype") for x in asked)


# ---- other hazards around the alert on a share map ------------------------------------------------
def _square(lon, lat, size=0.5):
    return {"type": "Polygon", "coordinates": [[[lon, lat], [lon + size, lat], [lon + size, lat + size],
                                                [lon, lat + size], [lon, lat]]]}


def _future(hours=6):
    from datetime import datetime, timedelta, timezone
    return (datetime.now(timezone.utc) + timedelta(hours=hours)).strftime("%Y-%m-%dT%H:%M:%SZ")


def test_active_shapes_are_whats_in_the_feed_now(db):
    keep = Alert(id="wwy", source="nws", event="Winter Weather Advisory", kind="Advisory", office="GID",
                 expires=_future(), geometry=_square(-96, 41))
    zoned = Alert(id="zoned", source="nws", event="Winter Weather Advisory", kind="Advisory", office="OAX",
                  expires=_future(), zones=["NEZ066"])
    gone = Alert(id="gone", source="nws", event="Wind Advisory", kind="Advisory", expires=_future(),
                 geometry=_square(-95, 41))
    cancel = Alert(id="can", source="nws", event="Winter Storm Warning", kind="Warning", message_type="Cancel",
                   expires=_future(), geometry=_square(-95, 41))
    test = Alert(id="test", source="nws", event="Tornado Warning", kind="Warning", status="Test",
                 expires=_future(), geometry=_square(-95, 41))
    over = Alert(id="over", source="nws", event="Wind Advisory", kind="Advisory", expires="2020-01-01T00:00:00Z",
                 geometry=_square(-95, 41))
    for a in (keep, zoned, gone, cancel, test, over):
        db.insert_alert(a)
    db.set_active(["gone"])
    db.set_active(["wwy", "zoned", "can", "test", "over"])
    rows = {r["id"]: r for r in db.active_shapes()}
    assert set(rows) == {"wwy", "zoned"}
    assert rows["wwy"]["geometry"] == keep.geometry and rows["wwy"]["office"] == "GID"
    assert rows["zoned"]["geometry"] is None and rows["zoned"]["zones"] == ["NEZ066"]


def test_share_map_draws_and_lists_nearby_hazards(tmp_path, monkeypatch):
    pytest.importorskip("PIL.Image")
    from PIL import Image
    monkeypatch.setattr(images.Renderer, "_tile", lambda self, z, x, y: Image.new("RGB", (256, 256), (20, 20, 20)))
    r = images.Renderer(str(tmp_path), "ua")
    main = Alert(id="wsw", source="nws", event="Winter Storm Warning", kind="Warning", office="OAX")
    geom = _square(-96.5, 41)
    gid = Alert(id="gid", source="nws", event="Winter Weather Advisory", kind="Advisory", office="GID")
    oax = Alert(id="oax", source="nws", event="Winter Weather Advisory", kind="Advisory", office="OAX")
    far = Alert(id="far", source="nws", event="Wind Advisory", kind="Advisory", office="MIA")
    same = Alert(id="old", source="nws", event="Winter Storm Warning", kind="Warning", office="OAX")
    others = [(gid, _square(-96, 40.6)), (oax, _square(-97, 41.2)), (far, _square(-80.5, 25.5)),
              (same, geom)]
    shown = r.nearby(main, geom, others)
    assert [o.id for o, _ in shown] == ["gid", "oax"] or [o.id for o, _ in shown] == ["oax", "gid"]
    plain = Image.open(io.BytesIO(r.share_map(main, geom))).convert("RGB")
    img = Image.open(io.BytesIO(r.share_map(main, geom, others=shown))).convert("RGB")
    assert plain.size == (images.SHARE_W, images.SHARE_H)
    # A key below the map: a header and one row for the advisories (both offices).
    assert img.size[0] == images.SHARE_W and img.size[1] > images.SHARE_H
    # The GID advisory's part outside the warning is tinted its color.
    z, cx, cy = images.pick_view(geom, images.SHARE_W, images.SHARE_H, pad=80)
    x, y = images.world_px(-95.9, 40.95, z)
    px = img.getpixel((int(x - cx + images.SHARE_W / 2), int(y - cy + images.SHARE_H / 2)))
    base = plain.getpixel((int(x - cx + images.SHARE_W / 2), int(y - cy + images.SHARE_H / 2)))
    assert px != base and px[2] > base[2]  # Winter Weather Advisory is #7b68ee
    # Cached per set of hazards shown.
    a1 = r.cached_share_map(main, geom, others=shown)
    a2 = r.cached_share_map(main, geom, others=shown[:1])
    assert a1 != a2 and len(list((tmp_path / "share").rglob("*.png"))) == 2


def test_share_map_endpoint_adds_active_neighbors(client, db, monkeypatch):
    pytest.importorskip("PIL.Image")
    from PIL import Image
    monkeypatch.setattr(images.Renderer, "_tile", lambda self, z, x, y: Image.new("RGB", (256, 256), (20, 20, 20)))
    main = Alert(id="wsw-now", source="nws", event="Winter Storm Warning", kind="Warning", office="OAX",
                 expires=_future(), geometry=_square(-96.5, 41))
    adv = Alert(id="wwy-now", source="nws", event="Winter Weather Advisory", kind="Advisory", office="GID",
                expires=_future(), geometry=_square(-96, 40.6))
    for a in (main, adv):
        db.insert_alert(a)
    url = "/api/alert/share-map.png?id=wsw-now&theme=dark"
    assert Image.open(io.BytesIO(client.get(url).data)).size == (images.SHARE_W, images.SHARE_H)
    db.set_active(["wsw-now", "wwy-now"])
    assert Image.open(io.BytesIO(client.get(url).data)).size[1] > images.SHARE_H
    # An alert that's over doesn't get today's hazards drawn around it.
    old = Alert(id="wsw-old", source="nws", event="Winter Storm Warning", kind="Warning", office="OAX",
                expires="2020-01-01T00:00:00Z", geometry=_square(-96.5, 41))
    db.insert_alert(old)
    r = client.get("/api/alert/share-map.png?id=wsw-old&theme=dark")
    assert Image.open(io.BytesIO(r.data)).size == (images.SHARE_W, images.SHARE_H)


# ---- speed: only the alerts on the map are read, and maps with a weather layer are kept per scan ----
def test_bbox_of_shapes():
    from stormify.models import geometry_bbox
    assert geometry_bbox(_square(-96, 41)) == (-96, 41, -95.5, 41.5)
    both = {"type": "GeometryCollection", "geometries": [_square(-96, 41), {"type": "Point", "coordinates": [-90, 35]}]}
    assert geometry_bbox(both) == (-96, 35, -90, 41.5)
    assert geometry_bbox(None) is None and geometry_bbox({"type": "Polygon", "coordinates": []}) is None
    # Across the dateline a plain box would cover the whole world: no box, so it's never skipped.
    aleutians = {"type": "LineString", "coordinates": [[179.5, 52], [-179.5, 52]]}
    assert geometry_bbox(aleutians) is None


def test_active_shapes_skips_alerts_off_the_map(db):
    here = Alert(id="here", source="nws", event="Winter Weather Advisory", kind="Advisory", expires=_future(),
                 geometry=_square(-96, 41))
    far = Alert(id="far", source="nws", event="Wind Advisory", kind="Advisory", expires=_future(),
                geometry=_square(-80.5, 25.5))
    zoned = Alert(id="zoned", source="nws", event="Wind Advisory", kind="Advisory", expires=_future(), zones=["FLZ072"])
    for a in (here, far, zoned):
        db.insert_alert(a)
    db.set_active(["here", "far", "zoned"])
    assert {r["id"] for r in db.active_shapes()} == {"here", "far", "zoned"}
    # No shape yet means no box on file, so it's still handed back for the caller to look at.
    assert {r["id"] for r in db.active_shapes((-98, 40, -94, 43))} == {"here", "zoned"}
    # Once the poller gives it a shape, it has a box like any other.
    db.set_alert_geometry("zoned", _square(-80.4, 25.6), "zones")
    assert {r["id"] for r in db.active_shapes((-98, 40, -94, 43))} == {"here"}
    assert {r["id"] for r in db.active_shapes((-81, 25, -80, 26))} == {"far", "zoned"}


def test_view_bounds_cover_what_nearby_shows(tmp_path):
    pytest.importorskip("PIL.Image")
    r = images.Renderer(str(tmp_path), "ua")
    main = Alert(id="wsw", source="nws", event="Winter Storm Warning", kind="Warning", office="OAX")
    geom = _square(-96.5, 41)
    w, s, e, n = r.view_bounds(main, geom)
    assert w < -96.5 and e > -96.0 and s < 41.0 and n > 41.5 and e - w < 10
    # A storm track across the dateline: no box, so nothing is skipped.
    storm = Alert(id="tc", source="nhc", event="Typhoon")
    assert r.view_bounds(storm, {"type": "LineString", "coordinates": [[170, 20], [-170, 25]]}) is None


def test_share_map_with_radar_is_kept_until_the_next_scan(tmp_path, monkeypatch):
    pytest.importorskip("PIL.Image")
    from PIL import Image
    monkeypatch.setattr(images.Renderer, "_tile", lambda self, z, x, y: Image.new("RGB", (256, 256), (20, 20, 20)))
    drawn = []

    def weather(self, layer, z, left, top, w, h):
        drawn.append(layer)
        return Image.new("RGBA", (w, h), (0, 200, 0, 255)) if layer == "radar" else None

    monkeypatch.setattr(images.Renderer, "_weather", weather)
    now = [1_000_000.0]
    monkeypatch.setattr(images.time, "time", lambda: now[0])
    r = images.Renderer(str(tmp_path), "ua")
    a = Alert(id="wsw", source="nws", event="Winter Storm Warning", kind="Warning", office="OAX")
    geom = _square(-96.5, 41)
    first = r.cached_share_map(a, geom, layer="radar", opacity=0.6)
    assert r.cached_share_map(a, geom, layer="radar", opacity=0.6) == first and drawn == ["radar"]
    r.cached_share_map(a, geom, layer="radar", opacity=0.9)   # another opacity is another picture
    now[0] += 300                                             # and so is the next scan
    r.cached_share_map(a, geom, layer="radar", opacity=0.6)
    assert drawn == ["radar"] * 3
    # A layer that didn't load isn't kept: the next share tries again.
    r.cached_share_map(a, geom, layer="ptype")
    r.cached_share_map(a, geom, layer="ptype")
    assert drawn[3:] == ["ptype", "ptype"]
