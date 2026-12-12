"""Who may do what: read from the role policy in CareMatrix Settings (never from constants in the rules).

`can("discount.approve")` is true when one of the caller's roles has that capability in Settings > Roles & Approvals, or when the caller is a
System Manager (who can always correct a record). A capability with no rows at all is allowed to nobody but a System Manager: it fails closed.
"""
from __future__ import annotations

from . import host
from .capabilities import CAPABILITIES

ADMIN = "System Manager"


def roles_for(capability: str) -> set[str]:
    if capability not in CAPABILITIES:
        raise KeyError(f"unknown capability {capability!r}")
    rows = host.get_all("Capability Role", {"parent": host.SETTINGS, "capability": capability}, ["role"])
    return {r.role for r in rows if r.role}


def can(capability: str, user: str | None = None) -> bool:
    roles = set(host.get_roles(user))
    if ADMIN in roles or (user is None and host.session.user == "Administrator"):
        return True
    return bool(roles_for(capability) & roles)


def require(capability: str, message: str | None = None, user: str | None = None) -> None:
    if not can(capability, user):
        host.throw(message or f"You are not allowed to: {CAPABILITIES[capability][0].lower()}.", host.PermissionError)


def users_for(capability: str, limit: int | None = None, fallback_admin: bool = True) -> list[str]:
    """The people to tell: everyone holding a role the policy gives this capability; System Managers when the policy names nobody (so an alert is never lost)."""
    users = host.users_with_role(sorted(roles_for(capability)))
    if not users and fallback_admin:
        users = host.users_with_role(ADMIN)
    return users[:limit] if limit else users


def is_system_manager(user: str | None = None) -> bool:
    return ADMIN in set(host.get_roles(user)) or (user in (None, "Administrator") and host.session.user == "Administrator")


def seed(settings_doc) -> int:
    """Fill the table with the starting policy where a capability has no rows yet. Returns rows added; an edited table is never overwritten."""
    have = {r.capability for r in (settings_doc.role_policy or [])}
    added = 0
    for cap, (label, roles) in CAPABILITIES.items():
        if cap in have:
            continue
        for role in roles:
            settings_doc.append("role_policy", {"capability": cap, "role": role, "note": label})
            added += 1
    return added
