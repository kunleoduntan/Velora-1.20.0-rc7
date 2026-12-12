from decimal import Decimal
from energyone.services.production_reporting import availability, production


def test_availability_weighted_by_recorded_hours():
    out=availability([{"well":"W","hours_on":8,"hours_down":2},{"well":"W","hours_on":4,"hours_down":6}])
    assert out[0]["availability"]==Decimal("0.6")
    assert availability([{"well":"W","hours_on":0,"hours_down":0}])[0]["availability"] is None
    assert availability([{"well":"W","hours_on":8,"hours_down":None}])[0]["availability"] is None


def test_production_units_remain_separate():
    base={"well":"W","production_date":"2026-01-01"}
    out=list(production([{**base,"oil_volume":30,"oil_volume_unit":"bbl"},{**base,"oil_volume":99,"oil_volume_unit":"m3"}],False))
    oil={x["unit"]:x["volume"] for x in out if x["stream"]=="Oil"}
    assert oil=={"bbl":Decimal(30),"m3":Decimal(99)}
