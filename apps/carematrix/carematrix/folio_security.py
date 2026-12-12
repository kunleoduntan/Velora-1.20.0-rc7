"""Row-level protection of the health folio on Velora's record policies.

A Patient Health Event carries an `access_tag`: the patient's id, or `<patient>#S` for a Sensitive entry. A signed-in user may list the entries whose tag is in
the record scope `folio_access_tags` (carematrix.scopes): patients they are treating, and patients they hold a current Folio Access grant for; `#S` tags only
through a current Sensitive grant. Roles mapped to the `folio.custodian` capability in CareMatrix Settings see every Normal entry. Both rules are ordinary Velora row
policies, written by `sync_policies()` from that capability table, so a change of mapping re-applies them. The whitelisted folio API applies the same rules again.
"""
from __future__ import annotations

import json

from . import host, policy
from .utils import folio

DOCTYPE, PERM = "Patient Health Event", "read"
SCOPED = [{"field": "access_tag", "operator": "in_scope", "value": "folio_access_tags"}]
CUSTODIAN = [{"field": "sensitivity", "operator": "eq", "value": "Normal"}]
EXEMPT = {"System Manager"}


def tag_for(patient, sensitivity):
    return f"{patient}#S" if sensitivity == "Sensitive" else patient


def on_source_delete(doc, method=None):
    """doc_events hook for before_delete (Velora passes only the document): the deleted source's folio entry is marked Cancelled. Never raises."""
    try:
        if doc.doctype in folio.SOURCES:
            folio.mark_cancelled(doc.doctype, doc.name)
    except Exception:  # noqa: BLE001 - the folio must not be able to stop clinical work
        host.log_error(title=f"Health folio: delete of {getattr(doc, 'doctype', '?')} {getattr(doc, 'name', '?')}")


def _readers():
    meta = host.registry.get(DOCTYPE)
    return {p.role for p in meta.permissions if p.allows(PERM)} - EXEMPT


def sync_policies(doc=None, method=None):
    """Give every role that can read the folio the right row policy. A policy a hospital changed by hand is never overwritten."""
    from velora import db
    from velora.db.system import row_policy
    from sqlalchemy import and_, delete, insert, select
    custodians = policy.roles_for("folio.custodian")
    try:
        with db.transaction() as c:
            for role in sorted(_readers()):
                want = CUSTODIAN if role in custodians else SCOPED
                old = c.execute(select(row_policy.c.conditions).where(and_(row_policy.c.role == role, row_policy.c.doctype == DOCTYPE, row_policy.c.permission == PERM))).first()
                if old is not None:
                    have = old[0] if not isinstance(old[0], str) else json.loads(old[0])
                    if have not in (SCOPED, CUSTODIAN):
                        continue                      # the hospital's own rule
                    if have == want:
                        continue
                    c.execute(delete(row_policy).where(and_(row_policy.c.role == role, row_policy.c.doctype == DOCTYPE, row_policy.c.permission == PERM)))
                c.execute(insert(row_policy).values(role=role, doctype=DOCTYPE, permission=PERM, conditions=want, is_active=True, updated_by="carematrix", updated_on=host.now_datetime()))
    except Exception:  # noqa: BLE001 - a site without the policy tables (a fresh test site) simply has nothing to protect yet
        host.log_error(title="CareMatrix: could not apply the health folio row policies")
        raise


def tag_existing():
    """Give entries written before access tags existed their tag. Safe to run again."""
    n = 0
    for r in host.get_all(DOCTYPE, filters={"access_tag": ["is", "not set"]}, fields=["name", "patient", "sensitivity"]):
        host.db.set_value(DOCTYPE, r.name, "access_tag", tag_for(r.patient, r.sensitivity), update_modified=False)
        n += 1
    return n
