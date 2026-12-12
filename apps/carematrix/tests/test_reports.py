"""The three HMO reports load, accept their filters and compute from claims and authorisations."""
from datetime import date
from velora.meta.registry import registry
from carematrix.carematrix.report.hmo_receivables_ageing import hmo_receivables_ageing as ageing
from carematrix.carematrix.report.hmo_denial_analysis import hmo_denial_analysis as denial
from carematrix.carematrix.report.hmo_authorization_turnaround import hmo_authorization_turnaround as turnaround


def test_reports_are_registered(site):
    names = {r.name for r in registry.reports()}
    assert {"HMO Authorization Turnaround", "HMO Denial Analysis", "HMO Receivables Ageing"} <= names


def test_reports_run_on_an_empty_site(site):
    for mod in (ageing, denial, turnaround):
        out = mod.execute({"from_date": date(2026, 1, 1), "to_date": date(2026, 12, 31)}).to_dict()
        assert out["columns"] and out["rows"] is not None


def test_reports_compute_from_rows(site, monkeypatch):
    from datetime import timedelta
    from carematrix import host
    T = date.today()
    claims = [host._dict(insurance_company="AXA", claim_status="Submitted", total_billed_amount=1000, outstanding_amount=0, submitted_date=T - timedelta(days=45), claim_date=T),
              host._dict(insurance_company="AXA", claim_status="Approved", total_billed_amount=500, outstanding_amount=200, submitted_date=T - timedelta(days=100), claim_date=T),
              host._dict(insurance_company="Hygeia", claim_status="Submitted", total_billed_amount=300, outstanding_amount=0, submitted_date=T - timedelta(days=5), claim_date=T)]
    monkeypatch.setattr(host, "get_list", lambda *a, **k: claims)
    out = ageing.execute({}).to_dict()
    axa = next(r for r in out["rows"] if r["values"].get("hmo") == "AXA")["values"]
    assert axa["31-60"] == 1000 and axa["Over 90"] == 200 and axa["total"] == 1200
    total = out["rows"][-1]["values"]
    assert total["total"] == 1500
    denied = [host._dict(insurance_company="AXA", denial_reason_link=None, total_billed_amount=1000, total_denied_amount=250)]
    monkeypatch.setattr(host, "get_list", lambda *a, **k: denied)
    d = denial.execute({}).to_dict()["rows"][0]["values"]
    assert d["denied"] == 250 and d["percent_of_billed"] == 25.0 and d["category"] == "Not categorised"
