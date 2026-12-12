"""Every way CareMatrix moves money, written down once.

CareMatrix owns no ledger. Each source below is a business event that VeloraERP's finance engine books by its own documents (a Sales Invoice, a Receipt or a Payment
through the source adapter contract). This register is what keeps the hand-off guided and maintained: it names the event, the ERP document it becomes, the accounts the
hospital must have chosen in CareMatrix Settings for it, and `check()` verifies those accounts are set and exist in VeloraERP. A new source is added here, with its test,
before any code raises a document for it (tests/test_posting_sources.py fails if the code and this register drift apart).
"""
from __future__ import annotations

from . import host
from .host import _

ALWAYS = ("default_customer_group", "receivable_account")
ITEMS = ("service_item_group", "service_uom")      # billed lines are ERP Inventory Items: services need a group and a unit

SOURCES = [
    {"key": "patient-invoice-patient", "event": "A patient invoice is issued: the patient's share", "source": "Patient Invoice", "erp": "Sales Invoice", "side": "Dr patient receivable / Cr income, tax",
     "needs": ALWAYS + ITEMS + ("income_account",), "optional": ("tax_account", "consultation_income_account", "lab_income_account", "radiology_income_account", "pharmacy_income_account", "procedure_income_account", "room_income_account")},
    {"key": "patient-invoice-insurer", "event": "A patient invoice is issued: the HMO's share", "source": "Patient Invoice", "erp": "Sales Invoice", "side": "Dr HMO receivable / Cr income, tax",
     "needs": ALWAYS + ITEMS + ("income_account",), "optional": ()},
    {"key": "capitation-invoice", "event": "A capitation run is submitted", "source": "HMO Capitation Run", "erp": "Sales Invoice", "side": "Dr HMO receivable / Cr capitation income",
     "needs": ALWAYS + ("capitation_income_account",), "optional": ()},
    {"key": "payment-receipt", "event": "A patient pays, or pays a deposit", "source": "Patient Payment", "erp": "Receipt", "side": "Dr cash or bank / Cr patient receivable (a deposit stays a credit on the account)",
     "needs": ALWAYS + ("cash_account", "settlement_bank_account"), "optional": ("advance_account",)},
    {"key": "deposit-refund", "event": "An unused deposit is refunded", "source": "Patient Payment", "erp": "Payment", "side": "Dr patient receivable / Cr cash or bank",
     "needs": ALWAYS + ("cash_account", "settlement_bank_account"), "optional": ()},
    {"key": "hmo-receipt", "event": "An HMO pays a claim or a capitation invoice", "source": "Insurance Claim / HMO Remittance", "erp": "Receipt", "side": "Dr bank / Cr HMO receivable",
     "needs": ALWAYS + ("settlement_bank_account",), "optional": ()},
    {"key": "hmo-withholding-writeoff", "event": "An HMO remits less than billed (tax withheld, amount disallowed)", "source": "HMO Remittance", "erp": "Receipt", "side": "Dr withholding-tax receivable, Dr write-off / Cr HMO receivable",
     "needs": ALWAYS + ("wht_receivable_account", "claim_writeoff_account"), "optional": ()},
]
ACCOUNT_FIELDS = {"income_account", "tax_account", "receivable_account", "advance_account", "cash_account", "settlement_bank_account", "wht_receivable_account", "capitation_income_account",
                  "claim_writeoff_account", "consultation_income_account", "lab_income_account", "radiology_income_account", "pharmacy_income_account", "procedure_income_account", "room_income_account"}


def _label(field):
    f = host.registry.get("CareMatrix Settings").get_field(field)
    return (f.get("label") if isinstance(f, dict) else getattr(f, "label", None)) or field.replace("_", " ")


def check() -> list[dict]:
    """One row per source: {key, event, erp, ok, problems[]}. Reads only; changes nothing."""
    engine = host.registry.exists("Sales Invoice") and host.registry.exists("Customer") and host.registry.exists("Receipt") and host.registry.exists("Payment")
    out = []
    for s in SOURCES:
        problems = [] if engine else [_("VeloraERP finance is not installed")]
        if engine:
            for field in s["needs"]:
                value = host.settings_value(field)
                if not value:
                    problems.append(_("{0} is not set").format(_label(field)))
                    continue
                target = {"default_customer_group": "Customer Group", "service_item_group": "Item Group", "service_uom": "Unit of Measure"}.get(field, "Account")
                if not host.db.exists(target, value):
                    problems.append(_("{0}: '{1}' does not exist in VeloraERP").format(_label(field), value))
        out.append({"key": s["key"], "event": s["event"], "source": s["source"], "erp": s["erp"], "side": s["side"], "ok": not problems, "problems": problems})
    return out


@host.whitelist()
def finance_readiness():
    """The register with each source's state, for the administrator (Settings page and the install check)."""
    host.has_permission("CareMatrix Settings", "read", throw=True)
    return check()
