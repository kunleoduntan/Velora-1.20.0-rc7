"""Refuse ambiguous legacy EnergyOne/Administration table ownership."""
from sqlalchemy import inspect
from velora import db, throw
from velora.db.tables import table_name

def check_legacy_maintenance_schema():
    with db.transaction() as conn:
        inspector = inspect(conn)
        old = table_name("Maintenance Request")
        if inspector.has_table(old):
            cols = {c["name"] for c in inspector.get_columns(old)}
            if {"operational_facility", "equipment_reference", "problem_description"} <= cols:
                throw("Legacy EnergyOne Maintenance Request table detected. Back up this database and migrate legacy operational maintenance records and references to Operational Maintenance Request before upgrading or installing Admin. No automatic destructive rename is performed.")
