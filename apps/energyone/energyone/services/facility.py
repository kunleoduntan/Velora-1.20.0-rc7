"""Standalone EnergyOne facility-code services."""
from __future__ import annotations
from velora import get_list, throw
from velora.naming import next_in_series

def region_code(region_name: str) -> str:
    rows = get_list("Region", filters={"name": region_name}, fields=["name", "region_code", "is_group", "disabled"], limit=1, ignore_permissions=True)
    if not rows: throw(f"Region {region_name} does not exist.")
    region = rows[0]
    if region.get("disabled"): throw("The selected Region is disabled.")
    if region.get("is_group"): throw("Choose a leaf Region, not a group Region.")
    code = str(region.get("region_code") or "").strip().upper()
    if not code: throw("The selected Region has no Region Code.")
    return code

def generate_facility_code(region_name: str, kind: str, existing: str = "") -> str:
    if existing: return str(existing).strip().upper()
    prefix = f"{region_code(region_name)}-{kind}-"
    return f"{prefix}{next_in_series(prefix):04d}"
