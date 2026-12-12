"""Structural accounting integrity; read-only, full bounded population or fail."""
from collections import defaultdict
import hashlib
from decimal import Decimal
from sqlalchemy import select
from velora import db, throw
from velora.meta.registry import registry
from velora.db.tables import get_table
from .reconciliation_history import require_admin

LIMIT=100000


def audit(*,exceptions_only=True):
    require_admin()
    result=[]
    with db.transaction() as conn:
        def fetch(dt,fields):
            t=get_table(dt)
            rows=conn.execute(select(*(t.c[f] for f in fields)).limit(LIMIT+1)).mappings().all()
            if len(rows)>LIMIT: throw(dt+' exceeds audit capacity; no partial result returned.')
            return rows
        header_fields=['source_doctype','source_name','posting_event','posting_date','financial_year','financial_period','currency','exchange_rate','base_currency']
        amounts=['debit','credit','base_debit','base_credit']
        headers={r['name']:r for r in fetch('Financial Posting Batch',['name','docstatus','posting_status',*header_fields,*['total_'+k for k in amounts]])}
        # All fields copied by engine._write_ledger, not only the monetary amounts.
        shared=['account',*amounts,'party_type','party','cost_centre','dimensions','line_description',
                'transaction_date','due_date','value_date','source_line_reference','external_reference',
                'settlement_reference','tax_code','tax_rate','taxable_amount','tax_amount','item','warehouse',
                'asset','project','business_unit','branch','base_taxable_amount','base_tax_amount','tax_jurisdiction','fx_role']
        lines=fetch('Financial Posting Line',['name','parent',*shared])
        ledger=fetch('Account Ledger Record',['name','entry_key','posting_batch','posting_line',*header_fields,*shared])
        accounts={r['name']:r for r in fetch('Account',['name','is_group','is_control_account','allow_manual_posting','account_type'])}
        years={r['name']:r for r in fetch('Financial Year',['name','start_date','end_date'])}
        periods={r['name']:r for r in fetch('Financial Period',['name','financial_year','start_date','end_date'])}
        by_line=defaultdict(list); totals=defaultdict(lambda:[Decimal(0)]*4); line_names={r['name'] for r in lines}; line_counts=defaultdict(int)
        def emit(batch,line,account,issues):
            if exceptions_only and not issues: return
            h=headers.get(batch,{})
            result.append(dict(batch=batch,source_type=h.get('source_doctype'),source=h.get('source_name'),line=line,account=account,status='Exception' if issues else 'Pass',detail='; '.join(issues)))
        for g in ledger:
            by_line[g['posting_line']].append(g)
            b=g['posting_batch']
            for i,k in enumerate(amounts): totals[b][i]+=g[k] or 0
            if b not in headers or g['posting_line'] not in line_names: emit(b,g['posting_line'],g['account'],['Orphan ledger record'])
        for l in lines:
            b=l['parent']; h=headers.get(b); line_counts[b]+=1; matches=by_line[l['name']]; issues=[]
            if not h: issues.append('Missing posting envelope')
            account=accounts.get(l['account'])
            if not account: issues.append('Posting account no longer exists')
            elif account['is_group']: issues.append('Posting references a current group account')
            elif h and h['source_doctype'] in {'General Journal','Financial Voucher','Journal Entry Voucher'} and (account['is_control_account'] or not account['allow_manual_posting']):
                issues.append('Manual posting conflicts with current account policy; review historical configuration')
            if account and h and account['account_type']=='INTERBANK_CLEARING' and h['source_doctype'] not in {'Payment','Receipt'}:
                issues.append('Interbank clearing source conflicts with current account policy; review historical configuration')
            if len(matches)!=1: issues.append(f'Expected one ledger row; found {len(matches)}')
            for g in matches:
                if g['posting_batch']!=b: issues.append('Incorrect posting envelope')
                different=[k for k in shared if g[k]!=l[k] and not (k=='fx_role' and not g[k] and not l[k])]
                if different: issues.append('Ledger values differ from posting line: '+', '.join(different))
                different=[k for k in header_fields if h and g[k]!=h[k]]
                if different: issues.append('Ledger source or header mismatch: '+', '.join(different))
                if g['entry_key']!=hashlib.sha256(f"{b}:{l['name']}".encode()).hexdigest(): issues.append('Ledger entry key mismatch')
            emit(b,l['name'],l['account'],issues)
        # Resolve source status in bounded batches, not one query per financial posting.
        source_names=defaultdict(set); source_status={}
        for h in headers.values(): source_names[h['source_doctype']].add(h['source_name'])
        for kind,names in source_names.items():
            if not registry.exists(kind): continue
            t=get_table(kind)
            if 'docstatus' not in t.c: continue
            names=list(names)
            for start in range(0,len(names),200):
                for n,status in conn.execute(select(t.c.name,t.c.docstatus).where(t.c.name.in_(names[start:start+200]))): source_status[kind,n]=status
        # Source existence/status checks; unknown legacy adapters are explicit exceptions.
        for b,h in headers.items():
            issues=[]
            if h['docstatus']!=1 or h['posting_status']!='Posted': issues.append('Posting envelope not submitted or not marked Posted')
            year=years.get(h['financial_year']); period=periods.get(h['financial_period']); day=h['posting_date']
            if not year or not day or not (year['start_date'] <= day <= year['end_date']):
                issues.append('Posting date outside recorded financial year or missing year')
            if not period or not day or not (period['start_date'] <= day <= period['end_date']):
                issues.append('Posting date outside recorded financial period or missing period')
            if period and period['financial_year']!=h['financial_year']:
                issues.append('Recorded period belongs to a different financial year')
            if not line_counts[b]: issues.append('No posting lines')
            if totals[b][0]!=totals[b][1] or totals[b][2]!=totals[b][3]: issues.append('Unbalanced active ledger')
            if any(totals[b][i]!=(h['total_'+k] or 0) for i,k in enumerate(amounts)): issues.append('Ledger totals differ from posting envelope')
            if not registry.exists(h['source_doctype']): issues.append('Source type not registered; review legacy or external adapter')
            else:
                t=get_table(h['source_doctype'])
                if 'docstatus' in t.c:
                    source=source_status.get((h['source_doctype'],h['source_name']))
                    if source is None: issues.append('Source document missing')
                    elif source==2: issues.append('Cancelled source retains active posting')
                    elif registry.get(h['source_doctype']).is_submittable and source!=1: issues.append('Unsubmitted source retains active posting')
            if issues: emit(b,None,None,issues)
    return result
