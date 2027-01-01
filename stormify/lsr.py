"""Local Storm Reports: the individual reports inside an LSR text product.

An LSR lists what spotters, the public and instruments reported (hail size, wind gusts, tornadoes,
snow totals), each with a time and a point. The dashboard plots those points next to the warnings.

    ..TIME...   ...EVENT...      ...CITY LOCATION...     ...LAT.LON...
    ..DATE...   ....MAG....      ..COUNTY LOCATION..ST.. ...SOURCE....
                ..REMARKS..

    0540 PM     HAIL             3 W LINCOLN             40.81N  96.70W
    06/01/2026  E1.75 INCH       LANCASTER          NE   TRAINED SPOTTER

                QUARTER TO GOLF BALL SIZE HAIL.
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone

# Hours from UTC for the time zone abbreviations LSR headers use.
TZ_HOURS = {"EST": -5, "EDT": -4, "CST": -6, "CDT": -5, "MST": -7, "MDT": -6, "PST": -8, "PDT": -7,
            "AKST": -9, "AKDT": -8, "HST": -10, "AST": -4, "SST": -11, "CHST": 10, "UTC": 0, "GMT": 0}
HEADER_TZ_RE = re.compile(r"^\d{3,4} [AP]M ([A-Z]{2,4}) \w{3} \w{3} \d{1,2} \d{4}\s*$", re.M | re.I)
LINE1_RE = re.compile(r"^(\d{4}) ([AP]M)\s+(\S.*?)\s+(\d{1,2}\.\d{1,2})([NS])\s+(\d{1,3}\.\d{1,2})([EW])\s*$", re.I)
LINE2_RE = re.compile(r"^(\d{2})/(\d{2})/(\d{4})\b")
# What kind of dot a report gets, by words in its event name; first match wins.
GROUPS = (("tornado", ("tornado", "funnel", "waterspout")), ("hail", ("hail",)),
          ("wind", ("wnd", "wind", "gust")), ("flood", ("flood", "rain", "debris flow")),
          ("winter", ("snow", "sleet", "ice", "freezing", "blizzard", "avalanche")))


def group_of(event: str) -> str:
    e = event.lower()
    for name, words in GROUPS:
        if any(w in e for w in words):
            return name
    return "other"


def _magnitude(raw: str) -> str:
    """'E1.75 INCH' -> '1.75 inch (est.)', 'M62 MPH' -> '62 mph', 'EF2' stays."""
    raw = raw.strip()
    m = re.match(r"^([EMU])\s*(\d[\d.]*)\s*(.*)$", raw, re.I)
    if not m:
        return raw
    unit = m.group(3).strip().lower()
    unit = unit.upper() if unit.startswith("ef") else unit
    return f"{m.group(2)} {unit}".strip() + (" (est.)" if m.group(1).upper() == "E" else "")


def parse(text: str) -> list[dict]:
    """The reports in an LSR's text, in the order listed. Lines that don't read as a report are skipped."""
    text = (text or "").replace("\r", "")
    tz = HEADER_TZ_RE.search(text)
    offset = TZ_HOURS.get(tz.group(1).upper()) if tz else None
    lines = text.split("\n")
    out: list[dict] = []
    i = 0
    while i < len(lines) - 1:
        m1, m2 = LINE1_RE.match(lines[i]), LINE2_RE.match(lines[i + 1])
        if not (m1 and m2):
            i += 1
            continue
        l1, l2 = lines[i], lines[i + 1]
        # Columns are fixed: event in 12-28 and place in 29-52 on the first line; magnitude, county,
        # state and source under them on the second.
        event, place = l1[12:29].strip(), l1[29:53].strip()
        if not place:  # a product that isn't padded to the columns: split on the run of spaces
            parts = re.split(r"\s{2,}", m1.group(3).strip(), maxsplit=1)
            event, place = parts[0], parts[1] if len(parts) > 1 else ""
        lat = float(m1.group(4)) * (-1 if m1.group(5).upper() == "S" else 1)
        lon = float(m1.group(6)) * (-1 if m1.group(7).upper() == "W" else 1)
        hour, minute = int(m1.group(1)[:2]) % 12, int(m1.group(1)[2:])
        if m1.group(2).upper() == "PM":
            hour += 12
        valid = ""
        try:
            local = datetime(int(m2.group(3)), int(m2.group(1)), int(m2.group(2)), hour, minute)
            if offset is not None:
                valid = (local - timedelta(hours=offset)).replace(tzinfo=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        except ValueError:
            pass
        i += 2
        remarks: list[str] = []
        while i < len(lines) and not LINE1_RE.match(lines[i]) and lines[i].strip() not in ("&&", "$$"):
            if lines[i].strip():
                remarks.append(lines[i].strip())
            i += 1
        if not (-90 <= lat <= 90 and -180 <= lon <= 180) or not event:
            continue
        out.append({"lat": lat, "lon": lon, "event": event.title() if event.isupper() else event,
                    "group": group_of(event), "mag": _magnitude(l2[12:29]), "place": place,
                    "county": l2[29:48].strip(), "state": l2[48:53].strip(), "source": l2[53:].strip(),
                    "valid": valid, "remarks": " ".join(remarks)[:600]})
    return out
