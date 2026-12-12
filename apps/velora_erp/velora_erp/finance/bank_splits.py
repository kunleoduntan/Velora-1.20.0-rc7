"""Optional native child-table splits for one cash voucher per bank reference."""
from decimal import Decimal
from collections import Counter
from velora import throw
from .source_documents import decimal_amount
from .validation import row


def reference(parent,line):
    return str((line.bank_reference if parent.doctype=='Bank Transaction Processor' else line.reference) or '').strip().casefold()


def allocations(parent,line):
    key=reference(parent,line)
    return [a for a in parent.offset_allocations or [] if key and str(a.bank_reference or '').strip().casefold()==key]


def validate_keys(parent):
    counts=Counter(reference(parent,l) for l in parent.transactions)
    for a in parent.offset_allocations or []:
        key=str(a.bank_reference or '').strip().casefold()
        if not key or counts[key]!=1: throw('Each offset allocation must identify exactly one statement row by its unique Bank Reference.')


def payload_lines(parent,line):
    rows=allocations(parent,line)
    if not rows: return None
    if line.transaction_type=='Internal Bank Transfer': throw('Internal transfers cannot use multiple offsets.')
    if any(getattr(line,k,None) for k in ('offset_account','party_type','party','invoice_reference','allocation_amount','cost_centre','business_unit','dimensions')):
        throw('For a split bank row, leave the single offset, allocation, party and dimensions blank. Enter them on the Offset Allocations table.')
    from .cash_transactions import RECEIPT_PURPOSES,PAYMENT_PURPOSES
    allowed=RECEIPT_PURPOSES if line.direction=='Receipt' else PAYMENT_PURPOSES if line.direction=='Payment' else {}
    if line.cash_purpose not in allowed or line.cash_purpose=='Lease Payment': throw('Choose an explicit supported cash purpose for a split bank transaction.')
    expected='Credit' if line.direction=='Receipt' else 'Debit'; net=Decimal(0); lines=[]
    for a in rows:
        account=row('Account',a.account,'name','disabled','is_group','account_type')
        if not account or account['disabled'] or account['is_group'] or account['account_type'] in ('BANK','CASH','INTERBANK_CLEARING'): throw('Each offset must be an active non-bank posting account.')
        amount=decimal_amount(a.amount,'Offset amount'); alloc=decimal_amount(a.allocation_amount,'Invoice allocation')
        if amount<=0 or alloc<0 or alloc>amount or a.entry_side not in ('Debit','Credit'): throw('Invalid offset amount, side or allocation.')
        net+=amount if a.entry_side==expected else -amount
        lines.append(dict(account=a.account,amount=amount,entry_side=a.entry_side,party_type=a.party_type,party=a.party,cost_centre=a.cost_centre,business_unit=a.business_unit,dimensions=a.dimensions or {},description=a.description or line.description,invoice_reference=a.invoice_reference,allocation_amount=alloc))
    if net!=decimal_amount(line.amount,'Bank amount'): throw('Net offset allocations must exactly equal the statement amount.')
    return lines
