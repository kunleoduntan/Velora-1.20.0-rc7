"""Retired Frappe page checks replaced by native workspace regression."""
from pathlib import Path
from velora_governance import setup

ROOT = Path(__file__).resolve().parents[1] / "velora_governance"

def test_no_legacy_exception_page():
    assert not (ROOT / "page").exists()

def test_existing_native_workspace_routes_are_corrected(monkeypatch):
    from velora import application_workspaces
    saved = []
    current = [{"scope":"company", "name":"Sustainability", "id":"s", "layout":[{"type":"shortcut", "title":"Executive Reporting Dashboard", "route":"#/app/sustainability-executive-dashboard"}, {"type":"shortcut", "title":"Custom", "route":"#/app/Sustainability Report"}]}, {"scope":"company", "name":"Governance", "id":"g", "layout":[{"type":"shortcut", "title":"Manual", "route":"#/governance/manual"}, {"type":"shortcut", "title":"Custom", "route":"#/app/Board"}]}]
    monkeypatch.setattr(application_workspaces,"listing",lambda:current)
    monkeypatch.setattr(application_workspaces,"save",lambda payload, scope:saved.append(payload))
    setup.ensure_sustainability_workspace()
    setup.ensure_governance_workspace()
    assert any(w.get("route")=="#/governance/sustainability" for w in saved[0]["widgets"])
    assert not any(w.get("route")=="#/app/sustainability-executive-dashboard" for w in saved[0]["widgets"])
    assert not any(w.get("route")=="#/governance/manual" for w in saved[1]["widgets"])
    assert all(any(w.get("title")=="Custom" for w in p["widgets"]) for p in saved)
