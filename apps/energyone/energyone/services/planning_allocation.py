"""Pure validation and reconciliation helpers for EnergyOne operational planning."""
from datetime import date, datetime

def validate_period(start, end):
    if not start or not end: return False, "Both period dates are required."
    if str(end) < str(start): return False, "Period end must be on or after period start."
    return True, ""

def allocation_factor_total(records, tolerance=0.0001):
    total = sum(float(r.get("allocation_factor") or 0) for r in records)
    return total, abs(total - 100.0) <= tolerance

def allocation_quantity(measured, factor):
    measured=float(measured or 0); factor=float(factor or 0)
    if measured < 0: raise ValueError("Measured quantity cannot be negative.")
    if factor < 0 or factor > 100: raise ValueError("Allocation factor must be between 0 and 100.")
    return measured * factor / 100.0

def reconciliation(measured, allocated):
    measured=float(measured or 0); allocated=float(allocated or 0)
    if measured < 0 or allocated < 0: raise ValueError("Reconciliation totals cannot be negative.")
    variance=allocated-measured
    pct=(variance/measured*100.0) if measured else (0.0 if allocated==0 else None)
    return {"variance": variance, "variance_percent": pct}

def validate_schedule(start, end):
    if not start or not end: return False, "Both schedule timestamps are required."
    if str(end) <= str(start): return False, "Scheduled end must be after scheduled start."
    return True, ""
