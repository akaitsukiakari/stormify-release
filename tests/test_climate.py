from stormify import climate, climate_card
from stormify.delivery.ntfy import NtfyChannel
from stormify.engine import Engine
from stormify.sources.nws_products import parse_product

BASE = "https://api.weather.gov"

MORNING = """
000
CDUS43 KOAX 020730
CLILNK

CLIMATE REPORT
NATIONAL WEATHER SERVICE OMAHA/VALLEY NE
130 AM CST SUN NOV 02 2026

...................................

...THE LINCOLN NE CLIMATE SUMMARY FOR NOVEMBER 1 2026...

CLIMATE NORMAL PERIOD 1991 TO 2020
CLIMATE RECORD PERIOD 1887 TO 2026


WEATHER ITEM   OBSERVED TIME   RECORD YEAR NORMAL DEPARTURE LAST
                VALUE   (LST)  VALUE       VALUE  FROM      YEAR
                                                  NORMAL
...................................................................
TEMPERATURE (F)
 YESTERDAY
  MAXIMUM         68    246 PM  81    1950  59      9       64
  MINIMUM         35    645 AM   5    1991  31      4       38
  AVERAGE         52                        45      7       51

PRECIPITATION (IN)
  YESTERDAY        0.00          0.88 1946   0.03  -0.03     0.00
  MONTH TO DATE    0.00                      0.03  -0.03     0.00

SNOWFALL (IN)
  YESTERDAY        0.0           6.5  1946   0.2  -0.2      0.0
  MONTH TO DATE    0.0                       0.2  -0.2      0.0
"""

AFTERNOON = """
000
CDUS43 KOAX 022230
CLILNK

CLIMATE REPORT
NATIONAL WEATHER SERVICE OMAHA/VALLEY NE
430 PM CST SUN NOV 2 2026

...THE LINCOLN NE CLIMATE SUMMARY FOR NOVEMBER 2 2026...
VALID TODAY AS OF 0400 PM LOCAL TIME.

TEMPERATURE (F)
 TODAY
  MAXIMUM         71R   210 PM  70    1950  58     13       60
  MINIMUM         -4    700 AM   5    1991  31      4       38

PRECIPITATION (IN)
  TODAY             T            0.88 1946   0.03  -0.03     0.00

SNOWFALL (IN)
  TODAY            MM            6.5  1946   0.2  -0.2      0.0
"""


def cli(uid="c1", text=MORNING, when="2026-11-02T07:30:00+00:00", awips="LNK"):
    return parse_product({"@id": f"{BASE}/products/{uid}", "id": uid, "wmoCollectiveId": "CDUS43",
                          "issuingOffice": "KOAX", "issuanceTime": when, "productCode": "CLI",
                          "productName": "Climatological Report (Daily)",
                          "productText": text.replace("CLILNK", "CLI" + awips)}, "OAX")


def test_summary_and_date():
    assert climate.summary(MORNING) == 'Lincoln NE, Nov 1: High 68 · Low 35 · Precip 0.00" · Snow 0.0"'
    assert climate.summary(AFTERNOON) == "Lincoln NE, Nov 2 so far: High 71 · Low -4 · Precip T"
    assert climate.summary("nothing here") == ""


def test_parse_product_adds_summary():
    a = cli()
    assert climate.is_cli(a)
    assert a.nws_headline.startswith("Lincoln NE, Nov 1: High 68")
    assert a.params["issuingOffice"] == "KOAX"


def test_image_url_matches_iembot():
    assert climate.image_url(cli()) == (
        "https://mesonet.agron.iastate.edu/plotting/auto/plot/218/network:NWSCLI::station:KLNK::"
        "date:2026-11-01::_:202611020730-KOAX-CDUS43-CLILNK.png")
    assert "station:KDDC::" in climate.image_url(cli(awips="DGC"))
    afd = parse_product({"@id": f"{BASE}/products/a", "id": "a", "issuingOffice": "KOAX", "productCode": "AFD",
                         "productText": "000\nFXUS63 KOAX 071530\nAFDOAX\n"}, "OAX")
    assert climate.image_url(afd) is None


def test_push_carries_the_infographic(db, cfg, channels, sent):
    uid = db.get_user(name="alex")["id"]
    db.replace_rules(uid, [{"name": "OAX products", "kinds": ["Product"], "scope": {"offices": ["OAX"]}}])
    Engine(db, cfg, channel_factory=channels).process([cli()])
    n = sent[0]
    assert n.image_url == climate.image_url(cli())
    assert n.image_name == "climate.png"
    assert n.body.splitlines()[0].startswith('Lincoln NE, Nov 1: High 68 · Low 35')
    assert "High 68 (normal 59, +9 · record 81 in 1950)" in n.body.splitlines()
    assert NtfyChannel({"topic": "t"}).payload(n)["filename"] == "climate.png"


def test_doc_rule_matches_only_that_station():
    from stormify.rules import load_rules
    rule = load_rules([{"name": "Lincoln", "kinds": ["Product"], "scope": {"offices": ["OAX"]},
                        "filters": {"include_any": ["(CLILNK)"]}}])[0]
    assert rule.passes_filters(cli())[0]
    assert not rule.passes_filters(cli(awips="OFK"))[0]


def test_details_normals_and_records():
    assert climate.details(MORNING).splitlines() == [
        "High 68 (normal 59, +9 · record 81 in 1950)",
        "Low 35 (normal 31, +4 · record 5 in 1991)",
        'Precip 0.00" (normal 0.03", -0.03 · record 0.88" in 1946)',
        'Snow 0.0" (normal 0.2", -0.2 · record 6.5" in 1946)',
    ]
    lines = climate.details(AFTERNOON).splitlines()
    assert lines[0] == "NEW RECORD High 71 (normal 58, +13 · record 70 in 1950)"
    assert lines[2] == 'Precip T (normal 0.03", -0.03 · record 0.88" in 1946)'
    assert len(lines) == 3  # snowfall missing (MM)
    assert climate.details("nothing") == ""


PNG = b"\x89PNG\r\n\x1a\nfake"


class _Resp:
    def __init__(self, content=b"", ok=True, data=None):
        self.content, self.ok, self.data = content, ok, data

    def raise_for_status(self):
        if not self.ok:
            import requests
            raise requests.HTTPError("bad")

    def json(self):
        return self.data


def listing(*rows):
    return _Resp(data={"results": [{"valid": v, "product": p} for v, p in rows]})


class FakeIEM:
    """IEM's CLI listing replies in turn (the last one repeats), and the picture."""

    def __init__(self, *listings):
        self.listings, self.calls = list(listings), []

    def get(self, url, params=None, **kw):
        self.calls.append(url if not params else f"{url}?{params['station']}/{params['year']}")
        if url == climate.IEM_JSON:
            return self.listings.pop(0) if len(self.listings) > 1 else self.listings[0]
        return _Resp(PNG)


OLD = ("2026-11-01", "202611012300-KOAX-CDUS43-CLILNK")      # yesterday's afternoon report
MINE = ("2026-11-01", "202611020730-KOAX-CDUS43-CLILNK")     # the morning report the push is for


class FakeACIS:
    def __init__(self, reply=None, fail=False):
        self.reply, self.fail, self.bodies = reply, fail, []

    def post(self, url, json=None, **kw):
        import requests
        self.bodies.append(json)
        if self.fail:
            raise requests.ConnectionError("down")
        return _Resp(data=self.reply)


ACIS_REPLY = {"meta": {"sids": ["LNKthr 9"]}, "smry": [[["17", "1950-11-01"]], [["45", "2014-11-01"]]]}


def test_push_links_our_own_card(db, cfg, channels, sent, tmp_path, monkeypatch):
    from stormify.web.app import create_app

    cfg.public_url = "https://wx.example.com"
    cfg.cache_dir = str(tmp_path / "cache")
    uid = db.get_user(name="alex")["id"]
    db.replace_rules(uid, [{"name": "OAX products", "kinds": ["Product"], "scope": {"offices": ["OAX"]}}])
    Engine(db, cfg, channel_factory=channels).process([cli()])
    n = sent[0]
    assert n.image_url.startswith("https://wx.example.com/img/") and n.image_name == "climate.png"

    acis = FakeACIS(ACIS_REPLY)
    monkeypatch.setattr(climate_card.requests.Session, "post", lambda self, url, **kw: acis.post(url, **kw))
    monkeypatch.setattr(climate.requests.Session, "get", lambda *a, **kw: (_ for _ in ()).throw(AssertionError("IEM")))
    app = create_app(cfg, db)
    app.testing = True
    c = app.test_client()
    path = "/img/" + n.image_url.rsplit("/", 1)[-1]
    r = c.get(path)  # no login needed, and no waiting on IEM
    assert r.status_code == 200 and r.mimetype == "image/png" and r.data.startswith(b"\x89PNG")
    assert c.get(path).data == r.data and len(acis.bodies) == 1  # kept on disk
    assert acis.bodies[0]["sid"] == "LNKthr"
    assert acis.bodies[0]["elems"][0]["groupby"] == ["year", "11-01", "11-01"]


def test_card_reads_the_report():
    info = climate_card.read(MORNING)
    assert info["name"] == "Lincoln NE" and str(info["day"]) == "2026-11-01" and not info["partial"]
    assert (info["high"]["obs"], info["high"]["rec"], info["high"]["year"]) == ("68", "81", "1950")
    assert (info["high"]["time"], info["low"]["time"]) == ("246 PM", "645 AM")
    assert climate_card._clock("246 PM") == "2:46 PM" and climate_card._clock("1200 AM") == "12:00 AM"
    assert climate_card._clock("MM") == "" and climate_card._clock("1:21 AM") == "1:21 AM"
    other = MORNING.replace("  MAXIMUM         68    246 PM  81    1950  59      9       64",
                            "  MAXIMUM         68   1:21 AM  59      9       64")
    assert other != MORNING
    hi = climate_card.read(other)["high"]
    assert (hi["obs"], hi["time"], hi["rec"], hi["normal"], hi["dep"]) == ("68", "1:21 AM", None, "59", "9")
    assert info["precip"]["obs"] == "0.00"
    assert info["precip_sums"] == [{"label": "Month", "obs": "0.00", "normal": "0.03", "dep": "-0.03"}]
    assert climate_card.read(AFTERNOON)["high"]["new"] == "R"
    assert climate_card.read("nothing") is None


def test_extremes_from_acis_are_kept(tmp_path):
    from datetime import date
    acis = FakeACIS(ACIS_REPLY)
    day = date(2026, 11, 1)
    want = {"coldest_high": (17, 1950), "warmest_low": (45, 2014)}
    assert climate_card.day_extremes("KLNK", day, str(tmp_path), "(t)", session=acis) == want
    assert climate_card.day_extremes("KLNK", day, str(tmp_path), "(t)", session=acis) == want
    assert len(acis.bodies) == 1
    # Unknown threaded id: fall back to the site's own record.
    acis = FakeACIS({"error": "no data"})
    assert climate_card.day_extremes("KXYZ", day, str(tmp_path), "(t)", session=acis) == {}
    assert [b["sid"] for b in acis.bodies] == ["XYZthr", "XYZ"]
    assert climate_card.day_extremes("KLNK", date(2026, 11, 2), str(tmp_path), "(t)",
                                     session=FakeACIS(fail=True)) == {}


def test_card_without_acis_is_drawn_but_not_kept(tmp_path, monkeypatch):
    monkeypatch.setattr(climate_card.requests.Session, "post",
                        lambda self, url, **kw: FakeACIS(fail=True).post(url, **kw))
    data = climate_card.card(cli(), str(tmp_path), "(t)")
    assert data.startswith(b"\x89PNG")
    assert not (tmp_path / "climate" / "cards").exists()
    assert climate_card.card(cli(text="nothing"), str(tmp_path), "(t)") is None


def test_no_picture_until_iem_has_the_report(tmp_path, monkeypatch):
    monkeypatch.setattr(climate.time, "sleep", lambda s: None)
    fake = FakeIEM(listing(OLD))
    assert climate.fetch_image(cli(), str(tmp_path), "(test)", session=fake) is None
    assert climate.image_url(cli()) not in fake.calls  # never asks for (or keeps) the old picture
    # A minute or two off the API's issuance time, or a later correction, still counts.
    later = ("2026-11-01", "202611020732-KOAX-CDUS43-CLILNK")
    assert climate.fetch_image(cli(), str(tmp_path), "(test)", session=FakeIEM(listing(OLD, later))) == PNG


def test_unreadable_listing_still_sends_but_does_not_keep(tmp_path):
    fake = FakeIEM(_Resp(ok=False))
    assert climate.fetch_image(cli(), str(tmp_path), "(test)", session=fake) == PNG
    assert not (tmp_path / "climate").exists()
    other = _Resp(data={"results": [{"station": "KDSM", "valid": "2026-11-01", "product": "x"}]})
    assert climate.iem_has_report(cli(), FakeIEM(other), "(test)") is None


def test_fetch_image_gives_up_without_a_png(tmp_path):
    class S(FakeIEM):
        def get(self, url, params=None, **kw):
            return listing(MINE) if url == climate.IEM_JSON else _Resp(b"<html>error</html>")
    assert climate.fetch_image(cli(), str(tmp_path), "(test)", session=S(listing(MINE))) is None
