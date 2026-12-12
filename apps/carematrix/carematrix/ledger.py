"""CareMatrix accounting hand-off, with separate standalone operational billing records.

VeloraERP's finance engine owns the money: customers, Sales Invoices, Receipts, Payments, the Account Ledger and the approval rules for each. CareMatrix only says WHAT
happened (a patient was billed, paid, refunded a deposit; an insurer remitted) and which accounts the hospital chose in CareMatrix Settings. Each event is one of the
registered posting sources in `carematrix.posting_sources`, which also checks that the accounts it needs are set and exist in VeloraERP.

Every document raised here is a normal VeloraERP document, so it posts through the engine's source adapter contract exactly as one typed by an accountant would, is
subject to the hospital's approval rules there, and is cancelled there. Where VeloraERP asks for an approval before a document can be submitted, the document is left as a
draft, a task is raised for billing, and `submit_pending()` (run daily and on demand) submits it once approved. Clinical work never depends on the books being ready; money
does: without VeloraERP these events use the standalone operational subledger.
"""
from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal

from . import host
from .host import _, flt

SALES, RECEIPT, PAYMENT = "Sales Invoice", "Receipt", "Payment"
CASH_METHODS = {"Cash"}
OURS = ("Patient Invoice", "HMO Capitation Run", "Patient Payment", "Insurance Claim", "HMO Remittance")


def require():
    """The finance engine must be there for any money to move."""
    if not (host.registry.exists(SALES) and host.registry.exists("Customer") and host.registry.exists(RECEIPT) and host.registry.exists(PAYMENT)):
        host.throw(_("CareMatrix posts all money through VeloraERP finance, and VeloraERP is not installed on this site."))


def cfg(field, default=None):
    return host.settings_value(field, default)


def money(v) -> Decimal:
    return Decimal(str(v or 0)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def need(field, label):
    value = cfg(field)
    if not value:
        host.throw(_("Set {0} in CareMatrix Settings (Billing) first.").format(label))
    return value


# ---- customers ------------------------------------------------------------------------------------------------------------------------------
def _erp_ensure_customer(code, name, kind="Individual"):
    """The VeloraERP customer a patient or an insurer is billed as; created once, with the receivable and deposit accounts chosen in Settings."""
    require()
    code = str(code)[:60]
    existing = host.db.exists("Customer", code)
    if existing:
        return existing
    doc = host.get_doc({"doctype": "Customer", "customer_code": code, "customer_name": (name or code)[:140], "customer_type": kind,
                        "customer_group": need("default_customer_group", _("the Customer Group for patients and insurers")),
                        "control_account": need("receivable_account", _("the Patient & Insurer Receivable Account")),
                        "advance_account": cfg("advance_account"), "currency": cfg("default_currency")})
    doc.insert(ignore_permissions=True)
    return doc.name


# ---- the approval-aware submit -----------------------------------------------------------------------------------------------------------
def _approval_pending(doc) -> bool:
    """True only when the document is genuinely waiting on an active approval workflow (decided from its state, never from the wording of an error)."""
    if str(doc.get("approval_status") or "Pending") in ("Approved", "Rejected"):
        return False
    from velora_erp.finance.source_documents import approval_required
    return bool(approval_required(doc.doctype))


def _submit(doc) -> bool:
    """Submit; a document still waiting for its approval workflow stays a draft (returns False).
    A REJECTED document, a missing/inactive approval workflow or any other refusal is raised, so it is seen and fixed instead of waiting forever."""
    try:
        doc.submit(ignore_permissions=True)
        return True
    except host.ValidationError:
        if _approval_pending(doc):
            return False
        raise


def _erp_is_submitted(doctype, name) -> bool:
    return bool(name) and host.db.get_value(doctype, name, "docstatus") == 1


def _erp_persist(doc):
    """Idempotent source hand-off, with exact source-party/reference matching.
    Reject missing sources in real CareMatrix calls; legacy direct service tests without a source remain possible.
    """
    from velora import db
    # No raw customer data or amounts are used as a key. All posting documents are persisted atomically.
    with db.transaction():
        local.party_lock(doc.doctype)
        source = doc.get('source_doctype'), doc.get('source_document')
        if all(source):
            key = {'source_doctype':source[0], 'source_document':source[1]}
            if doc.doctype == SALES:
                key['party'] = doc.party
            else:
                key['instrument_reference'] = doc.get('instrument_reference')
            hits=host.get_all(doc.doctype,filters=key,fields=['name','docstatus'])
            if hits:
                if len(hits)!=1 or hits[0].docstatus==2:host.throw('Duplicate or cancelled accounting hand-off; review the source.')
                old=host.get_doc(doc.doctype,hits[0].name)
                # Validate economically significant payload values, never silently reuse a conflicting request.
                fields=('party','currency','party_reference') if doc.doctype==SALES else ('currency','cash_account','payment_method','instrument_reference') + (('refund_receipt',) if doc.doctype == PAYMENT else ())
                if any(str(old.get(k) or '')!=str(doc.get(k) or '') for k in fields):host.throw('Accounting hand-off conflicts with the existing source.')
                if len(old.lines)!=len(doc.lines):host.throw('Accounting hand-off lines changed.')
                keys=('account','item_code','quantity','rate','tax_rate') if doc.doctype==SALES else ('account','party','entry_side','amount','invoice_reference','allocation_amount')
                for left,right in zip(old.lines,doc.lines):
                    for k in keys:
                        l,r=left.get(k),right.get(k)
                        if k in ('quantity','rate','tax_rate','amount','allocation_amount'):
                            if Decimal(str(l or 0))!=Decimal(str(r or 0)):host.throw('Accounting hand-off amounts changed.')
                        elif str(l or '')!=str(r or ''):host.throw('Accounting hand-off lines changed.')
                return old.name, old.docstatus==1 or _submit(old)
        doc.insert(ignore_permissions=True)
        return doc.name,_submit(doc)


# ---- invoices ------------------------------------------------------------------------------------------------------------------------------
def _erp_raise_invoice(*, customer, invoice_date, due_date, currency, rows, tax_total=0, reference=None, narration=None, source=None, tax_account=None,
                  cost_centre=None, accounts=None, default_account=None):
    """A Sales Invoice for a patient's or an insurer's share. `rows`: dicts with qty, rate, description, kind. Returns (name, submitted)."""
    accounts = accounts or {}
    net = sum(money(Decimal(str(r["qty"])) * Decimal(str(r["rate"]))) for r in rows)
    if money(tax_total) and (not tax_account or any("tax_rate" not in r for r in rows)):
        host.throw("ERP tax hand-off requires explicit line tax rates and tax account; aggregate tax cannot be inferred.")
    lines = []
    for r in rows:
        account = accounts.get(r.get("kind")) or default_account
        if not account:
            host.throw(_("Set the income account for {0} charges in CareMatrix Settings.").format(r.get("kind") or _("these")))
        line = {"item_code": r.get("item_code"), "uom": r.get("uom"), "price_basis": "Manual",
                "description": (r.get("description") or r.get("item_name") or r.get("kind") or "Service")[:140], "quantity": r["qty"], "rate": r["rate"],
                "amount": float(money(Decimal(str(r["qty"])) * Decimal(str(r["rate"])))), "account": account, "cost_centre": cost_centre}
        if r.get("tax_rate"):
            line.update({"tax_account": tax_account, "tax_rate": r["tax_rate"]})
        lines.append(line)
    expected_tax=sum((money(money(Decimal(str(r["qty"]))*Decimal(str(r["rate"])))*Decimal(str(r.get("tax_rate") or 0))/100) for r in rows),Decimal(0))
    if expected_tax!=money(tax_total):host.throw("ERP line tax does not match the source tax; review rounding and allocation.")
    doc = host.get_doc({"doctype": SALES, "invoice_date": invoice_date, "posting_date": invoice_date, "due_date": due_date, "party": customer,
                        "currency": currency or cfg("default_currency"), "exchange_rate": 1, "party_reference": reference,
                        "narration": narration or reference or "", "lines": lines, "source_doctype": (source or (None,None))[0], "source_document": (source or (None,None))[1], })
    return _erp_persist(doc)


def _erp_outstanding(invoice) -> float:
    """What is still owed on a Sales Invoice (its whole total while it is unsubmitted)."""
    row = host.db.get_value(SALES, invoice, ["docstatus", "grand_total", "amount_settled"], as_dict=True) if invoice else None
    if not row or row.docstatus == 2:
        return 0.0
    return float(money(flt(row.grand_total) - (flt(row.amount_settled) if row.docstatus == 1 else 0)))


# ---- money in and out ------------------------------------------------------------------------------------------------------------------------
def cash_account_for(method):
    return need("cash_account", _("the Cash Account")) if method in CASH_METHODS else need("settlement_bank_account", _("the Bank Account"))


def _party_line(customer, account, side, amount, **extra):
    return {"account": account, "entry_side": side, "amount": float(money(amount)), "party_type": "Customer", "party": customer, **extra}


def _erp_receive(*, customer, amount, method, on, currency=None, reference=None, invoice=None, deductions=(), advance=False, narration=None, source=None):
    """Money from a patient or an insurer. Against an invoice it settles it; as an `advance` it is held on the customer's deposit account.
    `deductions`: [(account, amount, text)] taken off what the insurer pays (withheld tax, agreed write-off): they clear the invoice without cash.
    Returns (name, submitted)."""
    cust = host.db.get_value("Customer", customer, ["control_account", "advance_account"], as_dict=True)
    if money(amount) < 0 or any(money(a) < 0 for _acc, a, _t in deductions):
        host.throw(_("A receipt or a deduction cannot be negative."))
    if deductions and (advance or not invoice):
        host.throw(_("Deductions can only be taken off a payment against an invoice."))
    if not invoice and not advance:
        host.throw(_("Choose the invoice this payment settles, or record it as a deposit."))
    total = money(amount) + sum(money(a) for _acc, a, _t in deductions)
    if total <= 0:
        host.throw(_("A receipt must be for more than zero."))
    # A deposit (advance=True) is a receipt with nothing allocated: VeloraERP keeps it as a credit on the customer's receivable account until it is
    # applied to an invoice or refunded.
    lines = [_party_line(customer, cust.control_account, "Credit", total, invoice_reference=invoice, allocation_amount=float(total) if (invoice and not advance) else 0,
                         description=narration or ("Deposit" if advance else "Payment"))]
    for account, ded, text in deductions:
        lines.append({"account": account, "entry_side": "Debit", "amount": float(money(ded)), "description": text})
    purpose = "Customer Receipt"
    doc = host.get_doc({"doctype": RECEIPT, "receipt_date": on, "posting_date": on, "purpose": purpose, "currency": currency or cfg("default_currency"), "exchange_rate": 1,
                        "cash_account": cash_account_for(method), "payment_method": method, "instrument_reference": reference, "narration": narration or "",
                        "lines": lines, "external_reference": (source or (None, None))[1], "source_doctype": (source or (None,None))[0], "source_document": (source or (None,None))[1]})
    return _erp_persist(doc)




def _erp_refund(*, customer, amount, method, on, currency=None, reference=None, narration=None, source=None):
    """Give back money held on the customer's account (a Customer Refund Payment that debits the receivable and credits cash or bank)."""
    account = host.db.get_value("Customer", customer, "control_account")
    if money(amount) <= 0:
        host.throw(_("A refund must be for more than zero."))
    original = None
    if source and source[0] == "Patient Payment":
        dep = host.db.get_value("Patient Payment", source[1], "refund_deposit")
        original = host.db.get_value("Patient Payment", dep, "payment_entry") if dep else None
    doc = host.get_doc({"doctype": PAYMENT, "refund_receipt": original, "payment_date": on, "posting_date": on, "purpose": "Customer Refund", "currency": currency or cfg("default_currency"), "exchange_rate": 1,
                        "cash_account": cash_account_for(method), "payment_method": method, "instrument_reference": reference, "narration": narration or _("Deposit refund"),
                        "source_doctype": (source or (None,None))[0], "source_document": (source or (None,None))[1], "lines": [_party_line(customer, account, "Debit", amount, description=narration or _("Deposit refund"))]})
    return _erp_persist(doc)


def _erp_cancel(doctype, name):
    """Cancel a submitted document (VeloraERP releases what it settled); a draft is simply deleted."""
    if not name:
        return
    status = host.db.get_value(doctype, name, "docstatus")
    if status == 1:
        host.get_doc(doctype, name).cancel(ignore_permissions=True)
    elif status == 0:
        host.delete_doc(doctype, name, force=True, ignore_permissions=True)


def _sync_after_submit(doctype, name):
    """Bring the patient-side records up to date once an approved hand-off document has been submitted."""
    from carematrix.utils.billing import sync_invoice_payment
    if doctype in (RECEIPT, PAYMENT):
        field = "payment_entry" if doctype == RECEIPT else "refund_reference"
        for pname in host.get_all("Patient Payment", filters={field: name, "docstatus": 1}, pluck="name"):
            pay = host.get_doc("Patient Payment", pname)
            pay.db_set("payment_status", "Completed")
            pay.refresh_deposit_status()
            if pay.invoice:
                sync_invoice_payment(pay.invoice)
    elif doctype == SALES:
        for f in ("sales_invoice", "insurer_sales_invoice"):
            for pname in host.get_all("Patient Invoice", filters={f: name, "docstatus": 1}, pluck="name"):
                sync_invoice_payment(pname)


def submit_pending():
    """Submit hand-off documents that were waiting for approval and have since been approved. Returns how many went through.
    Each document is its own transaction (the submit and the patient-side sync commit together or not at all), and one stuck document never holds back the others."""
    from velora import db
    done = 0
    if not integrated():
        return 0
    for doctype in (SALES, RECEIPT, PAYMENT):
        mine = {"source_doctype": ["in", list(OURS)]}
        for row in host.get_all(doctype, filters={"docstatus": 0, "approval_status": "Approved", **mine}, fields=["name"]):
            try:
                with db.transaction():
                    if _submit(host.get_doc(doctype, row.name)):
                        _sync_after_submit(doctype, row.name)
                        done += 1
            except Exception as e:  # noqa: BLE001, PERF203 - rolled back for this document alone; logged for the billing team
                host.log_error(str(e), f"CareMatrix hand-off: {doctype} {row.name}")
    return done


submit_pending.manages_transactions = True   # the scheduler must not wrap all documents in one transaction (see velora.scheduler)


# Mode-specific dispatch. Local records are operational subledger facts, never GL entries.
from . import standalone as local

def integrated():
    return local.integrated()

def ensure_customer(code, name, kind='Individual'):
    return _erp_ensure_customer(code,name,kind) if integrated() else 'CM-PARTY-'+str(code)

def raise_invoice(**kw):
    local.currency(kw.get('currency'))
    if integrated():return _erp_raise_invoice(**kw)
    total=sum((money(Decimal(str(r['qty']))*Decimal(str(r['rate']))) for r in kw['rows']),Decimal(0))+money(kw.get('tax_total'))
    return local.create('Invoice',kw['customer'],total,on=kw['invoice_date'],cur=kw.get('currency'),source=kw.get('source'),reference=kw.get('reference'),tax=kw.get('tax_total'),details=kw['rows'])

def outstanding(invoice):
    if not invoice:return 0.0
    return local.outstanding(invoice) if invoice.startswith('CMF-') else _erp_outstanding(invoice)

def receive(**kw):
    local.currency(kw.get('currency'))
    if integrated():return _erp_receive(**kw)
    amount=money(kw['amount']); deductions=kw.get('deductions',()); total=amount+sum((money(a) for _,a,_ in deductions),Decimal(0))
    if amount<0 or any(money(a)<0 for _,a,_ in deductions):host.throw('Negative receipt or deduction.')
    if not kw.get('invoice') and not kw.get('advance'):host.throw('Choose an invoice or an advance.')
    if deductions and (kw.get('advance') or not kw.get('invoice')):host.throw('Deductions require an invoice.')
    return local.create('Deposit' if kw.get('advance') else 'Receipt',kw['customer'],total,on=kw['on'],cur=kw.get('currency'),source=kw.get('source'),reference=kw.get('reference'),invoice=kw.get('invoice'),cash=amount,method=kw['method'],details=list(deductions),discriminator=kw.get('reference') if (kw.get('source') or ('',))[0]!='Patient Payment' else None)

def apply_deposit(**kw):
    local.currency(kw.get('currency'))
    if integrated():
        from .erp_deposits import allocate
        return allocate(**kw)
    return local.create('Allocation',kw['customer'],kw['amount'],on=kw['on'],cur=kw.get('currency'),source=kw.get('source'),invoice=kw['invoice'])

def refund(**kw):
    local.currency(kw.get('currency'))
    if integrated():return _erp_refund(**kw)
    return local.create('Refund',kw['customer'],kw['amount'],on=kw['on'],cur=kw.get('currency'),source=kw.get('source'),reference=kw.get('reference'),cash=kw['amount'],method=kw['method'],details=kw.get('narration'))

def cancel(doctype,name):
    if name:
        if name.startswith('CMF-'):local.cancel(name)
        else:_erp_cancel(doctype,name)

def is_submitted(doctype,name):
    if name and name.startswith('CMF-'):
        return host.db.get_value(local.EVENT,name,'docstatus')==1
    return _erp_is_submitted(doctype,name)
