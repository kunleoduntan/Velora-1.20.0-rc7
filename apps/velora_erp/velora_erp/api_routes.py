"""One entry point that installs every VeloraERP HTTP route group (hook ``api_routes_provider`` and the entry point)."""


def install_routes(app, scope, run):
    from velora_erp import portal_service
    from velora_erp.finance import bank_reconciliation_api, batch_picker_api, budget_planner_api, consolidation_api, controls_check_api, portal_admin_api
    bank_reconciliation_api.install_routes(app, scope, run)
    budget_planner_api.install_routes(app, scope, run)
    portal_admin_api.install_routes(app, scope, run)
    controls_check_api.install_routes(app, scope, run)
    consolidation_api.install_routes(app, scope, run)
    batch_picker_api.install_routes(app, scope, run)
    from velora_erp.investments import api as investment_api
    investment_api.install_investment_routes(app, run)
    from velora_erp.support import api as support_api
    support_api.install_support_routes(app, run)
    from velora_erp.engagement import api as engagement_api
    engagement_api.install_engagement_routes(app, run)
    from velora_erp.tax import api as tax_api
    tax_api.install_routes(app, run)
    from velora_erp.treasury import api as treasury_api
    treasury_api.install_routes(app, run)
    portal_service.register()
    from fastapi import Body, Request

    @app.get("/api/erp/financial-control/summary")
    def financial_control_summary(request: Request):
        from velora_erp.finance.reconciliation_history import summary
        return run(request, summary)

    @app.post("/api/erp/financial-control/run")
    def financial_control_run(request: Request):
        from velora_erp.finance.reconciliation_history import capture_now, summary
        def go():
            snapshot = capture_now()
            return {**summary(), "captured": snapshot.name}
        return run(request, go)

    # Fixed asset depreciation: find due assets by category/location, and draft runs in batches.
    @app.post("/api/erp/depreciation/eligible")
    def depreciation_eligible(request: Request, body: dict = Body(default={})):
        from velora_erp.finance import depreciation_populate as dp
        def go():
            r = dp.eligible(body.get("depreciation_book"), body.get("period_start"), body.get("period_end"), body.get("filters"), body.get("exclude_run"))
            if not body.get("with_names"): r.pop("assets")
            return r
        return run(request, go)

    @app.post("/api/erp/depreciation/create-runs")
    def depreciation_create_runs(request: Request, body: dict = Body(default={})):
        from velora_erp.finance import depreciation_populate as dp
        return run(request, lambda: dp.create_runs(body.get("depreciation_book"), body.get("period_start"), body.get("period_end"), body.get("posting_date"), body.get("filters"), body.get("batch_size") or 500))

    # Standard chart of accounts tools: administrator only (the server checks the role on every call).
    @app.get("/api/erp/standard-chart/status")
    def standard_chart_status(request: Request):
        from velora_erp.finance import standard_chart as sc
        return run(request, sc.status)

    @app.get("/api/erp/standard-chart/compare")
    def standard_chart_compare(request: Request):
        from velora_erp.finance import standard_chart as sc
        return run(request, sc.compare)

    @app.post("/api/erp/standard-chart/realign")
    def standard_chart_realign(request: Request, body: dict = Body(default={})):
        from velora_erp.finance import standard_chart as sc
        return run(request, lambda: sc.realign(apply=bool(body.get("apply")), mode=str(body.get("mode") or "align")))

    @app.post("/api/erp/standard-chart/reset")
    def standard_chart_reset(request: Request, body: dict = Body(default={})):
        from velora_erp.finance import standard_chart as sc
        return run(request, lambda: sc.reset(confirm=str(body.get("confirm") or ""), apply=bool(body.get("apply"))))

    # Industry chart-of-accounts packs from the specialised apps: System Manager only, add-only, applied from settings, never on install.
    @app.get("/api/erp/chart-packs")
    def chart_packs_list(request: Request):
        from velora_erp.finance import chart_packs as cp
        return run(request, cp.list_packs)

    @app.get("/api/erp/chart-packs/{pack_id}")
    def chart_packs_preview(request: Request, pack_id: str):
        from velora_erp.finance import chart_packs as cp
        return run(request, lambda: cp.preview(pack_id))

    @app.post("/api/erp/chart-packs/{pack_id}/apply")
    def chart_packs_apply(request: Request, pack_id: str, body: dict = Body(default={})):
        from velora_erp.finance import chart_packs as cp
        return run(request, lambda: cp.apply(pack_id, confirm=bool(body.get("confirm"))))

    @app.post("/api/erp/calculation-preview/{kind}")
    def calculation_preview(kind: str, request: Request, body: dict = Body(...)):
        from velora_erp.finance.calculation_preview import preview
        return run(request, lambda: preview(kind, body))

    @app.post("/api/erp/internal-transfer/counterpart")
    def transfer_counterpart(request: Request, body: dict = Body(...)):
        from velora_erp.finance.internal_transfers import counterpart
        return run(request, lambda: counterpart(body.get("doctype"), body.get("name")))

    @app.get("/api/stock/reconciliation-preview")
    def reconciliation_preview(request: Request, item_code: str, warehouse: str, batch: str = "", serial_number: str = ""):
        from velora_erp.finance.inventory.reconciliation_preview import preview
        return run(request, lambda: preview(item_code, warehouse, batch or None, serial_number or None))

    @app.get("/api/entry-preview/{doctype}/{name}")
    def entry_preview(doctype: str, name: str, request: Request):
        from velora_erp.finance.entry_preview import preview_entries
        return run(request, lambda: preview_entries(doctype, name))

    @app.post("/api/inventory/reorder-requests")
    def create_inventory_reorder_requests(request: Request, body: dict = Body(default={})):
        from velora_erp.finance.inventory.requests import create_reorder_requests
        return run(request, lambda: {"requests": create_reorder_requests((body or {}).get("warehouse"))})

    @app.post("/api/cycle-count/{name}/generate")
    def cycle_count_generate(name: str, request: Request):
        def go():
            from velora import get_doc
            doc = get_doc("Cycle Count", name)
            return {"count": doc.generate_sheet()}
        return run(request, go)

    @app.post("/api/cycle-count/{name}/post")
    def cycle_count_post(name: str, request: Request):
        def go():
            from velora import get_doc
            doc = get_doc("Cycle Count", name)
            return {"stock_reconciliation": doc.post_count()}
        return run(request, go)
