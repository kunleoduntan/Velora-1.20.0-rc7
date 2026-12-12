"""Bounded, non-mutating calculations for the native form preview API.

These are scenarios, not document validation, approval, or posting. Never call a
posting controller or bypass read permissions to build a preview.
"""
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from types import SimpleNamespace
from velora import get_doc, get_list, get_count, registry, throw
from velora.exceptions import PermissionDenied
from velora.permissions import check_permission, field_access


def number(value, label, maximum=Decimal('1000000000000000')):
    try:
        v = Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError):
        throw(f'{label} must be numeric.')
    if not v.is_finite() or v < 0 or v > maximum:
        throw(f'{label} is outside the supported preview range.')
    return v


def integer(value, label, maximum=600):
    n = number(value, label, Decimal(maximum))
    if n != int(n):
        throw(f'{label} must be a whole number.')
    return int(n)


def day(value):
    try:
        return date.fromisoformat(str(value))
    except (ValueError, TypeError):
        throw('Enter a valid date.')


def visible(doctype, fields):
    if any(field_access(doctype, f) == 'hidden' for f in fields):
        raise PermissionDenied(f'Read access to {doctype} calculation fields is required.')


def read(doctype, name, fields):
    if not isinstance(name, str) or not name or len(name)>250:
        throw(f'Select a valid {doctype}.')
    doc = get_doc(doctype, name)
    visible(doctype, fields)
    return doc


def employee_loan(b):
    from .payroll_documents import loan_schedule
    p=number(b.get('principal_amount'), 'Principal')
    r=number(b.get('annual_interest_rate',0), 'Annual interest rate', Decimal(1200))
    m=integer(b.get('term_months'), 'Term')
    first=day(b.get('first_repayment_date'))
    if first <= day(b.get('loan_date')): throw('First repayment must be after the loan date.')
    try:
        rows=loan_schedule(principal=p,annual_rate=r,months=m,first_date=first,method=b.get('repayment_method'))
    except (ValueError, OverflowError, InvalidOperation) as e:
        throw(f'Cannot calculate schedule: {e}')
    return {'schedule':rows,'total_interest':sum(x['interest_amount'] for x in rows),'total_repayment':sum(x['total_due'] for x in rows)}


def visible_rate_history(facility, start, initial_rate):
    """Fail closed if the caller cannot read the complete relevant amendment set.
    The privileged count is only a completeness guard; no hidden row values are returned or used.
    """
    from velora_erp.treasury.service import changes_interest_rate
    fields=('facility','effective_date','new_interest_rate','change_interest_rate','docstatus')
    visible('Facility Amendment',fields)
    filters=[['facility','=',facility],['docstatus','=',1],['effective_date','>',start]]
    rows=get_list('Facility Amendment',filters=filters,fields=['effective_date','new_interest_rate','change_interest_rate'],order_by='effective_date asc, name asc',limit=1000)
    if len(rows)!=get_count('Facility Amendment',filters=filters,ignore_permissions=True):
        raise PermissionDenied('Complete readable facility rate history is required for this preview.')
    # Use the same explicit zero-rate convention as the treasury engine.
    return [(start,initial_rate)]+[(day(r['effective_date']),number(r['new_interest_rate'],'Recorded rate',Decimal(1200))) for r in rows if changes_interest_rate(r)]


def financing(b):
    from velora_erp.treasury import service as svc, engine as eng
    fields=('status','start_date','expiry_date','interest_rate_type','interest_rate','repayment_structure','repayment_frequency','default_tenor_months','grace_period_months','day_count_basis')
    fac=read('Financing Facility',b.get('facility'),fields)
    if fac.docstatus != 1 or fac.status != 'Active': throw('Select an active submitted facility.')
    if fac.interest_rate_type not in ('Fixed','Floating'): throw('Unsupported facility interest rate type.')
    start=day(b.get('drawdown_date'))
    if not day(fac.start_date)<=start<=day(fac.expiry_date): throw('Drawdown date is outside the facility term.')
    amount=number(b.get('amount'),'Drawdown amount')
    rate=number(fac.interest_rate if b.get('interest_rate') in (None,'') else b['interest_rate'],'Rate',Decimal(1200))
    term=integer(b.get('tenor_months') or fac.default_tenor_months,'Tenor')
    grace=integer((fac.grace_period_months or 0) if b.get('grace_period_months') in (None,'') else b['grace_period_months'],'Grace period')
    structure=b.get('repayment_structure') or fac.repayment_structure
    frequency=b.get('repayment_frequency') or fac.repayment_frequency
    basis=fac.day_count_basis or 'Actual/365'
    if frequency not in eng.MONTHS or basis not in eng.BASES: throw('Unsupported repayment frequency or day count basis.')
    try:
        timeline=visible_rate_history(b['facility'],start,rate) if fac.interest_rate_type=='Floating' else None
        rows=svc.schedule_rows(dict(amount=amount,drawdown_date=start,interest_rate=rate,interest_rate_type=fac.interest_rate_type,repayment_structure=structure,repayment_frequency=frequency,tenor_months=term,grace_period_months=grace,day_count_basis=basis),timeline=timeline)
    except (ValueError, OverflowError, InvalidOperation) as e:
        throw(f'Cannot calculate schedule: {e}')
    return {'rate_type':fac.interest_rate_type,'schedule':rows,'maturity_date':rows[-1]['due_date'],'total_interest':sum(x['interest_due'] for x in rows),'total_repayment':sum(x['total_due'] for x in rows)}


def salary(b):
    from .payroll_engine import calculate_payroll, PayrollCalculationError, check_expression
    s=read('Salary Structure',b.get('salary_structure'),('disabled','components'))
    if s.docstatus!=1 or s.disabled: throw('Select an active submitted salary structure.')
    fields=('component_code','component_type','calculation_type','amount','rate','formula','condition','prorate_by_attendance','sequence','pensionable','taxable','reduces_taxable_income')
    visible('Salary Structure Component',fields)
    components=[]
    for x in s.components:
        if x.calculation_type not in ('Fixed','Percentage of Base','Percentage of Gross','Percentage of Pensionable Gross','Formula') or x.component_type not in ('Earning','Deduction','Employer Contribution') or x.prorate_by_attendance:
            throw('This structure requires the full Payroll Run calculation (tax, input, formula, attendance or recovery rules). No partial net-pay estimate is shown.')
        components.append({f:getattr(x,f,None) for f in fields})
    if not components or len(components)>250: throw('Unsupported number of salary components for preview.')
    try:
        known={'base_salary','gross','net','taxable_gross','pensionable_gross'}
        for component in sorted(components,key=lambda x:(int(x.get('sequence') or 100),str(x.get('component_code') or ''))):
            expressions=[(component.get('condition'),'condition')]
            if component['calculation_type']=='Formula': expressions.append((component.get('formula'),'formula'))
            for expression,kind in expressions:
                if len(str(expression or ''))>2000: throw('Preview expression is too long.')
                unknown=check_expression(expression,kind)-known
                if unknown: throw('This structure requires the full Payroll Run context: '+', '.join(sorted(unknown)))
            known.add(component['component_code'])
        result=calculate_payroll(base_salary=number(b.get('base_salary'),'Base salary'),components=components)
    except (PayrollCalculationError, InvalidOperation, OverflowError) as e:
        throw(str(e))
    return {k:result[k] for k in ('gross_earnings','employee_deductions','employer_contributions','net_pay','total_employer_cost')}


def depreciation(b):
    from .doctype.fixed_asset_depreciation_run.fixed_asset_depreciation_run import depreciation_amount, days_between, component_depreciation_values, money
    fields=('status','asset_category','components','depreciation_method','residual_value','carrying_amount','useful_life_months','depreciation_rate','total_units_of_production','units_produced_to_date','depreciation_start_date','acquisition_date','last_depreciation_date')
    if not b.get('depreciation_book'): throw('Select a depreciation book explicitly for this preview.')
    book=read('Fixed Asset Depreciation Book',b['depreciation_book'],('book_type','disabled'))
    if book.disabled or book.book_type not in ('Financial','Tax','Management'): throw('Select an active depreciation book.')
    start,end=day(b.get('period_start')),day(b.get('period_end'))
    if end<start or day(b.get('posting_date'))<end: throw('Check the period and posting dates.')
    items=b.get('lines')
    if not isinstance(items,list) or not 1<=len(items)<=100: throw('Select 1–100 assets for the preview.')
    visible('Fixed Asset Depreciation Run',('total_depreciation','lines','component_lines'))
    visible('Fixed Asset Depreciation Line',('asset','opening_carrying_amount','depreciation_amount','closing_carrying_amount'))
    visible('Fixed Asset Component Depreciation Line',('asset','component_code','units_produced','opening_carrying_amount','depreciation_amount','closing_carrying_amount'))
    total=Decimal(0); seen=set(); rows=[]; component_rows=[]
    supplied=b.get('component_lines') or []
    if not isinstance(supplied,list) or len(supplied)>1000: throw('Select at most 1,000 component rows.')
    units={}
    for x in supplied:
        if not isinstance(x,dict): throw('Invalid component row.')
        key=(str(x.get('asset') or ''),str(x.get('component_code') or ''))
        if key in units: throw('Duplicate component row.')
        units[key]=number(x.get('units_produced') or 0,'Component units produced')
    for x in items:
        if not isinstance(x,dict): throw('Invalid asset row.')
        a=read('Fixed Asset',x.get('asset'),fields)
        if a.name in seen or a.status not in ('Active','Leased'): throw('Preview requires distinct active assets.')
        seen.add(a.name)
        cat=read('Fixed Asset Category',a.asset_category,('default_depreciation_method','default_reducing_balance_rate'))
        calc=a
        if book.book_type!='Financial':
            f={'asset':a.name,'depreciation_book':b['depreciation_book']}
            visible('Fixed Asset Book Balance',('asset','depreciation_book'))
            balances=get_list('Fixed Asset Book Balance',filters=f,fields=['name'],limit=2)
            if len(balances)!=1 or get_count('Fixed Asset Book Balance',filters=f,ignore_permissions=True)!=1: throw('Exactly one readable book balance is required.')
            calc=read('Fixed Asset Book Balance',balances[0]['name'],tuple(k for k in fields if k not in ('status','asset_category','components','acquisition_date')))
        origin=day(calc.depreciation_start_date or a.depreciation_start_date or a.acquisition_date)
        if calc.last_depreciation_date:
            if start!=day(calc.last_depreciation_date)+timedelta(days=1): throw('Depreciation periods cannot overlap or leave gaps.')
        elif start>origin: throw('First period must begin on or before the depreciation start date.')
        effective=max(start,origin)
        if end<effective: throw('Period precedes depreciation commencement.')
        if a.components and book.book_type=='Financial':
            visible('Fixed Asset Component',('component_code','status','depreciation_start_date','last_depreciation_date','depreciation_method','acquisition_cost','revaluation_adjustment','residual_value','carrying_amount','useful_life_months','depreciation_rate','total_units_of_production','units_produced_to_date','impairment_ceiling_carrying_amount'))
            details=[]
            for comp in a.components:
                if comp.status=='Disposed': continue
                v=component_depreciation_values(a,comp,cat,start,end,units.pop((a.name,comp.component_code),Decimal(0)))
                details.append({'asset':a.name,**v})
            if not details: throw('No active components to depreciate.')
            component_rows.extend(details)
            amount=money(sum(v['depreciation_amount'] for v in details)); opening=sum(v['opening_carrying_amount'] for v in details)
        else:
            amount=depreciation_amount(calc,cat,days_between(effective,end),number(x.get('units_produced') or 0,'Units produced'),max(0,(effective-origin).days))
            opening=Decimal(str(calc.carrying_amount))
        if amount<=0: throw('No depreciation is due for a selected asset.')
        rows.append({'asset':a.name,'depreciation_amount':amount,'opening_carrying_amount':opening,'closing_carrying_amount':opening-amount})
        total+=amount
    if units: throw('Component inputs must refer to active components in the selected financial book.')
    return {'rows':rows,'component_rows':component_rows,'total_depreciation':money(total)}


def landed_cost(b):
    from .landed_cost import calculate_allocations
    receipt=read('Purchase Receipt',b.get('purchase_receipt'),('lines','warehouse','exchange_rate'))
    visible('Purchase Receipt Line',('name','quantity','conversion_factor','valuation_rate','item_code'))
    if receipt.docstatus!=1 or not receipt.warehouse: throw('Select a submitted receipt with a warehouse.')
    charges=b.get('charges'); allocations=b.get('allocations')
    if not isinstance(charges,list) or not 1<=len(charges)<=100 or not isinstance(allocations,list) or not 1<=len(allocations)<=500: throw('Select charges and allocation rows within the preview limit.')
    if not all(isinstance(x,dict) for x in charges+allocations): throw('Invalid charge or allocation row.')
    amounts=[number(x.get('amount'),'Charge amount') for x in charges]
    if any(x<=0 for x in amounts): throw('Charges must be positive.')
    originals={str(x.name):x for x in receipt.lines}; seen=set(); weights=[]
    for x in allocations:
        key=str(x.get('source_line') or '')
        if key not in originals or key in seen: throw('Select distinct source receipt lines.')
        seen.add(key); original=originals[key]
        if x.get('item_code') and x['item_code']!=original.item_code: throw('Item must match the source receipt line.')
        qty=number(original.quantity,'Receipt quantity')*number(original.conversion_factor or 1,'Conversion factor')
        val=number(x.get('item_value') or 0,'Item value') or number(original.quantity,'Receipt quantity')*number(original.valuation_rate or 0,'Valuation rate')*number(receipt.exchange_rate or 1,'Receipt exchange rate')
        weights.append({'quantity':qty,'item_value':val,'weight':number(x.get('weight') or 0,'Weight'),'volume':number(x.get('volume') or 0,'Volume')})
    total=sum(amounts); values=calculate_allocations(total,weights,b.get('allocation_method') or 'By Value')
    return {'total_charges':total,'allocated_total':sum(values),'rows':[{'quantity':w['quantity'],'item_value':w['item_value'],'allocated_amount':v} for w,v in zip(weights,values)]}


def lease_modification(b):
    from .doctype.fixed_asset_lease_modification.fixed_asset_lease_modification import remeasurement_values
    lease=read('Fixed Asset Lease',b.get('lease'),('docstatus','status','lease_start_date','lease_end_date','payments','lease_liability_balance','present_value','right_of_use_asset'))
    visible('Fixed Asset Lease Payment',('due_date','payment_status'))
    asset=read('Fixed Asset',lease.right_of_use_asset,('carrying_amount','residual_value'))
    payments=b.get('payments')
    if not isinstance(payments,list) or not 1<=len(payments)<=600 or not all(isinstance(x,dict) for x in payments): throw('Enter 1–600 revised payments.')
    scenario=SimpleNamespace(effective_date=day(b.get('effective_date')),modification_reason=b.get('modification_reason'),reason_details=b.get('reason_details'),revised_lease_end_date=day(b['revised_lease_end_date']) if b.get('revised_lease_end_date') else None,discount_rate=number(b.get('discount_rate'),'Discount rate',Decimal(1200)),payments=[SimpleNamespace(due_date=day(x.get('due_date')),payment_amount=number(x.get('payment_amount'),'Payment')) for x in payments])
    values=remeasurement_values(scenario,lease,asset)
    visible('Fixed Asset Lease Modification',tuple(values))
    return values


def asset_revaluation(b):
    from .asset_rules import require_depreciation_up_to
    a=read('Fixed Asset',b.get('asset'),('name','status','components','carrying_amount','acquisition_date','depreciation_start_date','last_depreciation_date','useful_life_months','depreciation_rate','total_units_of_production'))
    when=day(b.get('revaluation_date')); value=number(b.get('new_carrying_amount'),'New carrying amount')
    if a.status not in ('Active','Leased') or a.components: throw('Select an active non-component asset.')
    if when<day(a.acquisition_date): throw('Revaluation date cannot precede acquisition.')
    require_depreciation_up_to(a,when,'revaluation')
    opening=Decimal(str(a.carrying_amount)); movement=value-opening
    if value<=0 or movement==0: throw('Enter a positive carrying amount different from the current balance.')
    visible('Fixed Asset Revaluation',('previous_carrying_amount','movement'))
    return {'previous_carrying_amount':opening,'movement':movement}


def complete_submitted(doctype, filters, fields):
    visible(doctype, tuple(fields)+tuple(x[0] for x in filters)+('docstatus',))
    filters=[['docstatus','=',1]]+list(filters)
    rows=get_list(doctype,filters=filters,fields=list(fields),limit=5000)
    if len(rows)!=get_count(doctype,filters=filters,ignore_permissions=True):
        raise PermissionDenied('Complete readable treasury history within the preview limit is required.')
    return rows


def interest_accrual(b):
    from velora_erp.treasury import service as svc
    through=day(b.get('accrual_date'))
    if through>date.today(): throw('Interest cannot be accrued beyond today.')
    currency=b.get('currency')
    if not isinstance(currency,str) or not currency: throw('Select a currency.')
    currency=currency.upper()
    if b.get('facility'): read('Financing Facility',b['facility'],('name',))
    visible('Interest Accrual',('lines','total_interest'))
    visible('Interest Accrual Line',('drawdown','facility','from_date','to_date','days','principal_balance','rate','interest'))
    rows=svc.accrual_lines(currency,through,b.get('facility'),read_submitted=complete_submitted,read_timeline=lambda dd: visible_rate_history(dd['facility'],svc.as_date(dd['drawdown_date']),svc.D(dd['interest_rate'])) if dd['interest_rate_type']=='Floating' else [(svc.as_date(dd['drawdown_date']),svc.D(dd['interest_rate']))])
    if not rows: throw('There is no interest to accrue for these loans up to that date.')
    for facility in {x['facility'] for x in rows}: read('Financing Facility',facility,('name',))
    return {'lines':rows,'total_interest':sum(svc.D(x['interest']) for x in rows)}


def stock_revaluation(b):
    from .inventory.reconciliation_preview import readable_balance
    from .inventory.ledger import stock_revaluation_values, money
    day(b.get('posting_date'))
    items=b.get('items')
    if not isinstance(items,list) or not 1<=len(items)<=100: throw('Select 1–100 stock rows.')
    visible('Stock Revaluation',('items','total_value_difference'))
    visible('Stock Revaluation Line',('item_code','warehouse','batch','serial_number','current_qty','current_value','current_rate','proposed_value','value_difference'))
    seen=set(); rows=[]
    for x in items:
        if not isinstance(x,dict): throw('Invalid stock row.')
        key=(x.get('item_code'),x.get('warehouse'),x.get('batch') or None,x.get('serial_number') or None)
        if not all(v is None or isinstance(v,str) for v in key) or not all(key[:2]): throw('Select an item and warehouse.')
        if key in seen: throw('Duplicate item/warehouse/batch/serial combination.')
        seen.add(key)
        balance,_=readable_balance(*key)
        rows.append(stock_revaluation_values(balance,number(x.get('proposed_rate'),'Proposed rate')))
    return {'rows':rows,'total_value_difference':money(sum(x['value_difference'] for x in rows))}



def payroll_run(b):
    """Recalculate a saved pending draft in memory using its actual payroll context.

    The legacy PayrollRun validator performs privileged reads of salary, tax and
    loan history. Until that engine accepts permission-scoped readers, do not
    expose this operation to non-Administrator sessions. No save/submit hooks run.
    """
    from velora.permissions import get_session
    if get_session().user != 'Administrator':
        raise PermissionDenied('Full payroll preview currently requires Administrator access.')
    run=read('Payroll Run', b.get('name'), ('employees','approval_status','docstatus'))
    if run.docstatus != 0 or run.approval_status == 'Rejected' or run.posting_batch:
        throw('Select a saved, unposted Payroll Run draft.')
    # No approval state is persisted. A genuinely approved workflow draft is
    # deliberately not recalculated outside its approval process.
    from .source_documents import approval_required
    if run.approval_status == 'Approved' and approval_required('Payroll Run'):
        throw('An independently approved Payroll Run cannot be recalculated here.')
    if not 1 <= len(run.employees) <= 100:
        throw('Preview supports 1–100 employees per run.')
    # Do not use client-supplied employee IDs, slips, or calculation results.
    for line in run.employees:
        if line.salary_slip:
            slip=read('Salary Slip',line.salary_slip,('employee','payroll_run','salary_assignment','docstatus'))
            if slip.employee!=line.employee or slip.payroll_run!=run.name or slip.salary_assignment!=line.salary_assignment or slip.docstatus!=0:
                throw('Salary Slip does not belong to this draft payroll employee.')
    run.validate()
    totals=('total_employees','total_gross','total_deductions','total_employer_contributions','total_net_pay','total_employer_cost')
    outputs=('employee','base_salary','gross_earnings','employee_deductions','loan_repayments','advance_recoveries','employer_contributions','net_pay','total_employer_cost','tax_computation','tax_credit_amount','loan_recovery_allocations','loan_recovery_summary','calculation_lines')
    return {'basis':'Saved draft; no records updated', **{k:getattr(run,k) for k in totals},'employees':[{k:getattr(row,k) for k in outputs} for row in run.employees]}


def stock_entry_cost(b):
    """Current ledger costing, not a reservation or a posting simulation."""
    from .inventory.reconciliation_preview import readable_balance
    from .inventory.ledger import get_issue_valuation, assert_not_backdated, validate_tracking, money
    kind=b.get('stock_entry_type')
    if kind not in ('Material Receipt','Material Issue','Scrap'): throw('Unsupported stock entry type.')
    when=day(b.get('posting_date'))
    rows=b.get('lines'); warehouse=b.get('warehouse')
    if not isinstance(rows,list) or not 1<=len(rows)<=100 or not all(isinstance(x,dict) for x in rows):
        throw('Select 1–100 stock entry lines.')
    visible('Stock Entry',('stock_entry_type','posting_date','warehouse','lines','total_value'))
    visible('Stock Entry Line',('item_code','quantity','conversion_factor','batch','serial_number','basic_rate'))
    # FIFO reconstructs cost layers from the complete immutable ledger history.
    visible('Stock Ledger Record',('posting_date','creation','name','voucher_no','valuation_layer_reference'))
    seen=set(); result=[]
    for row in rows:
        item_code=row.get('item_code'); batch=row.get('batch') or None; serial=row.get('serial_number') or None
        if not all(isinstance(x,str) and x for x in (item_code,warehouse)) or any(x is not None and not isinstance(x,str) for x in (batch,serial)):
            throw('Select valid item, warehouse and tracking references.')
        key=(item_code,warehouse,batch,serial)
        if key in seen: throw('Combine repeated stock keys before previewing cost; separate FIFO consumption is not simulated.')
        seen.add(key)
        quantity=number(row.get('quantity'),'Quantity')
        factor=number(row.get('conversion_factor') if row.get('conversion_factor') not in (None,'') else 1,'Conversion factor')
        qty=quantity*factor
        if quantity<=0 or factor<=0: throw('Quantity and conversion factor must be positive.')
        balance,item=readable_balance(*key)
        validate_tracking(item,batch,serial,warehouse,qty)
        assert_not_backdated(item_code,warehouse,batch,serial,when)
        if kind=='Material Receipt':
            visible('Inventory Item',('standard_rate',))
            rate=number(row.get('basic_rate') or 0,'Receipt rate')/factor
            if not rate: rate=number(item.standard_rate,'Item standard rate')
            if rate<=0: throw('A positive receipt valuation rate is required.')
            cost=money(qty*rate)
        else:
            issue=get_issue_valuation(item,item_code,warehouse,qty,batch,serial)
            rate=issue['rate']; cost=money(qty*rate)
        result.append({'item_code':item_code,'stock_quantity':qty,'current_quantity':balance['qty'],'unit_cost':rate,'estimated_value':cost,'valuation_method':item.valuation_method or 'Moving Average'})
    return {'rows':result,'total_value':sum((x['estimated_value'] for x in result),Decimal(0)), 'basis':'Current ledger cost estimate; availability, period locks, reservations, expiry and accounting are checked at posting.'}

HANDLERS={'payroll-run':('Payroll Run',payroll_run),'stock-entry-cost':('Stock Entry',stock_entry_cost),'employee-loan':('Employee Loan',employee_loan),'financing':('Financing Drawdown',financing),'salary':('Salary Structure Assignment',salary),'depreciation':('Fixed Asset Depreciation Run',depreciation),'landed-cost':('Landed Cost Voucher',landed_cost),'lease-modification':('Fixed Asset Lease Modification',lease_modification),'asset-revaluation':('Fixed Asset Revaluation',asset_revaluation),'interest-accrual':('Interest Accrual',interest_accrual),'stock-revaluation':('Stock Revaluation',stock_revaluation)}

def preview(kind, body):
    if kind not in HANDLERS or not isinstance(body,dict): throw('Unsupported calculation preview.')
    dt,fn=HANDLERS[kind]
    check_permission(registry.get(dt),'read')
    # Results are hypothetical; only permission-checked source records are read.
    return fn(body)
