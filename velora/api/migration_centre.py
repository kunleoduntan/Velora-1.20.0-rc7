"""Migration Package Centre endpoints (see velora/migration_centre.py).

  GET  /api/migration-centre/catalogue      the apps, their modules and DocTypes (kind, columns, links) the Centre page lists
  POST /api/migration-centre/package        {apps: [...], doctypes: [...], samples: 5, format: xlsx|csv, masters_only: true, standard_sets: true} -> one ZIP download
"""
from __future__ import annotations

from fastapi import Body, FastAPI, Request
from fastapi.responses import Response
from starlette.concurrency import run_in_threadpool

from .. import migration_centre as mc
from ..exceptions import ValidationError


def install_migration_centre_routes(app: FastAPI, scope, run):
    @app.get("/api/migration-centre/catalogue")
    def catalogue(request: Request):
        with scope(request):
            return {"data": mc.catalogue()}

    @app.post("/api/migration-centre/package")
    async def package(request: Request, body: dict = Body(...)):
        apps = body.get("apps") or []
        doctypes = body.get("doctypes") or []
        if not isinstance(apps, list) or not isinstance(doctypes, list) or not all(isinstance(x, str) for x in apps + doctypes):
            raise ValidationError("apps and doctypes must be lists of names")

        def build():
            with scope(request):
                return mc.build_package(apps, doctypes, body.get("samples", mc.SAMPLES_DEFAULT), body.get("format", "xlsx"), bool(body.get("masters_only", True)), bool(body.get("standard_sets", True)))
        data, name, manifest = await run_in_threadpool(build)
        return Response(data, media_type="application/zip", headers={
            "Content-Disposition": f'attachment; filename="{name}"', "Access-Control-Expose-Headers": "Content-Disposition, X-Package-Files, X-Package-Skipped",
            "X-Package-Files": str(len(manifest["files"])), "X-Package-Skipped": str(len(manifest["skipped"]))})
