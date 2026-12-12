"""Record scopes for row policies (hook `row_scope_provider`)."""
from __future__ import annotations

SCOPES = frozenset({"folio_access_tags"})


def resolve_scope(name, session):
    if name != "folio_access_tags":
        return []
    from carematrix import host
    from carematrix.utils import folio
    from carematrix.folio_security import tag_for
    user = session.user
    tags = set()
    now = host.now_datetime()
    for g in host.get_all("Folio Access", filters={"user": user, "expires_at": [">", now]}, fields=["patient", "scope"]):
        tags.add(g.patient)
        if g.scope == "Sensitive":
            tags.add(tag_for(g.patient, "Sensitive"))
    names = host.get_all("Healthcare Practitioner", filters={"user": user}, pluck="name")
    if names:
        cutoff = host.add_days(host.nowdate(), -host.cint(folio._cfg("folio_care_window_days", 90)))
        tags.update(host.get_all("Patient Encounter", filters={"docstatus": 1, "practitioner": ["in", names], "encounter_date": [">=", cutoff]}, pluck="patient"))
        tags.update(host.get_all("Patient Admission", filters={"docstatus": 1, "admitting_practitioner": ["in", names], "admission_status": ["in", ["Admitted", "Under Observation"]]}, pluck="patient"))
        tags.update(host.get_all("Patient Appointment", filters={"practitioner": ["in", names], "status": ["not in", ["Cancelled", "No Show"]], "appointment_date": [">=", cutoff]}, pluck="patient"))
    return sorted(t for t in tags if t)
