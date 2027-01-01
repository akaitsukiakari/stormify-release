import io

import pytest
from fixtures import collection
from test_spc_swpc import FakeResp, FakeSession, outlook_fc, parse_outlook
from werkzeug.security import generate_password_hash

from stormify import images
from stormify.engine import Engine
from stormify.sources.nws import parse_collection
from stormify.web import create_app

PIL = pytest.importorskip("PIL.Image")


def tile_bytes(color=(90, 110, 90)):
    out = io.BytesIO()
    PIL.new("RGB", (256, 256), color).save(out, "PNG")
    return out.getvalue()


class TileResp(FakeResp):
    def __init__(self):
        super().__init__(None)
        self.content = tile_bytes()


def renderer(tmp_path):
    sess = FakeSession({".png": TileResp()})
    return images.Renderer(str(tmp_path / "cache"), "ua", session=sess), sess


def test_pick_view_fits_small_and_large_shapes():
    small = {"type": "Polygon", "coordinates": [[[-96.7, 40.8], [-96.4, 40.8], [-96.4, 41.0], [-96.7, 40.8]]]}
    big = {"type": "Polygon", "coordinates": [[[-110, 30], [-85, 30], [-85, 45], [-110, 30]]]}
    assert pick_z(small) == 10 and pick_z(big) <= 5


def test_dateline_track_stays_together():
    # A Pacific storm whose track crosses 180°: without unwrapping, the view spans the whole world.
    g = {"type": "GeometryCollection", "geometries": [
        {"type": "Point", "coordinates": [-178.5, 20.0]},
        {"type": "LineString", "coordinates": [[-178.5, 20.0], [179.0, 21.0], [176.0, 22.5]]},
    ]}
    u = images.unwrap_lons(g)
    assert u["geometries"][0]["coordinates"] == [-178.5, 20.0]
    assert u["geometries"][1]["coordinates"] == [[-178.5, 20.0], [-181.0, 21.0], [-184.0, 22.5]]
    assert g["geometries"][1]["coordinates"][1] == [179.0, 21.0]  # original left alone
    assert pick_z(u) >= 5 and pick_z(g) <= 3


def pick_z(g):
    return images.pick_view(g)[0]


def test_render_polygon_and_tile_cache(tmp_path):
    a = next(x for x in parse_collection(collection()) if x.event == "Tornado Warning")
    r, sess = renderer(tmp_path)
    png = r.cached_render(a, a.geometry)
    img = PIL.open(io.BytesIO(png))
    assert img.size == (images.WIDTH, images.HEIGHT)
    fetched = len(sess.calls)
    assert fetched >= 1
    # The shape's red shows up in the middle of the map.
    px = img.convert("RGB").getpixel((images.WIDTH // 2, images.HEADER + (images.HEIGHT - images.HEADER) // 2))
    assert px[0] > px[1] and px[0] > px[2]
    # Second render: image cache. A different alert in the same area: tile cache.
    assert r.cached_render(a, a.geometry) == png
    r.render(a, a.geometry)
    assert len(sess.calls) == fetched


def test_render_outlook_and_tile_failure(tmp_path):
    o = parse_outlook(outlook_fc(), 1)
    r = images.Renderer(str(tmp_path / "c"), "ua", session=FakeSession({}))  # every tile 404s
    png = r.render(o, o.geometry)
    assert PIL.open(io.BytesIO(png)).size == (images.WIDTH, images.HEIGHT)


def test_drawable():
    alerts = {a.event: a for a in parse_collection(collection())}
    assert images.drawable(alerts["Tornado Warning"]) and images.drawable(alerts["Tornado Watch"])


def test_engine_attaches_image_link_only_with_public_url(db, cfg, channels, sent):
    Engine(db, cfg, channel_factory=channels).process(parse_collection(collection()))
    assert sent and all(n.image_url is None for n in sent)
    sent.clear()
    db2_alerts = parse_collection(collection())
    for a in db2_alerts:
        a.id += "-2"
        a.thread_key += "-2"
    cfg.public_url = "https://wx.example.com"
    Engine(db, cfg, channel_factory=channels).process(db2_alerts)
    with_img = [n for n in sent if n.image_url]
    assert with_img and all(n.image_url.startswith("https://wx.example.com/img/") for n in with_img)


def test_image_route(db, cfg, channels, sent, tmp_path, monkeypatch):
    cfg.public_url = "https://wx.example.com"
    cfg.cache_dir = str(tmp_path / "cache")
    Engine(db, cfg, channel_factory=channels).process(parse_collection(collection()))
    n = next(n for n in sent if n.image_url and "Tornado Warning" in n.title)
    token = n.image_url.rsplit("/", 1)[-1]
    monkeypatch.setattr(images.Renderer, "_tile", lambda self, z, x, y: None)
    u = db.get_user(name="alex")
    db.set_password(u["id"], generate_password_hash("pw"))
    app = create_app(cfg, db)
    app.testing = True
    c = app.test_client()
    r = c.get("/img/" + token)  # no login needed
    assert r.status_code == 200 and r.mimetype == "image/png"
    assert PIL.open(io.BytesIO(r.data)).size == (images.WIDTH, images.HEIGHT)
    assert c.get("/img/not-a-token.png").status_code == 404


def test_md_picture_spells_out_the_risks(tmp_path):
    from stormify.sources.spc import parse_md
    text = ("Mesoscale Discussion 2451\nAreas affected...Parts of eastern Oklahoma\n\n"
            "Concerning...Severe potential...Tornado Watch likely\n\n"
            "Probability of Watch Issuance...80 percent\n\n"
            "LAT...LON   34999578 35849520 36379420 34999578\n\n"
            "MOST PROBABLE PEAK TORNADO INTENSITY...85-115 MPH\n"
            "MOST PROBABLE PEAK WIND GUST...55-70 MPH\n"
            "MOST PROBABLE PEAK HAIL SIZE...1.50-2.50 IN\n")
    a = parse_md({"@id": "md", "issuanceTime": "2026-11-11T19:25:00+00:00", "productText": text})
    assert images.md_lines(a) == [
        "Areas: Parts of eastern Oklahoma",
        "Concerning: Severe potential · Tornado Watch likely",
        "Watch probability: 80%",
        "Peak: Tornado 85-115 mph · Wind 55-70 mph · Hail 1.50-2.50 in",
    ]
    r = images.Renderer(str(tmp_path / "c"), "ua", session=FakeSession({}))
    img = PIL.open(io.BytesIO(r.render(a, a.geometry)))
    assert img.width == images.WIDTH and img.height > images.HEIGHT  # strip below the map


@pytest.mark.prerender
def test_map_is_drawn_before_the_push(db, cfg, channels, sent, tmp_path, monkeypatch):
    cfg.public_url = "https://wx.example.com"
    cfg.cache_dir = str(tmp_path / "cache")
    monkeypatch.setattr(images.Renderer, "_tile", lambda self, z, x, y: None)
    Engine(db, cfg, channel_factory=channels).process(parse_collection(collection()))
    n = next(n for n in sent if n.image_url and "Tornado Warning" in n.title)
    assert list((tmp_path / "cache" / "img").rglob("*.png"))  # on disk before the phone asks
    assert n.image_url.startswith("https://wx.example.com/img/")


def test_wpc_mpd_gets_a_map(tmp_path):
    from stormify.sources.nws_products import parse_product
    text = ("000\nAWUS01 KWNH 121653\nFFGMPD\nMPD #1101\n\n"
            "Mesoscale Precipitation Discussion 1101\nNWS Weather Prediction Center College Park MD\n\n"
            "Areas affected...Southeast Louisiana, southern Mississippi\n\n"
            "Concerning...Heavy rainfall...Flash flooding possible\n\n"
            "Valid 121652Z - 122200Z\n\n"
            "LAT...LON   31519046 31479000 30908930 30258950 30449080 31519046\n")
    a = parse_product({"@id": "https://api.weather.gov/products/mpd1", "productCode": "FFG",
                       "issuingOffice": "KWNH", "issuanceTime": "2026-11-12T16:53:00+00:00", "productText": text})
    assert a.kind == "Product" and a.geometry["type"] == "Polygon" and images.drawable(a)
    assert images.md_lines(a) == ["Areas: Southeast Louisiana, southern Mississippi",
                                  "Concerning: Heavy rainfall · Flash flooding possible"]
    r = images.Renderer(str(tmp_path / "c"), "ua", session=FakeSession({}))
    assert PIL.open(io.BytesIO(r.render(a, a.geometry))).height > images.HEIGHT
    # Other text products still go without a picture.
    b = parse_product({"@id": "https://api.weather.gov/products/afd1", "productCode": "AFD",
                       "issuingOffice": "KOAX", "productText": "000\nFXUS63 KOAX 121200\nAFDOAX\n"})
    assert not images.drawable(b)


def test_dashboard_and_pictures_share_colors():
    import re
    from pathlib import Path
    js = (Path(images.__file__).parent / "web" / "static" / "app.js").read_text()
    block = js[js.index("const EVENT_COLORS = {"):]
    block = block[:block.index("};")]
    assert dict(re.findall(r'"([^"]+)": "(#[0-9a-f]{6})"', block)) == images.EVENT_COLORS
    assert images.EVENT_COLORS["Flash Flood Warning"] == "#8b0000"
