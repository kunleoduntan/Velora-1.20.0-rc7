"""Read-only property assurance. No ledger postings, repair writes or inferred balances."""
from types import SimpleNamespace
from decimal import Decimal
from velora import db, get_doc, get_list, registry
from velora.exceptions import PermissionDenied, DoesNotExistError, ValidationError
from velora.permissions import field_access, check_permission
from velora.reporting.model import Column, Row, ReportResult
from pmsone.operations import rows, nights
from pmsone.hospitality import visible_records
from pmsone.qualification import folio_settlement, _visible_invoice, SOURCES
from pmsone.enterprise import checked_cash_receipt

ZERO = Decimal(0)


def require_fields(dt, *fields):
    if any(field_access(dt, f) == 'hidden' for f in fields):
        raise PermissionDenied('Revenue assurance requires access to the underlying fields.')


def read_fields(dt, *fields):
    check_permission(registry.get(dt), 'read')
    require_fields(dt, *fields)


def scope(filters):
    read_fields('Hospitality Property', 'currency')
    prop = get_doc('Hospitality Property', filters['property'])
    return prop, set(nights(filters['from_date'], filters['to_date']))


def revenue_report(filters):
    prop, days = scope(filters)
    p = prop.name
    read_fields('Reservation', 'property', 'currency')
    read_fields('PMS Service Order', 'property','reservation','service_date','amount')
    read_fields('Restaurant Order', 'property','reservation','order_date','customer_mode','net_amount','items','erp_customer')
    require_fields('Restaurant Order Item', 'amount')
    require_fields('PMS Folio Charge','property','reservation','charge_date','source_type','source_reference','source_key','amount','currency','description')
    require_fields('PMS Room Night','property','reservation','stay_date','nightly_rate')
    read_fields('Hotel Business Date','property','business_date')
    cols = [Column('source_type','Operational Source'),Column('source','Reference'),Column('charge','Folio Charge'),Column('date','Source Date','Date'),Column('currency','Currency'),Column('net','Operational Net','Currency'),Column('invoice','ERP Invoice'),Column('posted','Posted Gross','Currency'),Column('settled','ERP Settled','Currency'),Column('outstanding','ERP Outstanding','Currency'),Column('state','Assurance Status')]
    out=[]
    def add(dt, name, day, state, net=None, invoice=None, posted=None, settled=None, outstanding=None, charge=None):
        links={}
        if dt in ('Reservation','PMS Service Order','Restaurant Order'):
            links['source']={'doctype':dt,'name':name}
        if invoice:links['invoice']={'doctype':'Sales Invoice','name':invoice}
        out.append(Row(values=dict(source_type=dt,source=name,charge=charge,date=day,currency=prop.currency,net=net,invoice=invoice,posted=posted,settled=settled,outstanding=outstanding,state=state),links=links))
    def verify(dt,name,res,day,expected):
        # Compare immutable source keys and amounts, including original charges later reversed.
        # An exception row carries no monetary values to avoid double counting.
        cs=rows('PMS Folio Charge',property=p,reservation=res,source_type=dt,source_reference=name,charge_date=day)
        actual={c['source_key']:c['amount'] for c in cs if c['currency']==prop.currency}
        if len(cs)!=len(expected) or actual!=expected:
            add(dt,name,day,'Operational charge mismatch — investigate')
    with db.transaction():
        reservations={b.name:b for b in visible_records('Reservation',p)}
        dates=list(visible_records('Hotel Business Date',p))
        current=dates[0].business_date if len(dates)==1 else None
        for b in reservations.values():
            if b.currency!=prop.currency:
                add('Reservation',b.name,None,'Currency review required');continue
            # Reuse the existing permission-aware, split-safe settlement logic.
            source_charges={c['name']:c for c in rows('PMS Folio Charge',property=p,reservation=b.name)}
            report=folio_settlement({'property':p,'reservation':b.name})
            for row in report.rows:
                v=row.values
                if v['date'] not in days:continue
                c=source_charges.get(v['charge'])
                if c is None or c['currency']!=prop.currency:
                    add('Reservation',b.name,v['date'],'Charge currency or source mismatch — investigate',charge=v['charge']);continue
                add('Reservation',b.name,v['date'],v['state'],v['net'],v['invoice'],v['posted'],v['settled'],v['outstanding'],charge=v['charge'])
            if current:
                for s in rows('PMS Room Night',property=p,reservation=b.name):
                    if s['stay_date'] not in days or s['stay_date']>=current:continue
                    c=rows('PMS Folio Charge',property=p,reservation=b.name,source_key='room:'+s['name'])
                    if s['nightly_rate'] is None or len(c)!=1 or c[0]['amount']!=s['nightly_rate'] or c[0]['charge_date']!=s['stay_date'] or c[0]['source_type']!='Night Audit' or c[0]['currency']!=prop.currency:
                        add('Reservation',b.name,s['stay_date'],'Closed room-night charge mismatch — investigate')
        for s in visible_records('PMS Service Order',p):
            if s.docstatus==1 and s.service_date in days and s.reservation in reservations:
                verify(s.doctype,s.name,s.reservation,s.service_date,{'service:'+s.name:s.amount})
        for o in visible_records('Restaurant Order',p):
            if o.docstatus!=1 or o.order_date not in days:continue
            if o.customer_mode=='Resident':
                if o.reservation in reservations:
                    verify(o.doctype,o.name,o.reservation,o.order_date,{f'restaurant:{o.name}:{l.name}':l.amount for l in o.items})
                continue
            if o.customer_mode!='Walk-in':continue
            try:
                require_fields('PMS Walk-in Billing','property','restaurant_order','erp_customer','amount','tax_amount','currency')
                refs=rows('PMS Walk-in Billing',restaurant_order=o.name)
                if not refs:add(o.doctype,o.name,o.order_date,'Unbilled walk-in',o.net_amount);continue
                if len(refs)!=1:add(o.doctype,o.name,o.order_date,'Billing source exception',o.net_amount);continue
                s=get_doc('PMS Walk-in Billing',refs[0]['name'])
                if s.property!=p or s.amount!=o.net_amount or s.erp_customer!=o.erp_customer or s.currency!=prop.currency:
                    add(o.doctype,o.name,o.order_date,'Billing source exception',o.net_amount);continue
                if s.docstatus!=1:add(o.doctype,o.name,o.order_date,'Draft or cancelled billing request',o.net_amount);continue
                if not registry.exists('Sales Invoice'):add(o.doctype,o.name,o.order_date,'ERP unavailable',o.net_amount);continue
                state,inv,gross,paid,balance=_visible_invoice(s,s.erp_customer,s.amount,s.tax_amount or ZERO,s.currency)
                add(o.doctype,o.name,o.order_date,state,o.net_amount,inv,gross,paid,balance)
            except (PermissionDenied,DoesNotExistError):add(o.doctype,o.name,o.order_date,'Restricted or incomplete',o.net_amount)
    return ReportResult('PMS Revenue Assurance',cols,out,currency=prop.currency,notes=['To date is exclusive. Visible reservations and operational sources only; not a complete GL reconciliation. Source dates select operational activity; ERP balances are current, not historical as-of balances. Split shares are not counted twice. Operational reversals are shown as signed net charges. Mismatch rows carry no amounts; missing amounts are not zero. Future/open room nights excluded from missing-charge checks. Deposits are not netted.'])


def receipt_coverage(filters):
    prop, days=scope(filters);p=prop.name
    cols=[Column('receipt','ERP Receipt'),Column('date','Receipt Date','Date'),Column('method','Method'),Column('currency','Currency'),Column('amount','Receipt Amount','Currency'),Column('evidence','Evidence Reference'),Column('variance','Evidence Variance','Currency'),Column('state','Coverage Status'),Column('cash_review','Cash Review'),Column('till_close','Till Closing'),Column('till_state','Cash Till Coverage')]
    out=[]
    notes=['To date is exclusive. Only visible posted Customer Receipts with an invoice linked to a visible PMS billing source are included. Unallocated deposits, cancelled receipts, hidden rows and other payment types are excluded. Multi-line or unsupported receipts require review; no totals asserted for them. Cash till coverage indicates visible review/closing linkage only, not reconciliation of the whole till. Coverage is not a bank reconciliation or complete till reconciliation. No accounting adjustments are generated.']
    if not registry.exists('Receipt') or not registry.exists('Sales Invoice'):
        return ReportResult('PMS Receipt Coverage',cols,out,notes=notes+['VeloraERP unavailable; no receipt coverage can be established.'])
    read_fields('Receipt','receipt_date','purpose','currency','exchange_rate','total_amount','payment_method','posting_batch','lines')
    require_fields('Receipt Line','invoice_reference','allocation_amount','party_type','party','entry_side','amount')
    read_fields('Sales Invoice','source_doctype','source_document','party','currency','posting_batch')
    for dt in SOURCES:
        read_fields(dt,'property','erp_customer' if dt!='PMS Split Billing' else 'erp_guest_customer')
        require_fields(dt,'restaurant_order' if dt=='PMS Walk-in Billing' else 'reservation')
    require_fields('PMS Split Billing','corporate_customer')
    read_fields('Reservation','property','currency')
    read_fields('Restaurant Order','property','customer_mode','erp_customer')
    for dt,extra in [('PMS Cash Receipt Check','counted_cash'),('PMS Tender Check','confirmed_amount')]:
        read_fields(dt,'property','reservation','walkin_order','erp_receipt','count_date','receipt_amount','variance',extra)
    require_fields('PMS Tender Check','payment_method')
    read_fields('PMS Cash Session Review','property','business_date','checks','cashier_reference','till_reference')
    require_fields('PMS Cash Session Line','receipt_check')
    read_fields('PMS Till Closing','property','receipt_review','opening','no_receipts_declared')
    read_fields('PMS Till Opening','property','business_date','cashier_reference','till_reference')
    with db.transaction():
        reviews={}
        for review in visible_records('PMS Cash Session Review',p):
            if review.docstatus==1 and review.business_date in days:
                for line in review.checks:
                    reviews.setdefault(line.receipt_check,[]).append(review)
        closings={}
        for closing in visible_records('PMS Till Closing',p):
            if closing.docstatus==1 and closing.receipt_review:
                closings.setdefault(closing.receipt_review,[]).append(closing)
        offset=0
        while True:
            page=get_list('Receipt',filters=[['docstatus','=',1],['purpose','=','Customer Receipt'],['receipt_date','between',[min(days),max(days)]]],fields=['name'],order_by='name asc',limit=500,offset=offset)
            if not page:break
            offset+=len(page)
            for r in page:
                rec=get_doc('Receipt',r['name'])
                matches=[]
                for line in rec.lines:
                    if not line.invoice_reference:continue
                    try:
                        inv=get_doc('Sales Invoice',line.invoice_reference)
                        if inv.source_doctype not in SOURCES or not inv.source_document:continue
                        src=get_doc(inv.source_doctype,inv.source_document)
                        if src.property==p:matches.append((inv,src))
                    except (PermissionDenied,DoesNotExistError):continue
                if not matches:continue
                state='Unsupported receipt — review';amount=variance=evidence=None
                cash_review=till_close=None;till_state='Not applicable' if rec.payment_method!='Cash' else 'No verified cash check'
                if len(rec.lines)==1 and len(matches)==1 and rec.payment_method in ('Cash','Card','Bank Transfer','Mobile Money'):
                    inv,src=matches[0]
                    dt='PMS Cash Receipt Check' if rec.payment_method=='Cash' else 'PMS Tender Check'
                    args=SimpleNamespace(property=p,erp_receipt=rec.name,count_date=rec.receipt_date,reservation=None if src.doctype==SOURCES[2] else src.reservation,walkin_order=src.restaurant_order if src.doctype==SOURCES[2] else None)
                    try:
                        checked_cash_receipt(args,(rec.payment_method,))
                        amount=rec.total_amount;state='Missing submitted evidence'
                        found=[(t,x) for t in ('PMS Cash Receipt Check','PMS Tender Check') for x in rows(t,erp_receipt=rec.name)]
                        if len(found)>1:state='Duplicate evidence — review'
                        elif found:
                            t,x=found[0];proof=get_doc(t,x['name'])
                            evidence=proof.name
                            confirmed=proof.counted_cash if t=='PMS Cash Receipt Check' else proof.confirmed_amount
                            if t!=dt or proof.property!=p or proof.count_date!=rec.receipt_date or proof.receipt_amount!=amount or proof.reservation!=args.reservation or proof.walkin_order!=args.walkin_order or (t=='PMS Tender Check' and proof.payment_method!=rec.payment_method) or proof.variance!=confirmed-amount:
                                state='Evidence mismatch — review'
                            elif proof.docstatus!=1:state='Draft evidence — review'
                            else:
                                variance=proof.variance;state='Variance — investigate' if variance else 'Receipt evidence matched'
                                if t=='PMS Cash Receipt Check':
                                    rr=reviews.get(proof.name,[])
                                    till_state='No visible submitted cash review'
                                    if len(rr)>1:till_state='Duplicate review — investigate'
                                    elif len(rr)==1:
                                        review=rr[0];cash_review=review.name
                                        till_state='No visible submitted till closing'
                                        cc=closings.get(review.name,[])
                                        if review.business_date!=rec.receipt_date or len(cc)>1:till_state='Till chain mismatch — investigate'
                                        elif cc:
                                            closing=cc[0]
                                            try:
                                                opening=get_doc('PMS Till Opening',closing.opening)
                                                if opening.docstatus!=1 or opening.property!=p or opening.business_date!=rec.receipt_date or opening.cashier_reference.strip()!=review.cashier_reference.strip() or opening.till_reference.strip()!=review.till_reference.strip() or closing.no_receipts_declared:
                                                    till_state='Till chain mismatch — investigate'
                                                else:till_close=closing.name;till_state='Linked to submitted till closing'
                                            except (PermissionDenied,DoesNotExistError):till_state='Restricted or incomplete till chain'
                    except (PermissionDenied,DoesNotExistError):state='Restricted or incomplete';amount=variance=evidence=None
                    except ValidationError:state='Unsupported receipt — review';amount=variance=evidence=None
                out.append(Row(values=dict(receipt=rec.name,date=rec.receipt_date,method=rec.payment_method,currency=rec.currency,amount=amount,evidence=evidence,variance=variance,state=state,cash_review=cash_review,till_close=till_close,till_state=till_state),links={'receipt':{'doctype':'Receipt','name':rec.name}}))
    return ReportResult('PMS Receipt Coverage',cols,out,notes=notes)
