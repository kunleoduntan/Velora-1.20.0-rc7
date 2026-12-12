"""PASS / WARN / FAIL report on the installation. Reads only; never changes data. Run it after installing, after every upgrade, and when something unexpected happens."""
from __future__ import annotations

from . import host, posting_sources
from .host import _


def run() -> list[dict]:
    rows = []
    add = lambda level, area, text: rows.append({"level": level, "area": area, "text": text})
    add("PASS" if host.registry.exists("Healthcare Patient") else "FAIL", "Clinical", _("CareMatrix DocTypes are loaded"))
    from carematrix import ledger
    erp = ledger.integrated()
    add("PASS", "Finance", _("ERP integration active") if erp else _("Standalone operational billing active; no general ledger is maintained"))
    for s in posting_sources.check() if erp else []:
        add("PASS" if s["ok"] else "WARN", "Finance", f"{s['event']} -> {s['erp']}" + ("" if s["ok"] else ": " + "; ".join(s["problems"])))
    if host.registry.exists("Healthcare Medication") and host.registry.exists("Inventory Item"):
        loose = host.get_all("Healthcare Medication", filters={"is_stock_item": 1, "item_code": ["is", "not set"]}, fields=["name"])
        add("PASS" if not loose else "WARN", "Pharmacy", _("Every stock medication is linked to its ERP Inventory Item") if not loose
            else _("{0} stock medication(s) are not linked to an ERP Inventory Item, so they cannot be dispensed: {1}").format(len(loose), ", ".join(r.name for r in loose[:5])))
    if host.registry.exists("Warehouse"):
        wh = host.settings_value("pharmacy_warehouse")
        ok = bool(wh and host.db.exists("Warehouse", wh))
        add("PASS" if ok else "WARN", "Pharmacy", _("Pharmacy Warehouse is set") if ok else _("Pharmacy Warehouse is not set in CareMatrix Settings: dispensing and vaccination cannot issue stock"))
    fa = host.settings_value("free_issue_account")
    add("PASS" if fa else "WARN", "Pharmacy", _("Free Issue Account is set") if fa else _("Free Issue Account is not set in CareMatrix Settings: medicines and supplies cannot be given out free until it is"))
    n = len(host.get_all("Healthcare Practitioner", filters={"user": ["is", "set"]}, limit_page_length=1)) if host.registry.exists("Healthcare Practitioner") else 0
    add("PASS" if n else "WARN", "People", _("A practitioner is linked to a user") if n else _("No practitioner is linked to a user: nobody can sign clinical records"))
    return rows


@host.whitelist()
def report():
    host.has_permission("CareMatrix Settings", "write", throw=True)
    return run()
