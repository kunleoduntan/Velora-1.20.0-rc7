"""Native proposal preparation. No spending authority or financial postings."""
from decimal import Decimal, InvalidOperation
from velora import Document, get_doc, get_list, throw


def amount(value):
    try:
        n = Decimal(str(value))
        if not n.is_finite() or n <= 0 or n != n.quantize(Decimal('0.01')):
            throw('Amount must be positive with at most two decimal places.')
        return n
    except (InvalidOperation, ValueError):
        throw('Invalid budget amount.')

class BudgetDocument(Document):
    def validate(self):
        year = get_doc('Financial Year', self.fiscal_year)
        if self.doctype == 'Budget Call':
            if self.issued_on and self.submission_deadline and self.submission_deadline < self.issued_on:
                throw('Submission deadline cannot precede issue date.')
            return
        mda = get_doc('MDA', self.mda)
        if mda.is_group or not mda.active:
            throw('Select an active leaf MDA.')
        if self.budget_call:
            call = get_doc('Budget Call', self.budget_call)
            if call.docstatus != 1 or call.fiscal_year != self.fiscal_year:
                throw('Budget call must be submitted and for the same year.')
        if self.doctype == 'Budget Ceiling':
            amount(self.amount)
            self.check_fund(self.fund)
            return
        seen = set(); total = Decimal(0)
        if not self.lines: throw('At least one budget line is required.')
        for line in self.lines:
            account = get_doc('Account', line.account)
            if account.is_group or account.disabled or account.root_type == 'Income':
                throw('Select an enabled leaf non-income account.')
            self.check_fund(line.fund)
            if line.programme:
                prog = get_doc('Programme', line.programme)
                if prog.is_group or not prog.active: throw('Select an active leaf programme.')
            key = (line.fund or '', line.programme or '', line.account)
            if key in seen: throw('Duplicate budget line: combine fund, programme and account.')
            seen.add(key); total += amount(line.amount)
        self.total_amount = total

    def check_fund(self, name):
        if name:
            fund = get_doc('Fund', name)
            if fund.is_group or not fund.active or (fund.mda and fund.mda != self.mda):
                throw('Fund is not available to this MDA.')

    def _lock_planning_scope(self):
        # Serialise every planning transition within a financial year using the
        # native transaction. SQLite's native transaction serialises in-process.
        from sqlalchemy import select
        from velora.db import conn
        from velora.db.tables import get_table
        t = get_table('Financial Year')
        if not conn().execute(select(t.c.name).where(t.c.name == self.fiscal_year).with_for_update()).first():
            throw('Financial year unavailable.')

    def _submitted(self, doctype):
        from sqlalchemy import select
        from velora.db import conn
        from velora.db.tables import get_table
        t = get_table(doctype)
        return list(conn().execute(select(t).where(t.c.fiscal_year == self.fiscal_year, t.c.mda == self.mda, t.c.docstatus == 1, t.c.name != self.name)).mappings())

    def before_submit(self):
        if self.doctype == 'Budget Call':
            self._lock_planning_scope()
            if not self.issued_on or not self.submission_deadline:
                throw('Issue date and submission deadline are required.')
            return
        self._lock_planning_scope()
        # Planning approval is NOT appropriation or spending authority.
        # Only an institution-wide total ceiling per MDA/year is supported.
        if not self.budget_call:
            throw('A submitted budget call is required for planning authorisation.')
        call = get_doc('Budget Call', self.budget_call)
        if call.docstatus != 1 or call.fiscal_year != self.fiscal_year:
            throw('Budget call must remain submitted and for the same year.')
        if self.doctype == 'Budget Ceiling':
            if self.fund or self.ceiling_type != 'Total':
                throw('Only total MDA planning ceilings are currently supported.')
            if self._submitted('Budget Ceiling'):
                throw('A submitted ceiling already exists for this MDA and year.')
            return
        ceilings = self._submitted('Budget Ceiling')
        if len(ceilings) != 1 or ceilings[0]['budget_call'] != self.budget_call:
            throw('Exactly one submitted total ceiling from the same budget call is required.')
        ceiling = ceilings[0]
        if ceiling['fund'] or ceiling['ceiling_type'] != 'Total':
            throw('Unsupported planning ceiling scope.')
        prior = self._submitted('MDA Budget')
        if self.budget_type == 'Original' and any(r['budget_type'] == 'Original' for r in prior):
            throw('An original budget proposal already exists.')
        if self.budget_type == 'Supplementary' and not any(r['budget_type'] == 'Original' for r in prior):
            throw('A submitted original proposal is required.')
        if any(r['budget_call'] != self.budget_call for r in prior):
            throw('Budget call mismatch.')
        if sum((amount(r['total_amount']) for r in prior), Decimal(0)) + amount(self.total_amount) > amount(ceiling['amount']):
            throw('Cumulative proposals exceed the planning ceiling.')

    def before_cancel(self):
        self._lock_planning_scope()
        if self.doctype == 'MDA Budget':
            from .ledger import submitted
            if any(row.mda_budget == self.name for doc in submitted('Appropriation',self.fiscal_year) for row in doc.budgets):
                throw('Cancel the dependent appropriation first.')
        if self.doctype != 'Budget Call':
            prior = self._submitted('MDA Budget')
            if self.doctype == 'Budget Ceiling' and prior:
                throw('Cancel dependent submitted proposals first.')
            if self.doctype == 'MDA Budget' and self.budget_type == 'Original' and prior:
                throw('Cancel supplementary proposals first.')
        if self.doctype == 'Budget Call':
            for dt in ('Budget Ceiling','MDA Budget'):
                if get_list(dt, filters={'budget_call':self.name,'docstatus':('!=',2)}, fields=['name'], ignore_permissions=True, limit=1):
                    throw('Budget call has dependent documents.')
