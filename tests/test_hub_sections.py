import importlib
import pytest
from velora.app_hubs import validate_hubs
from velora.exceptions import MetaError
from velora.hub_sections import sectionise, build_hub

HUB = [{"id": "h", "title": "H", "blurb": "b", "groups": [
    {"name": "Records", "doctypes": ["Library Book", "Hostel Room", "Meal Plan", "Other Thing"], "reports": ["Library Loan Summary"]},
    {"name": "Keep", "doctypes": ["Student"]}]}]

def test_split_keeps_every_item_once_and_in_place():
    out = sectionise("a", HUB, {"h": {"split": {"Records": [["Library", ["library"]], ["Hostel", ["hostel"]]]}, "rest": "Other"}})
    names = [g["name"] for g in out[0]["groups"]]
    assert names == ["Library", "Hostel", "Other", "Keep"]
    lib = out[0]["groups"][0]
    assert lib["doctypes"] == ["Library Book"] and lib["reports"] == ["Library Loan Summary"]
    assert out[0]["groups"][2]["doctypes"] == ["Meal Plan", "Other Thing"]
    validate_hubs("a", out)                      # still a valid hub: no duplicate resources

def test_first_matching_rule_wins_and_order_applies():
    out = sectionise("a", HUB, {"h": {"split": {"Records": [["Specific", ["library book"]], ["Broad", ["library", "hostel"]]]}, "order": ["Keep", "Broad", "Specific"]}})
    assert [g["name"] for g in out[0]["groups"]][:3] == ["Keep", "Broad", "Specific"]

def test_unknown_hub_or_group_is_an_error():
    with pytest.raises(MetaError): sectionise("a", HUB, {"nope": {}})
    with pytest.raises(MetaError): sectionise("a", HUB, {"h": {"split": {"Nope": [["X", ["x"]]]}}})
    with pytest.raises(MetaError): sectionise("a", HUB, {"h": {"split": {"Records": [["X", []]]}}})

def test_build_hub_covers_all_doctypes():
    hub = build_hub("x", "X", "b", ["A Thing", "B Thing", "Odd"], ["R"], [["As", ["a thing"]], ["Bs", ["b thing"]]])
    flat = [d for g in hub["groups"] for d in g.get("doctypes", [])]
    assert sorted(flat) == ["A Thing", "B Thing", "Odd"] and hub["groups"][-1]["reports"] == ["R"]

@pytest.mark.parametrize("module", ["carematrix", "energyone", "velora_schoolone", "velora_projectone", "velora_admin", "velora_governance"])
def test_shipped_hubs_validate_and_are_sectioned(module):
    hooks = importlib.import_module(module + ".hooks")
    hubs = validate_hubs(module, hooks.app_hubs)
    assert hubs
    for hub in hubs:
        for group in hub["groups"]:
            assert len(group["doctypes"]) + len(group["reports"]) <= 22, (hub["title"], group["name"])
