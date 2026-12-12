"""Document naming: hash | prompt | field:<f> | series:<PREFIX>.####"""
import re
import secrets
from datetime import date, datetime

from sqlalchemy import insert, select, update
from sqlalchemy.exc import IntegrityError

from . import db
from .db.system import series
from .exceptions import MandatoryError, ValidationError
from .meta.spec import SERIES_RE


def next_in_series(prefix: str) -> int:
    """Concurrency-safe counter.

    The UPDATE takes a row lock held until commit, so two transactions can never
    receive the same number. A rolled-back insert also rolls back its increment,
    so numbers are gap-free (important for invoices and other controlled sequences).
    """
    conn = db.conn()
    for _ in range(2):
        res = conn.execute(update(series).where(series.c.name == prefix).values(current=series.c.current + 1))
        if res.rowcount:
            break
        try:
            with conn.begin_nested():
                conn.execute(insert(series).values(name=prefix, current=0))
        except IntegrityError:
            pass  # someone else created it first; loop and update
    return conn.execute(select(series.c.current).where(series.c.name == prefix)).scalar_one()


RULES_KEY = "naming.rules"
STANDALONE_RULE_KEY = "naming.standalone_rule."
OVERRIDE_PATTERN = re.compile(r"^(?P<prefix>[A-Za-z0-9_/\-]*(?:\.(?:YYYY|YY|MM|DD)\.[A-Za-z0-9_/\-]*)*)\.(?P<hashes>#{3,12})$")
_DATE_TOKEN = re.compile(r"\.(YYYY|YY|MM|DD)\.")
_DATE_FIELDS = ("posting_date", "transaction_date", "invoice_date", "payment_date", "receipt_date", "voucher_date", "order_date", "date")
def clear_rules_cache() -> None:
    """Compatibility hook: rules are now read in the active company transaction."""


def rules() -> dict:
    """Read the active company's naming rules; never share a process-wide cache across companies."""
    from .settings import get_setting
    raw = get_setting(RULES_KEY, {}) or {}
    return raw if isinstance(raw, dict) else {}


def standalone_rule_allowed(meta) -> bool:
    from .meta.registry import registry
    return not registry.exists("Naming Series Rule") and not meta.istable and not (meta.autoname or "").startswith("field:") and meta.autoname != "prompt"


def standalone_rule(meta):
    from .settings import get_setting
    return get_setting(STANDALONE_RULE_KEY + meta.name)


def effective_override(meta):
    if meta.istable:
        return None
    if standalone_rule_allowed(meta):
        local = standalone_rule(meta)
        if local is not None:
            # Empty string explicitly restores the definition (even if legacy settings exist).
            return local or None
    return rules().get(meta.name)


def set_standalone_rule(meta, pattern):
    """Use the existing counter. No source edits, counter resets or ERP rule changes."""
    from .settings import set_setting
    if not standalone_rule_allowed(meta):
        raise ValidationError("This DocType does not support standalone naming overrides. Use the ERP Naming Series Rule where installed.")
    if pattern is not None and (not isinstance(pattern, str) or not OVERRIDE_PATTERN.fullmatch(pattern) or len(pattern) > 120):
        raise ValidationError("Use a prefix, optional date tokens and 3–12 hashes, e.g. PAY-.YYYY.-.#####")
    set_setting(STANDALONE_RULE_KEY + meta.name, pattern or "")


def resolve_prefix(prefix: str, when: date) -> str:
    """'INV-.YYYY.-' -> 'INV-2026-'. The counter is keyed by the RESOLVED prefix, so a year token restarts numbering each year."""
    fmt = {"YYYY": f"{when:%Y}", "YY": f"{when:%y}", "MM": f"{when:%m}", "DD": f"{when:%d}"}
    return _DATE_TOKEN.sub(lambda m: fmt[m.group(1)], prefix)


def _doc_date(doc) -> date:
    for name in _DATE_FIELDS:
        v = doc.get(name) if hasattr(doc, "get") else getattr(doc, name, None)
        if isinstance(v, datetime):
            return v.date()
        if isinstance(v, date):
            return v
        if isinstance(v, str) and len(v) >= 10:
            try:
                return date.fromisoformat(v[:10])
            except ValueError:
                pass
    return date.today()


def make_name(meta, doc) -> str:
    spec = meta.autoname
    override = effective_override(meta)
    if override:
        spec = f"series:{override}"
    if meta.istable or spec in (None, "hash"):
        return secrets.token_hex(5)
    if spec == "prompt":
        if not doc.name:
            raise MandatoryError(f"{meta.name}: a name is required")
        return str(doc.name).strip()
    if spec.startswith("field:"):
        value = doc.get(spec[6:])
        if value in (None, ""):
            raise MandatoryError(f"{meta.name}: {spec[6:]} is required")
        return str(value).strip()
    m = SERIES_RE.match(spec)
    if not m:
        raise ValidationError(f"Bad autoname {spec!r}")
    prefix, width = resolve_prefix(m.group("prefix"), _doc_date(doc)), len(m.group("hashes"))
    # Restored/imported documents may be ahead of the persisted counter.
    # Keep the counter lock and skip occupied names without changing existing records.
    while True:
        candidate = f"{prefix}{next_in_series(prefix):0{width}d}"
        if not db.exists(meta.name, candidate):
            return candidate


def preview_name(meta, when: date | None = None) -> dict:
    """Read-only estimate using the same resolved prefix and collision checks as make_name.

    Not a reservation: another transaction may consume the number before insertion.
    """
    when = when or date.today()
    override = effective_override(meta)
    spec = f"series:{override}" if override else (meta.autoname or "hash")
    out = {"doctype": meta.name, "definition_rule": meta.autoname or "hash", "effective_rule": spec,
           "override": override, "date": when.isoformat(), "example": None, "current_counter": None}
    m = SERIES_RE.match(spec) if not meta.istable else None
    if not m:
        return out
    prefix = resolve_prefix(m.group("prefix"), when)
    width = len(m.group("hashes"))
    with db.transaction() as conn:
        current = conn.execute(select(series.c.current).where(series.c.name == prefix)).scalar() or 0
        n = current + 1
        # Bound the preview work. Actual allocation retains its normal collision loop.
        for _ in range(1000):
            candidate = f"{prefix}{n:0{width}d}"
            if not db.exists(meta.name, candidate):
                out["example"] = candidate
                break
            n += 1
    out.update(current_counter=current, prefix=prefix)
    return out
