"""Starter masters for a new insurer: the classes of business and the default Underwriting Accounting Settings record.

Added once, when the app is first installed (or first migrated after this release), and never again, so a class the company deletes or
edits does not come back. Existing records are never changed. Seeding is best effort: a failure is logged and never stops an install."""
from __future__ import annotations

import logging

from velora import get_list, new_doc
from velora.settings import get_setting, set_setting

log = logging.getLogger(__name__)
KEY = "velora_nexsure.starter_masters.done"
GI, LA, RE = "General Insurance", "Life Assurance", "Reinsurance"
CLASSES = [
    ("MOTOR", "Motor", GI), ("FIRE", "Fire and Special Perils", GI), ("MARINE-CARGO", "Marine Cargo", GI), ("MARINE-HULL", "Marine Hull", GI),
    ("AVIATION", "Aviation", GI), ("ENGINEERING", "Engineering", GI), ("BONDS", "Bonds and Guarantees", GI), ("PA", "Personal Accident", GI),
    ("LIABILITY", "General and Public Liability", GI), ("PI", "Professional Indemnity", GI), ("OIL-GAS", "Oil and Gas (Energy)", GI),
    ("AGRIC", "Agricultural", GI), ("WORKMEN", "Workmen's Compensation", GI), ("MISC", "Miscellaneous Accident", GI), ("HEALTH", "Health", GI),
    ("GROUP-LIFE", "Group Life", LA), ("INDIVIDUAL-LIFE", "Individual Life", LA), ("ANNUITY", "Annuity", LA),
    ("RI-TREATY", "Reinsurance - Treaty", RE), ("RI-FAC", "Reinsurance - Facultative", RE),
]


def seed_masters(force: bool = False) -> dict:
    """Add the starter masters. Does nothing if it already ran, unless ``force``."""
    if not force and get_setting(KEY, False):
        return {"classes": 0, "settings": 0, "skipped": True}
    added = {"classes": 0, "settings": 0, "skipped": False}
    have = {r["class_code"] for r in get_list("Class of Business", fields=["class_code"], limit=10000, ignore_permissions=True)}
    for code, name, kind in CLASSES:
        if code in have:
            continue
        try:
            new_doc("Class of Business", class_code=code, class_name=name, business_type=kind).insert(ignore_permissions=True)
            added["classes"] += 1
        except Exception as ex:                                    # one bad starter record must not stop the rest
            log.warning("NexSure starter class %s skipped: %s", code, ex)
    try:
        if not get_list("Underwriting Accounting Settings", fields=["name"], limit=1, ignore_permissions=True):
            new_doc("Underwriting Accounting Settings", configuration_name="Default").insert(ignore_permissions=True)
            added["settings"] = 1
    except Exception as ex:
        log.warning("NexSure starter settings skipped: %s", ex)
    set_setting(KEY, True)
    return added
