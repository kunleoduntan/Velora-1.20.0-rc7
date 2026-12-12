"""Install and migrate: roles, the settings document and its starting role policy, reference data."""
from __future__ import annotations

import logging

from . import host, policy
from .capabilities import ROLES

log = logging.getLogger("carematrix")


def ensure_roles():
    from velora.controlplane.role_admin import RoleAdministration
    from velora.permissions import get_session
    return RoleAdministration.ensure_company_roles(get_session(), ROLES)


def ensure_settings():
    doc = host.settings_doc()
    if policy.seed(doc):
        doc.save(ignore_permissions=True)
    return doc


def after_install():
    ensure_roles()
    ensure_settings()
    try:
        from .reference import seed_all
        seed_all()
    except Exception:  # noqa: BLE001
        log.exception("CareMatrix: could not load reference data")
    _folio_protection()
    _print_formats()
    from .workspaces import ensure_workspaces
    ensure_workspaces()


def _print_formats():
    try:
        from .print_setup import install_formats
        install_formats()
    except Exception:  # noqa: BLE001
        log.exception("CareMatrix: could not install the print formats")


def _folio_protection():
    try:
        from . import folio_security
        folio_security.tag_existing()
        folio_security.sync_policies()
    except Exception:  # noqa: BLE001
        log.exception("CareMatrix: could not apply the health folio protection")
        raise


def after_migrate():
    ensure_roles()
    ensure_settings()
    _folio_protection()
    _print_formats()
    from .workspaces import ensure_workspaces
    ensure_workspaces()
