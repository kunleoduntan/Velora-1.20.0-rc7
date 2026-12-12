app_name = "carematrix"
app_guide = "docs/CURRENT-USER-MANUAL.html"
app_title = "CareMatrix"
app_description = "Hospital and healthcare management: patients, clinical care, inpatient, theatre, laboratory, radiology, pharmacy, billing and HMO claims."
required_apps = ["velora_notify"]  # native framework notification app; ERP is optional
required_velora = ">=1.19.42,<=1.20.0rc7"
required_packages = []
after_install = "carematrix.setup.after_install"
after_migrate = "carematrix.setup.after_migrate"

# ---------------------------------------------------------------------------------------------------------------------------------
# Document events
# ---------------------------------------------------------------------------------------------------------------------------------
# every signed clinical document writes (or refreshes) its entry in the patient's health folio; a folio failure never blocks clinical work
_FOLIO = "carematrix.utils.folio.on_source_change"
_SIGNED = {"on_submit": _FOLIO, "on_cancel": _FOLIO}  # a submitted document is immutable in Velora, so there is no update-after-submit event
_LIVE = {"on_update": _FOLIO, "before_delete": "carematrix.folio_security.on_source_delete"}

doc_events = {dt: dict(_SIGNED) for dt in (
    "Patient Encounter", "Medical Consultation", "Prescription", "Pharmacy Dispensing", "Lab Test Result", "Radiology Report", "Surgery",
    "Patient Admission", "Patient Discharge", "Medical Certificate", "Patient Immunization Record", "Patient Consent Form", "Patient Growth Chart")}
doc_events.update({dt: dict(_LIVE) for dt in ("Patient Referral", "Emergency Visit", "Care Plan", "HMO Authorization")})
doc_events["Emergency Visit"]["after_insert"] = "carematrix.utils.hmo.on_emergency_source"
doc_events["Patient Admission"]["after_insert"] = "carematrix.utils.hmo.on_emergency_source"
# a receipt posted in VeloraERP brings the Patient Invoice and any claim up to date
doc_events["Receipt"] = {
    "on_submit": "carematrix.carematrix.doctype.patient_payment.patient_payment.on_receipt_change",
    "on_cancel": "carematrix.carematrix.doctype.patient_payment.patient_payment.on_receipt_change",
}

# ---------------------------------------------------------------------------------------------------------------------------------
# Scheduler (Velora frequencies: every_tick / every_minute / hourly / daily; there is no cron syntax)
# ---------------------------------------------------------------------------------------------------------------------------------
scheduler_events = {
    "every_minute": ["carematrix.carematrix.doctype.emergency_visit.emergency_visit.flag_overdue_waits"],  # emergency visits waiting past their target
    "hourly": [
        "carematrix.carematrix.doctype.patient_appointment.patient_appointment.release_unpaid_appointments",  # free slots whose deposit never came
        "carematrix.carematrix.doctype.patient_appointment.patient_appointment.send_reminders",
    ],
    "daily": [
        "carematrix.utils.hmo.daily_hmo_jobs",
        "carematrix.carematrix.doctype.care_plan.care_plan.remind_care_plan_reviews",
        "carematrix.carematrix.doctype.patient_immunization_record.patient_immunization_record.mark_overdue_and_remind",
        "carematrix.carematrix.doctype.patient_consent_form.patient_consent_form.expire_consents",
        "carematrix.carematrix.doctype.lab_equipment.lab_equipment.refresh_equipment_status",
        "carematrix.utils.charges.daily_admission_billing",
        "carematrix.carematrix.doctype.patient_invoice.patient_invoice.mark_overdue_invoices",
        "carematrix.carematrix.doctype.health_insurance_policy.health_insurance_policy.expire_policies",
        "carematrix.carematrix.doctype.healthcare_patient.healthcare_patient.refresh_age_strings",
        "carematrix.carematrix.doctype.medication_order.medication_order.schedule_daily_doses",
        "carematrix.ledger.submit_pending",  # invoices held back by an approval workflow are posted once approved
    ],
}

api_routes_provider = "carematrix.api_routes"

# Record scopes for row policies: which health-folio entries a user may list (see carematrix/folio_security.py).
row_scope_provider = "carematrix.scopes"
doc_events["CareMatrix Settings"] = {"on_update": "carematrix.folio_security.sync_policies"}  # a changed capability-role table re-applies the folio policies


# Trusted installed-app validators; ERP owns invoice posting and settlement.
erp_sales_invoice_sources = {
    'Patient Invoice': 'carematrix.erp_invoice_source.validate_invoice',
    'HMO Capitation Run': 'carematrix.erp_invoice_source.validate_invoice',
}

# Reuse the native ERP noncash allocation lifecycle; no separate posting engine.
doc_events['Unapplied Settlement'] = {
    'before_submit': 'carematrix.erp_deposits.guard_settlement',
    'on_submit': 'carematrix.erp_deposits.on_settlement_change',
    'on_cancel': 'carematrix.erp_deposits.on_settlement_change',
}

linked_documents_provider = 'carematrix.erp_links'
for _dt in ('Sales Invoice','Receipt','Payment'):
    doc_events.setdefault(_dt,{})['before_cancel'] = 'carematrix.erp_links.guard_direct_cancellation'

    doc_events[_dt]['before_delete'] = 'carematrix.erp_links.guard_direct_cancellation'
doc_events['Payment']['before_submit'] = 'carematrix.erp_deposits.guard_refund'

# Native declarative App Hub metadata (Front Desk first, then the clinical and back-office departments).
# Generated from hub_config.SECTIONS by scripts/build_hub_definitions.py; tests/test_hub_definitions.py fails when the JSON is out of date.
import json as _json
from pathlib import Path as _Path
app_hubs = _json.loads((_Path(__file__).parent / "hub_definitions.json").read_text(encoding="utf-8"))

app_roles = __import__('json').loads((__import__('pathlib').Path(__file__).parent / 'roles_catalogue.json').read_text(encoding='utf-8'))
print_formats = __import__('json').loads((__import__('pathlib').Path(__file__).parent / 'print_formats.json').read_text(encoding='utf-8'))
fixtures = ['fixtures/starter_masters.json']
erp_chart_packs = ['chart_packs/chart_pack.json']


# Long hub groups are split into named sections (rules: hub_sections.json).
from velora.hub_sections import sectionise as _sectionise
app_hubs = _sectionise(app_name, app_hubs, __import__("json").loads((__import__("pathlib").Path(__file__).parent / "hub_sections.json").read_text(encoding="utf-8")))
