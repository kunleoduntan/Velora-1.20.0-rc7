"""Merge duplicate master records (customers, suppliers, accounts, items ...) into the one you keep, with everything that points at them.

The steps, each of which the screen shows before anything is changed:

    find_duplicates  suggests groups of records that look like the same thing (same name once case, spacing, punctuation and company
                     suffixes are ignored; same tax number, e-mail, phone or code; names that are nearly identical)
    compare          the records side by side, field by field
    preview          what would change: every document and ledger line that points at the records to merge, what the kept record will
                     gain, and anything that forbids or deserves a warning
    apply            ONE transaction: point everything at the kept record, fill its blanks from the others, move their child rows
                     (contacts, addresses ...), archive the merged records in the recycle bin, write the merge log. Any failure undoes all of it.
    undo             puts the merged records back and points back exactly the rows that were moved

What counts as "pointing at a record":
    * every Link field in any DocType, including the child tables inside other documents;
    * a pair of plain fields where one names the DocType and the other the record (the ledger's party type and party). Only rows where the
      first holds exactly this DocType's name are touched, so an unrelated field that merely looks similar is never changed;
    * a display copy of a field of the record (a field fetched from it, such as the customer name on an invoice) is refreshed to the kept record's value.

Submitted documents are never edited by hand, but a merge deliberately re-points them (that is the point of merging); the merge log and an
activity event record who did it, and Undo reverses it.

Apps add rules in hooks.py:  merge_checks = {"Account": "myapp.merging.check_account"}   -> fn(keep_doc, merged_docs) -> [blocker texts] or
{"blockers": [...], "warnings": [...]};   merge_after = {"Account": "myapp.merging.after_account"} -> fn(keep_name, merged_names).
Only a System Manager may use any of this; the check is made here, on the server.
"""
from __future__ import annotations

import importlib
import re
import secrets
from datetime import date, datetime, timezone
from decimal import Decimal
from difflib import SequenceMatcher

from sqlalchemy import Column, DateTime, JSON, MetaData, String, Table, Integer, func, insert, select, update
from sqlalchemy.exc import IntegrityError

from . import db
from .db.tables import get_table
from .exceptions import DoesNotExistError, PermissionDenied, ValidationError
from .meta.registry import registry
from .permissions import get_session

md = MetaData()
merge_log = Table(
    "vl_merge_log", md,
    Column("id", String(32), primary_key=True), Column("doctype", String(140), nullable=False, index=True), Column("keep", String(255), nullable=False),
    Column("merged", JSON), Column("changes", JSON), Column("filled", JSON), Column("moved_rows", JSON), Column("counts", JSON),
    Column("undoable", Integer, default=1), Column("status", String(20), default="Merged", index=True),
    Column("actor", String(140)), Column("created_on", DateTime), Column("undone_by", String(140)), Column("undone_on", DateTime),
)

MAX_MERGE = 25                 # records merged into one at a time
MAX_UNDO_ROWS = 300_000        # beyond this a merge still works but cannot be undone (the log would be larger than the data worth saving)
IDENTITY_FIELDS = ("tax_id", "tin", "vat_number", "vat_no", "registration_number", "rc_number", "email", "email_id", "phone", "mobile", "mobile_no",
                   "account_code", "item_code", "customer_code", "supplier_code", "code", "barcode", "sku")
NAME_NOISE = {"ltd", "limited", "plc", "inc", "incorporated", "llc", "co", "company", "corp", "corporation", "nig", "nigeria", "the", "and", "enterprises", "enterprise"}
SKIP_FILL = {"name", "owner", "creation", "modified", "modified_by", "docstatus", "idx", "amended_from", "workflow_state", "naming_series"}


def ensure():
    from .db import extra_tables
    extra_tables.ensure(md)


def require_admin():
    s = get_session()
    if s.user != "Administrator" and "System Manager" not in s.roles:
        raise PermissionDenied("Only the administrator (System Manager) can merge records")


def _now():
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _plain(v):
    if isinstance(v, (datetime, date)):
        return v.isoformat()
    if isinstance(v, Decimal):
        return str(v)
    if isinstance(v, (list, tuple)):
        return [_plain(x) for x in v]
    if isinstance(v, dict):
        return {str(k): _plain(x) for k, x in v.items()}
    return v


def _blank(v) -> bool:
    return v is None or (isinstance(v, str) and not v.strip())


# ---- which DocTypes can be merged -------------------------------------------------------------------------------------------
def _meta(doctype: str):
    if not isinstance(doctype, str) or not doctype:
        raise ValidationError("Choose a DocType.")
    if not registry.exists(doctype):
        raise ValidationError(f"Unknown DocType {doctype}")
    meta = registry.get(doctype)
    if meta.istable:
        raise ValidationError(f"{doctype} is a table inside other documents; merge the documents that hold it.")
    if meta.is_submittable:
        raise ValidationError(f"{doctype} is a transaction (it is submitted and cancelled). Only master records such as customers, suppliers, accounts and items can be merged.")
    if getattr(meta, "issingle", False) or getattr(meta, "is_single", False):
        raise ValidationError(f"{doctype} is a settings page: there is only one.")
    return meta


def mergeable_doctypes() -> list[dict]:
    """Master DocTypes, the usual ones first."""
    require_admin()
    popular = ["Customer", "Supplier", "Account", "Item", "Employee", "Insurance Party", "Contact", "Address"]
    out = []
    for name, meta in registry._doctypes.items():
        if meta.istable or meta.is_submittable or getattr(meta, "issingle", False) or getattr(meta, "is_single", False):
            continue
        out.append({"name": name, "app": meta.app, "module": meta.module, "popular": name in popular})
    return sorted(out, key=lambda r: (not r["popular"], popular.index(r["name"]) if r["name"] in popular else 0, r["name"]))


# ---- everything that points at a record -------------------------------------------------------------------------------------
def _title_field(meta) -> str | None:
    if getattr(meta, "title_field", None):
        return meta.title_field
    for f in meta.value_fields:
        if f.fieldtype in ("Data", "Small Text") and f.fieldname.endswith("_name"):
            return f.fieldname
    return None


def reference_fields(doctype: str) -> dict:
    """{"links": [(holder DocType, field)], "pairs": [(holder DocType, type field, reference field)]}. Child tables are listed as their own DocType."""
    links = [(d.name, f.fieldname) for d, f in registry.links_to(doctype)]
    pairs = []
    for name, meta in registry._doctypes.items():
        names = {f.fieldname: f for f in meta.value_fields}
        for tf, f in names.items():
            if not (tf.endswith("_type") or tf.endswith("_doctype")) or f.fieldtype not in ("Data", "Select"):
                continue
            base = tf[: -len("_doctype")] if tf.endswith("_doctype") else tf[: -len("_type")]
            for cand in (base, base + "_name", base + "_document", base + "_id"):
                g = names.get(cand)
                if g and cand != tf and g.fieldtype in ("Data", "Link") and not (g.fieldtype == "Link" and g.options == doctype):
                    pairs.append((name, tf, cand))
                    break
    return {"links": links, "pairs": pairs}


def _count(conn, table, cond) -> int:
    return int(conn.execute(select(func.count()).select_from(table).where(cond)).scalar() or 0)


def references(doctype: str, names: list[str]) -> list[dict]:
    """Where the given records are used: [{holder, field, kind, count, by_record: {name: n}}], only the places that hold at least one."""
    out = []
    refs = reference_fields(doctype)
    with db.transaction() as conn:
        for holder, field in refs["links"]:
            t = get_table(holder)
            if field not in t.c:
                continue
            per = {n: _count(conn, t, t.c[field] == n) for n in names}
            if any(per.values()):
                out.append({"holder": holder, "field": field, "kind": "child table" if registry.get(holder).istable else "link", "count": sum(per.values()), "by_record": per})
        for holder, tf, rf in refs["pairs"]:
            t = get_table(holder)
            if tf not in t.c or rf not in t.c:
                continue
            per = {n: _count(conn, t, (t.c[tf] == doctype) & (t.c[rf] == n)) for n in names}
            if any(per.values()):
                out.append({"holder": holder, "field": rf, "kind": f"party column ({tf} = {doctype})", "count": sum(per.values()), "by_record": per})
    return sorted(out, key=lambda r: -r["count"])


def _display_copies(holder: str, field: str) -> list[tuple[str, str]]:
    """[(field of the holder, field of the record it is fetched from)]: the customer name on an invoice, for example."""
    out = []
    for f in registry.get(holder).value_fields:
        src = getattr(f, "fetch_from", None)
        if src and src.startswith(field + ".") and src.count(".") == 1:
            out.append((f.fieldname, src.split(".", 1)[1]))
    return out


# ---- finding duplicates -------------------------------------------------------------------------------------------------------
def normalise(value) -> str:
    """Case, accents' spacing, punctuation and company suffixes do not make two names different."""
    text = re.sub(r"[^a-z0-9 ]+", " ", str(value or "").casefold().replace("&", " and "))
    words = [w for w in text.split() if w not in NAME_NOISE]
    return " ".join(words)


def _digits(value) -> str:
    return re.sub(r"\D+", "", str(value or ""))


def find_duplicates(doctype: str, limit: int = 100, fuzzy: bool = True) -> dict:
    require_admin()
    meta = _meta(doctype)
    title = _title_field(meta)
    id_fields = [f.fieldname for f in meta.value_fields if f.fieldname in IDENTITY_FIELDS and f.fieldtype in ("Data", "Phone", "Email", "Link")]
    cols = ["name"] + ([title] if title else []) + id_fields + (["disabled"] if any(f.fieldname == "disabled" for f in meta.value_fields) else [])
    t = get_table(doctype)
    with db.transaction() as conn:
        rows = [dict(r) for r in conn.execute(select(*[t.c[c] for c in dict.fromkeys(cols)])).mappings().all()]
    parent: dict[str, str] = {}

    def find(x):
        while parent.setdefault(x, x) != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    reasons: dict[str, set] = {}
    by_key: dict[tuple, list] = {}
    label = {r["name"]: (r.get(title) if title else None) or r["name"] for r in rows}
    for r in rows:
        keys = []
        for fn in ([title] if title else []) + ["name"]:
            v = normalise(r.get(fn))
            if len(v) >= 3:
                keys.append((f"Same name ({fn.replace('_', ' ')}), ignoring case, punctuation and suffixes like Ltd", v))
        for fn in id_fields:
            v = _digits(r.get(fn)) if fn in ("phone", "mobile", "mobile_no") else str(r.get(fn) or "").strip().casefold()
            if len(v) >= (7 if fn in ("phone", "mobile", "mobile_no") else 3):
                keys.append((f"Same {fn.replace('_', ' ')}", v))
        for k in keys:
            by_key.setdefault(k, []).append(r["name"])
    for (reason, _v), members in by_key.items():
        members = list(dict.fromkeys(members))
        if len(members) > 1:
            for m in members[1:]:
                parent[find(m)] = find(members[0])
            for m in members:
                reasons.setdefault(m, set()).add(reason)
    if fuzzy and title and len(rows) <= 4000:                       # near-identical names: compared inside blocks of the same first letters
        blocks: dict[str, list] = {}
        for r in rows:
            n = normalise(r.get(title))
            if len(n) >= 5:
                blocks.setdefault(n[:3], []).append((r["name"], n))
        for items in blocks.values():
            for i in range(len(items)):
                for j in range(i + 1, len(items)):
                    (a, na), (b, nb) = items[i], items[j]
                    if na != nb and abs(len(na) - len(nb)) <= 3 and SequenceMatcher(None, na, nb).ratio() >= 0.92 and find(a) != find(b):
                        parent[find(b)] = find(a)
                        reasons.setdefault(a, set()).add("Names are almost identical")
                        reasons.setdefault(b, set()).add("Names are almost identical")
    groups: dict[str, list] = {}
    for r in rows:
        if r["name"] in parent:
            groups.setdefault(find(r["name"]), []).append(r)
    out = []
    for members in groups.values():
        if len(members) < 2:
            continue
        why = sorted(set().union(*[reasons.get(m["name"], set()) for m in members]))
        out.append({"reasons": why, "records": [{"name": m["name"], "label": label[m["name"]], "disabled": bool(m.get("disabled"))} for m in sorted(members, key=lambda x: x["name"])]})
    out.sort(key=lambda g: (-len(g["records"]), g["records"][0]["label"].casefold()))
    return {"doctype": doctype, "groups": out[:limit], "total_groups": len(out), "scanned": len(rows), "checked_by": (["name"] + id_fields)}


# ---- comparing and previewing -------------------------------------------------------------------------------------------------
def _docs(doctype: str, names: list[str]):
    from . import get_doc
    docs = []
    for n in names:
        try:
            docs.append(get_doc(doctype, n, ignore_permissions=True))
        except DoesNotExistError:
            raise ValidationError(f"{doctype} {n} does not exist (it may already have been merged).") from None
    return docs


def compare(doctype: str, names: list[str]) -> dict:
    require_admin()
    meta = _meta(doctype)
    if len(set(names)) < 2:
        raise ValidationError("Choose at least two records to compare.")
    docs = _docs(doctype, list(dict.fromkeys(names)))
    rows = []
    for f in meta.value_fields:
        if f.fieldname in SKIP_FILL or f.fieldtype in ("Section Break", "Column Break", "Tab Break"):
            continue
        vals = {d.name: _plain(d.get(f.fieldname)) for d in docs}
        rows.append({"field": f.fieldname, "label": f.label or f.fieldname, "values": vals,
                     "differs": len({str(v) for v in vals.values() if not _blank(v)}) > 1, "has_blank": any(_blank(v) for v in vals.values())})
    usage = references(doctype, [d.name for d in docs])
    used = {d.name: sum(r["by_record"].get(d.name, 0) for r in usage) for d in docs}
    return {"doctype": doctype, "records": [d.name for d in docs], "fields": rows, "used_by": used,
            "suggested_keep": max(used, key=lambda n: (used[n], -len(n))) if used else docs[0].name}


def _app_hooks(name: str, doctype: str):
    for app in registry._apps:
        try:
            hooks = importlib.import_module(f"{app}.hooks")
        except ModuleNotFoundError:
            continue
        path = (getattr(hooks, name, None) or {}).get(doctype)
        if path:
            mod, _, fn = path.rpartition(".")
            yield getattr(importlib.import_module(mod), fn)


def _checks(meta, keep_doc, merged_docs) -> tuple[list, list]:
    blockers, warnings = [], []
    for fn in _app_hooks("merge_checks", meta.name):
        res = fn(keep_doc, merged_docs)
        if isinstance(res, dict):
            blockers += list(res.get("blockers") or []); warnings += list(res.get("warnings") or [])
        else:
            blockers += list(res or [])
    return blockers, warnings


def _fill_plan(meta, keep_doc, merged_docs) -> dict:
    """Fields the kept record lacks that a merged record has: first non-blank value in the order the records were chosen."""
    plan = {}
    for f in meta.value_fields:
        if f.fieldname in SKIP_FILL or getattr(f, "unique", False) or f.fieldtype in ("Section Break", "Column Break", "Tab Break"):
            continue
        if _blank(keep_doc.get(f.fieldname)):
            for d in merged_docs:
                v = d.get(f.fieldname)
                if not _blank(v):
                    plan[f.fieldname] = {"value": _plain(v), "from": d.name, "label": f.label or f.fieldname}
                    break
    return plan


def preview(doctype: str, keep: str, merge: list[str], fill_blanks: bool = True, keep_child_rows: bool = True) -> dict:
    require_admin()
    meta = _meta(doctype)
    merge = [m for m in dict.fromkeys(merge) if m != keep]
    blockers, warnings = [], []
    if not keep:
        blockers.append("Choose the record to keep.")
    if not merge:
        blockers.append("Choose at least one other record to merge into it.")
    if len(merge) > MAX_MERGE:
        blockers.append(f"Merge at most {MAX_MERGE} records at a time.")
    if blockers:
        return {"ok": False, "blockers": blockers, "warnings": [], "references": [], "fill": {}, "total_rows": 0}
    docs = _docs(doctype, [keep] + merge)
    keep_doc, merged_docs = docs[0], docs[1:]
    for f in meta.value_fields:                                                        # the kept record must not point at a record that is going away
        if f.fieldtype == "Link" and f.options == doctype and keep_doc.get(f.fieldname) in merge:
            blockers.append(f"{keep} sits under {keep_doc.get(f.fieldname)} ({f.label or f.fieldname}). Keep the parent, or choose another record to keep.")
    b, w = _checks(meta, keep_doc, merged_docs)
    blockers += b; warnings += w
    usage = references(doctype, merge)
    for r in usage:                                                                    # a unique field in the place that holds the reference would collide
        hf = next((f for f in registry.get(r["holder"]).value_fields if f.fieldname == r["field"]), None)
        if hf is not None and getattr(hf, "unique", False):
            t = get_table(r["holder"])
            with db.transaction() as conn:
                if _count(conn, t, t.c[r["field"]] == keep):
                    blockers.append(f"{r['holder']} allows only one row per {hf.label or r['field']}, and {keep} already has one: merging would make two.")
    fill = _fill_plan(meta, keep_doc, merged_docs) if fill_blanks else {}
    kept_in = {f.fieldname: sum(len(d.get(f.fieldname) or []) for d in merged_docs) for f in meta.table_fields} if keep_child_rows else {}
    if any(d.get("disabled") for d in [keep_doc]) and not all(d.get("disabled") for d in merged_docs):
        warnings.append(f"{keep} is disabled but a record you are merging is not. Enable {keep} first if people should keep using it.")
    return {"ok": not blockers, "blockers": blockers, "warnings": warnings, "references": usage, "fill": fill, "child_rows_moved": {k: v for k, v in kept_in.items() if v},
            "total_rows": sum(r["count"] for r in usage), "keep": keep, "merge": merge, "undoable": sum(r["count"] for r in usage) <= MAX_UNDO_ROWS}


# ---- doing it -----------------------------------------------------------------------------------------------------------------
def apply(doctype: str, keep: str, merge: list[str], *, confirm: str = "", fill_blanks: bool = True, keep_child_rows: bool = True) -> dict:
    require_admin()
    ensure()
    plan = preview(doctype, keep, merge, fill_blanks, keep_child_rows)
    if not plan["ok"]:
        raise ValidationError("This merge cannot be done: " + "; ".join(plan["blockers"]))
    if " ".join(str(confirm).split()).casefold() != " ".join(str(keep).split()).casefold():
        raise ValidationError(f"Type the name of the record you are keeping ({keep}) to confirm.")
    meta = _meta(doctype)
    merge = plan["merge"]
    refs = reference_fields(doctype)
    changes, moved, counts = [], {}, {}
    log_id = secrets.token_hex(16)
    with db.transaction() as conn:
        docs = _docs(doctype, [keep] + merge)
        keep_doc, merged_docs = docs[0], docs[1:]
        # 1. point everything at the kept record
        for holder, field in refs["links"]:
            t = get_table(holder)
            if field not in t.c:
                continue
            copies = [(df, sf) for df, sf in _display_copies(holder, field) if df in t.c and keep_doc.get(sf) is not None and not isinstance(keep_doc.get(sf), (list, dict))]
            for m in merge:
                names = [r[0] for r in conn.execute(select(t.c.name).where(t.c[field] == m)).all()]
                if not names:
                    continue
                values = {field: keep, **{df: keep_doc.get(sf) for df, sf in copies}}
                old_copies = {}
                if copies:
                    for r in conn.execute(select(t.c.name, *[t.c[df] for df, _ in copies]).where(t.c[field] == m)).mappings().all():
                        old_copies[r["name"]] = {df: r[df] for df, _ in copies}
                try:
                    conn.execute(update(t).where(t.c[field] == m).values(**values))
                except IntegrityError as exc:
                    raise ValidationError(f"{holder} cannot hold {keep} where it held {m} (a row for {keep} already exists there). Nothing was changed.") from exc
                changes.append({"holder": holder, "field": field, "old": m, "names": names, "copies": old_copies})
                counts[f"{holder}.{field}"] = counts.get(f"{holder}.{field}", 0) + len(names)
        for holder, tf, rf in refs["pairs"]:
            t = get_table(holder)
            if tf not in t.c or rf not in t.c:
                continue
            for m in merge:
                cond = (t.c[tf] == doctype) & (t.c[rf] == m)
                names = [r[0] for r in conn.execute(select(t.c.name).where(cond)).all()]
                if names:
                    conn.execute(update(t).where(cond).values({rf: keep}))
                    changes.append({"holder": holder, "field": rf, "old": m, "names": names, "type_field": tf})
                    counts[f"{holder}.{rf}"] = counts.get(f"{holder}.{rf}", 0) + len(names)
        # 2. child rows (contacts, addresses ...) of the merged records move under the kept record
        if keep_child_rows:
            for f in meta.table_fields:
                ct = get_table(f.options)
                top = conn.execute(select(func.coalesce(func.max(ct.c.idx), 0)).where((ct.c.parent == keep) & (ct.c.parenttype == doctype) & (ct.c.parentfield == f.fieldname))).scalar() or 0
                for m in merge:
                    rows = conn.execute(select(ct.c.name, ct.c.idx).where((ct.c.parent == m) & (ct.c.parenttype == doctype) & (ct.c.parentfield == f.fieldname)).order_by(ct.c.idx)).all()
                    for n, i in rows:
                        top += 1
                        conn.execute(update(ct).where(ct.c.name == n).values(parent=keep, idx=top))
                        moved.setdefault(f.options, []).append({"name": n, "parent": m, "idx": i})
                    # the merged document is archived with these rows so Undo can bring them back where they were
        # 3. fill the kept record's blanks
        filled = {}
        if plan["fill"]:
            t = get_table(doctype)
            conn.execute(update(t).where(t.c.name == keep).values({k: v["value"] for k, v in plan["fill"].items()}))
            filled = {k: v["value"] for k, v in plan["fill"].items()}
        # 4. archive and remove the merged records (the same recycle bin as any deleted draft)
        from .document.recycle_bin import archive_document
        from sqlalchemy import delete as sa_delete
        t = get_table(doctype)
        for d in _docs(doctype, merge):                                                   # re-read: rows moved to the kept record are no longer part of these
            archive_document(d, reason=f"Merged into {keep}")
            for f in meta.table_fields:
                ct = get_table(f.options)
                conn.execute(sa_delete(ct).where(ct.c.parent == d.name, ct.c.parenttype == doctype, ct.c.parentfield == f.fieldname))
            conn.execute(sa_delete(t).where(t.c.name == d.name))
        for fn in _app_hooks("merge_after", doctype):
            fn(keep, merge)
        total = sum(counts.values())
        undoable = int(total + sum(len(v) for v in moved.values()) <= MAX_UNDO_ROWS)
        conn.execute(insert(merge_log).values(id=log_id, doctype=doctype, keep=keep, merged=merge, changes=_plain(changes) if undoable else [], filled=_plain(filled),
                                              moved_rows=_plain(moved) if undoable else {}, counts=counts, undoable=undoable, status="Merged",
                                              actor=get_session().user, created_on=_now()))
    from .activity import record_event
    record_event("admin", f"{doctype} records merged into {keep}", doctype=doctype, document_name=keep, source="system",
                 summary=f"{', '.join(merge)} merged into {keep}; {total} reference(s) re-pointed", metadata={"merge_log": log_id, "merged": ", ".join(merge)})
    return {"id": log_id, "keep": keep, "merged": merge, "repointed": total, "by_place": counts, "filled": list(filled), "undoable": bool(undoable)}


def history(doctype: str | None = None, limit: int = 50) -> list[dict]:
    require_admin()
    ensure()
    q = select(merge_log.c.id, merge_log.c.doctype, merge_log.c.keep, merge_log.c.merged, merge_log.c.counts, merge_log.c.undoable, merge_log.c.status,
               merge_log.c.actor, merge_log.c.created_on).order_by(merge_log.c.created_on.desc()).limit(max(1, min(int(limit), 200)))
    if doctype:
        q = q.where(merge_log.c.doctype == doctype)
    with db.transaction() as conn:
        return [{**dict(r), "created_on": r["created_on"].isoformat() if r["created_on"] else None, "repointed": sum((r["counts"] or {}).values())} for r in conn.execute(q).mappings().all()]


def undo(log_id: str) -> dict:
    require_admin()
    ensure()
    with db.transaction() as conn:
        row = conn.execute(select(merge_log).where(merge_log.c.id == log_id)).mappings().first()
        if not row:
            raise DoesNotExistError("No such merge")
        if row["status"] != "Merged":
            raise ValidationError("This merge has already been undone.")
        if not row["undoable"]:
            raise ValidationError("This merge was too large to keep an undo log for.")
        doctype, keep = row["doctype"], row["keep"]
        meta = _meta(doctype)
        from . import get_doc
        try:
            get_doc(doctype, keep, ignore_permissions=True)
        except DoesNotExistError:
            raise ValidationError(f"{keep} no longer exists, so the merge cannot be undone.") from None
        # 1. bring the merged records back (the recycle bin holds them)
        from .document import recycle_bin as rb
        with db.transaction() as c:
            items = {r[1]: r[0] for r in c.execute(select(rb.archive.c.id, rb.archive.c.document_name).where(
                (rb.archive.c.doctype == doctype) & (rb.archive.c.status == "Deleted") & (rb.archive.c.document_name.in_(row["merged"]))).order_by(rb.archive.c.deleted_on)).all()}
        missing = [m for m in row["merged"] if m not in items]
        if missing:
            raise ValidationError(f"Cannot undo: {', '.join(missing)} is no longer in the recycle bin.")
        for m in row["merged"]:
            rb.restore(items[m])
        # 2. take the moved child rows back under the record they came from, at their old position
        for child, rows in (row["moved_rows"] or {}).items():
            ct = get_table(child)
            for r in rows:
                conn.execute(update(ct).where((ct.c.name == r["name"]) & (ct.c.parent == keep)).values(parent=r["parent"], idx=r["idx"]))
        # 3. point back exactly the rows that were moved
        for ch in row["changes"] or []:
            t = get_table(ch["holder"])
            for chunk in range(0, len(ch["names"]), 500):
                part = ch["names"][chunk:chunk + 500]
                values = {ch["field"]: ch["old"]}
                conn.execute(update(t).where(t.c.name.in_(part), t.c[ch["field"]] == keep).values(**values))
                for n, old in (ch.get("copies") or {}).items():
                    if n in part and old:
                        conn.execute(update(t).where(t.c.name == n).values(**old))
        # 4. empty again what the merge filled in, if nobody has changed it since
        kt = get_table(doctype)
        cur = conn.execute(select(kt).where(kt.c.name == keep)).mappings().first()
        for fn, val in (row["filled"] or {}).items():
            if cur is not None and str(_plain(cur[fn])) == str(val):
                conn.execute(update(kt).where(kt.c.name == keep).values({fn: None}))
        conn.execute(update(merge_log).where(merge_log.c.id == log_id).values(status="Undone", undone_by=get_session().user, undone_on=_now()))
    from .activity import record_event
    record_event("admin", f"Merge into {keep} undone", doctype=doctype, document_name=keep, source="system", summary=f"{', '.join(row['merged'])} restored", metadata={"merge_log": log_id})
    return {"id": log_id, "restored": row["merged"], "keep": keep}
