"""Industry chart-of-accounts packs shipped by the specialised apps (NexEstate, SchoolOne, CareMatrix ...).

A pack is a small tree of accounts for one business. It is NEVER applied when an app is installed: the administrator opens
Finance Settings, previews the pack and applies it on purpose. That keeps installation free of accounting side effects.

Safety rules, enforced here on the server:
  * System Manager only.
  * Add-only. An account that already exists (same code) is left exactly as it is; a code that is taken by a different account is reported
    as a conflict and skipped. Nothing is edited, re-coded, merged or deleted.
  * Parents are standard-chart accounts or accounts of the same pack. If a standard parent is missing in this company the account is
    reported as 'blocked' instead of being parked somewhere wrong.
  * Preview and apply use the same plan, so what you saw is what gets created.
"""
from __future__ import annotations

import importlib
import json
import logging
from datetime import datetime, timezone
from pathlib import Path

from velora import get_list, new_doc
from velora.exceptions import ValidationError
from velora.settings import get_setting, set_setting

from .standard_chart import _code, require_admin

log = logging.getLogger(__name__)
LEDGER_KEY = "erp.chart_packs.applied"


def _installed_apps() -> list[str]:
    from velora import site as site_mod
    return list(site_mod.current().installed_apps())


def _packs() -> dict:
    out = {}
    for app in _installed_apps():
        try:
            hooks = importlib.import_module(f"{app}.hooks")
            root = Path(importlib.import_module(app).__file__).resolve().parent
        except ModuleNotFoundError:
            continue
        for rel in getattr(hooks, "erp_chart_packs", None) or []:
            p = (root / rel).resolve()
            if root not in p.parents or p.suffix != ".json":
                continue
            data = json.loads(p.read_text(encoding="utf-8"))
            data["app"] = app
            out[data["id"]] = data
    return out


def _accounts() -> dict:
    rows = get_list("Account", fields=["name", "account_code", "account_name", "is_group"], limit=100000, ignore_permissions=True)
    return {_code(r["account_code"]): r for r in rows}


def _standard_by_code() -> dict:
    try:
        from .standard_chart import standard
        return {_code(d["account_code"]): d for d in standard().get("Account", []) if d.get("account_code")}
    except Exception:  # noqa: BLE001 - without the standard chart there is simply nothing to repair from
        return {}


def _plan(pack: dict) -> list[dict]:
    """New accounts, plus (instead of 'blocked') any standard-chart ancestor this company is missing: the pack's parent is rebuilt from the
    standard chart, ancestors first, so a damaged or partly loaded chart no longer stops an industry pack."""
    have, ours, plan = _accounts(), {}, []
    std = _standard_by_code()
    healed: dict[str, dict] = {}

    def heal(code: str) -> bool:
        """True when `code` exists or can be created from the standard chart (adding its missing ancestors to the plan, parents first)."""
        if code in have or code in ours: return True
        d = std.get(code)
        if not d: return False
        parent = _code(d.get("parent_account", "")) if d.get("parent_account") else ""
        if parent and not heal(parent): return False
        row = {"code": d["account_code"], "name": d["account_name"], "parent": d.get("parent_account", ""), "type": d.get("account_type", ""),
               "is_group": bool(d.get("is_group")), "group": d.get("account_group", ""), "status": "new", "detail": "Standard account this company was missing; created so the pack can attach to it", "repaired": True}
        healed[code] = row; ours[code] = True; plan.append(row)
        return True

    for a in pack["accounts"]:
        code = _code(a["code"]); parent = _code(a["parent"])
        row = {"code": a["code"], "name": a["name"], "parent": a["parent"], "type": a["type"], "is_group": bool(a["is_group"]), "group": a["group"]}
        cur = have.get(code)
        if cur is not None:
            row["status"] = "exists" if _code(cur["account_name"]) == _code(a["name"]) else "conflict"
            row["detail"] = "" if row["status"] == "exists" else f"Code {a['code']} is already used by '{cur['account_name']}'"
        elif parent not in have and parent not in ours and not heal(parent):
            row["status"], row["detail"] = "blocked", f"Parent account {a['parent']} is neither in this company's chart nor in the standard chart"
        else:
            row["status"] = "new"
        if row["status"] in ("new", "exists"):
            ours[code] = True
        plan.append(row)
    return plan


def _make_heading(parent: str | None):
    """A parent that is not a heading yet becomes one when nothing has been posted to it."""
    if not parent: return
    from velora import get_doc
    try:
        p = get_doc("Account", parent, ignore_permissions=True)
    except Exception:  # noqa: BLE001
        return
    if not p.get("is_group") and not get_list("Account Ledger Record", filters={"account": parent}, fields=["name"], limit=1, ignore_permissions=True):
        p.is_group = 1
        p.save(ignore_permissions=True)


def _summary(plan):
    s = {"new": 0, "exists": 0, "conflict": 0, "blocked": 0}
    for r in plan:
        s[r["status"]] += 1
    return s


def list_packs() -> dict:
    require_admin()
    applied = get_setting(LEDGER_KEY, {}) or {}
    cards = []
    for pid, p in sorted(_packs().items(), key=lambda kv: kv[1]["title"]):
        s = _summary(_plan(p))
        cards.append({"id": pid, "app": p["app"], "title": p["title"], "description": p.get("description", ""), "accounts": len(p["accounts"]), "summary": s,
                      "applied_on": (applied.get(pid) or {}).get("on"), "complete": s["new"] == 0 and s["blocked"] == 0 and s["conflict"] == 0})
    return {"packs": cards, "has_chart": bool(_accounts())}


def preview(pack_id: str) -> dict:
    require_admin()
    p = _packs().get(pack_id)
    if not p:
        raise ValidationError(f"There is no chart pack '{pack_id}' among the installed apps")
    plan = _plan(p)
    return {"id": pack_id, "title": p["title"], "description": p.get("description", ""), "accounts": plan, "summary": _summary(plan)}


def apply(pack_id: str, confirm: bool = False) -> dict:
    require_admin()
    if not confirm:
        raise ValidationError("Tick the confirmation to apply this pack")
    p = _packs().get(pack_id)
    if not p:
        raise ValidationError(f"There is no chart pack '{pack_id}' among the installed apps")
    if not _accounts():
        raise ValidationError("This company has no chart of accounts yet. Load the standard chart first (Standard Chart tools), then apply an industry pack.")
    plan = _plan(p)
    from velora import db
    created, failed = [], []
    names = {k: v["name"] for k, v in _accounts().items()}
    with db.transaction():
        for row in plan:
            if row["status"] != "new":
                continue
            try:
                _make_heading(names.get(_code(row["parent"])))
                doc = new_doc("Account", account_code=row["code"], account_name=row["name"], account_group=row["group"], is_group=1 if row["is_group"] else 0,
                              parent_account=names.get(_code(row["parent"])), account_type=row["type"]).insert(ignore_permissions=True)
                names[_code(row["code"])] = doc.name
                created.append(row["code"])
            except Exception as ex:  # noqa: BLE001 - report it, keep the rest of the pack
                failed.append({"code": row["code"], "name": row["name"], "reason": str(ex)})
    ledger = get_setting(LEDGER_KEY, {}) or {}
    ledger[pack_id] = {"on": datetime.now(timezone.utc).isoformat(timespec="seconds"), "created": len(created)}
    set_setting(LEDGER_KEY, ledger)
    return {"id": pack_id, "created": len(created), "repaired": sum(1 for r in plan if r.get("repaired") and r["status"] == "new"), "failed": failed, "after": _summary(_plan(p)), "preview": preview(pack_id)}
