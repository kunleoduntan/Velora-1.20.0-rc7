import json
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1] / "energyone"

def test_hubs_cover_all_visible_documents_and_reports():
    hubs = json.loads((ROOT / "hub_definitions.json").read_text())
    docs = [json.loads(p.read_text()) for p in ROOT.glob("doctype/*/*.json")]
    reports = [json.loads(p.read_text())["name"] for p in ROOT.glob("report/*/*.json")]
    declared_docs = [n for h in hubs for g in h["groups"] for n in g["doctypes"]]
    declared_reports = [n for h in hubs for g in h["groups"] for n in g["reports"]]
    assert sorted(declared_docs) == sorted(d["name"] for d in docs if not d.get("istable") and not d.get("hide_from_menu"))
    assert sorted(declared_reports) == sorted(reports)
    assert all(h["new_tab"] for h in hubs)

def test_native_package_and_no_duplicate_ui_assets():
    from energyone import hooks
    assert hooks.required_apps == ["velora_erp"]
    assert not hooks.frontend_assets
    assert not (ROOT / "page").exists()
    assert all("frappe." not in p.read_text() for p in ROOT.rglob("*.js"))
    assert all("velora.db.get_value" not in p.read_text() for p in ROOT.rglob("*.js"))

def test_employee_master_reuse():
    d = json.loads((ROOT / "doctype/station_shift_attendant/station_shift_attendant.json").read_text())
    assert next(f for f in d["fields"] if f["fieldname"] == "employee_reference")["options"] == "Employee"


def test_overview_targets_match_native_metadata():
    hubs = json.loads((ROOT / "hub_definitions.json").read_text())
    docs = {d['name']:d for p in ROOT.glob('doctype/*/*.json') for d in [json.loads(p.read_text())]}
    assert len(hubs) == 17
    for h in hubs:
        ds = {n for g in h['groups'] for n in g['doctypes']}
        rs = {n for g in h['groups'] for n in g['reports']}
        assert 1 <= len(h['overview']) <= 16
        assert len({w['id'] for w in h['overview']}) == len(h['overview'])
        for w in h['overview']:
            n = w['target']
            if w['kind'] == 'report': assert n in rs
            else:
                assert n in ds and not docs[n].get('issingle') and not docs[n].get('istable')
                if w['kind'] == 'status':
                    assert any(f['fieldname']=='status' and f['fieldtype']=='Select' for f in docs[n]['fields'])
