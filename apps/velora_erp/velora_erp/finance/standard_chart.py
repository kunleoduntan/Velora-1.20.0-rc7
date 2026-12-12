"""The standard IFRS chart of accounts: install it, compare a company with it, realign it, or reset it.

Every company is its own database, so "the company's chart" is simply the accounts in this site.

* ``seed``     - used on installation. Loads groups, accounts, statement rows and mappings in ONE transaction, but ONLY into an empty chart.
* ``compare``  - read-only: what the company lacks, what differs, what the standard does not know.
* ``realign``  - brings differing accounts back to the standard BY ACCOUNT CODE and adds what is missing. It never deletes, never
                 re-codes, and refuses to change the financial class of an account that already has postings. Preview first.
* ``reset``    - wipes the chart and loads the standard one. Only when NOTHING has been posted and the company name is typed back.

Compare, realign and reset are for the administrator only; the check is made here, on the server, not only in the screen.
A backup of the current chart is attached to Finance Settings before anything is changed.
"""
from __future__ import annotations

import io
import json
import logging
import os
import zipfile
from datetime import datetime, timezone
from pathlib import Path

from velora import db, get_doc, get_list
from velora.exceptions import PermissionDenied, ValidationError
from velora.permissions import get_session

log = logging.getLogger(__name__)

SAMPLES = Path(__file__).resolve().parent.parent / "migration_samples.json"
DOCTYPE_DIR = Path(__file__).resolve().parent / "doctype"

# (doctype, key field, folder) in the order they must exist: a child needs its parent, a mapping needs its group and row.
KINDS = [("Account Group", "group_code", "account_group"), ("Account", "account_code", "account"),
         ("Financial Statement Row", "row_code", "financial_statement_row"), ("Account Statement Mapping", "mapping_code", "account_statement_mapping")]
PARENT = {"Account Group": "parent_group", "Account": "parent_account", "Financial Statement Row": "parent_row"}

# Optional country packs: accounts that only some companies want. Everyone else simply does not receive them.
COUNTRY_PACKS = {"GH": {"label": "Ghana tax accounts", "accounts": {"4140", "4141", "4142", "4143", "4144"}}}

_LABELS: dict = {}


def require_admin():
    s = get_session()
    if s.user != "Administrator" and "System Manager" not in s.roles:
        raise PermissionDenied("Only the administrator (System Manager) can use the standard chart of accounts tools")


def _labels(folder: str) -> dict:
    if folder not in _LABELS:
        meta = json.loads((DOCTYPE_DIR / folder / f"{folder}.json").read_text(encoding="utf-8"))
        _LABELS[folder] = {f["label"].lower(): f["fieldname"] for f in meta["fields"] if f.get("label")}
    return _LABELS[folder]


def country() -> str:
    return os.environ.get("VELORA_COUNTRY", "NG").upper()


def standard(country_code: str | None = None) -> dict:
    """The standard chart as documents keyed by field name: {doctype: [doc, ...]} (parents first)."""
    code = (country_code or country()).upper()
    skip = set()
    for c, pack in COUNTRY_PACKS.items():
        if c != code: skip |= pack["accounts"]
    raw = json.loads(SAMPLES.read_text(encoding="utf-8"))
    out = {}
    for dt, key, folder in KINDS:
        labels = _labels(folder)
        docs = []
        for row in raw[dt]:
            doc = {}
            for label, v in row.items():
                fn = labels.get(label.lower())
                if fn is None: raise ValidationError(f"{dt}: no field is labelled '{label}'")
                if v is None or v == "": continue
                doc[fn] = v
            if dt == "Account" and doc["account_code"] in skip: continue
            docs.append(doc)
        out[dt] = docs
    return out


def _norm(v):
    if v is None: return ""
    if isinstance(v, bool): return int(v)
    if isinstance(v, float) and v == int(v): return int(v)
    return str(v).strip() if not isinstance(v, (int, float)) else v


def _code(v) -> str:
    """How a chart code is compared: case, spacing and surrounding blanks never make two codes different."""
    return " ".join(str(v or "").split()).upper()


def _existing(dt: str, key: str, fields: list[str]) -> dict:
    """The company's records of one kind, keyed by their (normalised) code. Each row also carries its real document ``name``,
    which is NOT always the code: older imports and renames leave names such as 'Property, plant and equipment'."""
    rows = get_list(dt, fields=list({"name", key, *fields}), limit=100000, ignore_permissions=True)
    return {_code(r[key]): r for r in rows}


# Link fields that point at another kind of the chart: {kind: {field: target kind}}. They hold a document NAME, the standard holds a CODE.
LINKS = {"Account Group": {"parent_group": "Account Group"}, "Account": {"account_group": "Account Group", "parent_account": "Account"},
         "Financial Statement Row": {"parent_row": "Financial Statement Row"},
         "Account Statement Mapping": {"account": "Account", "account_group": "Account Group", "statement_row": "Financial Statement Row"}}


def has_accounts() -> bool:
    return bool(get_list("Account", fields=["name"], limit=1, ignore_permissions=True))


def posted_accounts() -> set:
    """Accounts with at least one ledger line."""
    try:
        out = set()
        offset = 0
        while True:
            page = get_list("Account Ledger Record", fields=["account"], limit=5000, offset=offset, ignore_permissions=True)
            if not page: break
            out |= {r["account"] for r in page}
            if len(page) < 5000: break
            offset += 5000
        return out
    except Exception:  # noqa: BLE001 - a missing ledger means nothing was posted
        return set()


def has_postings() -> bool:
    return bool(get_list("Account Ledger Record", fields=["name"], limit=1, ignore_permissions=True))


# ----------------------------------------------------------------------------------------------------------- seeding ---
def _insert_all(docs_by_dt: dict) -> dict:
    from velora import new_doc
    created = {}
    for dt, _key, _f in KINDS:
        n = 0
        for d in docs_by_dt[dt]:
            new_doc(dt, **d).insert(ignore_permissions=True); n += 1
        created[dt] = n
    return created


def seed(country_code: str | None = None, *, template: str | None = None) -> dict:
    """Load the standard chart into an EMPTY chart. Safe to call again: a company that has accounts is left alone."""
    template = (template or os.environ.get("VELORA_CHART", "standard")).lower()
    if template in ("blank", "none", "empty"): return {"skipped": True, "reason": "The Blank template was chosen: no chart was loaded."}
    if has_accounts(): return {"skipped": True, "reason": "This company already has accounts, so nothing was loaded."}
    with db.transaction():
        created = _insert_all(standard(country_code))
    log.info("Standard chart loaded: %s", created)
    _audit("Standard chart of accounts loaded", created)
    return {"skipped": False, "created": created}


# ---------------------------------------------------------------------------------------------------------- comparing ---
def compare(country_code: str | None = None) -> dict:
    require_admin()
    return _compare(country_code)


def _compare(country_code=None) -> dict:
    std = standard(country_code)
    posted = posted_accounts()
    have_all, name_to_code = {}, {}
    for dt, key, _f in KINDS:                                           # first pass: what the company has, and name -> code for every kind
        fields = sorted({f for d in std[dt] for f in d if f != key})
        have_all[dt] = _existing(dt, key, fields + (["root_type"] if dt == "Account" else []))
        name_to_code[dt] = {r["name"]: _code(r[key]) for r in have_all[dt].values()}
    report = {}
    for dt, key, _f in KINDS:
        fields = sorted({f for d in std[dt] for f in d if f != key})
        have = have_all[dt]
        keys, missing, changed = set(), [], []
        for d in std[dt]:
            k = _code(d[key]); keys.add(k)
            cur = have.get(k)
            if cur is None: missing.append({"key": d[key], "label": d.get("account_name") or d.get("group_name") or d.get("row_label") or d[key]}); continue
            diff = {}
            for f in fields:
                if f not in d: continue
                have_v = cur.get(f)
                target = LINKS.get(dt, {}).get(f)
                if target and have_v:                                   # compare codes with codes: the company stores names
                    have_v = name_to_code[target].get(have_v, have_v)
                    same = _code(have_v) == _code(d[f])
                else:
                    same = _norm(have_v) == _norm(d[f])
                if not same: diff[f] = [have_v, d[f]]
            if diff: changed.append({"key": d[key], "name": cur["name"], "differences": diff, "has_postings": dt == "Account" and cur["name"] in posted})
        extra = sorted(r[key] for c, r in have.items() if c not in keys)
        report[dt] = {"standard": len(std[dt]), "missing": missing, "changed": changed, "extra": extra}
    report["summary"] = {dt: {"missing": len(r["missing"]), "changed": len(r["changed"]), "extra": len(r["extra"])} for dt, r in report.items() if dt != "summary"}
    report["has_postings"] = has_postings()
    return report


def status() -> dict:
    require_admin()
    return {"has_accounts": has_accounts(), "has_postings": has_postings(), "country": country(), "packs": {c: p["label"] for c, p in COUNTRY_PACKS.items()},
            "template": os.environ.get("VELORA_CHART", "standard")}


# ----------------------------------------------------------------------------------------------------------- realign ---
_CLASS_FIELDS = {"account_group", "account_type", "root_type", "parent_account"}


REALIGN_MODES = {"align": "Add what is missing and correct what differs (nothing is deleted)",
                 "add_missing": "Only add what is missing; leave every existing record exactly as it is"}


def realign(country_code: str | None = None, *, apply: bool = False, mode: str = "align") -> dict:
    """Preview (default) or apply. ``align`` adds what is missing and corrects what differs, by code; ``add_missing`` only adds.

    Records are found by CODE (case and spacing ignored) and then handled by their real document name, so a company whose
    document names differ from the codes is aligned instead of failing. Kinds are processed in standard order and row by row,
    so a parent always exists before the child that points at it. Never deletes."""
    require_admin()
    if mode not in REALIGN_MODES: raise ValidationError(f"Unknown mode '{mode}'. Use one of: {', '.join(REALIGN_MODES)}")
    rep = _compare(country_code)
    protected, plan_changes = [], {dt: {} for dt, _k, _f in KINDS}
    group_root = {_code(d["group_code"]): d.get("root_type") for d in standard(country_code)["Account Group"]}
    if mode == "align":
        for dt, _key, _f in KINDS:
            for ch in rep[dt]["changed"]:
                diff = ch["differences"]
                if dt == "Account" and ch["has_postings"]:
                    want_group = diff.get("account_group", [None, None])[1]
                    cur = get_doc("Account", ch["name"], ignore_permissions=True)
                    if want_group and group_root.get(_code(want_group)) and cur.get("root_type") and group_root[_code(want_group)] != cur.get("root_type"):
                        protected.append({"key": ch["key"], "reason": f"It has postings and the standard would move it from {cur.get('root_type')} to {group_root[_code(want_group)]}. Fix it by hand."})
                        continue
                plan_changes[dt][_code(ch["key"])] = ch
    stdfull = standard(country_code)
    left_alone = {dt: len(rep[dt]["extra"]) for dt, _k, _f in KINDS}
    todo = sum(len(rep[dt]["missing"]) + len(plan_changes[dt]) for dt, _k, _f in KINDS)
    base = {"applied": False, "mode": mode, "protected": protected, "left_alone": left_alone, "details": {dt: rep[dt] for dt, _k, _f in KINDS}}
    empty = {dt: 0 for dt, _k, _f in KINDS}
    if not apply:
        # The preview is the real work done inside a transaction that is then thrown away: what it promises is exactly what Apply does.
        outcome = {"added": dict(empty), "corrected": dict(empty), "skipped": []}
        if todo:
            try:
                with db.transaction():
                    outcome = _carry_out(rep, plan_changes, stdfull, mode)
                    raise _PreviewOnly()
            except _PreviewOnly:
                pass
        return {**base, **outcome}
    backup = _backup()
    with db.transaction():
        outcome = _carry_out(rep, plan_changes, stdfull, mode)
    result = {**base, **outcome, "applied": True, "backup": backup}
    _audit("Chart of accounts realigned to the standard", {"mode": mode, "added": sum(outcome["added"].values()), "corrected": sum(outcome["corrected"].values()),
                                                           "skipped": len(outcome["skipped"]), "backup": backup})
    return result


class _PreviewOnly(Exception):
    """Raised on purpose to roll a preview back."""


def _attempt(work) -> str:
    """Run one record's work in its own savepoint. Returns '' when it worked, otherwise the reason (and that record leaves no trace)."""
    savepoint = db.conn().begin_nested()
    try:
        work()
        savepoint.commit()
        return ""
    except Exception as exc:  # noqa: BLE001 - one bad record must not stop the rest
        savepoint.rollback()
        return str(exc) or exc.__class__.__name__


def _fix_hint(reason: str, mode: str) -> str:
    if "belongs to" in reason:
        return ("Your group for this account is classed differently from the standard. " +
                ("Choose 'Align with the standard' to correct the group, then run this again." if mode == "add_missing"
                 else "The group could not be corrected (it holds accounts of another class, or postings). Fix that group by hand."))
    return ""


def _carry_out(rep: dict, plan_changes: dict, stdfull: dict, mode: str) -> dict:
    """Add what is missing and correct what differs, record by record, parents first. A record that cannot be done is reported with its
    reason and skipped; everything else is done. Must run inside a transaction."""
    from velora import new_doc
    added, corrected, skipped = {}, {}, []
    names = {dt: {_code(r[key]): r["name"] for r in _existing(dt, key, []).values()} for dt, key, _f in KINDS}
    failed = {dt: set() for dt, _k, _f in KINDS}

    def translate(dt: str, values: dict) -> dict:
        out = dict(values)
        for f, target in LINKS.get(dt, {}).items():
            if out.get(f): out[f] = names[target].get(_code(out[f]), out[f])
        return out

    for dt, key, _f in KINDS:
        added[dt] = corrected[dt] = 0
        missing = {_code(m["key"]) for m in rep[dt]["missing"]}
        for d in stdfull[dt]:                                           # standard order: parents before children
            c = _code(d[key])
            if c in missing:
                holder = {}
                def make(d=d, holder=holder):
                    holder["name"] = new_doc(dt, **translate(dt, d)).insert(ignore_permissions=True).name
                reason = _attempt(make)
                if reason:
                    failed[dt].add(c)
                    skipped.append({"kind": dt, "key": d[key], "action": "add", "reason": reason, "fix": _fix_hint(reason, mode)})
                else:
                    names[dt][c] = holder["name"]; added[dt] += 1
            elif c in plan_changes[dt]:
                ch = plan_changes[dt][c]
                def change(ch=ch):
                    doc = get_doc(dt, ch["name"], ignore_permissions=True)
                    doc.update(translate(dt, {f: v[1] for f, v in ch["differences"].items()}))
                    doc.save(ignore_permissions=True)
                reason = _attempt(change)
                if reason:
                    skipped.append({"kind": dt, "key": d[key], "action": "correct", "reason": reason, "fix": _fix_hint(reason, mode)})
                else:
                    corrected[dt] += 1
    return {"added": added, "corrected": corrected, "skipped": skipped}


# ------------------------------------------------------------------------------------------------------------- reset ---
def _company_name() -> str:
    """The name of the company whose chart this is, as shown at the top of the screen. (Finance Settings only has an internal label.)"""
    try:
        from velora.company import current_company
        co = current_company()
        if co and getattr(co, "name", ""):
            return str(co.name)
    except Exception:  # noqa: BLE001 - library mode has no company registry
        pass
    rows = get_list("Finance Settings", fields=["settings_name"], limit=1, ignore_permissions=True)
    return (rows[0]["settings_name"] if rows else "") or ""


def _same_name(a: str, b: str) -> bool:
    """Case, spacing and surrounding blanks do not matter when the company name is typed back."""
    return " ".join(str(a or "").split()).casefold() == " ".join(str(b or "").split()).casefold()


def reset(country_code: str | None = None, *, confirm: str = "", apply: bool = False) -> dict:
    """Wipe the chart and load the standard one. Refused as soon as anything has been posted."""
    require_admin()
    if has_postings():
        raise ValidationError("The chart cannot be reset because transactions have been posted to it. Use Realign instead, which corrects accounts without touching the ledger.")
    plan = {"will_delete": {dt: len(get_list(dt, fields=["name"], limit=100000, ignore_permissions=True)) for dt, _k, _f in reversed(KINDS)},
            "will_load": {dt: len(d) for dt, d in standard(country_code).items()}, "applied": False, "confirm_with": _company_name()}
    if not apply: return plan
    if not _company_name() or not _same_name(confirm, _company_name()):
        raise ValidationError(f"Type the company name ({_company_name()}) to confirm the reset.")
    backup = _backup()
    with db.transaction():
        for dt, key, _f in reversed(KINDS):
            parent_field = PARENT.get(dt)
            names = [r["name"] for r in get_list(dt, fields=["name"], limit=100000, ignore_permissions=True)]
            if parent_field:                                                  # children before parents
                rows = get_list(dt, fields=["name", parent_field], limit=100000, ignore_permissions=True)
                depth = {}
                by = {r["name"]: r[parent_field] for r in rows}
                def d(n):
                    if n not in depth: depth[n] = 0 if not by.get(n) or by[n] not in by else 1 + d(by[n])
                    return depth[n]
                names = sorted(by, key=lambda n: -d(n))
            for n in names:
                get_doc(dt, n, ignore_permissions=True).delete(ignore_permissions=True)
        _insert_all(standard(country_code))
    plan["applied"] = True; plan["backup"] = backup
    _audit("Chart of accounts reset to the standard", {"backup": backup, **plan["will_load"]})
    return plan


# ------------------------------------------------------------------------------------------------------ backup, audit ---
def _backup() -> str:
    """Attach the current chart (one JSON file per kind, zipped) to Finance Settings. Returns the file name."""
    from velora import dataimport as di
    from velora import files
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for dt, _k, _f in KINDS:
            data, _name, _mime, _n = di.export_data(dt, "json")
            z.writestr(f"{dt}.json", data)
    name = f"chart-of-accounts-backup-{datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S')}.zip"
    settings = get_list("Finance Settings", fields=["name"], limit=1, ignore_permissions=True)
    if settings:
        files.add_attachment(buf.getvalue(), name, doctype="Finance Settings", docname=settings[0]["name"], description="Chart of accounts before the standard chart tool ran")
    return name


def _audit(title: str, meta: dict):
    try:
        from velora.activity import record_event
        record_event("admin", title, summary=json.dumps(meta, default=str)[:300], source="automation",
                     metadata={k: v for k, v in meta.items() if isinstance(v, (str, int, float, bool))})
    except Exception:  # noqa: BLE001 - the audit line must never undo the work
        log.exception("Audit line not written")
