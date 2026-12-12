app_title = "NexEstate"
required_apps = []  # Framework is mandatory; ERP is an optional company-local integration.
required_velora = ""  # Compatibility is checked through framework interfaces.
before_install = "nexestate.compatibility.require_framework"
before_migrate = "nexestate.compatibility.require_framework"
app_hubs = [{'id': 'nexestate', 'title': 'NexEstate', 'blurb': 'Qualified master data foundation only', 'groups': [{'name': 'Property setup', 'doctypes': ['Estate', 'Estate Building', 'Estate Floor', 'Estate Phase', 'Estate Street', 'Estate Zone', 'Property', 'Property Classification', 'Property Type'], 'reports': ['NexEstate Property Status']}]}]

app_hubs[0]["groups"].append({"name":"People and reference data","doctypes":['Landlord', 'Tenant', 'Property Buyer', 'Property Lead', 'Utility Type', 'Complaint Category', 'Service Charge Category', 'Lead Source']})

app_hubs[0]["groups"].append({"name":"Master data reports","reports":["NexEstate Property by Estate","NexEstate Lead Pipeline","NexEstate Landlord Status","NexEstate Tenant Prospects"]})
app_hubs[0]["overview"]=[{"id":"properties","kind":"metric","target":"Property","label":"Registered properties","operation":"count","unit":"properties","description":"Available property master records only","filters":[["status","=","Available"]]},{"id":"portfolio","kind":"report","target":"NexEstate Property by Estate","label":"Property by estate"},{"id":"leads","kind":"report","target":"NexEstate Lead Pipeline","label":"Lead pipeline"}]
app_hubs[0]['groups'].append({'name':'Contracts and billing authorisations','doctypes':['Property Reservation','Lease Agreement','Rent Invoice']})
erp_sales_invoice_sources={'Rent Invoice':'nexestate.transactions.validate_erp_invoice'}
doc_events={'Sales Invoice':{'validate':'nexestate.transactions.guard_source'}}
app_hubs[0]['groups'].append({'name':'Property sales contracts','doctypes':['Estate Payment Plan','Sales Agreement']})
erp_sales_invoice_sources['Sales Agreement']='nexestate.sales_closure.validate_sale_invoice'

app_hubs[0]["groups"].append({"name":"Operational registers","doctypes":['NexEstate Facility', 'Complaint', 'NexEstate Maintenance Request', 'Legal Case', 'Insurance Policy']})

app_hubs[0]['groups'].append({'name':'Utility metering','doctypes':['Utility Tariff','Utility Meter','NexEstate Meter Reading'],'reports':['NexEstate Meter Status']})

erp_sales_invoice_sources['Utility Bill']='nexestate.utility_billing.validate_utility_invoice'
app_hubs[0]['groups'][-1]['doctypes'].append('Utility Bill')

external_cash_source_contract=1
external_advance_source_contract=1
erp_receipt_sources={'Landlord Collection':'nexestate.cash_closure.validate_collection_receipt','Security Deposit':'nexestate.cash_closure.validate_deposit_receipt'}
erp_payment_sources={'Landlord Settlement':'nexestate.cash_closure.validate_settlement_payment'}
erp_advance_sources={'Security Deposit':'nexestate.cash_closure.validate_advance_use'}
erp_sales_invoice_sources['Service Charge Invoice']='nexestate.service_charge.validate_invoice'
doc_events['Unapplied Settlement']={'on_submit':'nexestate.cash_closure.refresh_deposit','on_cancel':'nexestate.cash_closure.refresh_deposit'}
doc_events['Payment']={'on_submit':'nexestate.cash_closure.refresh_deposit','on_cancel':'nexestate.cash_closure.refresh_deposit'}
app_hubs[0]['groups'].append({'name':'Landlord and deposit accounting','doctypes':['Landlord Collection','Landlord Settlement','Security Deposit']})
app_hubs[0]['groups'].append({'name':'Service charges','doctypes':['Service Charge Budget','Service Charge Invoice']})

erp_sales_invoice_sources['Installment Schedule']='nexestate.instalments.validate_instalment_invoice'
scheduler_events={'daily':['nexestate.automation.daily']}
api_routes_provider='nexestate.portal'
app_hubs[0]['groups'].append({'name':'Escalation, instalments and handover','doctypes':['Rent Escalation Rule','Lease Renewal','Installment Schedule','Property Allocation']})

app_roles = __import__('json').loads((__import__('pathlib').Path(__file__).parent / 'roles_catalogue.json').read_text(encoding='utf-8'))
print_formats = __import__('json').loads((__import__('pathlib').Path(__file__).parent / 'print_formats.json').read_text(encoding='utf-8'))
fixtures = ['fixtures/starter_masters.json']
erp_chart_packs = ['chart_packs/chart_pack.json']
# business-insight reports
for _hub in app_hubs[:1]:
    _hub['groups'].append({'name': 'Business insight reports', 'reports': ['NexEstate Rent Billed by Month', 'NexEstate Rent Arrears by Tenant', 'NexEstate Rent Status Summary', 'NexEstate Leases by Status', 'NexEstate Lease Expiry Calendar', 'NexEstate Deposits Held by Status', 'NexEstate Service Charge Outstanding by Estate', 'NexEstate Landlord Settlements by Landlord', 'NexEstate Sales by Status', 'NexEstate Properties by Type and Status']})
