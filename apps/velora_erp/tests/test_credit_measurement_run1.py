from datetime import date
from decimal import Decimal as D
import pytest
from velora_erp.investments.credit_measurement import asset_modification, investment_ecl

START=date(2025,1,1)
END=date(2026,1,1)

def test_modification_loss_and_gain():
    for cash, gain in [(990,-100),(1210,100)]:
        result=asset_modification(START,'.1',1000,[(END,cash)],derecognition=False,evidence_reference='contract amendment')
        assert result['modification_gain_loss']==gain

def test_modification_requires_decision():
    with pytest.raises(ValueError):
        asset_modification(START,'.1',1000,[(END,990)],derecognition=True,evidence_reference='contract')

def test_weighted_discounted_shortfall():
    assert investment_ecl(START,'.1',[(END,1100)],[(D('.8'),[(END,1100)]),(D('.2'),[(END,550)])],evidence_reference='approved scenarios')==100

@pytest.mark.parametrize('weights', [[('.9',[(END,550)])],[('NaN',[(END,550)])],[('1',[(END,-1)])]])
def test_invalid_scenarios(weights):
    with pytest.raises(ValueError):
        investment_ecl(START,'.1',[(END,1100)],weights,evidence_reference='evidence')
