#!/usr/bin/env python3
"""Generate carematrix/hub_definitions.json (the declarative App Hub metadata) from hub_config.SECTIONS plus the curated Front Desk layout.

    python3 scripts/build_hub_definitions.py            # rewrite the JSON
    python3 scripts/build_hub_definitions.py --check    # exit 1 when the JSON on disk is out of date (run by tests/test_hub_definitions.py)

The Front Desk hub is hand-arranged around the reception workflow (register -> book -> arrive -> pay -> insurance -> consent). Every other hub is derived from
SECTIONS so a document type added there appears in its department's hub without a second edit. Only CareMatrix-owned document types are listed; ERP-owned
documents (stock, purchasing) live in VeloraERP's own hubs, and the standalone-only stock documents are left out because they must not show when the ERP owns stock.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

PKG = Path(__file__).resolve().parents[1] / "carematrix"
sys.path.insert(0, str(PKG.parent))
from carematrix.hub_config import SECTIONS  # noqa: E402  (pure data module)

OUT = PKG / "hub_definitions.json"
LOCAL_ONLY = {"CareMatrix Stock Batch", "CareMatrix Stock Issue", "CareMatrix Stock Movement", "CareMatrix Financial Event"}   # standalone stock/subledger: see inventory_navigation
LOCAL_REPORTS = {"CareMatrix Stock Valuation", "CareMatrix Stock Issue Activity", "CareMatrix Financial Event Reconciliation"}
ICONS = {"clinical": "activity", "emergency": "activity", "inpatient": "home", "theatre": "activity", "laboratory": "chart", "radiology": "chart",
         "pharmacy": "bag", "billing": "bank", "insurance": "bank", "facilities": "box", "quality": "folder", "staff": "person", "admin": "grid", "specialty": "folder"}
ORDER = ["front-desk", "clinical", "emergency", "inpatient", "theatre", "laboratory", "radiology", "pharmacy", "billing", "insurance", "facilities", "quality", "staff", "specialty", "admin"]
GROUP_TITLES = {"Operations": "Daily operations", "Records": "Records", "Setup": "Setup & reference"}
REPORTS = {
    "emergency": ["CareMatrix Emergency Activity"], "inpatient": ["CareMatrix Admission Activity", "CareMatrix Admissions by Ward"], "theatre": ["CareMatrix Theatre Activity"],
    "laboratory": ["CareMatrix Laboratory Activity", "CareMatrix Lab Turnaround by Test"], "pharmacy": ["CareMatrix Pharmacy Activity"],
    "billing": ["CareMatrix Invoice Activity", "Patient Refund Linkage Review", "CareMatrix Revenue by Month", "CareMatrix Outstanding by Insurer", "CareMatrix Invoices by Payment Status"],
    "clinical": ["CareMatrix Appointments by Practitioner"],
    "insurance": ["CareMatrix Remittance Activity", "HMO Authorization Turnaround", "HMO Denial Analysis", "HMO Receivables Ageing"],
}


_FIELDS: dict[str, dict[str, str]] = {}


def field_types(doctype: str) -> dict[str, str]:
    """fieldname -> fieldtype, read from the DocType's own JSON."""
    if not _FIELDS:
        for p in (PKG / "carematrix" / "doctype").glob("*/*.json"):
            d = json.loads(p.read_text(encoding="utf-8"))
            if d.get("name"):
                _FIELDS[d["name"]] = {f["fieldname"]: f.get("fieldtype", "") for f in d.get("fields", []) if f.get("fieldname")}
    return _FIELDS.get(doctype, {})


def usable_filter(doctype: str, f, op, v) -> bool:
    """The framework accepts only equality or membership on Select, Data or Link fields, with plain text values."""
    texts = v if isinstance(v, list) else [v]
    return (op in ("=", "in") and field_types(doctype).get(f) in ("Select", "Data", "Link") and (op == "in") == isinstance(v, list)
            and 1 <= len(texts) <= 20 and all(isinstance(x, str) and x.strip() and not x.startswith("__") for x in texts))


def owned_doctypes() -> set[str]:
    import re
    names = set()
    for p in (PKG / "carematrix" / "doctype").glob("*/*.json"):
        d = json.loads(p.read_text(encoding="utf-8"))
        if d.get("name") and not d.get("istable") and not d.get("hide_from_menu") and not d.get("issingle", d.get("is_single")):
            names.add(d["name"])
    return names


def metric(wid, target, label, description, filters=None, date_field=None, submitted_only=False):
    w = {"id": wid, "kind": "metric", "target": target, "label": label, "operation": "count", "unit": "records", "description": description}
    if date_field:
        w["date_field"] = date_field
    if filters:
        w["filters"] = filters
    if submitted_only:
        w["submitted_only"] = True
    return w


def front_desk(owned: set[str]) -> dict:
    groups = [
        ("Register & Book", ["Healthcare Patient", "Patient Appointment", "Patient Referral"], []),
        ("Walk-in & Admission", ["Emergency Visit", "Patient Admission"], []),
        ("Pay at the Desk", ["Patient Payment", "Patient Invoice"], []),
        ("Insurance & Authorisation", ["Health Insurance Policy", "HMO Authorization"], []),
        ("Consent & Communication", ["Patient Consent", "Patient Consent Form", "Patient Communication"], []),
        ("Clinic Schedules", ["Practitioner Schedule", "Practitioner Availability", "Appointment Type", "Practitioner Specialization"], []),
        ("Desk Reports", [], ["CareMatrix Appointment Activity", "CareMatrix Invoice Activity"]),
    ]
    overview = [
        {"id": "appointments-by-status", "kind": "status", "target": "Patient Appointment", "label": "Appointments by status"},
        metric("waiting-to-be-seen", "Patient Appointment", "Checked in, waiting to be seen", "Patients who have arrived and are still waiting for the clinician.",
               [["status", "=", "Checked In"]]),
        metric("deposits-outstanding", "Patient Appointment", "Deposits outstanding", "Booked appointments whose deposit has not been paid.",
               [["status", "in", ["Scheduled", "Confirmed"]], ["deposit_status", "=", "Outstanding"]]),
        metric("appointments-30d", "Patient Appointment", "Appointments, last 30 days", "Appointments that were booked, seen or completed in the period.",
               [["status", "in", ["Scheduled", "Confirmed", "Checked In", "In Progress", "Completed"]]], date_field="appointment_date"),
        metric("no-shows-30d", "Patient Appointment", "No-shows, last 30 days", "Patients who did not arrive for a booked appointment.",
               [["status", "=", "No Show"]], date_field="appointment_date"),
        metric("new-patients-30d", "Healthcare Patient", "New patients, last 30 days", "Patients registered in the period.", date_field="registration_date"),
        metric("emergency-arrivals", "Emergency Visit", "Emergency arrivals awaiting triage", "Emergency visits that have arrived and are not yet triaged.",
               [["visit_status", "=", "Arrived"]]),
        metric("payments-awaiting-approval", "Patient Payment", "Payments awaiting approval", "Patient payments held for finance approval before they post.",
               [["approval_status", "=", "Pending Approval"]]),
        metric("invoices-unpaid", "Patient Invoice", "Invoices still owed", "Submitted patient invoices that are unpaid or part-paid.",
               [["payment_status", "in", ["Unpaid", "Partially Paid"]]], submitted_only=True),
        metric("authorisations-requested", "HMO Authorization", "Authorisations awaiting a decision", "HMO authorisation requests sent and not yet answered.",
               [["status", "=", "Requested"]]),
        metric("policies-unverified", "Health Insurance Policy", "Policies not yet verified", "Insurance policies that still need eligibility verification.",
               [["verification_status", "=", "Not Verified"]]),
    ]
    return {"id": "front-desk", "title": "Front Desk", "blurb": "Reception from start to finish: register, book, check in, collect payment, verify insurance and take consent",
            "icon": "person", "color": "#2563eb", "new_tab": False,
            "groups": [{"name": n, "doctypes": [d for d in docs if d in owned], "reports": reps} for n, docs, reps in groups], "overview": overview}


def derived(section: dict, owned: set[str]) -> dict:
    by_group: dict[str, list[str]] = {}
    for s in section["shortcuts"]:
        dt = s["doctype"]
        if dt in owned and dt not in LOCAL_ONLY:
            by_group.setdefault(s["group"], [])
            if dt not in by_group[s["group"]]:
                by_group[s["group"]].append(dt)
    groups = [{"name": GROUP_TITLES.get(g, g), "doctypes": by_group[g], "reports": []} for g in ("Operations", "Records", "Setup") if by_group.get(g)]
    reports = [r for r in REPORTS.get(section["key"], []) if r not in LOCAL_REPORTS]
    if reports:
        groups.append({"name": "Reports", "doctypes": [], "reports": reports})
    first = (groups[0]["doctypes"] or [None])[0] if groups else None
    overview = []
    if first:
        overview.append({"id": "count-primary", "kind": "count", "target": first, "label": f"{first} records"})
    n = 0
    for k in section["kpis"]:
        if k["doctype"] not in owned or k["doctype"] in LOCAL_ONLY or len(overview) >= 8:
            continue
        flt = [[f, op, v] for f, op, v in k["filters"] if usable_filter(k["doctype"], f, op, v)]
        ok = len(flt) == len(k["filters"])     # a counter is only carried over when ALL of its conditions can be expressed
        if ok and flt and k["doctype"] in {d for g in groups for d in g["doctypes"]}:
            n += 1
            overview.append(metric(f"kpi-{n}", k["doctype"], k["label"], k["label"] + ".", flt))
    return {"id": section["key"], "title": section["title"], "blurb": section["description"], "icon": ICONS.get(section["key"], "grid"), "color": section["color"], "new_tab": False,
            "groups": groups, "overview": overview}


def build() -> list[dict]:
    owned = owned_doctypes()
    by_key = {s["key"]: s for s in SECTIONS}
    out = []
    for key in ORDER:
        hub = front_desk(owned) if key == "front-desk" else derived(by_key[key], owned) if key in by_key else None
        if hub and hub["groups"]:
            out.append(hub)
    missing = set(by_key) - set(ORDER) - {"front-desk"}
    assert not missing, f"sections without a hub position: {sorted(missing)}"
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()
    text = json.dumps(build(), indent=1, ensure_ascii=False) + "\n"
    if args.check:
        if not OUT.exists() or OUT.read_text(encoding="utf-8") != text:
            print("hub_definitions.json is out of date: run python3 scripts/build_hub_definitions.py", file=sys.stderr)
            return 1
        return 0
    OUT.write_text(text, encoding="utf-8")
    print(f"wrote {OUT} ({len(build())} hubs)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
