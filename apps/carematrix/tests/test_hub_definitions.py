"""The declarative App Hub: valid for the framework, in step with hub_config, Front Desk first, and nothing silently dropped."""
import importlib.util
import json
from pathlib import Path

from velora.app_hubs import validate_hubs, visible_app_hubs
from velora.meta.registry import registry

ROOT = Path(__file__).resolve().parents[1]
JSON = ROOT / "carematrix" / "hub_definitions.json"


def _builder():
    spec = importlib.util.spec_from_file_location("build_hub_definitions", ROOT / "scripts" / "build_hub_definitions.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _hubs():
    return json.loads(JSON.read_text(encoding="utf-8"))


def test_json_is_in_step_with_the_generator():
    b = _builder()
    assert JSON.read_text(encoding="utf-8") == json.dumps(b.build(), indent=1, ensure_ascii=False) + "\n", "run: python3 scripts/build_hub_definitions.py"


def test_hooks_declare_the_hubs_and_the_framework_accepts_them():
    from carematrix import hooks
    from velora.hub_sections import sectionise
    rules = json.loads((JSON.parent / "hub_sections.json").read_text(encoding="utf-8"))
    assert hooks.app_hubs == sectionise("carematrix", _hubs(), rules)          # the generated hubs, with long groups split into sections
    assert [h["id"] for h in validate_hubs("carematrix", hooks.app_hubs)][0] == "ext-carematrix-front-desk"


def test_front_desk_is_first_and_arranged_by_workflow():
    hubs = _hubs()
    assert hubs[0]["id"] == "front-desk" and hubs[-1]["id"] == "admin"
    groups = [g["name"] for g in hubs[0]["groups"]]
    assert groups[:3] == ["Register & Book", "Walk-in & Admission", "Pay at the Desk"]
    desk = {d for g in hubs[0]["groups"] for d in g["doctypes"]}
    assert {"Healthcare Patient", "Patient Appointment", "Patient Payment", "Patient Invoice", "HMO Authorization", "Health Insurance Policy", "Emergency Visit"} <= desk


def test_every_resource_is_carematrix_owned_real_and_only_front_desk_repeats_a_document(site):
    seen = {}
    reports = {r.name: r for r in registry.reports()}
    for h in _hubs():
        for g in h["groups"]:
            for d in g["doctypes"]:
                meta = registry.get(d)
                assert meta.app == "carematrix" and not meta.istable, d
                # The Front Desk deliberately repeats shortcuts that live in a department hub (reception registers emergencies, takes payments ...);
                # no other pair of hubs may claim the same document.
                assert d not in seen or "front-desk" in (seen[d], h["id"]), f"{d} is in {seen[d]} and {h['id']}"
                seen.setdefault(d, h["id"])
            for r in g["reports"]:
                assert r in reports and reports[r].app == "carematrix", r
    from carematrix.inventory_navigation import LOCAL_DOCS
    assert not (set(seen) & LOCAL_DOCS), "standalone-only stock documents must not appear in a static hub"


def test_every_document_type_is_reachable(site):
    from carematrix.inventory_navigation import LOCAL_DOCS
    parents = {d.name for d in registry._doctypes.values() if d.app == "carematrix" and not d.istable}
    listed = {d for h in _hubs() for g in h["groups"] for d in g["doctypes"]}
    assert parents - listed - LOCAL_DOCS == set(), "a CareMatrix document type is in no hub"


def test_no_overview_widget_is_silently_dropped(site):
    shown = {h["id"]: h for h in visible_app_hubs(registry, lambda d: True, lambda r: True) if h["app"] == "carematrix"}
    for h in validate_hubs("carematrix", _hubs()):
        got = {w["id"] for w in shown[h["id"]]["overview"]}
        want = {w["id"] for w in h["overview"]}
        assert got == want, f"{h['id']}: widgets the framework would hide: {sorted(want - got)}"


def test_metric_filters_use_real_option_values(site):
    for h in _hubs():
        for w in h["overview"]:
            meta = registry.get(w["target"])
            for f, op, v in w.get("filters", []):
                field = meta.get_field(f)
                assert field is not None, f"{h['id']}/{w['id']}: {w['target']} has no field {f}"
                if field.fieldtype == "Select" and field.options:
                    opts = [o.strip() for o in field.options]
                    for value in (v if isinstance(v, list) else [v]):
                        assert value in opts, f"{h['id']}/{w['id']}: {value!r} is not an option of {f}"
