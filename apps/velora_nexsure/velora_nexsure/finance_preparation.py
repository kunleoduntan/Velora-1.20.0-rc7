"""Evidence-based financial reviews only. Never creates ledger entries or liabilities."""
import re
from velora import Document, throw
from .claims import cash, required_text
from .underwriting import day, money

class FinancePreparation(Document):
    def validate(self):
        if not self.is_new(): throw('Preserved review; create a new record for revisions')
        required_text(self,'evidence_reference')
        self.processing_status='Preparation only - not verified, approved or posted'
        k=self.doctype
        if k=='Insurer Regulatory Return':
            required_text(self,'return_reference','regulator','requirement_reference')
            if not day(self.period_start)<=day(self.period_end)<=day(self.due_date): throw('Invalid return period or due date')
            return
        day(self.as_of_date)
        if not re.fullmatch('[A-Z]{3}',str(self.currency or '')): throw('Currency code required')
        if k=='Policy Balance Reconciliation':
            required_text(self,'operational_reference','accounting_reference')
            if self.balance_category not in ('Premium Receivable','Claim Liability','Reinsurance Recoverable','Reinsurance Payable','IFRS 17 Liability','IFRS 17 Asset'): throw('Invalid balance category')
            delta=cash(self.operational_balance,'operational balance')-cash(self.accounting_balance,'accounting balance')
            self.difference=float(delta)
            self.reconciliation_result='Amounts match - evidence unverified' if delta==0 else 'Difference requires investigation'
        elif k=='Solvency Scenario':
            required_text(self,'method_reference')
            eligible=cash(self.documented_eligible_capital,'eligible capital'); required=cash(self.documented_required_capital,'required capital')
            if required<=0: throw('Positive required capital needed')
            self.capital_surplus=float(eligible-required); self.coverage_percent=float(money(eligible/required*100))
        else: throw('Unknown preparation record')
    def before_delete(self): throw('Deletion disabled for preserved reviews')
