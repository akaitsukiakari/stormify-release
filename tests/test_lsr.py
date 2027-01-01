from stormify import lsr
from stormify.db import Database
from stormify.models import Alert

LSR = """
000
NWUS53 KOAX 012345
LSROAX

PRELIMINARY LOCAL STORM REPORT
NATIONAL WEATHER SERVICE OMAHA NE
545 PM CDT MON JUN 1 2026

..TIME...   ...EVENT...      ...CITY LOCATION...     ...LAT.LON...
..DATE...   ....MAG....      ..COUNTY LOCATION..ST.. ...SOURCE....
            ..REMARKS..

0540 PM     HAIL             3 W LINCOLN             40.81N  96.70W
06/01/2026  E1.75 INCH       LANCASTER          NE   TRAINED SPOTTER

            QUARTER TO GOLF BALL SIZE HAIL. SOME
            WINDSHIELDS BROKEN.

0530 PM     TSTM WND GST     WAVERLY                 40.92N  96.53W
06/01/2026  M62 MPH          LANCASTER          NE   ASOS

1215 AM     Tornado          5 NE Auburn             40.44N  95.77W
06/02/2026                   Nemaha             NE   Storm Chaser

            Brief touchdown in open country.

&&

$$
"""


def test_parses_each_report():
    reports = lsr.parse(LSR)
    assert [r["group"] for r in reports] == ["hail", "wind", "tornado"]
    hail, wind, tor = reports
    assert hail == {"lat": 40.81, "lon": -96.70, "event": "Hail", "group": "hail", "mag": "1.75 inch (est.)",
                    "place": "3 W LINCOLN", "county": "LANCASTER", "state": "NE", "source": "TRAINED SPOTTER",
                    "valid": "2026-06-01T22:40:00Z",
                    "remarks": "QUARTER TO GOLF BALL SIZE HAIL. SOME WINDSHIELDS BROKEN."}
    assert wind["mag"] == "62 mph" and wind["event"] == "Tstm Wnd Gst" and wind["remarks"] == ""
    # Mixed case, no magnitude, just after midnight local.
    assert tor["event"] == "Tornado" and tor["mag"] == "" and tor["valid"] == "2026-06-02T05:15:00Z"
    assert tor["place"] == "5 NE Auburn" and tor["source"] == "Storm Chaser"


def test_text_that_is_not_an_lsr_has_no_reports():
    assert lsr.parse("") == [] and lsr.parse("AREA FORECAST DISCUSSION\n\nSnow tonight.") == []
    assert lsr.group_of("Heavy Snow") == "winter" and lsr.group_of("Flash Flood") == "flood"
    assert lsr.group_of("Wildfire") == "other"


def test_reports_are_stored_once_and_listed_by_time(tmp_path):
    db = Database(str(tmp_path / "t.db"))
    mk = lambda i: Alert(id=i, source="nws-product", event="Local Storm Report", kind="Product", office="OAX",
                         description=LSR, params={"productCode": "LSR"})
    db.insert_alert(mk("lsr1"))
    db.insert_alert(mk("lsr2"))  # a later LSR repeating the same reports adds nothing
    rows = db.storm_reports("2026-06-01T00:00:00Z")
    assert [r["group"] for r in rows] == ["tornado", "hail", "wind"]  # newest first
    assert rows[1]["office"] == "OAX" and rows[1]["mag"] == "1.75 inch (est.)"
    assert db.storm_reports("2026-06-02T00:00:00Z")[0]["group"] == "tornado" and len(db.storm_reports("2026-06-02T00:00:00Z")) == 1
    # Not an LSR: nothing stored. And reports go when their product is pruned.
    db.insert_alert(Alert(id="afd", source="nws-product", event="Area Forecast Discussion", description=LSR,
                          params={"productCode": "AFD"}))
    assert len(db.storm_reports("2026-01-01T00:00:00Z")) == 3
    db.conn.execute("DELETE FROM alerts WHERE id='lsr1'")
    assert db.storm_reports("2026-01-01T00:00:00Z") == []
