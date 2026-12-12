"""PMSOne tests supply their own chart; never seed the production chart into fixtures."""
import pytest

@pytest.fixture(autouse=True)
def isolated_test_chart(monkeypatch):
    monkeypatch.setenv('VELORA_CHART', 'blank')
