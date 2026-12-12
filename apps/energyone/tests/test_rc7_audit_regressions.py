"""Regressions found by the RC7 audit: two EnergyOne code paths that raised NameError the moment they ran."""
from types import SimpleNamespace

import pytest

from velora.exceptions import ValidationError


def _measurement(**over):
    values = dict(measured_value=12, limit_operator="Maximum", limit_value=10, lower_limit=None, upper_limit=None,
                  exceedance_explanation="", quality_status="Pending", reviewer_reference=None)
    values.update(over)
    return SimpleNamespace(**values)


def _validate(doc):
    from energyone.doctype.environmental_measurement_record.environmental_measurement_record import EnvironmentalMeasurementRecord
    EnvironmentalMeasurementRecord.validate(doc)


def test_an_exceedance_without_an_explanation_is_refused_not_a_crash():
    doc = _measurement()
    with pytest.raises(ValidationError, match="requires explanation"):
        _validate(doc)                       # used to die with NameError: name 'exceed' is not defined, on EVERY save
    assert doc.exceedance is True


def test_an_explained_exceedance_and_a_compliant_reading_both_save():
    explained = _measurement(exceedance_explanation="Flare tip relit after upset")
    _validate(explained)
    assert explained.exceedance is True
    compliant = _measurement(measured_value=4)
    _validate(compliant)                     # previously also a NameError, so no environmental reading could be saved at all
    assert compliant.exceedance is False


def test_framework_adapter_registration_reports_what_it_registered():
    from energyone.services.framework_runtime_adapters import register_framework_adapters
    status = register_framework_adapters()   # used to end in NameError on `status`, so initialisation of the runtime adapters always failed
    assert isinstance(status, dict)
    assert status["automation"] == status["event_queue"] == status["mobile_sync"] == "Registered"
    assert "api_registration" in status
