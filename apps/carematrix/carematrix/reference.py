"""Starting data CareMatrix ships with. Idempotent: it only adds what is missing, so it is safe at install and at every migrate."""
from __future__ import annotations

from . import host

REASONS = [
    ("Authorisation missing", "Authorization", 1, "Request retrospective authorisation if the service was an emergency; otherwise bill the patient."),
    ("Authorisation expired before the service", "Authorization", 1, "Ask the HMO to extend the approval, citing the clinical need and the dates."),
    ("Service not covered by the plan", "Authorization", 0, "Check the plan's rules; the patient is responsible unless the plan says otherwise."),
    ("Enrollee not eligible on the date of service", "Eligibility", 1, "Check the verification record and the HMO's eligibility list for that date."),
    ("Premium unpaid or policy lapsed", "Eligibility", 0, "The patient (or their employer) must settle with the HMO."),
    ("Waiting period not completed", "Eligibility", 0, "Not payable until the waiting period ends; emergencies are exempt."),
    ("Benefit limit exhausted", "Eligibility", 0, "The patient is responsible for the amount above the limit."),
    ("Referral missing from the primary care provider", "Eligibility", 1, "Obtain the referral code and appeal with it."),
    ("Diagnosis code missing or wrong", "Coding", 1, "Correct the code and resubmit."),
    ("Procedure and diagnosis do not match", "Coding", 1, "Have the clinician confirm the coding and resubmit."),
    ("Charged above the agreed tariff", "Tariff", 1, "Compare with the HMO's price list; accept the tariff or show the contract term."),
    ("Service not on the HMO's price list", "Tariff", 1, "Ask the HMO for a rate, or bill the patient."),
    ("Supporting documents missing", "Documentation", 1, "Attach the lab or imaging report, the discharge summary or the prescription and resubmit."),
    ("Filed after the deadline", "Timely Filing", 1, "Appeal only if you hold a documented exception."),
    ("Duplicate claim", "Duplicate", 0, "Check whether the earlier claim was paid."),
    ("Not medically necessary", "Medical Necessity", 1, "Appeal with the clinical justification from the treating doctor."),
    ("Other", "Other", 1, "Record the HMO's wording in the details."),
]


def seed_denial_reasons() -> int:
    """The common reasons an HMO refuses a claim or an authorisation, so denial reporting has real categories from day one."""
    added = 0
    for name, category, appealable, guidance in REASONS:
        if not host.db.exists("HMO Denial Reason", name):
            host.get_doc({"doctype": "HMO Denial Reason", "reason_name": name, "category": category, "appealable": appealable,
                          "guidance": guidance}).insert(ignore_permissions=True)
            added += 1
    return added


def seed_sensitive_terms(settings=None) -> int:
    """The starting list of terms that make a health-folio entry sensitive (the hospital edits it in CareMatrix Settings). Added only when the list is empty."""
    from .utils import folio

    doc = settings or host.settings_doc()
    if doc.get("folio_sensitive_terms"):
        return 0
    for term, category in folio.DEFAULT_TERMS:
        doc.append("folio_sensitive_terms", {"term": term, "category": category})
    if settings is None:
        doc.save(ignore_permissions=True)
    return len(folio.DEFAULT_TERMS)


def seed_all(settings=None) -> dict:
    return {"denial_reasons": seed_denial_reasons(), "sensitive_terms": seed_sensitive_terms(settings)}
