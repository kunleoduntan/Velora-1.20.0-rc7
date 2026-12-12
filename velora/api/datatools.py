"""Merge records, system health and the to-do list.

  GET  /api/merge/doctypes                         the DocTypes that can be merged
  GET  /api/merge/duplicates?doctype=&fuzzy=       suggested groups of duplicates
  POST /api/merge/compare   {doctype, names}       side by side
  POST /api/merge/preview   {doctype, keep, merge, fill_blanks}
  POST /api/merge/apply     {doctype, keep, merge, confirm, fill_blanks}
  GET  /api/merge/history?doctype=      POST /api/merge/{id}/undo
  GET  /api/system-health
  GET  /api/todo?which=...   POST /api/todo   PUT /api/todo/{id}   DELETE /api/todo/{id}   POST /api/todo/bulk {ids, action, value}
"""
from __future__ import annotations

from fastapi import Body, FastAPI, Request


def _flag(v) -> bool:
    return str(v).lower() in ("1", "true", "yes", "on")


def install_datatools_routes(app: FastAPI, scope, run):
    from .. import health, merge, todo

    @app.get("/api/merge/doctypes")
    def m_doctypes(request: Request):
        return run(request, merge.mergeable_doctypes)

    @app.get("/api/merge/duplicates")
    def m_dups(request: Request, doctype: str, fuzzy: str = "1"):
        return run(request, lambda: merge.find_duplicates(doctype, fuzzy=_flag(fuzzy)))

    @app.post("/api/merge/compare")
    def m_compare(request: Request, body: dict = Body(...)):
        return run(request, lambda: merge.compare(body.get("doctype", ""), list(body.get("names") or [])))

    @app.post("/api/merge/preview")
    def m_preview(request: Request, body: dict = Body(...)):
        return run(request, lambda: merge.preview(body.get("doctype", ""), body.get("keep", ""), list(body.get("merge") or []), body.get("fill_blanks", True) is not False))

    @app.post("/api/merge/apply")
    def m_apply(request: Request, body: dict = Body(...)):
        return run(request, lambda: merge.apply(body.get("doctype", ""), body.get("keep", ""), list(body.get("merge") or []), confirm=body.get("confirm", ""), fill_blanks=body.get("fill_blanks", True) is not False))

    @app.get("/api/merge/history")
    def m_history(request: Request, doctype: str = ""):
        return run(request, lambda: merge.history(doctype or None))

    @app.post("/api/merge/{log_id}/undo")
    def m_undo(request: Request, log_id: str):
        return run(request, lambda: merge.undo(log_id))

    @app.get("/api/system-health")
    def system_health(request: Request):
        return run(request, health.run)

    @app.get("/api/todo")
    def t_list(request: Request, which: str = "mine", search: str = "", tag: str = "", priority: str = "", assignee: str = "", ref_doctype: str = "", ref_name: str = ""):
        return run(request, lambda: todo.listing(which, search, tag, priority, assignee, ref_doctype, ref_name))

    @app.post("/api/todo")
    def t_create(request: Request, body: dict = Body(...)):
        return run(request, lambda: todo.create(body))

    @app.post("/api/todo/bulk")
    def t_bulk(request: Request, body: dict = Body(...)):
        return run(request, lambda: todo.bulk(list(body.get("ids") or []), body.get("action", ""), body.get("value")))

    @app.put("/api/todo/{tid}")
    def t_update(request: Request, tid: str, body: dict = Body(...)):
        return run(request, lambda: todo.update_(tid, body))

    @app.delete("/api/todo/{tid}")
    def t_delete(request: Request, tid: str):
        return run(request, lambda: todo.remove(tid))
