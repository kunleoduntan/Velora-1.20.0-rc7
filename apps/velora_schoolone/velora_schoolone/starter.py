"""Starter masters for a new school: levels, grades, assessment types, discipline and fee categories.

Created once, when a School is saved for the first time. Every record belongs to that school and can be edited or deleted freely.
Seeding is best effort: a failure here is logged and never blocks the School from being created."""
from __future__ import annotations

import logging

import velora

log = logging.getLogger(__name__)
LEVELS = [("Nursery", ["Creche", "Nursery 1", "Nursery 2", "Nursery 3"]), ("Primary", [f"Primary {i}" for i in range(1, 7)]),
          ("Secondary", [f"JSS {i}" for i in range(1, 4)] + [f"SS {i}" for i in range(1, 4)])]
ASSESSMENT = ["Continuous Assessment 1", "Continuous Assessment 2", "Mid-term Test", "Examination", "Project", "Practical", "Assignment"]
DISCIPLINE = ["Lateness", "Absenteeism", "Uniform Offence", "Misconduct", "Bullying", "Property Damage", "Academic Dishonesty"]
FEES = [("Tuition", 1), ("Registration", 0), ("Uniform", 0), ("Books and Stationery", 0), ("Transport", 1), ("Boarding", 1), ("Meals", 1),
        ("Extra-curricular Activities", 1), ("Examination Fee", 0), ("Development Levy", 0)]


def _add(doctype, **values):
    try:
        velora.new_doc(doctype, **values).insert(ignore_permissions=True)
        return 1
    except Exception as ex:                                        # one bad starter record must not stop the rest
        log.warning("SchoolOne starter %s %s skipped: %s", doctype, values, ex)
        return 0


WANTED = {"Nursery": {"Nursery"}, "Primary": {"Nursery", "Primary"}, "Secondary": {"Secondary"}}


def seed_school(school: str, school_type: str = "") -> dict:
    n = {"levels": 0, "grades": 0, "other": 0}
    seq = 0
    keep = WANTED.get(school_type)                                 # K-12 / Mixed / unknown: every level
    for level, grades in LEVELS:
        if keep is not None and level not in keep:
            continue
        seq += 1
        before = n["levels"]
        n["levels"] += _add("School Level", level_name=level, school=school, sequence=seq)
        if n["levels"] == before:
            continue
        lv = velora.get_list("School Level", filters={"school": school, "level_name": level}, fields=["name"], ignore_permissions=True)
        if not lv:
            continue
        for i, g in enumerate(grades, 1):
            n["grades"] += _add("School Grade", grade_name=g, school_level=lv[0]["name"], school=school, sequence=i)
    for t in ASSESSMENT:
        n["other"] += _add("Assessment Type", type_name=t, school=school)
    for t in DISCIPLINE:
        n["other"] += _add("Discipline Category", category_name=t, school=school)
    for t, rec in FEES:
        n["other"] += _add("Fee Category", category_name=t, is_recurring=rec, school=school)
    return n


def enabled() -> bool:
    """Starter masters are on by default. An administrator can switch them off (setting `schoolone.seed_new_schools` = false), and the test suite
    does so with VELORA_SCHOOLONE_STARTER=0 because its tests create the same masters by hand."""
    import os
    if os.environ.get("VELORA_SCHOOLONE_STARTER") == "0":
        return False
    from velora.settings import get_setting
    return bool(get_setting("schoolone.seed_new_schools", True))


def school_created(doc, method=None):
    if not enabled():
        return
    try:
        seed_school(doc.name, doc.get("school_type") or "")
    except Exception as ex:
        log.warning("SchoolOne starter data not created for %s: %s", doc.name, ex)
