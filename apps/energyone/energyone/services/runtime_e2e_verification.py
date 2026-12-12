"""Batch 59: deterministic runtime verification and release-gate evidence."""
from datetime import datetime, timezone

REQUIRED_RUNTIME_CHECKS = ("automation_configuration", "operations_snapshot", "event_queue_contract", "mobile_sync_contract", "scheduler_contract")


def evaluate_runtime_verification(check_results, *, package_integrity=True, metadata_registry=True, migration_review=True, now=None):
    results = list(check_results or [])
    by_name = {r.get("check_name"): r for r in results}
    missing = [name for name in REQUIRED_RUNTIME_CHECKS if name not in by_name]
    failed = [name for name, result in by_name.items() if result.get("status") != "Passed"]
    blockers = [f"Missing runtime verification: {name}" for name in missing]
    blockers += [f"Runtime verification failed: {name}" for name in failed]
    if not package_integrity: blockers.append("Source package integrity check failed")
    if not metadata_registry: blockers.append("Framework metadata registry validation failed")
    if not migration_review: blockers.append("Migration review not passed")
    return {"ready_for_release": not blockers, "blockers": blockers,
            "passed_checks": sum(1 for r in results if r.get("status") == "Passed"),
            "required_checks": len(REQUIRED_RUNTIME_CHECKS), "generated_at": (now or datetime.now(timezone.utc)).isoformat(),
            "evidence": [{"check_name": r.get("check_name"), "status": r.get("status"), "evidence_reference": r.get("evidence_reference"), "summary": r.get("summary")} for r in results]}


def validate_runtime_check(check):
    errors=[]
    if not check.get("check_name"): errors.append("check name required")
    if check.get("status") not in {"Pending", "Passed", "Failed", "Blocked", "Warning"}: errors.append("invalid status")
    if check.get("status") == "Passed" and not check.get("evidence_reference"): errors.append("passed check requires evidence reference")
    if check.get("status") == "Failed" and not check.get("summary"): errors.append("failed check requires summary")
    return not errors, errors
