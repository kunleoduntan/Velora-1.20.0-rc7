"""Native budget-only authority documents; no GL entries."""
from decimal import Decimal, InvalidOperation
from velora import Document, get_doc, throw
from .budget import amount


def signed(value):
    try:
        n = Decimal(str(value))
        if not n.is_finite() or not n or n != n.quantize(Decimal('.01')):
            throw('Nonzero amount with at most two decimal places required.')
        return n
    except (InvalidOperation, ValueError):
        throw('Invalid amount.')


def validate_key(row):
    mda = get_doc('MDA', row.mda)
    if mda.is_group or not mda.active: throw('Active leaf MDA required.')
    a = get_doc('Account', row.account)
    if a.is_group or a.disabled or a.root_type == 'Income': throw('Enabled leaf non-income account required.')
    if row.fund:
        f = get_doc('Fund', row.fund)
        if f.is_group or not f.active or (f.mda and f.mda != row.mda): throw('Fund unavailable to MDA.')
    if row.programme:
        p = get_doc('Programme', row.programme)
        if p.is_group or not p.active: throw('Active leaf programme required.')
    return (row.mda, row.fund or '', row.programme or '', row.account)


class AuthorityDraft(Document):
    def validate(self):
        year = get_doc('Financial Year', self.fiscal_year)
        date_field = {'Appropriation':'approval_date','Budget Revision':'posting_date','Budget Release':'release_date','Commitment':'commitment_date'}[self.doctype]
        date = getattr(self,date_field)
        if not date: throw('Date required.')
        if self.doctype != 'Appropriation' and not str(year.start_date) <= str(date) <= str(year.end_date): throw('Date outside financial year.')
        if self.doctype == 'Appropriation':
            if self.expiry_date and str(self.expiry_date)<str(date): throw('Expiry precedes approval date.')
            seen=set(); total=Decimal(0)
            if not self.budgets: throw('At least one budget required.')
            for row in self.budgets:
                b=get_doc('MDA Budget',row.mda_budget)
                if b.docstatus==2 or b.fiscal_year!=self.fiscal_year or b.budget_type!=self.appropriation_type: throw('Budget year/type/status mismatch.')
                if b.name in seen: throw('Duplicate budget.')
                seen.add(b.name); row.mda=b.mda; row.budget_type=b.budget_type; row.total_amount=amount(b.total_amount); total+=row.total_amount
            self.total_amount=total
        elif self.doctype=='Commitment':
            validate_key(self); amount(self.amount)
        else:
            if not self.lines: throw('At least one line required.')
            seen=set(); total=Decimal(0)
            for row in self.lines:
                key=validate_key(row)
                if key in seen: throw('Duplicate budget key.')
                seen.add(key); total+=signed(row.amount_change) if self.doctype=='Budget Revision' else amount(row.amount)
            if self.doctype=='Budget Revision':
                if self.revision_type in ('Virement','Reallocation') and total!=0: throw('Transfers must balance.')
                if self.revision_type=='Increase' and any(signed(r.amount_change)<0 for r in self.lines): throw('Increase requires positive lines.')
                if self.revision_type=='Reduction' and any(signed(r.amount_change)>0 for r in self.lines): throw('Reduction requires negative lines.')
                self.total_change=total
            else: self.total_amount=total

    def before_submit(self):
        from .ledger import lock_year, position_map, submitted
        lock_year(self.fiscal_year)
        if self.doctype == 'Commitment':
            if not self.description or not self.description.strip(): throw('Commitment purpose required.')
            position_map(self.fiscal_year,candidate=self)
            return
        if self.doctype == 'Appropriation':
            if not self.approved_by or not self.approval_reference:
                throw('Documented approving authority and reference required.')
            if self.expiry_date:
                throw('Expiring appropriations are not supported in this alpha.')
            # Avoid retroactive changes to authority already released/revised.
            if any(submitted(dt,self.fiscal_year) for dt in ('Budget Revision','Budget Release')):
                throw('Resolve existing revisions and releases before adding appropriations.')
        elif self.doctype == 'Budget Revision':
            if not self.approval_reference or self.revision_type not in ('Virement','Reallocation','Reduction'):
                throw('Only referenced balanced transfers and reductions are enabled.')
            if submitted('Budget Release',self.fiscal_year):
                throw('Resolve existing releases before revising appropriation.')
        elif not self.issuing_authority or not self.reference:
            throw('Documented issuing authority and release reference required.')
        # All active appropriations must be authorised on or before a revision/release.
        if self.doctype != 'Appropriation':
            date=self.posting_date if self.doctype=='Budget Revision' else self.release_date
            if any(str(a.approval_date)>str(date) for a in submitted('Appropriation',self.fiscal_year)):
                throw('Authority document predates an active appropriation.')
        position_map(self.fiscal_year,candidate=self)

    def before_cancel(self):
        from .ledger import lock_year, position_map, submitted
        lock_year(self.fiscal_year)
        if self.doctype == 'Appropriation' and any(submitted(dt,self.fiscal_year) for dt in ('Budget Revision','Budget Release')):
            throw('Cancel dependent revisions and releases first.')
        if self.doctype == 'Budget Revision' and submitted('Budget Release',self.fiscal_year):
            throw('Cancel dependent releases first.')
        position_map(self.fiscal_year,exclude=(self.doctype,self.name))
