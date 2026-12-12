from velora_erp.finance.doctype.financial_voucher.financial_voucher import FinancialVoucher
from velora_erp.finance.source_documents import posting_lines, persist_posting_batch_link
from velora_erp.finance.engine import post_financial_transaction
from velora_erp.finance.batch_documents import validate_origin, prevent_generated_delete

class GeneralJournal(FinancialVoucher):
    def validate(self):
        super().validate()
        from velora_erp.finance.batch_documents import check_manual_accounts
        check_manual_accounts(l.account for l in self.lines)
        validate_origin(self)

    def before_submit(self):
        super().before_submit()
        validate_origin(self, submitting=True)

    def on_submit(self):
        lines = posting_lines(self)
        for values, line in zip(lines, self.lines):
            values.update(asset=line.asset or None, transaction_date=line.transaction_date or self.voucher_date,
                          external_reference=line.external_reference or self.reference_number)
        batch = post_financial_transaction(source_doctype=self.doctype, source_name=self.name,
            posting_date=self.posting_date, currency=self.currency, exchange_rate=self.exchange_rate,
            lines=lines, posting_event="Adjustment", remarks=self.narration,
            idempotency_key=f"general-journal:{self.name}")
        persist_posting_batch_link(self, batch)

    def before_delete(self):
        prevent_generated_delete(self)
        super().before_delete()
