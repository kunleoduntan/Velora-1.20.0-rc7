from velora import Document, throw
from velora_erp.finance.validation import row
class BankTransactionCodingRule(Document):
    def validate(self):
        if int(self.priority or 0)<1: throw("Priority must be a positive integer.")
        if not self.match_text or not self.match_text.strip(): throw("Match Text is required.")
        account=row("Account",self.offset_account,"name","disabled")
        if not account or account["disabled"]: throw("Select an active Offset Account.")
        if self.party_type and not self.party: throw("Party is required when Party Type is selected.")
        if self.valid_from and self.valid_to and str(self.valid_to)<str(self.valid_from): throw("Valid To cannot be earlier than Valid From.")
        from decimal import Decimal
        minimum=Decimal(str(self.minimum_amount or 0)); maximum=Decimal(str(self.maximum_amount or 0))
        if minimum<0 or maximum<0 or (maximum and minimum>maximum): throw("Invalid coding-rule amount range.")
        if self.bank_gl_account:
            bank=row("Account",self.bank_gl_account,"account_type","disabled","is_group")
            if not bank or bank["disabled"] or bank["is_group"] or bank["account_type"] not in ("BANK","CASH"): throw("Select an active bank or cash posting account.")
        if self.cash_purpose:
            from velora_erp.finance.cash_transactions import RECEIPT_PURPOSES, PAYMENT_PURPOSES
            allowed=RECEIPT_PURPOSES if self.direction=="Receipt" else PAYMENT_PURPOSES if self.direction=="Payment" else {}
            if self.cash_purpose not in allowed: throw("Select a matching direction for the suggested purpose.")
