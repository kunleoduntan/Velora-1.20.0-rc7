from velora import Document, throw
from velora_erp.finance.validation import row

class TransactionType(Document):
    def validate(self):
        if self.type_name != "Internal Bank Transfer": return
        if self.applies_to != "Both": throw("Internal Bank Transfer applies to both Receipt and Payment.")
        if self.default_account:
            a = row("Account", self.default_account, "account_type", "disabled", "is_group", "is_control_account")
            if not a or a["account_type"] != "INTERBANK_CLEARING" or a["disabled"] or a["is_group"] or a["is_control_account"]:
                throw("Choose an active posting-level account of type Interbank Clearing.")
