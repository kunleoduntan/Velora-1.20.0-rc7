import json
from pathlib import Path
app_name = "pmsone"
app_guide = "docs/CURRENT-USER-MANUAL.html"
app_title = "PMSOne"
app_description = "Native hospitality operations and controlled ERP billing"
required_apps = []
required_velora = ">=1.20.0rc6,<=1.20.0rc7"
required_packages = []
after_install = "pmsone.setup.ensure_roles"
after_migrate = "pmsone.setup.ensure_roles"
app_hubs = json.loads((Path(__file__).parent / "hub_definitions.json").read_text())
# Trusted native installed-app extension; ERP continues to own pricing, tax, approval and posting.
erp_sales_invoice_sources = {'PMS Billing Request': 'pmsone.hospitality.validate_erp_invoice', 'PMS Split Billing': 'pmsone.closure.validate_split_invoice'}
doc_events = {'Sales Invoice': {'validate': 'pmsone.hospitality.guard_invoice_source'}}
doc_events['Stock Entry'] = {'validate':'pmsone.closure.guard_kitchen_issue'}

erp_sales_invoice_sources['PMS Walk-in Billing']='pmsone.finalisation.validate_walkin_invoice'

frontend_assets = ["public/operations_console.js", "public/operations_console.css"]

# Stage 1: enforce reservation ownership after native ERP validation/locking.
doc_events['Unapplied Settlement'] = {'before_submit':'pmsone.deposit_integration.guard_application'}
doc_events['Receipt'] = {'before_cancel':'pmsone.deposit_integration.guard_original_receipt'}

app_roles = __import__('json').loads((__import__('pathlib').Path(__file__).parent / 'roles_catalogue.json').read_text(encoding='utf-8'))
print_formats = __import__('json').loads((__import__('pathlib').Path(__file__).parent / 'print_formats.json').read_text(encoding='utf-8'))
erp_chart_packs = ['chart_packs/chart_pack.json']
