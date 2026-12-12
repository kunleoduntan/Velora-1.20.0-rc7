"""Populate a Fixed Asset Depreciation Run without typing assets one by one, and run depreciation on a schedule.

How depreciation works here
  A run covers one period for one depreciation book. Each asset line is calculated from the asset's own method, life and
  residual value. Periods cannot overlap or leave gaps, so an asset is "due" only when the run starts the day after its
  last depreciation (or on/before its start date for the first run). Posting needs approval; nothing posts by itself.

What this module adds
  eligible()   finds the assets that are due for a period, filtered by category, location, cost centre, business unit,
               project, with counts per category and the reasons others are skipped. Read-only; works on any number of assets.
  create_runs() creates draft runs for ALL matching assets in batches (default 500 assets per run), so 1,000s of assets
               never sit in one form. A batch that fails is split to isolate the faulty asset, which is reported, not lost.
  run_scheduled_depreciation()  daily job: for every book with "Run depreciation automatically" it creates draft runs for
               every month that has ended. Drafts only - a person still reviews and submits (posts). Safe to run repeatedly.
"""
import calendar
import logging
from datetime import date, timedelta
from decimal import Decimal
from velora import get_list, get_doc, new_doc, throw

log = logging.getLogger("velora_erp.depreciation")
D = lambda v: Decimal(str(v or 0))
DAY = lambda v: date.fromisoformat(str(v)[:10])
FILTERS = ("asset_category", "cost_centre", "business_unit", "project", "location")
MAX_ASSETS = 50000
DEFAULT_BATCH = 500


def _book(name):
    if not name:
        defaults = get_list("Fixed Asset Depreciation Book", filters={"is_default": 1, "disabled": 0}, fields=["name"], limit=2, ignore_permissions=True)
        if len(defaults) != 1:
            throw("Select a depreciation book.")
        name = defaults[0]["name"]
    book = get_doc("Fixed Asset Depreciation Book", name, ignore_permissions=True)
    if book.disabled:
        throw("Select an active depreciation book.")
    return book


def _open_run_assets(book_name, start, end, exclude_run=None):
    """Assets already in an unfinished or posted run for this book that overlaps the period."""
    taken = set()
    for r in get_list("Fixed Asset Depreciation Run", filters={"depreciation_book": book_name}, fields=["name", "docstatus", "period_start", "period_end"], limit=5000, ignore_permissions=True):
        if r["docstatus"] == 2 or r["name"] == exclude_run:
            continue
        if DAY(r["period_start"]) <= end and DAY(r["period_end"]) >= start:
            taken.update(l.asset for l in get_doc("Fixed Asset Depreciation Run", r["name"], ignore_permissions=True).lines)
    return taken


def _candidates(book, filters):
    f = [["status", "in", ["Active", "Leased"]]]
    for k in FILTERS:
        v = filters.get(k)
        if v:
            f.append([k, "in", list(v)] if isinstance(v, (list, tuple)) else [k, "=", v])
    fields = ["name", "asset_name", "asset_category", "cost_centre", "location", "carrying_amount", "residual_value", "last_depreciation_date", "depreciation_start_date", "acquisition_date", "components"]
    assets = get_list("Fixed Asset", filters=f, fields=[x for x in fields if x != "components"], limit=MAX_ASSETS, ignore_permissions=True)
    if book.book_type == "Financial":
        return assets, None
    balances = {b["asset"]: b for b in get_list("Fixed Asset Book Balance", filters={"depreciation_book": book.name}, fields=["asset", "carrying_amount", "residual_value", "last_depreciation_date", "depreciation_start_date"], limit=MAX_ASSETS, ignore_permissions=True)}
    return assets, balances


def eligible(depreciation_book=None, period_start=None, period_end=None, filters=None, exclude_run=None, preview=50):
    """Assets due for depreciation in the period, with skip reasons. Read-only."""
    book = _book(depreciation_book)
    if not period_start or not period_end:
        throw("Enter the period start and end first.")
    start, end = DAY(period_start), DAY(period_end)
    if end < start:
        throw("Period End cannot be before Period Start.")
    filters = {k: v for k, v in (filters or {}).items() if k in FILTERS and v}  # a value may be one name or a list of names
    assets, balances = _candidates(book, filters)
    taken = _open_run_assets(book.name, start, end, exclude_run)
    due, skipped, by_cat = [], {}, {}

    def skip(reason):
        skipped[reason] = skipped.get(reason, 0) + 1
    for a in assets:
        src = a
        if balances is not None:
            src = balances.get(a["name"])
            if not src:
                skip("No book balance in this book"); continue
        if a["name"] in taken:
            skip("Already in another run for this period"); continue
        if D(src["carrying_amount"]) <= D(src["residual_value"]):
            skip("Fully depreciated"); continue
        origin = DAY(src.get("depreciation_start_date") or a.get("depreciation_start_date") or a["acquisition_date"])
        last = src.get("last_depreciation_date")
        if last:
            need = DAY(last) + timedelta(days=1)
            if need != start:
                skip(f"Next period must start on a different date (e.g. {need.isoformat()})" if need > start else "Already depreciated beyond the period start"); continue
        elif start > origin:
            skip("First run must start on or before the asset's start date"); continue
        if end < max(start, origin):
            skip("Depreciation has not started yet"); continue
        due.append(a); by_cat[a["asset_category"]] = by_cat.get(a["asset_category"], 0) + 1
    return {"depreciation_book": book.name, "count": len(due), "considered": len(assets), "skipped": skipped, "categories": [{"asset_category": k, "count": v} for k, v in sorted(by_cat.items())],
            "preview": [{"asset": a["name"], "asset_name": a["asset_name"], "asset_category": a["asset_category"], "location": a.get("location")} for a in due[:preview]], "assets": [a["name"] for a in due]}


def _insert(book, start, end, posting, names, remarks):
    run = new_doc("Fixed Asset Depreciation Run", depreciation_book=book.name, period_start=start, period_end=end, posting_date=posting,
                  approval_status="Pending", remarks=remarks, lines=[{"asset": n} for n in names])
    run.insert(ignore_permissions=True)
    return run.name


def _create_batch(book, start, end, posting, names, remarks, made, failed):
    try:
        made.append(_insert(book, start, end, posting, names, remarks))
    except Exception as e:                                                  # isolate the faulty asset(s); the rest still get a run
        if len(names) == 1:
            failed.append({"asset": names[0], "reason": str(e)})
            return
        mid = len(names) // 2
        _create_batch(book, start, end, posting, names[:mid], remarks, made, failed)
        _create_batch(book, start, end, posting, names[mid:], remarks, made, failed)


def create_runs(depreciation_book=None, period_start=None, period_end=None, posting_date=None, filters=None, batch_size=DEFAULT_BATCH, remarks=None):
    """Create draft runs for every due asset matching the filters, `batch_size` assets per run."""
    batch_size = max(1, min(int(batch_size or DEFAULT_BATCH), 1000))
    found = eligible(depreciation_book, period_start, period_end, filters, preview=0)
    book = _book(found["depreciation_book"])
    names, made, failed = found["assets"], [], []
    posting = posting_date or period_end
    for i in range(0, len(names), batch_size):
        _create_batch(book, period_start, period_end, posting, names[i:i + batch_size], remarks or f"Created in batches for {period_start} to {period_end}", made, failed)
    return {"runs": made, "assets": len(names) - len(failed), "failed": failed, "skipped": found["skipped"]}


def _month_end(d):
    return date(d.year, d.month, calendar.monthrange(d.year, d.month)[1])


def run_scheduled_depreciation(today=None):
    """Daily: draft a run for every completed month, for each book that has automatic depreciation switched on."""
    today = today or date.today()
    last_full = date(today.year, today.month, 1) - timedelta(days=1)
    made = 0
    for b in get_list("Fixed Asset Depreciation Book", filters={"auto_depreciation": 1, "disabled": 0}, fields=["name", "auto_depreciation_batch_size"], limit=100, ignore_permissions=True):
        try:
            book = _book(b["name"])
            assets, balances = _candidates(book, {})
            starts = set()
            for a in assets:
                src = a if balances is None else balances.get(a["name"])
                if not src or D(src["carrying_amount"]) <= D(src["residual_value"]):
                    continue
                last = src.get("last_depreciation_date")
                if last:
                    s = DAY(last) + timedelta(days=1)
                else:
                    o = DAY(src.get("depreciation_start_date") or a.get("depreciation_start_date") or a["acquisition_date"]); s = date(o.year, o.month, 1)
                if s <= last_full:
                    starts.add(s)
            for s in sorted(starts):                                           # one group per required start date; a catch-up covers the whole gap
                res = create_runs(book.name, s.isoformat(), last_full.isoformat(), last_full.isoformat(), {}, b.get("auto_depreciation_batch_size") or DEFAULT_BATCH, "Automatic scheduled depreciation (draft - review and submit)")
                made += len(res["runs"])
                for f in res["failed"]:
                    log.warning("Scheduled depreciation skipped %s: %s", f["asset"], f["reason"])
        except Exception:
            log.exception("Scheduled depreciation failed for book %s", b["name"])
    return made
