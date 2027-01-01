// Stormify dashboard: feed + polygon map.
(() => {
  "use strict";

  // NWS's own hazard colors (weather.gov/help-map), as on the NWS hazards map; then the few events NWS
  // doesn't list. images.py keeps the same table. Everything else falls back by kind.
  const EVENT_COLORS = {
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
  };
  // SPC's own categorical outlook colors, lowest to highest risk.
  const RISK_COLORS = { TSTM: "#c1e9c1", MRGL: "#66a366", SLGT: "#ffe066", ENH: "#ffa366", MDT: "#e06666", HIGH: "#ee99ee" };
  const RISK_NAMES = { TSTM: "Thunderstorms", MRGL: "Marginal", SLGT: "Slight", ENH: "Enhanced", MDT: "Moderate", HIGH: "High" };
  const KIND_COLORS = {
    Emergency: "#ff2e63", Warning: "#ff6b3d", Watch: "#ffd23f", Advisory: "#5eb3ff",
    Statement: "#b4a7ff", Outlook: "#7fd4c1", Discussion: "#4fc3f7", Message: "#8b94a5", Product: "#c9b88a",
    Earthquake: "#f2c12e", Other: "#8b94a5",
  };
  const KINDS = ["Emergency", "Warning", "Watch", "Advisory", "Statement", "Outlook", "Discussion", "Product", "Earthquake"];
  // Earthquakes: a dot sized and colored by magnitude, one legend row per band.
  const isQuake = (a) => a.source === "usgs";
  const magOf = (a) => +((a.params || {}).mag) || 0;
  const QUAKE_BANDS = [[7, "#8b0000", "M7+"], [6, "#e0301e", "M6–6.9"], [5, "#ff7f0e", "M5–5.9"], [4, "#f2c12e", "M4–4.9"], [-9, "#e8e07a", "Under M4"]];
  const quakeBand = (a) => QUAKE_BANDS.find(([m]) => magOf(a) >= m);
  const quakeRadius = (a) => Math.max(4, Math.min(20, 3 + 2.6 * (magOf(a) - 2.5)));
  const TAG_LABELS = {
    emergency: "EMERGENCY", pds: "PDS", considerable: "CONSIDERABLE", destructive: "DESTRUCTIVE",
    observed: "OBSERVED", "tornado-possible": "TOR POSSIBLE", test: "TEST",
    "major-hurricane": "MAJOR", "hurricane-warning": "HU WARNING", "surge-warning": "SURGE WARNING",
    "ts-warning": "TS WARNING", "hurricane-watch": "HU WATCH", "surge-watch": "SURGE WATCH", "ts-watch": "TS WATCH",
    "watch-likely": "WATCH LIKELY", "risk-mdt": "MODERATE RISK", "risk-high": "HIGH RISK",
    tsunami: "TSUNAMI FLAG", "pager-yellow": "PAGER YELLOW", "pager-orange": "PAGER ORANGE", "pager-red": "PAGER RED",
    g3: "G3", g4: "G4", g5: "G5", s3: "S3", s4: "S4", s5: "S5", r3: "R3", r4: "R4", r5: "R5",
  };
  // NHC, SPC, SWPC and USGS products read better by their own title ("Tropical Storm Isaias Public
  // Advisory Number 4", "Day 1: Enhanced risk", "M4.6 Earthquake · 12 km NE of Ridgecrest, CA").
  const TITLED = new Set(["nhc", "spc", "swpc", "usgs"]);
  const labelFor = (a) => (TITLED.has(a.source) && a.headline) ? a.headline : a.event;
  const isOutlook = (a) => a.source === "spc" && a.kind === "Outlook";
  const topRisk = (a) => ((a.params || {}).risk_labels || []).slice(-1)[0];

  // "OAX (Omaha, NE)": keep the code, add where it is when we know.
  const OFFICES = window.STORMIFY_OFFICES || {};
  const officeLabel = (code) => code && OFFICES[code] ? `${code} (${OFFICES[code]})` : (code || "");

  const $ = (id) => document.getElementById(id);
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const colorFor = (a) => (a.tags || []).includes("emergency") ? "#ff2e63"
    : isQuake(a) ? quakeBand(a)[1]
    : (isOutlook(a) && RISK_COLORS[topRisk(a)]) || EVENT_COLORS[a.event] || KIND_COLORS[a.kind] || "#8b94a5";

  let meta = { timezone: Intl.DateTimeFormat().resolvedOptions().timeZone, time_display: ["local", "event", "zulu"] };
  let alerts = [];
  let loadedOnce = false, loadFailed = false;  // the legend says "Loading" until the first answer comes back
  let total = 0;
  // Cards are drawn a page at a time so a long list doesn't bog down a phone.
  const LIST_PAGE = 100;
  let shown = LIST_PAGE;
  const bodies = new Map();  // alert id -> full text, fetched when a card or sheet opens
  const pictures = new Map();  // alert id -> climate report infographic URL (IEM), from the same fetch
  const shares = new Map();  // alert id -> { image, themed, blocks } for "Share as image", from the same fetch
  const removals = new Map();  // alert id -> the rules that push it now, for "Remove from my alerts"
  const abouts = new Map();    // alert id -> what a mute could be about (event, office, zones, product, storm)
  const removeNotes = new Map();  // alert id -> { msg, undo } after taking it out of a rule
  const mobile = window.matchMedia("(max-width: 900px)");
  const HOVER = window.matchMedia("(hover: hover)");
  const openIds = new Set();  // cards unfolded in the list (wide screens); kept across refreshes
  let selected = new URLSearchParams(location.search).get("alert");
  // Opened from a notification (?alert=): once the first load lands, bring that alert up front
  // instead of leaving it somewhere down the list under the map.
  let deepLink = selected;
  let unforced = null;  // the selected alert, once its legend row has been switched off
  const activeKinds = new Set();
  const layers = new Map();
  // Alert types switched off from the legend, by legend key; remembered between visits.
  const hiddenKeys = new Set();
  try { JSON.parse(localStorage.getItem("hiddenPolys") || "[]").forEach((k) => hiddenKeys.add(k)); } catch { /* ignore */ }
  const saveHidden = () => { try { localStorage.setItem("hiddenPolys", JSON.stringify([...hiddenKeys])); } catch { /* ignore */ } };
  // One-tap switches in the Layers panel that thin the map out: warnings only, no marine alerts,
  // only the offices your rules name. They hide shapes on the map; the list keeps everything.
  const presets = new Set();
  try { JSON.parse(localStorage.getItem("mapPresets") || "[]").forEach((k) => presets.add(k)); } catch { /* ignore */ }
  const MARINE = new Set(["Small Craft Advisory", "Gale Warning", "Gale Watch", "Special Marine Warning",
    "Marine Weather Statement", "Hazardous Seas Warning", "Hazardous Seas Watch", "Storm Warning", "Storm Watch",
    "Hurricane Force Wind Warning", "Hurricane Force Wind Watch", "Heavy Freezing Spray Warning",
    "Heavy Freezing Spray Watch", "Freezing Spray Advisory", "Brisk Wind Advisory", "Low Water Advisory",
    "Rip Current Statement", "Beach Hazards Statement", "High Surf Advisory",
    "High Surf Warning"]);
  // Which SPC outlooks are drawn, by group ("conv1" = Day 1 convective, "torn", "hail", ...). Each
  // covers half the country, so they're opt-in; only the Day 1 convective outlook starts on.
  const outlooksOn = new Set(["conv1"]);
  try {
    const saved = localStorage.getItem("outlooksOn");
    if (saved !== null) { outlooksOn.clear(); JSON.parse(saved).forEach((k) => outlooksOn.add(k)); }
  } catch { /* ignore */ }
  const OUTLOOK_GROUPS = [
    ["conv1", "Day 1"], ["conv2", "Day 2"], ["conv3", "Day 3"], ["torn", "Tornado"], ["hail", "Hail"],
    ["wind", "Wind"], ["prob", "Day 3–8 severe"], ["fire", "Fire weather"], ["dryt", "Dry thunder"],
  ];
  function outlookGroup(a) {
    const e = a.event || "";
    let m;
    if ((m = /^Day (\d) Convective Outlook/.exec(e))) return "conv" + m[1];
    if (/Tornado Outlook/.test(e)) return "torn";
    if (/Hail Outlook/.test(e)) return "hail";
    if (/Wind Outlook/.test(e)) return "wind";
    if (/Severe Outlook/.test(e)) return "prob";
    if (/Fire Weather Outlook/.test(e)) return "fire";
    if (/Dry Thunderstorm Outlook/.test(e)) return "dryt";
    return "other";
  }
  let outlookShown = new Map();  // group -> id of the outlook drawn for it (soonest day, newest issuance)

  // ---- multi-select dropdown: a button that opens a searchable list of checkboxes ----------
  // Fires "ms-change" on its element whenever the picked set changes.
  function multiSelect(el, labelOf = (v) => v) {
    const picked = new Set();
    let options = [];
    const placeholder = el.dataset.placeholder, noun = el.dataset.noun;
    el.innerHTML = `<button type="button" class="ms-btn" aria-haspopup="true" aria-expanded="false"></button>
      <div class="ms-pop" hidden>
        <input type="search" class="ms-search" placeholder="Search…" autocomplete="off">
        <div class="ms-list" role="group"></div>
        <div class="ms-foot"><span class="muted small ms-n"></span><button type="button" class="ms-clear">Clear</button></div>
      </div>`;
    const btn = el.querySelector(".ms-btn"), pop = el.querySelector(".ms-pop");
    const search = el.querySelector(".ms-search"), list = el.querySelector(".ms-list");
    const label = () => {
      const v = [...picked];
      btn.textContent = !v.length ? placeholder : v.length <= 2 ? v.join(", ") : `${v.length} ${noun}`;
      btn.title = v.length ? v.map(labelOf).join("\n") : placeholder;
      btn.classList.toggle("on", v.length > 0);
      el.querySelector(".ms-n").textContent = v.length ? `${v.length} picked` : "";
    };
    // Picked ones first, then the rest; the search matches the label (code or city for offices).
    const draw = () => {
      const q = search.value.trim().toLowerCase();
      const all = [...new Set([...picked, ...options])];
      const rows = all.filter((v) => !q || labelOf(v).toLowerCase().includes(q))
        .sort((a, b) => (picked.has(b) - picked.has(a)) || a.localeCompare(b));
      list.innerHTML = rows.length
        ? rows.map((v) => `<label class="ms-row"><input type="checkbox" value="${esc(v)}"${picked.has(v) ? " checked" : ""}><span>${esc(labelOf(v))}</span></label>`).join("")
        : `<div class="muted small ms-none">Nothing matches.</div>`;
    };
    const changed = () => { label(); el.dispatchEvent(new Event("ms-change", { bubbles: true })); };
    const open = (on) => {
      pop.hidden = !on;
      btn.setAttribute("aria-expanded", String(on));
      if (!on) return;
      search.value = "";
      draw();
      // Keep the panel on screen when the button sits near the right edge (phones).
      pop.style.left = "0"; pop.style.right = "auto";
      if (pop.getBoundingClientRect().right > window.innerWidth - 8) { pop.style.left = "auto"; pop.style.right = "0"; }
      if (!mobile.matches) search.focus();
    };
    btn.addEventListener("click", () => open(pop.hidden));
    search.addEventListener("input", (e) => { e.stopPropagation(); draw(); });
    list.addEventListener("change", (e) => {
      e.stopPropagation();
      const v = e.target.value;
      e.target.checked ? picked.add(v) : picked.delete(v);
      changed();
    });
    el.querySelector(".ms-clear").addEventListener("click", () => { picked.clear(); draw(); changed(); });
    document.addEventListener("click", (e) => { if (!pop.hidden && !el.contains(e.target)) open(false); });
    el.addEventListener("keydown", (e) => { if (e.key === "Escape" && !pop.hidden) { e.stopPropagation(); open(false); btn.focus(); } });
    label();
    return {
      get: () => [...picked],
      setOptions(list) { options = list; if (!pop.hidden) draw(); },
    };
  }

  const officePick = multiSelect($("f-office"), officeLabel);
  const eventPick = multiSelect($("f-event"));

  // ---- map ----------------------------------------------------------------
  // Keep shape labels inside the map: Leaflet places them beside the pointer and lets them run
  // off the edge, which on a phone hides most of a long name.
  const placeTooltip = L.Tooltip.prototype._setPosition;
  L.Tooltip.prototype._setPosition = function (pos) {
    placeTooltip.call(this, pos);
    const el = this._container, m = this._map;
    if (!el || !m) return;
    const at = L.DomUtil.getPosition(el), cp = m.layerPointToContainerPoint(at), size = m.getSize(), pad = 6;
    const w = el.offsetWidth, h = el.offsetHeight;
    const dx = Math.max(pad - cp.x, Math.min(0, size.x - pad - w - cp.x));
    const dy = Math.max(pad - cp.y, Math.min(0, size.y - pad - h - cp.y));
    el.classList.toggle("nudged", dx !== 0 || dy !== 0);
    if (dx || dy) L.DomUtil.setPosition(el, at.add([dx, dy]));
  };
  // Where the map opens and the Home button goes when no home view is saved: the lower 48.
  const CONUS = [[24.5, -124.8], [49.4, -66.9]];
  // Quarter zoom steps, so a fit can use the whole of a narrow phone map instead of dropping a full level.
  const map = L.map("map", { zoomControl: true, preferCanvas: true, zoomSnap: 0.25 }).fitBounds(CONUS);
  // CARTO's dark tiles need a free key; without one, fall back to standard OpenStreetMap tiles.
  const mapKey = document.body.dataset.mapKey;
  const OSM_ATTR = '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>';
  if (mapKey) {
    L.tileLayer(`https://{s}.basemaps.cartocdn.com/dark_all/{z}/{x}/{y}{r}.png?key=${encodeURIComponent(mapKey)}`, {
      attribution: OSM_ATTR + ' &copy; <a href="https://carto.com/attributions">CARTO</a>',
      subdomains: "abcd", maxZoom: 19, className: "base-tiles",
    }).addTo(map);
    // Borders and roads again, over the radar and the shapes: the same map without names, blended so
    // only its light linework shows (the dark land adds nothing). Then the names alone on top of it all.
    const carto = (style) => `https://{s}.basemaps.cartocdn.com/${style}/{z}/{x}/{y}{r}.png?key=${encodeURIComponent(mapKey)}`;
    map.createPane("linework").style.zIndex = 420;
    map.createPane("placenames").style.zIndex = 430;
    L.tileLayer(carto("dark_nolabels"), { pane: "linework", subdomains: "abcd", maxZoom: 19 }).addTo(map);
    L.tileLayer(carto("dark_only_labels"), { pane: "placenames", subdomains: "abcd", maxZoom: 19 }).addTo(map);
  } else {
    L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", { attribution: OSM_ATTR, maxZoom: 19 }).addTo(map);
  }
  const polyGroup = L.featureGroup().addTo(map);
  // Outline widths: thinner on a phone, where the shapes are small and a wide edge hides them.
  const LINE = window.matchMedia("(max-width: 700px)").matches ? 0.75 : 1;

  // ---- radar: NEXRAD base reflectivity mosaic, straight from Iowa State's tile cache ----------
  // The browser fetches these itself, so the server does no work for them. IEM rebuilds the mosaic
  // every 5 minutes; the tiles are re-asked for on that cadence while the layer is on.
  const RADAR_URL = "https://mesonet.agron.iastate.edu/cache/tile.py/1.0.0/nexrad-n0q-900913/{z}/{x}/{y}.png";
  const radar = L.tileLayer(RADAR_URL, {
    attribution: 'Radar: <a href="https://mesonet.agron.iastate.edu/">IEM</a>',
    opacity: 0.6, zIndex: 5, maxZoom: 19, maxNativeZoom: 12,
  });
  const radarFrames = new Map();  // loop frames: minutes ago -> tile layer (see the radar loop below)
  let radarOn = true;
  try { radarOn = localStorage.getItem("radar") !== "0"; } catch { /* ignore */ }
  try {
    const op = parseFloat(localStorage.getItem("radarOpacity"));
    if (op >= 0.1 && op <= 1) radar.setOpacity(op);
  } catch { /* ignore */ }
  if (radarOn) radar.addTo(map);

  // ---- precip type: NOAA MRMS PrecipFlag (rain / snow / hail ...), WMS from NOAA's GeoServer ----
  // MRMS updates every 2 minutes and the server keeps about 2 hours of scans, listed in its
  // capabilities. The browser fetches everything; frames for the loop are only loaded while it plays.
  const PTYPE_WMS = "https://opengeo.ncep.noaa.gov/geoserver/conus/conus_pcpn_typ/ows";
  const PTYPE_CAPS = `${PTYPE_WMS}?service=WMS&version=1.3.0&request=GetCapabilities`;
  // NOAA's legend labels its colors with short codes (MRMS PrecipFlag); these are the names.
  const PTYPE_NAMES = {
    WS: "Rain (warm)", CS: "Rain (cool)", C: "Convective", S: "Snow",
    H: "Hail", ST: "Tropical rain", CT: "Tropical conv.",
  };
  const PTYPE_TITLES = {
    WS: "Warm stratiform rain", CS: "Cool stratiform rain", C: "Convective rain", S: "Snow",
    H: "Rain mixed with hail", ST: "Tropical stratiform rain", CT: "Tropical convective rain",
  };
  const PTYPE_LEGEND_URL = `${PTYPE_WMS}?service=WMS&version=1.3.0&request=GetLegendGraphic&layer=conus_pcpn_typ`;
  // Colors come from the server's own style, so the key can't drift from the map. If the JSON
  // legend isn't available, show the server's legend picture instead.
  async function ptypeLoadKey() {
    const key = ptypeBox.querySelector(".pt-key");
    if (key.dataset.loaded) return;
    try {
      const r = await fetch(`${PTYPE_LEGEND_URL}&format=application/json`);
      if (!r.ok) throw new Error(r.status);
      const j = await r.json();
      const entries = [];
      const walk = (o) => {
        if (!o || typeof o !== "object") return;
        if (Array.isArray(o.entries)) entries.push(...o.entries);
        else Object.values(o).forEach(walk);
      };
      walk(j);
      const rows = entries.filter((e) => e.label && e.color && parseFloat(e.opacity ?? 1) > 0);
      if (!rows.length) throw new Error("empty");
      key.innerHTML = "";
      for (const e of rows) {
        const span = document.createElement("span"), i = document.createElement("i");
        i.style.background = e.color;
        span.title = PTYPE_TITLES[e.label.trim()] || e.label;
        span.append(i, PTYPE_NAMES[e.label.trim()] || e.label);
        key.append(span);
      }
    } catch {
      key.innerHTML = "";
      const img = document.createElement("img");
      img.src = `${PTYPE_LEGEND_URL}&format=image/png&width=20&height=20&legend_options=fontColor:0xDDDDDD;fontAntiAliasing:true`;
      img.alt = "Precip type legend";
      key.classList.add("pt-img");
      key.append(img);
    }
    key.dataset.loaded = "1";
  }
  const ptype = L.layerGroup();
  const ptypeFrames = new Map();  // time ("" = newest) -> WMS layer
  let ptypeTimes = [];            // loop frames, oldest first
  let ptypeIdx = -1;              // shown frame in ptypeTimes; -1 = newest without a TIME
  let ptypeTimer = null;
  function ptypeLayer(time) {
    let l = ptypeFrames.get(time);
    if (!l) {
      const o = {
        layers: "conus_pcpn_typ", format: "image/png", transparent: true, version: "1.3.0",
        opacity: 0, zIndex: 6, maxZoom: 19, maxNativeZoom: 10, bounds: [[20, -130], [55, -60]],
        attribution: 'Precip type: <a href="https://opengeo.ncep.noaa.gov/">NOAA MRMS</a>',
      };
      if (time) o.time = time;
      l = L.tileLayer.wms(PTYPE_WMS, o);
      ptypeFrames.set(time, l);
      ptype.addLayer(l);
    }
    return l;
  }
  function ptypeShow(time) {
    const want = ptypeLayer(time), op = radar.options.opacity;
    for (const l of ptypeFrames.values()) l.setOpacity(l === want ? op : 0);
    ptypeBox.querySelector(".pt-time").textContent = time ? clock(new Date(time), meta.timezone) || "" : "Latest";
  }
  function ptypeDrop(keep) {  // remove frame layers no longer needed
    for (const [t, l] of ptypeFrames) if (!keep.has(t)) { ptype.removeLayer(l); ptypeFrames.delete(t); }
  }
  // Read the scan times from the capabilities; keep one frame per 10 minutes plus the newest.
  async function ptypeLoadTimes() {
    try {
      const r = await fetch(PTYPE_CAPS, { cache: "no-store" });
      if (!r.ok) throw new Error(r.status);
      const doc = new DOMParser().parseFromString(await r.text(), "text/xml");
      const dim = [...doc.getElementsByTagName("Dimension")].find((d) => d.getAttribute("name") === "time");
      const all = (dim ? dim.textContent : "").split(",").map((t) => t.trim()).filter((t) => !isNaN(Date.parse(t)));
      all.sort((a, b) => Date.parse(a) - Date.parse(b));
      const picked = [], seen = new Set();
      for (const t of all) {
        const slot = Math.floor(Date.parse(t) / 600000);
        if (!seen.has(slot)) { seen.add(slot); picked.push(t); }
      }
      if (all.length && picked[picked.length - 1] !== all[all.length - 1]) picked.push(all[all.length - 1]);
      ptypeTimes = picked;
    } catch { ptypeTimes = []; }
    ptypeBox.querySelector(".pt-play").disabled = ptypeTimes.length < 2;
  }
  function ptypeStop() {
    clearInterval(ptypeTimer); ptypeTimer = null; ptypeIdx = -1;
    const btn = ptypeBox.querySelector(".pt-play");
    btn.textContent = "▶"; btn.setAttribute("aria-label", "Play loop"); btn.title = "Play loop";
    ptypeDrop(new Set([""]));
    if (map.hasLayer(ptype)) ptypeShow("");
  }
  async function ptypePlay() {
    await ptypeLoadTimes();
    if (ptypeTimes.length < 2 || !map.hasLayer(ptype)) return;
    const btn = ptypeBox.querySelector(".pt-play");
    btn.textContent = "❚❚"; btn.setAttribute("aria-label", "Pause loop"); btn.title = "Pause loop";
    ptypeDrop(new Set(["", ...ptypeTimes]));
    for (const t of ptypeTimes) ptypeLayer(t);  // start loading every frame now, hidden
    ptypeIdx = 0;
    ptypeShow(ptypeTimes[0]);
    ptypeTimer = setInterval(() => {
      if (document.hidden) return;
      ptypeIdx = (ptypeIdx + 1) % ptypeTimes.length;
      ptypeShow(ptypeTimes[ptypeIdx]);
    }, 700);
  }
  // Play/pause, the frame time and the color key; shown only while the layer is on.
  const PtypeBox = L.Control.extend({
    options: { position: "bottomright" },
    onAdd() {
      const el = L.DomUtil.create("div", "ptype-box");
      el.innerHTML = '<div class="pt-head"><button type="button" class="pt-play" title="Play loop" aria-label="Play loop" disabled>▶</button>'
        + '<button type="button" class="pt-title" aria-expanded="true" title="Show or hide the key">Precip type</button>'
        + '<span class="pt-time muted">Latest</span></div>'
        + '<div class="pt-key"></div>';
      el.querySelector(".pt-play").addEventListener("click", () => { if (ptypeTimer) ptypeStop(); else ptypePlay(); });
      // The key folds away by tapping the title; it starts folded on a phone, where room is short.
      const title = el.querySelector(".pt-title");
      const fold = (on) => { el.classList.toggle("folded", on); title.setAttribute("aria-expanded", String(!on)); };
      fold(window.matchMedia("(max-width: 700px)").matches);
      title.addEventListener("click", () => fold(!el.classList.contains("folded")));
      L.DomEvent.disableClickPropagation(el);
      L.DomEvent.disableScrollPropagation(el);
      return el;
    },
  });
  const ptypeCtl = new PtypeBox();
  ptypeCtl.addTo(map);
  const ptypeBox = ptypeCtl.getContainer();
  ptypeBox.hidden = true;
  function ptypeOn() {
    ptypeBox.hidden = false;
    ptypeStop();
    ptypeLoadTimes();
    ptypeLoadKey();
  }
  function ptypeOff() {
    ptypeBox.hidden = true;
    clearInterval(ptypeTimer); ptypeTimer = null; ptypeIdx = -1;
    ptypeDrop(new Set());
  }
  let ptypeStart = false;
  try { ptypeStart = localStorage.getItem("precipType") === "1"; } catch { /* ignore */ }
  function setRadar(on) {
    if (!on) radarStop();
    if (on) radar.addTo(map); else map.removeLayer(radar);
    radarBox.hidden = !on;
    $("lp-radar").checked = on;
    try { localStorage.setItem("radar", on ? "1" : "0"); } catch { /* ignore */ }
  }
  function setPtype(on) {
    if (on) { ptype.addTo(map); ptypeOn(); } else { map.removeLayer(ptype); ptypeOff(); }
    $("lp-ptype").checked = on;
    try { localStorage.setItem("precipType", on ? "1" : "0"); } catch { /* ignore */ }
  }
  function setOpacity(pct) {
    radar.setOpacity(pct / 100);
    for (const l of radarFrames.values()) l.setOpacity(pct / 100);
    if (map.hasLayer(ptype)) ptypeShow(ptypeIdx < 0 ? "" : ptypeTimes[ptypeIdx]);
    $("lp-opacity").value = pct;
    $("lp-opacity-out").textContent = `${pct}%`;
  }
  $("lp-radar").checked = radarOn;
  setPtype(ptypeStart);
  setOpacity(Math.round(radar.options.opacity * 100));
  $("lp-radar").addEventListener("change", (e) => setRadar(e.target.checked));
  $("lp-ptype").addEventListener("change", (e) => setPtype(e.target.checked));
  $("lp-opacity").addEventListener("input", (e) => {
    setOpacity(+e.target.value);
    try { localStorage.setItem("radarOpacity", String(e.target.value / 100)); } catch { /* ignore */ }
  });

  // ---- radar loop: the last 50 minutes, from IEM's time-offset copies of the same mosaic ----------
  // IEM keeps the mosaic from 5, 10 ... 50 minutes ago as tile layers of their own. Frames load in
  // the browser only while the loop plays; one that fails to load is skipped.
  const RADAR_STEPS = [50, 45, 40, 35, 30, 25, 20, 15, 10, 5, 0];  // minutes ago, oldest first
  let radarTimer = null, radarIdx = -1, radarHold = 0;
  const radarShown = (l, on) => { const c = l.getContainer(); if (c) c.style.visibility = on ? "" : "hidden"; };
  function radarFrame(min) {
    if (!min) return radar;
    let l = radarFrames.get(min);
    if (!l) {
      // IEM's older copies of the mosaic: nexrad-n0q-900913-m05m ... -m50m.
      const url = RADAR_URL.replace("nexrad-n0q-900913", `nexrad-n0q-900913-m${String(min).padStart(2, "0")}m`);
      l = L.tileLayer(`${url}?t=${Math.floor(Date.now() / 300000)}`, {
        opacity: radar.options.opacity, zIndex: 5, maxZoom: 19, maxNativeZoom: 12 });
      l.on("tileload", () => { l.loaded = true; });
      l.on("tileerror", () => { l.failed = (l.failed || 0) + 1; });
      radarFrames.set(min, l);
      l.addTo(map);
      radarShown(l, false);
    }
    return l;
  }
  function radarShow(i) {
    radarIdx = i;
    RADAR_STEPS.forEach((min, k) => radarShown(radarFrame(min), k === i));
    radarBox.querySelector(".pt-time").textContent = RADAR_STEPS[i] ? `${RADAR_STEPS[i]} min ago` : "Latest";
  }
  function radarStop() {
    clearInterval(radarTimer); radarTimer = null; radarIdx = -1;
    for (const l of radarFrames.values()) map.removeLayer(l);
    radarFrames.clear();
    radarShown(radar, true);
    const btn = radarBox.querySelector(".pt-play");
    btn.textContent = "▶"; btn.title = "Play the last 50 minutes"; btn.setAttribute("aria-label", btn.title);
    radarBox.querySelector(".pt-time").textContent = "Latest";
  }
  function radarPlay() {
    if (!map.hasLayer(radar)) return;
    const btn = radarBox.querySelector(".pt-play");
    btn.textContent = "❚❚"; btn.title = "Pause"; btn.setAttribute("aria-label", "Pause the radar loop");
    RADAR_STEPS.forEach(radarFrame);  // start loading every frame now, hidden
    radarShow(0);
    radarHold = 0;
    radarTimer = setInterval(() => {
      if (document.hidden) return;
      // Linger on the newest frame, then start over.
      if (radarIdx === RADAR_STEPS.length - 1 && radarHold++ < 3) return;
      radarHold = 0;
      let next = radarIdx;
      for (let n = 0; n < RADAR_STEPS.length; n++) {
        next = (next + 1) % RADAR_STEPS.length;
        const l = radarFrame(RADAR_STEPS[next]);
        if (l === radar || l.loaded || !l.failed) break;  // skip a frame IEM didn't serve
      }
      radarShow(next);
    }, 450);
  }
  const RadarBox = L.Control.extend({
    options: { position: "bottomright" },
    onAdd() {
      const el = L.DomUtil.create("div", "ptype-box radar-box");
      el.innerHTML = '<div class="pt-head"><button type="button" class="pt-play" title="Play the last 50 minutes" aria-label="Play the last 50 minutes">▶</button>'
        + '<b>Radar</b><span class="pt-time muted">Latest</span></div>';
      el.querySelector(".pt-play").addEventListener("click", () => { if (radarTimer) radarStop(); else radarPlay(); });
      L.DomEvent.disableClickPropagation(el);
      return el;
    },
  });
  const radarBox = new RadarBox().addTo(map).getContainer();
  radarBox.hidden = !radarOn;

  // ---- storm reports: what spotters and instruments reported, as dots ---------------------------
  const REPORT_COLORS = { tornado: "#ff3b30", hail: "#34c759", wind: "#4da3ff", flood: "#5ad1c6", winter: "#ffffff", other: "#b0b6c2" };
  const reportsGroup = L.layerGroup();
  let reportsOn = true, reportsText = "";
  try { reportsOn = localStorage.getItem("reports") !== "0"; } catch { /* ignore */ }
  function reportHtml(r) {
    const when = r.valid ? `${dayLabel(r.valid)} ${clock(new Date(r.valid), meta.timezone) || ""}` : "";
    const where = [r.place, [r.county, r.state].filter(Boolean).join(", ")].filter(Boolean).join(" · ");
    return `<div class="report"><b>${esc(r.event)}${r.mag ? " · " + esc(r.mag) : ""}</b>`
      + `<div>${esc(where)}</div><div class="muted small">${esc(when)}${r.source ? " · " + esc(r.source) : ""}${r.office ? " · " + esc(r.office) : ""}</div>`
      + (r.remarks ? `<div class="small">${esc(r.remarks)}</div>` : "") + `</div>`;
  }
  async function loadReports() {
    if (!reportsOn) return;
    try {
      const r = await getJSON("/api/reports?hours=" + encodeURIComponent($("f-hours").value));
      if (!r.ok) return;
      const text = await r.text();
      if (text === reportsText) return;
      reportsText = text;
      reportsGroup.clearLayers();
      for (const rep of JSON.parse(text).reports || []) {
        const c = REPORT_COLORS[rep.group] || REPORT_COLORS.other;
        L.circleMarker([rep.lat, rep.lon], { radius: rep.group === "tornado" ? 6 : 4.5, color: "#10141a", weight: 1.2, fillColor: c, fillOpacity: 0.95, renderer: reportsRenderer })
          .bindPopup(() => reportHtml(rep), { className: "pick-popup", maxWidth: 280, closeButton: false })
          .addTo(reportsGroup);
      }
    } catch { /* try again next time */ }
  }
  // Drawn as SVG above the alert shapes' canvas, so a report inside a warning can still be tapped
  // (and, unlike a second canvas, the gaps between dots still pass taps down to the shapes).
  const reportsRenderer = L.svg({ pane: "markerPane" });
  function setReports(on) {
    reportsOn = on;
    $("lp-reports").checked = on;
    if (on) { reportsGroup.addTo(map); loadReports(); } else map.removeLayer(reportsGroup);
    try { localStorage.setItem("reports", on ? "1" : "0"); } catch { /* ignore */ }
  }
  $("lp-reports").addEventListener("change", (e) => setReports(e.target.checked));

  // ---- the map's own buttons: Layers (everything that changes what's drawn) and Home ----------
  const MapButtons = L.Control.extend({
    options: { position: "topright" },
    onAdd() {
      const box = L.DomUtil.create("div", "map-buttons");
      box.innerHTML = '<button type="button" id="layers-btn" aria-expanded="false" aria-controls="layers" title="Radar, outlooks and what\'s shown">'
        + '<svg viewBox="0 0 16 16" width="15" height="15" aria-hidden="true"><path d="M8 1.5 1.5 5 8 8.5 14.5 5zM1.5 8 8 11.5 14.5 8M1.5 11 8 14.5 14.5 11" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linejoin="round"/></svg>Layers</button>'
        + '<button type="button" id="home-btn" title="Back to your home view" aria-label="Home view">'
        + '<svg viewBox="0 0 16 16" width="15" height="15" aria-hidden="true"><path d="M2 7.5 8 2l6 5.5M3.5 6.5V14h3.25v-4h2.5v4h3.25V6.5" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round" stroke-linecap="round"/></svg></button>';
      L.DomEvent.disableClickPropagation(box);
      L.DomEvent.disableScrollPropagation(box);
      return box;
    },
  });
  new MapButtons().addTo(map);
  function setLayersOpen(on) {
    $("layers").hidden = !on;
    $("layers-btn").setAttribute("aria-expanded", String(on));
    if (on) { drawOutlookChips(); renderLegend(); }
  }
  $("layers-btn").addEventListener("click", () => setLayersOpen($("layers").hidden));
  $("lp-close").addEventListener("click", () => setLayersOpen(false));
  $("lp-presets").addEventListener("click", (e) => {
    const k = e.target.dataset.preset; if (!k) return;
    presets.has(k) ? presets.delete(k) : presets.add(k);
    try { localStorage.setItem("mapPresets", JSON.stringify([...presets])); } catch { /* ignore */ }
    drawPresetChips();
    applyVisibility();
    highlight(selected);
    renderLegend();
  });
  function drawPresetChips() {
    $("lp-presets").querySelectorAll("[data-preset]").forEach((b) => {
      b.classList.toggle("on", presets.has(b.dataset.preset));
      b.setAttribute("aria-pressed", String(presets.has(b.dataset.preset)));
    });
    $("layers-btn").classList.toggle("on", presets.size > 0);
  }
  // One chip per kind of outlook that's loaded, plus "None" to clear them in one tap.
  function drawOutlookChips() {
    const have = new Set(alerts.filter(isOutlook).map(outlookGroup));
    const groups = OUTLOOK_GROUPS.filter(([k]) => have.has(k));
    $("lp-outlook-box").hidden = !groups.length;
    $("lp-outlooks").innerHTML = groups.map(([k, label]) =>
      `<button type="button" class="chip${outlooksOn.has(k) ? " on" : ""}" data-group="${k}" aria-pressed="${outlooksOn.has(k)}">${label}</button>`).join("")
      + `<button type="button" class="chip" data-group=""${groups.some(([k]) => outlooksOn.has(k)) ? "" : " disabled"}>None</button>`;
  }
  $("lp-outlooks").addEventListener("click", (e) => {
    const k = e.target.dataset.group;
    if (k === undefined) return;
    if (k === "") outlooksOn.clear(); else outlooksOn.has(k) ? outlooksOn.delete(k) : outlooksOn.add(k);
    try { localStorage.setItem("outlooksOn", JSON.stringify([...outlooksOn])); } catch { /* ignore */ }
    if (loadedOnce) render();
    drawOutlookChips();
  });
  const refreshRadar = () => {
    if (map.hasLayer(radar) && !radarTimer) radar.setUrl(`${RADAR_URL}?t=${Math.floor(Date.now() / 300000)}`);
    // The newest precip type frame has no TIME, so a cache-busting param asks for the latest scan.
    const latest = ptypeFrames.get("");
    if (latest && !ptypeTimer) latest.setParams({ t: Math.floor(Date.now() / 120000) });
  };
  setInterval(() => { if (!document.hidden) refreshRadar(); }, 60000);

  // ---- legend: what's drawn in the current view, so screenshots explain themselves ----
  // On a wide screen it sits on the map; on a phone, where the map is small, it's in the Layers panel.
  const legendEl = document.createElement("div");
  legendEl.className = "legend";
  L.DomEvent.disableClickPropagation(legendEl);
  L.DomEvent.disableScrollPropagation(legendEl);
  legendEl.addEventListener("click", (e) => {
    const all = e.target.closest("[data-all]");
    if (all) { setAllHidden(all.dataset.all === "hide"); return; }
    const row = e.target.closest(".legend-row[data-key]");
    if (row) { toggleKey(row.dataset.key); return; }
    if (!e.target.closest(".legend-head") || mobile.matches) return;
    legendEl.classList.toggle("collapsed");
    try { localStorage.setItem("legendCollapsed", legendEl.classList.contains("collapsed") ? "1" : ""); } catch { /* ignore */ }
  });
  legendEl.addEventListener("keydown", (e) => {
    const row = (e.key === "Enter" || e.key === " ") && e.target.closest(".legend-row[data-key]");
    if (row) { e.preventDefault(); toggleKey(row.dataset.key); }
  });
  try { if (localStorage.getItem("legendCollapsed")) legendEl.classList.add("collapsed"); } catch { /* ignore */ }
  const LegendBox = L.Control.extend({ options: { position: "bottomleft" }, onAdd() { return L.DomUtil.create("div", "legend-slot"); } });
  const legendSlot = new LegendBox().addTo(map).getContainer();
  // Why the map is empty (loading, nothing matches, nothing here), for when the legend isn't on it.
  const mapNote = L.DomUtil.create("div", "map-note", map.getContainer());
  mapNote.hidden = true;
  function placeLegend() {
    (mobile.matches ? $("lp-legend") : legendSlot).appendChild(legendEl);
    $("lp-legend").hidden = !mobile.matches;
  }
  placeLegend();
  // Keep the legend inside the map and below the zoom buttons.
  function fitLegend() {
    const z = map.zoomControl.getContainer();
    const room = map.getSize().y - (z.offsetTop + z.offsetHeight) - 20;
    legendEl.style.maxHeight = mobile.matches ? "" : `min(45vh, ${Math.max(room, 80)}px)`;
  }
  map.on("resize", fitLegend);
  fitLegend();
  window.stormify = { map };  // handy for debugging from the console

  // ---- time formatting: your local / event local / Zulu -----------------------
  function offsetLabel(iso) {
    const m = /([+-])(\d{2}):?(\d{2})$/.exec(iso || "");
    if (!m) return "";
    return `UTC${m[1]}${parseInt(m[2], 10)}${m[3] !== "00" ? ":" + m[3] : ""}`;
  }
  function clock(d, tz) {
    try {
      return d.toLocaleTimeString("en-US", { hour: "numeric", minute: "2-digit", timeZone: tz, timeZoneName: "short" });
    } catch { return null; }
  }
  function fmtTimes(iso, eventTz) {
    if (!iso) return "";
    const d = new Date(iso);
    if (isNaN(d)) return "";
    const parts = [];
    for (const k of meta.time_display) {
      if (k === "local") parts.push(clock(d, meta.timezone) || clock(d));
      else if (k === "event") {
        const e = eventTz && clock(d, eventTz);
        if (e) parts.push(e);
        else {
          // Show the issuing office's own wall-clock time from the ISO string.
          const m = /T(\d{2}):(\d{2})/.exec(iso);
          if (m) {
            let h = parseInt(m[1], 10); const ap = h >= 12 ? "PM" : "AM"; h = h % 12 || 12;
            parts.push(`${h}:${m[2]} ${ap} ${offsetLabel(iso)}`.trim());
          }
        }
      } else if (k === "zulu") {
        parts.push(`${String(d.getUTCHours()).padStart(2, "0")}${String(d.getUTCMinutes()).padStart(2, "0")}Z`);
      }
    }
    return [...new Set(parts)].join(" · ");
  }
  function dayLabel(iso) {
    const d = new Date(iso);
    if (isNaN(d)) return "";
    return d.toLocaleDateString("en-US", { month: "short", day: "numeric", timeZone: meta.timezone });
  }

  // ---- data -----------------------------------------------------------------
  function params() {
    const p = new URLSearchParams();
    p.set("hours", $("f-hours").value);
    if ($("f-action").value) p.set("action", $("f-action").value);
    if (activeKinds.size) p.set("kind", [...activeKinds].join(","));
    for (const o of officePick.get()) p.append("office", o);
    for (const e of eventPick.get()) p.append("event", e);
    if ($("f-q").value.trim()) p.set("q", $("f-q").value.trim());
    if ($("f-active").checked) p.set("active", "1");
    if (selected) p.set("id", selected);
    p.set("lite", "1");
    return p;
  }

  async function getJSON(url, opts) {
    const r = await fetch(url, { credentials: "same-origin", ...opts });
    if (r.status === 401) { location.href = "/login"; throw new Error("login"); }
    return r;
  }

  // The minute refresh usually brings back exactly what's already drawn (the server answers 304 and
  // the browser hands back its cached copy); skip the redraw then so a phone isn't rebuilding
  // hundreds of polygons and cards for nothing.
  let lastQuery = "", lastText = "";
  // A slow server can take longer than the minute between refreshes; don't stack a second request
  // behind one that's still running (filter changes still go through).
  let loading = null;
  async function load(reset) {
    if (loading && reset === undefined) return loading;
    const run = loading = loadNow(reset);
    try { return await run; } finally { if (loading === run) loading = null; }
  }
  // A small "Loading" pill over the map while alerts (and any zone outlines) are on their way.
  // It waits a moment before showing, so the quick minute refreshes don't make it blink.
  const busy = L.DomUtil.create("div", "busy", map.getContainer());
  busy.innerHTML = `<span class="spin" aria-hidden="true"></span>Loading alerts…`;
  busy.setAttribute("role", "status");
  busy.hidden = true;
  let busyCount = 0, busyTimer = null;
  function setBusy(on) {
    busyCount += on ? 1 : -1;
    clearTimeout(busyTimer);
    if (busyCount > 0) busyTimer = setTimeout(() => { busy.hidden = false; }, 250);
    else busy.hidden = true;
  }

  async function loadNow(reset) {
    setBusy(true);
    try {
      const q = params().toString();
      const [r] = await Promise.all([getJSON("/api/alerts?" + q), metaReady]);
      const text = await r.text();
      if (reset === true) shown = LIST_PAGE;
      if (reset === true || q !== lastQuery || text !== lastText) {
        const j = JSON.parse(text);
        const shapesOk = await attachZoneShapes(j.alerts || []);
        alerts = j.alerts || [];
        total = j.total ?? alerts.length;
        lastQuery = q; lastText = shapesOk ? text : "";
        loadedOnce = true;
        render();
      }
      if (deepLink) showDeepLink();
      $("updated").textContent = "updated " + new Date().toLocaleTimeString("en-US", { hour: "numeric", minute: "2-digit" });
      loadFailed = false;
    } catch (e) {
      if (e.message !== "login") { $("count").textContent = "Could not load alerts"; loadFailed = true; renderLegend(); }
    } finally { setBusy(false); }
  }

  // Alerts that only list zones arrive with their zone codes instead of an outline; the outlines
  // come once per state from /api/zones (the browser caches them) and are stitched together here.
  const zoneShapes = new Map();  // UGC code -> list of polygons, or null for none
  const UGC = /^[A-Z]{2}[CZ]\d{3}$/;
  async function fetchZones(prefix, fresh) {
    const r = await getJSON("/api/zones/" + prefix, fresh ? { cache: "no-cache" } : undefined);
    if (!r.ok) throw new Error("zones " + r.status);
    for (const [z, shape] of Object.entries(await r.json())) zoneShapes.set(z, shape);
  }
  // Two at a time, so a first visit asking for dozens of states doesn't tie up every worker on the server.
  async function fetchEach(prefixes, fresh) {
    const queue = [...prefixes];
    const worker = async () => { while (queue.length) await fetchZones(queue.shift(), fresh); };
    await Promise.all([worker(), worker()]);
  }
  async function attachZoneShapes(list) {
    const zoned = list.filter((a) => !a.geometry && (a.params || {}).geometry_source === "zones" && a.zones);
    const missing = () => [...new Set(zoned.flatMap((a) => a.zones).filter((z) => UGC.test(z) && !zoneShapes.has(z)))];
    const prefixes = (zones) => [...new Set(zones.map((z) => z.slice(0, 3)))];
    let ok = true;
    try {
      await fetchEach(prefixes(missing()), false);
      // Still missing: the cached copy is from before that zone was looked up, so ask the server again.
      await fetchEach(prefixes(missing()), true);
      missing().forEach((z) => zoneShapes.set(z, null));  // don't keep asking for it every minute
    } catch (e) {
      if (e.message === "login") throw e;
      ok = false;  // a hiccup: draw what we have and try again on the next refresh
    }
    for (const a of zoned) {
      const polys = a.zones.flatMap((z) => zoneShapes.get(z) || []);
      if (polys.length) a.geometry = { type: "MultiPolygon", coordinates: polys };
    }
    return ok;
  }

  async function loadMeta() {
    try {
      const r = await getJSON("/api/meta");
      meta = { ...meta, ...(await r.json()) };
      myOffices = new Set(meta.my_offices || []);
      if (presets.has("mine") && loadedOnce) { applyVisibility(); highlight(selected); renderLegend(); }
      if (!map._userMoved) goHome();
      officePick.setOptions(meta.offices || []);
      eventPick.setOptions(meta.events || []);
    } catch { /* keep defaults */ }
  }

  async function loadHealth() {
    try {
      const r = await fetch("/api/health");
      const h = await r.json();
      const el = $("health");
      el.className = "health " + h.status;
      const age = h.seconds_since_success;
      $("health-text").textContent = h.demo ? "sample data · not live" : h.status === "ok"
        ? `live · polled ${age}s ago · ${h.active_alerts ?? 0} active`
        : `poller stale${h.last_error ? " · " + h.last_error : ""}`;
    } catch { $("health-text").textContent = "status unknown"; }
  }

  // ---- where the map looks ---------------------------------------------------------
  // On a phone the list is a sheet over the bottom of the map, so "in view" means above the sheet.
  function fitTo(bounds, maxZoom, pad = 28) {
    if (!bounds || !bounds.isValid()) return;
    const under = mobile.matches ? Math.min(sheetHeight(), map.getSize().y * 0.6) : 0;
    map.fitBounds(bounds, { maxZoom, paddingTopLeft: [pad, pad], paddingBottomRight: [pad, pad + under] });
  }
  // An alert with no shape of its own (a text product, mostly) from a local forecast office: the
  // office's part of the map, roughly its forecast area. National centers have no spot, so null.
  function officeBounds(a) {
    const p = a && !a.geometry && (meta.office_points || {})[a.office];
    return p ? L.latLngBounds([p[0] - 1.6, p[1] - 2.3], [p[0] + 1.6, p[1] + 2.3]) : null;
  }
  // The saved home view (a spot and a zoom), or the lower 48. On a phone the spot is centered in
  // the part of the map above the sheet.
  function goHome() {
    const h = meta.home_view;
    if (!h || h.length !== 3) { fitTo(L.latLngBounds(CONUS), undefined, 2); return; }
    const under = mobile.matches ? Math.min(sheetHeight(), map.getSize().y * 0.6) : 0;
    map.setView(map.unproject(map.project([h[0], h[1]], h[2]).add([0, under / 2]), h[2]), h[2]);
  }
  // The middle of what's visible now, for "use the map as it is now".
  function viewNow() {
    const size = map.getSize();
    const under = mobile.matches ? Math.min(sheetHeight(), size.y * 0.6) : 0;
    const c = map.containerPointToLatLng([size.x / 2, (size.y - under) / 2]).wrap();
    return [+c.lat.toFixed(4), +c.lng.toFixed(4), map.getZoom()];
  }

  // ---- the phone's sheet: the list (or an opened alert) over the bottom of the map --------------
  // Three heights: just its bar, half the map, or all of it. Drag the bar, or tap it to fold.
  const PEEK = 46;
  let snap = "half";
  const sheetHeight = () => (mobile.matches ? $("feed").offsetHeight : 0);
  function setSnap(name, px) {
    snap = name;
    const H = $("layout").clientHeight;
    const h = px ?? (name === "peek" ? PEEK : name === "full" ? H : Math.round(H * 0.5));
    $("feed").style.height = mobile.matches ? `${h}px` : "";
    $("feed").dataset.snap = name;
    // Leaflet's bottom corner (attribution, precip type box) rides above the sheet.
    $("map").style.setProperty("--under", mobile.matches ? `${Math.min(h, Math.round(H * 0.5))}px` : "0px");
  }
  function dragSheet(head) {
    let start = null;
    head.addEventListener("pointerdown", (e) => {
      if (!mobile.matches || e.target.closest("button, a")) return;
      start = { y: e.clientY, h: $("feed").offsetHeight, moved: false };
      head.setPointerCapture(e.pointerId);
    });
    head.addEventListener("pointermove", (e) => {
      if (!start) return;
      const dy = e.clientY - start.y;
      if (Math.abs(dy) > 6) start.moved = true;
      if (start.moved) setSnap(snap, Math.max(PEEK, Math.min($("layout").clientHeight, start.h - dy)));
    });
    const end = () => {
      if (!start) return;
      const H = $("layout").clientHeight, h = $("feed").offsetHeight, moved = start.moved;
      start = null;
      if (!moved) { setSnap(snap === "half" ? "peek" : "half"); return; }
      setSnap(h < H * 0.25 ? "peek" : h < H * 0.75 ? "half" : "full");
    };
    head.addEventListener("pointerup", end);
    head.addEventListener("pointercancel", end);
  }

  // ---- render ------  // ---- render -----------------------------------------------------------------
  function render() {
    $("count").textContent = total > alerts.length
      ? `Newest ${alerts.length.toLocaleString()} of ${total.toLocaleString()} alerts`
      : `${alerts.length.toLocaleString()} alert${alerts.length === 1 ? "" : "s"}`;
    const list = $("list");
    if (!alerts.length) {
      polyGroup.clearLayers();
      layers.clear();
      lit = null;
      renderLegend();
      list.innerHTML = `<div class="empty">Nothing here for these filters.<br>Quiet skies, or widen the time range.</div>`;
      return;
    }
    // Outlooks cover half the country, so only the kinds switched on in the Layers panel are drawn
    // (the Day 1 convective outlook to start with), and of each kind only the soonest day's newest
    // issuance. Any other one draws when you pick it.
    outlookShown = new Map();
    const dayOf = (a) => (a.params || {}).day || +(/Day (\d)/.exec(a.event) || [0, 9])[1];
    for (const a of alerts) {  // newest first
      if (!isOutlook(a)) continue;
      const g = outlookGroup(a), cur = outlookShown.get(g);
      if (outlooksOn.has(g) && (!cur || dayOf(a) < dayOf(cur))) outlookShown.set(g, a);
    }
    for (const [g, a] of outlookShown) outlookShown.set(g, a.id);
    const outlookIds = new Set(outlookShown.values());
    // Likewise only the latest issuance of each alert: every update of a long-running advisory
    // repeats its shape, and stacking them all made the map slow to draw. Earlier updates draw
    // when you pick them. (Segments of one product share its send time, so they all count as latest.)
    const latest = new Map();
    for (const a of alerts) {
      const t = Date.parse(a.sent) || 0;
      if (a.thread_key && !(latest.get(a.thread_key) >= t)) latest.set(a.thread_key, t);
    }
    const drawn = (a) => a.id === selected || (isOutlook(a) ? outlookIds.has(a.id)
      : !a.thread_key || (Date.parse(a.sent) || 0) >= latest.get(a.thread_key));
    // Keep the layers already on the map and only build the new ones; rebuilding every shape each
    // time an alert arrived was most of the redraw work.
    const byId = new Map(alerts.map((a) => [a.id, a]));
    let changed = false;
    for (const [id, layer] of layers) {
      const a = byId.get(id);
      if (a && a.geometry && drawn(a)) { layer.alert = a; continue; }
      if (lit === layer) lit = null;
      polyGroup.removeLayer(layer);
      layers.delete(id);
      changed = true;
    }
    for (const a of alerts) {
      if (!layers.has(a.id) && drawn(a) && addLayer(a)) changed = true;
    }
    // Draw outlooks under watches under warnings under emergencies.
    if (changed) applyVisibility();
    highlight(selected);
    renderLegend();

    renderList();

    if (!$("layers").hidden) drawOutlookChips();
    // An alert opened from a link or a notification is brought into view once. Otherwise the map
    // stays where it is: at your home view (or the lower 48) to start, then wherever you put it.
    if (selected && !map._userMoved) {
      const b = layers.has(selected) ? layers.get(selected).bounds : officeBounds(alerts.find((x) => x.id === selected));
      if (b) { fitTo(b, 9); map._userMoved = true; }
    }
  }

  const ORDER = { Watch: 0, Advisory: 1, Statement: 1, Discussion: 1, Warning: 2, Emergency: 3, Earthquake: 4 };
  const drawOrder = (a) => isOutlook(a) ? -1 : (ORDER[a.kind] ?? 1);

  // Keep each step between points under 180° of longitude, so a shape that crosses the
  // dateline (a Pacific storm track, an Aleutian zone) stays together instead of drawing a
  // line the long way around the world. Carries on across parts so a storm's center and
  // track land on the same copy of the map.
  function unwrapLngs(geom) {
    let ref = null;
    const fix = (p) => {
      let x = p[0];
      if (ref !== null) { while (x - ref > 180) x -= 360; while (x - ref < -180) x += 360; }
      ref = x;
      return [x, ...p.slice(1)];
    };
    const walk = (c, depth) => depth === 0 ? fix(c) : c.map((x) => walk(x, depth - 1));
    const DEPTH = { Point: 0, MultiPoint: 1, LineString: 1, MultiLineString: 2, Polygon: 2, MultiPolygon: 3 };
    const go = (g) => {
      if (!g) return g;
      if (g.type === "GeometryCollection") return { ...g, geometries: (g.geometries || []).map(go) };
      if (!(g.type in DEPTH) || !g.coordinates) return g;
      return { ...g, coordinates: walk(g.coordinates, DEPTH[g.type]) };
    };
    return go(geom);
  }

  function addLayer(a) {
    if (!a.geometry || layers.has(a.id)) return layers.get(a.id);
    a.geometry = unwrapLngs(a.geometry);
    const c = colorFor(a);
    const watch = a.kind === "Watch";
    // Shapes built from zone outlines (no polygon of their own) get a dashed edge.
    const zoned = (a.params || {}).geometry_source === "zones";
    const subs = [], opts = {};
    let data = a.geometry, style = { color: c, weight: (watch ? 1.2 : 1.8) * LINE, fillColor: c, fillOpacity: watch ? 0.08 : 0.22, dashArray: zoned ? "5 4" : null };
    if (isOutlook(a)) {
      // One feature per risk area so each gets SPC's color.
      const labels = (a.params || {}).risk_labels || [];
      const colors = (a.params || {}).risk_colors || [];
      const named = ((a.params || {}).risk_names || []).length > 0;
      data = { type: "FeatureCollection", features: (a.geometry.geometries || []).map((g, i) => ({ type: "Feature", geometry: g, properties: { risk: labels[i], color: colors[i], key: riskKey(a, labels[i], named) } })) };
      opts.onEachFeature = (f, l) => subs.push(l);
      style = (f) => {
        const rc = f.properties.color || RISK_COLORS[f.properties.risk] || c;
        // Hatched "significant" areas come through black: outline them instead of shading.
        if (rc === "#000000") return { color: "#e8e8e8", weight: 1.5 * LINE, dashArray: "4 4", fill: false };
        return { color: rc, weight: 1.2 * LINE, fillColor: rc, fillOpacity: 0.18 };
      };
    }
    const layer = L.geoJSON(data, {
      ...opts,
      style,
      // Storm centers (NHC advisories) are points; their forecast track is a line.
      // Earthquakes are points too, sized by magnitude with a dark edge so they stand out on radar.
      pointToLayer: (_, latlng) => isQuake(a)
        ? L.circleMarker(latlng, { radius: quakeRadius(a), color: "#1a1a1a", weight: 1.5, fillColor: c, fillOpacity: 0.85 })
        : L.circleMarker(latlng, { radius: 7, color: c, weight: 2, fillColor: c, fillOpacity: 0.7 }),
    });
    layer.on("click", (e) => { L.DomEvent.stopPropagation(e); tapAt(e.latlng, layer.alert); });
    // Labels follow a mouse; under a finger they'd just sit on the map after every tap.
    if (HOVER.matches) layer.bindTooltip(`${esc(labelFor(a))} · ${esc(officeLabel(a.office))}`, { sticky: true });
    layer.addTo(polyGroup);
    if (isOutlook(a)) layer.bringToBack();
    layer.bounds = layer.getBounds();  // the legend checks these on every pan; work them out once
    layer.alert = a;
    layer.subs = subs;  // outlook risk areas, so each level can be hidden on its own
    layers.set(a.id, layer);
    return layer;
  }

  // Legend key for one outlook area: categorical outlooks share a key per risk level ("risk:SLGT");
  // probability and fire outlooks are keyed per outlook too ("risk:Day 1 Hail Outlook:0.15").
  const riskKey = (a, label, named) => named ? `risk:${a.event}:${label}` : "risk:" + label;

  // Legend key for an alert: storms by name, everything else by event (emergencies on their own).
  // Outlooks are keyed per risk level instead ("risk:SLGT").
  function alertKey(a) {
    const storm = a.source === "nhc" ? ((a.params || {}).storm || a.event) : "";
    if (storm) return "nhc:" + storm;
    if (isQuake(a)) return "quake:" + quakeBand(a)[2];
    return a.event + ((a.tags || []).includes("emergency") ? ":emergency" : "");
  }

  // Whether the Layers panel's switches let an alert's shape show. Outlooks, storms and quakes have
  // their own switches (outlook chips, legend rows), so "warnings only" and "my offices" leave them be.
  let myOffices = new Set();
  function passesPresets(a) {
    if (a.source !== "nws" && a.source !== "nws-product") return !(presets.has("warnings") && a.kind === "Discussion");
    if (presets.has("warnings") && a.kind !== "Warning" && a.kind !== "Emergency") return false;
    if (presets.has("nomarine") && MARINE.has(a.event)) return false;
    if (presets.has("mine") && myOffices.size && !myOffices.has(a.office)) return false;
    return true;
  }
  // Show or hide one drawn alert. The selected alert always shows, so the Map button and a shared
  // link still find it, until its own legend row is switched off: then the legend wins (unforced
  // holds that alert's id).
  function syncLayer(layer) {
    const a = layer.alert, force = a.id === selected && selected !== unforced;
    const ok = force || passesPresets(a);
    if (layer.subs.length) {
      layer.clearLayers();
      if (ok) layer.subs.forEach((l) => { if (force || !hiddenKeys.has(l.feature.properties.key)) layer.addLayer(l); });
      if (layer.getLayers().length) polyGroup.addLayer(layer); else polyGroup.removeLayer(layer);
    } else if (ok && (force || !hiddenKeys.has(alertKey(a)))) {
      polyGroup.addLayer(layer);
    } else {
      polyGroup.removeLayer(layer);
    }
  }
  // Put back on the map only what isn't switched off, in draw order.
  function applyVisibility() {
    polyGroup.clearLayers();
    [...layers.values()].sort((x, y) => drawOrder(x.alert) - drawOrder(y.alert)).forEach(syncLayer);
  }

  // The legend keys a drawn alert belongs to: one per risk area for outlooks.
  const layerKeys = (layer) => layer.subs.length ? layer.subs.map((l) => l.feature.properties.key) : [alertKey(layer.alert)];

  function toggleKey(key) {
    hiddenKeys.has(key) ? hiddenKeys.delete(key) : hiddenKeys.add(key);
    const sel = selected && layers.get(selected);
    if (hiddenKeys.has(key) && sel && layerKeys(sel).includes(key)) unforced = selected;
    saveHidden();
    applyVisibility();
    highlight(selected);
    renderLegend();
  }

  // Hide all switches off every type loaded right now; types that show up later still draw.
  function setAllHidden(hide) {
    hiddenKeys.clear();
    if (hide) {
      for (const layer of layers.values()) layerKeys(layer).forEach((k) => hiddenKeys.add(k));
      unforced = selected;
    }
    saveHidden();
    applyVisibility();
    highlight(selected);
    renderLegend();
  }

  const PIN = `<svg viewBox="0 0 12 16" width="10" height="13" aria-hidden="true"><path d="M6 0a6 6 0 0 0-6 6c0 4.5 6 10 6 10s6-5.5 6-10a6 6 0 0 0-6-6zm0 8.5A2.5 2.5 0 1 1 6 3.5a2.5 2.5 0 0 1 0 5z" fill="currentColor"/></svg>`;

  const SHARE_ICON = `<svg viewBox="0 0 16 16" width="13" height="13" aria-hidden="true"><path d="M8 1.5v8.5M4.75 4.75 8 1.5l3.25 3.25M3 8v5.5h10V8" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/></svg>`;

  function cardHtml(a, cls = "") {
    const tags = (a.tags || []).filter((t) => TAG_LABELS[t]).map((t) => `<span class="badge tag">${TAG_LABELS[t]}</span>`).join("");
    const upd = a.message_type && a.message_type !== "Alert" ? `<span class="badge upd">${esc(a.message_type.toUpperCase())}</span>` : "";
    const push = a.action === "push" ? `<span class="badge push">PUSHED</span>` : "";
    const threat = [a.hail_in ? `${a.hail_in}" hail` : "", a.wind_mph ? `${a.wind_mph} mph` : ""].filter(Boolean).join(" · ");
    const sent = fmtTimes(a.sent, a.event_tz);
    // A quake's expiry only means how long it stays "active" here; it isn't USGS's.
    const exp = isQuake(a) ? "" : fmtTimes(a.expires || a.ends, a.event_tz);
    return `<div class="card${cls}" data-id="${esc(a.id)}" style="--c:${colorFor(a)}">
      <div class="title">${tags}${esc(labelFor(a))} <span class="muted">· ${esc(officeLabel(a.office) || a.sender_name)}</span> ${upd} ${push}<span class="actions"><button class="share" title="Share as image" aria-label="Share as image">${SHARE_ICON}</button>${a.geometry ? `<button class="jump" title="Show on the map">${PIN}Map</button>` : ""}</span></div>
      <div class="meta">${threat ? esc(threat) + " · " : ""}${esc(a.area_desc)}</div>
      <div class="times"><span class="muted">${esc(dayLabel(a.sent))}</span> ${esc(sent)}${exp ? ` <span class="muted">→ until</span> ${esc(exp)}` : ""}</div>
      ${a.reason ? `<div class="reason">${esc(a.reason)}</div>` : ""}
      ${pictures.get(a.id) ? pictureHtml(pictures.get(a.id)) : ""}
      <pre>${bodies.has(a.id) ? esc(bodies.get(a.id)) : "Loading full text…"}</pre>
      <div class="remove">${removeHtml(a.id)}</div>
    </div>`;
  }

  function pictureHtml(url) {
    return `<a class="picture" href="${esc(url)}" target="_blank" rel="noopener"><img src="${esc(url)}" alt="Climate report infographic" loading="lazy"></a>`;
  }

  // ---- "Remove from my alerts": take an opened alert out of the rule that pushed it ----------------
  const THEN_SAID = { skip: "Won't push", quiet: "Pushes quietly", new_only: "Pushes the first issuance only" };
  function removeHtml(id) {
    const note = removeNotes.get(id);
    const opts = removals.get(id) || [];
    const about = abouts.get(id) || {};
    let html = note ? `<div class="remove-note">${esc(note.msg)}${note.undo ? ` <button type="button" class="link" data-undo>Undo</button>` : ""}</div>` : "";
    if (about.muted && !note) html += `<div class="remove-note muted">Muted: ${esc(about.muted)}. <a href="/rules">Manage mutes</a></div>`;
    if (!opts.length) return html;
    const ev = esc(about.event || opts[0].event);
    const office = about.office ? esc(officeLabel(about.office) || about.office) : "";
    const choices = opts.map((o, i) => {
      const rule = `“${esc(o.name)}”`;
      const b = (how, label) => `<button type="button" data-how="${how}" data-i="${i}">${label}</button>`;
      let rows = "";
      if (o.multi && office) rows += b("event_office", `${ev} from ${office}`);
      rows += o.turns_off ? b("event", `${ev} <span class="muted">(all this rule covers, so "Don't push" turns it off)</span>`)
        : b("event", `${ev}${o.multi && office ? " from anywhere" : ""}`);
      if (about.zones) rows += b("event_zones", `${ev} in ${about.zones === 1 ? "this alert's zone" : `this alert's ${about.zones} zones`}`);
      if (about.product_id) rows += b("product", `This exact product (${esc(about.product_id)})`);
      rows += `<span class="remove-phrase"><input type="text" placeholder="${ev} that say…" data-phrase="${i}" autocomplete="off"><button type="button" data-how="phrase" data-i="${i}">Go</button></span>`;
      if (o.office) rows += `<button type="button" data-how="office" data-i="${i}">Take ${esc(officeLabel(o.office) || o.office)} out of the rule entirely</button>`;
      return `<div class="remove-rule"><b>In ${rule}</b>${o.now ? ` <span class="muted">(now: ${THEN_SAID[o.now].toLowerCase()})</span>` : ""}</div>${rows}`;
    }).join("");
    const everywhere = about.emergency ? "" : `<div class="remove-rule"><b>In every rule</b> <span class="muted">(a mute)</span></div>`
      + `<button type="button" data-how="mute_event">Mute ${ev} everywhere</button>`
      + (office ? `<button type="button" data-how="mute_event_office">Mute ${ev} from ${office}</button>` : "")
      + `<span class="remove-phrase"><button type="button" data-how="snooze" data-hours="6">Snooze ${ev} 6 hours</button><button type="button" data-how="snooze" data-hours="24">1 day</button><button type="button" data-how="snooze" data-hours="168">1 week</button></span>`
      + (about.thread ? `<button type="button" data-how="mute_thread">Mute just this storm <span class="muted">(no more updates for it)</span></button>` : "");
    return html + `<button type="button" class="remove-open">${note && note.undo ? "Change something else" : "Remove from my alerts"}</button>
      <div class="remove-choices" hidden>
        <label class="remove-then">Instead of a normal push: <select><option value="skip">Don't push</option><option value="quiet">Push quietly</option><option value="new_only">First issuance only</option></select></label>
        ${choices}${everywhere}<span><button type="button" class="link" data-cancel>Cancel</button> · <a href="/rules">Edit rules</a></span></div>`;
  }
  function drawRemove(id) {
    document.querySelectorAll(`[data-id="${CSS.escape(id)}"] .remove`).forEach((el) => { el.innerHTML = removeHtml(id); });
  }
  async function refreshRemove(id) {
    try {
      const r = await getJSON("/api/alert?id=" + encodeURIComponent(id));
      if (r.ok) { const j = await r.json(); removals.set(id, j.remove || []); abouts.set(id, j.about || {}); }
    } catch { /* keep what's there */ }
    drawRemove(id);
  }
  async function onRemoveClick(e, id) {
    const box = e.target.closest(".remove");
    if (e.target.closest(".remove-open")) { box.querySelector(".remove-choices").hidden = false; e.target.hidden = true; return; }
    if (e.target.closest("[data-cancel]")) { drawRemove(id); return; }
    const undo = e.target.closest("[data-undo]");
    const pick = e.target.closest("button[data-how]");
    if (!undo && !pick) return;
    const put = async (url, body) => {
      const r = await getJSON(url, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
      if (!r.ok) throw new Error((await r.json().catch(() => ({}))).error || "Could not undo.");
    };
    // Read the choices before the buttons are switched off.
    const how = pick && pick.dataset.how;
    const then = pick ? box.querySelector(".remove-then select").value : "skip";
    const text = how === "phrase" ? box.querySelector(`[data-phrase="${pick.dataset.i}"]`).value.trim() : "";
    if (how === "phrase" && text.length < 3) { toast("Type a phrase from the alert first."); return; }
    box.querySelectorAll("button, select, input").forEach((b) => { b.disabled = true; });
    try {
      if (undo) {
        const u = removeNotes.get(id).undo;
        if (u.rules) await put("/api/rules", { rules: u.rules });
        if (u.mutes) await put("/api/settings", { mutes: u.mutes });
        removeNotes.set(id, { msg: "Put back the way it was." });
      } else {
        const o = pick.dataset.i !== undefined ? removals.get(id)[+pick.dataset.i] : {};
        const r = await getJSON("/api/alert/remove", { method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ id, index: o.index, name: o.name, how, then, text, hours: +pick.dataset.hours || undefined }) });
        const j = await r.json().catch(() => ({}));
        if (!r.ok) throw new Error(j.error || "Could not change the rule.");
        const rule = `“${j.rule}”`;
        let msg = j.change === "turned_off" ? `Turned off ${rule}.`
          : j.change === "office_removed" ? `${j.office} is out of ${rule}.`
          : j.change === "exception" ? `${THEN_SAID[j.then]} from ${rule}: ${j.what}.`
          : j.change === "muted" ? `Muted ${j.what}${j.until ? " until " + new Date(j.until).toLocaleString([], { weekday: "short", hour: "numeric", minute: "2-digit" }) : ""}.`
          : `${j.event} won't push from ${rule} any more.`;
        if ((j.still || []).length && (j.change !== "exception" || j.then === "skip")) msg += ` Still pushed by ${j.still.map((n) => `“${n}”`).join(", ")}.`;
        removeNotes.set(id, { msg, undo: j.undo_mutes ? { mutes: j.undo_mutes } : { rules: j.undo } });
      }
      removals.clear();  // the rules changed, so every alert's list is stale
      await refreshRemove(id);
    } catch (err) {
      if (err.message === "login") return;
      toast(err.message);
      drawRemove(id);
    }
  }

  function renderList() {
    // Keep the selected card on the page even if it sits past the first page.
    const at = selected ? alerts.findIndex((a) => a.id === selected) : -1;
    if (at >= shown) shown = Math.ceil((at + 1) / LIST_PAGE) * LIST_PAGE;
    const left = alerts.length - shown;
    // A refresh mustn't move what you're reading: note the card at the top of the list's window and
    // put it back in the same place afterwards, however many new alerts landed above it.
    const sc = $("feed"), list = $("list");
    let anchor = null;
    if (sc.scrollTop > 0 && $("sheet").hidden) {
      const top = sc.getBoundingClientRect().top + $("feed-head").offsetHeight;
      for (const el of list.children) {
        const r = el.getBoundingClientRect();
        if (r.bottom > top && el.dataset.id) { anchor = { id: el.dataset.id, y: r.top }; break; }
      }
    }
    for (const id of openIds) if (!alerts.some((a) => a.id === id)) openIds.delete(id);
    const cls = (a) => (a.id === selected ? " sel" : "") + (openIds.has(a.id) && !mobile.matches ? " open" : "");
    list.innerHTML = alerts.slice(0, shown).map((a) => cardHtml(a, cls(a))).join("")
      + (left > 0 ? `<button class="more" id="more">Show ${Math.min(left, LIST_PAGE)} more <span class="muted">(${left.toLocaleString()} left)</span></button>` : "")
      + (total > alerts.length ? `<div class="empty small">Showing the newest ${alerts.length.toLocaleString()}. Narrow the filters or time range to see older ones.</div>` : "");
    if (anchor) {
      const el = list.querySelector(`.card[data-id="${CSS.escape(anchor.id)}"]`);
      if (el) sc.scrollTop += el.getBoundingClientRect().top - anchor.y;
    }
    if (!mobile.matches) openIds.forEach((id) => fillBody(id));
  }

  // Full text isn't in the list payload; fetch it once per alert when it's opened.
  async function fillBody(id) {
    if (!bodies.has(id)) {
      try {
        const r = await getJSON("/api/alert?id=" + encodeURIComponent(id));
        if (!r.ok) throw new Error("load");
        const j = await r.json();
        const a = j.alert;
        if (j.image) pictures.set(id, j.image);
        if (j.share) shares.set(id, j.share);
        removals.set(id, j.remove || []);
        abouts.set(id, j.about || {});
        bodies.set(id, [a.nws_headline, a.description, a.instruction].filter(Boolean).join("\n\n") || a.headline || "");
        if (id === selected) warmShare(id);
      } catch (e) {
        if (e.message === "login") return;
        document.querySelectorAll(`[data-id="${CSS.escape(id)}"] pre`).forEach((el) => { el.textContent = "Could not load the full text."; });
        return;
      }
    }
    if (!removals.has(id)) { refreshRemove(id); } else { drawRemove(id); }
    drawProse(id);
    document.querySelectorAll(`[data-id="${CSS.escape(id)}"] pre`).forEach((el) => {
      el.textContent = bodies.get(id);
      if (pictures.get(id) && !el.parentNode.querySelector(".picture")) el.insertAdjacentHTML("beforebegin", pictureHtml(pictures.get(id)));
    });
  }

  // ---- a tap where shapes overlap: pick from everything that's there -----------------------
  function inRing(pt, ring) {
    let inside = false;
    for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
      const [xi, yi] = ring[i], [xj, yj] = ring[j];
      if ((yi > pt[1]) !== (yj > pt[1]) && pt[0] < (xj - xi) * (pt[1] - yi) / (yj - yi) + xi) inside = !inside;
    }
    return inside;
  }
  function geomHas(g, latlng) {
    if (!g) return false;
    if (g.type === "GeometryCollection") return (g.geometries || []).some((x) => geomHas(x, latlng));
    const inPoly = (poly) => {
      if (!poly.length) return false;
      // Shapes are stored unwrapped (see unwrapLngs), so try the tap on each copy of the world.
      return [0, -360, 360].some((d) => { const pt = [latlng.lng + d, latlng.lat]; return inRing(pt, poly[0]) && !poly.slice(1).some((h) => inRing(pt, h)); });
    };
    if (g.type === "Polygon") return inPoly(g.coordinates);
    if (g.type === "MultiPolygon") return g.coordinates.some(inPoly);
    if (g.type === "Point") {
      const p = map.latLngToContainerPoint([g.coordinates[1], g.coordinates[0]]);
      return p.distanceTo(map.latLngToContainerPoint(latlng)) <= 16;
    }
    return false;
  }
  // Everything drawn under a tap, most serious first. Only what's showing counts.
  function alertsAt(latlng) {
    const hits = [];
    polyGroup.eachLayer((layer) => {
      if (!layer.alert || !layer.bounds.isValid() || !layer.bounds.pad(0.05).contains(latlng)) return;
      const a = layer.alert;
      const g = layer.subs.length
        ? { type: "GeometryCollection", geometries: layer.getLayers().map((l) => l.feature.geometry) } : a.geometry;
      if (geomHas(g, latlng)) hits.push(a);
    });
    return hits.sort((x, y) => drawOrder(y) - drawOrder(x) || (Date.parse(y.sent) || 0) - (Date.parse(x.sent) || 0));
  }
  function tapAt(latlng, top) {
    const hits = alertsAt(latlng);
    if (!hits.includes(top)) hits.unshift(top);  // a line or a dot the point test can't judge
    if (hits.length < 2) { mapTap(top); return; }
    const rows = hits.map((a) => `<button type="button" class="pick-row" data-id="${esc(a.id)}" style="--c:${colorFor(a)}">`
      + `<b>${esc(labelFor(a))}</b><span class="muted">${esc(a.office || a.sender_name || "")}</span></button>`).join("");
    const el = document.createElement("div");
    el.className = "pick";
    el.innerHTML = `<div class="muted small">${hits.length} alerts here</div>${rows}`;
    const popup = L.popup({ className: "pick-popup", maxWidth: 280, closeButton: false, autoPanPadding: [12, 12] })
      .setLatLng(latlng).setContent(el).openOn(map);
    el.addEventListener("click", (e) => {
      const row = e.target.closest(".pick-row");
      const a = row && alerts.find((x) => x.id === row.dataset.id);
      if (!a) return;
      map.closePopup(popup);
      mapTap(a);
    });
  }

  // Phone: NWS text is wrapped for a 69-column teletype, which on a narrow screen breaks every
  // line twice. The opened alert shows it as paragraphs instead (the same cleaned-up text a share
  // picture uses), with the original a tap away.
  function drawProse(id) {
    const card = document.querySelector(`#sheet-body .card[data-id="${CSS.escape(id)}"]`);
    const blocks = (shares.get(id) || {}).blocks || [];
    if (!card || !blocks.length || card.querySelector(".prose")) return;
    const html = blocks.map((b) => {
      if (b.pre) return `<pre class="table">${esc(b.text)}</pre>`;
      if (b.head) return `<h4>${esc(b.text)}</h4>`;
      const m = /^([A-Z][A-Za-z/ ]{1,40}): (.*)$/s.exec(b.text);
      return m ? `<p><b>${esc(m[1])}:</b> ${esc(m[2])}</p>` : `<p>${esc(b.text)}</p>`;
    }).join("");
    card.querySelector("pre:not(.table)").insertAdjacentHTML("beforebegin",
      `<div class="prose">${html}<button type="button" class="link" data-raw>Show the original text</button></div>`);
    card.classList.add("has-prose");
  }

  // On a phone the list sits under the map, so a tap shows the alert in a sheet over the page
  // instead of scrolling away. On a wide screen the list is beside the map, so it scrolls there.
  function mapTap(a) {
    if (!mobile.matches) { select(a.id, false); return; }
    openSheet(a, "");
  }

  function showDeepLink() {
    const id = deepLink;
    deepLink = null;
    const a = alerts.find((x) => x.id === id);
    if (!a) { toast("That alert is no longer on file."); return; }
    if (mobile.matches) { openSheet(a, "From your notification"); return; }
    openIds.add(id);
    renderList();
    const card = document.querySelector(`#list .card[data-id="${CSS.escape(id)}"]`);
    if (card) card.scrollIntoView({ block: "start" });
  }

  // Phone: an opened alert takes over the sheet, so its text scrolls where the list did and the
  // map stays in view above it. "‹ List" (or a tap on the empty map) puts the list back where it was.
  let returnTo = null;
  function openSheet(a, label, fit) {
    selected = a.id;
    unforced = null;
    const u = new URL(location); u.searchParams.set("alert", a.id); history.replaceState(null, "", u);
    document.querySelectorAll("#list .card").forEach((el) => el.classList.toggle("sel", el.dataset.id === a.id));
    const layer = addLayer(a);
    highlight(a.id);
    if ($("sheet").hidden) returnTo = $("feed").scrollTop;
    $("sheet-label").textContent = label || "";
    $("sheet-body").innerHTML = cardHtml(a, " open");
    $("sheet").hidden = false;
    $("feed").classList.add("detail");
    $("feed").scrollTop = 0;
    if (snap === "peek") setSnap("half");
    if (fit && layer) fitTo(layer.bounds, fit);
    else if (fit && officeBounds(a)) { fitTo(officeBounds(a), fit); map._userMoved = true; }
    warmShare(a.id);
    fillBody(a.id);
  }
  function closeSheet() {
    if ($("sheet").hidden) return;
    $("sheet").hidden = true;
    $("feed").classList.remove("detail");
    $("feed").scrollTop = returnTo || 0;
    returnTo = null;
  }

  // The Map button: zoom to the alert's shape and pick it out.
  function jump(id) {
    const a = alerts.find((x) => x.id === id);
    const layer = a && addLayer(a);
    if (!a || !layer) return;
    map._userMoved = true;  // stay put on the next refresh
    if (mobile.matches) {
      if (snap === "full") setSnap("half");
      openSheet(a, "", 10);
    } else {
      select(id, false, 10);
    }
  }

  // Thicker outline on the selected polygon, drawn above its neighbors.
  let lit = null;
  function highlight(id) {
    if (lit) lit.subs.length ? lit.subs.forEach((l) => l.base && l.setStyle(l.base)) : lit.eachLayer((l) => l.setStyle(l.base));
    // Being selected can be all that keeps a shape on the map (its type is switched off); only the
    // one that was selected and the one that is now need another look, not every shape.
    const was = lit;
    lit = null;
    const layer = id && layers.get(id);
    if (was && was !== layer && layers.get(was.alert.id) === was) syncLayer(was);
    if (!layer) return;
    syncLayer(layer);
    layer.eachLayer((l) => {
      l.base ??= { weight: l.options.weight, fillOpacity: l.options.fillOpacity };
      l.setStyle({ weight: l.base.weight + 1.2 * LINE, fillOpacity: Math.max(l.base.fillOpacity, 0.4) });
    });
    if (polyGroup.hasLayer(layer)) layer.bringToFront();
    lit = layer;
  }

  function swatch(e) {
    if (e.quake) return `<svg viewBox="0 0 28 14" width="28" height="14"><circle cx="14" cy="7" r="5.5" fill="${e.color}" fill-opacity="0.85" stroke="#1a1a1a" stroke-width="1.5"/></svg>`;
    if (e.storm) {
      return `<svg viewBox="0 0 28 14" width="28" height="14"><line x1="7" y1="7" x2="27" y2="7" stroke="${e.color}" stroke-width="2.5"/>`
        + `<circle cx="7" cy="7" r="5" fill="${e.color}" fill-opacity="0.7" stroke="${e.color}" stroke-width="2"/></svg>`;
    }
    const watch = e.kind === "Watch" || e.kind === "Outlook";
    return `<svg viewBox="0 0 28 14" width="28" height="14"><rect x="1.5" y="1.5" width="25" height="11" rx="2" fill="${e.color}" `
      + `fill-opacity="${watch ? 0.15 : 0.35}" stroke="${e.color}" stroke-width="${watch ? 1.2 : 1.8}"/></svg>`;
  }

  // One row per distinct thing drawn inside the current view, most severe first.
  function renderLegend() {
    const el = legendEl;
    const view = map.getBounds();
    const rank = { Emergency: 0, Warning: 1, Advisory: 2, Statement: 2, Watch: 3 };
    const rows = new Map();
    for (const a of alerts) {
      const layer = layers.get(a.id);
      if (!layer || !layer.bounds.isValid() || !view.intersects(layer.bounds)) continue;
      if (!passesPresets(a) && !(a.id === selected && selected !== unforced)) continue;
      if (isOutlook(a)) {
        // One row per risk level drawn, SPC's colors.
        const p = a.params || {};
        (p.risk_labels || []).forEach((r, i) => {
          const name = (p.risk_names || [])[i];
          const key = riskKey(a, r, !!name);
          const color = (p.risk_colors || [])[i] || RISK_COLORS[r] || colorFor(a);
          const label = name ? `${a.event}: ${name}` : `Day ${p.day || ""} outlook: ${RISK_NAMES[r] || r}`;
          if (!rows.has(key)) rows.set(key, { key, kind: "Outlook", color: color === "#000000" ? "#e8e8e8" : color, n: 1, rank: 10 + Object.keys(RISK_COLORS).indexOf(r) * -0.01 + (name ? 0.5 : 0), label, zoned: false });
        });
        continue;
      }
      const storm = a.source === "nhc" ? ((a.params || {}).storm || a.event) : "";
      const emergency = (a.tags || []).includes("emergency");
      const key = alertKey(a);
      const row = rows.get(key);
      if (row) { row.n += 1; if ((a.params || {}).geometry_source === "zones") row.zoned = true; continue; }
      if (isQuake(a)) {
        const [m, color, band] = quakeBand(a);
        rows.set(key, { key, quake: true, kind: a.kind, color, n: 1, zoned: false, label: `Earthquakes ${band}`, rank: 5 - m / 100 });
        continue;
      }
      rows.set(key, {
        key, storm, kind: a.kind, color: colorFor(a), n: 1, zoned: (a.params || {}).geometry_source === "zones",
        label: storm || (emergency && !/emergency/i.test(a.event) ? `${a.event} (emergency)` : a.event),
        rank: emergency ? -1 : (rank[a.kind] ?? 2),
      });
    }
    const now = new Date().toLocaleString("en-US", { month: "short", day: "numeric", hour: "numeric", minute: "2-digit", timeZone: meta.timezone, timeZoneName: "short" });
    const head = `<div class="legend-head"><span>Legend</span><span class="legend-toggle" aria-hidden="true"></span></div>`;
    // Nothing drawn here: say why instead of leaving an empty map with no explanation.
    if (!rows.size) {
      const why = !loadedOnce ? (loadFailed ? "Could not load alerts." : "Loading alerts…")
        : !alerts.length ? "No alerts match the filters."
        : !layers.size ? "None of these alerts have a map shape."
        : "No alerts in this part of the map.";
      mapNote.textContent = why;
      mapNote.hidden = !mobile.matches;
      el.innerHTML = `${head}<div class="legend-body"><div class="legend-empty">${why}</div><div class="legend-note">Stormify · ${esc(now)}</div></div>`;
      return;
    }
    mapNote.hidden = true;
    const items = [...rows.values()].sort((x, y) => (x.storm ? 0 : 1) - (y.storm ? 0 : 1) || x.rank - y.rank || x.label.localeCompare(y.label));
    const hasStorm = items.some((e) => e.storm);
    const hasZoned = items.some((e) => e.zoned);
    const anyOff = items.some((e) => hiddenKeys.has(e.key));
    const anyOn = items.some((e) => !hiddenKeys.has(e.key));
    el.innerHTML = `${head}
      <div class="legend-body">
        <div class="legend-all">
          <button type="button" data-all="show"${anyOff ? "" : " disabled"}>Show all</button>
          <button type="button" data-all="hide"${anyOn ? "" : " disabled"}>Hide all</button>
        </div>
        ${items.map((e) => { const off = hiddenKeys.has(e.key); return `<div class="legend-row${off ? " off" : ""}" data-key="${esc(e.key)}" role="button" tabindex="0" aria-pressed="${!off}" title="${off ? "Show" : "Hide"} on the map">${swatch(e)}<span>${esc(e.label)}${e.n > 1 ? ` <span class="muted">×${e.n}</span>` : ""}</span></div>`; }).join("")}
        ${hasStorm ? `<div class="legend-note">Dot: storm center · line: forecast track</div>` : ""}
        ${hasZoned ? `<div class="legend-note">Dashed: drawn from the alert's zones</div>` : ""}
        <div class="legend-note">Stormify · ${esc(now)}</div>
      </div>`;
  }

  function select(id, toggle = true, maxZoom = 9) {
    const was = selected === id;
    selected = id;
    unforced = null;
    // Clicking a card folds it open or shut; coming from the map always opens it.
    if (toggle && was && openIds.has(id)) openIds.delete(id); else openIds.add(id);
    if (!document.querySelector(`#list .card[data-id="${CSS.escape(id)}"]`)) renderList();
    document.querySelectorAll("#list .card").forEach((el) => {
      const on = el.dataset.id === id;
      el.classList.toggle("sel", on);
      if (!on) return;
      el.classList.toggle("open", openIds.has(id));
      if (openIds.has(id)) { warmShare(id); fillBody(id); }
      if (!toggle) el.scrollIntoView({ block: "nearest", behavior: "smooth" });
    });
    const pick = alerts.find((x) => x.id === id);
    const layer = pick && addLayer(pick);
    highlight(id);
    if (layer) { fitTo(layer.bounds, maxZoom); map._userMoved = true; }
    else if (pick && officeBounds(pick)) { fitTo(officeBounds(pick), maxZoom); map._userMoved = true; }
    const u = new URL(location); u.searchParams.set("alert", id); history.replaceState(null, "", u);
  }

  function toast(msg) {
    const t = document.createElement("div");
    t.className = "toast"; t.textContent = msg;
    document.body.appendChild(t);
    setTimeout(() => t.remove(), 3500);
  }

  // ---- "Share as image": the alert's map on top, its text below and a small Stormify mark, drawn
  // into one picture. A phone gets its share sheet; anything else gets a preview to save or copy.
  const SHARE_W = 1080, SHARE_PAD = 56, SHARE_MAX_H = 9000;
  const SHARE_THEMES = {
    dark: { bg: "#0b0e13", panel: "#151a22", line: "#262d39", text: "#e6e9ef", muted: "#8b94a5" },
    light: { bg: "#ffffff", panel: "#f1f3f6", line: "#dde1e7", text: "#14181f", muted: "#5b6472" },
  };
  const SANS = 'system-ui, -apple-system, "Segoe UI", Roboto, sans-serif';
  const MONO = 'ui-monospace, SFMono-Regular, Menlo, Consolas, monospace';
  const BOLT = new Path2D("M37 6 14 36h15l-4 22 25-32H35z");

  function shareTheme() {
    const t = meta.share_theme;
    if (t === "light" || t === "dark") return t;
    return window.matchMedia("(prefers-color-scheme: light)").matches ? "light" : "dark";
  }

  function loadImage(url) {
    return new Promise((resolve) => {
      const img = new Image();
      img.onload = () => resolve(img);
      img.onerror = () => resolve(null);
      img.src = url;
    });
  }

  // Words that fit in `width`, line by line; the first line can start `indent` in (after a bold label).
  function wrapWords(ctx, text, width, indent = 0) {
    const lines = [];
    let cur = "", room = width - indent;
    for (let word of text.split(/\s+/).filter(Boolean)) {
      // A word too long for a whole line (a URL) is broken wherever it has to be.
      while (ctx.measureText(word).width > width) {
        let n = word.length;
        while (n > 1 && ctx.measureText((cur ? cur + " " : "") + word.slice(0, n)).width > room) n--;
        if (n <= 1 && cur) { lines.push(cur); cur = ""; room = width; continue; }
        lines.push((cur ? cur + " " : "") + word.slice(0, n));
        cur = ""; room = width; word = word.slice(n);
      }
      const trial = cur ? cur + " " + word : word;
      if (ctx.measureText(trial).width <= room || !cur) cur = trial;
      else { lines.push(cur); cur = word; room = width; }
    }
    if (cur) lines.push(cur);
    return lines;
  }

  function roundRect(ctx, x, y, w, h, r) {
    ctx.beginPath();
    ctx.moveTo(x + r, y); ctx.arcTo(x + w, y, x + w, y + h, r); ctx.arcTo(x + w, y + h, x, y + h, r);
    ctx.arcTo(x, y + h, x, y, r); ctx.arcTo(x, y, x + w, y, r); ctx.closePath();
  }

  // The picture for the top of a share image. Our own maps also carry the weather layer showing on
  // the dashboard's map right now (precip type wins when both are on, since it's drawn over the
  // radar), at the same opacity.
  function shareImageUrl(info, themeName) {
    if (!info.image || !info.themed) return info.image;
    const layer = map.hasLayer(ptype) ? "ptype" : map.hasLayer(radar) ? "radar" : "";
    const wx = layer ? `&layer=${layer}&opacity=${radar.options.opacity}` : "";
    return `${info.image}&theme=${themeName}${wx}`;
  }
  // Drawing the map is the slow part of sharing, so it's asked for as soon as an alert is opened
  // and held for a couple of minutes; by the time Share is tapped it's usually here already.
  const shareImages = new Map();  // url -> { at, img: Promise<Image|null> }
  function shareImage(url) {
    const hit = shareImages.get(url);
    if (hit && Date.now() - hit.at < 120000) return hit.img;
    const img = loadImage(url);
    shareImages.set(url, { at: Date.now(), img });
    img.then((i) => { if (!i && shareImages.get(url)?.img === img) shareImages.delete(url); });
    for (const [u, v] of shareImages) if (Date.now() - v.at >= 120000) shareImages.delete(u);
    return img;
  }
  function warmShare(id) {
    const info = shares.get(id);
    const url = info && shareImageUrl(info, shareTheme());
    if (url) shareImage(url);
  }

  // Laid out twice: once on a sliver of canvas to learn how tall the picture is, then for real on
  // one exactly that size. (It used to be drawn on a 9,000 px tall canvas and cut down, which is a
  // lot of memory to ask of a phone.)
  async function buildShare(a, info, themeName) {
    const th = SHARE_THEMES[themeName];
    const url = shareImageUrl(info, themeName);
    const img = url && await shareImage(url);
    const probe = document.createElement("canvas");
    probe.width = SHARE_W; probe.height = 1;
    const height = drawShare(probe, a, info, th, img);
    const out = document.createElement("canvas");
    out.width = SHARE_W; out.height = Math.min(height, SHARE_MAX_H);
    drawShare(out, a, info, th, img);
    return new Promise((resolve, reject) => out.toBlob((b) => (b ? resolve(b) : reject(new Error("Could not draw the picture."))), "image/png"));
  }

  // Draws the share picture onto `canvas` (clipped to its size) and returns the height it needs.
  function drawShare(canvas, a, info, th, img) {
    const W = SHARE_W, P = SHARE_PAD, inner = W - 2 * P;
    const ctx = canvas.getContext("2d");
    ctx.fillStyle = th.bg; ctx.fillRect(0, 0, W, canvas.height);
    ctx.textBaseline = "alphabetic";
    let y = 0;

    // Picture on top, full width, with the alert's color as a band under it.
    if (img && img.naturalWidth) {
      const h = Math.round(W * img.naturalHeight / img.naturalWidth);
      ctx.drawImage(img, 0, 0, W, h);
      y = h;
    }
    ctx.fillStyle = colorFor(a); ctx.fillRect(0, y, W, 10);
    y += 10 + 74;

    // Tags (PDS, EMERGENCY, ...) and UPDATE/CANCEL as pills over the title.
    const pills = (a.tags || []).filter((t) => TAG_LABELS[t]).map((t) => [TAG_LABELS[t], "#ff2e63", "#ffffff"]);
    if (a.message_type && a.message_type !== "Alert") pills.push([a.message_type.toUpperCase(), null, "#5eb3ff"]);
    if (pills.length) {
      ctx.font = `700 22px ${SANS}`;
      let x = P;
      for (const [label, fill, color] of pills) {
        const w = ctx.measureText(label).width + 24;
        if (x + w > W - P) break;
        roundRect(ctx, x, y - 26, w, 36, 6);
        if (fill) { ctx.fillStyle = fill; ctx.fill(); } else { ctx.strokeStyle = color; ctx.lineWidth = 2; ctx.stroke(); }
        ctx.fillStyle = color; ctx.fillText(label, x + 12, y);
        x += w + 10;
      }
      y += 58;
    }

    const lines = (text, font, color, lh, max = 99, indent = 0) => {
      ctx.font = font;
      let rows = wrapWords(ctx, text, inner, indent);
      if (rows.length > max) { rows = rows.slice(0, max); rows[max - 1] = rows[max - 1].replace(/[\s,.;]*\S*$/, "") + "…"; }
      ctx.fillStyle = color;
      rows.forEach((r, i) => { ctx.fillText(r, P + (i ? 0 : indent), y); y += lh; });
      return rows.length;
    };

    lines(labelFor(a), `800 50px ${SANS}`, th.text, 62, 4);
    y += 2;
    const from = officeLabel(a.office) || a.sender_name;
    if (from) lines(from, `500 30px ${SANS}`, th.muted, 42, 2);
    const threat = [a.hail_in ? `${a.hail_in}" hail` : "", a.wind_mph ? `${a.wind_mph} mph wind` : ""].filter(Boolean).join(" · ");
    if (threat) lines(threat, `700 32px ${SANS}`, th.text, 44, 2);
    if (a.area_desc) lines(a.area_desc, `400 30px ${SANS}`, th.muted, 42, 4);
    const sent = fmtTimes(a.sent, a.event_tz);
    const exp = isQuake(a) ? "" : fmtTimes(a.expires || a.ends, a.event_tz);
    if (sent) lines(`${dayLabel(a.sent)} · ${sent}${exp ? `  →  until ${exp}` : ""}`, `500 28px ${SANS}`, th.text, 40, 3);

    // The text: paragraphs in the body font, a leading "What:" in bold, tables in a fixed-width box.
    const blocks = info.blocks || [];
    const stopAt = SHARE_MAX_H - 260;
    let cut = false;
    if (blocks.length) {
      y += 18;
      ctx.fillStyle = th.line; ctx.fillRect(P, y, inner, 2);
      y += 58;
    }
    for (const b of blocks) {
      if (y > stopAt) { cut = true; break; }
      if (b.pre) {
        ctx.font = `400 22px ${MONO}`;
        const cw = ctx.measureText("M").width, cols = Math.max(20, Math.floor((inner - 40) / cw));
        const rows = b.text.split("\n").flatMap((r) => { const out = []; for (let i = 0; i < Math.max(1, r.length); i += cols) out.push(r.slice(i, i + cols)); return out; });
        const fit = Math.min(rows.length, Math.max(1, Math.floor((stopAt - y) / 32)));
        roundRect(ctx, P, y - 30, inner, fit * 32 + 30, 10);
        ctx.fillStyle = th.panel; ctx.fill();
        ctx.fillStyle = th.text;
        rows.slice(0, fit).forEach((r, i) => ctx.fillText(r, P + 20, y + 4 + i * 32));
        y += fit * 32 + 46;
        if (fit < rows.length) { cut = true; break; }
        continue;
      }
      if (b.head) { lines(b.text, `700 32px ${SANS}`, th.text, 44); y += 16; continue; }
      const m = /^([A-Z][A-Za-z/ ]{1,40}): (.*)$/s.exec(b.text);
      let indent = 0, rest = b.text;
      if (m) {
        ctx.font = `700 31px ${SANS}`;
        ctx.fillStyle = th.text;
        ctx.fillText(m[1] + ":", P, y);
        indent = ctx.measureText(m[1] + ": ").width;
        rest = m[2];
      }
      lines(rest, `400 31px ${SANS}`, th.text, 45, Math.max(1, Math.floor((stopAt - y) / 45) + 1), indent);
      if (y > stopAt) { cut = true; break; }
      y += 20;
    }
    if (cut) { lines("Text continues in Stormify.", `italic 400 28px ${SANS}`, th.muted, 40); y += 10; }

    // Footer: the Stormify mark, small, so the picture is recognizable later.
    y += 24;
    ctx.fillStyle = th.line; ctx.fillRect(P, y, inner, 2);
    y += 30;
    const s = 44;
    ctx.save();
    ctx.translate(P, y);
    ctx.scale(s / 64, s / 64);
    roundRect(ctx, 0, 0, 64, 64, 14); ctx.fillStyle = "#0b0e13"; ctx.fill();
    roundRect(ctx, 1.5, 1.5, 61, 61, 12.5); ctx.strokeStyle = "rgba(94,179,255,.55)"; ctx.lineWidth = 3; ctx.stroke();
    ctx.fillStyle = "#ffd23f"; ctx.fill(BOLT);
    ctx.restore();
    ctx.font = `800 30px ${SANS}`; ctx.fillStyle = th.text;
    ctx.fillText("Stormify", P + s + 14, y + 32);
    y += s + 34;
    return y;
  }

  function shareFileName(a) {
    const slug = labelFor(a).toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "").slice(0, 50);
    return `stormify-${slug || "alert"}.png`;
  }

  let previewUrl = null;
  function closePreview() {
    $("share-preview").hidden = true;
    $("sp-img").removeAttribute("src");
    if (previewUrl) { URL.revokeObjectURL(previewUrl); previewUrl = null; }
  }
  function showPreview(file) {
    if (previewUrl) URL.revokeObjectURL(previewUrl);
    previewUrl = URL.createObjectURL(file);
    $("sp-img").src = previewUrl;
    const canShare = !!(navigator.canShare && navigator.canShare({ files: [file] }));
    $("sp-share").hidden = !canShare;
    $("sp-copy").hidden = !(navigator.clipboard && window.ClipboardItem);
    const dl = $("sp-download");
    dl.href = previewUrl; dl.download = file.name;
    $("sp-share").onclick = async () => {
      try { await navigator.share({ files: [file] }); closePreview(); } catch (e) { if (e.name !== "AbortError") toast("Couldn't open the share menu. Use Download instead."); }
    };
    $("sp-copy").onclick = async () => {
      try { await navigator.clipboard.write([new ClipboardItem({ "image/png": file })]); toast("Picture copied."); } catch { toast("Couldn't copy the picture here. Use Download instead."); }
    };
    $("share-preview").hidden = false;
    $("sp-close").focus();
  }

  async function shareAlert(id, btn) {
    const a = alerts.find((x) => x.id === id);
    if (!a || (btn && btn.disabled)) return;
    if (btn) { btn.disabled = true; btn.classList.add("working"); }
    try {
      if (!shares.has(id)) await fillBody(id);
      const info = shares.get(id);
      if (!info) throw new Error("Could not load this alert.");
      const blob = await buildShare(a, info, shareTheme());
      const file = new File([blob], shareFileName(a), { type: "image/png" });
      // Straight to the share sheet where there is one. If the picture took long enough that the
      // browser no longer counts this as a tap, the preview's own Share button does it.
      if (mobile.matches && navigator.canShare && navigator.canShare({ files: [file] })) {
        try { await navigator.share({ files: [file] }); return; } catch (e) { if (e.name === "AbortError") return; }
      }
      showPreview(file);
    } catch (e) {
      if (e.message !== "login") toast(e.message || "Could not make the picture.");
    } finally {
      if (btn) { btn.disabled = false; btn.classList.remove("working"); }
    }
  }
  $("sp-close").addEventListener("click", closePreview);
  $("share-preview").addEventListener("click", (e) => { if (e.target === $("share-preview")) closePreview(); });

  // ---- dashboard settings: just the share picture's theme for now -------------------------------
  const homeNote = () => {
    $("s-home-note").textContent = meta.home_view
      ? "Saved. The map opens here, and the Home button on the map comes back to it."
      : "Where the map opens and the Home button goes. None saved yet, so it's the lower 48.";
    $("s-home-clear").disabled = !meta.home_view;
  };
  async function saveHome(view) {
    try {
      const r = await getJSON("/api/settings", { method: "PUT", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ home_view: view }) });
      if (!r.ok) throw new Error((await r.json().catch(() => ({}))).error || "Could not save.");
      meta.home_view = view;
      homeNote();
      toast(view ? "Home view saved." : "Home view cleared.");
    } catch (err) { if (err.message !== "login") toast(err.message); }
  }
  $("s-home-here").addEventListener("click", () => saveHome(viewNow()));
  $("s-home-clear").addEventListener("click", () => saveHome(null));
  $("s-home-gps").addEventListener("click", () => {
    if (!navigator.geolocation) { toast("This browser can't share a location."); return; }
    navigator.geolocation.getCurrentPosition(async (pos) => {
      await saveHome([+pos.coords.latitude.toFixed(3), +pos.coords.longitude.toFixed(3), 8]);
      map._userMoved = true;
      goHome();
    }, () => toast("Couldn't get your location."), { timeout: 10000, maximumAge: 600000 });
  });
  $("settings-btn").addEventListener("click", () => {
    homeNote();
    $("s-share-theme").value = meta.share_theme || "auto";
    $("settings").hidden = false;
    $("s-share-theme").focus();
  });
  $("s-done").addEventListener("click", () => { $("settings").hidden = true; });
  $("settings").addEventListener("click", (e) => { if (e.target === $("settings")) $("settings").hidden = true; });
  $("s-share-theme").addEventListener("change", async (e) => {
    const value = e.target.value;
    try {
      const r = await getJSON("/api/settings", { method: "PUT", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ share_theme: value }) });
      if (!r.ok) throw new Error((await r.json().catch(() => ({}))).error || "Could not save.");
      meta.share_theme = value;
      toast("Saved.");
    } catch (err) {
      if (err.message !== "login") toast(err.message);
      e.target.value = meta.share_theme || "auto";
    }
  });

  // ---- wiring ---------------------------------------------------------------
  $("f-kinds").innerHTML = KINDS.map((k) => `<button class="chip" data-kind="${k}">${k}</button>`).join("");
  $("f-kinds").addEventListener("click", (e) => {
    const k = e.target.dataset.kind; if (!k) return;
    activeKinds.has(k) ? activeKinds.delete(k) : activeKinds.add(k);
    e.target.classList.toggle("on");
    load(true);
  });
  let debounce;
  const reload = () => load(true);
  // "Active only" starts on (less to load on the server) and then remembers your last choice. An alert
  // opened from a notification still shows when it has expired: the server adds the ?alert= one.
  try { $("f-active").checked = localStorage.getItem("activeOnly") !== "0"; } catch { $("f-active").checked = true; }
  $("f-active").addEventListener("change", () => {
    try { localStorage.setItem("activeOnly", $("f-active").checked ? "1" : "0"); } catch { /* ignore */ }
  });
  ["f-hours", "f-action", "f-active"].forEach((id) => $(id).addEventListener("change", reload));
  const later = () => { clearTimeout(debounce); debounce = setTimeout(reload, 350); };
  $("f-q").addEventListener("input", later);
  // Ticking a few boxes in a row reloads once, after the last one.
  ["f-office", "f-event"].forEach((id) => $(id).addEventListener("ms-change", later));

  // ---- filter bar: collapses to one line, which matters on a phone ----------------
  // Starts collapsed on a phone and open on a wide screen; after that it remembers your choice.
  function summarize() {
    const parts = [$("f-hours").selectedOptions[0].text];
    if ($("f-action").value) parts.push($("f-action").selectedOptions[0].text);
    if (activeKinds.size) parts.push([...activeKinds].join(", "));
    for (const pick of [officePick, eventPick]) if (pick.get().length) parts.push(pick.get().join(", "));
    if ($("f-q").value.trim()) parts.push(`"${$("f-q").value.trim()}"`);
    if ($("f-active").checked) parts.push("active only");
    $("f-summary").textContent = parts.join(" · ");
  }
  function setFilters(open, remember) {
    $("filters").classList.toggle("collapsed", !open);
    $("f-toggle").setAttribute("aria-expanded", String(open));
    if (remember) { try { localStorage.setItem("filtersOpen", open ? "1" : "0"); } catch { /* ignore */ } }
    map.invalidateSize();  // on a wide screen the map just changed height
  }
  let filtersOpen = !mobile.matches;
  try { const v = localStorage.getItem("filtersOpen"); if (v) filtersOpen = v === "1"; } catch { /* ignore */ }
  setFilters(filtersOpen, false);
  $("f-toggle").addEventListener("click", () => setFilters($("filters").classList.contains("collapsed"), true));
  $("filters-body").addEventListener("change", summarize);
  $("filters-body").addEventListener("input", summarize);
  $("f-kinds").addEventListener("click", summarize);
  $("filters-body").addEventListener("ms-change", summarize);
  summarize();
  $("list").addEventListener("click", (e) => {
    if (e.target.closest("#more")) { shown += LIST_PAGE; renderList(); return; }
    const card = e.target.closest(".card");
    if (card && e.target.closest(".remove")) { onRemoveClick(e, card.dataset.id); return; }
    if (card && e.target.closest(".jump")) { jump(card.dataset.id); return; }
    if (card && e.target.closest(".share")) { shareAlert(card.dataset.id, e.target.closest(".share")); return; }
    if (!card || window.getSelection().toString()) return;
    // Phone: the alert opens in the sheet, with its shape in view above it.
    if (mobile.matches) { const a = alerts.find((x) => x.id === card.dataset.id); if (a) openSheet(a, "", 9); return; }
    select(card.dataset.id);
  });
  map.on("moveend", renderLegend);
  map.on("click", closeSheet);
  $("sheet-close").addEventListener("click", closeSheet);
  dragSheet($("feed-head"));
  dragSheet($("sheet-head"));
  setSnap("half");
  window.addEventListener("resize", () => setSnap(snap));

  // The Layers panel lives inside the map so it sits over it (a sheet over the page on a phone).
  const placePanel = () => (mobile.matches ? document.body : map.getContainer()).appendChild($("layers"));
  placePanel();
  L.DomEvent.disableClickPropagation($("layers"));
  L.DomEvent.disableScrollPropagation($("layers"));
  drawPresetChips();
  $("home-btn").addEventListener("click", () => { map._userMoved = true; goHome(); });

  // Phone: the top bar's buttons fold into a menu.
  const setMenu = (on) => { $("menu").classList.toggle("open", on); $("menu-btn").setAttribute("aria-expanded", String(on)); };
  $("menu-btn").addEventListener("click", (e) => { e.stopPropagation(); setMenu(!$("menu").classList.contains("open")); });
  document.addEventListener("click", () => setMenu(false));
  $("sheet-body").addEventListener("click", (e) => {
    const card = e.target.closest(".card");
    if (card && e.target.closest(".remove")) { onRemoveClick(e, card.dataset.id); return; }
    if (card && e.target.closest(".share")) { shareAlert(card.dataset.id, e.target.closest(".share")); return; }
    if (card && e.target.closest("[data-raw]")) { card.classList.toggle("raw"); e.target.textContent = card.classList.contains("raw") ? "Show it as paragraphs" : "Show the original text"; return; }
    if (card && e.target.closest(".jump")) jump(card.dataset.id);
  });
  document.addEventListener("keydown", (e) => {
    if (e.key !== "Escape") return;
    if (!$("share-preview").hidden) { closePreview(); return; }
    if (!$("settings").hidden) { $("settings").hidden = true; return; }
    if (!$("layers").hidden) { setLayersOpen(false); return; }
    closeSheet();
  });
  mobile.addEventListener("change", () => { closeSheet(); placePanel(); placeLegend(); fitLegend(); setSnap("half"); map.invalidateSize(); renderList(); renderLegend(); });
  // Stop auto-fitting once you've panned or zoomed the map yourself.
  ["mousedown", "wheel", "touchstart"].forEach((ev) => $("map").addEventListener(ev, () => { map._userMoved = true; }, { passive: true }));
  $("test-btn").addEventListener("click", async () => {
    const r = await getJSON("/api/test-notification", { method: "POST" });
    const j = await r.json();
    toast(r.ok ? "Test notification sent." : (j.error || "Test failed."));
  });

  if ("serviceWorker" in navigator) navigator.serviceWorker.register("/sw.js").catch(() => { /* installing is optional */ });
  renderLegend();  // "Loading alerts…" until the first answer
  // Meta and alerts load side by side; alerts wait for meta only before drawing (it sets the time zone).
  const metaReady = loadMeta();
  load();
  loadHealth();
  // No point polling the server from a tab nobody's looking at; catch up as soon as it's visible again.
  setInterval(() => { if (!document.hidden) load(); }, 60000);
  setInterval(() => { if (!document.hidden) loadHealth(); }, 30000);
  metaReady.then(() => setReports(reportsOn));
  setInterval(() => { if (!document.hidden) loadReports(); }, 300000);
  $("f-hours").addEventListener("change", loadReports);
  document.addEventListener("visibilitychange", () => { if (!document.hidden) { load(); loadHealth(); refreshRadar(); } });
})();
