import pytest
from fixtures import by_id

from stormify.cli import example_rules
from stormify.rules import Rule, RuleError, evaluate, load_rules
from stormify.sources.nws import parse_feature


def alert(short):
    return parse_feature(by_id(short))


def rule(**kw):
    kw.setdefault("name", "t")
    return Rule.from_dict(kw)


def test_example_rules_are_valid():
    assert len(load_rules(example_rules())) >= 5
    for name in ("quake", "space", "spc", "tropical"):
        assert load_rules(example_rules(name))


def test_event_names_case_insensitive():
    assert rule(events=["tornado warning"]).matches_product(alert("tor1"))
    assert not rule(events=["Tornado Watch"]).matches_product(alert("tor1"))


def test_kinds_and_emergency_counts_as_warning():
    assert rule(kinds=["Warning"]).matches_product(alert("tor2"))
    assert rule(kinds=["Emergency"]).matches_product(alert("tor2"))
    assert not rule(kinds=["Watch"]).matches_product(alert("tor2"))


def test_tags_any():
    assert rule(tags_any=["emergency"]).matches_product(alert("tor2"))
    assert not rule(tags_any=["emergency"]).matches_product(alert("tor1"))


@pytest.mark.parametrize("scope,expected", [
    ({"nationwide": True}, True),
    ({"offices": ["OAX"]}, True),
    ({"offices": ["KOAX"]}, True),
    ({"offices": ["LZK"]}, False),
    ({"zones": ["nec109"]}, True),
    ({"states": ["NE"]}, True),
    ({"states": ["TX"]}, False),
    ({"same": ["31109"]}, True),
    ({}, False),
])
def test_scope(scope, expected):
    assert rule(scope=scope).matches_scope(alert("tor1")) is expected


def test_include_any_or():
    r = rule(filters={"include_any": ["tornado emergency", "nonsense"]})
    assert r.passes_filters(alert("tor2"))[0]
    assert not r.passes_filters(alert("tor1"))[0]


def test_include_all_and():
    r = rule(filters={"include_all": ["tornado emergency", "particularly dangerous"]})
    assert r.passes_filters(alert("tor2"))[0]
    r2 = rule(filters={"include_all": ["tornado emergency", "nonsense"]})
    ok, why = r2.passes_filters(alert("tor2"))
    assert not ok and "nonsense" in why


def test_exclude_any():
    r = rule(filters={"exclude_any": ["gusty winds"]})
    assert not r.passes_filters(alert("sps1"))[0]
    assert r.passes_filters(alert("sps2"))[0]


def test_case_sensitive_toggle():
    assert rule(filters={"include_any": ["PEA SIZE"]}).passes_filters(alert("sps1"))[0]
    assert not rule(filters={"include_any": ["PEA SIZE"], "case_sensitive": True}).passes_filters(alert("sps1"))[0]


def test_regex_include_and_exclude():
    assert rule(filters={"include_regex": [r"\bhalf\s+dollar\b"]}).passes_filters(alert("sps2"))[0]
    assert not rule(filters={"exclude_regex": [r"gusty\s+winds?"]}).passes_filters(alert("sps1"))[0]


def test_hail_and_wind_thresholds():
    assert rule(min_hail_in=2).passes_filters(alert("svr1"))[0]
    assert not rule(min_hail_in=2).passes_filters(alert("svr2"))[0]
    assert rule(min_wind_mph=75).passes_filters(alert("svr1"))[0]
    assert not rule(min_wind_mph=75).passes_filters(alert("svr2"))[0]


def test_bad_regex_rejected():
    with pytest.raises(RuleError):
        rule(filters={"include_regex": ["(unclosed"]})


def test_unknown_key_rejected():
    with pytest.raises(RuleError):
        Rule.from_dict({"name": "x", "bogus": 1})


def test_bad_action_rejected():
    with pytest.raises(RuleError):
        rule(action="shout")


def test_filter_fail_means_log_not_push():
    rules = [rule(events=["Special Weather Statement"], scope={"offices": ["OAX"]},
                  filters={"exclude_any": ["gusty winds"]})]
    d = evaluate(alert("sps1"), rules)
    assert d.action == "log" and "gusty winds" in d.reason
    assert evaluate(alert("sps2"), rules).action == "push"


def test_log_only_rule():
    d = evaluate(alert("wwy1"), load_rules(example_rules()))
    assert d.action == "log" and d.matched


def test_priority_takes_highest():
    rules = [rule(name="a", priority=2), rule(name="b", priority=5)]
    d = evaluate(alert("tor1"), rules)
    assert d.priority == 5 and d.lead_rule.name == "b"


def test_scope_groups_follow_the_saved_group():
    from stormify.rules import clean_groups
    a = alert("tor1")  # OAX
    rules = load_rules([{"name": "home", "scope": {"groups": ["home"]}}], {"home": ["koax", "GID"]})
    assert rules[0].matches_scope(a)
    assert not load_rules([{"name": "home", "scope": {"groups": ["home"]}}], {"home": ["GID"]})[0].matches_scope(a)
    assert not load_rules([{"name": "home", "scope": {"groups": ["gone"]}}], {})[0].matches_scope(a)
    assert clean_groups({" home ": ["oax", "KGID", "oax"]}) == {"home": ["GID", "OAX"]}
    with pytest.raises(RuleError):
        clean_groups({"x": "OAX"})
    with pytest.raises(RuleError):
        Rule.from_dict({"name": "bad", "scope": {"offices": "OAX"}})


def test_product_ids():
    from stormify.models import Alert

    def product(pil):
        return Alert(id=pil, source="nws-product", event="Climatological Report (Daily)",
                     office="OAX", kind="Product", params={"awipsId": pil})

    r = rule(events=["Climatological Report (Daily)"], product_ids=["clilnk"], scope={"offices": ["OAX"]})
    assert r.matches_product(product("CLILNK"))
    assert not r.matches_product(product("CLIOMA"))
    # Other product types on the same rule are untouched.
    assert rule(product_ids=["CLILNK"]).matches_product(alert("tor1"))
    assert rule(product_ids=["CLILNK"]).matches_product(product("AFDOAX"))
    assert rule(product_ids=["CLILNK", "CLMLNK"]).matches_product(product("CLMLNK"))
    assert not rule(product_ids=["CLILNK", "CLMLNK"]).matches_product(product("CLMOMA"))
    assert rule(product_ids=[]).matches_product(product("CLIOMA"))
    with pytest.raises(RuleError):
        rule(product_ids="CLILNK")


def test_catch_all_only_gets_what_other_rules_leave():
    rules = load_rules([
        {"name": "OAX warnings", "kinds": ["Warning"], "scope": {"offices": ["OAX"]}},
        {"name": "Fog statements stay quiet", "events": ["Special Weather Statement"],
         "scope": {"offices": ["OAX"]}, "filters": {"exclude_any": ["fog"]}},
        {"name": "Everything else from OAX", "scope": {"offices": ["OAX"]}, "action": "log", "fallback": True},
    ])
    d = evaluate(alert("tor1"), rules)
    assert d.action == "push" and d.matched == ["OAX warnings"]
    d = evaluate(alert("wwy1"), rules)
    assert d.action == "log" and d.matched == ["Everything else from OAX"]
    # Outside OAX: nothing covers it, the catch-all included.
    assert evaluate(alert("svr1"), rules).matched == []


def test_catch_all_leaves_alerts_a_filter_stopped():
    rules = load_rules([
        {"name": "OAX SPS", "events": ["Special Weather Statement"], "scope": {"offices": ["OAX"]},
         "filters": {"include_any": ["no such phrase"]}},
        {"name": "Rest of OAX, quietly", "scope": {"offices": ["OAX"]}, "priority": 1, "fallback": True},
    ])
    d = evaluate(alert("sps1"), rules)
    assert d.action == "log" and d.matched == [] and "no include_any" in d.reason
    # A turned-off rule doesn't count, so the catch-all takes it.
    rules[0].enabled = False
    d = evaluate(alert("sps1"), rules)
    assert d.action == "push" and d.matched == ["Rest of OAX, quietly"] and d.priority == 1


# ---- exclude_events and "Remove from my alerts" ------------------------------------
from stormify.rules import apply_removal, removal_options  # noqa: E402


def test_exclude_events():
    r = rule(scope={"offices": ["OAX"]}, exclude_events=["tornado warning"])
    assert not r.matches_product(alert("tor1"))
    assert r.matches_product(alert("wwy1"))
    with pytest.raises(RuleError):
        rule(exclude_events="Tornado Warning")


def test_removal_from_an_any_event_rule_adds_an_exclusion():
    rules = [{"name": "OAX all", "scope": {"offices": ["OAX", "GID"]}},
             {"name": "OAX log", "scope": {"offices": ["OAX"]}, "action": "log"}]
    opts = removal_options(alert("tor1"), rules)
    assert opts == [{"index": 0, "name": "OAX all", "event": "Tornado Warning", "turns_off": False, "office": "OAX",
                     "now": None, "multi": True}]
    new, change, still = apply_removal(rules, alert("tor1"), 0, "event")
    assert change == "excluded" and still == []
    assert new[0]["exclude_events"] == ["Tornado Warning"] and new[1] == rules[1]
    assert rules[0].get("exclude_events") is None  # the input isn't changed
    assert removal_options(alert("tor1"), new) == []
    assert removal_options(alert("wwy1"), new)  # the rest of the rule still works


def test_removal_drops_a_listed_event_or_turns_the_rule_off():
    rules = [{"name": "two", "events": ["Tornado Warning", "Winter Weather Advisory"], "scope": {"offices": ["OAX"]}},
             {"name": "one", "events": ["Tornado Warning"], "scope": {"nationwide": True}}]
    opts = removal_options(alert("tor1"), rules)
    assert [(o["name"], o["turns_off"], o["office"]) for o in opts] == [("two", False, None), ("one", True, None)]
    new, change, still = apply_removal(rules, alert("tor1"), 0, "event")
    assert change == "removed" and new[0]["events"] == ["Winter Weather Advisory"] and still == ["one"]
    new, change, still = apply_removal(new, alert("tor1"), 1, "event")
    assert change == "turned_off" and new[1]["enabled"] is False and still == []


def test_removal_by_office():
    rules = [{"name": "home", "scope": {"offices": ["KOAX", "GID"]}}]
    new, change, still = apply_removal(rules, alert("tor1"), 0, "office")
    assert change == "office_removed" and new[0]["scope"]["offices"] == ["GID"] and still == []
    with pytest.raises(RuleError):
        apply_removal(new, alert("tor1"), 0, "office")
    with pytest.raises(RuleError):
        apply_removal(rules, alert("tor1"), 5, "event")
