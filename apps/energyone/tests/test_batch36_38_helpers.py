import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import pytest
from energyone.services.field_experience import validate_form_schema,validate_assignment,validate_checklist
from energyone.services.job_orchestration import validate_schedule,validate_retry_policy,retry_delay,job_idempotency_key
from energyone.services.reporting_export import validate_catalogue,validate_request,validate_delivery
def test_field_schema_valid_and_duplicates():
    ok,err=validate_form_schema({"fields":[{"fieldname":"pressure","type":"number"},{"fieldname":"photo","type":"photo"}]}); assert ok and not err
    ok,err=validate_form_schema({"fields":[{"fieldname":"x","type":"text"},{"fieldname":"x","type":"gps"}]}); assert not ok and any("duplicate" in e for e in err)
def test_assignment_dates_and_profile_requirement():
    ok,err=validate_assignment({"task_reference":"T1","assigned_to_reference":"U1","status":"Assigned","scheduled_start":"2026-12-02","scheduled_end":"2026-12-01"}); assert not ok and len(err)==2
def test_checklist_duplicate_ids():
    ok,err=validate_checklist([{"id":"a","label":"Check"},{"id":"a","label":"Again"}]); assert not ok
def test_schedule_interval_and_custom():
    ok,err=validate_schedule({"frequency":"Interval","interval_minutes":5,"max_concurrent_runs":1,"retry_policy_json":"{}"}); assert ok
    ok,err=validate_schedule({"frequency":"Interval","interval_minutes":0,"max_concurrent_runs":0,"retry_policy_json":"{}"}); assert not ok
    ok,err=validate_schedule({"frequency":"Custom","schedule_expression":"","max_concurrent_runs":1,"retry_policy_json":"{}"}); assert not ok
def test_retry_policy_and_backoff():
    p={"max_attempts":4,"initial_delay_seconds":5,"max_delay_seconds":30,"retryable_errors_json":"[]","backoff_strategy":"Exponential"}; assert validate_retry_policy(p)[0]
    assert retry_delay(p,4)==30
    p["max_delay_seconds"]=2; assert not validate_retry_policy(p)[0]
def test_idempotency_deterministic():
    assert job_idempotency_key("S","event1")==job_idempotency_key("S","event1") and job_idempotency_key("S","event1")!=job_idempotency_key("S","event2")
def test_report_catalogue_and_request():
    assert validate_catalogue({"report_code":"R","report_reference":"X","formats_json":"[\"Excel\",\"PDF\"]","parameter_schema_json":"{}"})[0]
    assert not validate_catalogue({"report_code":"R","report_reference":"X","formats_json":"[\"CSV\"]","parameter_schema_json":"{}"})[0]
    assert validate_request({"output_format":"Excel","catalogue":"R","requested_by_reference":"U","parameters_json":"{}"})[0]
    assert not validate_request({"output_format":"CSV","catalogue":"R","requested_by_reference":"U","parameters_json":"{}"})[0]
def test_delivery_validation():
    assert validate_delivery({"delivery_method":"Download","status":"Pending"})[0]
    assert not validate_delivery({"delivery_method":"Notification","status":"Failed"})[0]
