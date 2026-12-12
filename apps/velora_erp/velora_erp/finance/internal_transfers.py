"""Two bank statement legs, one clearing account, no independent direct bank-to-bank offset."""
from decimal import Decimal, ROUND_HALF_UP
from sqlalchemy import select, func
from velora import db, throw
from velora.db.tables import get_table
from velora_erp.finance.validation import row

TRANSFER = "Internal Bank Transfer"
CLEARING = "INTERBANK_CLEARING"

def base_value(amount, rate):
    from velora_erp.finance.source_documents import finance_settings
    places = int(finance_settings().get("decimal_places") or 2)
    return (Decimal(str(amount)) * Decimal(str(rate))).quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)

def match_values(currency, rate, amount, other_currency, other_rate, other_amount):
    if currency == other_currency:
        return Decimal(str(rate)) == Decimal(str(other_rate)) and Decimal(str(amount)) == Decimal(str(other_amount))
    return base_value(amount, rate) == base_value(other_amount, other_rate)


def validate_transfer(doc, direction):
    is_transfer = doc.transaction_type == TRANSFER
    accounts = [row("Account", l.account, "name", "account_type", "disabled", "is_group", "is_control_account") for l in doc.lines]
    if not is_transfer:
        if any(a and a["account_type"] == CLEARING for a in accounts):
            throw("Interbank clearing may only be used for Internal Bank Transfer.")
        return
    config = row("Transaction Type", TRANSFER, "name", "disabled", "default_account")
    if not config or config["disabled"] or not config["default_account"]:
        throw("Configure the Internal Bank Transfer transaction type with its designated Interbank Clearing account.")
    if len(doc.lines) != 1 or not accounts[0] or accounts[0]["name"] != config["default_account"] or accounts[0]["account_type"] != CLEARING or accounts[0]["disabled"] or accounts[0]["is_group"] or accounts[0]["is_control_account"]:
        throw("Internal Bank Transfer must use the designated active Interbank Clearing account, not another bank account.")
    l = doc.lines[0]
    if doc.cash_account == l.account or row("Account", doc.cash_account, "account_type")["account_type"] != "BANK":
        throw("Internal Bank Transfer requires a bank account.")
    if doc.purpose != "Other " + direction or doc.payment_method != "Bank Transfer" or any(getattr(l,k,None) for k in ("party_type","party","invoice_reference","allocation_amount","tax_code","tax_amount","taxable_amount","tax_rate","tax_jurisdiction")) or any(getattr(doc,k,None) for k in ("is_shared_cost","is_amortised_cost","party_type","customer","supplier","employee")):
        throw("Internal Bank Transfer is a pure bank movement; use Other Receipt/Payment, without party, tax or invoice allocations.")
    ref = str(doc.transfer_reference or doc.external_reference or "").strip().upper()
    if not ref: throw("A shared unique internal transfer reference is required on both statement sides.")
    doc.transfer_reference = ref
    from velora_erp.finance.multicurrency import base_currency
    if doc.currency == base_currency() and Decimal(str(doc.exchange_rate)) != 1:
        throw("Base currency exchange rate must equal 1.")
    if doc.docstatus not in (0, 1): return
    # Serialise by transaction type, not by bank, so opposite banks cannot race.
    t = get_table("Transaction Type")
    locked = db.conn().execute(select(t.c.default_account,t.c.disabled).where(t.c.name==TRANSFER).with_for_update()).mappings().first()
    if not locked or locked["disabled"] or locked["default_account"] != l.account:
        throw("Internal transfer configuration changed. Reload and retry.")
    for kind in ("Payment", "Receipt"):
        t = get_table(kind)
        hits = db.conn().execute(select(t).where(t.c.docstatus.in_([0,1]),t.c.transaction_type==TRANSFER,func.upper(func.trim(t.c.transfer_reference))==ref)).mappings().all()
        for h in hits:
            if kind == direction:
                if h["name"] == doc.name: continue
                throw("This internal transfer side has already been posted or exists as a draft.")
            if h["cash_account"] == doc.cash_account or not match_values(doc.currency, doc.exchange_rate, l.amount, h["currency"], h["exchange_rate"], h["total_amount"]):
                throw("Opposite internal transfer must use a different bank with the same currency amount and rate, or an equal base-currency value for cross-currency transfers. Record bank fees separately.")
            if h["currency"] != doc.currency and row("Account", l.account, "account_currency")["account_currency"]:
                throw("Cross-currency transfers require an Interbank Clearing account without a currency restriction.")
            # Existing opposite leg must use the same clearing account even after configuration changes.
            from velora import get_doc
            other = get_doc(kind,h["name"],ignore_permissions=True)
            if len(other.lines)!=1 or other.lines[0].account!=l.account:
                throw("Opposite transfer uses a different clearing account.")


def counterpart(doctype, name):
    """Return a permission-checked prefilled draft or the existing active opposite leg.
    The user supplies the other bank and actual statement amount/rate before saving.
    """
    from velora import get_doc
    from velora.permissions import check_permission
    from velora.meta.registry import registry
    if doctype not in ("Payment", "Receipt"):
        throw("Select a Payment or Receipt.")
    doc = get_doc(doctype, name)
    if doc.docstatus != 1 or doc.transaction_type != TRANSFER:
        throw("Submit the first Internal Bank Transfer voucher before preparing its counterpart.")
    # Do not expose hidden source fields through this endpoint.
    from velora.permissions import field_access
    if any(field_access(doctype, f) == "hidden" for f in ("docstatus", "transaction_type", "transfer_reference", "currency", "exchange_rate", "total_amount", "lines", "posting_date")):
        from velora.exceptions import PermissionDenied
        raise PermissionDenied("Transfer details are restricted.")
    target = "Receipt" if doctype == "Payment" else "Payment"
    t = get_table(target)
    existing = db.conn().execute(select(t.c.name).where(t.c.docstatus.in_([0,1]),t.c.transaction_type==TRANSFER,func.upper(func.trim(t.c.transfer_reference))==doc.transfer_reference)).scalars().all()
    if existing:
        other = get_doc(target, existing[0])
        return {"doctype": target, "name": other.name}
    check_permission(registry.get(target), "create")
    if len(doc.lines) != 1: throw("Invalid transfer source.")
    l = doc.lines[0]
    if any(field_access(l.doctype, f) == "hidden" for f in ("account", "amount")):
        from velora.exceptions import PermissionDenied
        raise PermissionDenied("Transfer line details are restricted.")
    return {"doctype":target, "base_value":str(base_value(l.amount,doc.exchange_rate)), "values":{
        "transaction_type":TRANSFER, "transfer_reference":doc.transfer_reference, "purpose":"Other "+target,
        "payment_method":"Bank Transfer", "posting_date":str(doc.posting_date),
        "receipt_date" if target=="Receipt" else "payment_date":str(doc.posting_date),
        "currency":doc.currency,"exchange_rate":str(doc.exchange_rate),"single_line":0,
        "narration":"Counterpart of "+doctype+" "+doc.name,
        "lines":[{"account":l.account,"entry_side":"Credit" if target=="Receipt" else "Debit","amount":str(l.amount)}]}}
