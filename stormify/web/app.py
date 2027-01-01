"""Dashboard: alert feed + polygon map, rule import/export, settings, health."""

from __future__ import annotations

import functools
import gzip
import hashlib
import json
import re
import secrets
from datetime import datetime, timedelta, timezone
from urllib.parse import quote

from flask import Flask, Response, jsonify, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash

from .. import __version__, climate, climate_card, images, share, spc_graphics
from ..config import Config, cache_dir
from ..db import Database, utcnow
from ..delivery import DeliveryError, Notification, channels_for_user
from ..engine import Engine
from ..health import health
from ..models import Alert
from ..offices import OFFICE_POINTS
from ..rules import (RuleError, apply_removal, clean_groups, clean_mutes, evaluate, load_rules, match_label,
                     mute_for, mute_label, product_id, removal_exception, removal_options)
from ..timefmt import DEFAULT_DISPLAY, parse_iso
from ..zones import ZoneShapes, combine, pending_from_alert

# Most alerts one /api/alerts call returns. A busy 24 h nationwide is several hundred; this keeps
# "Last 7 days" or "All time" from asking the server to serialize tens of thousands at once.
FEED_LIMIT = 2000
# Alerts a rule preview runs over (each needs its full text parsed, which is slow on small hardware).
PREVIEW_LIMIT = 20000   # most archived alerts the rule editor's 48 h preview reads
STATS_LIMIT = 5000        # pushes the Rules page's "What I got" table reads at most
MATCH_DAYS = 14        # how far back "recent matches" looks
MATCH_SCAN = 20000     # most archived alerts it reads doing so
# The "share as image" picture's look: follow the device's light/dark setting, or always one.
SHARE_THEMES = ("auto", "light", "dark")


def create_app(cfg: Config, db: Database) -> Flask:
    app = Flask(__name__)
    app.config.update(
        SECRET_KEY=cfg.secret_key,
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        PERMANENT_SESSION_LIFETIME=timedelta(days=30),
    )

    def current_user() -> dict | None:
        uid = session.get("uid")
        return db.get_user(user_id=uid) if uid else None

    def login_required(view):
        @functools.wraps(view)
        def wrapped(*args, **kwargs):
            user = current_user()
            if not user:
                if request.path.startswith("/api/"):
                    return jsonify(error="login required"), 401
                return redirect(url_for("login", next=request.full_path))
            return view(user, *args, **kwargs)
        return wrapped

    # ---- auth ------------------------------------------------------------
    @app.route("/login", methods=["GET", "POST"])
    def login():
        error = None
        if request.method == "POST":
            user = db.get_user(name=request.form.get("username", "").strip())
            if user and user["password_hash"] and check_password_hash(user["password_hash"],
                                                                     request.form.get("password", "")):
                session.clear()
                session.permanent = True
                session["uid"] = user["id"]
                nxt = request.args.get("next") or "/"
                return redirect(nxt if nxt.startswith("/") and not nxt.startswith("//") else "/")
            error = "Wrong username or password."
        return render_template("login.html", error=error, version=__version__)

    @app.route("/logout")
    def logout():
        session.clear()
        return redirect(url_for("login"))

    # ---- pages -------------------------------------------------------------
    @app.route("/")
    @login_required
    def feed(user):
        return render_template("feed.html", user=user, version=__version__, map_key=cfg.map_key)

    @app.route("/rules")
    @login_required
    def rules_page(user):
        return render_template("rules.html", user=user, version=__version__)

    # ---- install as an app (no login: the browser fetches these on its own) ----------------
    # With a manifest, Android's Chrome offers "Install app": Stormify then opens in its own window
    # from the home screen, and links to it (a notification's tap) can open there instead of a tab.
    @app.route("/manifest.webmanifest")
    def manifest():
        icon = lambda n: url_for("static", filename=f"icon-{n}.png")
        body = {
            "name": "Stormify", "short_name": "Stormify", "description": "Weather alerts, your way.",
            "id": "/", "start_url": "/", "scope": "/", "display": "standalone",
            "background_color": "#0b0e13", "theme_color": "#12161d",
            "icons": [{"src": icon(n), "sizes": f"{n}x{n}", "type": "image/png", "purpose": purpose}
                      for n in (192, 512) for purpose in ("any", "maskable")],
        }
        resp = Response(json.dumps(body), mimetype="application/manifest+json")
        resp.headers["Cache-Control"] = "public, max-age=3600"
        return resp

    @app.route("/sw.js")
    def service_worker():
        # Some browsers only offer to install a page that registers a service worker. This one does
        # nothing else: no caching, and no fetch handler, so every request goes to the network as before.
        js = ('self.addEventListener("install", () => self.skipWaiting());\n'
              'self.addEventListener("activate", (e) => e.waitUntil(self.clients.claim()));\n')
        resp = Response(js, mimetype="text/javascript")
        resp.headers["Cache-Control"] = "no-cache"
        return resp

    # ---- health (no login, so an uptime monitor can poll it) ---------------------
    @app.route("/api/health")
    def api_health():
        h = health(db, cfg.heartbeat_stale_seconds)
        if cfg.demo:
            h.update(status="ok", demo=True)
        return jsonify(h), (200 if h["status"] == "ok" else 503)

    # ---- notification map images (no login: ntfy fetches them for the phone) ------
    renderer = None

    @app.route("/img/<token>.png")
    def notification_image(token):
        alert_id = db.alert_for_image(token)
        a = db.get_alert(alert_id) if alert_id else None
        if a and climate.is_cli(a):
            # Our own card, drawn from the report itself, so it's ready the moment the push lands.
            # Without Pillow (or for a report it can't read), fall back to IEM's picture.
            data = (climate_card.card(a, cache_dir(cfg), cfg.user_agent)
                    or climate.fetch_image(a, cache_dir(cfg), cfg.user_agent))
            if not data:
                return Response("not available yet", status=404, mimetype="text/plain")
            resp = Response(data, mimetype="image/png")
            resp.headers["Cache-Control"] = "public, max-age=86400"
            return resp
        if a and spc_graphics.has_graphic(a):
            data = spc_graphics.fetch(a, cache_dir(cfg), cfg.user_agent)
            if not data:
                return Response("not available yet", status=404, mimetype="text/plain")
            resp = Response(data, mimetype="image/png")
            resp.headers["Cache-Control"] = "public, max-age=86400"
            return resp
        if not a or not images.available():
            return Response("not found", status=404, mimetype="text/plain")
        geom, complete = _shape(a)
        if not geom:
            return Response("no shape", status=404, mimetype="text/plain")
        data = _renderer().cached_render(a, geom) if complete else _renderer().render(a, geom)
        resp = Response(data, mimetype="image/png")
        resp.headers["Cache-Control"] = "public, max-age=86400" if complete else "no-cache"
        return resp

    def _renderer():
        nonlocal renderer
        if renderer is None:
            renderer = images.Renderer(cache_dir(cfg), cfg.user_agent)
        return renderer

    def _shape(a: Alert) -> tuple[dict | None, bool]:
        """(the alert's shape, whether it's complete): its own polygon, or one built from its zones."""
        if a.geometry:
            return a.geometry, True
        # The poller may not have reached this alert's zones yet; look them up now.
        item = pending_from_alert(a)
        if not item:
            return None, True
        zs = ZoneShapes(db, cfg.nws_base_url, cfg.user_agent)
        zs.fill([item], budget=60)
        geom, missing = zs.shape_for(item["zones"])
        return geom, not missing

    # ---- "share as image": the map for the top of the picture, in the viewer's theme ------------
    @app.route("/api/alert/share-map.png")
    @login_required
    def api_share_map(user):
        a = db.get_alert(request.args.get("id") or "")
        if not a or not images.available() or not images.drawable(a):
            return Response("not found", status=404, mimetype="text/plain")
        theme = "light" if request.args.get("theme") == "light" else "dark"
        geom, complete = _shape(a)
        if not geom:
            return Response("no shape", status=404, mimetype="text/plain")
        r = _renderer()
        # The weather layer showing on the dashboard's map when Share was tapped: the latest scan,
        # so these are drawn fresh every time.
        layer = request.args.get("layer") or ""
        layer = layer if layer in images.LAYERS else ""
        try:
            opacity = float(request.args.get("opacity") or 0.6)
        except ValueError:
            opacity = 0.6
        others = r.nearby(a, geom, _others(a, r.view_bounds(a, geom)))
        if complete:
            # Kept on disk; with a weather layer, until its next scan is due.
            data = r.cached_share_map(a, geom, theme, others=others, layer=layer, opacity=opacity)
        else:
            data = r.share_map(a, geom, theme, layer=layer, opacity=opacity, others=others)
        resp = Response(data, mimetype="image/png")
        resp.headers["Cache-Control"] = "private, max-age=86400" if complete and not layer else "no-cache"
        return resp

    def _others(a: Alert, bounds: tuple | None = None) -> list[tuple[Alert, dict]]:
        """The other NWS alerts in effect now, with their shapes, for drawing around a share map; none
        for an alert that's over, or isn't one of NWS's watches, warnings and advisories. `bounds`
        (the map's west, south, east, north) leaves out the ones known to be somewhere else, which
        on a busy day is nearly all of them."""
        if a.source != "nws" or a.kind == "Product" or a.is_cancel:
            return []
        end = parse_iso(a.ends or a.expires)
        if end and end <= datetime.now(timezone.utc):
            return []
        out = []
        rows = db.active_shapes(bounds)
        shapes = db.zone_shapes(sorted({z for r in rows if not r["geometry"] for z in r["zones"]}))
        for r in rows:
            if r["id"] == a.id:
                continue
            # A zone-only alert the poller hasn't given a shape yet: build it from the zones on hand.
            geom = r["geometry"] or combine(shapes.get(z) for z in r["zones"])
            if geom:
                o = Alert(id=r["id"], source="nws", event=r["event"], kind=r["kind"], office=r["office"],
                          tags=r["tags"])
                out.append((o, geom))
        return out

    def _share_info(a: Alert, picture: str | None) -> dict:
        """What the dashboard needs to draw an alert's share picture: the image for its top (and whether
        it comes in light and dark), and its text cleaned up for people."""
        if picture or spc_graphics.has_graphic(a):
            # A climate report's card or SPC's own graphic: one look, whatever the theme.
            image, themed = picture or f"/img/{db.image_token(a.id)}.png", False
        elif images.available() and images.drawable(a):
            image, themed = f"/api/alert/share-map.png?id={quote(a.id, safe='')}", True
        else:
            image, themed = None, False
        # A climate report's card already says everything its (tabular) text does.
        blocks = [] if picture and climate.is_cli(a) else share.share_blocks(a)
        return {"image": image, "themed": themed, "blocks": blocks}

    # ---- feed API ------------------------------------------------------------
    zone_cache: dict[str, tuple] = {}  # prefix -> (version, etag, json, gzipped json)

    def _list_arg(name: str) -> list[str]:
        out: list[str] = []
        for v in request.args.getlist(name):
            out.extend(x.strip() for x in v.split(",") if x.strip())
        return out

    @app.route("/api/alerts")
    @login_required
    def api_alerts(user):
        hours = request.args.get("hours", type=float, default=24.0)
        since = None
        if hours and hours > 0:
            since = (datetime.now(timezone.utc) - timedelta(hours=hours)).strftime("%Y-%m-%dT%H:%M:%SZ")
        action = request.args.get("action") or None
        filters = dict(
            since=since,
            events=_list_arg("event"),
            offices=[o.upper() for o in _list_arg("office")],
            kinds=_list_arg("kind"),
            action=action if action in ("push", "log", "failed") else None,
            q=(request.args.get("q") or "").strip() or None,
            active_only=request.args.get("active") == "1",
        )
        limit = max(1, min(request.args.get("limit", type=int, default=FEED_LIMIT), FEED_LIMIT))
        alert_id = request.args.get("id")
        # The dashboard asks for lite rows (no long text) and fetches full text per alert on demand.
        if request.args.get("lite") != "1":
            rows = db.query_feed(user["id"], limit=limit, **filters)
            total = len(rows) if len(rows) < limit else db.count_feed(user["id"], **filters)
            if alert_id and not any(r["id"] == alert_id for r in rows):
                extra = db.get_alert(alert_id)
                if extra:
                    rows.insert(0, {**extra.to_dict(), "first_seen": "", "action": "log",
                                    "reason": "", "matched_rules": []})
            return jsonify(alerts=rows, total=total, limit=limit)

        # Lite rows arrive from SQLite as finished JSON text; just stitch them together.
        lite = db.query_feed_json(user["id"], limit=limit, **filters)
        total = len(lite) if len(lite) < limit else db.count_feed(user["id"], **filters)
        parts = [text for _, text in lite]
        if alert_id and not any(i == alert_id for i, _ in lite):
            extra = db.get_alert(alert_id)
            if extra:
                d = db.lite_dict(extra.to_dict())
                d.update(first_seen="", action="log", reason="", matched_rules=[])
                parts.insert(0, json.dumps(d))
        resp = Response(f'{{"alerts":[{",".join(parts)}],"total":{total},"limit":{limit}}}',
                        mimetype="application/json")
        # The dashboard refreshes every minute and usually nothing has changed: answer those with a
        # bodyless 304 so the server isn't sending megabytes for nothing.
        resp.headers["Cache-Control"] = "private, no-cache"
        resp.add_etag()
        return resp.make_conditional(request)

    @app.route("/api/zones/<prefix>")
    @login_required
    def api_zones(user, prefix):
        """Zone outlines for one state ("NEZ" forecast zones, "KSC" counties). The lite feed lists an
        alert's zones instead of repeating their outlines, and the dashboard draws them from these."""
        if not re.fullmatch(r"[A-Z]{2}[CZ]", prefix):
            return jsonify(error="bad prefix"), 400
        # Built and gzipped once per change: all of them together run to megabytes over a slow link.
        version = db.zone_shapes_version(prefix)
        hit = zone_cache.get(prefix)
        if not hit or hit[0] != version:
            body = db.zone_shapes_json(prefix).encode()
            hit = zone_cache[prefix] = (version, hashlib.sha1(body).hexdigest(), body,
                                        gzip.compress(body, compresslevel=6, mtime=0))
        _, etag, body, packed = hit
        gz = "gzip" in (request.headers.get("Accept-Encoding") or "")
        resp = Response(packed if gz else body, mimetype="application/json")
        if gz:
            resp.headers["Content-Encoding"] = "gzip"
        resp.headers["Vary"] = "Accept-Encoding"
        # Zones almost never change; a zone looked up after this was cached makes the dashboard ask again.
        resp.headers["Cache-Control"] = "private, max-age=86400"
        resp.set_etag(etag)
        return resp.make_conditional(request)

    @app.route("/api/reports")
    @login_required
    def api_reports(user):
        """Local storm reports (hail, wind, tornado, snow ...) from the last `hours` (72 at most), for
        the map. They come from the LSR products of the offices whose text products are pulled."""
        hours = request.args.get("hours", type=float, default=24.0)
        hours = 72.0 if not hours or hours <= 0 else min(hours, 72.0)
        since = (datetime.now(timezone.utc) - timedelta(hours=hours)).strftime("%Y-%m-%dT%H:%M:%SZ")
        resp = jsonify(reports=db.storm_reports(since), hours=hours)
        resp.headers["Cache-Control"] = "private, no-cache"
        resp.add_etag()
        return resp.make_conditional(request)

    @app.route("/api/alert")
    @login_required
    def api_alert(user):
        a = db.get_alert(request.args.get("id") or "")
        if not a:
            return jsonify(error="not found"), 404
        # The rules that push it now, for the card's "Remove from my alerts".
        try:
            remove = removal_options(a, db.list_rules(user["id"]), user["settings"].get("office_groups"))
        except RuleError:
            remove = []
        # A daily climate report's picture, shown in the opened card: our own card when Pillow is
        # installed (the same one the push carries), else IEM's infographic.
        image = climate.image_url(a)
        if image and climate_card.available():
            image = f"/img/{db.image_token(a.id)}.png"
        # What an account-wide mute could be about, and the mute that covers it now.
        muted = mute_for(a, user["settings"].get("mutes"), utcnow())
        about = {"event": a.event, "office": a.office, "zones": len(a.zones), "product_id": product_id(a),
                 "thread": bool(a.thread_key), "emergency": "emergency" in a.tag_set,
                 "muted": mute_label(muted) if muted else None}
        return jsonify(alert=a.to_dict(), image=image, remove=remove, about=about, share=_share_info(a, image))

    @app.route("/api/alert/remove", methods=["POST"])
    @login_required
    def api_alert_remove(user):
        """Take an alert out of the rule that pushes it: its event type, or its office, comes off the rule.

        Answers with the rules as they were, so the dashboard can undo it with PUT /api/rules."""
        body = request.get_json(silent=True) or {}
        a = db.get_alert(str(body.get("id") or ""))
        if not a:
            return jsonify(error="That alert isn't in the archive any more."), 404
        before = db.list_rules(user["id"])
        how = str(body.get("how") or "")
        if how in MUTE_HOWS:
            return _mute(user, a, how, body)
        try:
            index = int(body.get("index"))
        except (TypeError, ValueError):
            return jsonify(error="expected a rule index"), 400
        if not 0 <= index < len(before) or before[index]["name"] != body.get("name"):
            return jsonify(error="Your rules changed since this alert was opened. Reopen it and try again."), 409
        try:
            new, change, still = apply_removal(before, a, index, how, user["settings"].get("office_groups"),
                                               str(body.get("then") or "skip"), str(body.get("text") or ""))
        except RuleError as e:
            return jsonify(error=str(e)), 400
        db.replace_rules(user["id"], new)
        added = (new[index].get("exceptions") or [None])[0] if change == "exception" else None
        return jsonify(ok=True, change=change, rule=before[index]["name"], event=a.event, office=a.office,
                       still=still, what=match_label(added) if added else None, then=added and added["then"],
                       undo=[{k: v for k, v in r.items() if k != "id"} for r in before])

    # Account-wide choices on "Remove from my alerts": they add a mute instead of changing a rule.
    MUTE_HOWS = {"mute_event": "event", "mute_event_office": "event_office", "mute_event_zones": "event_zones",
                 "mute_product": "product", "mute_phrase": "phrase", "mute_thread": None, "snooze": "event",
                 "snooze_office": "event_office"}

    def _mute(user: dict, a: Alert, how: str, body: dict):
        if "emergency" in a.tag_set:
            return jsonify(error="Emergencies always push, so this one can't be muted."), 400
        s = user["settings"]
        before = list(s.get("mutes") or [])
        now = datetime.now(timezone.utc)
        try:
            if how == "mute_thread":
                if not a.thread_key:
                    return jsonify(error="This alert isn't part of a storm that gets updates."), 400
                m = {"thread": a.thread_key, "note": (a.headline or a.event)[:120],
                     # A storm's mute cleans itself up once the storm is long over.
                     "until": (now + timedelta(days=7)).strftime("%Y-%m-%dT%H:%M:%SZ")}
            else:
                m = removal_exception(a, MUTE_HOWS[how], "skip", str(body.get("text") or ""))
                m.pop("then")
                if how.startswith("snooze"):
                    hours = max(1.0, min(float(body.get("hours") or 6), 24 * 14))
                    m["until"] = (now + timedelta(hours=hours)).strftime("%Y-%m-%dT%H:%M:%SZ")
            m["id"] = secrets.token_hex(4)
            m["created"] = now.strftime("%Y-%m-%dT%H:%M:%SZ")
            same = lambda x: {k: v for k, v in x.items() if k not in ("id", "created", "until", "note")}
            mutes = clean_mutes([x for x in before if same(x) != same(m)] + [m], utcnow())
        except (RuleError, TypeError, ValueError) as e:
            return jsonify(error=str(e)), 400
        s["mutes"] = mutes
        db.update_settings(user["id"], s)
        return jsonify(ok=True, change="muted", what=mute_label(m), until=m.get("until"), event=a.event,
                       office=a.office, still=[], undo_mutes=before)

    @app.route("/api/meta")
    @login_required
    def api_meta(user):
        s = user["settings"]
        return jsonify(
            user=user["name"],
            timezone=s.get("timezone", "America/Chicago"),
            time_display=s.get("time_display", DEFAULT_DISPLAY),
            share_theme=s.get("share_theme", "auto"),
            home_view=s.get("home_view"),
            my_offices=_my_offices(user),
            # Where each forecast office sits, so an alert with no shape can still show its part of the map.
            office_points=OFFICE_POINTS,
            events=db.distinct_values("event"),
            offices=db.distinct_values("office"),
            kinds=db.distinct_values("kind"),
        )

    def _my_offices(user: dict) -> list[str]:
        """The offices this user's turned-on rules name, directly or through a saved group: what the
        map's "My offices" switch keeps."""
        groups = user["settings"].get("office_groups") or {}
        out: set[str] = set()
        for r in db.list_rules(user["id"], enabled_only=True):
            scope = r.get("scope") or {}
            if not isinstance(scope, dict):
                continue
            out.update(str(o).upper() for o in scope.get("offices") or [])
            for g in scope.get("groups") or []:
                out.update(str(o).upper() for o in groups.get(g) or [])
        return sorted(o[1:] if len(o) == 4 and o[0] in "KP" else o for o in out)

    # ---- rules: export / import (JSON, shareable) ---------------------------
    @app.route("/api/rules", methods=["GET"])
    @login_required
    def api_rules_get(user):
        rules = db.list_rules(user["id"])
        for r in rules:
            r.pop("id", None)
        if request.args.get("download"):
            return Response(json.dumps({"stormify_rules": 1, "rules": rules}, indent=2),
                            mimetype="application/json",
                            headers={"Content-Disposition": "attachment; filename=stormify-rules.json"})
        return jsonify(rules=rules)

    @app.route("/api/rules", methods=["PUT"])
    @login_required
    def api_rules_put(user):
        payload = request.get_json(silent=True) or {}
        rules = payload.get("rules") if isinstance(payload, dict) else payload
        if not isinstance(rules, list):
            return jsonify(error="expected {\"rules\": [...]}"), 400
        try:
            load_rules([{k: v for k, v in r.items() if k != "id"} for r in rules])
        except (RuleError, TypeError) as e:
            return jsonify(error=str(e)), 400
        db.replace_rules(user["id"], rules)
        return jsonify(ok=True, count=len(rules))

    @app.route("/api/rules/preview", methods=["POST"])
    @login_required
    def api_rules_preview(user):
        """Run draft rules over recent alerts: what each would have pushed or logged."""
        payload = request.get_json(silent=True) or {}
        hours = max(1.0, min(float(payload.get("hours") or 48), 24 * 7))
        try:
            rules = load_rules([{k: v for k, v in r.items() if k != "id"} for r in payload.get("rules") or []],
                               payload.get("office_groups") or user["settings"].get("office_groups"))
        except (RuleError, TypeError, AttributeError) as e:
            return jsonify(error=str(e)), 400
        since = (datetime.now(timezone.utc) - timedelta(hours=hours)).strftime("%Y-%m-%dT%H:%M:%SZ")
        per = [{"push": 0, "log": 0, "events": {}} for _ in rules]
        pushes = scanned = 0
        # Read a row at a time so a big window doesn't hold every alert's full JSON in memory at once.
        for a, _ in db.iter_alerts(since, PREVIEW_LIMIT):
            scanned += 1
            decision = evaluate(a, rules)
            if decision.action == "push":
                pushes += 1
            for i, r in enumerate(rules):
                if r.name in decision.matched and r.enabled:
                    key = "push" if r.action == "push" else "log"
                    per[i][key] += 1
                    per[i]["events"][a.event] = per[i]["events"].get(a.event, 0) + 1
        for p in per:
            p["events"] = sorted(p["events"].items(), key=lambda kv: -kv[1])[:5]
        return jsonify(alerts=scanned, hours=hours, pushes=pushes, rules=per,
                       truncated=scanned >= PREVIEW_LIMIT)

    @app.route("/api/rules/stats", methods=["POST"])
    @login_required
    def api_rules_stats(user):
        """What was pushed lately, counted by alert type, office and the rules that pushed it, and
        how much of it the draft rules and mutes in the request would still push.

        The counts are what really went to the phone. "still" runs each of those alerts through the
        draft, so it shows what an unsaved change would have stopped (it can't show what one would add:
        Check against the last 48 h does that)."""
        payload = request.get_json(silent=True) or {}
        days = max(1.0, min(float(payload.get("days") or 30), 90))
        try:
            rules = load_rules([{k: v for k, v in r.items() if k != "id"} for r in payload.get("rules") or []],
                               payload.get("office_groups") or user["settings"].get("office_groups"))
            mutes = clean_mutes(payload["mutes"], utcnow()) if "mutes" in payload else user["settings"].get("mutes") or []
        except (RuleError, TypeError, AttributeError) as e:
            return jsonify(error=str(e)), 400
        since = (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")
        now = utcnow()
        groups: dict[tuple, dict] = {}
        total = still = 0
        pushed = db.pushed(user["id"], since, STATS_LIMIT)
        for alert_id, names, when in pushed:
            a = db.get_alert(alert_id)
            if not a:
                continue
            key = (a.event, a.office or "", tuple(names))
            g = groups.get(key)
            if g is None:
                # The newest one stands for the group when a choice needs an alert to work from.
                g = groups[key] = {"event": a.event, "office": a.office or "", "rules": names, "count": 0,
                                   "still": 0, "quiet": 0, "last": when, "sample": a.id, "kind": a.kind,
                                   "product_id": product_id(a), "why": ""}
            g["count"] += 1
            total += 1
            # Threads don't matter here: a mute on one storm is about that storm, not the type.
            d = evaluate(a, rules, [m for m in mutes if not m.get("thread")], now)
            if d.action == "push":
                g["still"] += 1
                still += 1
                if d.priority <= 2 and "emergency" not in a.tag_set:
                    g["quiet"] += 1
            elif not g["why"]:
                g["why"] = d.reason
        rows = sorted(groups.values(), key=lambda g: -g["count"])
        return jsonify(days=days, total=total, still=still, rows=rows, truncated=len(pushed) >= STATS_LIMIT)

    # ---- one rule: recent matches and test pushes -----------------------------
    def _one_rule(payload: dict, user: dict):
        r = payload.get("rule")
        if not isinstance(r, dict):
            raise RuleError("expected {\"rule\": {...}}")
        r = {k: v for k, v in r.items() if k != "id"}
        r["enabled"] = True  # a rule that's switched off still gets tested
        groups = payload.get("office_groups") or user["settings"].get("office_groups")
        rule = load_rules([r], groups)[0]
        if rule.fallback:
            # A catch-all only gets what the other rules leave, so it needs them to know what that is.
            others = [{k: v for k, v in o.items() if k != "id"} for o in payload.get("others") or []]
            rule.others = [o for o in load_rules(others, groups) if o.enabled and not o.fallback]
        return rule

    def _send(user: dict, n: Notification):
        channels = channels_for_user(user["settings"])
        if not channels:
            return jsonify(error="No delivery channel configured. Set up ntfy first."), 400
        errors = []
        for ch in channels:
            try:
                ch.send(n)
                db.record_delivery(user["id"], None, None, ch.name, "test")
            except DeliveryError as e:
                errors.append(f"{ch.name}: {e}")
        if errors:
            return jsonify(error="; ".join(errors)), 502
        return jsonify(ok=True, title=n.title, body=n.body)

    def _test_notification(user: dict, rule, a: Alert) -> Notification:
        n = Engine(db, cfg).build_notification(a, rule, user, "TEST", rule.priority)
        n.is_test = True
        return n

    def _matches(user: dict, rule, limit: int):
        since = (datetime.now(timezone.utc) - timedelta(days=MATCH_DAYS)).strftime("%Y-%m-%dT%H:%M:%SZ")
        out, scanned = [], 0
        pre = lambda event, kind, tags: rule.matches_product(Alert(id="", source="", event=event, kind=kind, tags=tags))
        for a, first_seen in db.iter_alerts(since, MATCH_SCAN, pre):
            scanned += 1
            if a is None or not (rule.matches_product(a) and rule.matches_scope(a)):
                continue
            if any(o.matches_product(a) and o.matches_scope(a) for o in rule.others):
                continue
            ok, why = rule.passes_filters(a)
            out.append((a, first_seen, "" if ok else why))
            if len(out) >= limit:
                break
        return out, scanned

    @app.route("/api/rules/matches", methods=["POST"])
    @login_required
    def api_rule_matches(user):
        """The newest archived alerts one (draft) rule matches, with the push each would send."""
        payload = request.get_json(silent=True) or {}
        try:
            rule = _one_rule(payload, user)
        except (RuleError, TypeError, AttributeError) as e:
            return jsonify(error=str(e)), 400
        limit = max(1, min(int(payload.get("limit") or 40), 100))
        found, scanned = _matches(user, rule, limit)
        eng = Engine(db, cfg)
        rows = []
        for a, first_seen, filtered in found:
            n = eng.build_notification(a, rule, user, "", rule.priority)
            rows.append({"id": a.id, "event": a.event, "office": a.office, "kind": a.kind, "sent": a.sent,
                         "first_seen": first_seen, "cancel": a.is_cancel, "filtered": filtered,
                         "title": n.title, "body": n.body})
        return jsonify(matches=rows, scanned=scanned, days=MATCH_DAYS, action=rule.action,
                       truncated=scanned >= MATCH_SCAN)

    @app.route("/api/rules/test-push", methods=["POST"])
    @login_required
    def api_rule_test_push(user):
        """Push one alert to the phone the way this rule would format it (marked TEST).

        Without an alert id it uses the rule's newest match, or a made-up sample if nothing matches yet."""
        payload = request.get_json(silent=True) or {}
        try:
            rule = _one_rule(payload, user)
        except (RuleError, TypeError, AttributeError) as e:
            return jsonify(error=str(e)), 400
        a = None
        sample = False
        if payload.get("alert_id"):
            a = db.get_alert(str(payload["alert_id"]))
            if not a:
                return jsonify(error="That alert isn't in the archive any more."), 404
        else:
            found, _ = _matches(user, rule, 1)
            if found:
                a = found[0][0]
        if a is None:
            sample = True
            offices = list(rule.scope.get("offices") or []) + sorted(rule.group_offices)
            office = str(offices[0]).upper() if offices else "OAX"
            event = rule.events[0] if rule.events else "Sample Alert"
            a = Alert(id="stormify:test-sample", source="test", event=event,
                      headline=f"Sample {event}", office=office, area_desc="Sample County",
                      nws_headline="Nothing has matched this rule yet, so this is a made-up sample.",
                      sent=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S+00:00"),
                      expires=(datetime.now(timezone.utc) + timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%S+00:00"),
                      kind="Other", tags=sorted(rule.tags_any))
        res = _send(user, _test_notification(user, rule, a))
        if isinstance(res, tuple):
            return res
        body = res.get_json()
        body.update(sample=sample, alert_id=None if sample else a.id, event=a.event)
        return jsonify(body)

    # ---- settings ------------------------------------------------------------
    @app.route("/api/settings", methods=["GET", "PUT"])
    @login_required
    def api_settings(user):
        s = dict(user["settings"])
        if request.method == "PUT":
            body = request.get_json(silent=True) or {}
            if "timezone" in body:
                s["timezone"] = str(body["timezone"])
            if "time_display" in body:
                s["time_display"] = [x for x in body["time_display"] if x in ("local", "event", "zulu")]
            if "share_theme" in body:
                if body["share_theme"] not in SHARE_THEMES:
                    return jsonify(error="share_theme must be auto, light or dark"), 400
                s["share_theme"] = body["share_theme"]
            if "home_view" in body:
                # Where the map opens and the Home button goes: [lat, lon, zoom], or null for the lower 48.
                hv = body["home_view"]
                if hv is None:
                    s.pop("home_view", None)
                else:
                    try:
                        lat, lon, zoom = (float(x) for x in hv)
                    except (TypeError, ValueError):
                        return jsonify(error="home_view must be [lat, lon, zoom]"), 400
                    if not (-90 <= lat <= 90 and -540 <= lon <= 540 and 1 <= zoom <= 19):
                        return jsonify(error="home_view is out of range"), 400
                    s["home_view"] = [round(lat, 4), round(lon, 4), round(zoom, 2)]
            if "channels" in body and isinstance(body["channels"], dict):
                s["channels"] = body["channels"]
            if "mutes" in body:
                try:
                    s["mutes"] = clean_mutes(body["mutes"] or [], utcnow())
                except RuleError as e:
                    return jsonify(error=str(e)), 400
            if "office_groups" in body:
                try:
                    s["office_groups"] = clean_groups(body["office_groups"])
                except RuleError as e:
                    return jsonify(error=str(e)), 400
            db.update_settings(user["id"], s)
        safe = json.loads(json.dumps(s))
        for ch in (safe.get("channels") or {}).values():
            if isinstance(ch, dict) and ch.get("token"):
                ch["token"] = "********"
        return jsonify(settings=safe)

    @app.route("/api/test-notification", methods=["POST"])
    @login_required
    def api_test(user):
        n = Notification(title="TEST Tornado Warning · OAX",
                         body='2" hail · Lancaster, Saunders\nThis is a Stormify test notification.',
                         priority=4, is_test=True, click_url=cfg.public_url or None)
        channels = channels_for_user(user["settings"])
        if not channels:
            return jsonify(error="No delivery channel configured. Set up ntfy first."), 400
        errors = []
        for ch in channels:
            try:
                ch.send(n)
                db.record_delivery(user["id"], None, None, ch.name, "test")
            except DeliveryError as e:
                errors.append(f"{ch.name}: {e}")
        if errors:
            return jsonify(error="; ".join(errors)), 502
        return jsonify(ok=True)

    return app
