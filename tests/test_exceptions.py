"""Exceptions inside a rule, account-wide mutes, and the choices on "Remove from my alerts"."""
import pytest
from fixtures import by_id, feature

from stormify.engine import Engine
from stormify.rules import (RuleError, apply_removal, clean_mutes, evaluate, load_rules, mute_for,
                            removal_options)
from stormify.sources.nws import parse_collection, parse_feature


def alert(short):
    return parse_feature(by_id(short))


def rules(*dicts):
    return load_rules([dict(d) for d in dicts])


OAX = {"name": "OAX all", "scope": {"offices": ["OAX", "GID"]}, "priority": 4, "on_update": "any"}


def test_a_skip_exception_keeps_part_of_a_rule_off_the_phone():
    rs = rules({**OAX, "exceptions": [{"events": ["Winter Weather Advisory"], "offices": ["OAX"], "then": "skip"}]})
    d = evaluate(alert("wwy1"), rs)
    assert d.action == "log" and "except Winter Weather Advisory from OAX" in d.reason
    assert evaluate(alert("tor1"), rs).action == "push"          # the rest of the rule is untouched
    # Another office's advisory isn't the exception's business.
    rs = rules({**OAX, "exceptions": [{"events": ["Winter Weather Advisory"], "offices": ["GID"]}]})
    assert evaluate(alert("wwy1"), rs).action == "push"


def test_a_skipped_alert_still_counts_as_covered_so_a_catch_all_leaves_it():
    rs = rules({**OAX, "exceptions": [{"events": ["Winter Weather Advisory"]}]},
               {"name": "rest", "scope": {"offices": ["OAX"]}, "fallback": True})
    assert evaluate(alert("wwy1"), rs).action == "log"


def test_quiet_and_new_only_exceptions_change_how_it_pushes():
    rs = rules({**OAX, "exceptions": [{"events": ["Winter Weather Advisory"], "then": "quiet"},
                                      {"events": ["Tornado Warning"], "then": "new_only"}]})
    d = evaluate(alert("wwy1"), rs)
    assert d.action == "push" and d.priority == 2 and d.on_update == "any"
    d = evaluate(alert("tor1"), rs)
    assert d.priority == 4 and d.on_update == "new_only"
    # A second rule that pushes it normally wins: quiet only quiets the rule it is in.
    rs = rules(rs[0].__dict__ | {"id": None}, {"name": "loud", "kinds": ["Advisory"], "scope": {"offices": ["OAX"]}, "priority": 3})
    assert evaluate(alert("wwy1"), rs).priority == 3


def test_exceptions_by_zone_product_and_phrase():
    a = alert("wwy1")
    zone = sorted(a.zones)[0]
    assert evaluate(a, rules({**OAX, "exceptions": [{"zones": [zone]}]})).action == "log"
    assert evaluate(a, rules({**OAX, "exceptions": [{"zones": ["XXZ999"]}]})).action == "push"
    # "Only for these zones": skip the advisory unless it touches one of them.
    keep = {"events": ["Winter Weather Advisory"], "outside_zones": [zone]}
    assert evaluate(a, rules({**OAX, "exceptions": [keep]})).action == "push"
    assert evaluate(a, rules({**OAX, "exceptions": [{**keep, "outside_zones": ["XXZ999"]}]})).action == "log"
    sps = alert("sps1")
    assert evaluate(sps, rules({**OAX, "exceptions": [{"product_ids": ["spsoax"]}]})).action == "log"
    assert evaluate(sps, rules({**OAX, "exceptions": [{"product_ids": ["SPSGID"]}]})).action == "push"
    word = sps.search_text.split()[3]
    assert evaluate(sps, rules({**OAX, "exceptions": [{"text": [word.upper()]}]})).action == "log"
    assert evaluate(sps, rules({**OAX, "exceptions": [{"text": ["no such phrase anywhere"]}]})).action == "push"


def test_bad_exceptions_are_refused():
    for bad in ([{"then": "skip"}], [{"events": ["X"], "then": "louder"}], [{"event": ["X"]}], ["x"], {"events": ["X"]}):
        with pytest.raises(RuleError):
            rules({**OAX, "exceptions": bad})


def test_mutes_stop_every_rule_but_never_an_emergency():
    rs = rules(OAX, {"name": "tornadoes", "events": ["Tornado Warning"], "scope": {"nationwide": True}})
    mutes = clean_mutes([{"events": ["tornado warning"], "offices": ["KOAX"]}])
    d = evaluate(alert("tor1"), rs, mutes)
    assert d.action == "log" and d.reason == "muted: tornado warning from OAX"
    assert evaluate(alert("wwy1"), rs, mutes).action == "push"
    emergency = alert("tor2")
    assert "emergency" in emergency.tag_set
    assert evaluate(emergency, rs, clean_mutes([{"events": ["Tornado Warning"]}])).action == "push"


def test_a_snooze_ends_and_a_storm_mute_is_only_that_storm():
    a = alert("tor1")
    m = [{"events": ["Tornado Warning"], "until": "2026-06-02T00:00:00Z"}]
    assert mute_for(a, m, "2026-06-01T23:00:00Z") and not mute_for(a, m, "2026-06-02T00:00:01Z")
    assert clean_mutes(m, "2026-06-03T00:00:00Z") == []          # cleaned out once it's over
    assert mute_for(a, [{"thread": a.thread_key}]) and not mute_for(a, [{"thread": "another storm"}])
    with pytest.raises(RuleError):
        clean_mutes([{"note": "mutes nothing"}])


def test_engine_honors_mutes_quiet_and_new_only(db, cfg, channels, sent):
    u = db.get_user(name="alex")
    db.replace_rules(u["id"], [{**OAX, "exceptions": [{"events": ["Winter Weather Advisory"], "then": "quiet"},
                                                     {"events": ["Tornado Warning"], "then": "new_only"}]}])
    eng = Engine(db, cfg, channel_factory=channels)
    eng.process(parse_collection({"features": [by_id("wwy1"), by_id("tor1")]}))
    assert sorted(n.priority for n in sent) == [2, 4]
    update = feature("tor1u", "Tornado Warning", office_vtec="KOAX", phen="TO", sig="W", etn="0012", action="CON",
                     message_type="Update", sent="2026-06-01T17:55:00-05:00", references=("tor1",),
                     description="...TORNADO EMERGENCY for nobody... a bigger tornado")
    eng.process(parse_collection({"features": [update]}))
    assert len(sent) == 2                                        # rule says every update; the exception says first only
    s = dict(u["settings"], mutes=[{"events": ["Special Weather Statement"]}])
    db.update_settings(u["id"], s)
    eng.process(parse_collection({"features": [by_id("sps1")]}))
    assert len(sent) == 2
    row = db.conn.execute("SELECT action, reason FROM decisions WHERE alert_id=?", (parse_feature(by_id("sps1")).id,)).fetchone()
    assert tuple(row) == ("log", "muted: Special Weather Statement")


def test_removal_can_add_an_exception_instead_of_cutting_the_rule():
    rs = [dict(OAX)]
    a = alert("wwy1")
    assert removal_options(a, rs)[0]["multi"] is True
    new, change, still = apply_removal(rs, a, 0, "event_office")
    assert change == "exception" and still == []
    assert new[0]["exceptions"] == [{"events": ["Winter Weather Advisory"], "offices": ["OAX"], "then": "skip"}]
    assert "exclude_events" not in new[0] and removal_options(alert("tor1"), new)
    # Choosing again for the same alerts replaces the earlier choice.
    new, change, still = apply_removal(new, a, 0, "event_office", then="quiet")
    assert [x["then"] for x in new[0]["exceptions"]] == ["quiet"] and still == ["OAX all"]
    assert removal_options(a, new)[0]["now"] == "quiet"
    new, _, _ = apply_removal(rs, a, 0, "event", then="new_only")
    assert new[0]["exceptions"] == [{"events": ["Winter Weather Advisory"], "then": "new_only"}]
    new, _, _ = apply_removal(rs, a, 0, "event_zones")
    assert new[0]["exceptions"][0]["zones"] == sorted(a.zones)
    with pytest.raises(RuleError):
        apply_removal(rs, a, 0, "phrase", text="words that are not in it")
    with pytest.raises(RuleError):
        apply_removal(rs, a, 0, "product")                       # a warning has no product ID here


def test_old_rules_load_and_decide_exactly_as_before():
    old = [{"name": "plain", "kinds": ["Warning"], "scope": {"offices": ["OAX"]}, "exclude_events": ["Flood Warning"]}]
    r = load_rules(old)[0]
    assert r.exceptions == [] and r.label == ""
    d = evaluate(alert("tor1"), [r])
    assert d.action == "push" and d.changed == {} and d.on_update == "significant" and d.priority == 3


CANCEL_SEL = """000
WWUS20 KWNS 231904
SEL9  
SPC WW 231903
LAZ000-MSZ000-CWZ000-231900-

URGENT - IMMEDIATE BROADCAST REQUESTED
TORNADO WATCH - NUMBER 739 
NWS STORM PREDICTION CENTER NORMAN OK 
103 PM CST WED DEC 23 2026

THE NWS STORM PREDICTION CENTER HAS CANCELLED 
TORNADO WATCH NUMBER 739 ISSUED AT 635 AM CST FOR PORTIONS OF

         LOUISIANA
         MISSISSIPPI
         COASTAL WATERS"""


def test_cancelled_watch_text_is_tagged_and_can_be_skipped_outside_a_state():
    from stormify.sources.nws_products import parse_product
    doc = lambda text, n: {"@id": f"https://api.weather.gov/products/{n}", "productCode": "SEL", "productName": "Severe Local Storm Watch",
                           "issuingOffice": "KWNS", "issuanceTime": "2026-12-23T19:04:00+00:00", "productText": text}
    gone = parse_product(doc(CANCEL_SEL, 1))
    assert gone.event == "SPC Watch Text" and gone.tags == ["cancelled"] and gone.states == ["LA", "MS"]
    assert gone.nws_headline == "Cancelled: Tornado Watch Number 739"
    here = parse_product(doc(CANCEL_SEL.replace("LAZ000-MSZ000-CWZ000", "NEZ000-KSZ000"), 2))
    new = parse_product(doc(CANCEL_SEL.replace("HAS CANCELLED", "has issued a"), 3))
    assert here.states == ["NE", "KS"] and new.tags == []
    rs = rules({"name": "national", "events": ["SPC Watch Text"], "scope": {"nationwide": True}, "exceptions": [
        {"events": ["SPC Watch Text"], "tags_any": ["cancelled"], "outside_states": ["ne"], "then": "skip"}]})
    d = evaluate(gone, rs)
    assert d.action == "log" and "outside NE" in d.reason
    assert evaluate(here, rs).action == "push" and evaluate(new, rs).action == "push"
