"""Velora ProjectOne application lifecycle and provider declarations."""
app_title = "Velora ProjectOne"
app_description = "Enterprise project, programme and portfolio management."
app_guide = "docs/CURRENT-USER-MANUAL.html"
required_apps = ["velora_erp"]
required_velora = ">=1.19.27,<=1.20.0rc7"
required_packages = []
after_install = "velora_projectone.setup.after_install"
after_migrate = "velora_projectone.setup.after_migrate"
api_routes_provider = "velora_projectone.api_routes"
frontend_assets = ["projectone/doctype/project_financial_snapshot/project_financial_snapshot_component.js", "projectone/doctype/project_revenue_recognition/project_revenue_recognition_component.js", "frontend/projectone.css"]
# ProjectOne intentionally does not register accounting posting hooks.
doc_events = {}

app_roles = __import__('json').loads((__import__('pathlib').Path(__file__).parent / 'roles_catalogue.json').read_text(encoding='utf-8'))
print_formats = __import__('json').loads((__import__('pathlib').Path(__file__).parent / 'print_formats.json').read_text(encoding='utf-8'))
fixtures = ['fixtures/starter_masters.json']
erp_chart_packs = ['chart_packs/chart_pack.json']

# business-insight reports
app_hubs = [{'id': 'projectone', 'title': 'ProjectOne', 'blurb': 'Projects, budgets and delivery', 'groups': [{'name': 'Projects and planning', 'doctypes': ['Project', 'Project Portfolio', 'Project Programme', 'Project Type', 'Project Cost Category', 'Project Charter', 'Project Business Case', 'Project Stakeholder', 'Project Task', 'Project Milestone', 'Project Risk', 'Project Issue', 'Project Budget', 'Project Cost Actual', 'Project Timesheet', 'Project Change Request', 'Project Closure']}, {'name': 'Business insight reports', 'reports': ['Project Portfolio by Status', 'Project Cost Actuals by Category', 'Project Cost Actuals by Month', 'Project Tasks by Status', 'Project Risks by Category']}]}]


# Long hub groups are split into named sections (rules: hub_sections.json).
from velora.hub_sections import sectionise as _sectionise
app_hubs = _sectionise("velora_projectone", app_hubs, __import__("json").loads((__import__("pathlib").Path(__file__).parent / "hub_sections.json").read_text(encoding="utf-8")))
