"""Batch 44: release verification gates and test coverage helpers."""
REQUIRED_TEST_TYPES={"Unit","Metadata","Integration","End to End","Upgrade"}
def evaluate_release_gate(checks, test_cases, evidence):
    blockers=[]; warnings=[]; missing=[]
    for c in checks:
        status=c.get("status","Not Run")
        if status=="Failed" and c.get("mandatory",True): blockers.append(c.get("check_code") or c.get("check_name"))
        elif status in {"Not Run","Blocked","Warning"}: warnings.append(c.get("check_code") or c.get("check_name"))
    statuses=[t.get("test_status","Not Run") for t in test_cases]
    failed=[i for i,t in enumerate(test_cases) if t.get("mandatory_for_release") and t.get("test_status")!="Passed"]
    if failed: blockers.extend([test_cases[i].get("test_code") or f"test-{i+1}" for i in failed])
    seen={t.get("test_type") for t in test_cases if t.get("test_status")=="Passed"}
    missing=sorted(REQUIRED_TEST_TYPES-seen)
    if missing: warnings.extend(["Missing passed test type: "+x for x in missing])
    if not evidence: warnings.append("No release evidence recorded")
    return {"ready":not blockers,"blocking_failures":blockers,"warnings":warnings,"missing_test_types":missing,"passed_tests":statuses.count("Passed"),"failed_tests":statuses.count("Failed"),"test_count":len(test_cases)}
def validate_evidence(evidence):
    if not evidence or not evidence.get("evidence_reference"): return False,"evidence reference required"
    if evidence.get("verified") and not evidence.get("evidence_date"): return False,"verified evidence requires date"
    return True,None
