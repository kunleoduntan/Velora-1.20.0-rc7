from decimal import Decimal
import json
from velora import Document, get_doc, throw
from velora_governmentone.authority import signed
from velora_governmentone.ledger import lock_year, submitted
from velora_governmentone.revenue import monthly_amounts

class RevenueEstimate(Document):
    def validate(self):
        get_doc('Financial Year',self.fiscal_year)
        m=get_doc('MDA',self.mda)
        if m.is_group or not m.active: throw('Select an active leaf MDA.')
        if not self.lines: throw('At least one revenue line required.')
        seen=set(); total=Decimal(0)
        for row in self.lines:
            a=get_doc('Account',row.account)
            if a.is_group or a.disabled or a.root_type!='Income': throw('Select an enabled leaf income account.')
            if row.fund:
                f=get_doc('Fund',row.fund)
                if f.is_group or not f.active or (f.mda and f.mda!=self.mda): throw('Fund unavailable to MDA.')
            if row.programme:
                p=get_doc('Programme',row.programme)
                if p.is_group or not p.active: throw('Select an active leaf programme.')
            profile=get_doc('Revenue Phasing',row.phasing)
            if not profile.enabled: throw('Select an enabled revenue phasing profile.')
            key=(row.account,row.fund or '',row.programme or '')
            if key in seen: throw('Duplicate revenue head.')
            seen.add(key)
            v=signed(row.amount)
            if v<0 and self.estimate_type != "Revised": throw("Only revised estimates may reduce a revenue head.")
            try:
                monthly=monthly_amounts(abs(v),[profile.get(f'month_{i}') or 0 for i in range(1,13)])
                row.monthly_snapshot=json.dumps([str(x if v>0 else -x) for x in monthly])
            except ValueError as exc: throw(str(exc))
            total+=v
        self.total_amount=total
    def before_submit(self):
        lock_year(self.fiscal_year)
        if not self.approval_reference or not self.approval_reference.strip():
            throw('Documented approval reference required.')
        docs=[d for d in submitted('Revenue Estimate',self.fiscal_year) if d.mda==self.mda]
        originals=[d for d in docs if d.estimate_type=='Original']
        if self.estimate_type=='Original' and originals: throw('An original revenue estimate already exists for this MDA and year.')
        if self.estimate_type!='Original' and not originals: throw('Submit an original revenue estimate first.')
        validate_totals(docs+[self])

    def before_cancel(self):
        lock_year(self.fiscal_year)
        docs=[d for d in submitted('Revenue Estimate',self.fiscal_year,exclude=self.name) if d.mda==self.mda]
        if self.estimate_type=='Original' and docs: throw('Cancel dependent estimates first.')
        validate_totals(docs)


def validate_totals(docs):
    totals={}
    for doc in docs:
        for row in doc.lines:
            k=(row.account,row.fund or '',row.programme or '')
            totals[k]=totals.get(k,Decimal(0))+signed(row.amount)
    if any(v<0 for v in totals.values()): throw('Revision would make an approved revenue head negative.')

