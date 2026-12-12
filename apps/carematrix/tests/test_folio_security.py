"""Who can list the health folio is decided by Velora row policies that CareMatrix keeps in step with its own capability table."""
from datetime import date, datetime, timedelta
from carematrix import folio_security, host
from carematrix.utils import folio
from velora import new_doc, get_list, get_doc
from tests.conftest import as_user

T = date.today()


def _patient(first):
    return new_doc("Healthcare Patient", first_name=first, last_name="Test", gender="Female", date_of_birth=date(1990, 1, 1), registration_date=T, mobile="08030000000").insert(ignore_permissions=True).name


def _event(patient, n, sensitivity="Normal"):
    return folio.upsert_event({"patient": patient, "event_datetime": datetime.now(), "event_type": "Visit", "title": f"Visit {n}", "event_key": f"T|{patient}|{n}", "sensitivity": sensitivity,
                               "sensitive_category": "Reproductive" if sensitivity == "Sensitive" else None, "status": "Active"})


def _grant(user, patient, scope="Folio"):
    host.flags.carematrix_folio_write = True            # Folio Access rows are written by the system only
    new_doc("Folio Access", user=user, patient=patient, scope=scope, basis="Reason Given", reason="Covering the ward overnight", accessed_at=datetime.now(), expires_at=datetime.now() + timedelta(days=1)).insert(ignore_permissions=True)
    host.flags.carematrix_folio_write = False


def _seen(user, role):
    with as_user(user, role):
        return {r["title"] for r in get_list("Patient Health Event", fields=["title"], limit=100)}


def test_folio_is_scoped_by_grant_and_sensitivity(site):
    a, b = _patient("Ada"), _patient("Bola")
    _event(a, 1); _event(a, 2, "Sensitive"); _event(b, 3)
    folio_security.sync_policies()
    assert _seen("nobody@x.test", "Doctor") == set()                          # a doctor with no relationship and no grant sees nothing
    _grant("doc@x.test", a)
    assert _seen("doc@x.test", "Doctor") == {"Visit 1"}                       # the granted patient's normal entries only
    _grant("doc@x.test", a, "Sensitive")
    assert _seen("doc@x.test", "Doctor") == {"Visit 1", "Visit 2"}            # a Sensitive grant opens the sensitive entry too


def test_custodian_role_comes_from_the_capability_table(site):
    a, b = _patient("Ada"), _patient("Bola")
    _event(a, 1); _event(b, 3); _event(a, 2, "Sensitive")
    s = get_doc("CareMatrix Settings", "CareMatrix Settings")
    s.append("role_policy", {"capability": "folio.custodian", "role": "Medical Records Officer"})
    s.save(ignore_permissions=True)                                           # saving settings re-applies the policies
    assert _seen("mro@x.test", "Medical Records Officer") == {"Visit 1", "Visit 3"}   # every normal entry, never a sensitive one without a grant
    assert _seen("nurse@x.test", "Nurse") == set()


def test_a_hospital_edited_policy_is_never_overwritten(site):
    from velora import db
    from velora.db.system import row_policy
    from sqlalchemy import update
    with db.transaction() as c:
        folio_security.sync_policies()
        c.execute(update(row_policy).where(row_policy.c.role == "Doctor", row_policy.c.doctype == "Patient Health Event").values(conditions=[{"field": "patient", "operator": "eq", "value": "X"}]))
    folio_security.sync_policies()
    with db.transaction() as c:
        got = c.execute(row_policy.select().where(row_policy.c.role == "Doctor", row_policy.c.doctype == "Patient Health Event")).mappings().first()
    assert got["conditions"] == [{"field": "patient", "operator": "eq", "value": "X"}]


def test_folio_page_renders_escaped_and_is_refused_without_a_basis(site):
    from carematrix import folio_page, api_routes
    html = folio_page.render({"access": "grant", "total": 1, "hidden_sensitive": 2, "events": [{"title": "<script>alert(1)</script>", "event_datetime": "2026-01-01", "event_type": "Visit", "summary": "ok", "sensitivity": "Normal"}],
                              "problems": [], "medications": [], "recommendations": []}, "Ada <b>", "P-1")
    assert "<script>" not in html and "&lt;script&gt;" in html and "2 sensitive entries are withheld" in html
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    app = FastAPI()
    api_routes.install_routes(app, None, lambda request, fn: {"data": fn()})
    a = _patient("Ada")
    with as_user("nobody@x.test", "Doctor"):
        r = TestClient(app, raise_server_exceptions=False).get(f"/api/carematrix/folio/{a}/page")
    assert r.status_code >= 400                                              # a doctor with no relationship and no grant is refused
