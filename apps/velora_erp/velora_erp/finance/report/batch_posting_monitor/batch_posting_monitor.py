"""Read-only reconciliation of one batch and its canonical voucher lineage."""
from collections import defaultdict
from decimal import Decimal
from sqlalchemy import select, func
from velora import db, get_doc, throw
from velora.db.tables import get_table
from velora.exceptions import PermissionDenied
from velora.meta.registry import registry
from velora.permissions import check_permission, field_access, row_policy_sql
from velora.reporting import Column, ReportBuilder

PARENTS = {
    'Journal Entry Voucher': ('lines', 'Journal Entry Voucher Line', ('General Journal',)),
    'Batch Bank Transaction': ('transactions', 'Bank Transaction Line', ('Payment', 'Receipt')),
    'Bank Transaction Processor': ('transactions', 'Bank Statement Transaction', ('Payment', 'Receipt')),
}
LIMIT = 5000
ZERO = Decimal('0')


def _table(doctype, fields):
    check_permission(registry.get(doctype), 'read')
    t = get_table(doctype)
    if row_policy_sql(doctype, 'read', t) is not None or any(field_access(doctype, f) == 'hidden' for f in fields):
        raise PermissionDenied('Batch Posting Monitor requires unrestricted read access to the relevant batch, voucher and ledger registers.')
    return t


def execute(filters):
    filters = filters or {}
    kind, name = filters.get('batch_type'), filters.get('batch_name')
    if kind not in PARENTS or not name:
        throw('Select the batch type and enter its exact document number.')
    tablefield, childtype, targets = PARENTS[kind]
    _table(kind, ['name', 'docstatus', 'currency', tablefield])
    if any(field_access(childtype, f) == 'hidden' for f in ['name', 'amount', 'generated_document']):
        raise PermissionDenied('The original batch row details are restricted.')
    parent = get_doc(kind, name)
    original = {r.name:r for r in parent.get(tablefield) or []}
    if len(original) > LIMIT: throw('Batch exceeds the 5,000-row limit.')
    by_row = defaultdict(list)
    ledger_fields = ['source_doctype','source_name','base_debit','base_credit']
    with db.transaction() as conn:
        ledger = _table('Account Ledger Record', ledger_fields)
        for target in targets:
            amount = 'total_debit' if target == 'General Journal' else 'total_amount'
            fields = ['name','source_doctype','source_document','batch_source_row','amended_from','docstatus','approval_status','currency',amount]
            t = _table(target, fields)
            rows = conn.execute(select(*(t.c[f] for f in fields)).where(t.c.source_doctype==kind,t.c.source_document==name).order_by(t.c.name).limit(LIMIT+1)).mappings().all()
            if len(rows)>LIMIT: throw('Voucher history exceeds the 5,000-row limit.')
            names = [r['name'] for r in rows]
            sums = {}
            # Bound IN lists for SQLite and PostgreSQL; never aggregate restricted rows.
            for start in range(0,len(names),200):
                for item in conn.execute(select(ledger.c.source_name,func.sum(ledger.c.base_debit),func.sum(ledger.c.base_credit),func.count()).where(ledger.c.source_doctype==target,ledger.c.source_name.in_(names[start:start+200])).group_by(ledger.c.source_name)):
                    sums[item[0]]=(item[1] or ZERO,item[2] or ZERO,item[3])
            for row in rows:
                by_row[row['batch_source_row']].append((target,row,amount,sums.get(row['name'],(ZERO,ZERO,0))))
    rb=ReportBuilder('Batch Posting Monitor', [Column('row','Source Row'),Column('original','Original Voucher'),Column('original_amount','Original Amount','Currency',total='none'),Column('original_currency','Original Currency'),Column('type','Voucher Type'),Column('voucher','Voucher'),Column('amended_from','Amended From'),Column('status','Status'),Column('approval','Approval'),Column('currency','Voucher Currency'),Column('amount','Voucher Amount','Currency',total='none'),Column('debit','Active GL Debit (Base)','Currency'),Column('credit','Active GL Credit (Base)','Currency'),Column('exception','Exception')])
    for key in list(original)+sorted(set(by_row)-set(original),key=str):
        src=original.get(key); docs=by_row.get(key,[])
        active=sum(r['docstatus'] in (0,1) for _,r,_,_ in docs)
        common=dict(row=key,original=src.generated_document if src else None,original_amount=src.amount if src else None,original_currency=parent.currency)
        if not docs and kind=="Bank Transaction Processor" and src and src.matched_document:
            from velora.exceptions import DoesNotExistError
            if src.matched_doctype not in targets: throw("Invalid matched voucher type.")
            try: matched=get_doc(src.matched_doctype,src.matched_document)
            except DoesNotExistError:
                rb.row(dict(common,type=src.matched_doctype,voucher=src.matched_document,status="Match requires review",exception="Matched voucher missing or outside accessible scope"))
                continue
            rb.row(dict(common,type=src.matched_doctype,voucher=matched.name,status="Matched existing" if matched.docstatus==1 else "Match requires review",currency=matched.currency,amount=matched.total_amount,exception="Existing voucher; not generated or owned by this processor" if matched.docstatus==1 else "Matched voucher no longer submitted"))
            continue
        if not docs:
            rb.row(dict(common,status='No active lineage' if parent.docstatus else 'Not generated',exception='Review legacy posting or archived draft' if parent.docstatus else ''))
        for idx,(target,r,amount,(debit,credit,count)) in enumerate(docs):
            status={0:'Draft',1:'Submitted',2:'Cancelled'}.get(r['docstatus'],'Unknown')
            issues=[]
            if not src: issues.append('Missing source row')
            if active>1: issues.append('Multiple active vouchers')
            if r['docstatus']==1 and not count: issues.append('Submitted without GL')
            if r['docstatus']!=1 and count: issues.append('Inactive voucher has GL')
            if debit!=credit: issues.append('Unbalanced GL')
            values=dict(common)
            if idx: values['original_amount']=None
            rb.row(dict(values,type=target,voucher=r['name'],amended_from=r['amended_from'],status=status,approval=r['approval_status'],currency=r['currency'],amount=r[amount],debit=debit,credit=credit,exception='; '.join(issues)))
    return rb.build(filters=[('Batch Type',kind),('Batch',name)],notes=['Current voucher lineage and active GL balances. Original and voucher amounts are in their indicated currencies; GL totals are in base currency. Legacy direct batch postings are not included in voucher totals. Missing lineage requires review, not an automatic journal.'])
