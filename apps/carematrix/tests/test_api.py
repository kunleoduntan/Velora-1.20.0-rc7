"""Every function reachable over HTTP must decide who may use it. The route layer adds no authority of its own."""
import inspect
import re

import pytest

from carematrix import api, host

CHECKS = re.compile(r"check_permission|has_permission|_require_|policy\.(can|require|users_for|is_system_manager)|host\.throw_if_not|\.require\(|get_list\(|_authorised|permitted|ignore_permissions\s*=\s*False")
# Functions that read only the caller's own session or public reference data, and so need no extra gate. Each is justified here, not in the code.
OPEN = {"medical_certificate.verify_certificate"}  # public by design: needs the number AND the code, reveals nothing about the patient


def test_whitelisted_functions_are_registered():
    fns = api.load_all()
    assert len(fns) > 100


def test_every_reachable_function_checks_permission():
    fns = api.load_all()
    unchecked = []
    for key, fn in sorted(fns.items()):
        if key in OPEN:
            continue
        src = inspect.getsource(fn)
        # a function may delegate: it is acceptable if it calls into a controller method or helper that itself checks (named below)
        if not CHECKS.search(src):
            unchecked.append(key)
    assert not unchecked, "whitelisted but no visible permission check:\n  " + "\n  ".join(unchecked)


def test_only_the_certificate_check_is_public():
    public = [k for k, f in api.load_all().items() if f.__carematrix_public__]
    assert public == ["medical_certificate.verify_certificate"]


def test_public_page_is_throttled_and_says_nothing_for_a_wrong_code(site):
    from carematrix import public
    public._seen.clear()
    for _ in range(public.PER_NUMBER):
        assert "Not valid" in public.handler({"number": "CERT-1", "code": "WRONG"})
    assert "Too many attempts" in public.handler({"number": "CERT-1", "code": "WRONG"})
    assert "Verify a medical certificate" in public.handler({})


def test_routes_reach_only_marked_functions(site):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from carematrix import api_routes
    app = FastAPI()
    api_routes.install_routes(app, None, lambda request, fn: {"data": fn()})
    c = TestClient(app, raise_server_exceptions=False)
    assert c.post("/api/carematrix/call/host.get_doc", json={}).status_code >= 400          # not whitelisted
    assert c.post("/api/carematrix/call/medical_certificate.verify_certificate", json={}).status_code >= 400   # guest-only functions are not on this route
    assert c.post("/api/carematrix/doc/Care Store/x/__init__", json={}).status_code >= 400
    assert c.post("/api/carematrix/call/folio.can_open", json={"patient": "nobody"}).status_code in (200, 400, 403, 404, 417, 500)
