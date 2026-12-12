"""CareMatrix's HTTP surface (hook `api_routes_provider`).

  POST /api/carematrix/call/<module>.<function>            body = keyword arguments       a module-level function marked @host.whitelist()
  POST /api/carematrix/doc/<DocType>/<name>/<method>       body = keyword arguments       a document method marked @host.whitelist() (a form button)

Both run inside Velora's request scope and transaction, so the signed-in user's permissions, errors and auditing behave as everywhere else. Only functions that were
marked can be reached; each one checks permission itself (tests/test_api.py enforces that), so this layer adds no authority of its own.
A function marked allow_guest is NOT reachable here: the one public page (certificate verification) is a Velora portal action, see `carematrix.public`.
"""
from __future__ import annotations

from fastapi import Body, Request
from fastapi.responses import HTMLResponse

from velora import get_doc
from velora.exceptions import DoesNotExistError, PermissionDenied


def _kwargs(body):
    body = body or {}
    if not isinstance(body, dict):
        raise PermissionDenied("The request body must be a JSON object of keyword arguments.")
    return {k: v for k, v in body.items() if not str(k).startswith("_")}


def install_routes(app, scope, run):
    from carematrix import host
    from carematrix import api
    api.load_all()
    from carematrix import public
    public.register()

    @app.post("/api/carematrix/call/{function}")
    def call(function: str, request: Request, body: dict = Body(default={})):
        def go():
            fn = host.whitelisted.get(function)
            if fn is None or fn.__carematrix_doc_method__ or fn.__carematrix_public__:
                raise DoesNotExistError(f"No such CareMatrix function: {function}")
            return fn(**_kwargs(body))
        return run(request, go)

    @app.post("/api/carematrix/doc/{doctype}/{name}/{method}")
    def doc_method(doctype: str, name: str, method: str, request: Request, body: dict = Body(default={})):
        def go():
            if method.startswith("_"):
                raise DoesNotExistError(f"No such method: {method}")
            doc = get_doc(doctype, name)
            host.has_permission(doctype,"read",doc,throw=True)
            fn = getattr(type(doc), method, None)
            if fn is None or not getattr(fn, "__carematrix_whitelisted__", False) or not fn.__carematrix_doc_method__ or fn.__carematrix_public__:
                raise DoesNotExistError(f"No such method on {doctype}: {method}")
            return getattr(doc, method)(**_kwargs(body))
        return run(request, go)

    @app.get("/api/carematrix/folio/{patient}/page")
    def folio_page(patient: str, request: Request):
        """The folio as a printable page. get_folio decides whether the caller may open it; the answer is never cached."""
        def go():
            from carematrix import folio_page as fp, host as h
            from carematrix.utils import folio
            data = folio.get_folio(patient, page_length=200)
            name = h.db.get_value("Healthcare Patient", patient, "patient_name")
            return fp.render(data, name or patient, patient)
        html = run(request, go)["data"]
        return HTMLResponse(html, headers={"Cache-Control": "no-store", "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'", "X-Content-Type-Options": "nosniff"})
