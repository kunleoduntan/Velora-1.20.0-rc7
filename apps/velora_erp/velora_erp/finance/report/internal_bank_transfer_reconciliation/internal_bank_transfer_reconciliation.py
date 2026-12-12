from collections import defaultdict
from decimal import Decimal
from sqlalchemy import select
from velora import db, throw
from velora.db.tables import get_table
from velora.permissions import check_permission, field_access, row_policy_sql
from velora.exceptions import PermissionDenied
from velora.meta.registry import registry
from velora.reporting import Column, ReportBuilder
from velora_erp.finance.internal_transfers import TRANSFER, base_value, match_values

MAX_ROWS = 5000

def execute(filters):
    filters = filters or {}
    grouped = defaultdict(dict)
    # Matching must see both sides. Refuse restricted scopes rather than report false exceptions.
    with db.transaction() as conn:
        for kind in ("Payment", "Receipt"):
            check_permission(registry.get(kind), "read")
            t = get_table(kind)
            fields = ["name", "transfer_reference", "external_reference", "cash_account", "posting_date", "currency", "exchange_rate", "total_amount", "posting_batch", "docstatus", "transaction_type"]
            if row_policy_sql(kind,"read",t) is not None or any(field_access(kind,f)=="hidden" for f in fields):
                raise PermissionDenied("Transfer reconciliation requires unrestricted read access to both bank voucher registers.")
            rows = conn.execute(select(*(t.c[f] for f in fields)).where(t.c.docstatus==1,t.c.transaction_type==TRANSFER).limit(MAX_ROWS+1)).mappings().all()
            if len(rows)>MAX_ROWS: throw("Transfer reconciliation exceeds the 5,000-voucher limit.")
            for r in rows:
                ref = r["transfer_reference"] or "Missing reference: " + r["name"]
                grouped[ref].setdefault(kind,[]).append(dict(r))
    rb=ReportBuilder("Internal Bank Transfer Reconciliation", [Column("reference","Transfer Reference"),Column("status","Status"),Column("currency","Payment Currency"),Column("receipt_currency","Receipt Currency"),Column("payment","Payment"),Column("payment_bank","Source Bank"),Column("payment_reference","Payment Bank Reference"),Column("payment_date","Payment Date","Date"),Column("paid","Paid","Currency",total="none"),Column("receipt","Receipt"),Column("receipt_bank","Destination Bank"),Column("receipt_reference","Receipt Bank Reference"),Column("receipt_date","Receipt Date","Date"),Column("received","Received","Currency",total="none"),Column("paid_base","Paid (Base)","Currency"),Column("received_base","Received (Base)","Currency"),Column("in_transit","Net In Transit (Base)","Currency")])
    for ref,sides in sorted(grouped.items()):
        ps,rs=sides.get("Payment",[]),sides.get("Receipt",[])
        p=ps[0] if ps else {}; r=rs[0] if rs else {}
        paid=Decimal(str(p.get("total_amount") or 0)); received=Decimal(str(r.get("total_amount") or 0))
        status="Awaiting Receipt" if not r else "Awaiting Payment" if not p else "Matched"
        if len(ps)>1 or len(rs)>1 or ref.startswith("Missing reference:") or (p and r and (not match_values(p["currency"],p["exchange_rate"],paid,r["currency"],r["exchange_rate"],received) or p["cash_account"]==r["cash_account"])) or any(not x.get("posting_batch") for x in ps+rs): status="Exception"
        if filters.get("status") and filters["status"]!=status: continue
        rb.row(dict(reference=ref,status=status,currency=p.get("currency"),receipt_currency=r.get("currency"),payment=p.get("name"),payment_bank=p.get("cash_account"),payment_reference=p.get("external_reference"),payment_date=p.get("posting_date"),paid=paid,receipt=r.get("name"),receipt_bank=r.get("cash_account"),receipt_reference=r.get("external_reference"),receipt_date=r.get("posting_date"),received=received,paid_base=base_value(paid,p["exchange_rate"]) if p else 0,received_base=base_value(received,r["exchange_rate"]) if r else 0,in_transit=((base_value(paid,p["exchange_rate"]) if p else 0)-(base_value(received,r["exchange_rate"]) if r else 0)) if status!="Exception" else None))
    return rb.build(filters=[("Status",filters.get("status") or "All")],notes=["Current submitted voucher pairing. Paid and Received show their respective currencies; base columns use the posted exchange rates. Compare the Account Ledger for actual clearing balances."])
