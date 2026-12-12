"""What an app ships beyond its DocTypes: roles, print formats and starter data. Loaded on install and on every migrate.

hooks.py declares (all optional):
    app_roles     = [{"name": "Estate Manager", "description": "..."}]
    print_formats = [{"name": "Rent Invoice", "doctype": "Rent Invoice", "file": "print_formats/rent_invoice.html", "default": True}]
    fixtures      = ["fixtures/starter_masters.json"]   # [{"doctype": "...", "key": "field_name", "records": [{...}]}]

Rules that keep installs safe:
  * Idempotent. A role, format or record that is already there is left alone, so a company's own edits are never overwritten.
  * A bundled print format that the company has NOT edited is refreshed to the app's newer version; an edited one is kept.
  * Starter data is best effort: one bad record is reported and skipped, it never stops the install or the migrate.
"""
from __future__ import annotations

import hashlib
import importlib
import json
import logging
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import insert, select, update

from . import db

log = logging.getLogger(__name__)
MAX_FIXTURE_BYTES = 2_000_000


def _hooks(app: str):
    try:
        return importlib.import_module(f"{app}.hooks")
    except ModuleNotFoundError:
        return None


def _root(app: str) -> Path:
    return Path(importlib.import_module(app).__file__).resolve().parent


def _safe(root: Path, rel: str) -> Path:
    p = (root / rel).resolve()
    if root not in p.parents or p.suffix.lower() not in (".html", ".json"):
        raise ValueError(f"Unsafe app content path: {rel!r}")
    return p


def sync_roles(app: str) -> list[str]:
    hooks = _hooks(app)
    wanted = getattr(hooks, "app_roles", None) or []
    if not wanted:
        return []
    from .db.system import role_definition
    from .permissions import get_session
    made = []
    with db.transaction() as conn:
        existing = set(conn.execute(select(role_definition.c.name)).scalars())
        for r in wanted:
            name = str(r["name"]).strip()
            if name and name not in existing:
                conn.execute(insert(role_definition).values(name=name, description=str(r.get("description") or "")[:500], is_system=False, is_active=True,
                                                            created_by=get_session().user, created_on=datetime.now(timezone.utc).replace(tzinfo=None)))
                existing.add(name); made.append(name)
    return made


def sync_print_formats(app: str) -> dict:
    hooks = _hooks(app)
    wanted = getattr(hooks, "print_formats", None) or []
    out = {"added": [], "updated": [], "kept": []}
    if not wanted:
        return out
    from . import printing, printing_jinja
    printing.ensure()
    root, now = _root(app), datetime.now(timezone.utc).replace(tzinfo=None)
    for spec in wanted:
        try:
            template = _safe(root, spec["file"]).read_text(encoding="utf-8")
            printing_jinja.validate(template)
            digest = hashlib.sha256(template.encode()).hexdigest()
            rid = "b-" + hashlib.sha1(f"{app}:{spec['doctype']}:{spec['name']}".encode()).hexdigest()[:30]
            t = printing.formats
            with db.transaction() as c:
                row = c.execute(select(t).where(t.c.id == rid)).mappings().first()
                if row is None:
                    c.execute(insert(t).values(id=rid, name=spec["name"], doctype=spec["doctype"], template=template,
                                               settings={"bundled": app, "bundled_hash": digest, "default": bool(spec.get("default"))}, owner="Administrator", created_on=now, modified_on=now))
                    out["added"].append(spec["name"])
                else:
                    st = dict(row["settings"] or {})
                    edited = hashlib.sha256(row["template"].encode()).hexdigest() != st.get("bundled_hash")
                    if edited or st.get("bundled_hash") == digest:
                        out["kept"].append(spec["name"])
                    else:
                        st["bundled_hash"] = digest
                        c.execute(update(t).where(t.c.id == rid).values(template=template, settings=st, modified_on=now)); out["updated"].append(spec["name"])
        except Exception as ex:                                  # a broken format never stops an install
            log.warning("%s: print format %r skipped: %s", app, spec.get("name"), ex); out.setdefault("errors", []).append(f"{spec.get('name')}: {ex}")
    return out


def sync_fixtures(app: str) -> dict:
    hooks = _hooks(app)
    files = getattr(hooks, "fixtures", None) or []
    out = {"created": 0, "present": 0, "errors": []}
    if not files:
        return out
    from . import get_count, new_doc
    from .meta.registry import registry
    from .settings import get_setting, set_setting
    ledger = get_setting("app_content.seeded", {}) or {}
    done = set(ledger.get(app, []))                           # a starter record the company deleted is not brought back
    root = _root(app)
    for rel in files:
        try:
            path = _safe(root, rel)
            if path.stat().st_size > MAX_FIXTURE_BYTES:
                raise ValueError("fixture file is too large")
            blocks = json.loads(path.read_text(encoding="utf-8"))
        except Exception as ex:
            out["errors"].append(f"{rel}: {ex}"); continue
        for block in blocks:
            dt, key = block["doctype"], block.get("key") or "name"
            if not registry.exists(dt):                         # e.g. an ERP master when ERP is not installed
                out["errors"].append(f"{dt}: DocType not installed, skipped"); continue
            for rec in block.get("records", []):
                mark = f"{dt}|{rec.get(key)}"
                if mark in done:
                    out["present"] += 1; continue
                try:
                    if not get_count(dt, {key: rec.get(key)}, ignore_permissions=True):
                        new_doc(dt, **rec).insert(ignore_permissions=True)
                        out["created"] += 1
                    else:
                        out["present"] += 1
                    done.add(mark)
                except Exception as ex:
                    out["errors"].append(f"{dt} {rec.get(key)}: {ex}")
    ledger[app] = sorted(done)
    set_setting("app_content.seeded", ledger)
    return out


def sync_apps(apps) -> dict:
    result = {}
    for app in apps:
        try:
            result[app] = {"roles": sync_roles(app), "print_formats": sync_print_formats(app), "fixtures": sync_fixtures(app)}
            errs = result[app]["fixtures"]["errors"] + result[app]["print_formats"].get("errors", [])
            if errs:
                log.warning("%s: %d starter item(s) skipped: %s", app, len(errs), "; ".join(errs[:5]))
        except Exception as ex:
            log.warning("%s: app content not synced: %s", app, ex); result[app] = {"error": str(ex)}
    return result
