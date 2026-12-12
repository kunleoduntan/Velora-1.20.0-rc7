app_title = "Velora Admin"
app_description = "Administrative management application for the Velora platform."
app_guide = "docs/CURRENT-USER-MANUAL.html"
required_apps = ["velora_erp"]
required_velora = ">=1.19.27,<=1.20.0rc7"
required_packages = []
api_routes_provider = "velora_admin.api_routes"
scheduler_events = {"daily": ["velora_admin.administration.service_operations.daily_service_maintenance", "velora_admin.administration.universal_admin.run_daily_admin_automation", "velora_admin.administration.renewal_management.daily_renewal_scan"]}

app_roles = __import__('json').loads((__import__('pathlib').Path(__file__).parent / 'roles_catalogue.json').read_text(encoding='utf-8'))

app_hubs = __import__('json').loads((__import__('pathlib').Path(__file__).parent / 'hub_definitions.json').read_text(encoding='utf-8'))
