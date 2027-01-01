# Stormify

Weather alerts, filtered your way. Stormify watches the National Weather Service alert feed and several other public feeds, runs every alert through rules you write, and sends the ones you care about to your phone. Everything else lands in a searchable dashboard with a map, so nothing is lost.

I built it with [Claude Code](https://claude.com/claude-code).

![The Stormify dashboard: a map with warning polygons beside a list of alerts](docs/screenshot.png)

*The dashboard running `stormify demo`. Every alert shown is made up. Map © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright).*

## What it does

- **Sources:** NWS alerts for the whole country, National Hurricane Center advisories, Storm Prediction Center outlooks and discussions, space weather, USGS earthquakes, and NWS text products.
- **Rules:** match by alert type, place, severity, hail size, wind speed or text. Exceptions, mutes and snoozes trim a rule without splitting it. The [rules reference](docs/rules.md) has the details.
- **Smart updates:** updates to one storm are grouped, so a rule can push only the first alert, only significant changes, or every update. A cap per poll stops a big outbreak from flooding your phone.
- **Dashboard:** alert map with radar and storm reports, filters, full-text search, a rule editor with a preview against recent alerts, and a phone layout that installs as an app.
- **Notifications:** sent through [ntfy](https://ntfy.sh), with a small map of the alert attached once `public_url` is set (see [Run it on live alerts](#run-it-on-live-alerts)).

## Try it with sample data

You need Python 3.11 or newer. From this folder:

```bash
python3 -m venv .venv
. .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -e '.[images]'
stormify demo
```

Open http://127.0.0.1:8080 and sign in as `demo` with password `demo`. The pushes it would have sent are printed in the terminal. The browser needs internet access for Leaflet and the map tiles. Radar, if you leave it on, is real and won't match the made-up alerts.

If port 8080 is taken, use `stormify demo --port 8090`.

## Run it on live alerts

```bash
cp config.example.toml config.toml     # then set user_agent to your own contact address
stormify init --user alex              # asks for a password and adds the example rules
stormify poll                          # leave running; checks the feeds every minute
```

In a second terminal, in the same folder with the virtual environment active:

```bash
stormify web                           # http://127.0.0.1:8080
```

The first poll only fills the dashboard. Pushes start with the second one.

To get them on your phone, install the ntfy app, subscribe to a topic name nobody would guess, and give Stormify the same name:

```bash
stormify ntfy --user alex --server https://ntfy.sh --topic your-long-random-topic
stormify test-push --user alex
```

Notifications arrive as text until you set `public_url` in `config.toml` to an address where your phone can reach `stormify web`. The phone downloads the map picture from there.

Anyone who knows a topic name on the public ntfy server can read it. A self-hosted ntfy server with a login works too: pass its address as `--server` and an access token as `--token`.

## How it fits together

```
feeds  ->  sources/  ->  engine.py  ->  delivery/  ->  phone
                          |     |
                     rules.py  db.py (SQLite)  ->  web/  ->  dashboard
```

| Path | What's in it |
|---|---|
| `stormify/sources/` | One module per feed; each turns its format into the same `Alert` object |
| `stormify/rules.py` | The rule model and matching |
| `stormify/engine.py` | Archives, decides, groups updates, applies the push cap, delivers |
| `stormify/delivery/` | Notification channels (ntfy) |
| `stormify/images.py` | Map pictures for notifications and sharing |
| `stormify/db.py` | SQLite storage and search |
| `stormify/poller.py` | The polling loop and heartbeat |
| `stormify/web/` | The Flask app and the plain JavaScript dashboard |
| `stormify/demo.py`, `stormify/sample/` | The demo and its made-up alerts |

## Tests

```bash
pip install -e '.[dev,images]'
pytest
```

They use saved and made-up data and need no network.

## Data and credits

Weather and earthquake data come from NOAA/NWS and USGS. Maps are © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright), drawn with [Leaflet](https://leafletjs.com). Radar tiles and climate graphics come from the [Iowa Environmental Mesonet](https://mesonet.agron.iastate.edu/). [THIRD_PARTY.md](THIRD_PARTY.md) lists every library and service with its license or terms.

This is a personal project. It isn't affiliated with or endorsed by NOAA, the NWS or USGS. Don't rely on it as your only source of warnings.

## License

Copyright (C) 2026-2027 akaitsukiakari

Stormify is free software under the GNU Affero General Public License, version 3 only ([AGPL-3.0](LICENSE)). It comes with no warranty. If you run a changed version for other people over a network, you have to offer them its source code. Libraries, map tiles and data have their own terms, listed in [THIRD_PARTY.md](THIRD_PARTY.md).
