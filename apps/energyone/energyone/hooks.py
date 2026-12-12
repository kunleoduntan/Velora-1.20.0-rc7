app_name = "energyone"
app_guide = "docs/CURRENT-USER-MANUAL.html"
app_title = "EnergyOne"
app_description = "Standalone energy operations with optional embedded Velora ERP integration."
required_apps = ["velora_erp"]
required_velora = ">=1.19.28,<=1.20.0rc7"
required_packages = []
before_install = "energyone.migration_guard.check_legacy_maintenance_schema"
after_install = "energyone.setup.after_install"
before_uninstall = None
after_uninstall = None
before_migrate = "energyone.migration_guard.check_legacy_maintenance_schema"
after_migrate = "energyone.setup.after_migrate"
frontend_assets = []  # DocType scripts are served by the native client-script loader.
api_routes_provider = "energyone.api_routes"
doc_events = {
    "Meter Reading": {"on_submit": ["energyone.integration_events.enqueue_configured_event", "energyone.integration_events.enqueue_operational_automation_event"]},
    "Tank Dip": {"on_submit": "energyone.integration_events.enqueue_operational_automation_event"},
    "HSE Incident": {"on_submit": "energyone.integration_events.enqueue_operational_automation_event"},
    "Maintenance Work Order": {"on_submit": "energyone.integration_events.enqueue_operational_automation_event"},
    "Well Production Daily Report": {"on_submit": "energyone.integration_events.enqueue_operational_automation_event"},
    "Pipeline Operational Log": {"on_submit": "energyone.integration_events.enqueue_operational_automation_event"},
}
# Finance documents remain native ERP documents; only linked integration targets are observed.
doc_events["Meter Reading"]["before_cancel"] = "energyone.services.erp_lifecycle.guard_source_cancellation"
for _target in ("General Journal", "Payment", "Receipt", "Stock Entry"):
    doc_events[_target] = {
        "before_submit": "energyone.services.erp_lifecycle.guard_target_submission",
        "on_submit": "energyone.services.erp_lifecycle.sync_target_state",
        "on_cancel": "energyone.services.erp_lifecycle.sync_target_state",
        "after_delete": "energyone.services.erp_lifecycle.sync_target_state",
    }
scheduler_events = {"hourly": ["energyone.services.framework_runtime_adapters.initialize_framework_runtime_adapters", "energyone.services.erp_adapter.process_pending", "energyone.services.runtime_scheduler.run_framework_scheduler_tick", "energyone.services.integration_event_runtime.process_framework_event_queue"]}
job_handlers = {}

# Native declarative App Hub metadata.
import json as _json
from pathlib import Path as _Path
app_hubs = _json.loads((_Path(__file__).parent / "hub_definitions.json").read_text(encoding="utf-8"))

app_roles = __import__('json').loads((__import__('pathlib').Path(__file__).parent / 'roles_catalogue.json').read_text(encoding='utf-8'))
print_formats = __import__('json').loads((__import__('pathlib').Path(__file__).parent / 'print_formats.json').read_text(encoding='utf-8'))
erp_chart_packs = ['chart_packs/chart_pack.json']


# Long hub groups are split into named sections (rules: hub_sections.json).
from velora.hub_sections import sectionise as _sectionise
app_hubs = _sectionise(app_name, app_hubs, __import__("json").loads((__import__("pathlib").Path(__file__).parent / "hub_sections.json").read_text(encoding="utf-8")))
