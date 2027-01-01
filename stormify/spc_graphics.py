"""SPC's own graphics for the SPC products Stormify can't draw a map for.

The outlooks and most mesoscale discussions carry their areas, so images.py draws them. The SPC
text products from the NWS products feed don't, so their push gets the matching picture from the
SPC website instead:

- Watch text (SEL) and watch probabilities (WWP): the watch's county map, ww####_overview.gif.
- Day 1 and Day 2 fire weather discussions (FWDDY1/2): the fire weather outlook map.
- Day 3-8 fire weather discussion (FWDD38): the Day 3-8 fire weather outlook map.
- Day 4-8 convective discussion (SWOD48): the Day 4-8 outlook. SPC's file is an animation, one
  frame per day, so the days are laid out in a grid in one picture.
- A mesoscale discussion without a LAT...LON polygon: SPC's MD graphic.

SPC keeps only the latest copy of most of these files, and draws them a few minutes after the text
goes out (a watch's map took 11 minutes once). So a file only counts when its Last-Modified time
fits the product's issuance; until then fetch() answers None. The push then goes out without a
picture, and the engine sends it again with the picture once SPC posts it (ntfy replaces it).

The picture is turned into a PNG no wider than MAX_WIDTH and kept on disk by alert id.
"""

from __future__ import annotations

import hashlib
import io
import logging
import re
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

import requests

from .fileutil import write_atomic
from .models import Alert

log = logging.getLogger(__name__)

try:  # optional dependency, same as images.py
    from PIL import Image, ImageSequence
except ImportError:  # pragma: no cover
    Image = ImageSequence = None

SPC_URL = "https://www.spc.noaa.gov"
MAX_WIDTH = 1000
# SPC's file must be no older than this before the product went out...
EARLY = timedelta(minutes=30)
# ...and, for files SPC overwrites with each issuance, no newer than this after it (a later
# issuance's picture would be the wrong one).
LATE = timedelta(hours=3)

WATCH_NUM_RE = re.compile(r"(?:Watch Number|FOR W[TS]|^\s*W[TS])\s+0*(\d{1,4})\b", re.I | re.M)

# AWIPS id -> (path on the SPC site, whether SPC overwrites the file with each issuance)
LATEST = {
    "FWDDY1": "/products/fire_wx/day1otlk_fire.png",
    "FWDDY2": "/products/fire_wx/day2otlk_fire.png",
    "FWDD38": "/products/exper/fire_wx/imgs/day38otlk_fire.gif",
    "SWOD48": "/products/exper/day4-8/day48prob.gif",
}


def available() -> bool:
    return Image is not None


def _sent(a: Alert) -> datetime | None:
    try:
        dt = datetime.fromisoformat((a.sent or "").replace("Z", "+00:00"))
    except ValueError:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def watch_number(text: str) -> int | None:
    m = WATCH_NUM_RE.search(text or "")
    return int(m.group(1)) if m else None


def source(a: Alert) -> tuple[list[str], bool] | None:
    """(candidate URLs, overwritten each issuance) for an alert that gets an SPC graphic, else None."""
    awips = str(a.params.get("awipsId") or "").upper()
    if a.source == "nws-product" and a.office == "SPC":
        if awips in LATEST:
            return [SPC_URL + LATEST[awips]], True
        if re.fullmatch(r"(SEL|WWP)\d", awips):
            num = watch_number(a.description)
            if num is None:
                return None
            year = (_sent(a) or datetime.now(timezone.utc)).year
            name = f"ww{num:04d}_overview.gif"
            # Current watches sit in /products/watch/; older ones move into a folder per year.
            return [f"{SPC_URL}/products/watch/{name}", f"{SPC_URL}/products/watch/{year}/{name}"], False
        return None
    if a.source == "spc" and a.event == "Mesoscale Discussion" and not a.geometry:
        num = a.params.get("md_number")
        if not num:
            return None
        year = (_sent(a) or datetime.now(timezone.utc)).year
        name = f"mcd{int(num):04d}.png"
        return [f"{SPC_URL}/products/md/{name}", f"{SPC_URL}/products/md/{year}/{name}"], False
    return None


def has_graphic(a: Alert) -> bool:
    return available() and source(a) is not None


def _fits(modified: str | None, sent: datetime | None, latest: bool) -> bool:
    """Whether SPC's file (by its Last-Modified time) belongs to the product issued at `sent`."""
    if not sent or not modified:
        return True  # nothing to compare: trust it
    try:
        mod = parsedate_to_datetime(modified)
    except (TypeError, ValueError):
        return True
    if mod.tzinfo is None:
        mod = mod.replace(tzinfo=timezone.utc)
    if mod < sent - EARLY:
        return False
    return not (latest and mod > sent + LATE)


def to_png(raw: bytes) -> bytes:
    """SPC's GIF or PNG -> a PNG no wider than MAX_WIDTH. An animation's frames go in a grid."""
    img = Image.open(io.BytesIO(raw))
    frames = []
    for f in ImageSequence.Iterator(img):
        f = f.convert("RGB")
        # SPC's Day 4-8 animation shows Day 4 twice (it holds the first frame); keep one.
        if not frames or f.tobytes() != frames[-1].tobytes():
            frames.append(f)
    if len(frames) > 1:
        w, h = frames[0].size
        cols = 2
        rows = (len(frames) + cols - 1) // cols
        sheet = Image.new("RGB", (w * cols, h * rows), (255, 255, 255))
        for i, f in enumerate(frames):
            sheet.paste(f, ((i % cols) * w, (i // cols) * h))
        out_img = sheet
    else:
        out_img = frames[0]
    if out_img.width > MAX_WIDTH:
        out_img = out_img.resize((MAX_WIDTH, round(out_img.height * MAX_WIDTH / out_img.width)), Image.LANCZOS)
    out = io.BytesIO()
    out_img.save(out, "PNG")
    return out.getvalue()


def cache_path(cache: str, a: Alert) -> Path:
    key = hashlib.sha1(a.id.encode()).hexdigest()
    return Path(cache) / "spc" / key[:2] / f"{key}.png"


def fetch(a: Alert, cache: str, user_agent: str, session: requests.Session | None = None,
          timeout: float = 15.0) -> bytes | None:
    """The SPC graphic for this alert as a PNG, kept on disk; None if SPC doesn't have it yet."""
    if not available():
        return None
    src = source(a)
    if not src:
        return None
    path = cache_path(cache, a)
    if path.exists():
        return path.read_bytes()
    urls, latest = src
    sess = session or requests.Session()
    sent = _sent(a)
    for url in urls:
        try:
            resp = sess.get(url, headers={"User-Agent": user_agent}, timeout=timeout)
        except requests.RequestException as e:
            log.warning("SPC graphic %s failed: %s", url, e)
            continue
        if resp.status_code != 200 or not resp.content:
            continue
        if not _fits(resp.headers.get("Last-Modified"), sent, latest):
            log.info("SPC graphic %s isn't this issuance's yet (modified %s, product sent %s)",
                     url, resp.headers.get("Last-Modified"), a.sent)
            continue
        try:
            data = to_png(resp.content)
        except (OSError, ValueError) as e:
            log.warning("SPC graphic %s unreadable: %s", url, e)
            continue
        write_atomic(path, data)
        return data
    return None
