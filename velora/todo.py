"""To-do list: personal and assigned tasks with priority, due dates, checklists, tags, repeat, and a link to any document.

Visibility: you see tasks you own, tasks assigned to you, and tasks you created for others. A System Manager can see all.
Only the owner or creator edits or deletes; the person a task is assigned to may complete it, reopen it, and add notes.
Completing a repeating task creates the next one. Overdue = open and past its due date.
"""
from __future__ import annotations

import secrets
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import Column, Date, DateTime, Integer, JSON, MetaData, String, Table, Text, and_, delete, func, insert, or_, select, update

from . import db
from .exceptions import DoesNotExistError, PermissionDenied, ValidationError
from .permissions import get_session

md = MetaData()
todo = Table(
    "vl_todo", md,
    Column("id", String(32), primary_key=True), Column("title", String(255), nullable=False), Column("notes", Text),
    Column("status", String(20), nullable=False, default="Open", index=True), Column("priority", String(10), nullable=False, default="Medium"),
    Column("due_date", Date, index=True), Column("remind_on", Date), Column("owner", String(140), nullable=False, index=True), Column("assigned_to", String(140), index=True),
    Column("created_by", String(140), nullable=False), Column("tags", JSON), Column("checklist", JSON), Column("repeat", String(10)),
    Column("ref_doctype", String(140), index=True), Column("ref_name", String(255)), Column("sort", Integer, default=0),
    Column("created_on", DateTime), Column("completed_on", DateTime), Column("modified_on", DateTime),
)
STATUSES, PRIORITIES, REPEATS = ("Open", "In Progress", "Done", "Cancelled"), ("Low", "Medium", "High", "Urgent"), ("", "daily", "weekly", "monthly", "yearly")
PRIORITY_RANK = {p: i for i, p in enumerate(PRIORITIES)}
LISTS = ("mine", "today", "overdue", "upcoming", "assigned_by_me", "done", "all")


def ensure():
    from .db import extra_tables
    extra_tables.ensure(md)


def _now():
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _user():
    return get_session().user


def _admin():
    s = get_session()
    return s.user == "Administrator" or "System Manager" in s.roles


def _day(v, label):
    if v in (None, ""):
        return None
    if isinstance(v, date):
        return v
    try:
        return date.fromisoformat(str(v)[:10])
    except ValueError:
        raise ValidationError(f"{label} must be a date like 2026-12-31") from None


def _clean(body: dict, creating: bool) -> dict:
    out = {}
    if creating or "title" in body:
        t = " ".join(str(body.get("title") or "").split())
        if not t:
            raise ValidationError("A to-do needs a title")
        out["title"] = t[:255]
    if "notes" in body:
        out["notes"] = str(body.get("notes") or "")[:20000]
    if "status" in body:
        if body["status"] not in STATUSES:
            raise ValidationError(f"Status must be one of {', '.join(STATUSES)}")
        out["status"] = body["status"]
    if "priority" in body:
        if body["priority"] not in PRIORITIES:
            raise ValidationError(f"Priority must be one of {', '.join(PRIORITIES)}")
        out["priority"] = body["priority"]
    for k in ("due_date", "remind_on"):
        if k in body:
            out[k] = _day(body[k], k.replace("_", " "))
    if "repeat" in body:
        if (body["repeat"] or "") not in REPEATS:
            raise ValidationError("Repeat must be daily, weekly, monthly, yearly or empty")
        out["repeat"] = body["repeat"] or None
    if "assigned_to" in body:
        out["assigned_to"] = (str(body["assigned_to"]).strip() or None) if body["assigned_to"] else None
    if "tags" in body:
        out["tags"] = sorted({str(t).strip().lower()[:40] for t in (body["tags"] or []) if str(t).strip()})[:20]
    if "checklist" in body:
        items = body["checklist"] or []
        if not isinstance(items, list):
            raise ValidationError("The checklist must be a list")
        out["checklist"] = [{"text": str(i.get("text") or "").strip()[:255], "done": bool(i.get("done"))} for i in items if isinstance(i, dict) and str(i.get("text") or "").strip()][:100]
    for k in ("ref_doctype", "ref_name"):
        if k in body:
            out[k] = (str(body[k]).strip() or None) if body[k] else None
    if out.get("ref_doctype") and not out.get("ref_name"):
        raise ValidationError("Name the document this to-do is about")
    return out


def _row(r) -> dict:
    d = dict(r)
    today = date.today()
    for k in ("due_date", "remind_on", "created_on", "completed_on", "modified_on"):
        d[k] = d[k].isoformat() if d.get(k) else None
    d["tags"], d["checklist"] = d.get("tags") or [], d.get("checklist") or []
    d["overdue"] = bool(r["due_date"] and r["due_date"] < today and r["status"] in ("Open", "In Progress"))
    d["progress"] = [sum(1 for i in d["checklist"] if i["done"]), len(d["checklist"])]
    return d


def _visible():
    u = _user()
    return True if _admin() else or_(todo.c.owner == u, todo.c.assigned_to == u, todo.c.created_by == u)


def _get(conn, tid: str):
    r = conn.execute(select(todo).where(todo.c.id == tid)).mappings().first()
    if not r:
        raise DoesNotExistError("To-do not found")
    u = _user()
    if not (_admin() or u in (r["owner"], r["assigned_to"], r["created_by"])):
        raise PermissionDenied("This to-do is not yours")
    return r


def _can_edit(r) -> bool:
    return _admin() or _user() == r["created_by"]


def create(body: dict) -> dict:
    ensure()
    data = _clean(body, True)
    assignee = data.get("assigned_to")
    tid = secrets.token_hex(16)
    with db.transaction() as conn:
        conn.execute(insert(todo).values(id=tid, status=data.pop("status", "Open"), priority=data.pop("priority", "Medium"), owner=assignee or _user(), created_by=_user(),
                                         created_on=_now(), modified_on=_now(), **data))
        _notify(assignee, data["title"])
        return _row(conn.execute(select(todo).where(todo.c.id == tid)).mappings().one())


def _notify(assignee, title):
    if assignee and assignee != _user():
        try:
            from .activity import record_event
            record_event("admin", f"To-do assigned to {assignee}", summary=title, source="system", metadata={"assigned_to": assignee})
        except Exception:
            pass


def update_(tid: str, body: dict) -> dict:
    ensure()
    with db.transaction() as conn:
        r = _get(conn, tid)
        data = _clean(body, False)
        if not _can_edit(r):                                        # an assignee may only move the task along and add to it
            allowed = {"status", "notes", "checklist"}
            if set(data) - allowed:
                raise PermissionDenied("Only the person who created this to-do can change that")
        if "assigned_to" in data and data["assigned_to"] != r["assigned_to"]:
            data["owner"] = data["assigned_to"] or r["created_by"]
            _notify(data["assigned_to"], data.get("title") or r["title"])
        spawned = None
        if data.get("status") == "Done" and r["status"] != "Done":
            data["completed_on"] = _now()
            if r["repeat"] and r["due_date"]:
                spawned = _next(conn, r)
        elif data.get("status") in ("Open", "In Progress"):
            data["completed_on"] = None
        data["modified_on"] = _now()
        conn.execute(update(todo).where(todo.c.id == tid).values(**data))
        out = _row(conn.execute(select(todo).where(todo.c.id == tid)).mappings().one())
        out["next"] = spawned
        return out


def _add(d: date, repeat: str) -> date:
    if repeat == "daily":
        return d + timedelta(days=1)
    if repeat == "weekly":
        return d + timedelta(days=7)
    y, m = (d.year + (1 if repeat == "yearly" else 0), d.month + (1 if repeat == "monthly" else 0))
    if m > 12:
        y, m = y + 1, 1
    for day in (d.day, 30, 29, 28):
        try:
            return date(y, m, day)
        except ValueError:
            continue
    return d


def _next(conn, r) -> dict:
    nxt = _add(r["due_date"], r["repeat"])
    shift = (nxt - r["due_date"])
    tid = secrets.token_hex(16)
    conn.execute(insert(todo).values(id=tid, title=r["title"], notes=r["notes"], status="Open", priority=r["priority"], due_date=nxt,
                                     remind_on=(r["remind_on"] + shift) if r["remind_on"] else None, owner=r["owner"], assigned_to=r["assigned_to"], created_by=r["created_by"],
                                     tags=r["tags"], checklist=[{**i, "done": False} for i in (r["checklist"] or [])], repeat=r["repeat"], ref_doctype=r["ref_doctype"],
                                     ref_name=r["ref_name"], created_on=_now(), modified_on=_now()))
    return {"id": tid, "due_date": nxt.isoformat()}


def remove(tid: str) -> dict:
    ensure()
    with db.transaction() as conn:
        r = _get(conn, tid)
        if not _can_edit(r):
            raise PermissionDenied("Only the person who created this to-do can delete it")
        conn.execute(delete(todo).where(todo.c.id == tid))
    return {"deleted": tid}


def listing(which: str = "mine", search: str = "", tag: str = "", priority: str = "", assignee: str = "", ref_doctype: str = "", ref_name: str = "", limit: int = 300) -> dict:
    ensure()
    if which not in LISTS:
        raise ValidationError(f"List must be one of {', '.join(LISTS)}")
    u, today = _user(), date.today()
    open_ = todo.c.status.in_(("Open", "In Progress"))
    mine = or_(todo.c.owner == u, todo.c.assigned_to == u)
    cond = {"mine": and_(open_, mine), "today": and_(open_, mine, todo.c.due_date <= today), "overdue": and_(open_, mine, todo.c.due_date < today),
            "upcoming": and_(open_, mine, todo.c.due_date > today), "assigned_by_me": and_(todo.c.created_by == u, todo.c.owner != u),
            "done": and_(todo.c.status.in_(("Done", "Cancelled")), mine), "all": _visible()}[which]
    where = [cond, _visible()]
    if search:
        like = f"%{search.strip()[:100]}%"
        where.append(or_(todo.c.title.ilike(like), todo.c.notes.ilike(like)))
    if priority:
        where.append(todo.c.priority == priority)
    if assignee:
        where.append(or_(todo.c.assigned_to == assignee, todo.c.owner == assignee))
    if ref_doctype:
        where.append(todo.c.ref_doctype == ref_doctype)
    if ref_name:
        where.append(todo.c.ref_name == ref_name)
    with db.transaction() as conn:
        rows = [_row(r) for r in conn.execute(select(todo).where(and_(*where)).order_by(todo.c.due_date.is_(None), todo.c.due_date, todo.c.created_on.desc()).limit(max(1, min(int(limit), 1000)))).mappings().all()]
        if tag:
            rows = [r for r in rows if tag.lower() in r["tags"]]
        rows.sort(key=lambda r: (not r["overdue"], -PRIORITY_RANK.get(r["priority"], 1) if which != "done" else 0, r["due_date"] or "9999"))
        counts = {k: int(conn.execute(select(func.count()).select_from(todo).where(and_(c, _visible()))).scalar() or 0) for k, c in {
            "mine": and_(open_, mine), "today": and_(open_, mine, todo.c.due_date <= today), "overdue": and_(open_, mine, todo.c.due_date < today),
            "upcoming": and_(open_, mine, todo.c.due_date > today), "assigned_by_me": and_(todo.c.created_by == u, todo.c.owner != u),
            "done": and_(todo.c.status.in_(("Done", "Cancelled")), mine)}.items()}
    return {"which": which, "items": rows, "counts": counts, "tags": sorted({t for r in rows for t in r["tags"]})}


def bulk(ids: list[str], action: str, value=None) -> dict:
    """action: done | reopen | delete | priority | assign | due | tag"""
    ensure()
    if not ids or len(ids) > 500:
        raise ValidationError("Choose between 1 and 500 to-dos")
    n = 0
    for tid in ids:
        if action == "delete":
            remove(tid)
        elif action == "done":
            update_(tid, {"status": "Done"})
        elif action == "reopen":
            update_(tid, {"status": "Open"})
        elif action == "priority":
            update_(tid, {"priority": value})
        elif action == "assign":
            update_(tid, {"assigned_to": value})
        elif action == "due":
            update_(tid, {"due_date": value})
        elif action == "tag":
            with db.transaction() as conn:
                cur = _get(conn, tid)["tags"] or []
            update_(tid, {"tags": [*cur, str(value)]})
        else:
            raise ValidationError("Unknown action")
        n += 1
    return {"changed": n}


def due_reminders() -> list[dict]:
    """For the scheduler: open to-dos whose reminder date is today or earlier, once."""
    ensure()
    with db.transaction() as conn:
        rows = [_row(r) for r in conn.execute(select(todo).where(todo.c.status.in_(("Open", "In Progress")), todo.c.remind_on.isnot(None), todo.c.remind_on <= date.today())).mappings().all()]
        for r in rows:
            conn.execute(update(todo).where(todo.c.id == r["id"]).values(remind_on=None))
    return rows


def run_reminders() -> int:
    """Scheduler job (hourly): tell each person about the to-dos whose reminder date has come. Uses the Notification Log when the notify app is installed, and always the live bell."""
    from .meta.registry import registry
    sent = 0
    for r in due_reminders():
        user = r["assigned_to"] or r["owner"]
        when = f"due {r['due_date']}" if r["due_date"] else "no due date"
        if registry.exists("Notification Log"):
            try:
                from . import new_doc
                fields = {f.fieldname for f in registry.get("Notification Log").fields}
                vals = {"user": user, "subject": f"Reminder: {r['title']}", "message": f"{r['title']} ({when}).", "type": "Alert", "ref_doctype": r["ref_doctype"], "ref_name": r["ref_name"],
                        "document_type": r["ref_doctype"], "document_name": r["ref_name"]}
                new_doc("Notification Log", **{k: v for k, v in vals.items() if k in fields and v}).insert(ignore_permissions=True)
            except Exception:
                pass
        from .realtime import notify
        notify(user)
        sent += 1
    return sent
