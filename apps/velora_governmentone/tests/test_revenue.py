from decimal import Decimal as D
import pytest
from velora_governmentone.revenue import monthly_amounts

def test_exact_phasing():
    result=monthly_amounts('0.01',[50,50]+[0]*10)
    assert result==(D('.01'),)+(D(0),)*11
    assert sum(monthly_amounts('1234.56',[10]*10+[0,0]))==D('1234.56')

@pytest.mark.parametrize('weights',[[99]+[0]*11,[101,-1]+[0]*10,[100]])
def test_invalid_phasing(weights):
    with pytest.raises(ValueError): monthly_amounts(100,weights)
