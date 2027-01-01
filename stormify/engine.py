"""Core pipeline: archive new alerts, run each user's rules, handle updates, deliver."""

from __future__ import annotations

import hashlib
import logging
import time
from dataclasses import asdict, dataclass, field, replace
from typing import Callable
from urllib.parse import quote

from .config import Config, cache_dir
from .db import Database, utcnow
from . import climate, images, spc_graphics
from .delivery import Channel, DeliveryError, Notification, channels_for_user
from .models import SIGNIFICANT_TAGS, Alert
from .rules import Rule, RuleError, covering, evaluate, load_rules, mute_for
from .templates import CLIMATE_BODY, DEFAULT_BODY, DEFAULT_TITLE, PRODUCT_BODY, SOURCE_DEFAULTS, build_vars, render

log = logging.getLogger(__name__)


@dataclass
class Pending:
    user: dict
    alert: Alert
    notification: Notification
    rule_names: list[str]
    reason: str


# How long a push that went out without SPC's graphic keeps checking for it. SPC has taken 11
# minutes to post a watch's map.
FOLLOWUP_SECONDS = 30 * 60
# ntfy emoji shown first for a source, in place of the priority's storm cloud / warning sign.
SOURCE_EMOJI = {"usgs": "earth_americas"}


@dataclass
class Result:
    new_alerts: int = 0
    seen_alerts: int = 0
    pushed: int = 0
    logged: int = 0
    failed: int = 0
    notifications: list[tuple[str, Notification]] = field(default_factory=list)  # (user, n) when dry_run
    new: list[Alert] = field(default_factory=list)


def snapshot(a: Alert) -> dict:
    return {"severity_rank": a.severity_rank, "tags": a.tags, "hail_in": a.hail_in,
            "wind_mph": a.wind_mph, "event": a.event, "level": a.params.get("level")}


def is_significant(prior: dict, a: Alert) -> bool:
    if a.vtec_action == "UPG":
        return True
    if a.severity_rank > prior.get("severity_rank", 0):
        return True
    if (a.tag_set & SIGNIFICANT_TAGS) - set(prior.get("tags", [])):
        return True
    if (a.hail_in or 0) > (prior.get("hail_in") or 0):
        return True
    if (a.wind_mph or 0) > (prior.get("wind_mph") or 0):
        return True
    # SPC outlook risk category or SWPC scale level going up (Slight -> Enhanced, G2 -> G3).
    level = a.params.get("level")
    if isinstance(level, int) and isinstance(prior.get("level"), int) and level > prior["level"]:
        return True
    return a.event != prior.get("event", a.event)


class Engine:
    def __init__(self, db: Database, cfg: Config,
                 channel_factory: Callable[[dict], list[Channel]] = channels_for_user,
                 tz_lookup: Callable[[str], str] | None = None,
                 picture_ready: Callable[[Alert], bool] | None = None):
        self.db = db
        self.cfg = cfg
        self.channel_factory = channel_factory
        self.tz_lookup = tz_lookup
        self.picture_ready = picture_ready or self._spc_picture_ready
        self._renderer = None

    def _spc_picture_ready(self, a: Alert) -> bool:
        """Fetch (and keep) SPC's graphic now, so the phone's download is answered at once."""
        try:
            return spc_graphics.fetch(a, cache_dir(self.cfg), self.cfg.user_agent, timeout=10.0) is not None
        except Exception:
            log.exception("SPC graphic check failed for %s", a.id)
            return False

    def _prerender(self, a: Alert, n: Notification) -> None:
        """Draw (and keep) the alert's map before the push goes out. The phone fetches the picture
        the moment the push lands; drawing it then, with map tiles still to download, can take long
        enough that the phone gives up and shows no picture."""
        base = self.cfg.public_url.rstrip("/")
        if not (base and n.image_url and n.image_url.startswith(base + "/img/") and a.geometry
                and images.available() and images.drawable(a) and not spc_graphics.has_graphic(a)):
            return
        try:
            if self._renderer is None:
                self._renderer = images.Renderer(cache_dir(self.cfg), self.cfg.user_agent)
            self._renderer.cached_render(a, a.geometry)
        except Exception:
            log.exception("drawing the map for %s ahead of its push failed", a.id)

    def _waits_for_picture(self, p: Pending) -> bool:
        """A push whose picture is SPC's graphic, passed along by our dashboard. The phone fetches it
        the moment the push lands, and the dashboard answers 404 until SPC has posted it, which
        ntfy shows as "download failed"."""
        n = p.notification
        base = self.cfg.public_url.rstrip("/")
        return bool(base and n.image_url and n.image_url.startswith(base + "/img/")
                    and spc_graphics.has_graphic(p.alert))

    @staticmethod
    def sequence_id(user_id: int, alert_id: str) -> str:
        return "stormify-" + hashlib.sha1(f"{user_id}:{alert_id}".encode()).hexdigest()[:20]

    def release_followups(self) -> int:
        """Pushes that went out before SPC posted their graphic: once it's up, send the same
        notification again with the picture and the same sequence id, so ntfy replaces the one on
        the phone (quietly, if it's still showing). Gives up after FOLLOWUP_SECONDS."""
        sent = 0
        for f in self.db.list_followups():
            a = self.db.get_alert(f["alert_id"])
            user = self.db.get_user(f["user_id"])
            if not a or not user:
                self.db.drop_followup(f["user_id"], f["alert_id"])
                continue
            if not self.picture_ready(a):
                if time.time() - f["created"] >= FOLLOWUP_SECONDS:
                    log.warning("SPC graphic for %s never came; leaving its push without one", a.id)
                    self.db.drop_followup(f["user_id"], f["alert_id"])
                continue
            n = Notification(**f["notification"])
            for ch in self.channel_factory(user.get("settings", {})):
                try:
                    ch.send(n)
                except DeliveryError as e:
                    log.error("picture update via %s failed: %s", ch.name, e)
            self.db.drop_followup(f["user_id"], f["alert_id"])
            sent += 1
        return sent

    # ---- helpers -------------------------------------------------------
    def _rules_for(self, user: dict) -> list[Rule]:
        try:
            return load_rules(self.db.list_rules(user["id"], enabled_only=True),
                              (user.get("settings") or {}).get("office_groups"))
        except RuleError as e:
            log.error("user %s has an invalid rule, skipping their rules: %s", user["id"], e)
            return []

    def _fill_tz(self, a: Alert) -> None:
        if a.event_tz or not a.zones:
            return
        zone = a.zones[0]
        tz = self.db.zone_tz(zone)
        if tz is None and self.tz_lookup:
            tz = self.tz_lookup(zone) or ""
            self.db.set_zone_tz(zone, tz)
        a.event_tz = tz or ""

    def build_notification(self, a: Alert, rule: Rule | None, user: dict, status: str,
                           priority: int) -> Notification:
        settings = user.get("settings", {})
        v = build_vars(a, settings.get("timezone", "America/Chicago"), settings.get("time_display"), status)
        default_title, default_body = SOURCE_DEFAULTS.get(a.source, (DEFAULT_TITLE, DEFAULT_BODY))
        if a.kind == "Product" and a.source not in SOURCE_DEFAULTS:
            default_body = CLIMATE_BODY if a.nws_headline and climate.is_cli(a) else PRODUCT_BODY
        if a.params.get("text_product"):  # SWPC's forecasts and discussions: no scale or expiry
            default_body = PRODUCT_BODY
        title = render((rule.title_template if rule else None) or default_title, v)
        body = render((rule.body_template if rule else None) or default_body, v)
        if "emergency" in a.tag_set:
            priority = 5
        base = self.cfg.public_url.rstrip("/")
        click = f"{base}/?alert={quote(a.id, safe='')}" if base else None
        image, image_name = None, "map.png"
        # The phone fetches the picture from the dashboard, so it needs a public address to reach.
        if (base and self.cfg.notification_images and status != "CANCELLED"
                and images.available() and images.drawable(a)):
            image = f"{base}/img/{self.db.image_token(a.id)}.png"
        # SPC text products (watch text, fire weather and Day 4-8 discussions) get SPC's own graphic,
        # passed along by the dashboard like a map.
        if (base and self.cfg.notification_images and status != "CANCELLED"
                and spc_graphics.has_graphic(a)):
            image, image_name = f"{base}/img/{self.db.image_token(a.id)}.png", "spc.png"
        # A daily climate report gets IEM's infographic (what IEMBOT posts). The dashboard passes it
        # along so it arrives with a size and ntfy shows it inline; without a public address, link IEM.
        if self.cfg.notification_images and climate.is_cli(a) and climate.image_url(a):
            image = f"{base}/img/{self.db.image_token(a.id)}.png" if base else climate.image_url(a)
            image_name = "climate.png"
        return Notification(title=title, body=body, priority=priority, click_url=click, image_url=image,
                            image_name=image_name,
                            group=a.thread_key, is_test="test" in a.tag_set,
                            emoji=SOURCE_EMOJI.get(a.source),
                            # A quake's "us" tag would show as a second US flag (ntfy reads it as :us:);
                            # the title already carries the country's flag.
                            tags=[t for t in a.tags if t != "test" and not (a.source == "usgs" and t == "us")])

    def _decide_push(self, a: Alert, user: dict, rules: list[Rule],
                     batch_prior: dict | None = None) -> tuple[str, str, list[str], Notification | None]:
        """Return (action, reason, rule_names, notification).

        batch_prior is the snapshot of an alert in the same thread that is queued
        to push in this same poll (so an original + its update don't both buzz).
        """
        uid = user["id"]
        mutes = (user.get("settings") or {}).get("mutes") or []
        now = utcnow()
        decision = evaluate(a, rules, mutes, now)
        prior = self.db.last_delivery(uid, a.thread_key) if a.thread_key else None
        from_batch = False
        if prior is None and batch_prior is not None:
            prior, from_batch = {"snapshot": batch_prior}, True

        if a.status != "Actual":
            return "log", f"not an actual alert (status {a.status})", decision.matched, None

        if a.is_cancel:
            if prior:
                # Cancellations are terse; match them against what the original looked like.
                view = replace(a, tags=sorted(a.tag_set | set(prior["snapshot"].get("tags", []))))
                cancel_rules = [r for r in covering(view, rules) if r.action == "push" and r.on_cancel
                                and (r.exception_for(view) or {}).get("then") != "skip"]
                if cancel_rules and not mute_for(view, mutes, now):
                    lead = max(cancel_rules, key=lambda r: r.priority)
                    n = self.build_notification(a, lead, user, "CANCELLED", min(lead.priority, 3))
                    return "push", "cancellation of a pushed alert", [r.name for r in cancel_rules], n
            return "log", "cancellation" + ("" if prior else " (never pushed)"), decision.matched, None

        if decision.action != "push":
            return "log", decision.reason, decision.matched, None

        lead = decision.lead_rule
        names = [r.name for r in decision.push_rules]
        if from_batch:
            # The earlier version never reached the phone; send this one as the fresh alert.
            status = "TEST" if "test" in a.tag_set else ""
            return "push", decision.reason, names, self.build_notification(a, lead, user, status, decision.priority)
        if prior:
            if decision.on_update == "new_only":
                return "log", "update suppressed (new only)", names, None
            if decision.on_update == "significant" and not is_significant(prior["snapshot"], a):
                return "log", "update not significant", names, None
            n = self.build_notification(a, lead, user, "UPDATE", decision.priority)
            return "push", "update: " + decision.reason, names, n
        status = "TEST" if "test" in a.tag_set else ""
        return "push", decision.reason, names, self.build_notification(a, lead, user, status, decision.priority)

    # ---- main entry ----------------------------------------------------
    def process(self, alerts: list[Alert], dry_run: bool = False, quiet: bool | None = None) -> Result:
        res = Result()
        if not alerts:
            return res
        if quiet is None:
            quiet = self.cfg.quiet_first_run and not self.db.has_any_alerts()

        ids = [a.id for a in alerts]
        known = self.db.known_alert_ids(ids)
        if known:
            self.db.touch_alerts(list(known))
        new = [a for a in alerts if a.id not in known]
        res.seen_alerts = len(alerts) - len(new)
        res.new_alerts = len(new)
        res.new = new
        if not new:
            return res

        # Oldest first so originals are archived/pushed before their updates.
        new.sort(key=lambda a: a.sent or "")
        for a in new:
            self._fill_tz(a)

        users = self.db.list_users()
        rules_by_user = {u["id"]: self._rules_for(u) for u in users}
        # Per user: thread_key -> queued push. A newer alert in the same thread
        # replaces the queued one so a single storm buzzes once per poll.
        pending: dict[int, dict[str, Pending]] = {u["id"]: {} for u in users}

        for a in new:
            with self.db.tx() as c:
                self.db.insert_alert(a, c)
            for u in users:
                queue = pending[u["id"]]
                queued = queue.get(a.thread_key)
                action, reason, names, n = self._decide_push(
                    a, u, rules_by_user[u["id"]], snapshot(queued.alert) if queued else None)
                if action == "push" and quiet:
                    action, reason, n = "log", "first run (quiet): " + reason, None
                if action == "push" and n is not None:
                    if queued:
                        with self.db.tx() as c:
                            self.db.record_decision(c, queued.alert.id, u["id"], "log",
                                                    "superseded by a newer update in the same poll",
                                                    queued.rule_names)
                        res.logged += 1
                    queue[a.thread_key or a.id] = Pending(u, a, n, names, reason)
                else:
                    with self.db.tx() as c:
                        self.db.record_decision(c, a.id, u["id"], "log", reason, names)
                    res.logged += 1

        for u in users:
            items = list(pending[u["id"]].values())
            if not items:
                continue
            limit = max(1, int(self.cfg.max_push_per_poll))
            items.sort(key=lambda p: p.notification.priority, reverse=True)
            send, overflow = items[:limit], items[limit:]
            for p in overflow:
                with self.db.tx() as c:
                    self.db.record_decision(c, p.alert.id, u["id"], "log",
                                            "over per-poll push limit: " + p.reason, p.rule_names)
                res.logged += 1
            for p in send:
                n, reason, later = p.notification, p.reason, None
                if not dry_run and self._waits_for_picture(p) and not self.picture_ready(p.alert):
                    # Send it now without the picture; the picture follows when SPC posts it.
                    later = replace(n, sequence_id=self.sequence_id(u["id"], p.alert.id))
                    n = replace(later, image_url=None)
                    reason += " (picture to follow)"
                if not dry_run:
                    self._prerender(p.alert, n)
                ok = self._deliver(u, p.alert, n, dry_run, res)
                if ok and later:
                    self.db.add_followup(u["id"], p.alert.id, asdict(later), time.time())
                with self.db.tx() as c:
                    self.db.record_decision(c, p.alert.id, u["id"], "push" if ok else "failed",
                                            reason, p.rule_names)
            if overflow:
                summary = Notification(
                    title=f"{len(overflow)} more alerts held back",
                    body="Busy weather. Lower-priority alerts went to the dashboard feed.",
                    priority=3,
                    click_url=self.cfg.public_url or None,
                )
                self._deliver(u, None, summary, dry_run, res)

        if new:
            last = new[-1]
            self.db.update_heartbeat(last_alert_id=last.id, last_alert_event=last.event, last_alert_at=utcnow())
        return res

    def _deliver(self, user: dict, a: Alert | None, n: Notification, dry_run: bool, res: Result) -> bool:
        if dry_run:
            res.notifications.append((user["name"], n))
            res.pushed += 1
            return True
        channels = self.channel_factory(user.get("settings", {}))
        if not channels:
            log.warning("user %s has no delivery channel configured", user["name"])
        ok_any = False
        for ch in channels:
            try:
                ch.send(n)
                ok_any = True
                self.db.record_delivery(user["id"], a.id if a else None, a.thread_key if a else None,
                                        ch.name, "sent", snapshot=snapshot(a) if a else None)
            except DeliveryError as e:
                log.error("delivery via %s failed: %s", ch.name, e)
                self.db.record_delivery(user["id"], a.id if a else None, a.thread_key if a else None,
                                        ch.name, "failed", error=str(e))
        if ok_any:
            res.pushed += 1
            self.db.update_heartbeat(last_push_at=utcnow())
            self.db.bump_heartbeat(pushes=1)
        else:
            res.failed += 1
        return ok_any
