import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from energyone.services.operational_command_centre import build_command_centre
from energyone.services.enterprise_decision_intelligence import rank_enterprise_decisions, build_decision_brief
from energyone.services.enterprise_performance_optimization import compare_periods, optimization_opportunities, build_enterprise_performance_summary

def test_command_centre_cross_domain_snapshot_and_risk_domain():
    result=build_command_centre(domain_metrics={"production":{"status":"Critical","risk_count":2,"kpis":{"rate":10}},"hse":{"status":"Healthy"}},
        alerts=[{"severity":"Critical","title":"HSE event"}],actions=[{"status":"Open","overdue":True}],executions=[{"status":"Blocked"}],
        predictive={"signals":[{"metric":"rate","projected_breach":True}]},generated_at="2026-11-30")
    assert result["domain_count"]==7 and "production" in result["risk_domains"]
    assert result["action_summary"]["open"]==1 and result["execution_status_counts"]["Blocked"]==1

def test_decision_ranking_is_deterministic_and_draft_only():
    signals=[{"signal_id":"S1","domain":"hse","severity":"Critical","impact":2,"urgency":1,"confidence":1},
             {"signal_id":"S2","domain":"production","severity":"High","impact":1,"urgency":.7,"confidence":.8}]
    ranked=rank_enterprise_decisions(signals)
    assert ranked[0]["signal_id"]=="S1" and ranked[0]["execution_enabled"] is False
    assert ranked==rank_enterprise_decisions(signals)

def test_decision_brief_has_authorization_message_and_no_execution():
    brief=build_decision_brief(signals=[{"domain":"maintenance","severity":"High","impact":1,"urgency":.9}],alerts=[{"severity":"Critical"}])
    assert brief["decision_count"]==1 and brief["critical_alerts"]==1 and brief["execution_enabled"] is False

def test_period_comparison_respects_metric_direction():
    out=compare_periods({"availability":95,"downtime":5},{"availability":90,"downtime":8},metric_directions={"availability":"higher_is_better","downtime":"lower_is_better"})
    assert out["availability"]["trend"]=="Improved" and out["downtime"]["trend"]=="Improved"

def test_optimization_opportunities_only_advisory():
    out=optimization_opportunities(metrics={"availability":88,"downtime":12},benchmarks={"availability":95,"downtime":5},metric_directions={"availability":"higher_is_better","downtime":"lower_is_better"})
    assert len(out)==2 and all(x["execution_enabled"] is False for x in out)

def test_performance_summary_finalization_counts():
    result=build_enterprise_performance_summary(current={"kpi":8},previous={"kpi":5},benchmarks={"kpi":10},risk_count=2,action_count=3)
    assert result["improved_metrics"]==1 and result["opportunity_count"]==1 and result["configuration_mutations"] is False
