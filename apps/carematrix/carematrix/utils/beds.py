"""Single entry point for changing a bed's state.

Every admission, transfer, discharge and manual status change goes through here, so that:
  * two people can never be given the same bed (the bed row is locked while it is checked and updated)
  * the Bed's derived flags (occupied / is_available) can never disagree with its status
  * every occupation is recorded in the Bed Management allocation ledger (history, turnover statistics)
  * ward occupancy counters are refreshed from the beds themselves, never incremented by hand
"""


from carematrix import host
from carematrix.host import _
from carematrix.host import cint, flt, now_datetime

NOT_ASSIGNABLE = ("Maintenance", "Out of Service", "Cleaning")
MANUAL_STATUSES = ("Available", "Reserved", "Cleaning", "Maintenance", "Out of Service")
FREED_STATUSES = ("Cleaning", "Available")


def _lock(bed):
    row = host.db.get_value(
        "Bed", bed, ["name", "status", "is_active", "ward", "patient", "admission", "maintenance_required"], as_dict=True, for_update=True
    )
    if not row:
        host.throw(_("Bed {0} does not exist.").format(bed))
    return row


def _write(bed, status, patient=None, patient_name=None, admission=None):
    values = {
        "status": status,
        "occupied": 1 if status == "Occupied" else 0,
        "is_available": 1 if status == "Available" else 0,
        "patient": patient if status == "Occupied" else None,
        "patient_name": patient_name if status == "Occupied" else None,
        "admission": admission if status == "Occupied" else None,
        "occupied_from": now_datetime() if status == "Occupied" else None,
    }
    if status != "Occupied":
        values["last_discharge_datetime"] = now_datetime()
    host.db.set_value("Bed", bed, values, update_modified=True)


def assign_bed(bed, admission, patient, patient_name=None, attending_physician=None, diagnosis=None, allow_cleaning=False):
    """Occupy a bed for an admission. Raises if the bed cannot take this patient."""
    row = _lock(bed)
    if not cint(row.is_active):
        host.throw(_("Bed {0} is not active.").format(bed))
    if row.status == "Occupied" and row.admission == admission:
        return row  # idempotent: a retried submit must not fail or double-book
    if row.status == "Occupied":
        host.throw(_("Bed {0} is already occupied by another patient.").format(bed))
    blocked = tuple(x for x in NOT_ASSIGNABLE if not (allow_cleaning and x == "Cleaning"))
    if row.status in blocked or cint(row.maintenance_required):
        host.throw(_("Bed {0} is {1} and cannot be assigned.").format(bed, row.status if row.status in blocked else _("flagged for maintenance")))
    if row.status == "Reserved" and row.patient and row.patient != patient:
        host.throw(_("Bed {0} is reserved for another patient.").format(bed))

    _write(bed, "Occupied", patient, patient_name, admission)
    _open_allocation(bed, admission, patient, attending_physician, diagnosis)
    refresh_ward_stats(row.ward)
    return row


def release_bed(bed, admission=None, reason=None, next_status="Cleaning"):
    """Vacate a bed (default: it then needs cleaning). If admission is given, only that admission's bed is released."""
    if next_status not in FREED_STATUSES:
        host.throw(_("A released bed must become Cleaning or Available."))
    row = _lock(bed)
    if admission and row.admission and row.admission != admission:
        return row  # the bed already belongs to someone else; never evict them
    _write(bed, next_status)
    _close_allocation(bed, admission, reason)
    refresh_ward_stats(row.ward)
    return row


def transfer(admission, patient, patient_name, old_bed, new_bed, reason=None, attending_physician=None, diagnosis=None):
    """Move a patient between beds atomically. Beds are locked in name order so two transfers cannot deadlock."""
    if old_bed == new_bed:
        host.throw(_("The patient is already in bed {0}.").format(new_bed))
    for name in sorted(filter(None, (old_bed, new_bed))):
        _lock(name)
    assign_bed(new_bed, admission, patient, patient_name, attending_physician, diagnosis)
    if old_bed:
        release_bed(old_bed, admission, reason or _("Transferred to {0}").format(new_bed))


def set_manual_status(bed, status):
    """Staff-driven change: Available, Reserved, Cleaning, Maintenance, Out of Service. Never Occupied."""
    if status not in MANUAL_STATUSES:
        host.throw(_("{0} cannot be set by hand. Occupy a bed by admitting a patient.").format(status))
    row = _lock(bed)
    if row.status == "Occupied":
        host.throw(_("Bed {0} is occupied. Discharge or transfer the patient first.").format(bed))
    _write(bed, status)
    refresh_ward_stats(row.ward)


# ---- allocation ledger (Bed Management) -------------------------------------------------------
def _open_allocation(bed, admission, patient, attending_physician=None, diagnosis=None):
    if host.db.exists("Bed Management", {"bed": bed, "patient_admission": admission, "allocation_status": "Active", "docstatus": 1}):
        return
    entry = host.new_doc("Bed Management")
    entry.update(
        {
            "bed": bed,
            "patient_admission": admission,
            "patient": patient,
            "attending_physician": attending_physician,
            "diagnosis": diagnosis,
            "allocated_datetime": now_datetime(),
            "allocation_status": "Active",
        }
    )
    entry.flags.from_bed_service = True
    entry.insert(ignore_permissions=True)
    entry.submit()


def _close_allocation(bed, admission, reason):
    filters = {"bed": bed, "allocation_status": "Active", "docstatus": 1}
    if admission:
        filters["patient_admission"] = admission
    for name in host.get_all("Bed Management", filters=filters, pluck="name"):
        host.db.set_value(
            "Bed Management",
            name,
            {"allocation_status": "Released", "released_datetime": now_datetime(), "release_reason": reason},
        )


# ---- ward counters ----------------------------------------------------------------------------
def ward_stats(ward):
    rows = host.get_all("Bed", filters={"ward": ward, "is_active": 1}, fields=["status"])
    by = {}
    for r in rows:
        by[r.status] = by.get(r.status, 0) + 1
    total = sum(by.values())
    occupied = by.get("Occupied", 0)
    return {
        "total_beds": total,
        "occupied_beds": occupied,
        "available_beds": by.get("Available", 0),
        "reserved_beds": by.get("Reserved", 0),
        "occupancy_rate": round(occupied / total * 100, 1) if total else 0.0,
    }


def refresh_ward_stats(ward):
    if not ward:
        return None
    stats = ward_stats(ward)
    host.db.set_value("Ward", ward, stats, update_modified=False)
    return stats
