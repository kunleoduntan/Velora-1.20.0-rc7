"""CareMatrix's print formats: saved once through Velora's printing store, never overwriting a format the hospital has edited."""
from __future__ import annotations

import pathlib

FORMATS = (("Imaging Referral Slip", "Radiology Request", "imaging_referral_slip.html"), ("Lab Referral Slip", "Lab Test Request", "lab_referral_slip.html"),
           ("Medication Order", "Medication Order", "medication_order.html"), ("Patient Record Card", "Healthcare Patient", "patient_detail.html"))
_DIR = pathlib.Path(__file__).parent / "print_formats"


def install_formats() -> dict:
    from velora import printing
    existing = {(f["doctype"], f["name"]) for f in printing.listing()}
    made, kept = [], []
    for name, doctype, filename in FORMATS:
        if (doctype, name) in existing:
            kept.append(name)
            continue
        printing.save({"name": name, "doctype": doctype, "template": (_DIR / filename).read_text(encoding="utf-8")})
        made.append(name)
    return {"installed": made, "already_there": kept}
