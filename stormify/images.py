"""Small map images for notifications, Twitter-style: the alert's shape over a basemap.

The engine attaches a link (public_url/img/<token>.png) to a push; ntfy hands the
link to the phone, which fetches it from the dashboard. The image is drawn the
first time it's asked for and cached on disk, so a busy poll never waits on it.

Needs Pillow (`pip install stormify[images]`). Without it, pushes just go out
without a picture.
"""

from __future__ import annotations

import hashlib
import io
import json
import logging
import math
import re
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import requests

from .fileutil import write_atomic
from .models import Alert

log = logging.getLogger(__name__)

try:  # optional dependency
    from PIL import Image, ImageDraw, ImageFont
except ImportError:  # pragma: no cover - exercised on installs without Pillow
    Image = ImageDraw = ImageFont = None

WIDTH, HEIGHT = 640, 400
HEADER = 30
TILE = 256
TILE_MAX_AGE = 30 * 86400
OSM_URL = "https://tile.openstreetmap.org/{z}/{x}/{y}.png"
# The map at the top of a dashboard "share as image" picture: full width of a 1080 px image.
SHARE_W, SHARE_H = 1080, 640
SHARE_MAX_AGE = 86400  # share maps are deleted a day after they're drawn
# The weather layer a share map can carry, matching the dashboard's map: IEM's NEXRAD mosaic tiles
# (rebuilt every 5 minutes) or NOAA's MRMS precip type over WMS (the newest scan).
RADAR_URL = "https://mesonet.agron.iastate.edu/cache/tile.py/1.0.0/nexrad-n0q-900913/{z}/{x}/{y}.png"
RADAR_MAX_Z = 12
PTYPE_WMS = "https://opengeo.ncep.noaa.gov/geoserver/conus/conus_pcpn_typ/ows"
PTYPE_LEGEND = PTYPE_WMS + "?service=WMS&version=1.3.0&request=GetLegendGraphic&layer=conus_pcpn_typ&format=application/json"
PTYPE_NAMES = {"WS": "Rain (warm)", "CS": "Rain (cool)", "C": "Convective", "S": "Snow", "H": "Hail",
               "ST": "Tropical rain", "CT": "Tropical conv."}
LAYERS = ("radar", "ptype")
LAYER_LABELS = {"radar": "Radar: IEM", "ptype": "Precip type: NOAA MRMS"}
LAYER_SECONDS = {"radar": 300, "ptype": 120}  # how often each layer's source posts a new scan
MERC = 20037508.342789244  # half the web mercator world, in meters
# NWS's own hazard colors (weather.gov/help-map), so the dashboard and push pictures look like the
# NWS hazards map; then the few Stormify events NWS doesn't list. app.js keeps the same table.
EVENT_COLORS = {
    "Tsunami Warning": "#fd6347",
    "Tornado Warning": "#ff0000",
    "Extreme Wind Warning": "#ff8c00",
    "Severe Thunderstorm Warning": "#ffa500",
    "Flash Flood Warning": "#8b0000",
    "Flash Flood Statement": "#8b0000",
    "Severe Weather Statement": "#00ffff",
    "Shelter In Place Warning": "#fa8072",
    "Evacuation Immediate": "#7fff00",
    "Civil Danger Warning": "#ffb6c1",
    "Nuclear Power Plant Warning": "#4b0082",
    "Radiological Hazard Warning": "#4b0082",
    "Hazardous Materials Warning": "#4b0082",
    "Fire Warning": "#a0522d",
    "Civil Emergency Message": "#ffb6c1",
    "Law Enforcement Warning": "#c0c0c0",
    "Storm Surge Warning": "#b524f7",
    "Hurricane Force Wind Warning": "#cd5c5c",
    "Hurricane Warning": "#dc143c",
    "Typhoon Warning": "#dc143c",
    "Special Marine Warning": "#ffa500",
    "Blizzard Warning": "#ff4500",
    "Snow Squall Warning": "#c71585",
    "Ice Storm Warning": "#8b008b",
    "Heavy Freezing Spray Warning": "#00bfff",
    "Winter Storm Warning": "#ff69b4",
    "Lake Effect Snow Warning": "#008b8b",
    "Dust Storm Warning": "#ffe4c4",
    "Blowing Dust Warning": "#ffe4c4",
    "High Wind Warning": "#daa520",
    "Tropical Storm Warning": "#b22222",
    "Storm Warning": "#9400d3",
    "Tsunami Advisory": "#d2691e",
    "Tsunami Watch": "#ff00ff",
    "Avalanche Warning": "#1e90ff",
    "Earthquake Warning": "#8b4513",
    "Volcano Warning": "#2f4f4f",
    "Ashfall Warning": "#a9a9a9",
    "Flood Warning": "#00ff00",
    "Coastal Flood Warning": "#228b22",
    "Lakeshore Flood Warning": "#228b22",
    "Ashfall Advisory": "#696969",
    "High Surf Warning": "#228b22",
    "Extreme Heat Warning": "#c71585",
    "Tornado Watch": "#ffff00",
    "Severe Thunderstorm Watch": "#db7093",
    "Flash Flood Watch": "#2e8b57",
    "Gale Warning": "#dda0dd",
    "Flood Statement": "#00ff00",
    "Extreme Cold Warning": "#0000ff",
    "Freeze Warning": "#483d8b",
    "Red Flag Warning": "#ff1493",
    "Storm Surge Watch": "#db7ff7",
    "Hurricane Watch": "#ff00ff",
    "Hurricane Force Wind Watch": "#9932cc",
    "Typhoon Watch": "#ff00ff",
    "Tropical Storm Watch": "#f08080",
    "Storm Watch": "#ffe4b5",
    "Tropical Cyclone Local Statement": "#ffe4b5",
    "Winter Weather Advisory": "#7b68ee",
    "Avalanche Advisory": "#cd853f",
    "Cold Weather Advisory": "#afeeee",
    "Heat Advisory": "#ff7f50",
    "Flood Advisory": "#00ff7f",
    "Coastal Flood Advisory": "#7cfc00",
    "Lakeshore Flood Advisory": "#7cfc00",
    "High Surf Advisory": "#ba55d3",
    "Dense Fog Advisory": "#708090",
    "Dense Smoke Advisory": "#f0e68c",
    "Small Craft Advisory": "#d8bfd8",
    "Brisk Wind Advisory": "#d8bfd8",
    "Hazardous Seas Warning": "#d8bfd8",
    "Dust Advisory": "#bdb76b",
    "Blowing Dust Advisory": "#bdb76b",
    "Lake Wind Advisory": "#d2b48c",
    "Wind Advisory": "#d2b48c",
    "Frost Advisory": "#6495ed",
    "Freezing Fog Advisory": "#008080",
    "Freezing Spray Advisory": "#00bfff",
    "Low Water Advisory": "#a52a2a",
    "Local Area Emergency": "#c0c0c0",
    "Winter Storm Watch": "#4682b4",
    "Rip Current Statement": "#40e0d0",
    "Beach Hazards Statement": "#40e0d0",
    "Gale Watch": "#ffc0cb",
    "Avalanche Watch": "#f4a460",
    "Hazardous Seas Watch": "#483d8b",
    "Heavy Freezing Spray Watch": "#bc8f8f",
    "Flood Watch": "#2e8b57",
    "Coastal Flood Watch": "#66cdaa",
    "Lakeshore Flood Watch": "#66cdaa",
    "High Wind Watch": "#b8860b",
    "Extreme Heat Watch": "#800000",
    "Extreme Cold Watch": "#5f9ea0",
    "Freeze Watch": "#00ffff",
    "Fire Weather Watch": "#ffdead",
    "Extreme Fire Danger": "#e9967a",
    "911 Telephone Outage": "#c0c0c0",
    "Coastal Flood Statement": "#6b8e23",
    "Lakeshore Flood Statement": "#6b8e23",
    "Special Weather Statement": "#ffe4b5",
    "Marine Weather Statement": "#ffdab9",
    "Air Quality Alert": "#808080",
    "Air Stagnation Advisory": "#808080",
    "Hazardous Weather Outlook": "#eee8aa",
    "Hydrologic Outlook": "#90ee90",
    "Short Term Forecast": "#98fb98",
    "Administrative Message": "#c0c0c0",
    "Test": "#f0ffff",
    "Child Abduction Emergency": "#ffffff",
    "Blue Alert": "#ffffff",
    "Flash Flood Emergency": "#8b0000",
    "Tropical Cyclone Public Advisory": "#ff4fa3",
    "Tropical Cyclone Update": "#ff4fa3",
    "Mesoscale Discussion": "#4fc3f7",
    "WPC Mesoscale Precipitation Discussion": "#2fbf71",
}
KIND_COLORS = {"Emergency": "#ff2e63", "Warning": "#ff6b3d", "Watch": "#ffd23f", "Advisory": "#5eb3ff",
               "Statement": "#b4a7ff", "Outlook": "#7fd4c1", "Discussion": "#4fc3f7"}
# Drawing order for other hazards on a share map: the more serious kinds go on top.
KIND_RANK = {"Statement": 0, "Advisory": 1, "Watch": 2, "Warning": 3, "Emergency": 4}
NEARBY_ROWS = 6  # most hazards the key under a share map lists before "and N more"
RISK_COLORS = {"TSTM": "#c1e9c1", "MRGL": "#66a366", "SLGT": "#ffe066", "ENH": "#ffa366", "MDT": "#e06666",
               "HIGH": "#ee99ee"}


def quake_radius(mag) -> int:
    return int(max(5, min(22, 4 + 3 * (float(mag or 0) - 2.5))))


def available() -> bool:
    return Image is not None


def quake_color(mag) -> str:
    """Earthquake markers, by magnitude: yellow under 4 through dark red at 7 and up."""
    m = float(mag or 0)
    return "#8b0000" if m >= 7 else "#e0301e" if m >= 6 else "#ff7f0e" if m >= 5 else "#f2c12e" if m >= 4 else "#e8e07a"


def color_for(a: Alert) -> str:
    if "emergency" in a.tag_set:
        return "#ff2e63"
    if a.source == "usgs":
        return quake_color(a.params.get("mag"))
    if a.source == "spc" and a.kind == "Outlook" and a.params.get("risk") in RISK_COLORS:
        return RISK_COLORS[a.params["risk"]]
    if a.source == "spc" and a.kind == "Outlook" and (a.params.get("risk_colors") or [""])[-1] not in ("", "#000000"):
        return a.params["risk_colors"][-1]
    return EVENT_COLORS.get(a.event) or KIND_COLORS.get(a.kind) or "#8b94a5"


def _rgb(hex_: str) -> tuple[int, int, int]:
    h = hex_.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


# ---- web mercator ----------------------------------------------------------------

def world_px(lon: float, lat: float, z: int) -> tuple[float, float]:
    lat = max(-85.0, min(85.0, lat))
    n = TILE * 2 ** z
    x = (lon + 180.0) / 360.0 * n
    y = (1 - math.log(math.tan(math.radians(lat)) + 1 / math.cos(math.radians(lat))) / math.pi) / 2 * n
    return x, y


def _points(geom: dict | None):
    """Every [lon, lat] in a GeoJSON geometry."""
    if not geom:
        return
    t = geom.get("type")
    if t == "GeometryCollection":
        for g in geom.get("geometries") or []:
            yield from _points(g)
        return
    c = geom.get("coordinates")
    if t == "Point":
        yield c
    elif t in ("LineString", "MultiPoint"):
        yield from c
    elif t in ("Polygon", "MultiLineString"):
        for ring in c:
            yield from ring
    elif t == "MultiPolygon":
        for poly in c:
            for ring in poly:
                yield from ring


def _shows(geom: dict, z: int, left: float, top: float, w: int, h: int) -> bool:
    """Whether any of a (polygon) shape lands inside the w x h view at (left, top), zoom z."""
    pts = [world_px(p[0], p[1], z) for p in _points(geom)]
    if not pts:
        return False
    xs, ys = [p[0] - left for p in pts], [p[1] - top for p in pts]
    if max(xs) < 0 or min(xs) > w or max(ys) < 0 or min(ys) > h:
        return False
    if any(0 <= x <= w and 0 <= y <= h for x, y in zip(xs, ys)):
        return True
    # Its box overlaps the view but no corner is inside: draw it small and look.
    k = 8
    mask = Image.new("L", (w // k + 1, h // k + 1), 0)
    md = ImageDraw.Draw(mask)
    t = geom.get("type")
    polys = [geom["coordinates"]] if t == "Polygon" else geom.get("coordinates") or [] if t == "MultiPolygon" else []
    for poly in polys:
        ring = []
        for p in poly[0]:
            x, y = world_px(p[0], p[1], z)
            ring.append(((x - left) / k, (y - top) / k))
        if len(ring) >= 3:
            md.polygon(ring, fill=255)
    return mask.getbbox() is not None


def unwrap_lons(geom: dict | None) -> dict | None:
    """A copy of geom with each step between points kept under 180° of longitude, so a shape
    crossing the dateline (a Pacific storm track) isn't drawn the long way around the world.
    Carries on across parts so a storm's center and track stay on the same side."""
    ref: list[float | None] = [None]

    def fix(p):
        x = p[0]
        if ref[0] is not None:
            while x - ref[0] > 180:
                x -= 360
            while x - ref[0] < -180:
                x += 360
        ref[0] = x
        return [x, *p[1:]]

    def walk(c, depth):
        return fix(c) if depth == 0 else [walk(x, depth - 1) for x in c]

    depths = {"Point": 0, "MultiPoint": 1, "LineString": 1, "MultiLineString": 2,
              "Polygon": 2, "MultiPolygon": 3}

    def go(g):
        if not g:
            return g
        t = g.get("type")
        if t == "GeometryCollection":
            return {**g, "geometries": [go(x) for x in g.get("geometries") or []]}
        if t not in depths or g.get("coordinates") is None:
            return g
        return {**g, "coordinates": walk(g["coordinates"], depths[t])}

    return go(geom)


def pick_view(geom: dict, width: int = WIDTH, height: int = HEIGHT - HEADER, pad: int = 40,
              zmin: int = 3, zmax: int = 10) -> tuple[int, float, float]:
    """(zoom, center x, center y in world pixels) that fits the shape with some padding."""
    pts = list(_points(geom))
    lons = [p[0] for p in pts]
    lats = [p[1] for p in pts]
    lo_lon, hi_lon, lo_lat, hi_lat = min(lons), max(lons), min(lats), max(lats)
    for z in range(zmax, zmin - 1, -1):
        x0, y1 = world_px(lo_lon, lo_lat, z)
        x1, y0 = world_px(hi_lon, hi_lat, z)
        if x1 - x0 <= width - 2 * pad and y1 - y0 <= height - 2 * pad:
            break
    x0, y1 = world_px(lo_lon, lo_lat, z)
    x1, y0 = world_px(hi_lon, hi_lat, z)
    return z, (x0 + x1) / 2, (y0 + y1) / 2


class Renderer:
    def __init__(self, cache_dir: str, user_agent: str,
                 session: requests.Session | None = None, timeout: float = 10.0):
        self.cache = Path(cache_dir)
        self.session = session or requests.Session()
        self.session.headers.update({"User-Agent": user_agent})
        self.timeout = timeout

    # ---- tiles ------------------------------------------------------------------
    def _tile(self, z: int, x: int, y: int):
        n = 2 ** z
        if not 0 <= y < n:
            return None
        x %= n
        path = self.cache / "tiles" / "osm" / str(z) / str(x) / f"{y}.png"
        if path.exists() and time.time() - path.stat().st_mtime < TILE_MAX_AGE:
            try:
                return Image.open(path).convert("RGB")
            except OSError:
                pass
        try:
            resp = self.session.get(OSM_URL.format(z=z, x=x, y=y), timeout=self.timeout)
            resp.raise_for_status()
            img = Image.open(io.BytesIO(resp.content)).convert("RGB")
        except (requests.RequestException, OSError) as e:
            log.warning("map tile %s/%s/%s failed: %s", z, x, y, e)
            return None
        write_atomic(path, resp.content)
        return img

    def _basemap(self, z: int, cx: float, cy: float, w: int, h: int):
        left, top = cx - w / 2, cy - h / 2
        base = Image.new("RGB", (w, h), (222, 222, 222))
        wanted = [(tx, ty) for ty in range(int(top // TILE), int((top + h) // TILE) + 1)
                  for tx in range(int(left // TILE), int((left + w) // TILE) + 1)]
        # Tiles not on disk yet are downloaded side by side: a map of a new area needs about twenty,
        # and one at a time that was most of the wait. OpenStreetMap asks for two connections at most.
        with ThreadPoolExecutor(max_workers=2) as pool:
            tiles = list(pool.map(lambda t: self._tile(z, t[0], t[1]), wanted))
        for (tx, ty), tile in zip(wanted, tiles):
            if tile is not None:
                base.paste(tile, (int(tx * TILE - left), int(ty * TILE - top)))
        return base, left, top

    # ---- drawing ------------------------------------------------------------------
    @staticmethod
    def _font(size: int):
        try:
            return ImageFont.load_default(size=size)
        except TypeError:  # Pillow < 10.1: fixed-size bitmap font
            return ImageFont.load_default()

    @staticmethod
    def _text(d, xy, text, fill, font):
        """Text vertically centered on xy (the old bitmap font can't anchor, so nudge it instead)."""
        try:
            d.text(xy, text, fill=fill, font=font, anchor="lm")
        except ValueError:
            d.text((xy[0], xy[1] - 6), text, fill=fill, font=font)

    @staticmethod
    def _view(a: Alert, geom: dict, w: int, h: int, scale: int) -> tuple[int, float, float]:
        # A storm center with a short track would otherwise zoom to street level.
        return pick_view(geom, w, h, pad=40 * scale, zmax=6 if a.source in ("nhc", "usgs") else 10)

    def view_bounds(self, a: Alert, geom: dict, w: int = SHARE_W, h: int = SHARE_H,
                    scale: int = 2) -> tuple[float, float, float, float] | None:
        """(west, south, east, north) in degrees of the share map of `a`; None when the map
        reaches past the dateline, where a plain box can't say what's on it."""
        z, cx, cy = self._view(a, unwrap_lons(geom), w, h, scale)
        n = TILE * 2 ** z

        def lon(x):
            return x / n * 360.0 - 180.0

        def lat(y):
            return math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * y / n))))

        west, east = lon(cx - w / 2), lon(cx + w / 2)
        if west < -180 or east > 180:
            return None
        return west, lat(cy + h / 2), east, lat(cy - h / 2)

    def nearby(self, a: Alert, geom: dict, others: list[tuple[Alert, dict]],
               w: int = SHARE_W, h: int = SHARE_H, scale: int = 2) -> list[tuple[Alert, dict]]:
        """The (alert, shape) pairs from `others` that show inside the share map of `a`, lowest
        kind first (the order they're drawn in, so warnings sit over advisories)."""
        geom = unwrap_lons(geom)
        z, cx, cy = self._view(a, geom, w, h, scale)
        left, top = cx - w / 2, cy - h / 2
        own = json.dumps(geom, sort_keys=True)
        out = []
        for o, g in others:
            g = unwrap_lons(g)
            if not g or json.dumps(g, sort_keys=True) == own:
                continue
            if _shows(g, z, left, top, w, h):
                out.append((o, g))
        out.sort(key=lambda p: (KIND_RANK.get(p[0].kind, 0), p[0].event))
        return out

    def _map(self, a: Alert, geom: dict, w: int, h: int, scale: int = 1, light: bool = False,
             layer: str = "", opacity: float = 0.6, others: list[tuple[Alert, dict]] | None = None,
             info: dict | None = None):
        """The alert's shape drawn over the basemap, w x h, as an RGB image. `layer` ("radar" or
        "ptype") lays that weather layer between the basemap and the shape, at `opacity`. `others`
        (from nearby()) are drawn first, fainter, so the alert itself stands out over them."""
        geom = unwrap_lons(geom)
        z, cx, cy = self._view(a, geom, w, h, scale)
        base, left, top = self._basemap(z, cx, cy, w, h)
        wx = self._weather(layer, z, left, top, w, h) if layer in LAYERS else None
        if info is not None:
            info["weather"] = wx is not None
        if wx is not None:
            alpha = wx.getchannel("A").point(lambda v: round(v * max(0.1, min(1.0, opacity))))
            wx.putalpha(alpha)
            weathered = Image.alpha_composite(base.convert("RGBA"), wx).convert("RGB")
        else:
            weathered = base
        overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        d = ImageDraw.Draw(overlay)

        def px(p):
            x, y = world_px(p[0], p[1], z)
            return x - left, y - top

        def draw(g: dict, color: str, fill_alpha: int, width: int, line_alpha: int = 255, halo=None):
            width *= scale
            rgb = _rgb(color)
            # On a light map, pale outlines (yellow, light green) get a dark edge so they still show.
            halo = halo or ((30, 30, 30, 110) if light else None)
            t = g.get("type")
            polys = []
            if t == "Polygon":
                polys = [g["coordinates"]]
            elif t == "MultiPolygon":
                polys = g["coordinates"]
            for poly in polys:
                outer = [px(p) for p in poly[0]]
                if len(outer) >= 3:
                    d.polygon(outer, fill=rgb + (fill_alpha,))
            lines = [[px(p) for p in ring] for poly in polys for ring in poly]
            if t == "LineString":
                lines.append([px(p) for p in g["coordinates"]])
            for ring in lines:
                if halo:
                    d.line(ring, fill=halo, width=width + 2 * scale, joint="curve")
                d.line(ring, fill=rgb + (line_alpha,), width=width, joint="curve")
            if t == "Point":
                x, y = px(g["coordinates"])
                r = (quake_radius(a.params.get("mag")) if a.source == "usgs" else 7) * scale
                d.ellipse([x - r, y - r, x + r, y + r], fill=rgb + (200,),
                          outline=(20, 20, 20, 255) if a.source == "usgs" or light else rgb + (255,), width=2 * scale)

        color = color_for(a)
        # Over radar the fill is lighter, so the echoes inside the shape still read.
        fill = (lambda v: v // 2) if wx is not None else (lambda v: v)
        # Other hazards in view: a faint fill and a thin outline, under the alert itself.
        for o, g in others or []:
            # On the dark map their fills are kept very light: several stacked up used to bury the map.
            draw(g, color_for(o), fill(60 if light else 18), 1, line_alpha=230)
        # With others around, the alert's own outline is thicker and gets a dark edge.
        main_w, main_halo = (3, (10, 10, 10, 170)) if others else (2, None)
        if a.source == "spc" and a.kind == "Outlook":
            labels = a.params.get("risk_labels") or []
            colors = a.params.get("risk_colors") or []
            for i, g in enumerate((geom.get("geometries") or [])):
                c = (colors[i] if i < len(colors) else "") or RISK_COLORS.get(labels[i] if i < len(labels) else "", color)
                if c == "#000000":
                    draw(g, "#e8e8e8" if not light else "#333333", 0, 2)
                else:
                    draw(g, c, fill(90 if not light else 120), 2)
        elif geom.get("type") == "GeometryCollection":
            for g in geom.get("geometries") or []:
                draw(g, color, fill(70), main_w, halo=main_halo)
        else:
            draw(geom, color, fill((70 if a.kind != "Watch" else 40) + (30 if light else 0)), main_w, halo=main_halo)

        mapped = Image.alpha_composite(weathered.convert("RGBA"), overlay).convert("RGB")
        if wx is not None and layer == "ptype":
            self._ptype_key(mapped, scale, light)
        return mapped

    # ---- weather layers -------------------------------------------------------------
    def _get_image(self, url: str):
        try:
            resp = self.session.get(url, timeout=self.timeout)
            resp.raise_for_status()
            return Image.open(io.BytesIO(resp.content)).convert("RGBA")
        except (requests.RequestException, OSError) as e:
            log.warning("weather layer %s failed: %s", url, e)
            return None

    def _weather(self, layer: str, z: int, left: float, top: float, w: int, h: int):
        """The weather layer for this view as a w x h RGBA image, or None if none of it loaded.
        Never cached: it's the latest scan, and only drawn when someone taps Share."""
        if layer == "radar":
            return self._radar(z, left, top, w, h)
        n = TILE * 2 ** z
        res = 2 * MERC / n  # meters per pixel at this zoom
        x0, x1 = left * res - MERC, (left + w) * res - MERC
        y1, y0 = MERC - top * res, MERC - (top + h) * res
        # The newest scan; the slot changes every 2 minutes so a cache in between doesn't serve an old one.
        url = (f"{PTYPE_WMS}?service=WMS&version=1.3.0&request=GetMap&layers=conus_pcpn_typ&styles="
               f"&format=image/png&transparent=true&crs=EPSG:3857&bbox={x0:.1f},{y0:.1f},{x1:.1f},{y1:.1f}"
               f"&width={w}&height={h}&t={int(time.time() // 120)}")
        img = self._get_image(url)
        return img.resize((w, h)) if img is not None and img.size != (w, h) else img

    def _radar(self, z: int, left: float, top: float, w: int, h: int):
        # Past IEM's deepest zoom, a coarser tile is stretched over the same area.
        tz = min(z, RADAR_MAX_Z)
        f = 2 ** (z - tz)
        tl, tt, tw, th = left / f, top / f, w / f, h / f
        n = 2 ** tz
        slot = int(time.time() // 300)
        wanted = [(tx, ty) for ty in range(int(tt // TILE), int((tt + th) // TILE) + 1)
                  for tx in range(int(tl // TILE), int((tl + tw) // TILE) + 1) if 0 <= ty < n]
        with ThreadPoolExecutor(max_workers=6) as pool:
            tiles = list(pool.map(lambda t: self._get_image(
                RADAR_URL.format(z=tz, x=t[0] % n, y=t[1]) + f"?t={slot}"), wanted))
        if not any(t is not None for t in tiles):
            return None
        out = Image.new("RGBA", (math.ceil(tw) + TILE, math.ceil(th) + TILE), (0, 0, 0, 0))
        ox, oy = int(tl // TILE) * TILE, int(tt // TILE) * TILE
        for (tx, ty), tile in zip(wanted, tiles):
            if tile is not None:
                out.paste(tile, (tx * TILE - ox, ty * TILE - oy))
        crop = out.crop((round(tl - ox), round(tt - oy), round(tl - ox + tw), round(tt - oy + th)))
        return crop if f == 1 else crop.resize((w, h), Image.NEAREST)

    def ptype_legend(self) -> list[tuple[str, str]]:
        """(name, color) for each precip type, from NOAA's own legend so it matches the layer."""
        cached = getattr(self, "_legend", None)
        if cached and time.time() - cached[0] < 86400:
            return cached[1]
        try:
            resp = self.session.get(PTYPE_LEGEND, timeout=self.timeout)
            resp.raise_for_status()
            data = resp.json()
        except (requests.RequestException, ValueError) as e:
            log.warning("precip type legend failed: %s", e)
            return []
        entries: list[dict] = []

        def walk(o):
            if isinstance(o, dict):
                if isinstance(o.get("entries"), list):
                    entries.extend(e for e in o["entries"] if isinstance(e, dict))
                else:
                    for v in o.values():
                        walk(v)
            elif isinstance(o, list):
                for v in o:
                    walk(v)

        walk(data)
        rows = []
        for e in entries:
            label, color = str(e.get("label") or "").strip(), str(e.get("color") or "")
            try:
                shown = float(e.get("opacity", 1)) > 0
            except (TypeError, ValueError):
                shown = True
            if label and re.fullmatch(r"#[0-9a-fA-F]{6}", color) and shown:
                rows.append((PTYPE_NAMES.get(label, label), color))
        self._legend = (time.time(), rows)
        return rows

    def _ptype_key(self, img, scale: int, light: bool):
        """A small color key in the map's bottom-left corner, since precip type colors mean nothing
        on their own."""
        rows = self.ptype_legend()
        if not rows:
            return
        d = ImageDraw.Draw(img, "RGBA")
        font = self._font(11 * scale)
        sw, gap, pad = 10 * scale, 6 * scale, 8 * scale
        widths = [sw + 4 * scale + d.textlength(name, font=font) for name, _ in rows]
        x, y, row_h = pad, img.size[1] - pad, 18 * scale
        lines, cur, cur_w, max_w = [], [], 0, img.size[0] * 0.6
        for row, wd in zip(rows, widths):
            if cur and cur_w + gap + wd > max_w:
                lines.append(cur)
                cur, cur_w = [], 0
            cur.append((row, wd))
            cur_w += (gap if cur_w else 0) + wd
        if cur:
            lines.append(cur)
        box_w = max(sum(wd for _, wd in ln) + gap * (len(ln) - 1) for ln in lines) + 2 * pad
        box_h = row_h * len(lines) + pad
        bg = (245, 246, 248, 225) if light else (21, 24, 31, 215)
        fg = (40, 44, 52) if light else (220, 224, 230)
        d.rectangle([x - pad // 2, y - box_h, x - pad // 2 + box_w, y], fill=bg)
        for i, ln in enumerate(lines):
            cy = y - box_h + pad // 2 + row_h * i + row_h // 2
            cx = x + pad // 2
            for (name, color), wd in ln:
                d.rectangle([cx, cy - sw // 2, cx + sw, cy + sw // 2], fill=_rgb(color))
                self._text(d, (cx + sw + 4 * scale, cy), name, fg, font)
                cx += wd + gap

    def _attribution(self, img, size: int, bg, fg, layer: str = ""):
        d = ImageDraw.Draw(img)
        attrib = "© OpenStreetMap contributors"
        if layer in LAYER_LABELS:
            attrib = f"{LAYER_LABELS[layer]} · {attrib}"
        small = self._font(size)
        tw = d.textlength(attrib, font=small)
        w, h = img.size
        d.rectangle([w - tw - size, h - size - 5, w, h], fill=bg)
        self._text(d, (w - tw - size // 2, h - (size + 5) // 2), attrib, fg, small)

    def render(self, a: Alert, geom: dict) -> bytes:
        map_h = HEIGHT - HEADER
        color = color_for(a)
        mapped = self._map(a, geom, WIDTH, map_h)
        img = Image.new("RGB", (WIDTH, HEIGHT), (21, 24, 31))
        img.paste(mapped, (0, HEADER))
        hd = ImageDraw.Draw(img)
        hd.rectangle([0, 0, 6, HEADER], fill=_rgb(color))
        title = a.headline if a.source in ("nhc", "spc", "swpc", "usgs") and a.headline else a.event
        lines = md_lines(a)
        if lines and is_mpd(a):
            title = f"Mesoscale Precipitation Discussion {a.params.get('mpd_number', '')}".strip()
        elif lines:  # the strip below spells out what it concerns
            title = f"Mesoscale Discussion {a.params.get('md_number', '')}".strip()
        office = a.office or a.sender_name
        self._text(hd, (14, HEADER // 2), f"{title} · {office}"[:70], (236, 239, 244), self._font(17))
        if lines:
            img = self._info_strip(img, lines)
        attrib = "© OpenStreetMap contributors"
        small = self._font(11)
        tw = hd.textlength(attrib, font=small)
        hd.rectangle([WIDTH - tw - 10, HEIGHT - 16, WIDTH, HEIGHT], fill=(21, 24, 31))
        self._text(hd, (WIDTH - tw - 5, HEIGHT - 8), attrib, (200, 200, 200), small)
        out = io.BytesIO()
        img.save(out, "PNG")
        return out.getvalue()

    def _info_strip(self, img, lines: list[str]):
        """The picture with a strip below the map spelling out the lines (each wrapped to two rows
        at most), so nothing covers the area itself."""
        font = self._font(14)
        probe = ImageDraw.Draw(img)
        rows = [r for line in lines for r in _wrap(probe, line, font, WIDTH - 28)]
        row_h = 20
        out = Image.new("RGB", (WIDTH, HEIGHT + row_h * len(rows) + 12), (21, 24, 31))
        out.paste(img, (0, 0))
        d = ImageDraw.Draw(out)
        for i, r in enumerate(rows):
            self._text(d, (14, HEIGHT + 6 + row_h * i + row_h // 2), r, (236, 239, 244), font)
        return out

    def share_map(self, a: Alert, geom: dict, theme: str = "dark", layer: str = "",
                  opacity: float = 0.6, others: list[tuple[Alert, dict]] | None = None,
                  info: dict | None = None) -> bytes:
        """Just the map, 1080 px wide, for the top of the dashboard's "share as image" picture.
        The basemap is the same either way; the theme sets the colors of everything around it.
        layer "radar" or "ptype" adds that weather layer, as the dashboard's map shows it.
        others: other hazards in view (from nearby()), drawn under the alert and listed in a key
        below the map."""
        light = theme == "light"
        layer = layer if layer in LAYERS else ""
        img = self._map(a, geom, SHARE_W, SHARE_H, scale=2, light=light, layer=layer, opacity=opacity,
                        others=others, info=info)
        self._attribution(img, 18, (245, 246, 248) if light else (21, 24, 31),
                          (70, 74, 82) if light else (200, 200, 200), layer=layer)
        if others:
            img = self._nearby_key(img, others, light)
        out = io.BytesIO()
        img.save(out, "PNG")
        return out.getvalue()

    def _nearby_key(self, img, others: list[tuple[Alert, dict]], light: bool):
        """The map with a key under it: one row per kind of other hazard on it, with its color and
        the offices that issued it, most serious first."""
        groups: dict[str, dict] = {}
        for o, _ in reversed(others):
            g = groups.setdefault(o.event, {"color": color_for(o), "offices": []})
            if o.office and o.office not in g["offices"]:
                g["offices"].append(o.office)
        rows = [f"{ev} · {', '.join(sorted(g['offices']))}" if g["offices"] else ev for ev, g in groups.items()]
        colors = [g["color"] for g in groups.values()]
        extra = len(rows) - NEARBY_ROWS
        if extra > 0:
            rows, colors = rows[:NEARBY_ROWS - 1], colors[:NEARBY_ROWS - 1]
            rows.append(f"and {extra + 1} more")
            colors.append("")
        bg, fg, muted = ((255, 255, 255), (20, 24, 31), (91, 100, 114)) if light else \
            ((11, 14, 19), (230, 233, 239), (139, 148, 165))
        w, h = img.size
        pad, row_h, head_h = 56, 44, 56
        out = Image.new("RGB", (w, h + head_h + row_h * len(rows) + 20), bg)
        out.paste(img, (0, 0))
        d = ImageDraw.Draw(out)
        self._text(d, (pad, h + head_h // 2 + 6), "Also in effect on this map", muted, self._font(24))
        font, sw = self._font(28), 26
        for i, (row, color) in enumerate(zip(rows, colors)):
            cy = h + head_h + row_h * i + row_h // 2
            x = pad
            if color:
                rgb = _rgb(color)
                d.rectangle([x, cy - sw // 2, x + sw, cy + sw // 2], fill=rgb,
                            outline=(60, 60, 60) if light else None)
                x += sw + 16
            self._text(d, (x, cy), _wrap(d, row, font, w - x - pad, max_lines=1)[0], fg if color else muted, font)
        return out

    def cached_share_map(self, a: Alert, geom: dict, theme: str = "dark",
                         others: list[tuple[Alert, dict]] | None = None, layer: str = "",
                         opacity: float = 0.6) -> bytes:
        """share_map(), kept a day. Which other hazards it shows is part of the key, so one that
        starts, ends or changes shape gets a fresh map. With a weather layer, so is the scan: the
        picture is redrawn when the next radar mosaic (5 minutes) or precip type scan (2) is due,
        and sharing again inside that window is answered from disk."""
        theme = "light" if theme == "light" else "dark"
        layer = layer if layer in LAYERS else ""
        ids = ",".join(sorted(o.id for o, _ in others or []))
        wx = f"|{layer}|{round(opacity * 100)}|{int(time.time() // LAYER_SECONDS[layer])}" if layer else ""
        key = hashlib.sha1((a.id + ("|" + ids if ids else "") + wx).encode()).hexdigest()
        path = self.cache / "share" / theme / key[:2] / f"{key}.png"
        if path.exists():
            return path.read_bytes()
        info: dict = {}
        data = self.share_map(a, geom, theme, layer=layer, opacity=opacity, others=others, info=info)
        if layer and not info.get("weather"):
            return data  # the layer didn't load: don't keep a picture without it
        self.prune_share_maps()
        write_atomic(path, data)
        return data

    def prune_share_maps(self, max_age: float = SHARE_MAX_AGE) -> int:
        """Delete share maps older than max_age seconds. They're only made when someone taps Share,
        and kept a day so sharing the same alert again is quick. Returns how many were removed.
        The folder is walked at most every ten minutes."""
        root = self.cache / "share"
        if not root.exists() or time.time() - getattr(self, "_pruned_at", 0.0) < 600:
            return 0
        self._pruned_at = time.time()
        cutoff, n = time.time() - max_age, 0
        for f in root.rglob("*.png"):
            try:
                if f.stat().st_mtime < cutoff:
                    f.unlink()
                    n += 1
            except OSError:
                pass
        return n

    def cached_render(self, a: Alert, geom: dict) -> bytes:
        key = hashlib.sha1(a.id.encode()).hexdigest()
        path = self.cache / "img" / key[:2] / f"{key}.png"
        if path.exists():
            return path.read_bytes()
        data = self.render(a, geom)
        write_atomic(path, data)
        return data


def is_mpd(a: Alert) -> bool:
    """A WPC Mesoscale Precipitation Discussion (a text product with an outline)."""
    return a.source == "nws-product" and str(a.params.get("awipsId") or "").upper() == "FFGMPD"


def md_lines(a: Alert) -> list[str]:
    """What a mesoscale (precipitation) discussion's picture spells out under its map: the area,
    what it concerns, the watch chance and the most probable peak hazards."""
    if not ((a.source == "spc" and a.event == "Mesoscale Discussion") or is_mpd(a)):
        return []
    p = a.params
    lines = []
    if a.area_desc:
        lines.append(f"Areas: {a.area_desc}")
    if p.get("concerning"):
        lines.append("Concerning: " + str(p["concerning"]).replace("...", " · "))
    if p.get("watch_prob") is not None:
        lines.append(f"Watch probability: {p['watch_prob']}%")
    text = a.description or ""
    hazards = []
    if p.get("tornado_intensity"):
        hazards.append(f"Tornado {str(p['tornado_intensity']).lower()}")
    if m := re.search(r"MOST PROBABLE PEAK WIND GUST\.\.\.(.+?)\s*$", text, re.M):
        hazards.append(f"Wind {m.group(1).lower()}")
    elif a.wind_mph:
        hazards.append(f"Wind {a.wind_mph} mph")
    if m := re.search(r"MOST PROBABLE PEAK HAIL SIZE\.\.\.(.+?)\s*$", text, re.M):
        hazards.append(f"Hail {m.group(1).lower()}")
    elif a.hail_in:
        hazards.append(f'Hail {a.hail_in:g} in')
    if hazards:
        lines.append("Peak: " + " · ".join(hazards))
    return lines


def _wrap(d, text: str, font, width: int, max_lines: int = 2) -> list[str]:
    words, out, cur = text.split(), [], ""
    for w in words:
        trial = f"{cur} {w}".strip()
        if d.textlength(trial, font=font) <= width or not cur:
            cur = trial
        else:
            out.append(cur)
            cur = w
            if len(out) == max_lines:
                break
    if cur and len(out) < max_lines:
        out.append(cur)
    elif len(out) == max_lines and len(" ".join(out).split()) < len(words):
        out[-1] = out[-1].rstrip(".,;") + "…"
    return out


def drawable(a: Alert) -> bool:
    """Worth attaching a map to: it has a shape, or zones a shape can be built from."""
    if a.source == "swpc":
        return False
    if a.kind == "Product":  # text products: only the ones that carry an outline (WPC's MPDs)
        return bool(a.geometry)
    return bool(a.geometry) or (a.source == "nws" and bool(a.zones))
