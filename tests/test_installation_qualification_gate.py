"""The release installation stage must not certify a stale or absent Desk."""
import importlib.util
from pathlib import Path
import sys
import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / 'scripts'

def test_fresh_desk_required_before_wheel_build(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(SCRIPTS))
    spec = importlib.util.spec_from_file_location('qualify_installation', SCRIPTS / 'qualify_installation.py')
    module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
    monkeypatch.setattr(module, 'ROOT', tmp_path)
    desk = tmp_path / 'velora/desk'; desk.mkdir(parents=True)
    (desk / 'index.html').write_text('old')
    out = tmp_path / 'output'; out.mkdir()
    record = out / 'installation-result.json'; record.write_text('{"status":"passed"}')
    def must_not_run(*a, **kw):
        pytest.fail('Wheel build started with a stale Desk')
    monkeypatch.setattr(module.subprocess, 'run', must_not_run)
    with pytest.raises(RuntimeError, match='freshly built Desk'):
        module.qualify(out)
    assert not record.exists()
    dist = tmp_path / 'frontend/dist'; dist.mkdir(parents=True)
    (dist / 'manifest.json').write_text('{}'); (dist / 'index.html').write_text('new')
    with pytest.raises(RuntimeError, match='freshly built Desk'):
        module.qualify(out)
    assert not record.exists()


def test_pmsone_in_both_release_gates(monkeypatch):
    monkeypatch.syspath_prepend(str(SCRIPTS))
    from qualify_installation import APPS
    assert 'pmsone' in APPS
    assert 'apps/pmsone/tests' in (SCRIPTS / 'release_gate.sh').read_text()


def test_cancellation_contract_acceptance_is_mandatory_before_build():
    gate = (SCRIPTS / 'release_gate.sh').read_text()
    pg_gate = (SCRIPTS / 'qualify_postgres.py').read_text()
    assert gate.index('STAGE=cancellation-contract-acceptance') < gate.index('STAGE=npm-install')
    assert gate.index('apps/velora_erp/tests/qualification_cancellation_contract.py') < gate.index('STAGE=desk-publication')
    assert 'qualification_cancellation_contract.py' in pg_gate
    assert 'test_stage1_advance_application.py' in pg_gate
    assert 'test_stage1_advance_refund.py' in pg_gate
