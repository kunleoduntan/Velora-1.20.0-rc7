import tomllib
from pathlib import Path
import pytest
import velora
from velora.apps import _validate_install_requirements
from velora.app_runtime import call_lifecycle_hook
from nexestate import hooks
from nexestate.compatibility import require_framework


def test_package_dependencies():
    project = tomllib.loads((Path(__file__).resolve().parents[1] / 'pyproject.toml').read_text())['project']
    assert project['dependencies'] == ['velora']
    assert project['optional-dependencies']['erp'] == ['velora_erp']
    assert hooks.required_apps == [] and hooks.required_velora == ''


@pytest.mark.parametrize('version', ['1.20.0rc7', '1.20.0rc8', '1.21.0', '2.0.0'])
def test_release_number_not_a_gate(monkeypatch, version):
    monkeypatch.setattr(velora, '__version__', version)
    _validate_install_requirements('nexestate')
    call_lifecycle_hook('nexestate', 'before_install')
    call_lifecycle_hook('nexestate', 'before_migrate')


def test_missing_interface_blocks(monkeypatch):
    monkeypatch.delattr(velora, 'new_doc')
    with pytest.raises(RuntimeError, match='velora.new_doc'):
        require_framework()
