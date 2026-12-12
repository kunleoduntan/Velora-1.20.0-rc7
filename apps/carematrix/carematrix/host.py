"""The one place CareMatrix meets the Velora framework.

CareMatrix's clinical and billing rules are written against a small document-API vocabulary (get_all, get_doc, get_value, has_permission, throw, whitelist,
session, utils ...). `host` answers that vocabulary with Velora's own functions, so nothing is re-implemented here: every call lands in the framework's
permission, audit, naming and persistence code. Settings are ordinary documents with one fixed name (see `settings`).

Two things differ from the framework the rules were first written for, and both are handled here, not in the rules:
  * a SUBMITTED document is immutable in Velora. `db.set_value` is the one deliberate door for the status/outcome fields a signed record keeps
    changing (a lab request moving from Sent to Reported, a bed becoming free): it updates the row directly, never runs validate, and writes no activity.
  * who may do what is configuration, not code: `can(capability)` reads the role policy stored in CareMatrix Settings (see policy.py).
"""
from __future__ import annotations

import inspect
import html
import json
import logging
import re
import secrets
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from types import SimpleNamespace
from contextvars import ContextVar

import velora
from sqlalchemy import update as sa_update
from velora import db as vdb
from velora import get_count as _get_count, get_doc as _get_doc, get_list as _get_list, new_doc as _new_doc
from velora.db.tables import get_table
from velora.exceptions import DoesNotExistError, PermissionDenied, ValidationError
from velora.meta.registry import registry
from velora.permissions import check_document_permission, check_row_policy, get_session, has_document_permission, has_permission as _has_permission

log = logging.getLogger("carematrix")
SETTINGS = "CareMatrix Settings"
_PAGE = 1000


# ---- a dict that answers attribute access (rows read like documents) -------------------------------------------------------------------------
class _dict(dict):
    def __getattr__(self, k):
        try:
            return self[k]
        except KeyError:
            return None
    def __setattr__(self, k, v):
        self[k] = v
    def __delattr__(self, k):
        self.pop(k, None)
    def copy(self):
        return _dict(self)


def _wrap(rows):
    return [_dict(r) for r in rows]


# ---- numbers, dates, text ---------------------------------------------------------------------------------------------------------------------
def flt(v, precision: int | None = None) -> float:
    if v in (None, ""):
        out = 0.0
    else:
        try:
            out = float(str(v).replace(",", "")) if isinstance(v, str) else float(v)
        except (TypeError, ValueError):
            out = 0.0
    return round(out, precision) if precision is not None else out


def cint(v, default: int = 0) -> int:
    try:
        if isinstance(v, str):
            low = v.strip().lower()
            if low in ("true", "yes"):
                return 1
            if low in ("false", "no", ""):
                return 0
        return int(float(v))
    except (TypeError, ValueError):
        return default


def cstr(v) -> str:
    return "" if v is None else str(v)


def getdate(v=None) -> date | None:
    if v in (None, ""):
        return None
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    return datetime.fromisoformat(str(v).strip().replace("Z", "")[:26]).date() if len(str(v)) > 10 else date.fromisoformat(str(v).strip())


def get_datetime(v=None) -> datetime | None:
    if v in (None, ""):
        return None
    if isinstance(v, datetime):
        return v
    if isinstance(v, date):
        return datetime.combine(v, time())
    s = str(v).strip().replace("T", " ").replace("Z", "")
    for fmt in ("%Y-%m-%d %H:%M:%S.%f", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            return datetime.strptime(s, fmt)
        except ValueError:
            continue
    raise ValidationError(f"{v!r} is not a date and time")


def now_datetime() -> datetime:
    return datetime.now().replace(microsecond=0)


def today() -> str:
    return date.today().isoformat()


nowdate = today


def nowtime() -> str:
    return datetime.now().strftime("%H:%M:%S")


def now() -> str:
    return now_datetime().strftime("%Y-%m-%d %H:%M:%S")


def add_days(d, n) -> date:
    return getdate(d) + timedelta(days=cint(n))


def add_months(d, n) -> date:
    d = getdate(d); m = d.month - 1 + cint(n); y = d.year + m // 12; m = m % 12 + 1
    last = [31, 29 if (y % 4 == 0 and (y % 100 != 0 or y % 400 == 0)) else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31][m - 1]
    return date(y, m, min(d.day, last))


def add_to_date(d, years=0, months=0, weeks=0, days=0, hours=0, minutes=0, seconds=0, as_datetime=False):
    base = get_datetime(d) if d else now_datetime()
    if years or months:
        shifted = add_months(base.date(), cint(years) * 12 + cint(months))
        base = datetime.combine(shifted, base.time())
    base = base + timedelta(weeks=weeks, days=days, hours=hours, minutes=minutes, seconds=seconds)
    return base if (as_datetime or isinstance(d, datetime) or hours or minutes or seconds) else base.date()


def date_diff(a, b) -> int:
    return (getdate(a) - getdate(b)).days


def time_diff_in_seconds(a, b) -> float:
    return (get_datetime(a) - get_datetime(b)).total_seconds()


def time_diff_in_hours(a, b) -> float:
    return time_diff_in_seconds(a, b) / 3600


def get_first_day(d=None, d_months: int = 0, m: int = 0) -> date:
    dt = add_months(getdate(d), d_months + m)
    return dt.replace(day=1)


def get_last_day(d=None) -> date:
    dt = getdate(d)
    nxt = dt.replace(day=28) + timedelta(days=4)
    return nxt - timedelta(days=nxt.day)


def to_timedelta(v) -> timedelta:
    """A time of day, a 'HH:MM[:SS]' string, a number of seconds or a timedelta -> timedelta."""
    if isinstance(v, timedelta):
        return v
    if isinstance(v, time):
        return timedelta(hours=v.hour, minutes=v.minute, seconds=v.second)
    if v in (None, ""):
        return timedelta(0)
    if isinstance(v, (int, float)):
        return timedelta(seconds=v)
    parts = [int(float(p)) for p in str(v).split(":")] + [0, 0]
    return timedelta(hours=parts[0], minutes=parts[1], seconds=parts[2])


# ---- reporting helpers (what a GROUP BY did in SQL, done on the rows the permission-aware query returns) ----------------------------------------------
def date_range(start=None, end=None):
    """A filter value for a date field: both ends, one end, or nothing."""
    if start and end:
        return ["between", [start, end]]
    if start:
        return [">=", start]
    if end:
        return ["<=", end]
    return None


def month_of(v) -> str | None:
    return str(v)[:7] if v else None


def avg(rows, field) -> float:
    vals = [flt(r.get(field)) for r in rows if r.get(field) not in (None, "")]
    return sum(vals) / len(vals) if vals else 0.0


def group_rows(rows, key, key_name: str | None = None, **aggs) -> list:
    """GROUP BY: `key` is a field name or a function of the row; each keyword is an aggregate (a function of the group's rows). Order of first appearance."""
    groups: dict = {}
    for r in rows:
        groups.setdefault(key(r) if callable(key) else r.get(key), []).append(r)
    name = key_name or (key if isinstance(key, str) else "key")
    out = []
    for k, g in groups.items():
        d = _dict({name: k})
        for a, fn in aggs.items():
            d[a] = fn(g)
        out.append(d)
    return out


def strip_html(v) -> str:
    return re.sub(r"<[^>]*>", "", html.unescape(cstr(v))).strip()


def escape_html(v) -> str:
    return html.escape(cstr(v), quote=True)


def validate_email_address(v, throw: bool = False) -> str:
    v = cstr(v).strip()
    ok = bool(re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", v))
    if not ok and throw:
        raise ValidationError(f"{v} is not a valid email address")
    return v if ok else ""


def format_datetime(v, fmt: str | None = None) -> str:
    d = get_datetime(v)
    return d.strftime(fmt or "%d %b %Y %H:%M") if d else ""


def _(message, *_a, **_k):
    return message


def money(v, places: int = 2) -> float:
    """Round half-up to the currency's smallest unit (the bill must add up to the kobo)."""
    q = Decimal(1).scaleb(-places)
    return float(Decimal(str(v or 0)).quantize(q, rounding="ROUND_HALF_UP"))


# ---- the calling surface ----------------------------------------------------------------------------------------------------------------------
class _Session:
    @property
    def user(self) -> str:
        return get_session().user

    @property
    def roles(self) -> set:
        return set(get_session().roles or ())


class _Flags(SimpleNamespace):
    def __getattr__(self, k):
        if k == "workflow_fields":
            return set()
        return None


def _filters(filters):
    """Frappe-style filters -> Velora [[field, op, value], ...]. Accepts {f: v}, {f: [op, v]}, [[f, op, v]] and [[doctype, f, op, v]]."""
    if not filters:
        return []
    if isinstance(filters, str):
        return [["name", "=", filters]]
    out = []
    if isinstance(filters, dict):
        for k, v in filters.items():
            if isinstance(v, (list, tuple)) and len(v) == 2 and isinstance(v[0], str) and v[0].lower().strip() in ("=", "!=", ">", "<", ">=", "<=", "in", "not in", "like", "not like", "between", "is"):
                out.append([k, v[0].lower().strip(), v[1]])
            elif isinstance(v, (list, tuple)):
                out.append([k, "in", list(v)])
            elif v is None:
                out.append([k, "is", "not set"])
            else:
                out.append([k, "=", v])
        return out
    for f in filters:
        f = list(f)
        if len(f) == 4:
            f = f[1:]
        if len(f) == 2:
            f = [f[0], "=", f[1]]
        if len(f) == 3 and f[2] is None and f[1] in ("=", "is"):
            f = [f[0], "is", "not set"]
        out.append([f[0], str(f[1]).lower(), f[2]])
    return out


def _fieldlist(doctype, fields):
    if fields in (None, ""):
        return None
    if isinstance(fields, str):
        fields = [fields]
    cols = set(registry.get(doctype).column_names())
    out = []
    for f in fields:
        f = str(f).strip()
        if f == "*":
            return sorted(cols)
        if re.search(r"[()]", f):
            raise ValidationError(f"{doctype}: aggregate field {f!r} must use host.db.aggregate, not a field list")
        f = re.split(r"\s+as\s+", f, flags=re.I)[0].strip().split(".")[-1].strip("`")
        out.append(f)
    return out


def _query(doctype, filters=None, fields=None, order_by=None, limit=None, start=0, pluck=None, distinct=False, ignore_permissions=False, or_filters=None):
    if or_filters:
        merged = []
        for alt in _filters(or_filters):
            merged += get_all_rows(doctype, [*(_filters(filters)), alt], fields, order_by, limit, start, ignore_permissions)
        seen, uniq = set(), []
        for r in merged:
            if r.get("name") not in seen:
                seen.add(r.get("name")); uniq.append(r)
        rows = uniq
    else:
        rows = get_all_rows(doctype, _filters(filters), fields, order_by, limit, start, ignore_permissions)
    if distinct:
        seen, uniq = set(), []
        for r in rows:
            key = json.dumps(r, default=str, sort_keys=True)
            if key not in seen:
                seen.add(key); uniq.append(r)
        rows = uniq
    if pluck:
        return [r.get(pluck) for r in rows]
    return _wrap(rows)


def get_all_rows(doctype, filters, fields, order_by, limit, start, ignore_permissions):
    fl = _fieldlist(doctype, fields)
    want = None if limit in (None, 0) else int(limit)
    rows, offset = [], int(start or 0)
    while True:
        page = _get_list(doctype, filters, fl, order_by, limit=_PAGE if want is None else min(_PAGE, want - len(rows)), offset=offset, ignore_permissions=ignore_permissions)
        rows += page
        offset += len(page)
        if len(page) < _PAGE or (want is not None and len(rows) >= want):
            return rows[:want] if want is not None else rows


def _as_lists(rows, fields):
    """as_list=True: each row as a plain list in the order of `fields` (Frappe's behaviour). Without this a caller that unpacks a row got the field NAMES."""
    keys = [str(f).split(" as ")[-1].strip() for f in (fields or ["name"])]
    return [[r.get(k) for k in keys] for r in rows]


def _grouped(doctype, filters, fields, group_by, order_by, ignore_permissions, or_filters):
    """Frappe-style report rows: plain fields plus {"COUNT": "*", "as": "n"} / SUM / AVG / MIN / MAX, grouped by `group_by`. Done in Python over the rows the caller may see."""
    plain = [f for f in fields if not isinstance(f, dict)]
    aggs = [f for f in fields if isinstance(f, dict)]
    keys = [g.strip().split(".")[-1].strip("`") for g in (group_by or "").split(",") if g.strip()]
    need = list(dict.fromkeys([str(f).split(" as ")[0].strip() for f in plain] + keys + [next(v for k, v in a.items() if k != "as") for a in aggs if next(v for k, v in a.items() if k != "as") != "*"]))
    rows = _query(doctype, filters, need or ["name"], None, None, 0, None, False, ignore_permissions, or_filters)
    groups = {}
    for r in rows:
        groups.setdefault(tuple(r.get(k) for k in keys), []).append(r)
    if not keys:
        groups = {(): rows}
    out = []
    for _key, members in groups.items():
        row = {}
        for f in plain:
            col, _s, alias = str(f).partition(" as ")
            row[(alias or col).strip()] = members[0].get(col.strip()) if members else None
        for a in aggs:
            fn = next(k for k in a if k != "as").upper()
            col = a[next(k for k in a if k != "as")]
            vals = [flt(m.get(col)) for m in members if m.get(col) not in (None, "")] if col != "*" else members
            row[a.get("as") or f"{fn.lower()}_{col}"] = (len(members) if fn == "COUNT" and col == "*" else len(vals) if fn == "COUNT" else sum(vals) if fn == "SUM"
                                                        else (sum(vals) / len(vals) if vals else 0) if fn == "AVG" else (min(vals) if vals else 0) if fn == "MIN" else (max(vals) if vals else 0))
        out.append(row)
    if order_by:
        for part in reversed([o.strip() for o in str(order_by).split(",") if o.strip()]):
            col, _s, direction = part.partition(" ")
            out.sort(key=lambda r: (r.get(col) is None, r.get(col)), reverse=direction.strip().lower() == "desc")
    return _wrap(out)


def get_all(doctype, filters=None, fields=None, order_by=None, limit_page_length=None, limit=None, limit_start=0, pluck=None, distinct=False, or_filters=None, as_list=False, group_by=None, **_k):
    """Internal read: permissions are not applied (the caller has already decided who may see what)."""
    if group_by or any(isinstance(f, dict) for f in (fields or [])):
        return _grouped(doctype, filters, fields, group_by, order_by, True, or_filters)
    rows = _query(doctype, filters, fields or ([pluck] if pluck else ["name"]), order_by, limit if limit is not None else limit_page_length, limit_start, pluck, distinct, True, or_filters)
    return _as_lists(rows, fields) if as_list and not pluck else rows


def get_list(doctype, filters=None, fields=None, order_by=None, limit_page_length=20, limit=None, limit_start=0, pluck=None, distinct=False, or_filters=None, ignore_permissions=False, as_list=False, group_by=None, **_k):
    """User read: row and field permissions apply."""
    if group_by or any(isinstance(f, dict) for f in (fields or [])):
        return _grouped(doctype, filters, fields, group_by, order_by, ignore_permissions, or_filters)
    rows = _query(doctype, filters, fields or ([pluck] if pluck else ["name"]), order_by, limit if limit is not None else limit_page_length, limit_start, pluck, distinct, ignore_permissions, or_filters)
    return _as_lists(rows, fields) if as_list and not pluck else rows


def get_doc(doctype, name=None, **values):
    if isinstance(doctype, dict):
        values = {**doctype}
        dt = values.pop("doctype")
        return _new_doc(dt, **values)
    if values and name is None:
        return _new_doc(doctype, **values)
    return _get_doc(doctype, name, ignore_permissions=True)


def get_cached_doc(doctype, name=None):
    return get_doc(doctype, name)


def new_doc(doctype, **values):
    return _new_doc(doctype, **values)


def delete_doc(doctype, name, force=False, ignore_permissions=False, **_k):
    doc = _get_doc(doctype, name, ignore_permissions=True)
    doc.delete(ignore_permissions=True if (force or ignore_permissions) else False)


def has_permission(doctype, ptype="read", doc=None, user=None, throw: bool = False) -> bool:
    meta = registry.get(doctype)
    if doc is not None:
        try:
            record = _get_doc(doctype, doc, ignore_permissions=True) if isinstance(doc,str) else doc
            ok = bool(_has_permission(meta, ptype) or has_document_permission(meta, ptype, record.name))
            if ok:
                check_row_policy(doctype, ptype, {k:getattr(record,k,None) for k in meta.column_names()})
        except Exception:
            ok = False
    else:
        ok = bool(_has_permission(meta, ptype))
    if not ok and throw:
        raise PermissionDenied(f"You do not have {ptype} permission on {doctype}")
    return ok


def get_roles(user: str | None = None) -> list[str]:
    s = get_session()
    if user in (None, s.user):
        return sorted(s.roles or ())
    c = velora.current_company()
    d = getattr(c, "directory", None) if c else None
    if d is None:
        return []
    out = set()
    for role in _all_role_names():
        try:
            if user in d.users_with_role(role):
                out.add(role)
        except Exception:  # noqa: BLE001
            continue
    return sorted(out)


def _all_role_names() -> list[str]:
    from velora.controlplane.role_admin import RoleAdministration
    try:
        return [r["name"] for r in RoleAdministration(vdb.get_engine()).list_roles(get_session())]
    except Exception:  # noqa: BLE001
        return sorted(get_session().roles or ())


def only_for(roles, message: bool = False):
    roles = {roles} if isinstance(roles, str) else set(roles)
    if not (roles & set(get_session().roles or ())) and get_session().user != "Administrator":
        raise PermissionDenied("This needs one of: " + ", ".join(sorted(roles)))


def label(doctype, fieldname):
    """The label a user sees for a field (falls back to the field name): what error messages call it."""
    f = registry.get(doctype).get_field(fieldname)
    return (f.label if f and f.label else fieldname.replace("_", " ").title())


def throw(message, exc=None, title=None, **_k):
    raise (exc or ValidationError)(str(message))


def msgprint(message, title=None, indicator=None, alert=False, raise_exception=False, **_k):
    if raise_exception:
        throw(message, raise_exception if isinstance(raise_exception, type) else None)
    try:
        velora.warn(str(message))
    except Exception:  # noqa: BLE001 - a courtesy message must never stop the work
        log.info("msgprint: %s", message)


def log_error(message=None, title=None, **_k):
    log.error("%s: %s", title or "CareMatrix", message)


def parse_json(v):
    return json.loads(v) if isinstance(v, str) else v


def as_json(v, **_k) -> str:
    return json.dumps(v, default=str, indent=1)


def generate_hash(txt=None, length: int = 10) -> str:
    return secrets.token_hex(max(1, length // 2))[:length]


def get_fullname(user=None) -> str:
    return str(user or get_session().user)


def get_installed_apps() -> list[str]:
    from velora import site as site_mod
    return list(site_mod.current().installed_apps())


def make_autoname(series: str) -> str:
    """'PRAC-.YYYY.-.####' -> 'PRAC-2026-0001': literal parts and date parts, then the next number in that series (held by the framework, race-free)."""
    from velora.naming import next_in_series
    parts, width, d = [], 5, date.today()
    for tok in series.split("."):
        if re.fullmatch(r"#+", tok):
            width = len(tok)
        elif tok == "YYYY":
            parts.append(f"{d.year:04d}")
        elif tok == "YY":
            parts.append(f"{d.year % 100:02d}")
        elif tok == "MM":
            parts.append(f"{d.month:02d}")
        elif tok == "DD":
            parts.append(f"{d.day:02d}")
        else:
            parts.append(tok)
    prefix = "".join(parts)
    try:
        n = next_in_series(prefix)
    except RuntimeError:                       # called outside a document save: take a short transaction of its own
        with vdb.transaction():
            n = next_in_series(prefix)
    return f"{prefix}{n:0{width}d}"


# ---- the database facade ------------------------------------------------------------------------------------------------------------------------
class _Db:
    """Small, explicit database vocabulary. There is no free-form SQL: a rule that needs one writes it with the framework's query helpers."""

    @staticmethod
    def _one(doctype, filters, fields, order_by=None):
        rows = get_all_rows(doctype, _filters(filters), fields, order_by, 1, 0, True)
        return rows[0] if rows else None

    def get_value(self, doctype, filters=None, fieldname="name", as_dict: bool = False, order_by=None, **_k):
        names = [fieldname] if isinstance(fieldname, str) else list(fieldname)
        if filters in (None, ""):
            return None
        if _k.get("for_update"):
            if not isinstance(filters, str):
                raise ValidationError("Row locking requires a document name")
            from sqlalchemy import select
            t = get_table(doctype)
            with vdb.transaction() as conn:
                row = conn.execute(select(*(t.c[n] for n in names)).where(t.c.name == filters).with_for_update()).mappings().first()
        else:
            row = self._one(doctype, filters, names, order_by)
        if row is None:
            return None if (isinstance(fieldname, str) and not as_dict) else (_dict() if as_dict else None)
        if as_dict:
            return _dict(row)
        return row[names[0]] if isinstance(fieldname, str) else tuple(row[n] for n in names)

    def get_single_value(self, doctype, fieldname):
        return settings_value(fieldname, doctype=doctype)

    def exists(self, doctype, filters=None) -> str | None:
        if filters in (None, ""):
            return None
        row = self._one(doctype, filters, ["name"])
        return row["name"] if row else None

    def count(self, doctype, filters=None) -> int:
        return _get_count(doctype, _filters(filters), ignore_permissions=True)

    def get_all(self, *a, **k):
        return get_all(*a, **k)

    def aggregate(self, doctype, filters, field, fn: str = "sum"):
        """sum / min / max / avg of one column over every matching row."""
        from sqlalchemy import func, select
        meta = registry.get(doctype)
        t = get_table(doctype)
        if field not in set(meta.column_names()):
            raise ValidationError(f"{doctype}: unknown field {field!r}")
        from velora.document.document import _conditions
        col = {"sum": func.sum, "min": func.min, "max": func.max, "avg": func.avg, "count": func.count}[fn](t.c[field])
        stmt = select(col).select_from(t)
        for cond in _conditions(doctype, t, set(meta.column_names()), _filters(filters), meta, ignore_field_permissions=True):
            stmt = stmt.where(cond)
        with vdb.transaction() as conn:
            v = conn.execute(stmt).scalar()
        return float(v) if v is not None else 0.0

    def set_value(self, doctype, name, fieldname, value=None, update_modified: bool = True):
        """Update columns of one row directly (no validate, no events, allowed on submitted documents). This is the deliberate door for the
        status and outcome fields a signed record keeps changing."""
        values = dict(fieldname) if isinstance(fieldname, dict) else {fieldname: value}
        meta = registry.get(doctype)
        cols = set(meta.column_names())
        bad = [k for k in values if k not in cols]
        if bad:
            raise ValidationError(f"{doctype}: unknown field(s) {bad}")
        t = get_table(doctype)
        if isinstance(name, dict) or isinstance(name, list):
            row = self._one(doctype, name, ["name"])
            name = row["name"] if row else None
        if name is None:
            return
        meta_f = {f.fieldname: f for f in meta.fields}
        clean = {}
        for k, v in values.items():
            f = meta_f.get(k)
            if f is not None:
                if f.fieldtype == "Date" and v not in (None, ""):
                    v = getdate(v)
                elif f.fieldtype == "Datetime" and v not in (None, ""):
                    v = get_datetime(v)
                elif f.fieldtype in ("Int", "Check") and v not in (None, ""):
                    v = cint(v)
                elif f.fieldtype in ("Float",) and v not in (None, ""):
                    v = flt(v)
                elif f.fieldtype == "Currency" and v not in (None, ""):
                    v = Decimal(str(v))
            clean[k] = v
        if update_modified and "modified" in cols:
            from velora.document.document import now as _now
            clean["modified"] = _now()
        from velora.workflows import managed_state_fields
        from velora.activity import record_event
        with vdb.transaction() as conn:
            for field in set(values) & managed_state_fields(doctype):
                if str(values[field] or '') != str(self.get_value(doctype,name,field) or ''):
                    raise ValidationError('Use the configured workflow to change '+field)
            result=conn.execute(sa_update(t).where(t.c.name == name).values(**clean))
            if result.rowcount:
                record_event('updated',f'{doctype} {name} updated',doctype=doctype,document_name=name,changed_fields=list(values),summary='CareMatrix service status update')

    def table_exists(self, doctype) -> bool:
        return registry.exists(doctype)

    @staticmethod
    def commit():
        """The framework commits at the end of each request; nothing to do."""

    @staticmethod
    def escape(v) -> str:
        return str(v)

    def sql(self, *_a, **_k):
        raise NotImplementedError("CareMatrix does not run free-form SQL: use host.get_all / host.db.aggregate")


db = _Db()
session = _Session()
class _ContextFlags:
    _state = ContextVar("carematrix_request_flags", default=None)
    def __getattr__(self, name): return (self._state.get() or {}).get(name)
    def __setattr__(self, name, value): self._state.set({**(self._state.get() or {}),name:value})

flags = _ContextFlags()
PermissionError = PermissionDenied  # noqa: A001 - same name the rules use
ValidationError = ValidationError
DoesNotExist = DoesNotExistError


class _Conf:
    @staticmethod
    def get(key, default=None):
        from velora import config
        try:
            return getattr(config.get_config(), key, default)
        except Exception:  # noqa: BLE001
            return default


conf = _Conf()


# ---- settings -----------------------------------------------------------------------------------------------------------------------------------
def settings_doc():
    """The CareMatrix Settings document (one fixed name, created at install)."""
    try:
        return _get_doc(SETTINGS, SETTINGS, ignore_permissions=True)
    except DoesNotExistError:
        doc = _new_doc(SETTINGS, settings_name=SETTINGS)
        doc.insert(ignore_permissions=True)
        return doc


def settings_value(fieldname, default=None, doctype=SETTINGS):
    row = db._one(doctype, SETTINGS, [fieldname]) if registry.exists(doctype) else None
    v = row.get(fieldname) if row else None
    return default if v in (None, "") else v


# ---- messages and events --------------------------------------------------------------------------------------------------------------------------
def sendmail(recipients=None, subject="", message="", reference_doctype=None, reference_name=None, **_k):
    """Queue a notification for each recipient through Velora Notify (Notification Log); delivery channels, retries and templates are Notify's."""
    if isinstance(recipients, str):
        recipients = [recipients]
    sent = 0
    for r in recipients or []:
        if not r:
            continue
        try:
            _new_doc("Notification Log", user=str(r), subject=str(subject)[:140], message=strip_html(message)[:4000],
                     ref_doctype=reference_doctype, ref_name=reference_name, priority="Normal").insert(ignore_permissions=True)
            sent += 1
        except Exception as e:  # noqa: BLE001 - a message must never stop clinical work
            log.warning("could not queue notification for %s: %s", r, e)
    return sent


# ---- people and tasks -----------------------------------------------------------------------------------------------------------------------------
def users_with_role(*roles) -> list[str]:
    """Users (e-mail) holding any of the given roles in the current company. A role nobody holds yields no one; callers choose a fallback."""
    flat: list[str] = []
    for r in roles:
        flat.extend([r] if isinstance(r, str) else list(r))
    c = velora.current_company()
    d = getattr(c, "directory", None) if c else None
    out: list[str] = []
    if d is None:
        return out
    for role in flat:
        try:
            for u in d.users_with_role(role):
                if u not in out:
                    out.append(u)
        except Exception:  # noqa: BLE001
            continue
    return out


def user_email(user) -> str | None:
    """Users are identified by e-mail in Velora, so this is the user itself when it looks like an address."""
    return user if user and "@" in str(user) else None


_PRIORITY = {"Low": "Low", "Medium": "Normal", "Normal": "Normal", "High": "High", "Urgent": "Urgent"}
TASK_RULE = "carematrix.task"


def _task_key(user, doctype, name, text) -> str:
    import hashlib
    return f"task:{doctype}:{name}:{user}:" + hashlib.sha1((text or "").encode()).hexdigest()[:12]


def assign_task(users, doctype, name, text, priority="Medium", subject=None) -> int:
    """Put an open task on each user's desk (a high-priority Notification Log row). The same text for the same record and user is never raised twice
    while the first is still open. Returns how many new tasks were raised."""
    if isinstance(users, str):
        users = [users]
    n = 0
    for u in users or []:
        if not u:
            continue
        key = _task_key(u, doctype, name, text)
        if _get_count("Notification Log", [["delivery_key", "=", key], ["read", "=", 0]]):
            continue
        try:
            _new_doc("Notification Log", user=str(u), subject=str(subject or strip_html(text))[:140], message=strip_html(text)[:4000],
                     ref_doctype=doctype, ref_name=name, priority=_PRIORITY.get(priority, "Normal"), rule=TASK_RULE,
                     delivery_key=key, read=0).insert(ignore_permissions=True)
            n += 1
        except Exception as e:  # noqa: BLE001 - a task must never stop clinical work
            log.warning("could not raise task for %s: %s", u, e)
    return n


def open_tasks(doctype, name) -> int:
    return _get_count("Notification Log", [["rule", "=", TASK_RULE], ["ref_doctype", "=", doctype], ["ref_name", "=", name], ["read", "=", 0]])


def close_tasks(doctype, name) -> int:
    """Mark every open task on a record done (acknowledgement, resolution)."""
    rows = get_all("Notification Log", filters={"rule": TASK_RULE, "ref_doctype": doctype, "ref_name": name, "read": 0}, pluck="name")
    for r in rows:
        db.set_value("Notification Log", r, {"read": 1, "read_on": now_datetime()})
    return len(rows)


def publish_realtime(event=None, message=None, user=None, **_k):
    try:
        from velora import realtime
        realtime.notify(user, event or "carematrix")
    except Exception:  # noqa: BLE001
        log.debug("realtime event %s not delivered", event)


# ---- whitelisted (callable) functions -----------------------------------------------------------------------------------------------------------
whitelisted: dict[str, object] = {}


def whitelist(allow_guest: bool = False, **_k):
    """Mark a function as callable through POST /api/carematrix/call/<module>.<function>. Each function checks permission itself (a test enforces it)."""
    def mark(fn):
        mod = fn.__module__.rsplit(".", 1)[-1]
        fn.__carematrix_public__ = bool(allow_guest)
        fn.__carematrix_whitelisted__ = True
        params = list(inspect.signature(fn).parameters)
        fn.__carematrix_doc_method__ = bool(params and params[0] == "self")
        whitelisted[f"{mod}.{fn.__name__}"] = fn
        return fn
    return mark


class _Utils:
    pass


utils = _Utils()
for _n in ("flt", "cint", "cstr", "getdate", "get_datetime", "now_datetime", "today", "nowdate", "nowtime", "now", "add_days", "add_months", "add_to_date",
           "date_diff", "time_diff_in_seconds", "time_diff_in_hours", "strip_html", "escape_html", "validate_email_address", "format_datetime", "get_fullname", "money"):
    setattr(utils, _n, globals()[_n])
