"""Validate supported combinations without creating a customer database."""
import pytest
from velora.meta.registry import Registry
from velora.exceptions import MetaError
from velora.apps import cycle_of


def test_integrated_application_metadata():
    r=Registry()
    r.load(['velora_erp','velora_projectone','velora_admin','velora_governance','velora_notify','velora_search'])
    for name in ('General Journal','Payment','Receipt','Financial Control Snapshot','Financial Control Exception'):
        assert r._doctypes[name].app=='velora_erp'
    assert 'velora_projectone' in cycle_of('velora_erp')
    assert 'velora_erp' in cycle_of('velora_projectone')


@pytest.mark.parametrize('app',['velora_accounts','velora_demo'])
def test_legacy_alternative_cannot_override_erp(app):
    with pytest.raises(MetaError,match='defined twice'):
        Registry().load(['velora_erp','velora_projectone',app])
    Registry().load([app])
