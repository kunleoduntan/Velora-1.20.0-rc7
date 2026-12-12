"""Roles, starter masters, chart pack and the accounting-settings helper, on a real SQLite database."""
import json
import tempfile
from pathlib import Path

import pytest

import velora

PKG = Path(__file__).resolve().parents[1] / "velora_nexsure"


def _boot(tmp):
    cfg = velora.configure(db_url="sqlite:///" + str(Path(tmp) / "n.db"), apps=["velora_erp", "velora_projectone", "velora_nexsure"])
    velora.init(cfg)
    velora.migrate()


def test_system_manager_has_every_doctype_and_roles_are_published():
    roles = json.loads((PKG / "roles_catalogue.json").read_text())
    names = {r["name"] for r in roles}
    assert "NexSure Administrator" in names and "NexSure Viewer" in names and len(names) >= 20
    missing = []
    for f in PKG.rglob("doctype/*/*.json"):
        if f.stem != f.parent.name:
            continue
        d = json.loads(f.read_text())
        if d.get("istable"):
            continue
        by_role = {p["role"]: p for p in d.get("permissions", [])}
        sm = by_role.get("System Manager")
        # submittable records are reversed by cancelling, so they carry submit and cancel instead of delete
        need = ("read", "write", "create", "submit", "cancel") if d.get("is_submittable") else ("read", "write", "create", "delete")
        if not sm or not all(sm.get(k) for k in need):
            missing.append(d["name"])
        for p in d.get("permissions", []):
            assert p["role"] == "System Manager" or p["role"] in names, (d["name"], p["role"])
    assert missing == []


def test_starter_masters_once_and_settings_mapping_from_the_pack(monkeypatch):
    monkeypatch.delenv("VELORA_CHART", raising=False)   # this test needs the standard chart, whatever the shell sets
    from velora_erp.finance import chart_packs
    from velora_erp.finance.standard_chart import seed
    from velora_erp.setup import ensure_account_types, ensure_currencies
    from velora_nexsure.starter_masters import CLASSES, seed_masters

    with tempfile.TemporaryDirectory() as tmp:
        _boot(tmp)
        with velora.session_as(velora.Session("Administrator", roles=["System Manager"])):
            ensure_account_types(); ensure_currencies()
            assert not seed()["skipped"]
            first = seed_masters()
            assert first["classes"] == len(CLASSES) and first["settings"] == 1
            assert seed_masters()["skipped"] is True
            assert len(velora.get_list("Class of Business", fields=["name"], limit=1000, ignore_permissions=True)) == len(CLASSES)

            # before the pack is applied the note explains what to do and maps nothing
            s = velora.get_doc("Underwriting Accounting Settings", "Default")
            s.apply_standard_accounts = 1
            s.save(ignore_permissions=True)
            assert "chart pack" in s.account_setup_note and not s.premium_advance_account

            result = chart_packs.apply("velora_nexsure", confirm=True)
            assert not result["failed"] and result["after"]["new"] == 0
            s = velora.get_doc("Underwriting Accounting Settings", "Default")
            s.apply_standard_accounts = 1
            s.save(ignore_permissions=True)
            assert s.apply_standard_accounts == 0
            assert s.premium_advance_account and s.return_premium_payable_account and s.claims_expense_account and s.claims_liability_account
            assert s.premium_advance_account != s.return_premium_payable_account
            keep = s.premium_advance_account
            s.apply_standard_accounts = 1
            s.save(ignore_permissions=True)
            assert s.premium_advance_account == keep
