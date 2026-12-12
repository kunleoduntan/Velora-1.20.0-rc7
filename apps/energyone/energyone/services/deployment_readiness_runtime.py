"""Batch 47: deployment and upgrade readiness gates."""
REQUIRED_CHECKS={"Framework Compatibility","Source Package Integrity","Metadata Registry","Database Backup","Migration Plan","Scheduler Configuration","Secrets Configuration","Permissions Review","Rollback Plan","Integration Smoke Test"}
BLOCKING_STATUSES={"Failed","Blocked","Not Run"}
def evaluate_deployment(profile, checks, upgrade_steps=None):
    blockers=[]; warnings=[]; check_map={c.get("check_name"):c for c in checks}
    for name in sorted(REQUIRED_CHECKS):
        c=check_map.get(name)
        if not c: blockers.append(f"Missing required check: {name}"); continue
        if c.get("status") in BLOCKING_STATUSES and c.get("mandatory",True): blockers.append(f"{name}: {c.get('status')}")
        elif c.get("status")=="Warning": warnings.append(f"{name}: warning")
    if not profile.get("target_version"): blockers.append("target version required")
    if profile.get("environment") not in {"Development","Test","Staging","Production"}: blockers.append("valid deployment environment required")
    steps=upgrade_steps or []
    if profile.get("upgrade_required") and not steps: blockers.append("upgrade plan steps required")
    failed_steps=[s.get("step_code") for s in steps if s.get("mandatory",True) and s.get("status")!="Passed"]
    blockers.extend([f"Upgrade step incomplete: {x}" for x in failed_steps])
    return {"ready":not blockers,"blockers":blockers,"warnings":warnings,"required_checks":len(REQUIRED_CHECKS),"completed_checks":sum(1 for c in checks if c.get("status")=="Passed"),"upgrade_step_count":len(steps)}
def validate_upgrade_step(step):
    errors=[]
    if not step.get("step_code"): errors.append("step code required")
    if not step.get("description"): errors.append("step description required")
    if step.get("sequence") is None or step.get("sequence",0)<1: errors.append("positive sequence required")
    if step.get("status") not in {"Pending","Running","Passed","Failed","Skipped"}: errors.append("invalid step status")
    if step.get("status")=="Passed" and not step.get("evidence_reference"): errors.append("passed step requires evidence")
    return not errors,errors
def validate_backup_evidence(evidence):
    errors=[]
    if not evidence.get("backup_reference"): errors.append("backup reference required")
    if not evidence.get("backup_timestamp"): errors.append("backup timestamp required")
    if not evidence.get("restore_test_status"): errors.append("restore test status required")
    if evidence.get("restore_test_status")!="Passed": errors.append("backup restore test must pass")
    return not errors,errors
