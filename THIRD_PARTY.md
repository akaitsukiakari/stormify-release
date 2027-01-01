# Third-party libraries, data and services

Stormify itself is licensed under [AGPL-3.0](LICENSE). The items below keep their own licenses. None of this code is copied into the repository. `pip` installs the Python packages, and the browser loads Leaflet from a CDN.

## Libraries

| Library | License | Used for |
|---|---|---|
| Flask, Werkzeug, Jinja2, MarkupSafe, ItsDangerous, Click | BSD-3-Clause | Web app |
| Blinker | MIT | Flask dependency |
| Waitress | ZPL-2.1 | Web server |
| Requests | Apache-2.0 | Fetching feeds |
| urllib3, charset-normalizer | MIT | Requests dependencies |
| idna | BSD-3-Clause | Requests dependency |
| certifi | MPL-2.0 | Requests dependency (used unmodified) |
| Pillow (optional) | MIT-CMU | Drawing map pictures |
| pytest (development only) | MIT | Tests |
| Leaflet 1.9.4 | BSD-2-Clause | Dashboard map |

## Map layers and data

| Source | Terms | What that means here |
|---|---|---|
| OpenStreetMap tiles | Data under [ODbL](https://www.openstreetmap.org/copyright); tiles under the [tile usage policy](https://operations.osmfoundation.org/policies/tiles/) | Credit shown on every map. Light personal use only, with a real contact in `user_agent`; a busy site needs its own tile provider. |
| CARTO dark tiles (optional, off by default) | [Basemap terms](https://carto.com/legal/basemap-terms/): your own free key, credit to OpenStreetMap and CARTO, monthly limits, no server-side caching | Only the browser loads them. Pictures drawn on the server always use OpenStreetMap. |
| Iowa Environmental Mesonet radar tiles and climate graphics | [Public domain](https://mesonet.agron.iastate.edu/disclaimer.php); credit appreciated | Credited on the radar layer. |
| NOAA MRMS precipitation type | NOAA/NWS product, [public domain](https://www.weather.gov/disclaimer) | Credited on the layer. |
| NWS, NHC, SPC and SWPC feeds and graphics | [Public domain](https://www.weather.gov/disclaimer) unless noted; no implied endorsement, and NWS and NOAA logos need permission | No logos are used. |
| USGS earthquake feed | [US public domain](https://www.usgs.gov/information-policies-and-instructions/crediting-usgs); credit requested | Credited in the README. |
| ACIS climate records (`data.rcc-acis.org`) | Public service of NOAA's Regional Climate Centers; no written license found | Used only for the record values on climate cards. |
| ntfy | Apache-2.0 / GPL-2.0 (server and apps) | A separate program; Stormify only sends it HTTP requests. |

## Icons and fonts

The Stormify lightning bolt and the interface icons are drawn for this project as SVG. Emoji are drawn by the viewer's own device. Climate cards use the DejaVu Sans font if the system has it, and otherwise the font that comes with Pillow.
