from datetime import date,timedelta
from decimal import Decimal as D
import pytest
from velora_erp.investments.effective_interest import schedule

def test_cost_and_checkpoint():
    start=date(2025,1,1); end=start+timedelta(days=365); mid=start+timedelta(days=180)
    rate,rows=schedule(start,1020,[(start,20),(end,1100)],checkpoints=[mid])
    assert abs(rate-D('.1'))<D('1e-15')
    assert rows[1]['cash']==0 and rows[1]['date']==mid
    assert sum(r['income'] for r in rows)==100 and rows[-1]['closing']==0
    assert rows[1]['closing']==(D(1000)*D('1.1')**(D(180)/365)).quantize(D('.01'))
    assert schedule(start,1020,[(start,20),(end,1100)])[0]==rate

@pytest.mark.parametrize('cost,flow', [('NaN',100), (100,'Infinity'), (100,'NaN')])
def test_nonfinite(cost,flow):
    with pytest.raises(ValueError): schedule(date(2025,1,1),cost,[(date(2026,1,1),flow)])

def test_outside_checkpoint():
    with pytest.raises(ValueError): schedule(date(2025,1,1),100,[(date(2026,1,1),110)],checkpoints=[date(2027,1,1)])

def test_report_includes_capitalised_cost(tmp_path):
    import velora
    from test_investments_v282 import setup_inv, fd
    from velora.reporting.runner import run_report
    from velora.reporting.service import export_report
    a,_=setup_inv(tmp_path)
    try:
        inv=fd(a,acquisition_costs=2000)
        mid=inv.start_date+timedelta(days=30)
        filters={'investment':inv.name,'measurement_date':str(mid)}
        report=run_report('Investment Effective Interest Schedule',filters)
        assert report.rows[0].values['opening']==inv.principal+2000
        assert sum(r.values['income'] for r in report.rows)==inv.expected_gross_income-2000
        assert report.rows[-1].values['closing']==0
        assert export_report('Investment Effective Interest Schedule',filters)[0][:2]==b'PK'
    finally: velora.shutdown()
