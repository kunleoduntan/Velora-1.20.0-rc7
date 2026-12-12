"""Medicine stock is VeloraERP's inventory; CareMatrix keeps no stock records of its own.

A medication is linked to an ERP Inventory Item (a stock item, usually batch-tracked). Receiving, transferring, counting, scrapping and reordering are done in the
ERP's own forms (Stock Entry, Stock Transfer, Stock Reconciliation, Material Request, Batch, Warehouse). CareMatrix only does what is clinical:
  * checks what can be dispensed (valid, unexpired batches outside quarantine warehouses, earliest expiry first),
  * issues the dispensed or vaccinated quantity as one ERP Delivery Note (the ERP's own stock-out document for goods sold), so the ERP stock ledger, valuation and cost of sales are posted by the ERP,
  * cancels that Delivery Note when the dispensing or vaccination is cancelled.
"""
from carematrix import host
from carematrix.host import _
from carematrix.host import cint, flt, getdate, nowdate

DELIVERY = "Delivery Note"
from carematrix import standalone_stock as local
from carematrix import ledger


def item_of(medication, required=True):
    """The ERP Inventory Item behind a medication."""
    if not ledger.integrated(): return medication
    item = host.db.get_value("Healthcare Medication", medication, "item_code") if medication else None
    if item:
        return item
    if required:
        host.throw(_("Link {0} to its ERP Inventory Item (a stock item) on the medication record before it can be dispensed.").format(medication))
    return None


def _quarantine(warehouse) -> bool:
    return bool(warehouse and cint(host.db.get_value("Warehouse", warehouse, "is_quarantine_warehouse")))


def batches(medication, warehouse=None, on=None):
    """What is on hand for a medication, one row per batch, earliest expiry first: [{batch, batch_number, expiry_date, warehouse, quantity}].

    Expired, disabled and quarantine-warehouse stock is left out: it cannot be dispensed."""
    if not ledger.integrated(): return local.batches(medication,warehouse,on)
    from velora_erp.finance.inventory.ledger import get_stock_balances
    item = item_of(medication)
    today = getdate(on or nowdate())
    known = {b.name: b for b in host.get_all("Batch", filters={"item_code": item}, fields=["name", "batch_number", "expiry_date", "disabled"], ignore_permissions=True)}
    out = []
    for row in get_stock_balances(item_code=item, warehouse=warehouse or None):
        qty = float(row["qty"])
        if qty <= 0 or _quarantine(row["warehouse"]):
            continue
        batch = known.get(row["batch"]) if row["batch"] else None
        if row["batch"] and (not batch or cint(batch.disabled)):
            continue
        expiry = getdate(batch.expiry_date) if batch and batch.expiry_date else None
        if expiry and expiry < today:
            continue
        out.append({"batch": row["batch"], "batch_number": batch.batch_number if batch else None, "expiry_date": expiry, "warehouse": row["warehouse"], "quantity": qty})
    far = getdate("9999-12-31")
    return sorted(out, key=lambda r: (r["expiry_date"] or far, r["batch"] or "", r["warehouse"] or ""))


def total_available(medication, warehouse=None):
    """Units that can actually be dispensed (valid batches only)."""
    return round(sum(r["quantity"] for r in batches(medication, warehouse)), 4)


def allocate_fefo(medication, quantity, warehouse=None):
    """[(batch, quantity)] taking the earliest-expiring usable batches first; a medication that is not batch-tracked gives [(None, quantity)].
    Raises with the shortfall if stock is insufficient."""
    need = flt(quantity)
    plan = []
    for b in batches(medication, warehouse):
        if need <= 0:
            break
        take = min(b["quantity"], need)
        plan.append((b["batch"], take))
        need = round(need - take, 6)
    if need > 0:
        have = round(sum(q for _b, q in plan), 4)
        host.throw(_("Not enough usable stock of {0}: {1} requested, {2} available.").format(medication, flt(quantity), have))
    merged = {}
    for batch, qty in plan:        # an untracked item is one balance, however many ledger rows it has
        merged[batch] = round(merged.get(batch, 0) + qty, 6)
    return list(merged.items())


def warehouse_for(warehouse=None):
    """The issuing warehouse: the one on the document, else the pharmacy warehouse chosen once in CareMatrix Settings."""
    chosen = warehouse or host.settings_value("pharmacy_warehouse")
    if not chosen:
        host.throw(_("Choose the Pharmacy Warehouse in CareMatrix Settings (the ERP warehouse medicines are issued from)."))
    return chosen


def issue(*, patient, warehouse, lines, reference, remarks):
    """Issue dispensed medicines as ONE submitted ERP Delivery Note to the patient's ERP customer. lines: [{medication, quantity, batch, rate, note}]. Returns its name.

    The Delivery Note is the only thing that takes the stock out and posts the cost of the medicines. The charge is billed later on the patient's bill (a Sales Invoice
    that does NOT issue stock again), so the sale and the stock are two sides of one dispensing, cross-referenced, and neither can be entered twice."""
    return issue_items(patient=patient, warehouse=warehouse, reference=reference, remarks=remarks,
                       lines=[{"item_code": item_of(ln["medication"]), "quantity": ln["quantity"], "batch": ln.get("batch"), "rate": ln.get("rate"), "note": ln.get("note")} for ln in lines])


def issue_items(*, patient, warehouse, lines, reference, remarks):
    """The same single Delivery Note for any ERP stock items (consumables used on a patient). lines: [{item_code, quantity, batch, rate, note}]."""
    if not ledger.integrated(): return local.issue(patient,warehouse_for(warehouse),lines,reference,remarks)
    from carematrix.utils import billing
    rows = []
    for ln in lines:
        item = ln["item_code"]
        rows.append({"item_code": item, "quantity": flt(ln["quantity"]), "uom": host.db.get_value("Inventory Item", item, "stock_uom"), "batch": ln.get("batch") or None,
                     "rate": flt(ln.get("rate")), "description": ln.get("note") or reference})
    note = host.get_doc({"doctype": DELIVERY, "document_date": nowdate(), "party": billing._customer_for_patient(patient), "warehouse": warehouse_for(warehouse),
                         "narration": f"{remarks} ({reference})", "lines": rows})
    note.insert(ignore_permissions=True)
    note.submit(ignore_permissions=True)
    return note.name


FREE_REASONS = ["Charity", "Staff Benefit", "Sample", "Programme (Government or NGO)", "Donation Given", "Hospital Use", "Other"]


def free_issue_account(chosen=None):
    """The expense account a free issue is charged to: the one on the document, else the one in CareMatrix Settings."""
    if not ledger.integrated(): return chosen
    account = chosen or host.settings_value("free_issue_account")
    if not account:
        host.throw(_("Choose the Free Issue Account in CareMatrix Settings (the expense account charged when stock is given out free)."))
    return account


def consume(*, warehouse, lines, reference, remarks, expense_account=None):
    """Stock that leaves without a sale (given free, donated, or used by the hospital): ONE ERP Stock Entry (Material Issue). The ERP debits the expense account
    and credits the inventory account. lines: [{item_code, quantity, batch, note}]."""
    if not ledger.integrated(): return local.issue(None,warehouse_for(warehouse),lines,reference,remarks)
    account = free_issue_account(expense_account)
    rows = [{"item_code": ln["item_code"], "quantity": flt(ln["quantity"]), "uom": host.db.get_value("Inventory Item", ln["item_code"], "stock_uom"), "batch": ln.get("batch") or None,
             "expense_account": account, "note": ln.get("note") or reference} for ln in lines]
    entry = host.get_doc({"doctype": "Stock Entry", "stock_entry_type": "Material Issue", "posting_date": nowdate(), "warehouse": warehouse_for(warehouse), "remarks": f"{remarks} ({reference})", "lines": rows})
    entry.insert(ignore_permissions=True)
    entry.submit(ignore_permissions=True)
    return entry.name


def reverse_entry(name):
    """Cancel the Stock Entry that issued the stock."""
    if name and name.startswith("CMS-"): return local.reverse(name)
    if name and host.db.get_value("Stock Entry", name, "docstatus") == 1:
        host.get_doc("Stock Entry", name).cancel(ignore_permissions=True)


def reverse(note):
    """Cancel the Delivery Note that issued the stock; the ERP puts the quantity back."""
    if note and note.startswith("CMS-"): return local.reverse(note)
    if note and host.db.get_value(DELIVERY, note, "docstatus") == 1:
        host.get_doc(DELIVERY, note).cancel(ignore_permissions=True)


# ---- read-only views for the pharmacy (the ERP's own reports are the full ones) -----------------------------------------------------------------
def _require_complete_read(dt, fields):
    from velora import get_count, get_list
    host.has_permission(dt, "read", throw=True)
    get_list(dt, fields=fields, limit=1)
    if get_count(dt) != get_count(dt, ignore_permissions=True):
        host.throw("Complete stock data is required for this operation; contact an administrator for a scoped inventory report.")


def _stock_view_access():
    if ledger.integrated():
        for dt, fields in [("Inventory Item", ["name", "stock_uom"]), ("Warehouse", ["name", "is_quarantine_warehouse"]),
                           ("Batch", ["name", "expiry_date", "batch_number", "disabled"]),
                           ("Stock Ledger Record", ["item_code", "warehouse", "batch", "actual_qty"])]:
            _require_complete_read(dt, fields)
    else:
        _require_complete_read(local.BATCH, ["medication", "warehouse", "batch_number", "expiry_date", "receipt_date", "received_quantity", "quarantined"])
        _require_complete_read(local.ISSUE, ["batch", "quantity"])


@host.whitelist()
def stock_summary(warehouse=None):
    """Clinical availability projection, not a second inventory report or ledger."""
    _stock_view_access()
    erp = ledger.integrated()
    rows = []
    fields = ["name", "medication_name", "item_code"] if erp else ["name", "medication_name"]
    for m in host.get_list("Healthcare Medication", filters={"item_code": ["is", "set"]} if erp else {}, fields=fields, limit_page_length=0):
        for b in batches(m.name, warehouse):
            rows.append({"medication": m.name, "medication_name": m.medication_name, "item_code": m.item_code if erp else m.name, **b})
    return rows


@host.whitelist()
def low_stock(warehouse=None):
    """Standalone clinical reorder indicator; integrated mode uses the canonical ERP report."""
    if ledger.integrated():
        from velora.reporting.runner import run_report
        if warehouse:host.throw("ERP Reorder Status is company-wide, not a warehouse reorder report.")
        meds = {m.item_code:m for m in host.get_list("Healthcare Medication",filters={"item_code":["is","set"]},fields=["name","medication_name","item_code"],limit_page_length=0)}
        rows = run_report("Reorder Status",{}).to_dict()["rows"]
        return [{**r["values"],"medication":meds[r["values"]["item_code"]].name,"medication_name":meds[r["values"]["item_code"]].medication_name} for r in rows if r["values"].get("item_code") in meds]
    _stock_view_access()
    rows = []
    for m in host.get_list("Healthcare Medication", fields=["name", "medication_name", "reorder_level"], limit_page_length=0):
        threshold = flt(m.reorder_level)
        if threshold <= 0: continue
        available = total_available(m.name, warehouse)
        if available <= threshold:
            rows.append(dict(medication=m.name, medication_name=m.medication_name, item_code=m.name, on_hand=available, reorder_level=threshold, warehouse=warehouse))
    return rows


@host.whitelist()
def expiry_alerts(days=90, warehouse=None):
    """Standalone batch expiry projection; integrated mode uses the native ERP report."""
    if ledger.integrated():
        from velora.reporting.runner import run_report
        days=cint(days)
        if days<0 or days>3650:host.throw("Expiry window must be between 0 and 3650 days.")
        meds = {m.item_code:m for m in host.get_list("Healthcare Medication",filters={"item_code":["is","set"]},fields=["name","medication_name","item_code"],limit_page_length=0)}
        filters={"days":days}
        if warehouse:filters["warehouse"]=warehouse
        rows=run_report("Batch Expiry",filters).to_dict()["rows"]
        return [{**r["values"],"medication":meds[r["values"]["item_code"]].name,"medication_name":meds[r["values"]["item_code"]].medication_name} for r in rows if r["values"].get("item_code") in meds]
    _stock_view_access()
    days = cint(days)
    if days < 0 or days > 3650: host.throw("Expiry window must be between 0 and 3650 days.")
    today = getdate(nowdate())
    meds = {m.name:m.medication_name for m in host.get_list("Healthcare Medication", fields=["name", "medication_name"], limit_page_length=0)}
    filt = {"docstatus":1}
    if warehouse: filt["warehouse"] = warehouse
    rows = []
    for b in host.get_list(local.BATCH, filters=filt, fields=["name", "medication", "warehouse", "batch_number", "expiry_date", "quarantined"], limit_page_length=0):
        if b.medication not in meds: continue
        left = (getdate(b.expiry_date)-today).days
        quantity = local.remaining(b.name)
        if left <= days and quantity > 0:
            rows.append(dict(medication=b.medication, medication_name=meds[b.medication], item_code=b.medication, batch=b.name, warehouse=b.warehouse,
                             expiry_date=b.expiry_date, quantity=float(quantity), days_left=left, status="Expired" if left<0 else "Expiring soon", quarantined=bool(b.quarantined)))
    return sorted(rows, key=lambda r:(r["days_left"],r["batch"]))


@host.whitelist()
def check_availability(medication, warehouse=None, quantity=0):
    host.has_permission("Pharmacy Dispensing", "read", throw=True)
    host.has_permission("Healthcare Medication", "read", doc=medication, throw=True)
    _stock_view_access()
    have = total_available(medication, warehouse or None)
    return {"available": have >= flt(quantity), "current_stock": have, "required": flt(quantity)}
