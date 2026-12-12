app_title = "NexSure"
required_velora = ">=1.20.0rc7,<1.21"
app_hubs = [{'id': 'nexsure', 'title': 'NexSure', 'blurb': 'Insurance configuration, underwriting, restricted policy issuance and premium advances', 'groups': [{'name': 'Insurance configuration', 'doctypes': ['Insurer Profile', 'Class of Business', 'Underwriting Product', 'Premium Rating Table', 'Underwriting Product Version'], 'reports': ['Underwriting Product Configuration Summary']}, {'name': 'Underwriting preparation', 'doctypes': ['Underwriting Quotation', 'Underwriting Risk Assessment', 'Underwriting Authority', 'Underwriting Case'], 'reports': ['Underwriting Quotation Summary']}, {'name': 'Policy administration and premium advances', 'doctypes': ['Underwriting Review', 'Policy Contract', 'Policy Amendment', 'Coinsurance Arrangement', 'Premium Schedule'], 'reports': ['Policy Contract Preparation Summary']}, {'name': 'Claims preparation', 'doctypes': ['Loss Notification', 'Loss Claim', 'Claim Assessment', 'Claim Reserve Proposal', 'Claim Settlement Proposal', 'Claim Recovery Estimate'], 'reports': ['Loss Notification Summary']}]}]

app_hubs[0]["groups"].append({'name': 'Reinsurance preparation', 'doctypes': ['Reinsurer', 'Reinsurance Agreement', 'Reinsurance Cession Estimate', 'Reinsurance Recovery Estimate'], 'reports': ['Reinsurance Estimate Summary']})

app_hubs[0]["groups"].append({'name': 'Life assurance preparation', 'doctypes': ['Mortality Table', 'Life Product Terms', 'Life Premium Estimate', 'Beneficiary Nomination', 'Group Life Estimate', 'Life Benefit Estimate', 'Annuity Estimate', 'Policy Loan Estimate'], 'reports': ['Life Estimate Summary']})
app_hubs[0]['groups'].append({'name':'Actuarial and measurement preparation','doctypes':['Actuarial Discount Curve','Claims Development Estimate','IFRS 17 Contract Group','IFRS 17 Initial Measurement'],'reports':['IFRS 17 Measurement Scenario Summary']})
app_hubs[0]['groups'].append({'name':'Financial and regulatory preparation','doctypes':['Policy Balance Reconciliation','Solvency Scenario','Insurer Regulatory Return'],'reports':['Policy Reconciliation Review Summary','Solvency Scenario Summary','Insurer Regulatory Return Preparation Summary']})
app_hubs[0]['groups'].append({'name':'Distribution and operational monitoring','doctypes':['Underwriting Distribution Partner','Underwriting Commission Estimate','Policy Service Request','Policy Operational Follow Up'],'reports':['Underwriting Distribution Partner Summary','Underwriting Commission Estimate Summary','Policy Service Summary','Policy Operational Follow Up Summary']})

external_cash_source_contract = 1
erp_receipt_sources = {'Premium Advance Collection': 'velora_nexsure.premium_collection.validate_advance_receipt'}
app_hubs[0]['groups'][2]['doctypes'].append('Premium Advance Collection')

erp_payment_sources = {'Policy Premium Refund': 'velora_nexsure.transaction_closure.validate_payment', 'Claim Disbursement': 'velora_nexsure.transaction_closure.validate_payment'}
doc_events = {'Payment': {'on_submit': 'velora_nexsure.transaction_closure.payment_submitted', 'on_cancel': 'velora_nexsure.transaction_closure.payment_cancelled'}}
app_hubs[0]['groups'][2]['doctypes'].append('Policy Premium Refund')
app_hubs[0]['groups'][3]['doctypes'].extend(['Claim Admission', 'Claim Disbursement'])

app_hubs[0]['groups'][3]['doctypes'].append('Claim Reserve Movement')

app_hubs[0]['groups'][3]['reports'].extend(['Admitted Claim Balance Register', 'Posted Claim Reserve Movement Register', 'Posted Claim Disbursement Register'])
app_hubs[0]['groups'][2]['reports'].append('Posted Policy Premium Refund Register')

# Return Premium uses native hub metrics, cash source validation and print storage.
erp_payment_sources['Return Premium'] = 'velora_nexsure.transaction_closure.validate_payment'
app_hubs.append({'id':'return-premium','title':'Return Premium Centre','blurb':'Effective-dated termination, source-backed refunds and settlement reconciliation','icon':'bank','color':'#145e68','groups':[{'name':'Return Premium Operations','doctypes':['Return Premium'],'reports':['Return Premium Register','Return Premium Settlement Summary']}], 'overview': [
    {'id':'rp-approved','kind':'metric','target':'Return Premium','label':'Approved return premiums (NGN)','operation':'sum','field':'refund_amount','unit':'NGN','description':'Submitted refund obligations from the restricted operational route','submitted_only':True,'date_field':'transaction_date'},
    {'id':'rp-paid','kind':'metric','target':'Return Premium','label':'Posted refunds (NGN)','operation':'sum','field':'paid_amount','unit':'NGN','description':'Actual posted native Payment amounts; bank reconciliation separate','submitted_only':True,'date_field':'transaction_date'},
    {'id':'rp-outstanding','kind':'metric','target':'Return Premium','label':'Outstanding refunds (NGN)','operation':'sum','field':'outstanding_amount','unit':'NGN','description':'Approved return premium obligations awaiting actual financial settlement','submitted_only':True,'date_field':'transaction_date'},
    {'id':'rp-pending','kind':'metric','target':'Return Premium','label':'Draft cancellation requests','operation':'count','unit':'records','description':'Unsubmitted requests under review; no approved refund or coverage termination','filters':[['payment_status','=','Draft - not recognised']], 'date_field':'transaction_date'},
    {'id':'rp-report','kind':'report','target':'Return Premium Settlement Summary','label':'Refund settlement status'},
]})
after_install = 'velora_nexsure.setup.after_install'
after_migrate = 'velora_nexsure.setup.after_migrate'

app_hubs[0]['groups'][0]['doctypes'].append('Underwriting Accounting Settings')
app_hubs[0]['groups'][0]['reports'].append('Accounting Mapping Readiness')
app_hubs.append({'id':'premium-notes','title':'Premium Notes Centre','blurb':'Commercial premium documentation; actual cash and adjustment accounting remain with source transactions','groups':[{'name':'Premium Notes','doctypes':['Premium Note','Premium Advance Collection','Return Premium'],'reports':['Premium Note Register','Return Premium Register']}], 'overview':[
    {'id':'pn-debit','kind':'metric','target':'Premium Note','label':'Issued original debit notes','operation':'count','unit':'records','description':'Submitted commercial notes only; no separate GL posting','submitted_only':True,'filters':[['note_type','=','Original Debit Note']],'date_field':'transaction_date'},
    {'id':'pn-credit','kind':'metric','target':'Premium Note','label':'Issued return credit notes','operation':'count','unit':'records','description':'Submitted commercial notes only; no separate GL posting','submitted_only':True,'filters':[['note_type','=','Return Premium Credit Note']],'date_field':'transaction_date'},
    {'id':'pn-register','kind':'report','target':'Premium Note Register','label':'Issued note register'},
]})


# Long hub groups are split into named sections (rules: hub_sections.json).
from velora.hub_sections import sectionise as _sectionise
app_hubs = _sectionise('velora_nexsure', app_hubs, __import__("json").loads((__import__("pathlib").Path(__file__).parent / "hub_sections.json").read_text(encoding="utf-8")))

app_roles = __import__('json').loads((__import__('pathlib').Path(__file__).parent / 'roles_catalogue.json').read_text(encoding='utf-8'))
erp_chart_packs = ['chart_packs/chart_pack.json']
print_formats = __import__('json').loads((__import__('pathlib').Path(__file__).parent / 'print_formats.json').read_text(encoding='utf-8'))
