"""Canonical batch output generation; native permissions and workflows are never bypassed."""
from decimal import Decimal
from velora import db, get_doc, new_doc, throw
from velora.db.tables import get_table
from velora.meta.registry import registry
from velora.permissions import has_permission
from velora_erp.finance.doctype._utils import db_update, db_update_child
from velora_erp.finance.source_documents import decimal_amount, approval_required
from velora_erp.finance.validation import row
from sqlalchemy import select

PARENTS = {"Journal Entry Voucher", "Batch Bank Transaction", "Bank Transaction Processor"}

def journal_payload(parent, line):
    from velora_erp.finance.doctype.journal_entry_voucher.journal_entry_voucher import resolve_leg, _dimension_codes
    account, party_type, party, _ = resolve_leg(line, line.idx)
    amount = decimal_amount(line.amount, "Journal amount")
    debit = line.trans_effect == "Debit"
    codes = _dimension_codes()
    def dimensions(project):
        return {codes[k]: v for k, v in (("PROJECT", project), ("BRANCH", line.branch)) if v and k in codes}
    common = dict(line_description=line.transaction_description, transaction_date=line.trans_date, external_reference=parent.reference_number)
    return "General Journal", dict(voucher_date=line.trans_date, posting_date=parent.posting_date,
        purpose="General Adjustment", reference_number=parent.reference_number, currency=parent.currency,
        exchange_rate=parent.exchange_rate, narration=line.transaction_description or parent.narration,
        lines=[dict(account=account, debit=amount if debit else 0, credit=0 if debit else amount,
                    party_type=party_type, party=party, cost_centre=line.cost_centre,
                    asset=line.repair_asset if debit else None, dimensions=dimensions(line.project), **common),
               dict(account=line.corresponding_account, debit=0 if debit else amount, credit=amount if debit else 0,
                    cost_centre=line.corresponding_cost_centre or line.cost_centre,
                    asset=None if debit else line.repair_asset, dimensions=dimensions(line.corresponding_project or line.project), **common)])

def cash_purpose(line):
    direction, party_type, party = line.direction, line.party_type, line.party
    if not party_type and not party:
        from velora_erp.finance.cash_transactions import RECEIPT_PURPOSES, PAYMENT_PURPOSES
        purposes = RECEIPT_PURPOSES if direction == "Receipt" else PAYMENT_PURPOSES
        explicit = line.cash_purpose
        if explicit and (explicit not in purposes or purposes[explicit][0] or explicit == "Lease Payment"):
            throw("Select a valid purpose for a non-party bank movement.")
        return explicit or "Other " + direction
    if not party_type or not party:
        throw("Both Party Type and Party are required for a batch transaction.")
    fields = {"Customer": "control_account", "Supplier": "control_account", "Employee": "default_payable_account"}
    if party_type not in fields:
        throw("Unsupported party type for bank batch.")
    master = row(party_type, party, "name", "disabled", fields[party_type], "advance_account")
    if not master or master["disabled"]:
        throw("Select an active party for the bank transaction.")
    account = line.offset_account
    if account == master.get(fields[party_type]):
        purpose = {("Receipt", "Customer"): "Customer Receipt", ("Payment", "Customer"): "Customer Refund",
                   ("Receipt", "Supplier"): "Supplier Refund", ("Payment", "Supplier"): "Supplier Payment",
                   ("Payment", "Employee"): "Employee Reimbursement"}.get((direction, party_type))
    elif account == master.get("advance_account"):
        purpose = {("Receipt", "Customer"): "Customer Advance", ("Receipt", "Supplier"): "Supplier Refund",
                   ("Payment", "Supplier"): "Supplier Advance", ("Receipt", "Employee"): "Employee Repayment",
                   ("Payment", "Employee"): "Employee Advance"}.get((direction, party_type))
    else:
        purpose = None
    if not purpose:
        throw("This party and offset account cannot be safely classified. Use a dedicated Payment or Receipt with the correct purpose.")
    if line.cash_purpose and line.cash_purpose != purpose:
        throw("Selected cash purpose does not match the party and offset account.")
    return purpose

def cash_payload(parent, line):
    direction = line.direction
    bank = row("Account", parent.bank_account, "name", "account_type")
    from .bank_splits import payload_lines
    split = payload_lines(parent,line)
    offset = row("Account", line.offset_account, "name", "account_type") if not split else None
    if not bank or (not split and (not offset or line.offset_account == parent.bank_account)):
        throw("Bank and offset accounts must be different active accounts.")
    if offset and offset["account_type"] in {"BANK", "CASH"}:
        throw("Bank-to-bank or cash transfers require a separately controlled transfer; do not import both sides independently.")
    if parent.bank:
        master = row("Bank Account", parent.bank, "name", "gl_account", "disabled")
        if not master or master["disabled"] or master["gl_account"] != parent.bank_account:
            throw("The selected Bank Account does not match the batch bank GL account.")
    processor = parent.doctype == "Bank Transaction Processor"
    reference = line.bank_reference if processor else line.reference
    fields = dict(posting_date=line.transaction_date if processor else parent.posting_date, currency=parent.currency, exchange_rate=parent.exchange_rate,
                  purpose=line.cash_purpose if split else cash_purpose(line), transaction_type=line.transaction_type, cash_account=parent.bank_account, bank_account=parent.bank,
                  payment_method="Cash" if bank["account_type"] == "CASH" else "Bank Transfer",
                  single_line=0, external_reference=reference, transfer_reference=(str(line.transfer_reference or reference or "").strip().upper() if line.transaction_type == "Internal Bank Transfer" else None), value_date=line.value_date,
                  narration=line.description,
                  lines=split or [dict(account=line.offset_account, amount=decimal_amount(line.amount,"Bank amount"),
                              entry_side="Credit" if direction == "Receipt" else "Debit", party_type=line.party_type,
                              party=line.party, cost_centre=line.cost_centre, business_unit=line.business_unit,
                              dimensions=line.dimensions or {}, description=line.description,
                              invoice_reference=line.invoice_reference, allocation_amount=line.allocation_amount or 0)])
    fields["received_from" if direction == "Receipt" else "beneficiary"] = line.counterparty_name
    fields["receipt_date" if direction == "Receipt" else "payment_date"] = line.transaction_date
    if line.party_type:
        fields["party_type"] = line.party_type
        fields[line.party_type.lower()] = line.party
    return direction, fields

def payload(parent, line):
    return journal_payload(parent, line) if parent.doctype == "Journal Entry Voucher" else cash_payload(parent, line)

def existing_bank_voucher(target, cash_account, transaction_date, reference, amount):
    """Return whether an exact active voucher exists; never disclose its identity.

    This is duplicate protection, not a confirmed statement reconciliation.
    The final generation path also performs this check under the bank lock.
    """
    from sqlalchemy import func
    if target not in {"Receipt", "Payment"} or not str(reference or "").strip():
        return False
    t = get_table(target)
    date_field = t.c.payment_date if target == "Payment" else t.c.receipt_date
    ref = str(reference).strip().casefold()
    with db.transaction() as conn:
        return conn.execute(select(t.c.name).where(
            t.c.docstatus.in_([0,1]), t.c.cash_account==cash_account,
            date_field==transaction_date, func.lower(func.trim(t.c.external_reference))==ref,
            t.c.total_amount==amount).limit(1)).first() is not None


def generate_documents(parent, rows, childtype):
    """One transaction. If any child requires its own workflow, stage all as drafts."""
    children = []
    if parent.doctype != "Journal Entry Voucher":
        account_table = get_table("Account")
        db.conn().execute(select(account_table.c.name).where(account_table.c.name == parent.bank_account).with_for_update()).first()
    for line in rows:
        target, values = payload(parent, line)
        if target in {"Payment", "Receipt"} and values.get("external_reference"):
            exists = existing_bank_voucher(target, values["cash_account"], line.transaction_date, values["external_reference"], line.amount)
            if exists and (parent.doctype == "Bank Transaction Processor" or not line.allow_duplicate):
                throw("Already posted or staged bank voucher with this reference, date and amount. Match the existing voucher instead.")
        child = new_doc(target, **values, source_doctype=parent.doctype, source_document=parent.name, batch_source_row=line.name)
        child.flags.batch_generation = True
        child.insert()
        child.flags.batch_generation = False
        changes = {"generated_document": child.name}
        if childtype in {"Bank Transaction Line", "Bank Statement Transaction"}: changes["generated_doctype"] = target
        db_update_child(childtype, line.name, **changes)
        for key, value in changes.items(): setattr(line, key, value)
        children.append(child)
    db_update(parent, generated_count=len(children))
    if all(not approval_required(c.doctype) and has_permission(registry.get(c.doctype), "submit") for c in children):
        for child in children: child.submit()

def _same(actual, expected):
    if isinstance(expected, (int, float, Decimal)):
        return Decimal(str(actual or 0)) == Decimal(str(expected))
    if isinstance(expected, dict): return (actual or {}) == expected
    if expected is None or expected == "": return actual is None or actual == ""
    return str(actual) == str(expected)

def validate_origin(doc, submitting=False):
    """Lock lineage and financial content; prevent posting a cancelled source."""
    old = getattr(doc, "_old", None) or {}
    predecessor = None
    if doc.get("amended_from"):
        predecessor = get_doc(doc.doctype, doc.amended_from)
        if predecessor.source_doctype in PARENTS:
            for key in ("source_doctype", "source_document", "batch_source_row"):
                if not _same(getattr(doc,key,None), getattr(predecessor,key,None)):
                    throw("An amended batch voucher must preserve its original batch lineage.")
    if old.get("source_doctype") in PARENTS:
        for key in ("source_doctype", "source_document", "batch_source_row", "amended_from"):
            if not _same(getattr(doc,key,None), old.get(key)): throw("Generated batch lineage cannot be changed.")
    if doc.source_doctype not in PARENTS:
        if doc.batch_source_row: throw("Batch source row requires a valid batch source.")
        return
    if getattr(doc.flags, "batch_generation", False) and not submitting: return
    if not doc.source_document or not doc.batch_source_row: throw("Batch source document and row are required.")
    table = get_table(doc.source_doctype)
    status = db.conn().execute(select(table.c.docstatus).where(table.c.name == doc.source_document).with_for_update()).scalar()
    if status != 1: throw("The source batch must be submitted and active.")
    parent = get_doc(doc.source_doctype, doc.source_document, ignore_permissions=True)
    rows = parent.lines if parent.doctype == "Journal Entry Voucher" else parent.transactions
    line = next((l for l in rows if l.name == doc.batch_source_row), None)
    if not line: throw("The source batch row does not exist.")
    if predecessor:
        # The registered row retains its original voucher; follow cancelled amendment ancestry.
        cursor = predecessor
        seen = set()
        while True:
            if cursor.name in seen or cursor.docstatus != 2 or any(not _same(getattr(cursor,k,None),getattr(doc,k,None)) for k in ("source_doctype","source_document","batch_source_row")):
                throw("Invalid cancelled batch amendment ancestry.")
            seen.add(cursor.name)
            if cursor.name == line.generated_document: break
            if not cursor.get("amended_from"): throw("Amendment does not descend from the registered batch voucher.")
            cursor = get_doc(doc.doctype, cursor.amended_from, ignore_permissions=True)
        from velora.document.amend import amendment_of
        if amendment_of(doc.doctype, predecessor.name) not in (None, doc.name):
            throw("This batch voucher already has an amendment.")
        if doc.doctype in {"Receipt", "Payment"}:
            for key in ("cash_account", "bank_account", "external_reference", "transaction_type", "transfer_reference", "currency"):
                if not _same(getattr(doc,key,None),getattr(predecessor,key,None)):
                    throw(f"Batch cash amendment must preserve {key}; correct the statement identity separately.")
        return
    if line.generated_document != doc.name: throw("This document is not the registered output of its source batch row.")
    target, expected = payload(parent, line)
    if target != doc.doctype: throw("Generated document type does not match the source batch row.")
    expected_lines = expected.pop("lines")
    for key, value in expected.items():
        if not _same(getattr(doc,key,None), value): throw(f"Generated batch field {key} cannot be changed; correct the source batch instead.")
    if len(doc.lines) != len(expected_lines): throw("Generated accounting lines cannot be added or removed.")
    for actual, values in zip(doc.lines, expected_lines):
        for key, value in values.items():
            if not _same(getattr(actual,key,None),value): throw(f"Generated batch line field {key} cannot be changed.")
    if doc.doctype in {"Receipt", "Payment"}:
        if doc.is_shared_cost or doc.is_amortised_cost or doc.single_line: throw("Generated batch vouchers cannot change the approved cost treatment.")
        for l in doc.lines:
            if any(getattr(l, key, None) for key in ("tax_code","tax_rate","tax_amount","taxable_amount","tax_jurisdiction","settlement_reference")):
                throw("Tax changes require a dedicated voucher, not an altered batch output.")


def prevent_generated_delete(doc):
    if doc.source_doctype in PARENTS and doc.batch_source_row:
        from velora import get_list
        parent = get_list(doc.source_doctype, filters={"name":doc.source_document}, fields=["docstatus"], limit=1, ignore_permissions=True)
        if parent and parent[0]["docstatus"] == 1:
            throw("Cancel the source batch before deleting a generated draft.")


def check_manual_accounts(accounts):
    bank_accounts = set()
    for name in accounts:
        a = row("Account", name, "is_control_account", "allow_manual_posting", "account_type")
        if a and (a["is_control_account"] or a["account_type"] == "INTERBANK_CLEARING" or not a["allow_manual_posting"]):
            throw(f"Direct manual posting to account {name} is prohibited; use its dedicated operational document.")
        if a and a["account_type"] == "BANK": bank_accounts.add(name)
    if len(bank_accounts) > 1:
        throw("Bank-to-bank manual journals are prohibited; use Internal Bank Transfer.")
