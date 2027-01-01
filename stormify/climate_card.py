"""Our own picture of a daily climate report (NWS CLI), dark like the alert maps.

Everything comes from the report text, except the two records the CLI doesn't print (the
coldest high and the warmest low for the date), which come from NOAA's ACIS service using
the same long-term station record (ThreadEx) the NWS uses for its own records. If ACIS
can't be reached the card is drawn without them.

Needs Pillow, like the maps.
"""

from __future__ import annotations

import io
import json
import logging
import os
import re
from datetime import date
from pathlib import Path

import requests

from . import climate
from .fileutil import write_atomic

log = logging.getLogger(__name__)

try:  # optional dependency
    from PIL import Image, ImageDraw, ImageFont
except ImportError:  # pragma: no cover
    Image = ImageDraw = ImageFont = None

WIDTH, HEIGHT = 640, 400
HEADER = 30

BG = (21, 24, 31)
PANEL = (30, 35, 46)
LINE = (48, 55, 70)
TEXT = (236, 239, 244)
DIM = (150, 160, 178)
FAINT = (105, 114, 132)
WARM = (255, 122, 69)
COOL = (94, 179, 255)
RAIN = (31, 191, 74)
SNOW = (180, 167, 255)
ACCENT = (127, 212, 193)
RECORD = (255, 46, 99)

V = r"-?\d+(?:\.\d+)?|T|MM"


# ---- reading the report -------------------------------------------------------

def _section(lines: list[str], header: str) -> list[str]:
    start = next((i for i, ln in enumerate(lines) if ln.strip().startswith(header)), None)
    if start is None:
        return []
    out = []
    for ln in lines[start + 1:start + 14]:
        if ln[:1].strip():
            break  # the next section header
        out.append(ln)
    return out


def _sums(rows: list[str]) -> list[dict]:
    """Month and season totals: [{'label': 'Month', 'obs', 'normal', 'dep'}]."""
    out = []
    for ln in rows:
        m = re.match(r"^\s*(MONTH TO DATE|SINCE [A-Z]{3,4}\.? ?\d{1,2})\s+(.*)$", ln)
        if not m:
            continue
        nums = re.findall(rf"(?:^|\s)({V})R?(?=\s|$)", m.group(2))
        if not nums:
            continue
        label = "Month" if m.group(1) == "MONTH TO DATE" else "Since " + m.group(1)[6:].title().replace(".", "")
        out.append({"label": label, "obs": nums[0],
                    "normal": nums[1] if len(nums) > 2 else None,
                    "dep": nums[2] if len(nums) > 2 else None})
    return out


def read(text: str) -> dict | None:
    """What the card shows, read from the report (None if it isn't a readable CLI)."""
    day = climate.report_date(text)
    if not day:
        return None
    lines = (text or "").replace("\r", "").upper().split("\n")
    v = climate.parse(text)
    temp = lambda item: climate._row(lines, "TEMPERATURE", climate.TEMP_ROW, item)  # noqa: E731
    precip = _section(lines, "PRECIPITATION")
    snow = _section(lines, "SNOWFALL")
    return {
        "name": climate.station_name(text), "day": day, "partial": v["partial"],
        "high": temp("MAXIMUM"), "low": temp("MINIMUM"),
        "precip": climate._row(lines, "PRECIPITATION", climate.DAY_ROW), "precip_sums": _sums(precip),
        "snow": climate._row(lines, "SNOWFALL", climate.DAY_ROW), "snow_sums": _sums(snow),
    }


# ---- the two records the CLI leaves out -------------------------------------------

ACIS = "https://data.rcc-acis.org/StnData"


def acis_sids(station: str) -> list[str]:
    """KLNK -> ['LNKthr', 'LNK']: the ThreadEx record NWS offices use first, then the site's own."""
    loc = station[1:] if len(station) == 4 else station
    return [f"{loc}thr", loc]


def day_extremes(station: str, day: date, cache: str, user_agent: str, session=None,
                 timeout: float = 15.0) -> dict:
    """{'coldest_high': (17, 1950), 'warmest_low': (45, 2014)} for that calendar date, or {}.

    Kept on disk per station and date; a record only changes when it's broken, and the
    report itself says so.
    """
    path = Path(cache) / "climate" / "extremes" / f"{station}.json"
    key = day.strftime("%m-%d")
    try:
        table = json.loads(path.read_text())
    except (OSError, ValueError):
        table = {}
    if key in table and table[key].get("through", 0) >= day.year - 1:
        return {k: tuple(v) for k, v in table[key].items() if k != "through"}
    sess = session or requests.Session()
    out = {}
    for sid in acis_sids(station):
        try:
            out = _acis_day(sid, day, sess, user_agent, timeout)
        except (requests.RequestException, ValueError, KeyError, TypeError, IndexError) as e:
            log.warning("ACIS records for %s %s unavailable: %s", sid, key, e)
            return {}
        if out:
            break
    if out:
        table[key] = dict(out, through=day.year - 1)
        write_atomic(path, json.dumps(table))
    return out


def _acis_day(sid: str, day: date, sess, user_agent: str, timeout: float) -> dict:
    """Coldest high and warmest low on this month/day in every year before this one."""
    md = f"{day:%m-%d}"
    elem = lambda name, reduce: {"name": name, "interval": "dly", "duration": "dly",  # noqa: E731
                                 "smry": {"reduce": reduce, "add": "date"}, "smry_only": 1,
                                 "groupby": ["year", md, md]}
    body = {"sid": sid, "sdate": "por", "edate": f"{day.year - 1}-12-31",
            "elems": [elem("maxt", "min"), elem("mint", "max")]}
    resp = sess.post(ACIS, json=body, headers={"User-Agent": user_agent}, timeout=timeout)
    resp.raise_for_status()
    js = resp.json()
    if js.get("error"):
        return {}
    smry = js.get("smry") or []
    out = {}
    for name, entry in zip(("coldest_high", "warmest_low"), smry):
        val, when = (entry[0] if entry and isinstance(entry[0], list) else entry)[:2]
        if _num(val) is not None and when and when[:4].isdigit():
            out[name] = (_num(val), int(when[:4]))
    return out


def _num(x):
    try:
        return int(float(x))
    except (TypeError, ValueError):
        return None


# ---- drawing --------------------------------------------------------------------

FONT_DIRS = ["/usr/share/fonts/truetype/dejavu", "/usr/share/fonts/dejavu", "/usr/share/fonts/TTF"]


def _font(size: int, bold: bool = False):
    name = "DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf"
    for d in FONT_DIRS:
        p = os.path.join(d, name)
        if os.path.exists(p):
            return ImageFont.truetype(p, size)
    try:
        return ImageFont.load_default(size=size)
    except TypeError:  # Pillow < 10.1
        return ImageFont.load_default()


def _ok(x) -> bool:
    return x not in (None, "", "MM")


def _deg(x) -> str:
    return f"{x}°".replace("-", "−") if _ok(x) else "–"


def _inch(x) -> str:
    if not _ok(x):
        return "–"
    return "T" if x == "T" else f'{x}"'


def _signed(x, unit="°") -> str:
    if not _ok(x) or x == "T":
        return ""
    f = float(x)
    if f == 0:
        return "±0" + unit
    s = x if x.startswith("-") else "+" + x
    return s.replace("-", "−") + unit


def _rounded(d, box, fill, r=10, outline=None):
    try:
        d.rounded_rectangle(box, r, fill=fill, outline=outline)
    except AttributeError:  # Pillow < 8.2
        d.rectangle(box, fill=fill, outline=outline)


def _clock(t: str | None) -> str:
    """'246 PM' -> '2:46 PM'; '1200 AM' -> '12:00 AM'; '' when there's no time."""
    m = re.fullmatch(r"(\d{1,2}:?\d{2})\s*([AP]M)", (t or "").strip())
    if not m:
        return ""
    n = m.group(1).replace(":", "").zfill(3)
    return f"{int(n[:-2])}:{n[-2:]} {m.group(2)}"


def _temp_panel(d, x0, y0, x1, y1, label, color, row, extra_label, extra):
    _rounded(d, (x0, y0, x1, y1), PANEL)
    d.rectangle((x0, y0 + 10, x0 + 3, y1 - 10), fill=color)
    d.text((x0 + 18, y0 + 14), label, fill=color, font=_font(13, True))
    when = _clock(row.get("time")) if row else ""
    if when:  # when it happened, in local standard time as the report gives it
        lw = d.textlength(label, font=_font(13, True))
        d.text((x0 + 18 + lw + 8, y0 + 14), f"at {when}", fill=DIM, font=_font(13))
    obs = row["obs"] if row and _ok(row["obs"]) else None
    big = _font(56, True)
    d.text((x0 + 16, y0 + 32), _deg(obs) if obs else "–", fill=TEXT, font=big)
    w = d.textlength(_deg(obs) if obs else "–", font=big)
    dep = _signed(row["dep"]) if row else ""
    if dep:
        good = dep.startswith("+")  # warmer than normal: warm colors, high or low
        chip = _font(14, True)
        cw = d.textlength(dep, font=chip) + 14
        cx, cy = x0 + 26 + w, y0 + 52
        _rounded(d, (cx, cy, cx + cw, cy + 22), (60, 40, 36) if good else (32, 46, 66), r=11)
        d.text((cx + 7, cy + 3), dep, fill=WARM if good else COOL, font=chip)
        d.text((cx, cy + 26), f"Average {_deg(row['normal'])}" if _ok(row["normal"]) else "",
               fill=DIM, font=_font(12))
    if row and row.get("new"):
        badge = _font(11, True)
        bw = d.textlength("NEW RECORD", font=badge) + 14
        _rounded(d, (x1 - bw - 12, y0 + 12, x1 - 12, y0 + 30), RECORD, r=9)
        d.text((x1 - bw - 5, y0 + 15), "NEW RECORD", fill=(255, 255, 255), font=badge)
    small, val = _font(12), _font(13, True)
    yy = y0 + 104
    rec_label = "Record high" if color == WARM else "Record low"
    lines = []
    if row and _ok(row["rec"]):
        lines.append((rec_label, _deg(row["rec"]), row["year"] if _ok(row["year"]) else ""))
    if extra:
        lines.append((extra_label, _deg(str(extra[0])), str(extra[1])))
    for lab, v, yr in lines:
        d.line((x0 + 16, yy - 6, x1 - 16, yy - 6), fill=LINE)
        d.text((x0 + 18, yy), lab, fill=DIM, font=small)
        right = f"{v}  {yr}" if yr else v
        tw = d.textlength(right, font=val)
        d.text((x1 - 18 - tw, yy - 1), right, fill=TEXT, font=val)
        yy += 24


def _amount_row(d, x0, x1, y, label, color, day, sums):
    big, small, val = _font(15, True), _font(11), _font(14, True)
    d.ellipse((x0, y + 4, x0 + 9, y + 13), fill=color)
    d.text((x0 + 16, y), label, fill=TEXT, font=big)
    cols = [("Today", day["obs"] if day else None, day["normal"] if day else None, day["dep"] if day else None)]
    pick = sums[:1] + sums[-1:] if len(sums) > 1 else sums
    cols += [(s["label"], s["obs"], s["normal"], s["dep"]) for s in pick]
    cw = (x1 - (x0 + 110)) / 3
    for i, (lab, obs, norm, dep) in enumerate(cols):
        cx = x0 + 110 + i * cw
        d.text((cx, y - 8), lab, fill=FAINT, font=small)
        d.text((cx, y + 6), _inch(obs), fill=TEXT, font=val)
        sub = f"Avg {_inch(norm)}" if _ok(norm) else ""
        if sub:
            ow = d.textlength(_inch(obs), font=val)
            d.text((cx + ow + 6, y + 9), sub, fill=DIM, font=small)
    if day and day.get("new"):
        d.text((x1 - 80, y - 8), "NEW RECORD", fill=RECORD, font=_font(11, True))


def render(info: dict, office: str = "", extremes: dict | None = None) -> bytes:
    extremes = extremes or {}
    img = Image.new("RGB", (WIDTH, HEIGHT), BG)
    d = ImageDraw.Draw(img)
    # Header strip, like the alert maps.
    d.rectangle((0, 0, WIDTH, HEADER), fill=(16, 18, 24))
    d.rectangle((0, 0, 6, HEADER), fill=ACCENT)
    head = "Daily Climate Report" + (f" · {office}" if office else "")
    d.text((14, 7), head, fill=TEXT, font=_font(15, True))
    when = f"{info['day']:%a %b} {info['day'].day}" + (" · so far" if info["partial"] else "")
    f = _font(13)
    d.text((WIDTH - 12 - d.textlength(when, font=f), 8), when, fill=DIM, font=f)
    # Station
    d.text((18, 42), info["name"] or "Climate station", fill=TEXT, font=_font(22, True))
    # Temperatures
    top, bottom = 80, 252
    _temp_panel(d, 14, top, WIDTH // 2 - 6, bottom, "HIGH", WARM, info["high"], "Record low maximum",
                extremes.get("coldest_high"))
    _temp_panel(d, WIDTH // 2 + 6, top, WIDTH - 14, bottom, "LOW", COOL, info["low"], "Record high minimum",
                extremes.get("warmest_low"))
    # Precipitation and snow
    _rounded(d, (14, bottom + 12, WIDTH - 14, HEIGHT - 14), PANEL)
    has_snow = bool(info["snow"] and _ok(info["snow"]["obs"])) or any(_ok(s["obs"]) for s in info["snow_sums"])
    if has_snow:
        _amount_row(d, 30, WIDTH - 30, bottom + 36, "Precip", RAIN, info["precip"], info["precip_sums"])
        d.line((30, bottom + 72, WIDTH - 30, bottom + 72), fill=LINE)
        _amount_row(d, 30, WIDTH - 30, bottom + 92, "Snow", SNOW, info["snow"], info["snow_sums"])
    else:
        _amount_row(d, 30, WIDTH - 30, bottom + 62, "Precip", RAIN, info["precip"], info["precip_sums"])
    out = io.BytesIO()
    img.save(out, "PNG")
    return out.getvalue()


def available() -> bool:
    return Image is not None


def card(a, cache: str, user_agent: str, session=None) -> bytes | None:
    """The card for a CLI alert, kept on disk (None if the report can't be read or Pillow is missing)."""
    if not available() or not climate.is_cli(a):
        return None
    info = read(a.description)
    if not info:
        return None
    path = Path(cache) / "climate" / "cards" / f"{climate.product_id(a).replace('/', '_')}.png"
    if path.exists():
        return path.read_bytes()
    extremes = day_extremes(climate.station_id(a), info["day"], cache, user_agent, session)
    data = render(info, a.office or "", extremes)
    if extremes:  # keep it once it's complete; otherwise try ACIS again next time
        write_atomic(path, data)
    return data

