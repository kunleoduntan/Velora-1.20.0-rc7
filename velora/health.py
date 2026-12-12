"""System health: one read-only run of checks that tell an administrator whether the system is sound, and what to do when it is not.

Every check returns {id, title, area, status ("ok" | "warning" | "error"), detail, items, fix}. Nothing is changed.
Framework checks: database answers, every DocType's table exists with all its columns, links that point at a record that is gone,
child rows whose parent is gone, the scheduler is running, free disk space.
Apps add checks in hooks.py:   health_checks = ["myapp.health.checks"]   where checks() -> [result dict, ...] (see `result`).
A check that itself crashes is reported as a warning for that check; it never hides the others.
"""
from __future__ import annotations

import importlib
import shutil
import time
from datetime import datetime, timedelta, timezone

from sqlalchemy import exists, func, inspect, select

from . import db
from .db.tables import get_table
from .meta.registry import registry
from .permissions import get_session
from .exceptions import PermissionDenied

SAMPLE = 5
MAX_LINK_CHECKS = 600
DISK_WARN, DISK_ERROR = 0.15, 0.05          # share of the disk still free
ORDER = {"error": 0, "warning": 1, "ok": 2}


def require_admin():
    s = get_session()
    if s.user != "Administrator" and "System Manager" not in s.roles:
        raise PermissionDenied("Only the administrator (System Manager) can run the system health check")


def result(id: str, title: str, status: str, detail: str = "", *, area: str = "System", items=None, fix: str = "") -> dict:
    return {"id": id, "title": title, "area": area, "status": status, "detail": detail, "items": list(items or [])[:50], "fix": fix}


def check_database() -> dict:
    t0 = time.perf_counter()
    with db.transaction() as conn:
        conn.execute(select(1)).scalar()
    ms = round((time.perf_counter() - t0) * 1000, 1)
    return result("database", "Database answers", "ok" if ms < 500 else "warning", f"Replied in {ms} ms.", area="Database",
                  fix="" if ms < 500 else "A slow reply points to a busy or distant database server; check its load and the network between the two.")


def check_schema() -> dict:
    missing = []
    with db.transaction() as conn:
        insp = inspect(conn)
        have = set(insp.get_table_names())
        for name, meta in registry._doctypes.items():
            t = get_table(name)
            if t.name not in have:
                missing.append(f"{name}: table {t.name} does not exist")
                continue
            cols = {c["name"] for c in insp.get_columns(t.name)}
            lacking = [c.name for c in t.columns if c.name not in cols]
            if lacking:
                missing.append(f"{name}: missing column(s) {', '.join(lacking[:6])}")
    return result("schema", "Every DocType has its table and columns", "error" if missing else "ok",
                  f"{len(missing)} DocType(s) are out of step with the database." if missing else "All tables and columns are present.", area="Database", items=missing,
                  fix="Run the pending upgrade (Update Centre, or `velora migrate`). It adds the missing tables and columns without touching data." if missing else "")


def check_links() -> dict:
    """Links to records that no longer exist, found with one query per link field."""
    found, scanned, skipped = [], 0, 0
    with db.transaction() as conn:
        for name, meta in registry._doctypes.items():
            for f in meta.fields:
                if f.fieldtype != "Link" or not f.options or not registry.exists(f.options):
                    continue
                if scanned >= MAX_LINK_CHECKS:
                    skipped += 1
                    continue
                t, target = get_table(name), get_table(f.options)
                if f.fieldname not in t.c:
                    continue
                scanned += 1
                bad = (t.c[f.fieldname].isnot(None)) & (t.c[f.fieldname] != "") & ~exists().where(target.c.name == t.c[f.fieldname])
                n = int(conn.execute(select(func.count()).select_from(t).where(bad)).scalar() or 0)
                if n:
                    eg = [r[0] for r in conn.execute(select(t.c[f.fieldname]).where(bad).distinct().limit(SAMPLE)).all()]
                    found.append(f"{name}.{f.fieldname}: {n} row(s) point to a missing {f.options} (e.g. {', '.join(map(str, eg))})")
    return result("broken_links", "Links point at records that exist", "warning" if found else "ok",
                  (f"{len(found)} field(s) hold links to records that are gone." if found else f"{scanned} link fields checked; none are broken.") + (f" {skipped} more were not checked." if skipped else ""),
                  area="Data", items=found, fix="Open the listed field, then restore the missing record from the Recycle Bin, or re-point the rows to a record that exists (Merge Records can do this for duplicates)." if found else "")


def check_child_rows() -> dict:
    found = []
    with db.transaction() as conn:
        for name, meta in registry._doctypes.items():
            if meta.istable:
                continue
            for f in meta.table_fields:
                if not registry.exists(f.options):
                    continue
                ct, pt = get_table(f.options), get_table(name)
                if "parent" not in ct.c or "parenttype" not in ct.c:
                    continue
                bad = (ct.c.parenttype == name) & ~exists().where(pt.c.name == ct.c.parent)
                n = int(conn.execute(select(func.count()).select_from(ct).where(bad)).scalar() or 0)
                if n:
                    found.append(f"{f.options}: {n} row(s) belong to a {name} that no longer exists")
    return result("orphan_rows", "Table rows belong to a document", "warning" if found else "ok", f"{len(found)} child table(s) hold stray rows." if found else "No stray child rows.", area="Data", items=found,
                  fix="These rows are invisible to users and safe to remove once confirmed with a backup." if found else "")


def check_scheduler() -> dict:
    from .db.system import scheduler_state as t
    with db.transaction() as conn:
        rows = {r["key"]: r["last_run"] for r in conn.execute(select(t.c.key, t.c.last_run)).mappings().all()}
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    last = rows.get("hourly") or rows.get("every_minute")
    if not last:
        return result("scheduler", "Scheduled jobs are running", "warning", "No scheduled job has ever run on this system.", area="Background", fix="Start the worker (`velora worker`) so reminders, e-mail and recurring documents are processed.")
    age = now - last
    ok = age <= timedelta(hours=3)
    return result("scheduler", "Scheduled jobs are running", "ok" if ok else "error", f"The last job ran {int(age.total_seconds() // 60)} minute(s) ago.", area="Background",
                  fix="" if ok else "The worker has stopped. Start it again (`velora worker`) and check why it stopped in the server log.")


def check_disk() -> dict:
    u = shutil.disk_usage("/")
    free = u.free / u.total
    st = "error" if free < DISK_ERROR else "warning" if free < DISK_WARN else "ok"
    return result("disk", "Disk space", st, f"{free:.0%} free ({u.free / 1e9:.1f} GB of {u.total / 1e9:.1f} GB).", area="Server",
                  fix="" if st == "ok" else "Free space (old backups, logs, attachments) or enlarge the disk before the database can no longer write.")


FRAMEWORK = [check_database, check_schema, check_links, check_child_rows, check_scheduler, check_disk]


def _app_checks():
    for app in registry._apps:
        try:
            hooks = importlib.import_module(f"{app}.hooks")
        except ModuleNotFoundError:
            continue
        for path in getattr(hooks, "health_checks", None) or []:
            mod, _, fn = path.rpartition(".")
            yield app, getattr(importlib.import_module(mod), fn)


def run(areas: list[str] | None = None) -> dict:
    require_admin()
    out, t0 = [], time.perf_counter()
    for fn in FRAMEWORK:
        try:
            with db.transaction() as conn, conn.begin_nested():
                out.append(fn())
        except Exception as exc:                                    # one broken check never hides the rest
            out.append(result(fn.__name__.removeprefix("check_"), fn.__name__.removeprefix("check_").replace("_", " ").capitalize(), "warning", f"This check could not run: {exc}"))
    for app, fn in _app_checks():
        try:
            with db.transaction() as conn, conn.begin_nested():
                out.extend(fn() or [])
        except Exception as exc:
            out.append(result(f"{app}_checks", f"{app} checks", "warning", f"This app's checks could not run: {exc}", area=app))
    if areas:
        out = [r for r in out if r["area"] in areas]
    out.sort(key=lambda r: ORDER.get(r["status"], 3))
    counts = {s: sum(1 for r in out if r["status"] == s) for s in ORDER}
    overall = "error" if counts["error"] else "warning" if counts["warning"] else "ok"
    return {"overall": overall, "counts": counts, "checks": out, "ran_at": datetime.now(timezone.utc).isoformat(), "seconds": round(time.perf_counter() - t0, 2)}
