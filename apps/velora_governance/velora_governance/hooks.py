app_name = "velora_governance"
app_title = "Velora Governance"
app_description = "Corporate governance, board management, corporate secretarial, compliance and sustainability reporting."
app_guide = "docs/CURRENT-USER-MANUAL.html"
required_apps = []
required_velora = ">=1.19.27,<=1.20.0rc7"
required_packages = ["reportlab>=4.0", "python-docx>=1.1"]   # PDF and Word export of board and governance reports
before_install = None
after_install = "velora_governance.setup.after_install"
before_uninstall = None
after_uninstall = None
before_migrate = None
after_migrate = "velora_governance.setup.after_migrate"
frontend_assets = []
api_routes_provider = "velora_governance.api_routes"
doc_events = {
    "Board Action": {"on_update": "velora_governance.governance.services.governance_automation_event_trigger.on_source_update"},
    "Governance Obligation": {"on_update": "velora_governance.governance.services.governance_automation_event_trigger.on_source_update"},
    "Corporate Filing": {"on_update": "velora_governance.governance.services.governance_automation_event_trigger.on_source_update"},
    "Annual Return": {"on_update": "velora_governance.governance.services.governance_automation_event_trigger.on_source_update"},
    "Regulatory Correspondence": {"on_update": "velora_governance.governance.services.governance_automation_event_trigger.on_source_update"},
    "Sustainability Data Collection Task": {"on_update": "velora_governance.governance.services.governance_automation_event_trigger.on_source_update"},
}
scheduler_events = {
    "daily": [
        "velora_governance.jobs.daily_governance_maintenance",
        "velora_governance.jobs.daily_generate_governance_automation",
    ],
    "hourly": ["velora_governance.jobs.hourly_execute_governance_automation",
        "velora_governance.jobs.hourly_governance_exception_escalations"],
}
job_handlers = {}

app_roles = __import__('json').loads((__import__('pathlib').Path(__file__).parent / 'roles_catalogue.json').read_text(encoding='utf-8'))

app_hubs = __import__('json').loads((__import__('pathlib').Path(__file__).parent / 'hub_definitions.json').read_text(encoding='utf-8'))
