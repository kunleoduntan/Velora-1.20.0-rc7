from decimal import Decimal as D
import pytest
from velora_governmentone.budget_position import Position

def base():
    return Position().apply('appropriate',D('100')).apply('release_authority',D('80')).apply('release_cash',D('50'))

def test_stage_transition():
    p=base().apply('commit',D('60')).apply('obligate',D('40')).apply('pay',D('30'))
    assert (p.committed,p.obligated,p.paid,p.consumed,p.available)==(D('20'),D('10'),D('30'),D('60'),D('20'))
    assert p.apply('release_commitment',D('10')).available==D('30')

@pytest.mark.parametrize('action,value',[('commit','81'),('release_authority','21'),('release_cash','51'),('reduce','21'),('obligate','1'),('pay','1'),('commit','0.001'),('commit','NaN')])
def test_reject(action,value):
    with pytest.raises(ValueError): base().apply(action,D(value))

def test_cash_limit():
    p=base().apply('commit',D('70')).apply('obligate',D('70'))
    with pytest.raises(ValueError): p.apply('pay',D('51'))
    assert p.apply('pay',D('50')).obligated==D('20')
