"""Rules engine.

A rule says: for these products (event names / kinds / tags), in this scope
(nationwide, or a set of offices, zones, states, counties), apply these text
filters, then push or just log.

Every alert is always archived. Rules only decide whether it also pushes.
An alert that matches a push rule's products and scope but fails its text
filters is logged, not pushed (e.g. "special weather statements from OAX,
but small-hail ones only go to the dashboard").

Rule JSON shape (all keys optional except name):

{
  "name": "Tornado anything, nationwide",
  "enabled": true,
  "events": ["Tornado Warning", "Tornado Watch"],   # exact names, case-insensitive; empty = any
  "exclude_events": ["Special Weather Statement"],  # never these, even if the rest matches
  "kinds": ["Warning"],                              # Emergency/Warning/Watch/Advisory/Statement/...
  "tags_any": ["pds", "emergency"],                 # derived tags; alert needs at least one
  "product_ids": ["CLILNK"],                         # AWIPS IDs; of those types (CLI...), only these
  "scope": {"nationwide": true}                      # or {"offices": ["OAX"], "zones": [...],
                                                     #     "states": ["NE"], "same": ["031109"],
                                                     #     "groups": ["home"],  (saved office groups)
                                                     #     "conus": true}  (lower 48 states + DC)
  "filters": {
    "include_any": ["PDS", "particularly dangerous situation"],   # OR
    "include_all": [],                                            # AND
    "exclude_any": ["patchy fog"],
    "include_regex": [], "exclude_regex": [],
    "case_sensitive": false
  },
  "min_hail_in": 1.0,          # optional hail threshold (inches)
  "min_wind_mph": 70,          # optional wind threshold
  "min_magnitude": 4.5,        # earthquakes only (see below)
  "action": "push",            # push | log
  "priority": 4,               # 1 (min) .. 5 (max), maps to ntfy priority
  "on_update": "significant",  # new_only | significant | any
  "on_cancel": false,
  "fallback": false,           # catch-all: only for alerts no other rule covers
  "label": "Travel",           # optional set name: the Rules page switches a whole set on or off
  "exceptions": [              # parts of the rule that behave differently (see below)
    {"events": ["Frost Advisory"], "offices": ["JAN"], "then": "skip"}
  ],
  "title_template": null, "body_template": null
}

Exceptions carve a part out of a rule without splitting it. Each one says which of the rule's
alerts it is about, and what happens to those instead ("then"):

  "skip"      don't push them (they go to the dashboard, like a text filter's misses)
  "quiet"     push them silently (ntfy priority 2 at most)
  "new_only"  push the first issuance, never the updates

Which alerts: any of "events", "kinds", "offices", "zones", "states", "product_ids", "tags_any" and
"text" (phrases; one must appear). Everything given must fit; within a list, one entry is enough.
"outside_states" is the same for states. "outside_zones" fits an alert that touches none of the zones listed, so
{"events": ["Winter Weather Advisory"], "outside_zones": ["NEZ066", "NEZ067"], "then": "skip"}
keeps that advisory for those two zones only. The first exception that fits an alert applies.

Mutes are the same idea for the whole account (user setting "mutes", not part of a rule): an
alert a mute fits is never pushed, whichever rules cover it. A mute can also name one storm
("thread") and can end by itself ("until"). Emergencies are never muted.

A catch-all rule ("fallback": true) only applies to an alert when no regular
rule's products and scope fit it, e.g. "everything else from OAX goes to the
dashboard" or "everything else from OAX pushes quietly". An alert a regular
rule covers but its text filters stop still counts as covered, so a catch-all
never pushes something a filter was meant to keep off the phone.

Earthquakes (USGS, kind "Earthquake") are kept apart from weather: a quake only
matches a rule that asks for quakes, by naming the Earthquake event or kind,
setting min_magnitude, or giving a "near" scope. And a rule with min_magnitude
or only a "near" scope is an earthquake rule, so weather never matches it, unless the
rule also names weather events or kinds (Earthquake plus Tsunami Warning): then those match
as usual and the magnitude only applies to the quakes. A "near" scope is a list of places,
matched by distance from the quake:

  "scope": {"near": [{"name": "Home", "lat": 40.81, "lon": -96.70, "miles": 150}]}

"conus": true matches anything in the lower 48 states or DC (not Alaska, Hawaii or the
territories): weather by its zones' states, quakes by the state in their place.
"""

from __future__ import annotations

import copy
import re
from dataclasses import dataclass, field
from functools import lru_cache

from .models import Alert, kind_for_event
from .sources.usgs import STATE_CODES, miles_between

VALID_ACTIONS = {"push", "log"}
VALID_ON_UPDATE = {"new_only", "significant", "any"}
VALID_THEN = {"skip", "quiet", "new_only"}
QUIET_PRIORITY = 2      # ntfy "low": no sound or vibration
# What an exception or a mute can be about. Lists: one entry has to fit.
MATCH_LISTS = ("events", "kinds", "offices", "zones", "outside_zones", "states", "outside_states", "product_ids",
               "tags_any", "text")
# USGS seismic event names (sources/usgs.py titles USGS's event type), lowercased.
QUAKE_EVENTS = {"earthquake", "quarry blast", "explosion", "ice quake", "mining explosion",
                "chemical explosion", "rock burst", "landslide", "other event", "sonic boom",
                "induced or triggered event", "experimental explosion", "nuclear explosion"}
# The continental US: the lower 48 states and DC.
CONUS_STATES = frozenset(STATE_CODES - {"AK", "HI", "PR", "VI", "GU", "AS", "MP"}) | {"DC"}


class RuleError(ValueError):
    pass


def _norm_office(o: str) -> str:
    o = o.strip().upper()
    return o[1:] if len(o) == 4 and o[0] in "KP" else o


def product_id(a: Alert) -> str:
    """The alert's AWIPS product ID (PIL), like CLILNK or AFDOAX; "" if it has none."""
    params = a.params or {}
    pid = params.get("awipsId") or params.get("AWIPSidentifier") or ""
    if isinstance(pid, list):
        pid = pid[0] if pid else ""
    return str(pid).strip().upper()


def clean_match(m, what: str, extra: tuple = ()) -> dict:
    """Validate the "which alerts" part of an exception or a mute, and tidy it."""
    if not isinstance(m, dict):
        raise RuleError(f"{what} must be an object")
    unknown = set(m) - set(MATCH_LISTS) - set(extra)
    if unknown:
        raise RuleError(f"{what}: unknown keys {sorted(unknown)}")
    out = {}
    for k in MATCH_LISTS:
        v = m.get(k) or []
        if not isinstance(v, list):
            raise RuleError(f"{what}: {k} must be a list")
        v = [str(x).strip() for x in v if str(x).strip()]
        if k == "offices":
            v = [_norm_office(x) for x in v]
        elif k in ("zones", "outside_zones", "states", "outside_states", "product_ids"):
            v = [x.upper() for x in v]
        if v:
            out[k] = list(dict.fromkeys(v))
    return out


def match_fits(m: dict, a: Alert) -> bool:
    """Does an exception's or a mute's "which alerts" part fit this alert? Empty fits everything."""
    if m.get("events") and a.event.lower() not in {e.lower() for e in m["events"]}:
        return False
    if m.get("kinds") and not {a.kind.lower(), kind_for_event(a.event).lower()} & {k.lower() for k in m["kinds"]}:
        return False
    if m.get("offices"):
        offices = {_norm_office(o) for o in m["offices"]}
        if _norm_office(a.office or "") not in offices and not offices.intersection(a.attn_offices):
            return False
    if m.get("zones") and not {z.upper() for z in m["zones"]}.intersection(a.zones):
        return False
    if m.get("outside_zones") and {z.upper() for z in m["outside_zones"]}.intersection(a.zones):
        return False
    if m.get("states") and not {x.upper() for x in m["states"]}.intersection(a.states):
        return False
    if m.get("outside_states") and {x.upper() for x in m["outside_states"]}.intersection(st.upper() for st in a.states):
        return False
    if m.get("product_ids") and product_id(a) not in {str(x).upper() for x in m["product_ids"]}:
        return False
    if m.get("tags_any") and not a.tag_set & {t.lower() for t in m["tags_any"]}:
        return False
    if m.get("text"):
        hay = a.search_text.casefold()
        if not any(t.casefold() in hay for t in m["text"]):
            return False
    return True


def match_label(m: dict) -> str:
    """A short description of a match: "Frost Advisory from JAN"."""
    bits = []
    what = list(m.get("events") or []) + [f"{k}s" for k in m.get("kinds") or []] + list(m.get("product_ids") or [])
    bits.append(", ".join(what) if what else "anything")
    if m.get("tags_any"):
        bits.append("tagged " + ", ".join(m["tags_any"]))
    if m.get("offices"):
        bits.append("from " + ", ".join(m["offices"]))
    if m.get("states"):
        bits.append("in " + ", ".join(m["states"]))
    if m.get("outside_states"):
        bits.append("outside " + ", ".join(m["outside_states"]))
    if m.get("zones"):
        z = m["zones"]
        bits.append("in " + (", ".join(z) if len(z) <= 3 else f"{len(z)} zones"))
    if m.get("outside_zones"):
        z = m["outside_zones"]
        bits.append("outside " + (", ".join(z) if len(z) <= 3 else f"{len(z)} zones"))
    if m.get("text"):
        bits.append("saying " + " or ".join(repr(t) for t in m["text"]))
    return " ".join(bits)


@lru_cache(maxsize=1024)
def _compile(pattern: str, case_sensitive: bool) -> re.Pattern:
    return re.compile(pattern, 0 if case_sensitive else re.IGNORECASE)


@dataclass
class Rule:
    name: str
    enabled: bool = True
    events: list[str] = field(default_factory=list)
    exclude_events: list[str] = field(default_factory=list)
    kinds: list[str] = field(default_factory=list)
    tags_any: list[str] = field(default_factory=list)
    product_ids: list[str] = field(default_factory=list)
    scope: dict = field(default_factory=lambda: {"nationwide": True})
    filters: dict = field(default_factory=dict)
    min_hail_in: float | None = None
    min_wind_mph: int | None = None
    min_magnitude: float | None = None
    action: str = "push"
    priority: int = 3
    on_update: str = "significant"
    on_cancel: bool = False
    fallback: bool = False
    label: str = ""
    exceptions: list = field(default_factory=list)
    title_template: str | None = None
    body_template: str | None = None
    id: int | None = None

    # Offices from the saved groups the scope names; filled in by load_rules, never saved.
    group_offices = frozenset()
    # Catch-all only: the regular rules it yields to, when testing it on its own. Never saved.
    others: tuple = ()

    @classmethod
    def from_dict(cls, d: dict) -> "Rule":
        known = set(cls.__dataclass_fields__)
        unknown = set(d) - known
        if unknown:
            raise RuleError(f"rule {d.get('name')!r}: unknown keys {sorted(unknown)}")
        r = cls(**d)
        r.validate()
        return r

    def validate(self) -> None:
        if not self.name:
            raise RuleError("rule needs a name")
        if self.action not in VALID_ACTIONS:
            raise RuleError(f"{self.name}: action must be one of {sorted(VALID_ACTIONS)}")
        if self.on_update not in VALID_ON_UPDATE:
            raise RuleError(f"{self.name}: on_update must be one of {sorted(VALID_ON_UPDATE)}")
        if not 1 <= int(self.priority) <= 5:
            raise RuleError(f"{self.name}: priority must be 1..5")
        if not isinstance(self.scope, dict):
            raise RuleError(f"{self.name}: scope must be an object")
        for key in ("product_ids", "exclude_events", "exceptions"):
            if not isinstance(getattr(self, key), list):
                raise RuleError(f"{self.name}: {key} must be a list")
        self.label = str(self.label or "").strip()
        cleaned = []
        for i, x in enumerate(self.exceptions, 1):
            what = f"{self.name}: exception {i}"
            m = clean_match(x, what, extra=("then",))
            if not m:
                raise RuleError(f"{what} needs to say which alerts it is about")
            then = str(x.get("then") or "skip")
            if then not in VALID_THEN:
                raise RuleError(f"{what}: then must be one of {sorted(VALID_THEN)}")
            cleaned.append({**m, "then": then})
        self.exceptions = cleaned
        for key in ("offices", "zones", "states", "same", "groups", "near"):
            if not isinstance(self.scope.get(key, []), list):
                raise RuleError(f"{self.name}: scope {key} must be a list")
        for p in self.scope.get("near", []):
            try:
                lat, lon, miles = float(p["lat"]), float(p["lon"]), float(p["miles"])
            except (TypeError, KeyError, ValueError) as e:
                raise RuleError(f"{self.name}: each near place needs lat, lon and miles") from e
            if not (-90 <= lat <= 90 and -180 <= lon <= 180 and miles > 0):
                raise RuleError(f"{self.name}: near place {p.get('name') or ''} is out of range")
        if self.min_magnitude is not None:
            try:
                self.min_magnitude = float(self.min_magnitude)
            except (TypeError, ValueError) as e:
                raise RuleError(f"{self.name}: min_magnitude must be a number") from e
        cs = bool(self.filters.get("case_sensitive", False))
        for key in ("include_regex", "exclude_regex"):
            for pat in self.filters.get(key, []):
                try:
                    _compile(pat, cs)
                except re.error as e:
                    raise RuleError(f"{self.name}: bad regex {pat!r}: {e}") from e

    # ---- matching ------------------------------------------------------
    @property
    def wants_quakes(self) -> bool:
        """Asks for earthquakes: names the event or kind, sets a magnitude, or has a near scope."""
        return ("earthquake" in {e.lower() for e in self.events} or "earthquake" in {k.lower() for k in self.kinds}
                or self.min_magnitude is not None or bool((self.scope or {}).get("near")))

    @property
    def names_weather(self) -> bool:
        """Names an event or kind that isn't seismic, like Tsunami Warning next to Earthquake."""
        return (any(e.lower() not in QUAKE_EVENTS for e in self.events)
                or any(k.lower() != "earthquake" for k in self.kinds))

    @property
    def quakes_only(self) -> bool:
        """An earthquake rule: a magnitude threshold, or a near scope and no other places.

        Unless it also names weather events or kinds: then those match as usual and the
        magnitude only applies to quakes."""
        if self.names_weather:
            return False
        s = self.scope or {}
        other = s.get("nationwide") or s.get("conus") or any(s.get(k) for k in ("offices", "zones", "states", "same", "groups"))
        return self.min_magnitude is not None or (bool(s.get("near")) and not other)

    def matches_product(self, a: Alert) -> bool:
        if a.kind == "Earthquake":
            if not self.wants_quakes:
                return False
        elif self.quakes_only:
            return False
        if self.events and a.event.lower() not in {e.lower() for e in self.events}:
            return False
        if self.exclude_events and a.event.lower() in {e.lower() for e in self.exclude_events}:
            return False
        if self.kinds:
            # An emergency is still a warning: "Tornado Warning" tagged emergency matches both kinds.
            alert_kinds = {a.kind.lower(), kind_for_event(a.event).lower()}
            if not alert_kinds & {k.lower() for k in self.kinds}:
                return False
        if self.tags_any and not (a.tag_set & {t.lower() for t in self.tags_any}):
            return False
        if self.product_ids:
            # Narrows only the product types it names: CLILNK keeps CLILNK out of all CLI reports,
            # and everything else the rule matches (warnings, AFDs, ...) is left alone.
            wanted = {str(p).strip().upper() for p in self.product_ids if str(p).strip()}
            pid = product_id(a)
            if len(pid) >= 4 and pid[:3] in {w[:3] for w in wanted} and pid not in wanted:
                return False
        return True

    def matches_scope(self, a: Alert) -> bool:
        s = self.scope or {}
        if s.get("nationwide"):
            return True
        offices = {_norm_office(o) for o in s.get("offices", [])} | self.group_offices
        if offices and (a.office.upper() in offices or offices.intersection(a.attn_offices)):
            return True
        zones = {z.upper() for z in s.get("zones", [])}
        if zones and zones.intersection(a.zones):
            return True
        states = {st.upper() for st in s.get("states", [])}
        if states and states.intersection(a.states):
            return True
        same = {str(x).zfill(6) for x in s.get("same", [])}
        if same and same.intersection(a.same):
            return True
        if s.get("conus") and CONUS_STATES.intersection(st.upper() for st in a.states):
            return True
        near = s.get("near") or []
        if near and a.kind == "Earthquake":
            lat, lon = (a.params or {}).get("lat"), (a.params or {}).get("lon")
            if lat is not None and lon is not None and any(
                    miles_between(float(p["lat"]), float(p["lon"]), lat, lon) <= float(p["miles"]) for p in near):
                return True
        return False

    def exception_for(self, a: Alert) -> dict | None:
        """The first of the rule's exceptions that fits the alert."""
        for x in self.exceptions:
            if match_fits(x, a):
                return x
        return None

    def passes_filters(self, a: Alert) -> tuple[bool, str]:
        f = self.filters or {}
        cs = bool(f.get("case_sensitive", False))
        text = a.search_text
        hay = text if cs else text.casefold()

        def has(term: str) -> bool:
            return (term if cs else term.casefold()) in hay

        inc_any = f.get("include_any") or []
        if inc_any and not any(has(t) for t in inc_any):
            return False, "no include_any term matched"
        inc_all = f.get("include_all") or []
        missing = [t for t in inc_all if not has(t)]
        if missing:
            return False, f"missing include_all term {missing[0]!r}"
        for t in f.get("exclude_any") or []:
            if has(t):
                return False, f"excluded by {t!r}"
        inc_re = f.get("include_regex") or []
        if inc_re and not any(_compile(p, cs).search(text) for p in inc_re):
            return False, "no include_regex matched"
        for p in f.get("exclude_regex") or []:
            if _compile(p, cs).search(text):
                return False, f"excluded by regex {p!r}"
        if self.min_hail_in is not None and (a.hail_in or 0) < float(self.min_hail_in):
            return False, f"hail below {self.min_hail_in} in"
        if self.min_wind_mph is not None and (a.wind_mph or 0) < int(self.min_wind_mph):
            return False, f"wind below {self.min_wind_mph} mph"
        if self.min_magnitude is not None and a.kind == "Earthquake":
            mag = (a.params or {}).get("mag")
            if mag is None or float(mag) < float(self.min_magnitude):
                return False, f"magnitude below {self.min_magnitude:g}"
        return True, ""


@dataclass
class Decision:
    action: str                       # push | log
    reason: str = ""
    push_rules: list[Rule] = field(default_factory=list)
    matched: list[str] = field(default_factory=list)

    # Rule name -> "quiet" or "new_only", for the push rules an exception changed for this alert.
    changed: dict = field(default_factory=dict)

    def _priority(self, r: Rule) -> int:
        return min(r.priority, QUIET_PRIORITY) if self.changed.get(r.name) == "quiet" else r.priority

    @property
    def priority(self) -> int:
        return max((self._priority(r) for r in self.push_rules), default=3)

    @property
    def lead_rule(self) -> Rule | None:
        """The highest-priority push rule; its templates and update policy win."""
        return max(self.push_rules, key=self._priority, default=None)

    @property
    def on_update(self) -> str:
        lead = self.lead_rule
        if lead is None:
            return "significant"
        return "new_only" if self.changed.get(lead.name) == "new_only" else lead.on_update


def load_rules(rule_dicts: list[dict], groups: dict[str, list[str]] | None = None) -> list[Rule]:
    """Rules from their JSON. `groups` is the user's saved office groups ({"home": ["OAX", ...]})."""
    rules = [Rule.from_dict(d) for d in rule_dicts]
    for r in rules:
        names = (r.scope or {}).get("groups") or []
        if names and groups:
            r.group_offices = frozenset(_norm_office(o) for n in names for o in groups.get(n, []))
    return rules


def clean_groups(raw) -> dict[str, list[str]]:
    """Validate saved office groups from the dashboard: {name: [office codes]}."""
    if not isinstance(raw, dict):
        raise RuleError("office groups must be an object")
    out: dict[str, list[str]] = {}
    for name, offices in raw.items():
        name = str(name).strip()
        if not name or not isinstance(offices, list):
            raise RuleError(f"office group {name!r} needs a name and a list of offices")
        out[name] = sorted({_norm_office(str(o)) for o in offices if str(o).strip()})
    return out


def clean_mutes(raw, now: str | None = None) -> list[dict]:
    """Validate the account's mutes and drop the ones whose time is up.

    Each: a match (see clean_match) and/or "thread" (one storm's thread key), plus optional "until"
    (UTC, ISO), "note" and "id"."""
    if not isinstance(raw, list):
        raise RuleError("mutes must be a list")
    out = []
    for i, m in enumerate(raw, 1):
        what = f"mute {i}"
        d = clean_match(m, what, extra=("thread", "until", "note", "id", "created"))
        for k in ("thread", "until", "note", "id", "created"):
            if m.get(k):
                d[k] = str(m[k])[:300]
        if not any(k in d for k in MATCH_LISTS) and not d.get("thread"):
            raise RuleError(f"{what} needs to say what it mutes")
        if d.get("until") and now and d["until"] <= now:
            continue
        out.append(d)
    return out


def mute_for(alert: Alert, mutes: list[dict] | None, now: str | None = None) -> dict | None:
    """The mute that keeps this alert off the phone, if any. Emergencies are never muted."""
    if not mutes or "emergency" in alert.tag_set:
        return None
    for m in mutes:
        if m.get("until") and now and m["until"] <= now:
            continue
        if m.get("thread") and m["thread"] != (alert.thread_key or ""):
            continue
        if match_fits(m, alert):
            return m
    return None


def mute_label(m: dict) -> str:
    if m.get("thread") and not any(k in m for k in MATCH_LISTS):
        return m.get("note") or "this storm"
    return match_label(m)


def covering(alert: Alert, rules: list[Rule]) -> list[Rule]:
    """The turned-on rules whose products and scope fit the alert (filters not checked yet).

    Catch-all rules are only included when no regular rule fits."""
    fits = [r for r in rules if r.enabled and r.matches_product(alert) and r.matches_scope(alert)]
    regular = [r for r in fits if not r.fallback]
    return regular or fits


def evaluate(alert: Alert, rules: list[Rule], mutes: list[dict] | None = None, now: str | None = None) -> Decision:
    push: list[Rule] = []
    matched: list[str] = []
    reasons: list[str] = []
    changed: dict = {}
    for r in covering(alert, rules):
        ok, why = r.passes_filters(alert)
        if not ok:
            reasons.append(f"{r.name}: {why}")
            continue
        x = r.exception_for(alert) if r.action == "push" else None
        if x and x["then"] == "skip":
            reasons.append(f"{r.name}: except {match_label(x)}")
            continue
        matched.append(r.name)
        if r.action == "push":
            push.append(r)
            if x:
                changed[r.name] = x["then"]
    if push:
        m = mute_for(alert, mutes, now)
        if m:
            return Decision("log", "muted: " + mute_label(m), [], matched)
        return Decision("push", "matched " + ", ".join(x.name for x in push), push, matched, changed)
    if matched:
        return Decision("log", "log-only rule: " + ", ".join(matched), [], matched)
    return Decision("log", "; ".join(reasons) or "no rule matched", [], matched)


# ---- "Remove from my alerts" -------------------------------------------------
# From an opened alert, take it out of the rule that pushes it: drop its event type from the rule
# (or, for a rule that lists several offices, drop its office). The rest of the rule keeps working.

def pushing_rules(alert: Alert, rules: list[Rule]) -> list[Rule]:
    """The turned-on push rules that would push this alert now (scope, products and filters)."""
    return [r for r in covering(alert, rules) if r.action == "push" and r.passes_filters(alert)[0]
            and (r.exception_for(alert) or {}).get("then") != "skip"]


def _scope_entries(scope: dict) -> int:
    return (sum(len(scope.get(k) or []) for k in ("offices", "groups", "zones", "states", "same"))
            + bool(scope.get("conus")))


def removal_options(alert: Alert, rule_dicts: list[dict], groups: dict | None = None) -> list[dict]:
    """For each rule that pushes the alert: what removing it would do.

    `index` is the rule's place in rule_dicts (the user's full list, in order), so the dashboard can
    name exactly which one to change even when two rules share a name."""
    rules = load_rules([{k: v for k, v in d.items() if k != "id"} for d in rule_dicts], groups)
    out = []
    for r in pushing_rules(alert, rules):
        i = rules.index(r)
        ev = alert.event.lower()
        rest = [e for e in r.events if e.lower() != ev]
        opts = {"index": i, "name": r.name, "event": alert.event,
                # The event is all the rule covers, so taking it out turns the rule off.
                "turns_off": bool(r.events) and not rest, "office": None,
                # An exception already softens it here ("quiet" or "new_only").
                "now": (r.exception_for(alert) or {}).get("then"),
                # It covers more than this alert's office, so "this type from this office" is narrower.
                "multi": bool((r.scope or {}).get("nationwide")) or _scope_entries(r.scope or {}) > 1}
        s = r.scope or {}
        office = _norm_office(alert.office or "")
        offices = {_norm_office(o) for o in s.get("offices") or []}
        if office and not s.get("nationwide") and office in offices and _scope_entries(s) > 1:
            opts["office"] = office
        out.append(opts)
    return out


def removal_exception(alert: Alert, how: str, then: str = "skip", text: str = "") -> dict:
    """The exception (or mute) that `how` means for this alert."""
    office = _norm_office(alert.office or "")
    if how == "event":
        m = {"events": [alert.event]}
    elif how == "event_office":
        if not office:
            raise RuleError("This alert has no office.")
        m = {"events": [alert.event], "offices": [office]}
    elif how == "event_zones":
        if not alert.zones:
            raise RuleError("This alert has no zones.")
        m = {"events": [alert.event], "zones": sorted(alert.zones)}
    elif how == "product":
        pid = product_id(alert)
        if not pid:
            raise RuleError("This alert has no product ID.")
        m = {"product_ids": [pid]}
    elif how == "phrase":
        text = (text or "").strip()
        if len(text) < 3:
            raise RuleError("Type at least three letters of the phrase.")
        if text.casefold() not in alert.search_text.casefold():
            raise RuleError("That phrase isn't in this alert.")
        m = {"events": [alert.event], "text": [text]}
    else:
        raise RuleError("unknown choice")
    if then not in VALID_THEN:
        raise RuleError(f"then must be one of {sorted(VALID_THEN)}")
    return {**m, "then": then}


def apply_removal(rule_dicts: list[dict], alert: Alert, index: int, how: str,
                  groups: dict | None = None, then: str = "skip", text: str = "") -> tuple[list[dict], str, list[str]]:
    """Take the alert out of rule `index`. Returns (new rule list, what changed, rules still pushing it).

    how: "event" drops the alert's event from the rule (or adds it to exclude_events when the rule
    matches any event); "office" drops the alert's office from the rule's offices. The rest add an
    exception to the rule and leave everything else in it alone: "event_office" (this event from
    this office), "event_zones" (this event in this alert's zones), "product" (this exact product,
    like CLILNK) and "phrase" (this event when its text has `text`). `then` says what happens to
    those: "skip" (default), "quiet" or "new_only"."""
    if not 0 <= index < len(rule_dicts):
        raise RuleError("That rule isn't there any more. Reload and try again.")
    new = [{k: v for k, v in d.items() if k != "id"} for d in rule_dicts]
    d = copy.deepcopy(new[index])
    ev = alert.event
    if how == "event" and then == "skip":
        evs = list(d.get("events") or [])
        if evs:
            rest = [e for e in evs if e.lower() != ev.lower()]
            if rest:
                d["events"], change = rest, "removed"
            else:
                d["enabled"], change = False, "turned_off"
        else:
            ex = list(d.get("exclude_events") or [])
            if ev.lower() not in {e.lower() for e in ex}:
                ex.append(ev)
            d["exclude_events"], change = ex, "excluded"
    elif how == "office":
        scope = dict(d.get("scope") or {})
        office = _norm_office(alert.office or "")
        rest = [o for o in scope.get("offices") or [] if _norm_office(o) != office]
        if not office or len(rest) == len(scope.get("offices") or []):
            raise RuleError(f"{d.get('name')} doesn't list {alert.office}.")
        scope["offices"] = rest
        d["scope"], change = scope, "office_removed"
        if not _scope_entries(scope):
            d["enabled"], change = False, "turned_off"
    else:
        x = removal_exception(alert, how, then, text)
        key = lambda e: {k: v for k, v in e.items() if k != "then"}
        # One exception per set of alerts: choosing again replaces what was chosen before. It goes
        # first, because the first exception that fits an alert is the one that applies.
        d["exceptions"] = [x] + [e for e in d.get("exceptions") or [] if key(e) != key(x)]
        change = "exception"
    new[index] = d
    still = [r.name for r in pushing_rules(alert, load_rules(new, groups))]
    return new, change, still
