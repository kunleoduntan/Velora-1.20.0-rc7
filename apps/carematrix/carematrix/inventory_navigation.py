"""Navigation only: ERP remains the sole inventory owner when integrated."""
from . import host
from .standalone import integrated
from velora.exceptions import ValidationError
from velora.reporting.runner import can_run

LOCAL_DOCS = {"CareMatrix Stock Batch", "CareMatrix Stock Issue", "CareMatrix Stock Movement", "CareMatrix Financial Event"}
ERP_DOCS = ("Inventory Item", "Warehouse", "Batch", "Stock Entry", "Stock Transfer", "Stock Transfer Receipt", "Stock Reconciliation", "Stock Revaluation", "Purchase Order", "Purchase Receipt", "Purchase Return", "Material Request", "Cycle Count")
ERP_REPORTS = ("Stock Movement Summary", "Stock Ledger", "Stock Balance", "Stock Availability", "Stock Ageing", "Batch Expiry", "Goods in Transit", "Reorder Status")
LOCAL_REPORTS = ("CareMatrix Stock Valuation", "CareMatrix Stock Issue Activity")


def mode():
    try:
        return "ERP" if integrated() else "Standalone"
    except ValidationError:
        # Mixed or missing historical provider: no inventory execution links.
        return "Reconciliation Required"


def allowed_document(doctype, backend):
    if not host.registry.exists(doctype):
        return False
    owner = host.registry.get(doctype).app
    if doctype in LOCAL_DOCS:
        return backend == "Standalone"
    if owner == "velora_erp":
        return backend == "ERP"
    return True


def reports(backend, *, check_user=True):
    names = ERP_REPORTS if backend == "ERP" else LOCAL_REPORTS if backend == "Standalone" else ()
    registered = {r.name:r for r in host.registry.reports()}
    return [name for name in names if name in registered and (not check_user or can_run(registered[name]))]


def inventory_links():
    backend = mode()
    names = ERP_DOCS if backend == "ERP" else ("CareMatrix Stock Batch", "CareMatrix Stock Issue", "CareMatrix Stock Movement") if backend == "Standalone" else ()
    return {"backend":backend, "documents":[n for n in names if host.registry.exists(n) and host.has_permission(n,"read")], "reports":reports(backend)}
