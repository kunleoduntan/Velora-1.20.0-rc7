app_title = "GovernmentOne"
app_description = "Public sector configuration foundation (alpha)."
required_apps = ["velora_erp"]
required_velora = "==1.20.0rc7"
app_hubs = [{'id': 'governmentone', 'title': 'GovernmentOne', 'blurb': 'Institutional setup and public-sector reference data', 'icon': 'bank', 'groups': [{'name': 'Institutional setup', 'doctypes': ['Government', 'MDA Type', 'MDA', 'Geographic Area', 'Fund', 'Funding Source', 'Programme', 'Classification']}, {'name': 'Financial and procurement configuration', 'doctypes': ['Revenue Phasing', 'Procurement Method']}]}]

app_hubs[0]['groups'].append({'name':'Budget preparation','doctypes':['Budget Call','Budget Ceiling','MDA Budget']})
app_hubs[0]['groups'].append({'name':'Budget authority and controls','doctypes':['Appropriation','Budget Revision','Budget Release','Commitment','Commitment Release','Budget Obligation']})

app_hubs[0]['groups'].append({'name':'Revenue planning','doctypes':['Revenue Estimate']})
app_hubs[0]['groups'].append({'name':'Budget reporting','reports':['Government Budget Position','Government Revenue Plan','Government Commitment Balance']})

# Native ERP events, only for explicitly linked government procurement.
doc_events = {
    'Purchase Order': {'before_submit':'velora_governmentone.erp_integration.before_order_submit','before_cancel':'velora_governmentone.erp_integration.before_order_cancel'},
    'Purchase Invoice': {'before_submit':'velora_governmentone.erp_integration.before_invoice_submit','on_submit':'velora_governmentone.erp_integration.after_invoice_submit','before_cancel':'velora_governmentone.erp_integration.before_invoice_cancel'},
    'Payment': {'before_submit':'velora_governmentone.erp_integration.before_payment_submit','on_submit':'velora_governmentone.erp_integration.after_payment_submit','before_cancel':'velora_governmentone.erp_integration.before_payment_cancel'},
    'Unapplied Settlement': {'before_submit':'velora_governmentone.erp_integration.before_unapplied_submit'},
    'Purchase Return': {'before_submit':'velora_governmentone.erp_integration.before_purchase_return'},
}

app_hubs[0]['groups'].append({'name':'Revenue and treasury','doctypes':['Treasury Account','Revenue Receipt','Revenue Remittance','Treasury Transfer'],'reports':['Government Revenue Performance','Government Treasury Transfer Reconciliation','Government Remittance Deductions']})
# Multiple handlers share the same native transaction.
for _event,_fn in [('before_submit','before_cash_submit'),('on_submit','after_cash_submit'),('before_cancel','before_cash_cancel')]:
    _path='velora_governmentone.revenue_treasury.'+_fn
    doc_events['Payment'][_event]=[doc_events['Payment'][_event],_path]
    doc_events.setdefault('Receipt',{})[_event]=_path
doc_events['Receipt']['before_delete']='velora_governmentone.revenue_treasury.before_receipt_delete'
doc_events['Purchase Order']['before_delete']='velora_governmentone.erp_integration.before_order_delete'
# Existing Desk consumes these metadata widgets without a frontend rebuild.
app_hubs[0]['overview'] = [
    {'id':'approved-budgets','kind':'metric','target':'Appropriation','label':'Submitted appropriations','operation':'count','submitted_only':True,'unit':'documents','description':'Active appropriation records'},
    {'id':'commitments','kind':'metric','target':'Commitment','label':'Submitted commitments','operation':'count','submitted_only':True,'unit':'documents','description':'Active commitment records, not outstanding monetary balances'},
    {'id':'revenue-receipts','kind':'metric','target':'Revenue Receipt','label':'Revenue authorisations','operation':'count','submitted_only':True,'unit':'documents','description':'Authorisations; actual revenue requires native receipt posting'},
    {'id':'treasury-transfers','kind':'metric','target':'Treasury Transfer','label':'Transfer authorisations','operation':'count','submitted_only':True,'unit':'documents','description':'Authorisations; see reconciliation for matching status'},
] + [{'id':k,'kind':'report','target':r,'label':r} for k,r in [
    ('budget-position','Government Budget Position'),('commitment-balances','Government Commitment Balance'),('revenue-plan','Government Revenue Plan'),('revenue-performance','Government Revenue Performance'),('remittance-deductions','Government Remittance Deductions'),('transfer-reconciliation','Government Treasury Transfer Reconciliation')]]
app_hubs[0]['groups'].append({'name':'Financial statements (preliminary)','reports':['Government Financial Position','Government Financial Performance']})

app_roles = __import__('json').loads((__import__('pathlib').Path(__file__).parent / 'roles_catalogue.json').read_text(encoding='utf-8'))
print_formats = __import__('json').loads((__import__('pathlib').Path(__file__).parent / 'print_formats.json').read_text(encoding='utf-8'))
fixtures = ['fixtures/starter_masters.json']
erp_chart_packs = ['chart_packs/chart_pack.json']
# business-insight reports
for _hub in app_hubs[:1]:
    _hub['groups'].append({'name': 'Business insight reports', 'reports': ['Government Revenue by MDA', 'Government Revenue by Month', 'Government Commitments by MDA', 'Government Commitments by Funding Source', 'Government Releases by Type', 'Government Budgets by MDA']})
